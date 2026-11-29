"""Miolo automático: modelos «virtuales» que eligen, para cada pregunta, el modelo real más adecuado.

Cada perfil (Auto, Fast, Think, Code, Research, Consensus) puntúa todos los modelos gratuitos
disponibles según:
  * lo que pide la pregunta: imágenes (visión), tamaño de la conversación (contexto), si es de programación,
    de razonamiento o una consulta sencilla;
  * la capacidad estimada de cada modelo (tamaño, familia) y su especialidad (programación, razonamiento);
  * la velocidad: una estimación inicial por proveedor y nombre que se va corrigiendo con lo que tardan de
    verdad las respuestas de esta web (registro de uso: espera hasta el primer token y tokens por segundo);
  * los cupos: lo que queda del cupo diario, el límite por minuto (para no hacer cola) y los fallos recientes
    (un modelo que acaba de dar «saturado» queda apartado unos minutos).

Devuelve una lista ordenada de candidatos: si el primero falla antes de empezar a responder, se prueba el
siguiente. No es sólo un mecanismo de reserva: la elección se hace para cada pregunta.
"""
import json
import math
import re
import statistics
import threading
import time

import providers

PROFILES = [
    {"id": "auto", "name": "Miolo Auto", "short": "Equilibrio",
     "desc": "Equilibrio general: un modelo rápido para lo sencillo y uno más capaz para lo difícil."},
    {"id": "fast", "name": "Miolo Fast", "short": "Rapidez",
     "desc": "La respuesta más rápida: modelos ligeros y proveedores veloces."},
    {"id": "think", "name": "Miolo Think", "short": "Razonamiento",
     "desc": "El mayor razonamiento: modelos grandes que piensan paso a paso (más lento)."},
    {"id": "code", "name": "Miolo Code", "short": "Programación",
     "desc": "Especializado en programación: modelos que destacan con código."},
    {"id": "research", "name": "Miolo Research", "short": "Investigación",
     "desc": "Busca en internet, contrasta las fuentes y las cita. Gasta búsquedas del cupo mensual."},
    {"id": "consensus", "name": "Miolo Consensus", "short": "Consenso",
     "desc": "Pregunta a tres modelos distintos a la vez y un cuarto redacta la respuesta común, "
             "señalando las discrepancias. Más lento y gasta cuatro consultas."},
]
BY_ID = {p["id"]: p for p in PROFILES}
PREFIX = "auto:"


def profile_of(active):
    """Perfil de un valor de config["active"] («auto:fast») o None."""
    if active and active.startswith(PREFIX):
        return BY_ID.get(active[len(PREFIX):])
    return None


# ------------------------------------------------------------ características de cada modelo
# Capacidad estimada (0-10). Lo primero que coincide manda; si nada coincide, se deduce del tamaño.
QUALITY = [
    (r"gemini-[\d.]+-pro|gemini-pro", 9.5),
    (r"kimi-k3|mistral-large|nemotron-3-ultra|step-5|glm-5(?!\.\d-flash)|deepseek-(v4|r2)", 9.0),
    (r"gpt-oss-120b|qwen3\.\d+-(27|32|72|235)b|gemma-4-31b|nemotron-3\.5-super|gemini-4-", 8.3),
    (r"gemini-[\d.]*-?flash(?!-lite)|gemini-flash-latest|minimax-m3|glm-5\.\d-flash", 8.0),
    (r"flash-lite|gemma-4-26b|gpt-oss-20b|glm-4\.7|llama-3\.3-70b|llama-4-scout|mistral-small|"
     r"qwen2\.5-coder-32b|ernie|nemotron-3\.5-lightning|nemotron-3-nano", 7.0),
    (r"gemma-3-12b|eurollm|apertus|sea-lion|clairic|clef|laguna|flint", 5.5),
    (r"gemma-3-4b|bolt-e4b|granite.*micro|lfm|phonellm|allam|1\.7b|3b-instruct", 3.5),
]
SKIP = re.compile(r"customtools|guard|allam|phonellm|lfm-\d", re.I)  # sin interés para chatear
CODE_STRONG = re.compile(r"coder|codestral|devstral|laguna|qwen.*coder", re.I)
CODE_GOOD = re.compile(r"qwen3|gpt-oss|kimi|glm|minimax|mistral-large|step-|deepseek|gemini-[\d.]+-pro|gemini-pro|"
                       r"nemotron-3-ultra|nemotron-3\.5-super|gemini-[\d.]*-?flash(?!-lite)", re.I)
FAST_NAME = re.compile(r"lite|lightning|bolt|flash|fast|mini|nano|micro|(?<![\d.])(20|4|8|9)b\b|e4b|scout", re.I)
SLOW_NAME = re.compile(r"pro\b|-pro|ultra|large|1t-|550b|kimi|thinking|reasoning|step-5", re.I)
PROV_SPEED = {"gq": 9.0, "gm": 7.0, "cf": 6.5, "nv": 5.0, "or": 4.0}
PROV_BIAS = {"gq": 0.2, "gm": 0.3}  # desempate: proveedores estables y con buen cupo


def quality_of(prov_id, mid, name=""):
    s = f"{mid} {name}".lower().replace(" ", "-")
    for rx, q in QUALITY:
        if re.search(rx, s):
            return q
    if prov_id == "or" and mid == "openrouter/free":
        return 6.0
    sz = providers.param_size(mid) or {}
    tot = sz.get("total") or (sz.get("active") or 0) * 2
    if not tot:
        return 6.0
    return 9.0 if tot >= 200 else 8.0 if tot >= 70 else 7.0 if tot >= 25 else 6.0 if tot >= 10 else 5.0 if tot >= 5 else 3.5


def speed_prior(prov_id, mid):
    s = PROV_SPEED.get(prov_id, 5.0)
    if FAST_NAME.search(mid):
        s += 1.5
    if SLOW_NAME.search(mid):
        s -= 1.5
    return max(1.0, min(10.0, s))


def code_affinity(mid):
    return 2.5 if CODE_STRONG.search(mid) else 1.2 if CODE_GOOD.search(mid) else 0.0


# ------------------------------------------------------------ lo que se aprende del uso real
class Learned:
    """Mediana de espera hasta el 1er token y tokens/s de cada modelo (últimos 7 días, registro de uso)."""

    def __init__(self):
        self.t = 0
        self.data = {}
        self.lock = threading.Lock()

    def get(self, lines_fn):
        with self.lock:
            if time.time() - self.t < 120:
                return self.data
            since = (time.time() - 7 * 86400) * 1000
            acc = {}
            for r in lines_fn():
                if r.get("t", 0) < since or not r.get("ok") or not r.get("ttft") or r.get("kind"):
                    continue
                k = ("local" if r.get("source") == "local" else r.get("cloud") or "or", r.get("selected"))
                a = acc.setdefault(k, {"ttft": [], "tps": []})
                a["ttft"].append(r["ttft"] / 1000)
                gen = (r.get("dur") or 0) - r["ttft"]
                if r.get("completion") and gen > 300:
                    a["tps"].append(r["completion"] / (gen / 1000))
            self.data = {k: {"n": len(v["ttft"]), "ttft": statistics.median(v["ttft"]),
                             "tps": statistics.median(v["tps"]) if v["tps"] else None} for k, v in acc.items()}
            self.t = time.time()
            return self.data


learned = Learned()

# fallos recientes: (proveedor, modelo) -> instante hasta el que se aparta
cooldown = {}
cooldown_lock = threading.Lock()


COOLDOWN_FILE = None  # se guarda en disco para que un reinicio no vuelva a probar lo que ya falló


def load_cooldown(path):
    global COOLDOWN_FILE
    COOLDOWN_FILE = path
    try:
        for k, until in json.loads(path.read_text()).items():
            if until > time.time():
                pid, mid = k.split("|", 1)
                cooldown[(pid, mid)] = until
    except (OSError, ValueError):
        pass


def penalize(prov_id, mid, code):
    secs = 1800 if code == 429 else 86400 if code in (404, 410) else 3600 if code == 403 else 180
    with cooldown_lock:
        now = time.time()
        cooldown[(prov_id, mid)] = now + secs
        for k in [k for k, v in cooldown.items() if v < now]:
            del cooldown[k]
        if COOLDOWN_FILE:
            try:
                COOLDOWN_FILE.write_text(json.dumps({f"{p}|{m}": v for (p, m), v in cooldown.items()}))
            except OSError as e:
                print("router cooldown:", e)


def cooling(prov_id, mid):
    with cooldown_lock:
        return cooldown.get((prov_id, mid), 0) > time.time()


# ------------------------------------------------------------ la pregunta
CODE_RX = re.compile(
    r"```|\b(def|class|function|import|const|let|var|return|public static|#include|SELECT|INSERT|UPDATE)\b|"
    r"traceback|exception|stack ?trace|segfault|\bcompila|python|javascript|typescript|\bjava\b|c\+\+|\bc#|\brust\b|"
    r"\bgolang\b|\bsql\b|regex|expresi[oó]n regular|\bbash\b|\bshell\b|\bscripts?\b|\bprogram(ar|ación|acion|ador)|"
    r"\bc[oó]digo (fuente|en|de programa)|\bfunci[oó]n(es)? (en|de) (python|js|java|c)|\bbug\b|\bdepura|\bhtml\b|\bcss\b|"
    r"\bapi\b|\bjson\b|docker|\bgit\b|algoritmo|\bnode(js)?\b|\breact\b|\.py\b|\.js\b", re.I)
REASON_RX = re.compile(
    r"demuestr|demostrar|paso a paso|razona|calcul|resuelv|ecuaci|integral|derivad|probabilidad|l[oó]gica|"
    r"acertijo|enigma|por qu[eé]|anali[zc]|compar|optimi[zc]|estrategia|planific|ventajas|inconvenientes|"
    r"teorema|f[ií]sica|matem|estad[ií]stic|diseña|arquitectura|prueba que|cu[aá]ntos?\b.*\bsi\b", re.I)


def text_of(m):
    c = m.get("content")
    if isinstance(c, str):
        return c
    return "\n".join(x.get("text", "") for x in (c or []) if x.get("type") == "text")


def analyze(messages, think=False, has_images=False, max_tokens=None):
    users = [m for m in messages if m.get("role") == "user"]
    last = text_of(users[-1]) if users else ""
    chars = sum(len(text_of(m)) for m in messages)
    tokens = int(chars / 3.2) + 600 * sum(1 for m in messages if isinstance(m.get("content"), list)
                                         for x in m["content"] if x.get("type") == "image_url")
    words = len(last.split())
    recent = "\n".join(text_of(m) for m in messages[-3:] if m.get("role") != "system")
    code = bool(CODE_RX.search(last)) or "```" in recent
    reasoning = bool(think or REASON_RX.search(last) or words > 150)
    simple = words <= 14 and not code and not reasoning and tokens < 3000
    a = {"tokens": tokens, "need_ctx": int(tokens * 1.15) + (max_tokens or 2048), "vision": has_images,
         "code": code, "reasoning": reasoning, "simple": simple, "long": tokens > 24000, "think": bool(think)}
    a["category"] = ("imagen" if has_images else "programación" if code else "documento largo" if a["long"]
                     else "razonamiento" if reasoning else "pregunta sencilla" if simple else "general")
    return a


# ------------------------------------------------------------ candidatos
class Ctx:
    """Lo que el enrutador necesita de app.py (se pasa en init para no importar app)."""
    lines = staticmethod(lambda: [])
    daily_count = staticmethod(lambda pid, mid, tz: 0)
    cf_remaining = staticmethod(lambda: None)
    local = staticmethod(lambda: {"ready": False})


def init(lines_fn, daily_count_fn, cf_remaining_fn, local_fn):
    Ctx.lines = staticmethod(lines_fn)
    Ctx.daily_count = staticmethod(daily_count_fn)
    Ctx.cf_remaining = staticmethod(cf_remaining_fn)
    Ctx.local = staticmethod(local_fn)


def quota_left(prov, mid):
    """Fracción del cupo diario que queda (1 = entero; 0 = agotado; None = no se sabe)."""
    try:
        if prov.id == "cf":
            rem = Ctx.cf_remaining()
            return None if rem is None else rem / 10000
        u = prov.usage(mid=mid)
        if u and u.get("limit"):
            return max(0.0, u.get("remaining", u["limit"] - u.get("used", 0)) / u["limit"])
        lim = prov.model_limits(mid).get("rpd")
        if lim:
            return max(0.0, 1 - Ctx.daily_count(prov.id, mid, prov.daily_reset_tz) / lim)
    except Exception as e:
        print("router quota:", type(e).__name__, e)
    return None


def candidates(a):
    """Todos los modelos que pueden contestar a esta pregunta, con sus características."""
    out = []
    stats = learned.get(Ctx.lines)
    for prov in providers.PROVIDERS.values():
        if not prov.available():
            continue
        for m in prov.models():
            mid = m["id"]
            if SKIP.search(mid) or (prov.id == "or" and mid == prov.auto_id):
                continue  # el «automático» de OpenRouter elige a ciegas: sólo como último recurso (ver plan)
            ctxlen = m.get("context") or 32768
            if ctxlen < max(8000, a["need_ctx"]) or (a["vision"] and not m.get("vision")):
                continue
            if cooling(prov.id, mid):
                continue
            left = quota_left(prov, mid)
            if left is not None and left <= 0.01:
                continue
            rpm = prov.rpm(mid)
            wait = rpm.get("free_in") or 0
            sp = speed_prior(prov.id, mid)
            ln = stats.get((prov.id, mid))
            if ln and ln["n"] >= 2:  # corregir con lo medido: segundos para una respuesta de ~400 tokens
                secs = ln["ttft"] + (400 / ln["tps"] if ln.get("tps") else 0)
                meas = max(1.0, min(10.0, 11 - 2.2 * math.log1p(secs)))
                w = min(ln["n"], 8)
                sp = (sp * 2 + meas * w) / (2 + w)
            h = prov.health(mid) if prov.id == "or" else None
            fb = votes_of(prov.prefix + mid)
            out.append({
                "prov": prov, "pid": prov.id, "id": mid, "key": prov.prefix + mid,
                "name": re.sub(r"^Automático \(([^,)]*).*$", r"\1", m.get("name") or mid),
                "provider": prov.name, "context": ctxlen, "vision": bool(m.get("vision")),
                "reasoning": bool(m.get("reasoning")),
                "quality": max(0.0, min(10.0, quality_of(prov.id, mid, m.get("name") or "") + fb["adj"])), "votes": fb,
                "speed": sp, "code": code_affinity(mid), "left": left, "wait": wait,
                "uptime": (h or {}).get("uptime_5m"), "measured": bool(ln and ln["n"] >= 2),
                "scarce": bool(re.search(r"-pro\b|-pro-|gemini-pro", mid)) or (prov.model_limits(mid).get("rpd") or 999) <= 100,
            })
    return out


def score(c, prof, a):
    q, s = c["quality"], c["speed"]
    if prof == "fast":
        v = 0.8 * s + 0.2 * q - (4 if q < 5 else 0)
    elif prof == "think":
        v = 0.85 * q + 0.15 * s + (1.5 if c["reasoning"] else -2)
    elif prof == "code":
        v = 0.7 * q + 0.15 * s + 0.8 * c["code"] + (0.5 if c["reasoning"] and a["reasoning"] else 0)
    elif prof == "research":
        v = 0.65 * q + 0.25 * s + (0.5 if c["context"] >= 128000 else 0) + (0.4 if c["reasoning"] else 0)
    elif prof == "consensus":
        v = 0.75 * q + 0.25 * s
    else:  # auto: lo sencillo, rápido; lo difícil, capaz
        wq = 0.3 if a["simple"] else 0.65 if (a["reasoning"] or a["code"] or a["long"]) else 0.5
        v = wq * q + (1 - wq) * s
        if a["code"]:
            v += 0.6 * c["code"]
        if a["reasoning"] and c["reasoning"]:
            v += 0.6
    # cupos: no gastar lo escaso en preguntas sencillas, ni lo que está casi agotado
    if c["scarce"] and prof not in ("think", "consensus") and not (a["reasoning"] or a["code"]):
        v -= 2.0
    if c["left"] is not None and c["left"] < 0.2:
        v -= (0.2 - c["left"]) * 15
    if c["wait"]:
        v -= min(6, c["wait"] / 5)
    if c["uptime"] is not None and c["uptime"] < 90:
        v -= (90 - c["uptime"]) / 10
    return v + PROV_BIAS.get(c["pid"], 0)


def why(c, prof, a):
    bits = []
    if prof == "fast" or (prof == "auto" and a["simple"]):
        bits.append("de los más rápidos" + (" (medido)" if c["measured"] else ""))
    if prof in ("think", "research", "consensus") or (prof == "auto" and (a["reasoning"] or a["long"])):
        bits.append("de los más capaces")
    if (prof == "code" or a["code"]) and c["code"] >= 1.2:
        bits.append("bueno con código")
    if a["vision"]:
        bits.append("admite imágenes")
    if a["long"]:
        bits.append(f"contexto de {c['context'] // 1000}k")
    if c["left"] is not None:
        bits.append(f"le queda el {round(c['left'] * 100)} % del cupo diario")
    return ", ".join(bits) or "el mejor disponible ahora"


def plan(prof, a, n=5):
    """Lista ordenada de candidatos (el primero es el elegido) para un perfil. Cada uno lleva su motivo."""
    cs = candidates(a)
    for c in cs:
        c["score"] = score(c, prof, a)
    cs.sort(key=lambda c: -c["score"])
    # variedad: si un proveedor falla, el siguiente candidato no debería ser del mismo
    out, per = [], {}
    for c in cs:
        if per.get(c["pid"], 0) >= 2 and len(cs) > n:
            continue
        per[c["pid"]] = per.get(c["pid"], 0) + 1
        c["reason"] = why(c, prof, a)
        out.append(c)
        if len(out) >= n:
            break
    orp = providers.PROVIDERS.get("or:")
    if orp and orp.available() and orp.auto_id and not a["vision"]:
        out.append({"prov": orp, "pid": "or", "id": orp.auto_id, "key": "or:" + orp.auto_id, "name": "Automático de OpenRouter",
                    "provider": orp.name, "reason": "último recurso: cualquier modelo gratuito libre"})
    loc = Ctx.local()
    if loc.get("ready") and not a["vision"] and a["need_ctx"] <= (loc.get("ctx") or 0):
        out.append({"local": True, "pid": "local", "id": loc.get("file"), "key": "local", "name": loc.get("name"),
                    "provider": "Raspberry Pi", "reason": "último recurso: el modelo local"})
    return out


def consensus_members(a, k=3):
    """Tres modelos capaces de proveedores (y familias) distintos, y quién redacta la síntesis."""
    cs = candidates(dict(a, need_ctx=a["need_ctx"]))
    for c in cs:
        c["score"] = score(c, "consensus", a)
    cs.sort(key=lambda c: -c["score"])
    fam = lambda c: re.sub(r"[-_.:/]?(\d+(\.\d+)?[bt]|it|instruct|latest|preview|lite|flash|fast|free).*$", "",
                           c["id"].split("/")[-1].lower())[:8]
    members, provs, fams = [], set(), set()
    for c in cs:
        if c["pid"] in provs or fam(c) in fams:
            continue
        members.append(c)
        provs.add(c["pid"])
        fams.add(fam(c))
        if len(members) >= k:
            break
    for c in cs:  # si no hay tantos proveedores, completar con otros modelos
        if len(members) >= k:
            break
        if c not in members and fam(c) not in fams:
            members.append(c)
            fams.add(fam(c))
    synth = [c for c in cs if c not in members][:3] + members  # redacta otro distinto si puede; si no, uno de ellos
    for c in members + synth:
        c.setdefault("reason", why(c, "consensus", a))
    return members, synth


def public(prof_id):
    p = BY_ID[prof_id]
    return dict(p, key=PREFIX + p["id"])


# última elección de cada usuario (para mostrarla en la cabecera)
last_choice = {}


# ------------------------------------------------------------ vista previa (ventana Modelos)
SAMPLES = [  # tipos de pregunta de ejemplo para enseñar qué elegiría cada perfil ahora mismo
    ("pregunta sencilla", {"simple": True}),
    ("general", {}),
    ("programación", {"code": True}),
    ("razonamiento", {"reasoning": True}),
    ("imagen", {"vision": True}),
    ("documento largo", {"long": True, "tokens": 40000}),
]


def _row(c, prof):
    return {"name": c["name"], "provider": c["provider"], "key": c["key"], "reason": c.get("reason", ""),
            "quality": round(c["quality"], 1) if "quality" in c else None,
            "speed": round(c["speed"], 1) if "speed" in c else None,
            "measured": c.get("measured", False), "left": c.get("left"), "context": c.get("context"),
            "vision": c.get("vision"), "reasoning": c.get("reasoning"), "local": bool(c.get("local")), "votes": c.get("votes"),
            "last_resort": c.get("reason", "").startswith("último recurso")}


def preview(prof, n=4):
    """Para cada tipo de pregunta, los candidatos que elegiría ahora este perfil (en orden)."""
    out = []
    for label, extra in SAMPLES:
        a = {"tokens": 300, "vision": False, "code": False, "reasoning": prof == "think", "simple": False,
             "long": False, "think": prof == "think"}
        a.update(extra)
        a["need_ctx"] = int(a["tokens"] * 1.15) + 2048
        a["category"] = label
        if prof == "consensus":
            members, synth = consensus_members(a)
            rows = [dict(_row(c, prof), role="responde") for c in members] + \
                   ([dict(_row(synth[0], prof), role="redacta", reason="redacta la respuesta común")] if synth else [])
        else:
            rows = [_row(c, prof) for c in plan(prof, a, n=n)]
            rows = [r for r in rows if not r["last_resort"]][:n] or rows[:1]
        out.append({"category": label, "models": rows})
    return out


# ------------------------------------------------------------ valoraciones 👍/👎 de las respuestas
# Cada voto es de una respuesta concreta (usuario|sesión|mensaje), así que se puede cambiar o quitar.
# La nota de capacidad de cada modelo se ajusta con el saldo de votos de todos los usuarios:
#   ajuste = 2 · (👍 − 👎) / (👍 + 👎 + 4)   →  1 voto ≈ ±0,4; 10 a favor ≈ +1,4; nunca más de ±2
FEEDBACK = {"path": None, "votes": {}, "agg": None}
feedback_lock = threading.Lock()


def load_feedback(path):
    FEEDBACK["path"] = path
    try:
        FEEDBACK["votes"] = json.loads(path.read_text()).get("votes", {})
    except (OSError, ValueError):
        FEEDBACK["votes"] = {}


def vote(user, sid, idx, key, rating, category=None):
    vid = f"{user}|{sid}|{idx}"
    with feedback_lock:
        if rating:
            FEEDBACK["votes"][vid] = {"key": key, "r": 1 if rating > 0 else -1, "cat": category, "t": int(time.time() * 1000)}
        else:
            FEEDBACK["votes"].pop(vid, None)
        FEEDBACK["agg"] = None
        if FEEDBACK["path"]:
            tmp = FEEDBACK["path"].with_suffix(".tmp")
            tmp.write_text(json.dumps({"votes": FEEDBACK["votes"]}, ensure_ascii=False, indent=1))
            tmp.replace(FEEDBACK["path"])
    return votes_of(key)


def votes_of(key):
    with feedback_lock:
        if FEEDBACK["agg"] is None:
            agg = {}
            for v in FEEDBACK["votes"].values():
                a = agg.setdefault(v["key"], {"up": 0, "down": 0})
                a["up" if v["r"] > 0 else "down"] += 1
            FEEDBACK["agg"] = agg
        a = dict(FEEDBACK["agg"].get(key) or {"up": 0, "down": 0})
    n = a["up"] + a["down"]
    a["adj"] = round(2 * (a["up"] - a["down"]) / (n + 4), 2) if n else 0.0
    return a
