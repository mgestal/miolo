"""El modelo local (llama-server de llama.cpp): arrancarlo, pararlo y saber cómo está.

Dos formas, con la misma interfaz (start, stop, restart, metrics):

* SystemdEngine — la Raspberry (servidor Linux): llama-server es un servicio systemd de usuario
  (deploy/raspberry/llama-qwen.service) que lee modelo, contexto e hilos de ~/.config/llm-web/llama.env.
* ProcessEngine — versión de escritorio (Windows, macOS): Miolo lanza llama-server como proceso hijo y lo
  cierra al salir. En Windows lleva dos versiones de llama.cpp: Vulkan (gráficas NVIDIA, AMD e Intel) y la de
  sólo procesador; elige sola la primera si hay una gráfica que la pueda usar. En el Mac, llama.cpp con Metal y,
  para los modelos MLX (una carpeta en vez de un .gguf), el servidor de mlxserve.py.
"""
import atexit
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from pathlib import Path

import catalog
import hostinfo

WINDOWS = sys.platform == "win32"
_NO_WINDOW = 0x08000000 if WINDOWS else 0
if WINDOWS:  # que un controlador o DLL que falte no abra ventanas de error del sistema (lo heredan los hijos)
    try:
        import ctypes
        ctypes.windll.kernel32.SetErrorMode(0x0001 | 0x0002 | 0x8000)
    except Exception:
        pass


def _kill_with_parent(proc):
    """Windows: mete llama-server en un «trabajo» que el sistema cierra si Miolo termina de golpe, para que no se
    quede un llama-server huérfano ocupando memoria y el puerto."""
    if not WINDOWS:
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class _Basic(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class _IO(ctypes.Structure):
            _fields_ = [(n, ctypes.c_uint64) for n in ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                                                       "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

        class _Ext(ctypes.Structure):
            _fields_ = [("BasicLimitInformation", _Basic), ("IoInfo", _IO), ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        job = k32.CreateJobObjectW(None, None)
        info = _Ext()
        info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
        k32.AssignProcessToJobObject(job, wintypes.HANDLE(int(proc._handle)))
        return job  # hay que conservar el identificador mientras viva el proceso
    except Exception:
        return None


# ------------------------------------------------------------------ systemd
class SystemdEngine:
    kind = "systemd"

    def __init__(self, service, write_env):
        self.service = service
        self.write_env = write_env  # escribe llama.env con la configuración actual

    def _ctl(self, *args):
        r = subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True)
        return r.returncode, (r.stdout + r.stderr).strip()

    def start(self, cfg, model_path):
        self.write_env(cfg)
        return self._ctl("start", self.service)

    def restart(self, cfg, model_path):
        self.write_env(cfg)
        return self._ctl("restart", self.service)

    def stop(self):
        return self._ctl("stop", self.service)

    def metrics(self):
        _, out = self._ctl("show", self.service, "-p", "ActiveState,MemoryCurrent,MemoryPeak,MainPID,"
                           "ActiveEnterTimestampMonotonic,CPUUsageNSec")
        p = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)

        def num(k):
            try:
                return int(p.get(k, ""))
            except ValueError:
                return None

        since = num("ActiveEnterTimestampMonotonic")
        uptime = None
        if p.get("ActiveState") == "active" and since:
            uptime = round(time.monotonic() - since / 1e6)
        pid = num("MainPID") or None
        memory, peak, cpu = num("MemoryCurrent"), num("MemoryPeak"), num("CPUUsageNSec")
        if pid and (memory is None or cpu is None):  # sin contabilidad en el gestor de usuario: /proc
            pm = hostinfo.process_metrics(pid)
            memory = memory if memory is not None else pm["memory"]
            peak = peak if peak is not None else pm["memory_peak"]
            cpu = cpu if cpu is not None else (pm["cpu_seconds"] * 1e9 if pm["cpu_seconds"] is not None else None)
        return {"state": p.get("ActiveState", "unknown"), "pid": pid, "memory": memory, "memory_peak": peak,
                "cpu_seconds": round(cpu / 1e9) if cpu else None, "uptime_s": uptime}

    def info(self):
        return {"kind": self.kind, "backend": None, "devices": None}


# --------------------------------------------------------------- proceso hijo
class ProcessEngine:
    kind = "process"

    def __init__(self, llama_dir, port, log_path, state_path, mlx_cmd=None):
        self.llama_dir = Path(llama_dir) if llama_dir else None
        self.mlx_cmd = list(mlx_cmd or [])  # orden para arrancar mlxserve (sólo en Mac con chip Apple)
        self.port = port
        self.log_path = Path(log_path)
        self.state_path = Path(state_path)  # caché de la detección de gráficas
        self.proc = None
        self.started = None
        self.failed = None   # último error al arrancar (texto)
        self.lock = threading.Lock()
        self._backends = None
        # clave aleatoria en cada arranque: sin ella llama-server no responde (ni a otras páginas web ni a otros
        # programas del equipo). Va por variable de entorno para que no aparezca en la lista de procesos.
        self.api_key = secrets.token_urlsafe(24)
        atexit.register(self.stop)

    # ---- versiones de llama.cpp incluidas
    def _exe(self, backend):
        name = "llama-server.exe" if WINDOWS else "llama-server"
        if not self.llama_dir:
            return None
        cands = [self.llama_dir / backend / name] + ([self.llama_dir / name] if backend == "cpu" else [])
        return next((p for p in cands if p.exists()), None)

    def backends(self):
        """{'vulkan': {'exe', 'devices'}, 'cpu': {...}} con lo que hay instalado. Se guarda en caché por versión."""
        if self._backends is not None:
            return self._backends
        found = {}
        for b in ("vulkan", "metal", "cpu"):
            exe = self._exe(b)
            if exe:
                found[b] = {"exe": str(exe), "mtime": int(exe.stat().st_mtime)}
        try:
            cache = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cache = {}
        for b, v in found.items():
            c = cache.get(b) or {}
            # una detección sin gráficas no se reutiliza: puede que después se instale el controlador
            if c.get("exe") == v["exe"] and c.get("mtime") == v["mtime"] and c.get("devices"):
                v["devices"] = c["devices"]
            else:
                v["devices"] = self._list_devices(v["exe"]) if b != "cpu" else []
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            self.state_path.write_text(json.dumps(found, indent=1), encoding="utf-8")
        except OSError:
            pass
        self._backends = found
        return found

    @staticmethod
    def _list_devices(exe):
        """Gráficas que ve esa versión de llama.cpp («Vulkan0: NVIDIA GeForce RTX 3060 (12288 MiB, 11530 MiB free)»)."""
        try:
            r = subprocess.run([exe, "--list-devices"], capture_output=True, text=True, timeout=30,
                               creationflags=_NO_WINDOW, cwd=str(Path(exe).parent))
        except (OSError, subprocess.SubprocessError):
            return []
        out = []
        for ln in (r.stdout + "\n" + r.stderr).splitlines():
            m = re.match(r"^\s*((?:Vulkan|Metal|MTL|CUDA)\d+):\s*(.+?)\s*\((\d+) MiB(?:,\s*(\d+) MiB free)?\)", ln)
            if m:
                out.append({"id": m[1], "name": m[2], "mem": int(m[3]) * 1024 ** 2,
                            "free": int(m[4]) * 1024 ** 2 if m[4] else None})
        return out

    def choose(self, pref="auto"):
        """Versión que se usará: la elegida en Ajustes o, en automático, la de gráfica si ve alguna."""
        b = self.backends()
        if pref in b:
            return pref
        for k in ("metal", "vulkan"):
            if k in b and b[k].get("devices"):
                return k
        return "cpu" if "cpu" in b else next(iter(b), None)

    # ---- ciclo de vida
    def _alive(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self, cfg, model_path):
        with self.lock:
            if self._alive():
                return 0, "ya estaba arrancado"
            return self._spawn(cfg, model_path)

    def _spawn(self, cfg, model_path):
        self.failed = None
        mp = Path(model_path) if model_path else None
        if mp and mp.is_dir():  # modelo MLX
            if not self.mlx_cmd:
                self.failed = "este equipo no puede usar modelos MLX"
                return 1, "Los modelos MLX sólo funcionan en un Mac con chip Apple: elige un modelo .gguf."
            backend, cwd = "mlx", str(self.log_path.parent)
            args = self.mlx_cmd + ["--model", str(mp), "--port", str(self.port), "--ctx", str(int(cfg["ctx"]))]
        else:
            if not mp or not mp.is_file():
                self.failed = "no hay ningún modelo descargado"
                return 1, "No hay ningún modelo descargado: descarga uno en 🤖 Modelos."
            backend = self.choose(cfg.get("backend", "auto"))
            if not backend:
                self.failed = "no se encuentra llama.cpp"
                return 1, "No se encuentra llama.cpp (llama-server) junto a Miolo."
            exe = self.backends()[backend]["exe"]
            cwd = str(Path(exe).parent)
            args = [exe, "-m", str(mp), "-c", str(int(cfg["ctx"])), "-t", str(int(cfg["threads"])),
                    "--host", "127.0.0.1", "--port", str(self.port), "-np", "1", "--jinja", "--no-ui", "--metrics",
                    "--cors-origins", f"http://127.0.0.1:{self.port}"]  # ninguna página web puede leer sus respuestas
            if backend == "cpu":
                args += ["-ngl", "0"]
            mmproj = catalog.find_mmproj(mp.parent, mp.name)
            if mmproj:  # proyector de visión: el modelo podrá ver imágenes
                args += ["--mmproj", str(mmproj)]
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        log = open(self.log_path, "w", encoding="utf-8", errors="replace")
        log.write(" ".join(f'"{a}"' if " " in a else a for a in args) + "\n\n")
        log.flush()
        try:
            self.proc = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                         cwd=cwd, creationflags=_NO_WINDOW,
                                         env=dict(os.environ, LLAMA_API_KEY=self.api_key, MIOLO_MLX_KEY=self.api_key))
        except OSError as e:
            self.failed = str(e)
            return 1, f"No se pudo arrancar llama.cpp: {e}"
        finally:
            log.close()
        self.job = _kill_with_parent(self.proc)
        self.started = time.time()
        self.backend = backend
        return 0, f"arrancado ({backend})"

    def stop(self):
        with self.lock:
            return self._stop()

    def _stop(self):
        """Parar llama-server (con self.lock ya tomado)."""
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            p.terminate()
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(5)
        self.started = None
        return 0, "detenido"

    def restart(self, cfg, model_path):
        with self.lock:  # parar y arrancar sin soltar el cerrojo: otra petición no puede colarse en medio
            self._stop()
            return self._spawn(cfg, model_path)

    def last_log(self, n=15):
        try:
            return "\n".join(self.log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-n:])
        except OSError:
            return ""

    def metrics(self):
        p = self.proc
        if p is None:
            state = "failed" if self.failed else "inactive"
        elif p.poll() is None:
            state = "active"
        else:
            state = "failed" if p.returncode not in (0, None) else "inactive"
            if state == "failed" and not self.failed:
                self.failed = f"llama.cpp terminó con el código {p.returncode}"
        out = {"state": state, "pid": p.pid if state == "active" else None, "memory": None, "memory_peak": None,
               "cpu_seconds": None, "uptime_s": round(time.time() - self.started) if state == "active" and self.started else None}
        if state == "active":
            out.update(hostinfo.process_metrics(p.pid))
        if state == "failed":
            out["error"] = self.failed
            out["log"] = self.last_log()
        return out

    def info(self):
        b = self.backends()
        cur = getattr(self, "backend", None) if self._alive() else None
        return {"kind": self.kind, "backend": cur, "mlx": bool(self.mlx_cmd),
                "available": {k: {"devices": v.get("devices") or []} for k, v in b.items()}}
