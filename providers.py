"""Proveedores de modelos gratuitos en la nube (compatibles con la API de OpenAI).

Para añadir un proveedor nuevo:
  1. Crea una subclase de `Provider` con `id`, `prefix`, `name`, `base` y `key_file`.
  2. Implementa `fetch_models()`: devuelve SOLO modelos gratuitos de texto, como diccionarios con
     id, name, context, reasoning, temperature, default_temperature, vision y max_completion.
  3. Ajusta, si hace falta, `build_body()` (parámetros propios), `error_message()`, `retry_body()`,
     `on_error()` (p. ej. ocultar modelos que resultan no ser gratuitos) y `usage()` / `health()`.
  4. Regístralo en `PROVIDERS` al final del archivo.
La clave de API vive en un archivo del servidor (permisos 600) y nunca se envía al navegador.
El modelo activo se guarda en la configuración como "<prefix><id>", p. ej. "or:openrouter/free".
"""
import json
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import keystore  # noqa: E402  (claves: ficheros en el servidor, cifradas con DPAPI en Windows)

KEY_DIR = keystore.KEY_DIR
RETRY_CODES = (408, 429, 500, 502, 503, 504)
UA = {"User-Agent": "Miolo/1.0"}  # identificador propio (algunos cortafuegos bloquean el de Python)  # errores transitorios: se prueba el modelo alternativo


def _read(path):
    return keystore.read(path)


# Usuario de la petición que atiende este hilo: Spark puede tener una cuenta por persona. Sin usuario (tareas de
# fondo), la común. Los hilos que se lancen desde una petición tienen que volver a decirlo con acting().
_who = threading.local()


def act_as(user, admin=False):
    _who.user, _who.admin = user, admin


def acting_user():
    return getattr(_who, "user", None), getattr(_who, "admin", False)


@contextmanager
def acting(user, admin=False):
    prev = acting_user()
    act_as(user, admin)
    try:
        yield
    finally:
        act_as(*prev)


class Provider:
    id = ""            # identificador corto (registro de uso, API)
    prefix = ""        # prefijo en config["active"]
    name = ""          # nombre visible
    base = ""          # URL base compatible con OpenAI (…/chat/completions)
    key_file = None
    rpm_limit = None   # límite conocido de peticiones/minuto (cola local); None = no se conoce
    models_ttl = 3600  # la lista de modelos se renueva cada hora (sólo si alguien usa la web)
    auto_id = None     # modelo «automático» que hace de alternativa si el elegido falla
    daily_reset_tz = "UTC"  # zona horaria en la que se renueva el cupo diario
    title_header = {}  # cabeceras extra
    limits_per_model = False  # True: los límites (por minuto/día) son de cada modelo, no del proveedor
    default_state = "auto"    # estado mientras el administrador no lo cambie (ver STATES)
    limits_url = None         # página del proveedor donde se ven los límites de la cuenta

    def __init__(self, limits_file=None):
        self.cache = {"t": 0, "models": []}
        self.lock = threading.Lock()
        self.sent = deque()  # (instante, modelo) de cada petición enviada desde esta web
        self.sent_lock = threading.Lock()
        self.limits_file = limits_file
        self.limits = {}  # modelo -> {"rpm": n, "rpd": n, "src": "admin" | "auto"}
        if limits_file:
            try:
                self.limits = json.loads(Path(limits_file).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass

    # ---- límites conocidos de cada modelo (los pone el admin o se aprenden de los errores 429)
    def model_limits(self, mid):
        return self.limits.get(mid, {}) if self.limits_per_model else {}

    def set_limits(self, mid, rpm=None, rpd=None, src="admin", tpm=None, otpm=None):
        e = dict(self.limits.get(mid, {}))
        for k, v in (("rpm", rpm), ("rpd", rpd), ("tpm", tpm), ("otpm", otpm)):
            if v is not None:
                if v:
                    e[k] = int(v)
                    e["src_" + k] = src
                else:
                    e.pop(k, None)
                    e.pop("src_" + k, None)
        e.pop("src", None)
        if any(k in e for k in ("rpm", "rpd", "tpm", "otpm")):
            self.limits[mid] = e
        else:
            self.limits.pop(mid, None)
        if self.limits_file:
            try:
                Path(self.limits_file).write_text(json.dumps(self.limits, indent=1), encoding="utf-8")
            except OSError as ex:
                print(f"{self.id} limits:", ex)

    def rpm_limit_for(self, mid):
        return self.model_limits(mid).get("rpm") if self.limits_per_model else self.rpm_limit

    def stream_filter(self, mid=None):
        """Objeto con feed(bytes)->bytes y flush()->bytes para retocar el SSE del proveedor, o None."""
        return None

    # ---- clave y modelos
    def key(self):
        return _read(self.key_file) if self.key_file else None

    def available(self):
        return bool(self.key())

    def fetch_models(self):
        raise NotImplementedError

    def unreachable(self):
        """Motivo por el que ahora no se puede usar (p. ej. un equipo apagado) o None. Se mira antes de preguntar."""
        return None

    def loaded(self, max_age=5):
        """{modelo: ¿está cargado en memoria?} en los proveedores que los cargan al preguntar; None si no se sabe."""
        return None

    def models(self, force=False):
        if not self.available():
            return []
        with self.lock:
            if not force and self.cache["models"] and time.time() - self.cache["t"] < self.models_ttl:
                return self.visible(self.cache["models"])
            try:
                out = self.fetch_models()
            except Exception as e:
                print(f"{self.id} models:", type(e).__name__, getattr(e, "code", ""))
                return self.visible(self.cache["models"])
            self.cache.update(t=time.time(), models=out)
            catalog_record(self, out)
            return self.visible(out)

    def visible(self, models):
        return models

    def find(self, mid):
        """Modelo por id; si no está, se vuelve a pedir la lista (puede ser nuevo)."""
        m = next((x for x in self.models() if x["id"] == mid), None)
        if m is None and self.available():
            m = next((x for x in self.models(force=True) if x["id"] == mid), None)
        return m

    def fallback(self, mid):
        """Candidatos en orden: el elegido y, si está saturado, el automático del proveedor."""
        if self.auto_id and mid != self.auto_id and self.find(self.auto_id):
            return [mid, self.auto_id]
        return [mid, mid]  # sin alternativa: un reintento del mismo

    def auto_name(self):
        m = self.find(self.auto_id) if self.auto_id else None
        return m["name"] if m else self.auto_id

    # ---- límite por minuto (contado por esta web, para todos los usuarios)
    def _recent(self, mid, now):
        while self.sent and now - self.sent[0][0] > 60:
            self.sent.popleft()
        return [t for t, m in self.sent if not self.limits_per_model or m == mid]

    def try_acquire(self, mid=None):
        """Reserva un hueco. 0 si se reservó; si no, los segundos que faltan."""
        now = time.time()
        lim = self.rpm_limit_for(mid)
        with self.sent_lock:
            ts = self._recent(mid, now)
            if not lim or len(ts) < lim:
                self.sent.append((now, mid))
                return 0
            return max(0.5, 60.5 - (now - ts[len(ts) - lim]))

    def rpm(self, mid=None):
        now = time.time()
        lim = self.rpm_limit_for(mid)
        with self.sent_lock:
            ts = self._recent(mid, now)
            n = len(ts)
            free_in = round(60 - (now - ts[n - lim])) + 1 if lim and n >= lim else 0
        return {"used": n, "limit": lim, "free_in": free_in}

    # ---- estadísticas opcionales
    def usage(self, force=False, mid=None):
        """Cupo diario según el propio proveedor ({used, limit, remaining}) o None si no lo informa."""
        return None

    def on_response(self, mid, headers):
        """Se llama con las cabeceras de cada respuesta correcta (p. ej. para leer los límites)."""
        pass

    def health(self, mid):
        return None

    def after_chat(self):
        pass

    # ---- petición
    def build_body(self, model, payload, think):
        body = {k: payload[k] for k in ("messages", "max_tokens", "temperature", "top_p") if payload.get(k) is not None}
        if not model.get("temperature", True):
            body.pop("temperature", None)
        body.update(model=model["id"], stream=True, stream_options={"include_usage": True})
        return body

    def request(self, body):
        return urllib.request.Request(self.base + "/chat/completions", data=json.dumps(body).encode(), headers={
            "Content-Type": "application/json", "Authorization": f"Bearer {self.key()}", **UA, **self.title_header})

    def retry_body(self, body, code, raw):
        """Si un error se arregla cambiando la petición, devuelve el cuerpo corregido."""
        return None

    def on_error(self, mid, code, raw):
        pass

    CTX_ERR = re.compile(r"reduce the length|context length|context window|maximum context|too many tokens|"
                         r"prompt is too long|input is too long|exceeds the (model|maximum)", re.I)

    def error_message(self, raw, code):
        msg = parse_error(raw)[0] or raw[:300]
        if self.CTX_ERR.search(msg or ""):
            return (f"{self.name}: la conversación es demasiado larga para este modelo (no cabe en su contexto). "
                    "Compacta la sesión (Más ▾ → Compactar), empieza una sesión nueva o elige un modelo con más contexto.")
        return f"{self.name}: {msg}"

    def public(self):
        return {"id": self.id, "prefix": self.prefix, "name": self.name, "available": self.available(),
                "rpm_limit": self.rpm_limit, "auto": self.auto_id, "updated": int(self.cache["t"] * 1000),
                "limits_per_model": self.limits_per_model, "limits_url": self.limits_url,
                "limits": self.limits if self.limits_per_model else {}}


def parse_error(raw):
    """(mensaje, código, estado) de un error JSON tipo OpenAI o Google (a veces viene dentro de una lista)."""
    try:
        j = json.loads(raw)
        if isinstance(j, list) and j:
            j = j[0]
        e = j.get("error", j) if isinstance(j, dict) else {}
        if isinstance(e, str):
            return e, None, None
        return e.get("message") or "", e.get("code"), e.get("status")
    except (ValueError, AttributeError):
        return raw[:300], None, None


def is_free_pricing(m):
    pr = m.get("pricing") or {}
    return all(str(pr.get(k, "0")) in ("0", "0.0", "") for k in ("prompt", "completion", "request"))


# ------------------------------------------------------------------ OpenRouter
class OpenRouter(Provider):
    id, prefix, name = "or", "or:", "OpenRouter"
    base = "https://openrouter.ai/api/v1"
    key_file = Path(os.environ.get("OPENROUTER_KEY_FILE", KEY_DIR / "openrouter.key"))
    rpm_limit = 20  # modelos gratuitos (la API no lo informa)
    auto_id = "openrouter/free"
    title_header = {"X-Title": "Miolo"}

    def __init__(self):
        super().__init__()
        self.usage_cache = {"t": 0, "data": None}
        self.health_cache = {}

    def fetch_models(self):
        with urllib.request.urlopen(self.base + "/models", timeout=15) as r:
            data = json.load(r)["data"]
        out = []
        for m in data:
            arch = m.get("architecture") or {}
            if not is_free_pricing(m) or arch.get("output_modalities", ["text"]) != ["text"]:
                continue
            sp = m.get("supported_parameters") or []
            out.append({
                "id": m["id"],
                "name": (m.get("name") or m["id"]).replace(" (free)", ""),
                "context": m.get("context_length"),
                "max_completion": (m.get("top_provider") or {}).get("max_completion_tokens"),
                "reasoning": "reasoning" in sp,
                "temperature": "temperature" in sp,
                "default_temperature": (m.get("default_parameters") or {}).get("temperature"),
                "vision": "image" in (arch.get("input_modalities") or []),
            })
        out.sort(key=lambda x: (x["id"] != self.auto_id, x["name"].lower()))
        for x in out:
            if x["id"] == self.auto_id:
                x["name"] = "Automático (elige un modelo gratuito disponible)"
        return out

    def auto_name(self):
        return "Automático"

    def usage(self, force=False, mid=None):
        """GET /key no consume peticiones. Caché de 60 s."""
        c = self.usage_cache
        if not force and c["data"] and time.time() - c["t"] < 60:
            return c["data"]
        key = self.key()
        if not key:
            return None
        try:
            req = urllib.request.Request(self.base + "/key", headers={"Authorization": f"Bearer {key}"})
            with urllib.request.urlopen(req, timeout=10) as r:
                d = json.load(r)["data"].get("free_model_daily_requests")
            if d and d.get("limit"):
                c.update(t=time.time(), data={"used": int(d.get("used", 0)), "limit": int(d["limit"]),
                                              "remaining": int(d.get("remaining", 0))})
        except Exception as e:
            print("openrouter usage:", type(e).__name__)
            c["t"] = time.time()  # no reintentar en cada sondeo si falla
        return c["data"]

    def after_chat(self):
        """Refrescar el cupo ya y otra vez a los pocos segundos (OpenRouter tarda en contarla)."""
        def run():
            for delay in (1, 6):
                time.sleep(delay)
                self.usage(force=True)
        threading.Thread(target=run, daemon=True).start()

    def _fetch_health(self, mid):
        data = None
        try:
            req = urllib.request.Request(f"{self.base}/models/{urllib.parse.quote(mid, safe='/:')}/endpoints",
                                         headers={"Authorization": f"Bearer {self.key()}"})
            with urllib.request.urlopen(req, timeout=10) as r:
                eps = json.load(r)["data"].get("endpoints") or []
            if eps:
                e = max(eps, key=lambda x: (x.get("uptime_last_5m") or 0, x.get("uptime_last_30m") or 0))
                data = {"provider": e.get("provider_name"), "providers": len(eps),
                        "uptime_5m": e.get("uptime_last_5m"), "uptime_30m": e.get("uptime_last_30m"),
                        "uptime_1d": e.get("uptime_last_1d"),
                        "latency_ms": (e.get("latency_last_30m") or {}).get("p50"),
                        "latency_p90_ms": (e.get("latency_last_30m") or {}).get("p90"),
                        "tps": (e.get("throughput_last_30m") or {}).get("p50"),
                        "max_completion": e.get("max_completion_tokens")}
        except Exception as ex:
            print("openrouter health:", type(ex).__name__)
        self.health_cache[mid] = {"t": time.time(), "data": data, "busy": False}

    def health(self, mid):
        """Estadística pública de OpenRouter (caché 5 min, refresco en segundo plano)."""
        if mid == self.auto_id:
            return None
        c = self.health_cache.get(mid)
        if (not c or time.time() - c["t"] > 300) and not (c or {}).get("busy"):
            self.health_cache.setdefault(mid, {"t": 0, "data": None})["busy"] = True
            threading.Thread(target=self._fetch_health, args=(mid,), daemon=True).start()
        return (c or {}).get("data")

    def build_body(self, model, payload, think):
        body = super().build_body(model, payload, think)
        body.pop("stream_options")
        body["usage"] = {"include": True}
        if model.get("reasoning"):
            body["reasoning"] = {"enabled": bool(think)}
        return body

    def retry_body(self, body, code, raw):
        # algunos modelos no permiten desactivar el razonamiento
        if code == 400 and "reasoning is mandatory" in raw.lower() and "reasoning" in body:
            return {k: v for k, v in body.items() if k != "reasoning"}

    def error_message(self, raw, code):
        msg, c, _ = parse_error(raw)
        try:
            meta = (json.loads(raw).get("error", {}).get("metadata") or {}).get("raw")
        except Exception:
            meta = None
        code = c or code
        if code == 429:
            return ("El modelo gratuito está saturado o se ha alcanzado el límite diario de peticiones gratuitas. "
                    "Prueba otro modelo (o «Automático») o espera un poco.")
        if code in (401, 403):
            return "OpenRouter ha rechazado la clave de API."
        if code == 402:
            return "OpenRouter indica que hace falta saldo: ese modelo ya no es gratuito."
        return f"OpenRouter: {msg or raw[:300]}" + (f" ({str(meta)[:200]})" if meta else "")


# ------------------------------------------------------------- Google Gemini
class Gemini(Provider):
    """Google AI Studio. La clave debe ser de un proyecto SIN facturación: así sólo existe el nivel gratuito
    y Google no puede cobrar nada. La API no dice qué modelos son gratuitos: los que responden
    «limit: 0» se ocultan durante un día (no están en el nivel gratuito)."""
    id, prefix, name = "gm", "gm:", "Google Gemini"
    base = "https://generativelanguage.googleapis.com/v1beta/openai"
    native = "https://generativelanguage.googleapis.com/v1beta"
    key_file = Path(os.environ.get("GEMINI_KEY_FILE", KEY_DIR / "gemini.key"))
    auto_id = "gemini-flash-lite-latest"  # el más ligero y con más cupo gratuito
    daily_reset_tz = "America/Los_Angeles"  # el cupo diario se renueva a medianoche del Pacífico
    # modelos que no son de chat de texto (imágenes, voz, embeddings, tiempo real…)
    SKIP = re.compile(r"embed|tts|image|imagen|veo|lyria|genie|omni|live|audio|transcribe|robotics|"
                      r"computer-use|decision|aqa|learnlm|nano-banana|translate", re.I)
    BLOCK_TTL = 7 * 86400  # modelos retirados (404): se vuelven a probar a la semana
    limits_per_model = True  # cada modelo tiene su cupo gratuito (Google no lo informa por la API)
    limits_url = "https://aistudio.google.com/rate-limit"

    def __init__(self, state_file=None, limits_file=None):
        super().__init__(limits_file)
        self.state_file = state_file
        self.blocked = {}
        if state_file:
            try:
                self.blocked = json.loads(Path(state_file).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass

    def fetch_models(self):
        out, token = [], ""
        for _ in range(10):  # paginación
            url = self.native + "/models?pageSize=1000" + (f"&pageToken={urllib.parse.quote(token)}" if token else "")
            req = urllib.request.Request(url, headers={"x-goog-api-key": self.key()})
            with urllib.request.urlopen(req, timeout=15) as r:
                d = json.load(r)
            for m in d.get("models", []):
                mid = m["name"].removeprefix("models/")
                if "generateContent" not in (m.get("supportedGenerationMethods") or []) or self.SKIP.search(mid):
                    continue
                if not mid.startswith(("gemini", "gemma")):
                    continue
                out.append({
                    "id": mid,
                    "name": m.get("displayName") or mid,
                    "context": m.get("inputTokenLimit"),
                    "max_completion": m.get("outputTokenLimit"),
                    "reasoning": bool(m.get("thinking")),
                    "temperature": True,
                    "default_temperature": m.get("temperature"),
                    "vision": True,  # Gemini y Gemma 3+ aceptan imágenes
                })
            token = d.get("nextPageToken")
            if not token:
                break
        # primero los alias «-latest» (siempre apuntan al modelo vigente), después el resto por nombre
        out.sort(key=lambda x: (not x["id"].endswith("-latest"), "preview" in x["id"], x["name"].lower()))
        for x in out:
            if x["id"] == self.auto_id:
                x["name"] = f"Automático ({x['name']}, el de más cupo)"
        return out

    def visible(self, models):
        now = time.time()
        # «paid»: fuera del plan gratuito (Google respondió «limit: 0»): no se vuelve a ofrecer nunca
        return [m for m in models if self.blocked.get(m["id"]) != "paid"
                and now - float(self.blocked.get(m["id"], 0) or 0) > self.BLOCK_TTL]

    def health(self, mid):
        m = next((x for x in self.cache["models"] if x["id"] == mid), None)
        return {"max_completion": m.get("max_completion")} if m else None

    @staticmethod
    def _gen25(mid):
        return "2.5" in mid

    def build_body(self, model, payload, think):
        body = super().build_body(model, payload, think)
        if model.get("reasoning"):
            mid = model["id"]
            if think:
                # el resumen del razonamiento llega dentro del texto entre <thought>…</thought>
                tc = {"include_thoughts": True}
                if not self._gen25(mid):
                    tc["thinking_level"] = "high"
                body["extra_body"] = {"google": {"thinking_config": tc}}
            else:
                # sólo los 2.5 (no Pro) permiten apagarlo; el resto, lo mínimo
                body["reasoning_effort"] = "none" if self._gen25(mid) and "pro" not in mid else "low"
        return body

    def retry_body(self, body, code, raw):
        if code != 400:
            return None
        if body.get("reasoning_effort") == "none":
            return dict(body, reasoning_effort="low")
        tc = (body.get("extra_body") or {}).get("google", {}).get("thinking_config")
        if tc and "thinking_level" in tc:
            return dict(body, extra_body={"google": {"thinking_config": {"include_thoughts": True}}})
        if "extra_body" in body:
            return {k: v for k, v in body.items() if k != "extra_body"}

    def stream_filter(self, mid=None):
        return ThoughtFilter()

    def on_error(self, mid, code, raw):
        msg = parse_error(raw)[0] or ""
        if code == 429:
            # «… limit: 20, model: …» y, en los detalles, «…PerDay…» o «…PerMinute…»: se aprende el límite
            lim = re.search(r"limit:\s*(\d+)", msg)
            if lim and int(lim.group(1)) > 0:
                kind = "rpd" if re.search(r"PerDay|per day", raw, re.I) else "rpm" if re.search(r"PerMinute|per minute", raw, re.I) else None
                if kind and self.model_limits(mid).get("src_" + kind) != "admin":
                    self.set_limits(mid, **{kind: int(lim.group(1))}, src="auto")
        if (code == 429 and re.search(r"limit:\s*0\b", msg)) or code in (404, 410):
            # fuera del plan gratuito: para siempre; retirado (404): se vuelve a probar a la semana
            self.blocked[mid] = "paid" if code == 429 else time.time()
            if self.state_file:
                try:
                    Path(self.state_file).write_text(json.dumps(self.blocked), encoding="utf-8")
                except OSError:
                    pass

    def error_message(self, raw, code):
        msg, c, status = parse_error(raw)
        code = c if isinstance(c, int) else code
        if code == 429:
            if re.search(r"limit:\s*0\b", msg):
                return "Ese modelo de Google no está incluido en el nivel gratuito; se ha quitado de la lista."
            if re.search(r"per ?day|PerDay", msg, re.I):
                return ("Se ha agotado el cupo diario gratuito de ese modelo de Google. "
                        "Se renueva a las 9:00 (hora de España); mientras, prueba otro modelo.")
            return "El modelo de Google está saturado o se ha superado su límite por minuto. Espera un poco."
        if code in (401, 403) or status in ("PERMISSION_DENIED", "UNAUTHENTICATED"):
            return "Google ha rechazado la clave de API."
        if code == 404:
            return "Google ya no ofrece ese modelo."
        return f"Google: {msg or raw[:300]}"


# ------------------------------------------- catálogo histórico de modelos
# Cada vez que se descarga la lista de un proveedor se apuntan los modelos nuevos (con su fecha) y se marca
# cuáles siguen en la lista. Los que el proveedor deja de ofrecer no se borran: quedan como «no disponible».
CATALOG = {"path": None, "data": {}, "lock": threading.Lock()}
CATALOG_FIELDS = ("name", "context", "max_completion", "reasoning", "vision", "temperature", "default_temperature")


def catalog_load(path):
    CATALOG["path"] = Path(path)
    try:
        CATALOG["data"] = json.loads(CATALOG["path"].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        CATALOG["data"] = {}


def catalog_record(prov, models):
    now = int(time.time() * 1000)
    with CATALOG["lock"]:
        d, keys = CATALOG["data"], set()
        for m in models:
            k = prov.prefix + m["id"]
            keys.add(k)
            e = d.get(k) or {"provider": prov.id, "id": m["id"], "first_seen": now}
            e.update({f: m.get(f) for f in CATALOG_FIELDS}, last_seen=now, listed=True)
            d[k] = e
        for k, e in d.items():
            if e.get("provider") == prov.id and k not in keys:
                e["listed"] = False
        if CATALOG["path"]:
            try:
                tmp = CATALOG["path"].with_suffix(".tmp")
                tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
                tmp.replace(CATALOG["path"])
            except OSError as ex:
                print("catalog:", ex)


def param_size(mid):
    """Tamaño (miles de millones de parámetros) deducido del nombre: «120b-a12b» -> total 120, activos 12 (MoE);
    «1t» -> 1000; «e4b» -> 4 efectivos. None si el nombre no lo dice (p. ej. Gemini)."""
    s = mid.lower().split("/")[-1]
    m = re.search(r"(?<![a-z0-9.])(\d+(?:\.\d+)?)([bt])(?:-a(\d+(?:\.\d+)?)b)?(?![a-z0-9])", s)
    if m:
        total = float(m.group(1)) * (1000 if m.group(2) == "t" else 1)
        return {"total": total, "active": float(m.group(3)) if m.group(3) else None}
    m = re.search(r"(?<![a-z0-9])e(\d+(?:\.\d+)?)b(?![a-z0-9])", s)
    if m:
        return {"total": None, "active": float(m.group(1)), "effective": True}
    return None


def catalog_view():
    """Catálogo para la página de detalles: lo histórico + si cada modelo está disponible ahora."""
    with CATALOG["lock"]:
        items = [dict(e, key=k) for k, e in CATALOG["data"].items()]
    out = []
    for e in items:
        p = by_id(e.get("provider"))
        if not p:
            continue
        vis = {m["id"] for m in p.visible([{"id": e["id"]}])}
        e["available"] = bool(e.get("listed")) and p.available() and e["id"] in vis
        e["auto"] = e["id"] == p.auto_id
        e["size"] = param_size(e["id"]) or param_size((e.get("name") or "").replace(" ", "-"))
        e["limits"] = p.model_limits(e["id"]) if p.limits_per_model else {}
        out.append(e)
    return out


PROVIDERS = {}
EXTERNAL = lambda pid, since_s: 0  # noqa: E731  (app.py: uso de otros equipos con la misma clave desde since_s)
SPENT = lambda pid, since_s: 0  # noqa: E731  (app.py: consultas a ese proveedor desde since_s, de todos los equipos)

# Estado de cada proveedor (lo decide el administrador, para todos): «auto» = Miolo automático puede elegir sus
# modelos; «manual» = sólo si alguien lo elige a mano; «off» = desinstalado: desaparece de toda la app (su clave se
# conserva y se puede volver a instalar).
STATES = ("auto", "manual", "off")
state_file = None
_states = {}
_states_lock = threading.Lock()


def provider_state(pid):
    return _states.get(pid) or default_state(pid)


def default_state(pid):
    p = by_id(pid)
    return p.default_state if p else "auto"


def set_provider_state(pid, st):
    if st not in STATES or not by_id(pid):
        raise ValueError("estado no válido")
    with _states_lock:
        if st == default_state(pid):
            _states.pop(pid, None)
        else:
            _states[pid] = st
        if state_file:
            tmp = Path(str(state_file) + ".tmp")
            tmp.write_text(json.dumps(_states, indent=1), encoding="utf-8")
            os.replace(tmp, state_file)


def installed():
    """Proveedores no desinstalados (los desinstalados no aparecen en ninguna lista)."""
    return [p for p in PROVIDERS.values() if provider_state(p.id) != "off"]


def register(p):
    PROVIDERS[p.prefix] = p
    has_key = p.available  # la comprobación propia de cada proveedor (clave, cuenta…)
    p.available = lambda: provider_state(p.id) != "off" and has_key()  # desinstalado = como si no estuviera
    p.configured = has_key
    p.in_auto = lambda: provider_state(p.id) == "auto"
    return p


# ------------------------------------------------------------------- Groq
def _dur(s):
    """«2m59.56s», «7.66s», «120ms» -> segundos."""
    tot = 0.0
    for n, u in re.findall(r"([\d.]+)(ms|h|m|s)", s or ""):
        tot += float(n) * {"ms": 0.001, "s": 1, "m": 60, "h": 3600}[u]
    return tot


class Groq(Provider):
    """GroqCloud: modelos abiertos muy rápidos. En el plan gratuito (sin tarjeta) todo es gratis y no se puede
    cobrar nada. Cada respuesta trae en cabeceras el límite diario del modelo y lo que queda."""
    id, prefix, name = "gq", "gq:", "Groq"
    base = "https://api.groq.com/openai/v1"
    key_file = Path(os.environ.get("GROQ_KEY_FILE", KEY_DIR / "groq.key"))
    auto_id = None  # se elige al leer la lista (AUTO_PREF)
    limits_per_model = True
    limits_url = "https://console.groq.com/settings/limits"
    SKIP = re.compile(r"whisper|tts|orpheus|playai|guard|distil-whisper|safeguard", re.I)
    REASON = re.compile(r"gpt-oss|qwen3|qwq|deepseek-r1|magistral|kimi-k2-thinking", re.I)
    VISION = re.compile(r"llama-4|vision|scout|maverick", re.I)

    def __init__(self, limits_file=None):
        super().__init__(limits_file)
        self.live = {}  # modelo -> {"limit", "remaining", "t", "reset_s"} leído de las cabeceras

    AUTO_PREF = ("llama-3.1-8b-instant", "openai/gpt-oss-20b", "openai/gpt-oss-120b")  # rápidos y con mucho cupo

    def fetch_models(self):
        req = urllib.request.Request(self.base + "/models", headers={"Authorization": f"Bearer {self.key()}", **UA})
        with urllib.request.urlopen(req, timeout=15) as r:
            data = json.load(r).get("data", [])
        out = []
        for m in data:
            mid = m["id"]
            if m.get("active") is False or self.SKIP.search(mid) or m.get("output_modalities", ["text"]) != ["text"]:
                continue
            feats = m.get("supported_features")
            out.append({
                "id": mid,
                "name": (m.get("name") or self.pretty(mid)).split("/")[-1],
                "context": m.get("context_window") or m.get("context_length"),
                "max_completion": m.get("max_completion_tokens") or m.get("max_output_length"),
                "reasoning": "reasoning" in feats if feats is not None else bool(self.REASON.search(mid)),
                "temperature": "temperature" in (m.get("supported_sampling_parameters") or ["temperature"]),
                "default_temperature": None,
                "vision": "image" in m["input_modalities"] if m.get("input_modalities") else bool(self.VISION.search(mid)),
            })
        ids = {x["id"] for x in out}
        self.auto_id = next((p for p in self.AUTO_PREF if p in ids), None)
        out.sort(key=lambda x: (x["id"] != self.auto_id, x["name"].lower()))
        for x in out:
            if x["id"] == self.auto_id:
                x["name"] = f"Automático ({x['name']}, rápido y con cupo)"
        return out

    @staticmethod
    def pretty(mid):
        n = mid.split("/")[-1].replace("-", " ")
        n = re.sub(r"\b(\d+)b\b", lambda k: k.group(1) + "B", n)
        n = re.sub(r"\b(llama|qwen|gemma|mistral|kimi|deepseek|allam|compound)", lambda k: k.group(1).capitalize(), n, flags=re.I)
        return n.replace("gpt oss", "GPT-OSS").replace("instruct", "Instruct").replace("instant", "Instant").replace("versatile", "Versatile")

    def build_body(self, model, payload, think):
        body = super().build_body(model, payload, think)
        mid = model["id"]
        if "max_tokens" in body:  # Groq usa el nombre nuevo
            body["max_completion_tokens"] = body.pop("max_tokens")
        if model.get("reasoning"):
            if re.search(r"gpt-oss", mid, re.I):
                body["reasoning_effort"] = "high" if think else "low"  # no se puede apagar
                body["include_reasoning"] = True
            else:
                if re.search(r"qwen3", mid, re.I) and not think:
                    body["reasoning_effort"] = "none"
                if think or not re.search(r"qwen3", mid, re.I):
                    body["reasoning_format"] = "parsed"  # el razonamiento llega aparte, en delta.reasoning
        return body

    def retry_body(self, body, code, raw):
        if code != 400:
            return None
        for k in ("reasoning_effort", "include_reasoning", "reasoning_format"):
            if k in body and (k in raw or k.split("_")[0] in raw.lower()):
                return {kk: v for kk, v in body.items() if kk != k}

    def on_response(self, mid, headers):
        try:
            lim, rem = headers.get("x-ratelimit-limit-requests"), headers.get("x-ratelimit-remaining-requests")
            if lim and rem is not None:
                self.live[mid] = {"limit": int(lim), "remaining": int(rem), "t": time.time(),
                                  "reset_s": _dur(headers.get("x-ratelimit-reset-requests"))}
                cur = self.model_limits(mid)
                tpm = headers.get("x-ratelimit-limit-tokens")
                new = {}
                if cur.get("rpd") != int(lim) and cur.get("src_rpd") != "admin":
                    new["rpd"] = int(lim)
                if tpm and cur.get("tpm") != int(tpm):
                    new["tpm"] = int(tpm)
                if new:
                    self.set_limits(mid, **new, src="auto")
        except (TypeError, ValueError):
            pass

    def usage(self, force=False, mid=None):
        e = self.live.get(mid)
        if not e:
            return None
        # el cupo se recupera poco a poco: estimar lo recuperado desde la última respuesta
        rem = e["remaining"]
        if e["reset_s"] > 0 and e["limit"] > rem:
            rem = min(e["limit"], rem + int((time.time() - e["t"]) / e["reset_s"] * (e["limit"] - e["remaining"])))
        return {"used": e["limit"] - rem, "limit": e["limit"], "remaining": rem, "account": True, "rolling": True}

    def on_error(self, mid, code, raw):
        if code != 429:
            return
        msg = parse_error(raw)[0] or ""
        for kind, pat in (("rpm", r"requests per minute \(RPM\): Limit (\d+)"), ("rpd", r"requests per day \(RPD\): Limit (\d+)"),
                          ("otpm", r"output tokens per minute \(OTPM\): Limit (\d+)"), ("tpm", r"\(TPM\): Limit (\d+)")):
            k = re.search(pat, msg)
            if k and self.model_limits(mid).get("src_" + kind) != "admin":
                self.set_limits(mid, **{kind: int(k.group(1))}, src="auto")

    def error_message(self, raw, code):
        msg, c, _ = parse_error(raw)
        wait = re.search(r"try again in ([\dhms.]+)", msg)
        wait = f" Habrá cupo en unos {max(1, round(_dur(wait.group(1))))} s." if wait else ""
        lim = re.search(r"Limit (\d+)", msg)
        lim = int(lim.group(1)) if lim else None
        if code in (413, 429) and "OTPM" in msg:
            return (f"Ese modelo de Groq sólo puede generar {lim or 'unos pocos'} tokens por minuto en el plan gratuito. "
                    f"Baja «Máx. tokens por respuesta» o elige otro modelo.{wait}")
        if code in (413, 429) and ("TPM" in msg or "tokens per minute" in msg):
            return (f"La pregunta (con el historial y los adjuntos) supera los {lim or ''} tokens por minuto que admite ese modelo de Groq "
                    f"en el plan gratuito. Usa un modelo de Google para textos largos o compacta la conversación.{wait}")
        if code == 429:
            if "per day" in msg:
                return "Se ha agotado el cupo diario gratuito de ese modelo en Groq. Prueba otro modelo o espera."
            return "El modelo de Groq está saturado o se ha superado su límite por minuto. Espera un poco."
        if code in (401, 403):
            return "Groq ha rechazado la clave de API."
        if self.CTX_ERR.search(msg or ""):
            return Provider.error_message(self, raw, code)
        if code == 413 or "too large" in msg.lower():
            return "La pregunta (con el historial y los adjuntos) supera el límite de tokens de ese modelo en Groq."
        if code == 404:
            return "Groq ya no ofrece ese modelo."
        return f"Groq: {msg or raw[:300]}"


# ------------------------------------------------------------ NVIDIA NIM
class Nvidia(Provider):
    """build.nvidia.com: modelos abiertos grandes (DeepSeek, Qwen, Llama, Kimi…) gratis para prototipos,
    ~40 peticiones/minuto. La lista no trae metadatos (contexto, visión…): se deducen del nombre y los modelos
    que fallan con 404 (retirados) se ocultan durante un día."""
    id, prefix, name = "nv", "nv:", "NVIDIA NIM"
    base = "https://integrate.api.nvidia.com/v1"
    key_file = Path(os.environ.get("NVIDIA_KEY_FILE", KEY_DIR / "nvidia.key"))
    rpm_limit = 40  # para toda la cuenta
    limits_url = "https://build.nvidia.com/settings/api-keys"
    # rápidos y fiables (probado 2026-11-28: Super VL ~1 s, Ultra ~3 s)
    AUTO_PREF = ("nvidia/nemotron-3.5-super-vl-120b-a12b", "nvidia/nemotron-3-ultra-550b-a55b",
                 "meta/llama-3.3-70b-instruct")
    SKIP = re.compile(r"embed|rerank|retriev|guard|safety|clip|parse|ocr|asr|tts|whisper|reward|nemoretriever|"
                      r"paligemma|deplot|kosmos|fuyu|neva|vila|cosmos|starcoder|codegemma|bge|nv-embed|arctic-embed|"
                      r"riva|audio|speech|translate|detector|content-safety|topic-control|jailbreak|pii|"
                      r"grounding|segment|image|flux|stable|sdxl|video|usdcode|ising|base$", re.I)
    REASON = re.compile(r"deepseek|qwq|qwen3|thinking|reasoning|nemotron(?!.*bolt)|gpt-oss|magistral|kimi|"
                        r"mistral-large-4|minimax|step-|glm", re.I)
    VISION = re.compile(r"vision|-vl\b|-vl-|vlm|omni|llama-4|gemma-3|phi-4-multimodal|mistral-small-3\.[12]|kimi-k2\.5", re.I)
    BLOCK_TTL = 86400

    def __init__(self, state_file=None):
        super().__init__()
        self.state_file = state_file
        self.blocked = {}
        if state_file:
            try:
                self.blocked = json.loads(Path(state_file).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass

    def fetch_models(self):
        req = urllib.request.Request(self.base + "/models", headers={"Authorization": f"Bearer {self.key()}", **UA})
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.load(r).get("data", [])
        out = []
        for m in data:
            mid = m["id"]
            if self.SKIP.search(mid):
                continue
            out.append({"id": mid, "name": self.pretty(mid), "context": 131072, "max_completion": None,
                        "reasoning": bool(self.REASON.search(mid)), "temperature": True,
                        "default_temperature": None, "vision": bool(self.VISION.search(mid))})
        ids = {x["id"] for x in out}
        self.auto_id = next((p for p in self.AUTO_PREF if p in ids), None)
        out.sort(key=lambda x: (x["id"] != self.auto_id, x["name"].lower()))
        for x in out:
            if x["id"] == self.auto_id:
                x["name"] = f"Automático ({x['name']}, rápido)"
        return out

    @staticmethod
    def pretty(mid):
        n = mid.partition("/")[2] or mid
        n = re.sub(r"-(\d+(?:\.\d+)?[bt])-(a\d+b)\b", r" \1-\2", n)  # 120b-a12b -> «120B-A12B»
        out = []
        for w in re.split(r"[-_ ]", n):
            if w.lower() in ("it", "instruct"):
                continue
            out.append(w.upper() if any(c.isdigit() for c in w) and re.search(r"[a-z]", w) or w.lower() in ("vl", "glm", "xs", "r1")
                       else w.capitalize() if w.isalpha() else w)
        return " ".join(out).replace("Minimax", "MiniMax")

    def visible(self, models):
        now = time.time()
        return [m for m in models if now - self.blocked.get(m["id"], 0) > self.BLOCK_TTL]

    def build_body(self, model, payload, think):
        body = super().build_body(model, payload, think)
        mid = model["id"]
        if model.get("reasoning") and not think:
            # probado: los Nemotron 3.x/3.5 lo apagan con enable_thinking=false (no con «detailed thinking off»);
            # Mistral Large 4 y Step 5 razonan siempre (lo ignoran). Si un modelo lo rechaza, se reintenta sin él.
            if re.search(r"gpt-oss", mid, re.I):
                body["reasoning_effort"] = "low"
            else:
                body["chat_template_kwargs"] = {"enable_thinking": False, "thinking": False}
        return body

    def retry_body(self, body, code, raw):
        if code in (400, 422):
            for k in ("chat_template_kwargs", "reasoning_effort", "stream_options"):
                if k in body:
                    return {kk: v for kk, v in body.items() if kk != k}

    def stream_filter(self, mid=None):
        return ModelNameFilter(mid)  # NVIDIA devuelve nombres internos («private/nvidia/…»)

    def on_error(self, mid, code, raw):
        if code in (404, 410) or (code == 400 and re.search(r"not found|does not exist|deprecated|end of life", raw, re.I)):
            self.blocked[mid] = time.time()
            if self.state_file:
                try:
                    Path(self.state_file).write_text(json.dumps(self.blocked), encoding="utf-8")
                except OSError:
                    pass

    def error_message(self, raw, code):
        msg, c, _ = parse_error(raw)
        if not msg:
            try:
                msg = json.loads(raw).get("detail") or ""
            except (ValueError, AttributeError):
                msg = raw[:300]
        if code == 429:
            return "NVIDIA: se ha superado el límite (unas 40 consultas por minuto) o el modelo está saturado. Espera un poco."
        if code in (401, 403):
            return "NVIDIA ha rechazado la clave de API (o la cuenta no tiene acceso a ese modelo)."
        if code == 402:
            return "NVIDIA pide créditos o pago para ese modelo; elige otro."
        if code in (404, 410):
            return "NVIDIA ya no ofrece ese modelo; se ha quitado de la lista."
        return f"NVIDIA: {msg or raw[:300]}"


class ModelNameFilter:
    """Pone en cada fragmento el id del modelo pedido en lugar del nombre interno del proveedor."""

    def __init__(self, mid):
        self.mid, self.buf = mid, b""

    def _line(self, ln):
        if not self.mid or not ln.startswith(b"data: {"):
            return ln
        try:
            j = json.loads(ln[6:])
        except ValueError:
            return ln
        if "model" in j:
            j["model"] = self.mid
        return b"data: " + json.dumps(j, ensure_ascii=False).encode()

    def feed(self, chunk):
        self.buf += chunk
        *lines, self.buf = self.buf.split(b"\n")
        return b"".join(self._line(ln) + b"\n" for ln in lines)

    def flush(self):
        out, self.buf = (self._line(self.buf) if self.buf else b""), b""
        return out


class ThoughtFilter:
    """Gemini manda el resumen del razonamiento en el texto, entre <thought> y </thought>.
    Lo pasa a `reasoning_content` (como llama.cpp) y quita las firmas internas (thought_signature)."""
    OPEN, CLOSE = "<thought>", "</thought>"

    def __init__(self):
        self.buf = b""
        self.inside = False
        self.hold = ""  # posible etiqueta partida entre dos fragmentos

    def _split(self, text):
        text = self.hold + text
        self.hold = ""
        content = reasoning = ""
        while text:
            tag = self.CLOSE if self.inside else self.OPEN
            i = text.find(tag)
            if i < 0:
                # guardar un final que pueda ser el principio de la etiqueta
                k = next((n for n in range(min(len(tag) - 1, len(text)), 0, -1) if tag.startswith(text[-n:])), 0)
                part, self.hold = (text[:-k], text[-k:]) if k else (text, "")
                if self.inside:
                    reasoning += part
                else:
                    content += part
                break
            if self.inside:
                reasoning += text[:i]
            else:
                content += text[:i]
            text = text[i + len(tag):]
            self.inside = not self.inside
            if not self.inside:
                text = text.lstrip("\n")
        return content, reasoning

    def _line(self, ln):
        if not ln.startswith(b"data: ") or ln.startswith(b"data: [DONE]"):
            return ln
        try:
            j = json.loads(ln[6:])
        except ValueError:
            return ln
        u = j.get("usage") or {}
        if u.get("total_tokens") and u.get("prompt_tokens") is not None and u.get("completion_tokens") is not None:
            # Gemini no separa los tokens de razonamiento: son la diferencia y se cobran (cuentan) como salida
            th = u["total_tokens"] - u["prompt_tokens"] - u["completion_tokens"]
            if th > 0:
                u["completion_tokens"] += th
                u.setdefault("completion_tokens_details", {})["reasoning_tokens"] = th
        for ch in j.get("choices") or []:
            d = ch.get("delta") or {}
            d.pop("extra_content", None)
            if isinstance(d.get("content"), str):
                c, r = self._split(d["content"])
                d["content"] = c
                if r:
                    d["reasoning_content"] = r
        return b"data: " + json.dumps(j, ensure_ascii=False).encode()

    def feed(self, chunk):
        self.buf += chunk
        *lines, self.buf = self.buf.split(b"\n")
        return b"".join(self._line(ln) + b"\n" for ln in lines)

    def flush(self):
        out, self.buf = (self._line(self.buf) if self.buf else b""), b""
        return out

# ------------------------------------------------------------ Cloudflare Workers AI
class CloudflareError(Exception):
    def __init__(self, msg, code=None, status=None):
        super().__init__(msg)
        self.code, self.status = code, status


class Cloudflare(Provider):
    """Workers AI (plan Free, sin tarjeta): 10.000 «neuronas» al día para TODO (chat, dictado, voz e imágenes),
    compartidas por todos los usuarios. Se renuevan a las 00:00 UTC; al agotarse, las peticiones fallan (código
    3036) y no se cobra nada. Algunos modelos exigen el plan de pago aunque queden neuronas (código 5035): se ocultan."""
    id, prefix, name = "cf", "cf:", "Cloudflare"
    key_file = Path(os.environ.get("CLOUDFLARE_KEY_FILE", KEY_DIR / "cloudflare.key"))
    account_file = Path(os.environ.get("CLOUDFLARE_ACCOUNT_FILE", KEY_DIR / "cloudflare.account"))
    rpm_limit = 300
    limits_url = "https://dash.cloudflare.com/?to=/:account/ai/workers-ai"
    # modelos que exigen Workers Paid (documentación de precios, 2026-11)
    PAID = re.compile(r"kimi-k2\.[67]|glm-5\.|deepseek-v4|inkling", re.I)
    AUTO_PREF = ("@cf/meta/llama-3.3-70b-instruct-fp8-fast", "@cf/openai/gpt-oss-20b", "@cf/openai/gpt-oss-120b",
                 "@cf/meta/llama-3.1-8b-instruct-fast")
    REASON = re.compile(r"gpt-oss|qwq|qwen3|deepseek-r1|thinking|magistral|glm-4\.[5-9]|kimi", re.I)
    VISION = re.compile(r"vision|llama-4|gemma-3|mistral-small-3\.1|-vl", re.I)
    STT_MODEL = "@cf/openai/whisper-large-v3-turbo"
    IMAGE_MODEL = "@cf/black-forest-labs/flux-1-schnell"
    TTS_MODEL = "@cf/deepgram/aura-2-es"
    TTS_VOICES = ("aquila", "carina", "diana", "javier", "alvaro", "celeste", "estrella", "selena", "nestor", "sirio")
    SKIP = re.compile(r"guard|lora|safety", re.I)  # filtros de seguridad y variantes LoRA: no son modelos de chat
    BLOCK_TTL = 86400

    def __init__(self, state_file=None):
        super().__init__()
        self.state_file = state_file
        self.blocked = {}
        if state_file:
            try:
                self.blocked = json.loads(Path(state_file).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass

    def account(self):
        a = _read(self.account_file)
        return a if a and re.fullmatch(r"[0-9a-f]{32}", a) else None

    def available(self):
        return bool(self.key() and self.account())

    @property
    def api(self):
        return f"https://api.cloudflare.com/client/v4/accounts/{self.account()}/ai"

    @property
    def base(self):
        return self.api + "/v1"

    def _get(self, url, timeout=20):
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {self.key()}", **UA})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)

    @staticmethod
    def _props(m):
        out = {}
        for p in m.get("properties") or []:
            if isinstance(p, dict) and p.get("property_id"):
                out[p["property_id"]] = p.get("value")
        return out

    def fetch_models(self):
        items, page = [], 1
        while page <= 5:
            j = self._get(f"{self.api}/models/search?task={urllib.parse.quote('Text Generation')}&per_page=100&page={page}")
            res = j.get("result") or []
            items += res
            if len(res) < 100:
                break
            page += 1
        out = []
        for m in items:
            mid = m.get("name") or ""
            props = self._props(m)
            if not mid.startswith("@") or self.PAID.search(mid) or self.SKIP.search(mid):
                continue
            if str(props.get("require_workers_paid", "")).lower() == "true" or str(props.get("partner", "")).lower() == "true":
                continue  # exigen el plan de pago (o son de socios): nunca se usan
            ctx = props.get("context_window") or props.get("max_input_tokens")
            try:
                ctx = int(ctx) if ctx else None
            except (TypeError, ValueError):
                ctx = None
            short = mid.split("/")[-1]
            out.append({
                "id": mid,
                "name": self.pretty(short),
                "context": ctx,
                "max_completion": None,
                "reasoning": str(props["reasoning"]).lower() == "true" if "reasoning" in props else bool(self.REASON.search(mid)),
                "vision": str(props["vision"]).lower() == "true" if "vision" in props else bool(self.VISION.search(mid)),
                "description": (m.get("description") or "")[:300],
                "temperature": True, "default_temperature": None,
                "beta": str(props.get("beta", "")).lower() == "true",
                "developer": mid.split("/")[1] if mid.count("/") >= 2 else None,
            })
        ids = {x["id"] for x in out}
        self.auto_id = next((p for p in self.AUTO_PREF if p in ids), None)
        out.sort(key=lambda x: (x["id"] != self.auto_id, x["name"].lower()))
        for x in out:
            if x["id"] == self.auto_id:
                x["name"] = f"Automático ({x['name']})"
        return out

    @staticmethod
    def pretty(short):
        n = re.sub(r"-(fp8|awq|int8|fast)\b", lambda k: " " + k.group(1).upper() if k.group(1) == "fast" else "", short)
        n = n.replace("-instruct", " Instruct").replace("-it", "").replace("-", " ")
        n = re.sub(r"\b(\d+(?:\.\d+)?)b\b", lambda k: k.group(1) + "B", n)
        n = re.sub(r"\b(llama|qwen\w*|gemma|mistral|deepseek|phi|hermes|granite|kimi|glm)", lambda k: k.group(1).capitalize(), n, flags=re.I)
        n = n.replace("gpt oss", "GPT-OSS").replace("Qwq", "QwQ").replace(" FAST", " Fast").strip()
        fix = {"glm": "GLM", "eurollm": "EuroLLM", "phonellm": "PhoneLLM", "sea": "SEA", "lion": "LION", "omni": "Omni",
               "flash": "Flash", "micro": "Micro", "vision": "Vision", "coder": "Coder", "small": "Small", "scout": "Scout",
               "mini": "Mini", "alpha": "Alpha", "apertus": "Apertus", "clef": "Clef", "clairic": "Clairic", "granite": "Granite"}
        n = " ".join(fix.get(w.lower(), w.upper() if re.fullmatch(r"a\d+b|\d+e|h", w) else w) for w in n.split())
        return n

    def visible(self, models):
        now = time.time()
        return [m for m in models if now - self.blocked.get(m["id"], 0) > self.BLOCK_TTL]

    def build_body(self, model, payload, think):
        body = super().build_body(model, payload, think)
        if "max_tokens" not in body:
            # sin máximo, Workers AI corta en 256 tokens (probado 2026-12-01): pedir lo que quepa en el contexto
            ctx = model.get("context") or 32768
            used = int(sum(len(json.dumps(m.get("content"), ensure_ascii=False)) for m in body.get("messages", [])) / 3) + 256
            body["max_tokens"] = max(1024, min(model.get("max_completion") or 16384, 16384, ctx - used))
        if model.get("reasoning"):  # probado 2026-11-29
            if "gpt-oss" in model["id"]:  # gpt-oss siempre razona: «Pensar» elige cuánto
                body["reasoning_effort"] = "high" if think else "low"
            elif not think:  # Qwen3.x, GLM, Gemma 4…: se apaga con la plantilla
                body["chat_template_kwargs"] = {"enable_thinking": False}
        return body

    def on_error(self, mid, code, raw):
        msg, ecode = self.cf_error(raw)
        if ecode == 5035 or code in (404, 410):  # exige plan de pago o retirado: se oculta un día
            self.blocked[mid] = time.time()
            if self.state_file:
                try:
                    Path(self.state_file).write_text(json.dumps(self.blocked), encoding="utf-8")
                except OSError:
                    pass

    @staticmethod
    def cf_error(raw):
        """(mensaje, código) de un error de Cloudflare ({errors:[{code,message}]}) o tipo OpenAI."""
        try:
            j = json.loads(raw)
            e = (j.get("errors") or [None])[0] if isinstance(j, dict) else None
            if isinstance(e, dict):
                return e.get("message") or "", e.get("code")
            m, c, _ = parse_error(raw)
            return m, c
        except (ValueError, AttributeError, TypeError):
            return (raw or "")[:300], None

    FRIENDLY = {3036: "Se ha agotado el cupo gratuito diario de Cloudflare (10.000 neuronas para todos los usuarios, "
                      "compartidas entre chat, dictado, voz e imágenes). Se renueva a la 1:00 (hora peninsular; 2:00 en verano).",
                5035: "Este modelo de Cloudflare exige el plan de pago: se ha ocultado de la lista.",
                3040: "Cloudflare está saturado en este momento. Prueba de nuevo en unos segundos."}

    def error_message(self, raw, code):
        msg, ecode = self.cf_error(raw)
        try:
            ecode = int(ecode)
        except (TypeError, ValueError):
            pass
        return "Cloudflare: " + (self.FRIENDLY.get(ecode) or msg or (raw or "")[:300])

    def run(self, model, payload, timeout=120):
        """Ejecuta un modelo de Workers AI (/ai/run). Devuelve (content_type, bytes). Lanza CloudflareError."""
        req = urllib.request.Request(f"{self.api}/run/{model}", data=json.dumps(payload).encode(), headers={
            "Content-Type": "application/json", "Authorization": f"Bearer {self.key()}", **UA})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.headers.get("Content-Type", ""), r.read()
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", "replace")
            raise CloudflareError(self.error_message(raw, e.code), self.cf_error(raw)[1], e.code)
        except (urllib.error.URLError, TimeoutError) as e:
            raise CloudflareError(f"Cloudflare no responde ({type(e).__name__}).")

    def run_json(self, model, payload, timeout=120):
        ctype, raw = self.run(model, payload, timeout)
        if "json" not in ctype:
            return {"_binary": raw, "_type": ctype}
        j = json.loads(raw)
        return j.get("result", j) if isinstance(j, dict) else j



# ------------------------------------------------------------------- Kilo
class Kilo(Provider):
    """Kilo AI Gateway: pasarela compatible con OpenAI que da acceso ANÓNIMO (sin clave ni cuenta) a unos
    pocos modelos gratuitos (Nemotron de NVIDIA, ERNIE…). Límite: 200 consultas por hora y por IP, es decir,
    para toda esta web. Sirve de reserva en Miolo automático (cupo aparte del de NVIDIA). Sólo se usan los
    modelos marcados como gratuitos: sin clave, los de pago no se pueden usar (ni cobrar)."""
    id, prefix, name = "kl", "kl:", "Kilo"
    base = "https://api.kilo.ai/api/gateway"
    limits_url = "https://kilo.ai/docs/gateway/usage-and-billing"
    HOURLY = 200
    SKIP_IDS = {"kilo-auto/free", "openrouter/free"}  # enrutadores a ciegas (y lentos)

    def __init__(self):
        super().__init__()
        self.hour = deque()  # instantes de las peticiones de la última hora
        self.hour_lock = threading.Lock()
        self.blocked_until = 0  # si Kilo responde 429, no se usa hasta esta hora

    def available(self):
        return True  # no hace falta clave

    def fetch_models(self):
        with urllib.request.urlopen(urllib.request.Request(self.base + "/models", headers=UA), timeout=15) as r:
            data = json.load(r).get("data", [])
        out = []
        for m in data:
            arch = m.get("architecture") or {}
            if not m.get("isFree") or m["id"] in self.SKIP_IDS or arch.get("output_modalities", ["text"]) != ["text"]:
                continue
            sp = m.get("supported_parameters") or []
            out.append({
                "id": m["id"],
                "name": re.sub(r"\s*\((free|Free)\)", "", (m.get("name") or m["id"]).split(": ", 1)[-1]),
                "context": m.get("context_length"),
                "max_completion": (m.get("top_provider") or {}).get("max_completion_tokens"),
                "reasoning": "reasoning" in sp,
                "temperature": "temperature" in sp,
                "default_temperature": None,
                "vision": "image" in (arch.get("input_modalities") or []),
            })
        out.sort(key=lambda x: x["name"].lower())
        return out

    def _hour_used(self, now):
        while self.hour and now - self.hour[0] > 3600:
            self.hour.popleft()
        return len(self.hour)

    def try_acquire(self, mid=None):
        # sin cola: esperar hasta una hora no tiene sentido. Miolo automático ya lo evita al ver el cupo agotado
        # (usage); si alguien lo elige a mano, Kilo responde 429 y se explica.
        with self.hour_lock:
            self._hour_used(time.time())
            self.hour.append(time.time())
        return 0

    def usage(self, force=False, mid=None):
        now = time.time()
        with self.hour_lock:
            used = self._hour_used(now)
        try:
            used += EXTERNAL(self.id, now - 3600)  # otros equipos con la misma clave
        except Exception:
            pass
        if now < self.blocked_until:
            used = self.HOURLY
        return {"used": used, "limit": self.HOURLY, "remaining": max(0, self.HOURLY - used), "hourly": True, "rolling": True}

    def build_body(self, model, payload, think):
        body = super().build_body(model, payload, think)
        if model.get("reasoning"):
            body["reasoning"] = {"enabled": bool(think)}
        return body

    def request(self, body):
        return urllib.request.Request(self.base + "/chat/completions", data=json.dumps(body).encode(),
                                      headers={"Content-Type": "application/json", **UA})

    def retry_body(self, body, code, raw):
        if code in (400, 422):
            for k in ("reasoning", "stream_options"):
                if k in body:
                    return {kk: v for kk, v in body.items() if kk != k}

    def on_error(self, mid, code, raw):
        if code == 429 and re.search(r"per hour|rate limit", raw, re.I) and not re.search(r"upstream|provider", raw, re.I):
            self.blocked_until = time.time() + 600  # cupo de la hora agotado: 10 min de descanso

    def error_message(self, raw, code):
        msg = parse_error(raw)[0] or raw[:300]
        if code == 429:
            return "Kilo: se ha alcanzado el límite gratuito (200 consultas por hora para toda esta web) o el modelo está saturado. Espera un poco."
        if code in (401, 402, 403):
            return "Kilo: ese modelo ya no es gratuito (sin clave sólo se pueden usar los gratuitos)."
        if code == 404:
            return "Kilo ya no ofrece ese modelo."
        if self.CTX_ERR.search(msg or ""):
            return Provider.error_message(self, raw, code)
        return f"Kilo: {msg}"


# ------------------------------------------------------------------- Merge Gateway
class MergeFilter:
    """Merge manda el razonamiento (cuando lo hay) en delta.thinking: se pasa a reasoning_content."""
    def __init__(self):
        self.buf = b""

    @staticmethod
    def _line(ln):
        if not ln.startswith(b"data: {") or b'"thinking":"' not in ln.replace(b" ", b""):
            return ln
        try:
            j = json.loads(ln[6:])
        except ValueError:
            return ln
        for ch in j.get("choices") or []:
            d = ch.get("delta") or {}
            if d.get("thinking"):
                d["reasoning_content"] = d.pop("thinking")
        return b"data: " + json.dumps(j, ensure_ascii=False).encode()

    def feed(self, chunk):
        self.buf += chunk
        *lines, self.buf = self.buf.split(b"\n")
        return b"".join(self._line(ln) + b"\n" for ln in lines)

    def flush(self):
        out, self.buf = (self._line(self.buf) if self.buf else b""), b""
        return out


class Merge(Provider):
    """Merge Gateway (plan Free, sin tarjeta): 15 consultas AL DÍA para toda la cuenta (es decir, para toda esta web)
    con sus modelos «starter» (Gemini 2.5 Flash-Lite, GPT-5 Nano, Amazon Nova Micro…). Con la clave del plan Free la
    lista de modelos sólo trae esos; si trajera muchos (la cuenta pasó a un plan de pago) no se usa ninguno, para no
    gastar. Cada respuesta trae en cabeceras el cupo que queda; el día se renueva a las 00:00 UTC."""
    id, prefix, name = "mr", "mr:", "Merge"
    base = "https://api-gateway.merge.dev/v1"
    key_file = Path(os.environ.get("MERGE_KEY_FILE", KEY_DIR / "merge.key"))
    limits_url = "https://docs.merge.dev/merge-gateway/cost/pricing"
    DAILY = 15
    MAX_FREE_MODELS = 12  # más que esto = no es la lista del plan Free

    def __init__(self):
        super().__init__()
        self.live = None  # {"limit", "remaining", "reset", "credit"} de las cabeceras de la última respuesta
        self.blocked_until = 0  # cupo diario agotado (429): hasta la medianoche UTC
        self.hidden = set()  # modelos que Merge ha rechazado por no ser del plan Free

    @staticmethod
    def _next_midnight_utc():
        return (int(time.time()) // 86400 + 1) * 86400

    def fetch_models(self):
        req = urllib.request.Request(self.base + "/models?limit=500", headers={"Authorization": f"Bearer {self.key()}", **UA})
        with urllib.request.urlopen(req, timeout=15) as r:
            data = json.load(r).get("data", [])
        if len(data) > self.MAX_FREE_MODELS:
            print(f"merge: la clave ve {len(data)} modelos; no parece el plan Free y no se usa ninguno")
            return []
        out = []
        for m in data:
            vends = [v for v in (m.get("vendors") or {}).values() if v.get("availability_status", "available") == "available"]
            if m.get("availability_status", "available") != "available" or m.get("access_required") or not vends:
                continue
            caps = [v.get("capabilities") or {} for v in vends]
            if not any("text" in (c.get("output") or []) and c.get("streaming", True) for c in caps):
                continue
            out.append({
                "id": m["model"],
                "name": m.get("display_name") or m["model"].split("/")[-1],
                "context": max(v.get("context_window") or 0 for v in vends) or None,
                "max_completion": max(v.get("max_output_tokens") or 0 for v in vends) or None,
                "reasoning": any(c.get("supports_reasoning") for c in caps),
                "temperature": not re.search(r"gpt-5", m["model"]),  # los GPT-5 no admiten temperatura
                "default_temperature": None,
                "vision": any("image" in (c.get("input") or []) for c in caps),
            })
        out.sort(key=lambda x: x["name"].lower())
        return out

    def visible(self, models):
        return [m for m in models if m["id"] not in self.hidden]

    def stream_filter(self, mid=None):
        return MergeFilter()

    def build_body(self, model, payload, think):
        body = super().build_body(model, payload, think)
        if model.get("reasoning"):
            if re.search(r"gpt-5", model["id"]):
                body["reasoning_effort"] = "medium" if think else "minimal"  # no se puede apagar del todo
            else:
                body["reasoning_effort"] = "medium" if think else "none"
        return body

    def retry_body(self, body, code, raw):
        if code in (400, 422):
            for k in ("reasoning_effort", "stream_options", "temperature"):
                if k in body and k.split("_")[0] in raw.lower():
                    return {kk: v for kk, v in body.items() if kk != k}

    def on_response(self, mid, headers):
        try:
            lim, rem = headers.get("x-ratelimit-limit"), headers.get("x-ratelimit-remaining")
            if lim and rem is not None:
                self.live = {"limit": int(lim), "remaining": int(rem), "t": time.time(),
                             "reset": int(headers.get("x-ratelimit-reset") or self._next_midnight_utc()),
                             "credit": headers.get("x-credit-balance-usd")}
        except (TypeError, ValueError):
            pass

    def usage(self, force=False, mid=None):
        now = time.time()
        if now < self.blocked_until:
            return {"used": self.DAILY, "limit": self.DAILY, "remaining": 0, "tz": "UTC"}
        e = self.live
        if e and now < e["reset"]:  # lo último que dijo Merge (vale para todos los equipos con esta clave)
            return {"used": e["limit"] - e["remaining"], "limit": e["limit"], "remaining": e["remaining"],
                    "tz": "UTC", "credit": e.get("credit")}
        try:  # sin respuesta de hoy: lo contado (este equipo y los demás con la misma clave)
            used = SPENT(self.id, (int(now) // 86400) * 86400)
        except Exception:
            used = 0
        return {"used": min(used, self.DAILY), "limit": self.DAILY, "remaining": max(0, self.DAILY - used), "tz": "UTC"}

    def on_error(self, mid, code, raw):
        c = parse_error(raw)[1] or ""
        if code == 429 and (c == "free_tier_daily_limit" or "daily" in raw.lower()):
            self.blocked_until = self._next_midnight_utc()
        elif code == 403 and (c == "free_tier_model_not_allowed" or "not_allowed" in raw):
            self.hidden.add(mid)

    def error_message(self, raw, code):
        msg, c, _ = parse_error(raw)
        if code == 429:
            if c == "free_tier_daily_limit" or "daily" in (msg or "").lower():
                return "Merge: se han gastado las 15 consultas gratuitas de hoy (para toda esta web). Se renuevan a medianoche (hora UTC)."
            return "Merge: el modelo está saturado o hay demasiadas peticiones. Espera un poco."
        if code == 403:
            return "Merge: ese modelo no está en el plan gratuito."
        if code == 401:
            return "Merge ha rechazado la clave de API."
        if code == 402:
            return "Merge: se ha agotado el crédito de la cuenta."
        if code == 404:
            return "Merge ya no ofrece ese modelo."
        if self.CTX_ERR.search(msg or ""):
            return Provider.error_message(self, raw, code)
        return f"Merge: {msg or raw[:300]}"


class SparkConn:
    """Una forma concreta de llegar a Spark (dirección, tipo y cuenta), con su lista de modelos y su estado."""
    def __init__(self, mode, kind, url, key, via=None):
        if url and not via and kind in ("openwebui", "ollama"):
            url = re.sub(r"/(api|v1)$", "", url)  # a veces se copia con la dirección
        self.mode, self.kind, self.url, self.key, self.via = mode, kind, url, key, via
        self.cache = {"t": 0, "models": []}
        self.lock = threading.Lock()
        self.retry_at = 0
        self.error = None    # por qué falló la última consulta de la lista
        self.ps = (0, None)  # (instante, qué modelos están cargados)
        self.info = {}       # lo que dice de su Spark el servidor Miolo (sólo en modo «server»)

    @property
    def base(self):
        if self.via:
            return self.url + "/api/share/spark"
        if self.kind == "openwebui":
            return self.url + "/api"
        return self.url if re.search(r"/v\d+$", self.url) else self.url + "/v1"

    def headers(self):
        h = {"Content-Type": "application/json", "X-LLM": "1", **UA}
        if self.via:
            h["Authorization"] = f"Miolo-Device {self.via['token']}"
        elif self.key:
            h["Authorization"] = f"Bearer {self.key}"
        return h

    def get(self, url, body=None, timeout=10):
        data = None if body is None else json.dumps(body).encode()
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=self.headers()), timeout=timeout) as r:
            return json.load(r)


class Spark(Provider):
    """Spark: un equipo propio que sirve modelos con Open WebUI, con Ollama o con otro servidor compatible con OpenAI.
    No es este equipo: las notas 🔒 no se le envían. Puede estar apagado, así que se comprueba antes de preguntar y
    empieza en «sólo a mano». La configuración (nombre, tipo, modelos…) está en data/spark.json; la dirección y las
    claves, con las demás claves, nunca en el código. Cuentas (ver conn()):
      own     la propia: en el servidor, la clave que ha puesto cada persona (spark-users/<usuario>.key) con la
              dirección del administrador; en el escritorio, la dirección y la clave de ese equipo (conexión directa)
      shared  la común del servidor (spark.key), si el administrador la deja usar
      server  escritorio sin cuenta propia, o que no llega a Spark: a través de su servidor Miolo (`via`)"""
    id, prefix = "sp", "sp:"
    key_file = Path(os.environ.get("SPARK_KEY_FILE", KEY_DIR / "spark.key"))
    url_file = Path(os.environ.get("SPARK_URL_FILE", KEY_DIR / "spark.url"))
    users_dir = KEY_DIR / "spark-users"
    default_state = "manual"
    models_ttl = 600
    CONNECT = 4   # segundos para saber si está encendido
    RETRY = 30    # si no responde, no se vuelve a pedir la lista hasta pasados estos segundos
    KINDS = {"openwebui": "Open WebUI", "ollama": "Ollama", "openai": "compatible con OpenAI"}
    CONF = {"name": "Spark", "kind": "openwebui", "shared": True, "hidden": [], "members": [], "synth": None, "classifier": None}

    def __init__(self, conf_file=None):
        self.conns, self.none = {}, SparkConn(None, None, None, None)
        super().__init__()
        self.conf_file = conf_file
        self.conf = dict(self.CONF)
        self.topics = {}           # (modelo, texto) -> ¿médica?
        self.reach = {}            # dirección -> (instante, ¿responde?)
        self.desktop = False
        self.via = lambda: None    # escritorio (app.py): {url, token, user} del servidor Miolo con el que está conectado
        try:
            self.conf.update(json.loads(Path(conf_file).read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            pass

    # ---- configuración
    def save_conf(self, **new):
        self.conf = {**self.conf, **{k: v for k, v in new.items() if k in self.CONF}}
        tmp = Path(self.conf_file).with_suffix(".tmp")
        tmp.write_text(json.dumps(self.conf, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.conf_file)

    @staticmethod
    def clean_url(u):
        """Dirección sin la barra final; None si no es válida."""
        u = (u or "").strip().rstrip("/")
        return u if re.match(r"https?://[^/\s?#@]+(/[^\s?#]*)?$", u) else None

    def url(self):
        return self.clean_url(_read(self.url_file))

    def user_key(self, user):
        return self.users_dir / f"{user}.key"

    def conn(self):
        """La conexión de quien pregunta, o None si no tiene ninguna."""
        url, kind = self.url(), self.conf["kind"]
        key, free = self.key(), kind != "openwebui"  # Ollama y otros pueden no pedir clave
        if self.desktop:
            v = self.via()
            if url and (key or free) and (not v or self._reach(url, wait=False)):
                return self._conn("own", kind, url, key)
            return self._conn("server", "openwebui", v["url"], v["user"], v) if v else None
        if not url:
            return None
        user, admin = acting_user()
        own = _read(self.user_key(user)) if user else None
        if own:
            return self._conn("own", kind, url, own)
        if (key or free) and (self.conf["shared"] or admin or not user):
            return self._conn("shared", kind, url, key)
        return None

    def _conn(self, *a):
        c = self.conns.get(a[:4])
        if c is None:
            c = self.conns.setdefault(a[:4], SparkConn(*a))
        if len(a) > 4:
            c.via = a[4]  # la sesión del equipo puede haber cambiado
        return c

    @property
    def cache(self):
        return (self.conn() or self.none).cache

    @cache.setter
    def cache(self, v):
        pass  # cada conexión tiene la suya

    @property
    def name(self):
        c = self.conn() if self.desktop else None
        return (c.info.get("name") if c and c.mode == "server" else None) or self.conf["name"]

    def _reach(self, url, max_age=RETRY, wait=True):
        """¿Responde esa dirección? wait=False: contesta con lo último que se sabe y lo comprueba aparte."""
        t, ok = self.reach.get(url, (0, False))
        if t and not wait and time.time() - t > max_age:
            self.reach[url] = (time.time(), ok)
            threading.Thread(target=self._reach, args=(url, -1), daemon=True).start()
        elif time.time() - t > max_age:
            u = urllib.parse.urlsplit(url)
            try:
                socket.create_connection((u.hostname, u.port or (443 if u.scheme == "https" else 80)), self.CONNECT).close()
                ok = True
            except (OSError, ValueError):
                ok = False
            self.reach[url] = (time.time(), ok)
        return ok

    def available(self):
        c = self.conn()
        return bool(c) and (c.mode != "server" or bool(self._list(c)))

    def unreachable(self):
        c = self.conn()
        if not c or c.mode == "server" or self._reach(c.url, 0):  # en modo «server» lo comprueba el servidor
            return None
        if self.via():
            return None  # el escritorio no llega a Spark: a partir de ahora, a través del servidor
        return f"{self.name} no responde: puede estar apagado o sin conexión. Prueba más tarde o elige otro modelo."

    def public(self):
        c = self.conn()
        return dict(super().public(), conn=self.describe(c), consensus=self.consensus())

    def describe(self, c):
        if not c:
            return None
        if c.mode == "server":
            return {"mode": "server", "account": c.info.get("mode") or "shared"}
        return {"mode": "direct" if self.desktop else "web", "account": "own" if c.mode == "own" else "shared"}

    def consensus(self):
        """Modelos que responden en Spark Consensus y cuál redacta (vacío: los elige Miolo)."""
        c = self.conn() if self.desktop else None
        d = c.info if c and c.mode == "server" else self.conf
        return {"members": d.get("members") or [], "synth": d.get("synth")}

    def info(self):
        """Para el escritorio que usa Spark a través de este servidor."""
        c = self.conn()
        return {"name": self.conf["name"], "kind": self.conf["kind"], "url": self.url(), "mode": c.mode if c else None,
                "classifier": self.conf["classifier"], **self.consensus()}

    # ---- ¿pregunta médica? (opcional: con un modelo ligero, cuando las palabras no lo dejan claro)
    CLASSIFY_WAIT = 8  # segundos: cargar un modelo pequeño lleva unos 3; si tarda más, se decide sólo por las palabras
    # elegir una categoría: con «responde sí o no», los modelos muy pequeños tienden a contestar a la propia pregunta
    CLASSIFY = "Eres un clasificador de textos. No respondas a la pregunta: di sólo su categoría, SALUD u OTRO."
    CLASSIFY_EX = [("¿Qué hago si me he torcido el tobillo?", "SALUD"), ("¿Cómo arreglo un grifo que gotea?", "OTRO"),
                   ("No duermo bien desde hace semanas", "SALUD"), ("¿Cuál es la capital de Francia?", "OTRO"),
                   ("¿Qué comida evito si tengo el azúcar alto?", "SALUD"), ("Mi ordenador tiene un virus", "OTRO")]

    def classify(self, texts):
        """True / False según el modelo elegido en la configuración, o None si no hay o no contesta a tiempo.
        texts: las últimas preguntas; la última es la que se clasifica."""
        c = self.conn()
        texts = [t if len(t) < 900 else t[:450] + " … " + t[-450:] for t in texts[-2:] if t.strip()]
        if not c or not texts:
            return None
        try:
            if c.mode == "server":  # lo decide el servidor, con su configuración
                return c.get(c.base + "/classify", {"texts": texts}, self.CLASSIFY_WAIT + 2).get("medical") if c.info.get("classifier") else None
            mid = self.conf["classifier"]
            m = next((x for x in self._list(c) if x["id"] == mid), None)  # vale aunque esté oculto en la lista
            if not m or not self._reach(c.url, wait=False):
                return None
            k = (mid, *texts)
            if k not in self.topics:
                q = texts[-1] if len(texts) == 1 else f"{texts[1]} (sigue a: {texts[0][:300]})" if len(texts[1].split()) <= 14 else texts[1]
                form = lambda t: {"role": "user", "content": f"Texto: «{t}»\nCategoría (SALUD u OTRO):"}
                msgs = [{"role": "system", "content": self.CLASSIFY}]
                for t, cat in self.CLASSIFY_EX:
                    msgs += [form(t), {"role": "assistant", "content": cat}]
                body = self.build_body(m, {"messages": msgs + [form(q)], "max_tokens": 5, "temperature": 0}, False)
                body.pop("stream_options", None)
                d = c.get(c.base + "/chat/completions", dict(body, stream=False), self.CLASSIFY_WAIT)
                w = re.sub(r"\W", "", d["choices"][0]["message"].get("content") or "").lower()
                if not w:
                    return None
                if len(self.topics) > 500:
                    self.topics.clear()
                self.topics[k] = w.startswith("salud")
            return self.topics[k]
        except Exception as e:  # sin respuesta, deciden las palabras
            print("sp classify:", type(e).__name__, getattr(e, "code", ""))
            return None

    # ---- modelos
    def models(self, force=False):
        c = self.conn() if self.available() else None
        return self.visible(self._list(c, force)) if c else []

    def visible(self, models):
        c = self.conn()
        hidden = self.conf["hidden"] if not (c and c.mode == "server") else ()  # el servidor ya los ha quitado
        return [m for m in models if m["id"] not in hidden]

    def loaded(self, max_age=5):
        c = self.conn()
        if not c or c.kind == "openai":
            return None
        t, state = c.ps
        if time.time() - t < max_age:
            return state
        state = None
        if self.models() and time.time() >= c.retry_at:
            try:
                if c.mode == "server":
                    state = c.get(c.base + "/loaded", {}, 4)["loaded"]
                else:
                    on = {m["model"] for m in c.get(c.url + ("/ollama" if c.kind == "openwebui" else "") + "/api/ps", timeout=4)["models"]}
                    state = {m["id"]: m["ollama"] in on for m in self.models() if m.get("ollama")}
            except Exception as e:  # no es imprescindible (y Open WebUI puede reservarlo a sus administradores)
                print("sp loaded:", type(e).__name__, getattr(e, "code", ""))
        c.ps = (time.time(), state)
        return state

    def refresh(self):
        """«Actualizar lista»: consulta ya, aunque acabe de fallar. Devuelve el motivo si no se puede, o None."""
        self.reach.clear()
        c = self.conn()
        if not c:
            return "Falta la clave de Spark: no hay ninguna que puedas usar."
        self._list(c, True, now=True)
        return c.error

    def _list(self, c, force=False, now=False):
        """force: aunque la lista sea reciente. now: además, sin la espera que sigue a un fallo."""
        with c.lock:
            if now:
                c.retry_at = 0
            fresh = c.cache["models"] and not force and time.time() - c.cache["t"] < (60 if c.mode == "server" else self.models_ttl)
            if fresh or time.time() < c.retry_at:  # apagado: no hacer esperar a cada página que pide la lista
                return c.cache["models"]
            c.error = None
            try:
                out = self.fetch_from(c, now)
                if not out and c.mode != "server":  # en modo «server», el motivo lo da el servidor
                    c.error = self.NO_MODELS
            except Exception as e:
                print("sp models:", type(e).__name__, getattr(e, "code", ""))
                out, c.error = None, self.explain(e, c)
            if not out:
                c.retry_at = time.time() + self.RETRY
            if out is not None:
                c.cache.update(t=time.time(), models=out)
                if self.desktop or c.mode == "shared":  # los de una cuenta personal no van al catálogo de todos
                    catalog_record(self, out)
            return c.cache["models"]

    def fetch_models(self):
        return self.fetch_from(self.conn())

    def fetch_from(self, c, now=False):
        if c.mode == "server":
            d = c.get(c.base + "/models", {"force": now}, 20 if now else 8)  # now: el servidor también vuelve a consultar
            c.info, c.error = d.get("info") or {}, d.get("error")
            return d["models"]
        if not self._reach(c.url, 5):
            raise ConnectionError("no responde")
        model = lambda mid, name, ctx, caps, ollama=None: {
            "id": mid, "name": name, "context": ctx, "max_completion": None, "reasoning": "thinking" in caps, "temperature": True,
            "default_temperature": None, "vision": "vision" in caps, "ollama": ollama}  # ollama: su nombre allí, para saber si está cargado
        out = []
        if c.kind == "openwebui":
            for m in c.get(c.base + "/models").get("data", []):
                o = m.get("ollama") or {}
                caps = o.get("capabilities") or ["completion"]
                if "completion" in caps and not m.get("arena"):  # los de «embeddings» no conversan
                    out.append(model(m["id"], m.get("name") or m["id"], (o.get("details") or {}).get("context_length"), caps, o.get("model")))
        elif c.kind == "ollama":
            def show(m):
                try:
                    d = c.get(c.url + "/api/show", {"model": m["model"]})
                except (OSError, ValueError):
                    d = {}
                caps = d.get("capabilities") or ["completion"]
                ctx = next((v for k, v in (d.get("model_info") or {}).items() if k.endswith(".context_length")), None)
                return model(m["model"], m.get("name") or m["model"], ctx, caps, m["model"]) if "completion" in caps else None
            with ThreadPoolExecutor(4) as ex:
                out = [m for m in ex.map(show, c.get(c.url + "/api/tags").get("models", [])) if m]
        else:
            for m in c.get(c.base + "/models").get("data", []):
                if not re.search(r"embed|rerank|whisper", m["id"], re.I):
                    ctx = m.get("max_model_len") or m.get("context_length") or m.get("max_context_length") or (m.get("meta") or {}).get("n_ctx")
                    out.append(model(m["id"], m.get("name") or m["id"], ctx, ()))
        out.sort(key=lambda x: x["name"].lower())
        return out

    NO_REACH = ("No se llega a esa dirección: revisa que esté bien escrita, que el equipo esté encendido "
                "y que haya conexión (por ejemplo, Tailscale activado).")
    NO_MODELS = "La conexión funciona, pero esa cuenta no ve ningún modelo: hay que darle acceso en el servidor de Spark."

    def explain(self, e, c):
        """Por qué ha fallado la consulta de la lista, para quien la ha pedido."""
        code = e.code if isinstance(e, urllib.error.HTTPError) else None
        if c.mode == "server":
            return self.error_message("", code) if code else "No se llega a tu servidor Miolo: revisa la conexión."
        if code in (401, 403):
            return f"El equipo responde, pero rechaza la clave (error {code}). " + (
                "Tiene que revisarla el administrador." if c.mode == "shared" else
                "Comprueba que esté bien copiada, que siga siendo válida y que esa cuenta tenga permiso para usar claves de API.")
        if code:
            return f"El equipo responde con un error {code}: puede que el tipo de servidor no sea {self.KINDS[c.kind]}."
        if isinstance(e, (ValueError, KeyError, TypeError, AttributeError)):
            return f"El equipo responde, pero no parece {self.KINDS[c.kind]}: revisa el tipo de servidor y la dirección."
        if not self._reach(c.url):
            return self.NO_REACH
        return f"No se pudo completar la conexión ({type(e).__name__})."

    def test(self, kind, url, key):
        """«Probar conexión»: {ok, message, models}. Dice qué falla: la dirección, la clave o el tipo de servidor."""
        url = self.clean_url(url)
        if not url:
            return {"ok": False, "message": "La dirección no es válida: escríbela entera, con http:// o https:// y el puerto."}
        if not self._reach(url, 0):
            return {"ok": False, "message": self.NO_REACH}
        if kind == "openwebui" and not key:
            return {"ok": False, "message": "El equipo responde. Falta la clave de API de Open WebUI."}
        c = SparkConn("own", kind, url, key)
        try:
            models = self.fetch_from(c)
        except Exception as e:
            return {"ok": False, "message": self.explain(e, c)}
        if not models:
            return {"ok": False, "message": self.NO_MODELS}
        return {"ok": True, "message": f"Conexión correcta: {len(models)} modelo{'s' if len(models) != 1 else ''}.",
                "models": [{"id": m["id"], "name": m["name"]} for m in models]}

    # ---- petición
    def build_body(self, model, payload, think):
        body = super().build_body(model, payload, think)
        c = self.conn() or self.none
        if model.get("reasoning"):
            if c.kind == "openwebui":
                body["params"] = {"think": bool(think)}  # opción de Ollama; Open WebUI ignora «think» fuera de params
            elif c.kind == "ollama" and not think:
                body["reasoning_effort"] = "none"        # sin decir nada, los modelos que razonan lo hacen
        return body

    def retry_body(self, body, code, raw):
        if code == 400 and "reasoning_effort" in body:  # versiones de Ollama que no conocen «none»
            return {k: v for k, v in body.items() if k != "reasoning_effort"}
        return None

    def request(self, body):
        c = self.conn() or self.none
        if not c.url:
            raise ConnectionError("sin configurar")
        return urllib.request.Request(c.base + "/chat/completions", data=json.dumps(body).encode(), headers=c.headers())

    def error_message(self, raw, code):
        c = self.conn() or self.none
        if c.mode == "server":  # el servidor ya lo explica
            return ("El servidor ha cerrado la sesión de este equipo: vuelve a entrar en «Servidor y cuenta»." if code == 401
                    else parse_error(raw)[0] or f"{self.name}: el servidor respondió {code}.")
        try:
            d = json.loads(raw).get("detail")  # errores de Open WebUI: {"detail": "…"}
        except (ValueError, AttributeError):
            d = None
        if code in (401, 403):
            return (f"{self.name} ha rechazado tu clave o tu cuenta no puede usar este modelo: revísalo en Menú → Configuración → {self.name}."
                    if c.mode == "own" else f"{self.name} ha rechazado la clave: el administrador tiene que revisarla.")
        return super().error_message(d if isinstance(d, str) else raw, code)


def init(data_dir):
    global state_file
    state_file = Path(data_dir) / "providers.json"
    try:
        loaded = json.loads(state_file.read_text(encoding="utf-8"))
        _states.update({k: v for k, v in loaded.items() if v in STATES})
    except (OSError, ValueError):
        pass
    catalog_load(Path(data_dir) / "model_catalog.json")
    register(OpenRouter())
    register(Gemini(state_file=Path(data_dir) / "gemini_blocked.json",
                    limits_file=Path(data_dir) / "gemini_limits.json"))
    register(Groq(limits_file=Path(data_dir) / "groq_limits.json"))
    register(Nvidia(state_file=Path(data_dir) / "nvidia_blocked.json"))
    register(Cloudflare(state_file=Path(data_dir) / "cloudflare_blocked.json"))
    register(Kilo())
    register(Merge())
    register(Spark(conf_file=Path(data_dir) / "spark.json"))


def of(active):
    """(proveedor, id del modelo) para un valor de config["active"]; (None, None) si es el modelo local."""
    for pre, p in PROVIDERS.items():
        if active and active.startswith(pre):
            return p, active[len(pre):]
    return None, None


def by_id(pid):
    return next((p for p in PROVIDERS.values() if p.id == pid), None)
