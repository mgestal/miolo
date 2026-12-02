"""Versión de escritorio conectada a un servidor Miolo (p. ej. la Raspberry) para centralizar el uso.

Las preguntas a la nube salen directamente de este equipo con sus propias claves. El servidor sólo guarda el uso:
  * cada registro de uso de este equipo se sube al servidor (si no hay conexión, se guarda y se sube después);
  * se baja el uso de los demás equipos que gastan las MISMAS claves, para que los cupos restantes cuadren.
Para saber que dos equipos usan la misma clave sin enviarla nunca, cada registro lleva sólo una huella
(HMAC-SHA256 de la clave con una etiqueta fija, recortado): no permite recuperar la clave.

La dirección del servidor no está en el código: la escribe el usuario en Miolo y se guarda en este equipo
(DATA_DIR/server.json). El token del equipo se guarda con keystore (cifrado con la cuenta de Windows).
"""
import hashlib
import hmac
import ipaddress
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

import keystore

WINDOW_DAYS = 35          # uso ajeno que se guarda en memoria (cubre el cupo mensual de búsquedas)
PUSH_BATCH = 500
INTERVAL = 30             # segundos entre sincronizaciones
CONF = QUEUE = TOKEN_FILE = None
lock = threading.Lock()
wake = threading.Event()
state = {"online": None, "last_ok": None, "error": None, "expired": False}
cache = []                # registros de otros equipos con alguna de nuestras huellas
cache_rx = 0
kfs_fn = lambda: set()   # noqa: E731  (lo pone app.py: huellas de las claves de este equipo)
on_change = lambda: None  # noqa: E731


def key_fp(secret):
    """Huella de una clave: igual en todos los equipos con la misma clave, inútil para recuperarla."""
    if not secret:
        return None
    return hmac.new(b"Miolo/keyfp/1", secret.strip().encode(), hashlib.sha256).hexdigest()[:24]


def init(data_dir):
    global CONF, QUEUE, TOKEN_FILE
    CONF = Path(data_dir) / "server.json"
    QUEUE = Path(data_dir) / "sync_queue.jsonl"
    TOKEN_FILE = keystore.KEY_DIR / "miolo-server.token"
    threading.Thread(target=_loop, daemon=True, name="sync").start()


def conf():
    if CONF is None:
        return {}
    try:
        return json.loads(CONF.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_conf(c):
    tmp = CONF.with_suffix(".tmp")
    tmp.write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(CONF)


def _token():
    if TOKEN_FILE is None:
        return None
    try:
        return keystore.read(TOKEN_FILE)
    except Exception:
        return None


def user():
    """Usuario del servidor con el que se ha entrado en este equipo (o None)."""
    c = conf()
    return c.get("user") if c.get("url") and _token() else None


def check_url(url):
    """Normaliza la dirección del servidor. Exige https salvo en la red local o Tailscale (la contraseña viaja)."""
    url = (url or "").strip().rstrip("/")
    u = urllib.parse.urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname or u.query or u.fragment or u.username:
        raise ValueError("Escribe la dirección completa del servidor, p. ej. https://mi-equipo.ejemplo.ts.net/miolo")
    if u.scheme == "http":
        host = u.hostname
        try:
            ip = ipaddress.ip_address(host)
            local = ip.is_private or ip.is_loopback or ip in ipaddress.ip_network("100.64.0.0/10")
        except ValueError:
            local = host == "localhost" or "." not in host or host.endswith((".local", ".lan", ".home.arpa"))
        if not local:
            raise ValueError("Por seguridad, un servidor en internet tiene que usar https://")
    return url


def _request(method, path, body=None, url=None, token=None, timeout=20):
    url = (url or conf().get("url") or "").rstrip("/")
    if not url:
        raise ConnectionError("No hay servidor configurado.")
    headers = {"User-Agent": "Miolo/1.0", "X-LLM": "1", "Accept": "application/json"}
    tok = token if token is not None else _token()
    if tok:
        headers["Authorization"] = "Miolo-Device " + tok
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            d = json.loads(e.read() or b"{}")
        except ValueError:
            d = {}
        return e.code, d if isinstance(d, dict) else {}
    except (urllib.error.URLError, OSError, ValueError) as e:
        reason = getattr(e, "reason", None) or e
        raise ConnectionError(f"No se pudo conectar con el servidor ({reason}).")


def status():
    c = conf()
    try:
        pending = sum(1 for _ in QUEUE.open(encoding="utf-8")) if QUEUE and QUEUE.exists() else 0
    except OSError:
        pending = 0
    return {"url": c.get("url"), "user": user(), "role": c.get("role") if user() else None,
            "device": c.get("device_name"), "online": state["online"], "last_ok": state["last_ok"],
            "error": state["error"], "expired": state["expired"], "pending": pending}


def login(url, username, password, device_name):
    url = check_url(url)
    c = conf()
    dev = c.get("device_id") or uuid.uuid4().hex
    code, d = _request("POST", "/api/device/login", {"username": username, "password": password,
                                                       "device_id": dev, "device_name": device_name},
                       url=url, token="")
    if code == 404 and not d.get("error"):
        raise ValueError("En esa dirección no hay un servidor Miolo (o es una versión antigua).")
    if code != 200 or not d.get("token"):
        raise ValueError(d.get("error") or f"El servidor respondió con un error ({code}).")
    keystore.write(TOKEN_FILE, d["token"])
    with lock:
        global cache, cache_rx
        if c.get("url") != url or c.get("user") != d["user"]:
            cache, cache_rx = [], 0
        _save_conf({"url": url, "user": d["user"], "role": d.get("role"), "device_id": dev, "device_name": device_name})
    state.update(online=True, error=None, expired=False, last_ok=time.time())
    wake.set()
    return d


def logout():
    """Cierra la sesión del equipo en el servidor. Lo que quede por subir se descarta (era de ese usuario)."""
    try:
        if _token():
            _request("POST", "/api/device/logout", {}, timeout=8)
    except ConnectionError:
        pass
    keystore.delete(TOKEN_FILE)
    with lock:
        global cache, cache_rx
        cache, cache_rx = [], 0
        try:
            QUEUE.unlink()
        except OSError:
            pass
        c = conf()
        c.pop("user", None)
        c.pop("role", None)
        _save_conf(c)
    state.update(online=None, error=None, expired=False)


def forget():
    """Quita también la dirección del servidor."""
    logout()
    with lock:
        c = conf()
        c.pop("url", None)
        _save_conf(c)


def enqueue(rec):
    """Guarda un registro de uso para subirlo (sólo si hay sesión con un servidor)."""
    if not user():
        return
    r = {k: v for k, v in rec.items() if not k.startswith("_")}
    r["id"] = uuid.uuid4().hex
    with lock:
        with QUEUE.open("a", encoding="utf-8") as f:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    wake.set()


def _push():
    with lock:
        try:
            lines = QUEUE.read_text(encoding="utf-8").splitlines()
        except OSError:
            return
    if not lines:
        return
    batch = lines[:PUSH_BATCH]
    recs = []
    for ln in batch:
        try:
            recs.append(json.loads(ln))
        except ValueError:
            pass
    code, d = _request("POST", "/api/sync/usage", {"batch": uuid.uuid5(uuid.NAMESPACE_OID, batch[0]).hex,
                                                    "records": recs}, timeout=30)
    if code == 401:
        raise PermissionError
    if code != 200:
        raise ConnectionError(d.get("error") or f"error {code}")
    with lock:  # quitar lo subido (puede haberse añadido algo mientras tanto)
        try:
            now = QUEUE.read_text(encoding="utf-8").splitlines()
        except OSError:
            now = []
        rest = now[len(batch):] if now[:len(batch)] == batch else [x for x in now if x not in set(batch)]
        tmp = QUEUE.with_suffix(".tmp")
        tmp.write_text("".join(x + "\n" for x in rest), encoding="utf-8")
        tmp.replace(QUEUE)
    if len(lines) > PUSH_BATCH:
        wake.set()


def _pull():
    global cache, cache_rx
    kfs = sorted(k for k in kfs_fn() if k)
    if not kfs:
        return
    code, d = _request("GET", "/api/sync/usage?" + urllib.parse.urlencode({"since": cache_rx, "kf": ",".join(kfs)}))
    if code == 401:
        raise PermissionError
    if code != 200:
        raise ConnectionError(d.get("error") or f"error {code}")
    limit = (time.time() - WINDOW_DAYS * 86400) * 1000
    with lock:
        seen = {r.get("id") for r in cache}
        cache = [r for r in cache if r.get("t", 0) >= limit] + \
                [r for r in d.get("records", []) if isinstance(r, dict) and r.get("t", 0) >= limit and r.get("id") not in seen]
        cache_rx = max(cache_rx, int(d.get("rx") or 0))


def sync_now():
    if not user():
        return
    try:
        _push()
        _pull()
        state.update(online=True, error=None, last_ok=time.time())
    except PermissionError:
        state.update(online=False, expired=True,
                     error="El servidor ha cerrado la sesión de este equipo: vuelve a entrar en «Servidor y cuenta».")
    except ConnectionError as e:
        state.update(online=False, error=str(e))
    except Exception as e:  # nunca tirar el hilo
        state.update(online=False, error=f"{type(e).__name__}: {e}")
    try:
        on_change()
    except Exception:
        pass


def _loop():
    time.sleep(2)
    while True:
        sync_now()
        wake.wait(INTERVAL)
        if wake.is_set():
            wake.clear()
            time.sleep(3)  # agrupar varios registros seguidos


def foreign(pid, kf, since_ms=0):
    """Registros de otros equipos con esa clave (misma huella) y ese proveedor desde since_ms."""
    if not kf:
        return []
    with lock:
        return [r for r in cache if r.get("cloud") == pid and r.get("kf") == kf and r.get("t", 0) >= since_ms]


def remote(method, path, body=None, timeout=20):
    """Petición al servidor con la sesión del equipo: (código, json). ConnectionError si no hay conexión."""
    code, d = _request(method, path, body, timeout=timeout)
    if code == 401:
        state.update(online=False, expired=True,
                     error="El servidor ha cerrado la sesión de este equipo: vuelve a entrar en «Servidor y cuenta».")
    else:
        state.update(online=True, error=None)
    return code, d
