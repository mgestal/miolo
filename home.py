"""🏠 Equipos de casa: un Miolo de escritorio presta su modelo local al servidor (modo Miolo MyNetwork).

El equipo se conecta SIEMPRE al servidor, nunca al revés (no se abre ningún puerto en él):
  1. cada minuto se anuncia con `share/hello` (modelo, contexto, visión y estado);
  2. pide trabajo con `share/next`: el servidor deja la petición abierta hasta POLL_WAIT s;
  3. contesta con su propio modelo y devuelve la respuesta (SSE) a trozos con `share/chunk/<trabajo>`.
En el servidor, cada trabajo es un objeto con `read1()`, así que `relay()` lo trata como la respuesta de llama.cpp.

Este módulo tiene las dos mitades: la del servidor (registro, colas y elección de candidatos) y la del escritorio
(el bucle que comparte). Sólo usa la biblioteca estándar.
"""
import codecs
import collections
import json
import os
import queue
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

# ======================================================================= servidor
HELLO_TTL = 90      # s sin anunciarse: el equipo se da por desconectado
POLL_WAIT = 25      # s que el servidor retiene `share/next` esperando trabajo
PICK_WAIT = 12      # s para que un equipo libre recoja el trabajo
QUEUE_MAX = 600     # s como mucho en cola detrás de otras preguntas
CHUNK_GAP = 60      # s como mucho sin recibir nada del equipo mientras responde
START_WAIT = 200    # s si el equipo está arrancando su modelo
MAX_QUEUE = 5       # preguntas en cola por equipo

cond = threading.Condition()
devices = {}        # clave del equipo (sha256 de su token) -> estado
jobs = {}           # id -> Job


def dev_id(key):
    """Identificador público de un equipo (no permite recuperar su token)."""
    return key[:12]


class Job:
    """Una pregunta para un equipo. El chat lo lee con read1() mientras el equipo manda trozos."""

    def __init__(self, dev_key, payload, user):
        self.id = uuid.uuid4().hex[:16]
        self.dev = dev_key
        self.payload = payload
        self.user = user
        self.t = time.time()
        self.picked = None
        self.last = time.time()
        self.q = queue.Queue()
        self.cancel = False
        self.finished = False
        self.loading = False
        self.behind = 0  # preguntas que esperaban detrás cuando el equipo la recogió

    # ---- lo que usa relay()
    def read1(self, n=4096):
        while True:
            try:
                kind, val = self.q.get(timeout=1)
            except queue.Empty:
                if self.finished or self.cancel:
                    return b""
                if time.time() - self.last > CHUNK_GAP:
                    self.close()
                    return b""
                continue
            if kind == "data":
                return val
            if kind in ("end", "error"):
                return b""

    def close(self):
        """El navegador se ha ido o se pulsó ⏹: el equipo lo sabrá en su siguiente trozo."""
        with cond:
            if not self.finished:
                self.cancel = True
            d = devices.get(self.dev)
            if d and self in d["queue"]:
                d["queue"].remove(self)
            _finish(self)
            cond.notify_all()


def _finish(job):
    job.finished = True
    d = devices.get(job.dev)
    if d and d.get("running") is job:
        d["running"] = None
    jobs.pop(job.id, None)


def _alive(d):
    return time.time() - d["seen"] < HELLO_TTL


def hello(key, owner, name, body):
    """El equipo se anuncia. body: {model, ctx, vision, state, all, can_start}."""
    st = str(body.get("state") or "")
    with cond:
        d = devices.setdefault(key, {"key": key, "queue": collections.deque(), "running": None, "last_poll": 0})
        d.update(user=owner, name=str(name or "Equipo")[:60], model=str(body.get("model") or "")[:120],
                 ctx=int(body.get("ctx") or 0), vision=bool(body.get("vision")), size=float(body.get("size") or 0),
                 state=st if st in ("ready", "stopped", "loading", "busy", "battery") else "ready",
                 can_start=bool(body.get("can_start")), all=bool(body.get("all")),
                 seen=time.time())
        cond.notify_all()
        return {"ok": True, "queue": len(d["queue"])}


def bye(key):
    with cond:
        d = devices.pop(key, None)
        if d:
            for j in list(d["queue"]) + ([d["running"]] if d["running"] else []):
                j.q.put(("error", "El equipo ha dejado de compartir su modelo."))
                _finish(j)
        cond.notify_all()


def next_job(key, wait=POLL_WAIT):
    """El equipo pide trabajo: devuelve el siguiente de su cola o None si no llega nada en `wait` s."""
    end = time.time() + wait
    with cond:
        while True:
            d = devices.get(key)
            if not d:
                return None
            d["last_poll"] = time.time()
            d["seen"] = time.time()  # pedir trabajo también cuenta como señal de vida
            if d["queue"] and not d["running"]:
                job = d["queue"].popleft()
                job.picked = job.last = time.time()
                job.behind = len(d["queue"])
                d["running"] = job
                return job
            left = end - time.time()
            if left <= 0:
                return None
            cond.wait(min(left, 5))


def chunk(key, job_id, data=None, done=False, error=None, notice=None):
    """Trozo de respuesta del equipo. Devuelve False si la pregunta ya no existe o se canceló (que deje de generar)."""
    with cond:
        job = jobs.get(job_id)
        if not job or job.dev != key:
            return False
        job.last = time.time()
        if notice == "loading":
            job.loading = True
            job.q.put(("notice", "loading"))
        if data:
            job.q.put(("data", data.encode("utf-8") if isinstance(data, str) else data))
        if error:
            job.q.put(("error", str(error)[:500]))
            _finish(job)
        elif done:
            job.q.put(("end", None))
            _finish(job)
        cond.notify_all()
        return not job.cancel


def visible(user, include_dead=False):
    """Equipos que esta persona puede usar: los suyos y los que su dueño comparte con todos (lo decide él)."""
    with cond:
        return [d for d in devices.values() if (include_dead or _alive(d)) and
                (d["user"] == user or d["all"])]


def public(d):
    with cond:
        busy = len(d["queue"]) + (1 if d["running"] else 0)
    return {"id": dev_id(d["key"]), "name": d["name"], "owner": d["user"], "model": d["model"], "ctx": d["ctx"],
            "vision": d["vision"], "state": d["state"], "can_start": d["can_start"], "busy": busy,
            "all": d["all"], "online": _alive(d)}


def by_id(did):
    with cond:
        return next((d for d in devices.values() if dev_id(d["key"]) == did), None)


def usable(d):
    return _alive(d) and (d["state"] in ("ready", "loading") or (d["state"] == "stopped" and d["can_start"]))


def submit(d, payload, user):
    """Pone la pregunta en la cola del equipo. ValueError si la cola está llena."""
    with cond:
        if len(d["queue"]) >= MAX_QUEUE:
            raise ValueError(f"El {d['name']} tiene ya {MAX_QUEUE} preguntas en cola.")
        job = Job(d["key"], payload, user)
        jobs[job.id] = job
        d["queue"].append(job)
        cond.notify_all()
        return job


def wait_first(job, notify):
    """Espera al primer trozo de la respuesta. notify(dict) avisa al navegador (cola, arrancando el modelo).
    Devuelve (primeros bytes, None) o (None, (código, mensaje)). Si notify falla (el navegador se fue), cancela."""
    d = devices.get(job.dev)
    name = d["name"] if d else "equipo"
    told, wait = None, 0  # la primera vez se mira el estado sin esperar (para avisar de la cola enseguida)
    try:
        while True:
            try:
                kind, val = job.q.get(timeout=wait) if wait else job.q.get_nowait()
            except queue.Empty:
                kind = None
            wait = 0.5
            if kind == "data":
                return val, None
            if kind == "end":
                return None, (502, f"El {name} no ha devuelto ninguna respuesta.")
            if kind == "error":
                return None, (502, f"{name}: {val}")
            now = time.time()
            with cond:
                d = devices.get(job.dev)
                ahead = list(d["queue"]).index(job) + (1 if d["running"] else 0) if d and job in d["queue"] else 0
                polling = bool(d) and now - d["last_poll"] < POLL_WAIT + 10
            if job.finished and not job.picked:
                return None, (503, f"El {name} ha dejado de compartir su modelo.")
            if not job.picked:
                if not d or not _alive(d):
                    job.close()
                    return None, (503, f"El {name} se ha desconectado.")
                if now - job.t > QUEUE_MAX or (ahead == 0 and not polling and now - job.t > PICK_WAIT):
                    job.close()
                    return None, (504, f"El {name} no recoge la pregunta (¿está dormido o sin conexión?).")
                state = ("queue", ahead) if ahead else ("wait", 0)
            else:
                limit = START_WAIT if job.loading else CHUNK_GAP
                if now - job.last > limit:
                    job.close()
                    return None, (504, f"El {name} tarda demasiado en empezar a responder.")
                state = ("loading", 0) if job.loading else ("run", 0)
            if state != told and state[0] in ("queue", "loading"):
                notify({"type": "home_" + state[0], "device": name, "ahead": state[1]})
            told = state
    except (BrokenPipeError, ConnectionResetError):
        job.close()
        raise


def rank(cands_devs, need_ctx, vision, size_fn):
    """Orden de los equipos para una pregunta: primero los listos y sin cola; después, el modelo más grande."""
    out = []
    for d in cands_devs:
        if not usable(d) or (vision and not d["vision"]) or (d["ctx"] and need_ctx > d["ctx"]):
            continue
        with cond:
            busy = len(d["queue"]) + (1 if d["running"] else 0)
        ready = d["state"] == "ready"
        out.append((0 if ready and not busy else 1 if ready else 2, busy, -(size_fn(d) or 0), d))
    out.sort(key=lambda t: t[:3])
    return [t[3] for t in out]


def reason(d):
    with cond:
        busy = len(d["queue"]) + (1 if d["running"] else 0)
    if d["state"] == "stopped":
        return "su modelo está parado: se arranca al preguntar (tarda en cargar)"
    if busy:
        return f"está ocupado ({busy} pregunta{'s' if busy > 1 else ''} delante)"
    return "listo y libre"


# ======================================================================= escritorio
# Lo pone app.py (escritorio):
run_job = None                       # fn(payload, cancelled) -> iterador de ("notice", "loading") o ("data", bytes)
local_state = lambda: {}             # noqa: E731  {model, ctx, vision, state, can_start}
owner_busy = lambda: False           # noqa: E731  el dueño está preguntando a su modelo ahora mismo
request = None                       # sync._request (con el token y la dirección del servidor)
logged_in = lambda: False            # noqa: E731
remote_ctx = None  # escritorio en modo MyNetwork: el mayor contexto de sus modelos de casa (para la interfaz)

CONF = None
DEFAULTS = {"on": False, "all": False, "awake": True, "ac_only": True}
wake = threading.Event()
announce_lock = threading.Lock()  # «hello» y «bye» en orden: un «hello» en curso no vuelve a dar de alta tras un «bye»


def _announce(body):
    """Se anuncia al servidor sólo si compartir sigue activado (lo comprueba con el candado cogido)."""
    with announce_lock:
        if not conf()["on"]:
            return None
        return _call("hello", body)


def _bye():
    with announce_lock:
        _call("bye", {})
state = {"active": False, "error": None, "served": 0, "last": None, "why": None,
         "serving": None}  # serving: {user, since, queue} mientras responde una pregunta del servidor
HELLO_EVERY = 60
FLUSH_EVERY = 0.3


def conf():
    try:
        return dict(DEFAULTS, **json.loads(CONF.read_text(encoding="utf-8")))
    except (OSError, ValueError, AttributeError):
        return dict(DEFAULTS)


def set_conf(b):
    c = conf()
    was_on = c["on"]
    for k in DEFAULTS:
        if k in b:
            c[k] = bool(b[k])
    tmp = Path(str(CONF) + ".tmp")
    tmp.write_text(json.dumps(c), encoding="utf-8")
    os.replace(tmp, CONF)
    if was_on and not c["on"] and logged_in():  # que deje de ofrecerse ya, sin esperar a que acabe la espera larga
        threading.Thread(target=lambda: _quiet(_bye), daemon=True).start()
    if c["on"] and logged_in() and not _why_not(c):  # anunciar ya las opciones nuevas («Todos»…), sin esperar al bucle
        threading.Thread(target=lambda: _quiet(lambda: _announce(dict(local_state() or {}, all=c["all"]))), daemon=True).start()
    wake.set()
    return status()


def _quiet(fn):
    try:
        fn()
    except Exception:
        pass


def status():
    return dict(conf(), **state)


def init(data_dir):
    global CONF
    CONF = Path(data_dir) / "share.json"
    threading.Thread(target=_loop, daemon=True, name="share").start()


def on_power():
    """True si el equipo está enchufado (o no se puede saber)."""
    try:
        if sys.platform == "darwin":
            out = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True, timeout=5).stdout
            return "Battery Power" not in out
        if sys.platform == "win32":
            import ctypes

            class SPS(ctypes.Structure):
                _fields_ = [("ACLineStatus", ctypes.c_byte), ("BatteryFlag", ctypes.c_byte),
                            ("BatteryLifePercent", ctypes.c_byte), ("SystemStatusFlag", ctypes.c_byte),
                            ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]
            s = SPS()
            if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s)):
                return s.ACLineStatus != 0  # 0 = batería, 1 = enchufado, 255 = no se sabe
    except Exception:
        pass
    return True


class Awake:
    """Impide que el equipo se duerma mientras comparte (Mac: caffeinate; Windows: SetThreadExecutionState)."""

    def __init__(self):
        self.proc = None
        self.on = False

    def set(self, on):
        if on == self.on:
            if on and sys.platform == "win32":
                self._win(True)  # se renueva en cada vuelta del bucle (mismo hilo)
            return
        self.on = on
        try:
            if sys.platform == "darwin":
                if on:
                    self.proc = subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())],
                                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                elif self.proc:
                    self.proc.terminate()
                    self.proc = None
            elif sys.platform == "win32":
                self._win(on)
        except Exception as e:
            print("share awake:", e)

    @staticmethod
    def _win(on):
        import ctypes
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0))


def _call(path, body, timeout=20):
    code, d = request("POST", "/api/share/" + path, body, timeout=timeout)
    if code == 401:
        raise PermissionError("El servidor ha cerrado la sesión de este equipo: vuelve a entrar en «Servidor y cuenta».")
    if code == 403:
        raise PermissionError(d.get("error") or "El servidor no permite compartir modelos.")
    if code >= 400:
        raise ConnectionError(d.get("error") or f"error {code}")
    return d


def _why_not(c):
    if not c["on"]:
        return "desactivado"
    if not logged_in():
        return "Entra antes en un servidor."
    if c["ac_only"] and not on_power():
        return "Con batería no se comparte (está marcado «Sólo enchufado»)."
    return None


def _loop():
    awake = Awake()
    last_hello, announced = 0, False
    time.sleep(3)
    while True:
        c = conf()
        why = _why_not(c)
        try:
            if why:
                awake.set(False)
                if announced and logged_in():
                    _quiet(_bye)
                announced = False
                state.update(active=False, why=None if why == "desactivado" else why)
                wake.wait(30)
                wake.clear()
                continue
            awake.set(c["awake"])
            ls = local_state() or {}
            if time.time() - last_hello > HELLO_EVERY or not announced:
                d = _announce(dict(ls, all=c["all"]))
                if d is None:  # lo acaban de desactivar
                    continue
                last_hello, announced = time.time(), True
                state.update(active=True, error=None, why=None)
            if owner_busy() or ls.get("state") not in ("ready", "stopped") or \
                    (ls.get("state") == "stopped" and not ls.get("can_start")):
                wake.wait(3)
                wake.clear()
                continue
            job = _call("next", {}, timeout=POLL_WAIT + 15).get("job")
            if job:
                _serve(job)
                last_hello = 0  # anunciar el estado nuevo (p. ej. el modelo ya arrancado)
        except PermissionError as e:
            state.update(active=False, error=str(e))
            announced = False
            awake.set(False)
            wake.wait(300)
            wake.clear()
        except Exception as e:
            state.update(error=f"Sin conexión con el servidor ({e}).")
            wake.wait(15)
            wake.clear()


def _serve(job):
    """Responde a una pregunta con el modelo de este equipo y la devuelve a trozos."""
    jid, stop = job["id"], {"v": False}
    buf, last = [], time.time()
    dec = codecs.getincrementaldecoder("utf-8")("replace")  # que una letra no quede partida entre dos trozos

    def send(**kw):
        try:
            ok = _call("chunk/" + jid, kw, timeout=30).get("ok", True)
        except PermissionError:
            raise
        except Exception:
            ok = False  # sin conexión: no tiene sentido seguir generando
        if not ok:
            stop["v"] = True

    # para el aviso de la app: quién pregunta (no el qué)
    state["serving"] = {"user": job.get("user"), "since": int(time.time()), "queue": int(job.get("queue") or 0)}
    try:
        for kind, val in run_job(job["payload"], lambda: stop["v"]):
            if stop["v"]:
                break
            if kind == "notice":
                send(notice=val)
                continue
            buf.append(val)
            if time.time() - last >= FLUSH_EVERY:
                send(data=dec.decode(b"".join(buf)))
                buf, last = [], time.time()
        if not stop["v"]:
            send(data=dec.decode(b"".join(buf), final=True), done=True)
        state.update(served=state["served"] + 1, last=int(time.time()))  # en segundos, como sync
    except PermissionError:
        raise
    except Exception as e:
        if not stop["v"]:
            send(error=str(e) or type(e).__name__)
    finally:
        state["serving"] = None
