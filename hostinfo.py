"""Datos del equipo en el que se ejecuta Miolo (Raspberry Pi, PC con Windows, Mac o Linux).

* host_info(): lo que no cambia (nombre del equipo, sistema, procesador, memoria, tarjetas gráficas). Se calcula una vez.
* system_metrics(): lo que cambia (memoria libre, uso de CPU, temperatura, disco…). Lo que un sistema no ofrece va a None.
* process_metrics(pid): memoria y CPU de un proceso (el del modelo local).

Sólo usa la biblioteca estándar: /proc en Linux, la API de Windows (ctypes y el registro) y sysctl en macOS.
"""
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

WINDOWS = sys.platform == "win32"
MAC = sys.platform == "darwin"
LINUX = sys.platform.startswith("linux")
_NO_WINDOW = 0x08000000 if WINDOWS else 0  # CREATE_NO_WINDOW: que no parpadee una consola


def _read(path, default=None):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace").strip().strip("\x00")
    except OSError:
        return default


def _run(args, timeout=3):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, creationflags=_NO_WINDOW)
        return r.stdout if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


# ----------------------------------------------------------------- Windows
if WINDOWS:
    import ctypes
    import winreg
    from ctypes import wintypes

    class _MemStatus(ctypes.Structure):
        _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

    class _ProcMem(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.OpenProcess.restype = wintypes.HANDLE
    _k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _k32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ProcMem), wintypes.DWORD]
    _k32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    _k32.GetSystemTimes.argtypes = [ctypes.POINTER(wintypes.FILETIME)] * 3

    def _ft(f):
        return (f.dwHighDateTime << 32 | f.dwLowDateTime) / 1e7  # segundos

    def _win_mem():
        m = _MemStatus()
        m.dwLength = ctypes.sizeof(m)
        if not _k32.GlobalMemoryStatusEx(ctypes.byref(m)):
            return None
        return m

    def _reg(path, name, root=None):
        try:
            with winreg.OpenKey(root or winreg.HKEY_LOCAL_MACHINE, path) as k:
                return winreg.QueryValueEx(k, name)[0]
        except OSError:
            return None

    def _win_gpus():
        """Tarjetas gráficas desde el registro (nombre y memoria propia), sin depender de wmic."""
        out = []
        cls = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, cls) as k:
                i = 0
                while True:
                    try:
                        sub = winreg.EnumKey(k, i)
                    except OSError:
                        break
                    i += 1
                    if not sub.isdigit():
                        continue
                    name = _reg(cls + "\\" + sub, "DriverDesc")
                    if not name or re.search(r"basic display|remote|virtual|parsec|mirage|idd", name, re.I):
                        continue
                    vram = _reg(cls + "\\" + sub, "HardwareInformation.qwMemorySize")
                    if vram is None:
                        v = _reg(cls + "\\" + sub, "HardwareInformation.MemorySize")
                        vram = int.from_bytes(v[:8], "little") if isinstance(v, (bytes, bytearray)) else v
                    out.append({"name": name, "vram": int(vram) if vram else None})
        except OSError:
            pass
        return out


# ---------------------------------------------------------------- utilidades
def _gpu_kind(name, vram):
    n = (name or "").lower()
    if re.search(r"apple|m\d (pro|max|ultra)?", n) and MAC:
        return "unified"
    if re.search(r"nvidia|geforce|rtx|quadro|tesla|radeon rx|radeon pro|arc a\d|arc b\d", n):
        return "dedicated"
    if re.search(r"intel|uhd|iris|radeon\(tm\) graphics|radeon graphics|vega \d", n):
        return "integrated"
    return "dedicated" if (vram or 0) >= 3 * 1024 ** 3 else "integrated"


def _nvidia_smi():
    exe = shutil.which("nvidia-smi")
    if not exe and WINDOWS:
        p = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "nvidia-smi.exe"
        exe = str(p) if p.exists() else None
    return exe


_gpu_cache = {"t": 0, "v": None}


def gpu_metrics():
    """Uso de las gráficas NVIDIA (nvidia-smi viene con el controlador). Otras marcas: None."""
    if time.time() - _gpu_cache["t"] < 4:
        return _gpu_cache["v"]
    exe, out = _nvidia_smi(), None
    if exe:
        txt = _run([exe, "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
                    "--format=csv,noheader,nounits"])
        rows = []
        for ln in txt.strip().splitlines():
            p = [x.strip() for x in ln.split(",")]
            if len(p) >= 5:
                num = lambda x: float(x) if re.match(r"^[\d.]+$", x) else None
                rows.append({"name": p[0], "util": num(p[1]),
                             "mem_used": int(num(p[2]) * 1024 ** 2) if num(p[2]) is not None else None,
                             "mem_total": int(num(p[3]) * 1024 ** 2) if num(p[3]) is not None else None,
                             "temp": num(p[4])})
        out = rows or None
    _gpu_cache.update(t=time.time(), v=out)
    return out


# ---------------------------------------------------------- datos estáticos
_info = None
_info_lock = threading.Lock()


def host_info():
    global _info
    with _info_lock:
        if _info is None:
            try:
                _info = _host_info()
            except Exception as e:  # nunca romper el estado por no poder leer un dato
                _info = {"kind": "other", "name": platform.node() or "Equipo", "short": "este equipo",
                         "os": platform.platform(), "error": type(e).__name__}
        return _info


def _host_info():
    ncpu = os.cpu_count()
    if WINDOWS:
        maker = (_reg(r"HARDWARE\DESCRIPTION\System\BIOS", "SystemManufacturer") or "").strip()
        model = (_reg(r"HARDWARE\DESCRIPTION\System\BIOS", "SystemProductName") or "").strip()
        if re.search(r"to be filled|default string|system product name|o\.e\.m\.", f"{maker} {model}", re.I):
            maker = model = ""
        name = " ".join(x for x in (maker, model) if x and not model.lower().startswith(maker.lower())) or model
        cpu = (_reg(r"HARDWARE\DESCRIPTION\System\CentralProcessor\0", "ProcessorNameString") or "").strip()
        build = sys.getwindowsversion().build
        disp = _reg(r"SOFTWARE\Microsoft\Windows NT\CurrentVersion", "DisplayVersion") or ""
        osname = f"Windows {'11' if build >= 22000 else '10'}" + (f" ({disp})" if disp else "") + f" · compilación {build}"
        m = _win_mem()
        gpus = [dict(g, kind=_gpu_kind(g["name"], g["vram"])) for g in _win_gpus()]
        return {"kind": "pc", "name": name or platform.node() or "PC", "short": "este PC", "hostname": platform.node(),
                "os": osname, "cpu": cpu or platform.processor(), "threads": ncpu,
                "ram_total": m.ullTotalPhys if m else None, "gpus": gpus}
    if MAC:
        model = _run(["sysctl", "-n", "hw.model"]).strip()
        cpu = _run(["sysctl", "-n", "machdep.cpu.brand_string"]).strip()
        ram = _run(["sysctl", "-n", "hw.memsize"]).strip()
        ver = platform.mac_ver()[0]
        gpus = []
        if cpu.startswith("Apple"):
            cores = re.search(r"Total Number of Cores:\s*(\d+)", _run(["system_profiler", "SPDisplaysDataType"], 8))
            gpus = [{"name": f"GPU de {cpu}" + (f" · {cores.group(1)} núcleos" if cores else ""), "vram": None,
                     "kind": "unified"}]
        return {"kind": "mac", "name": model or "Mac", "short": "este Mac", "hostname": platform.node(),
                "os": f"macOS {ver}", "cpu": cpu, "threads": ncpu,
                "ram_total": int(ram) if ram.isdigit() else None, "gpus": gpus}
    # Linux (Raspberry Pi incluida)
    model = _read("/proc/device-tree/model") or ""
    rpi = model.startswith("Raspberry Pi")
    if not model:
        vendor, prod = _read("/sys/class/dmi/id/sys_vendor", ""), _read("/sys/class/dmi/id/product_name", "")
        model = " ".join(x for x in (vendor, prod) if x and x.lower() not in ("to be filled by o.e.m.", "default string"))
    cpuinfo = _read("/proc/cpuinfo", "") or ""
    cpu = next((ln.split(":", 1)[1].strip() for ln in cpuinfo.splitlines() if ln.startswith("model name")), "")
    if rpi and not cpu:
        cpu = {"5": "Broadcom BCM2712 · 4 × Cortex-A76", "4": "Broadcom BCM2711 · 4 × Cortex-A72"}.get(
            (re.search(r"Raspberry Pi (\d)", model) or [None, ""])[1], "")
    osname = ""
    for ln in (_read("/etc/os-release", "") or "").splitlines():
        if ln.startswith("PRETTY_NAME="):
            osname = ln.split("=", 1)[1].strip('"')
    mem = _meminfo()
    gpus = [{"name": g["name"], "vram": g["mem_total"], "kind": "dedicated"} for g in (gpu_metrics() or [])]
    short = "la Raspberry" if rpi else "este equipo"
    return {"kind": "raspberry" if rpi else "linux", "name": model or platform.node() or "Linux",
            "short": short, "hostname": platform.node(), "os": osname or platform.platform(), "cpu": cpu,
            "threads": ncpu, "ram_total": mem.get("MemTotal"), "gpus": gpus}


def label():
    """Nombre corto para la interfaz: «Raspberry Pi», «PC», «Mac»…"""
    i = host_info()
    return {"raspberry": "Raspberry Pi", "pc": "PC", "mac": "Mac"}.get(i["kind"], "Equipo")


# ---------------------------------------------------------- datos que cambian
def _meminfo():
    mem = {}
    for line in (_read("/proc/meminfo", "") or "").splitlines():
        k, _, v = line.partition(":")
        try:
            mem[k] = int(v.split()[0]) * 1024
        except (ValueError, IndexError):
            pass
    return mem


_cpu_prev = {"t": None, "val": None, "ts": 0.0}
_cpu_lock = threading.Lock()


def _cpu_times():
    """(ocupado, total) en segundos acumulados, para calcular el % de uso entre dos lecturas."""
    if WINDOWS:
        idle, kern, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
        if not _k32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern), ctypes.byref(user)):
            return None
        total = _ft(kern) + _ft(user)  # el tiempo de núcleo incluye el ocioso
        return total - _ft(idle), total
    if LINUX:
        f = (_read("/proc/stat", "") or "").splitlines()
        if f and f[0].startswith("cpu "):
            v = [int(x) for x in f[0].split()[1:]]
            idle = v[3] + (v[4] if len(v) > 4 else 0)
            return sum(v) - idle, sum(v)
    return None


def cpu_percent():
    """% de uso de CPU desde la lectura anterior (las lecturas muy seguidas devuelven el último valor)."""
    with _cpu_lock:
        if time.monotonic() - _cpu_prev["ts"] < 2:
            return _cpu_prev["val"]
        if MAC:  # suma del % de cada proceso (ps lo calcula con una media reciente) entre los núcleos
            try:
                tot = sum(float(x.replace(",", ".")) for x in _run(["ps", "-A", "-o", "%cpu="]).split())
                _cpu_prev.update(ts=time.monotonic(), val=round(min(100.0, tot / (os.cpu_count() or 1)), 1))
            except ValueError:
                pass
            return _cpu_prev["val"]
        now = _cpu_times()
        prev = _cpu_prev["t"]
        _cpu_prev.update(t=now, ts=time.monotonic())
        if now and prev and now[1] > prev[1]:
            _cpu_prev["val"] = round(100 * (now[0] - prev[0]) / (now[1] - prev[1]), 1)
        return _cpu_prev["val"]


def system_metrics(disk_path=None):
    out = {"mem_total": None, "mem_available": None, "swap_total": None, "swap_used": None, "cpu_temp_c": None,
           "cpu_freq_mhz": None, "load": None, "cpu_pct": cpu_percent(), "ncpu": os.cpu_count(), "throttled": None,
           "disk_free": None, "disk_total": None, "gpu": gpu_metrics()}
    if WINDOWS:
        m = _win_mem()
        if m:
            out.update(mem_total=m.ullTotalPhys, mem_available=m.ullAvailPhys,
                       swap_total=max(0, m.ullTotalPageFile - m.ullTotalPhys),
                       swap_used=max(0, (m.ullTotalPageFile - m.ullAvailPageFile) - (m.ullTotalPhys - m.ullAvailPhys)))
        mhz = _reg(r"HARDWARE\DESCRIPTION\System\CentralProcessor\0", "~MHz")
        out["cpu_freq_mhz"] = int(mhz) if mhz else None
    elif MAC:
        total = _run(["sysctl", "-n", "hw.memsize"]).strip()
        vm = _run(["vm_stat"])
        page = int((re.search(r"page size of (\d+)", vm) or [0, 16384])[1])
        pages = lambda k: int((re.search(rf"{k}:\s+(\d+)", vm) or [0, 0])[1])
        if total.isdigit():
            out["mem_total"] = int(total)
            out["mem_available"] = (pages("Pages free") + pages("Pages inactive") + pages("Pages purgeable")) * page
        sw = _run(["sysctl", "-n", "vm.swapusage"])
        g = re.search(r"total = ([\d.]+)M\s+used = ([\d.]+)M", sw)
        if g:
            out.update(swap_total=int(float(g[1]) * 1024 ** 2), swap_used=int(float(g[2]) * 1024 ** 2))
        out["load"] = os.getloadavg()
    else:
        mem = _meminfo()
        out.update(mem_total=mem.get("MemTotal"), mem_available=mem.get("MemAvailable"), swap_total=mem.get("SwapTotal"),
                   swap_used=mem.get("SwapTotal", 0) - mem.get("SwapFree", 0) if "SwapTotal" in mem else None,
                   load=os.getloadavg())
        temp = _read("/sys/class/thermal/thermal_zone0/temp")
        freq = _read("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq")
        out["cpu_temp_c"] = round(int(temp) / 1000, 1) if temp and temp.lstrip("-").isdigit() else None
        out["cpu_freq_mhz"] = round(int(freq) / 1000) if freq and freq.isdigit() else None
        if host_info().get("kind") == "raspberry":
            try:  # bit 0: subtensión ahora, bit 2: limitado por temperatura ahora; bits 16+: ha ocurrido
                txt = _run(["vcgencmd", "get_throttled"], 2)
                out["throttled"] = int(txt.strip().split("=")[1], 16)
            except (IndexError, ValueError):
                pass
    if disk_path and Path(disk_path).exists():
        d = shutil.disk_usage(disk_path)
        out.update(disk_free=d.free, disk_total=d.total)
    return out


def process_metrics(pid):
    """{memory, memory_peak, cpu_seconds} de un proceso; lo que no se pueda leer, None."""
    out = {"memory": None, "memory_peak": None, "cpu_seconds": None}
    if not pid:
        return out
    if WINDOWS:
        h = _k32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return out
        try:
            pm = _ProcMem()
            pm.cb = ctypes.sizeof(pm)
            if _k32.K32GetProcessMemoryInfo(h, ctypes.byref(pm), pm.cb):
                out.update(memory=pm.WorkingSetSize, memory_peak=pm.PeakWorkingSetSize)
            c, e, k, u = (wintypes.FILETIME() for _ in range(4))
            if _k32.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(k), ctypes.byref(u)):
                out["cpu_seconds"] = round(_ft(k) + _ft(u))
        finally:
            _k32.CloseHandle(h)
        return out
    if MAC:
        txt = _run(["ps", "-o", "rss=,cputime=", "-p", str(pid)]).split()
        if len(txt) >= 2:
            out["memory"] = int(txt[0]) * 1024
            p = [float(x) for x in re.split(r"[:]", txt[1].replace("-", ":"))]
            secs = 0
            for x in p:
                secs = secs * 60 + x
            out["cpu_seconds"] = round(secs)
        return out
    proc = {}
    for line in (_read(f"/proc/{pid}/status", "") or "").splitlines():
        k, _, v = line.partition(":")
        proc[k] = v.split()[0] if v.split() else None
    if proc.get("VmRSS"):
        out["memory"] = int(proc["VmRSS"]) * 1024
    if proc.get("VmHWM"):
        out["memory_peak"] = int(proc["VmHWM"]) * 1024
    stat = (_read(f"/proc/{pid}/stat", "") or "").rsplit(")", 1)[-1].split()
    if len(stat) > 13:
        out["cpu_seconds"] = round((int(stat[11]) + int(stat[12])) / os.sysconf("SC_CLK_TCK"))
    return out
