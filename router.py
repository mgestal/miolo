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
import datetime
import json
import math
import re
import statistics
import threading
import time
from zoneinfo import ZoneInfo

import keystore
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
    {"id": "consensus", "name": "Miolo Consensus", "short": "Consenso", "consensus": True,
     "desc": "Pregunta a tres modelos distintos a la vez y un cuarto redacta la respuesta común, "
             "señalando las discrepancias. Más lento y gasta cuatro consultas."},
    {"id": "mynetwork", "name": "Miolo MyNetwork", "short": "En casa", "home": True,
     "desc": "Sólo los modelos de casa que escojas: los equipos que comparten su modelo con este servidor y el del "
             "propio servidor. Nunca usa la nube."},
    {"id": "spark", "name": "Spark Auto", "short": "Spark", "only": "sp",
     "desc": "Elige en cada pregunta entre los modelos de Spark. Nunca usa otros proveedores."},
    {"id": "spark-consensus", "name": "Spark Consensus", "short": "Spark", "only": "sp", "consensus": True,
     "desc": "Pregunta a la vez a varios modelos de Spark y uno redacta la respuesta común, señalando las discrepancias. "
             "Más lento. Nunca usa otros proveedores."},
]
HOME = "mynetwork"  # el único perfil que usa los equipos de casa (y nunca la nube)
BY_ID = {p["id"]: p for p in PROFILES}
PREFIX = "auto:"


def profile_of(active):
    """Perfil de un valor de config["active"] («auto:fast») o None."""
    if active and active.startswith(PREFIX):
        return BY_ID.get(active[len(PREFIX):])
    return None


def usable(p):
    """Los perfiles de un solo proveedor («only») existen mientras ese proveedor esté configurado e instalado."""
    prov = providers.by_id(p["only"]) if p.get("only") else None
    return not p.get("only") or bool(prov and prov.available())


# ------------------------------------------------------------ características de cada modelo
# Capacidad estimada (0-10). Lo primero que coincide manda; si nada coincide, se deduce del tamaño.
QUALITY = [  # (expresión sobre el nombre, nota, descripción legible para la página de detalles)
    (r"gemini-[\d.]+-pro|gemini-pro", 9.0, "Gemini Pro (2.5, 3.x)"),
    (r"gemini-4-", 9.0, "Gemini 4"),
    (r"kimi-k3", 8.8, "Kimi K3"),
    (r"glm-5(?!\.\d-flash)|deepseek-(v4|r2)", 8.3, "GLM 5, DeepSeek V4/R2"),
    (r"ernie-5|minimax-m3|step-5|glm-5\.\d-flash", 8.0, "ERNIE 5, MiniMax M3, Step 5, GLM 5.x Flash"),
    (r"mistral-large|gemini-[\d.]*-?flash(?!-lite)|gemini-flash-latest", 7.8, "Mistral Large, Gemini Flash"),
    (r"qwen3\.\d+-(27|32|72|235)b", 7.5, "Qwen3.x de 27B o más"),
    (r"nemotron-3\.5-super|nemotron-3-ultra", 6.8, "Nemotron 3.5 Super y Nemotron 3 Ultra"),
    (r"flash-lite|gpt-oss-120b|glm-4\.7|llama-3\.3-70b|llama-4-scout|mistral-small|qwen2\.5-coder-32b", 6.5,
     "Gemini Flash-Lite, GPT-OSS 120B, GLM 4.7, Llama 3.3 70B y 4 Scout, Mistral Small, Qwen2.5 Coder"),
    (r"nemotron-3\.5-lightning|nemotron-3-nano|gemma-4-(26|31)b|gpt-oss-20b", 6.0,
     "Nemotron Lightning y Nano, Gemma 4 26B/31B, GPT-OSS 20B"),
    (r"gemma-3-12b|eurollm|apertus|sea-lion|clairic|clef|laguna|flint", 5.0, "Modelos de 8–12B (Gemma 3 12B, EuroLLM, Apertus…)"),
    (r"gemma-3-4b|bolt-e4b|granite.*micro|lfm|phonellm|allam|1\.7b|3b-instruct", 3.5, "Modelos diminutos (≤ 4B)"),
]
SKIP = re.compile(r"customtools|guard|allam|phonellm|lfm-\d", re.I)  # sin interés para chatear
MED_MODEL = re.compile(r"medgemma|meditron|biomistral", re.I)  # sólo cuentan en los perfiles de un proveedor
CODE_STRONG = re.compile(r"coder|codestral|devstral|laguna|qwen.*coder", re.I)
CODE_GOOD = re.compile(r"qwen3|gpt-oss|kimi|glm|minimax|mistral-large|step-|deepseek|gemini-[\d.]+-pro|gemini-pro|"
                       r"nemotron-3-ultra|nemotron-3\.5-super|gemini-[\d.]*-?flash(?!-lite)", re.I)
# palabras completas: «mini» no debe encajar dentro de «gemini»
FAST_NAME = re.compile(r"(?<![a-z])(lite|lightning|bolt|flash|fast|mini|nano|micro|scout)(?![a-z])|(?<![\d.])(20|4|8|9)b\b|e4b", re.I)
SLOW_NAME = re.compile(r"(?<![a-z])(pro|ultra|large|thinking|reasoning)(?![a-z])|1t-|550b|kimi|step-5", re.I)
PROV_SPEED = {"gq": 9.0, "gm": 7.0, "cf": 6.5, "nv": 5.0, "kl": 5.0, "or": 4.0}
PROV_BIAS = {"gq": 0.2, "gm": 0.3, "kl": -0.6, "mr": -1.0}  # desempate: estables y con buen cupo; Kilo y Merge (15 al día), de reserva


SIZE_RULES = [(200, 8.5), (70, 7.5), (25, 6.5), (10, 5.5), (5, 4.5), (0, 3.5)]


def capacity(prov_id, mid, name=""):
    """Nota de capacidad (0-10) sin las valoraciones y de dónde sale: {q, src, rule}."""
    aa = aa_score(prov_id, mid, name)
    if aa:
        return {"q": aa["q"], "src": "aa", "rule": f"Artificial Analysis: «{aa['name']}», índice {aa['ii']}", "aa": aa}
    s = f"{mid} {name}".lower().replace(" ", "-")
    for rx, q, label in QUALITY:
        if re.search(rx, s):
            return {"q": q, "src": "tabla", "rule": label}
    if prov_id == "or" and mid == "openrouter/free":
        return {"q": 6.0, "src": "tabla", "rule": "Automático de OpenRouter (modelo desconocido)"}
    sz = providers.param_size(mid) or {}
    tot = sz.get("total") or (sz.get("active") or 0) * 2
    if not tot:
        return {"q": 6.0, "src": "defecto", "rule": "Sin datos: nota neutra"}
    q = next(v for lim, v in SIZE_RULES if tot >= lim)
    return {"q": q, "src": "tamaño", "rule": f"Por tamaño ({tot:g}B)"}


def quality_of(prov_id, mid, name=""):
    return capacity(prov_id, mid, name)["q"]


# ------------------------------------------------------------ Artificial Analysis (capacidad)
# Su «Intelligence Index» da la nota de capacidad de los modelos que tiene puntuados. Se descarga como mucho una
# vez al día (API gratuita, 100 consultas/día; hoy son 2 páginas) y se guarda en data/aa_models.json.
# Atribución obligatoria: se cita en la página «Detalles de los modelos».
AA = {"key_file": None, "cache": None, "data": None, "lock": threading.Lock(), "busy": False, "error": None}
AA_URL = "https://artificialanalysis.ai/api/v2/language/models/free"
AA_TTL = 86400
AA_STOP = {"it", "instruct", "chat", "preview", "latest", "free", "fp8", "fast", "hf", "reasoning", "thinking", "max",
           "high", "low", "xhigh", "medium", "minimal", "non", "nonreasoning", "adaptive", "exp", "experimental", "nvidia"}
AA_MIN_II = 10  # por debajo, el índice (versión 5, muy exigente) no distingue bien: se usa la tabla


def aa_tokens(s):
    s = re.sub(r"\([^)]*\)", " ", s.lower())          # «(High)», «(Reasoning)»: variante de esfuerzo
    s = s.split("/")[-1].replace("@cf", "")
    s = re.sub(r"[^a-z0-9]+", "-", s.replace(".", "-"))
    toks = [t for t in s.split("-") if t and t not in AA_STOP and not re.fullmatch(r"a\d+b|v\d+|\d+gb|\d{4}", t)]
    return set(toks)


def aa_load(data_dir, key_file):
    AA["key_file"], AA["cache"] = key_file, data_dir / "aa_models.json"
    try:
        AA["data"] = json.loads(AA["cache"].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        AA["data"] = None


def aa_fetch():
    """Descarga el catálogo (todas las páginas). Nunca registra la clave."""
    try:
        key = keystore.read(AA["key_file"]) if AA["key_file"] else None
        if not key:
            return
        import urllib.request
        models, page = [], 1
        while page <= 10:
            req = urllib.request.Request(f"{AA_URL}?page={page}", headers={
                "x-api-key": key, "User-Agent": "Miolo/1.0 (+https://github.com/mgestal/miolo)"})
            with urllib.request.urlopen(req, timeout=40) as r:
                j = json.load(r)
            for m in j.get("data") or []:
                ev = m.get("evaluations") or {}
                models.append({"name": m.get("name"), "slug": m.get("slug"), "creator": (m.get("model_creator") or {}).get("name"),
                               "ii": ev.get("artificial_analysis_intelligence_index"),
                               "coding": ev.get("artificial_analysis_coding_index"),
                               "tps": (m.get("performance") or {}).get("median_output_tokens_per_second"),
                               "ttft": (m.get("performance") or {}).get("median_time_to_first_token_seconds"),
                               "released": m.get("release_date")})
            if not (j.get("pagination") or {}).get("has_more"):
                break
            page += 1
        if models:
            AA["data"] = {"t": int(time.time() * 1000), "version": j.get("intelligence_index_version"), "models": models}
            AA["cache"].write_text(json.dumps(AA["data"], ensure_ascii=False), encoding="utf-8")
            AA["error"] = None
            aa_match.cache_clear()
    except Exception as e:
        AA["error"] = f"{type(e).__name__} {getattr(e, 'code', '')}".strip()
        print("artificial analysis:", AA["error"])
    finally:
        AA["busy"] = False


def aa_refresh():
    """Descarga en segundo plano si los datos tienen más de un día (o no hay)."""
    d = AA["data"]
    if AA["busy"] or not AA["key_file"] or not keystore.exists(AA["key_file"]):
        return
    if d and time.time() - d["t"] / 1000 < AA_TTL:
        return
    if AA.get("last_try") and time.time() - AA["last_try"] < 3600:  # si falló, no reintentar en cada pregunta
        return
    AA["busy"], AA["last_try"] = True, time.time()
    threading.Thread(target=aa_fetch, daemon=True).start()


import functools  # noqa: E402


@functools.lru_cache(maxsize=2048)
def aa_match(prov_id, mid, name):
    """Modelo de Artificial Analysis que corresponde a uno nuestro (o None). Los nombres no coinciden exactamente:
    se comparan los «tokens» del id (sin variantes de esfuerzo, sufijos como «instruct» ni parámetros activos).
    Vale si son iguales o si al nuestro sólo le sobra el tamaño (p. ej. «…-120b-a12b» frente a «… Super VL»)."""
    d = AA["data"]
    if not d:
        return None
    ours = aa_tokens(mid)
    best, best_rank = None, None
    for m in d["models"]:
        if m.get("ii") is None or m["ii"] < AA_MIN_II:
            continue
        for cand in {m.get("slug") or "", m.get("name") or ""}:
            t = aa_tokens(cand)
            if not t:
                continue
            if t == ours:
                rank = (2, len(t), m["ii"])
            elif t < ours and all(re.fullmatch(r"\d+(b|t|e)?|e\d+b", x) for x in ours - t):
                rank = (1, len(t), m["ii"])
            else:
                continue
            if best_rank is None or rank > best_rank:
                best, best_rank = m, rank
    return best


def aa_to_q(ii):
    """Índice de Artificial Analysis -> nota 0-10, en la misma escala que la tabla de Miolo."""
    return round(max(3.0, min(10.0, AA_Q0 + AA_QK * ii)), 1)


AA_Q0, AA_QK = 6.3, 0.053  # misma escala que la tabla: índice 61,5 -> 9,6; 46,6 -> 8,8; 27,7 -> 7,8; 11,8 -> 6,9


def aa_score(prov_id, mid, name=""):
    aa_refresh()
    m = aa_match(prov_id, mid, name or "")
    if not m:
        return None
    return {"q": aa_to_q(m["ii"]), "ii": round(m["ii"], 1), "name": m["name"], "slug": m.get("slug")}


def aa_info():
    d = AA["data"]
    if not d:
        return {"available": False, "error": AA["error"], "has_key": bool(AA["key_file"] and keystore.exists(AA["key_file"]))}
    iis = [m["ii"] for m in d["models"] if m.get("ii") is not None and m["ii"] >= AA_MIN_II]
    return {"available": True, "updated": d["t"], "scored": len(iis), "total": len(d["models"]),
            "min": round(min(iis)), "max": round(max(iis)), "qmin": aa_to_q(min(iis)), "qmax": aa_to_q(max(iis)),
            "q0": AA_Q0, "qk": AA_QK, "min_ii": AA_MIN_II, "error": AA["error"]}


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
                if r.get("t", 0) < since or not (r.get("ok") or r.get("slow")) or not r.get("ttft") or r.get("kind"):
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
        for k, until in json.loads(path.read_text(encoding="utf-8")).items():
            if until > time.time():
                pid, mid = k.split("|", 1)
                cooldown[(pid, mid)] = until
    except (OSError, ValueError):
        pass


def penalize(prov_id, mid, code):
    secs = 1800 if code == 429 else 86400 if code in (404, 410) else 3600 if code == 403 else 900 if code == 504 else 180
    with cooldown_lock:
        now = time.time()
        cooldown[(prov_id, mid)] = now + secs
        for k in [k for k, v in cooldown.items() if v < now]:
            del cooldown[k]
        if COOLDOWN_FILE:
            try:
                COOLDOWN_FILE.write_text(json.dumps({f"{p}|{m}": v for (p, m), v in cooldown.items()}), encoding="utf-8")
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

# ¿Pregunta médica? (Spark Auto, para los modelos de medicina). Una palabra inequívoca basta; las que se usan también para
# otras cosas (pie, fisura, tratamiento…) sólo cuentan si coinciden dos de grupos distintos: «fisura en una falange», pero
# no «fisura en la pared» ni «tratamiento de aguas».
MED_RX = re.compile(
    r"\b(?:m[eé]dic[oa]s?|medicament\w*|medicaci[oó]n|medicinas?|f[aá]rmacos?|farmac[eé]utic\w*|s[ií]ntomas?|enfermedad(?:es)?|enferm[oa]s?|"
    r"enfermer[ií]a|pacientes?|posolog\w*|cl[ií]nic[oa]s?|hospital\w*|doctor[ae]?s?|cirug[ií]as?|cirujan[oa]s?|diagn[oó]stico diferencial|"
    # pruebas
    r"radiograf\w*|ecograf\w*|resonancias? magn\w*|tac|electrocardiograma|biopsias?|colonoscopia|mamograf\w*|anal[ií]tica de|an[aá]lisis de (?:sangre|orina)|"
    r"hemoglobina|leucocitos|plaquetas|transaminasas|creatinina|triglic[eé]ridos|"
    # enfermedades
    r"(?:hiper|hipo)tensi[oó]n|tensi[oó]n (?:arterial|alta|baja)|glucemia|glucosa en|colesterol|diab[eé]t\w*|diabetes|c[aá]ncer|tumor(?:es)?|met[aá]stasis|patolog[ií]as?|"
    r"infecci[oó]n (?:de|en|por|urinaria|respiratoria)|infarto|ictus|arritmias?|trombosis|embolia|anemia|asma|alergias?|gripe|resfriado|covid|neumon[ií]a|bronquitis|"
    r"faringitis|amigdalitis|otitis|sinusitis|conjuntivitis|gastritis|gastroenteritis|apendicitis|hepatitis|cirrosis|pancreatitis|cistitis|dermatitis|psoriasis|"
    r"eccemas?|urticaria|sarampi[oó]n|varicela|artritis|artrosis|osteoporosis|fibromialgia|tendinitis|bursitis|ci[aá]tica|lumbalgia|cervicalgia|"
    r"migra[ñn]as?|epilepsia|p[aá]rkinson|alzh?eimer|demencia|esclerosis|tiroides|hipotiroidismo|hipertiroidismo|celiaqu[ií]a|hemorroides|hernias?|menopausia|"
    # lesiones y síntomas
    r"esguinces?|luxaci[oó]n|luxad[oa]|contusi[oó]n|contractura|hematomas?|moratones?|escayola\w*|f[eé]rulas?|sutura\w*|puntos de sutura|"
    r"fiebre|tos|n[aá]useas?|v[oó]mitos?|diarrea|estre[ñn]imiento|mareos?|v[eé]rtigos?|escalofr[ií]os|sarpullido|picor(?:es)?|taquicardia|disnea|convulsion\w*|"
    r"(?:me|te|le|nos|les) (?:duele|duelen|pica|pican|sangra|escuece)|dolor(?:es)? (?:de|en)|dolor abdominal|falta de aire|"
    # fármacos y vacunas
    r"anestesia|pr[oó]tesis de|melatonina|[aá]cido [uú]rico|ibuprofeno|paracetamol|aspirina|omeprazol|metamizol|nolotil|amoxicilina|antibi[oó]tic\w*|antiinflamatori\w*|analg[eé]sic\w*|antihistam[ií]nic\w*|"
    r"corticoides?|cortisona|insulina|metformina|enalapril|estatinas?|anticoagulant\w*|sintrom|ansiol[ií]tic\w*|antidepresiv\w*|vacun(?:a|as|arse|aci[oó]n)|"
    r"efectos secundarios de|contraindicaci\w*|"
    # especialidades
    r"pediatr\w*|cardi[oó]log\w*|cardiolog\w*|dermat[oó]log\w*|dermatolog\w*|traumat[oó]log\w*|traumatolog\w*|ginec[oó]log\w*|ginecolog\w*|"
    r"neur[oó]log\w*|neurolog\w*|onc[oó]log\w*|oncolog\w*|ur[oó]log\w*|psiquiatr\w*|fisioterap\w*|podol[oó]g\w*|oftalm[oó]log\w*|otorrino\w*|odont[oó]log\w*|"
    # partes del cuerpo que no significan otra cosa
    r"falanges?|metatars\w*|metacarp\w*|f[eé]mur|h[uú]mero|peron[eé]|clav[ií]cula|esc[aá]pula|v[eé]rtebras?|menisco|ligamentos?|tend[oó]n|tendones|"
    r"arterias?|venas?|p[aá]rpados?|bazo|es[oó]fago|duodeno|intestinos?|p[aá]ncreas|h[ií]gado|ves[ií]cula|pr[oó]stata|[uú]tero|ovarios?|embarazad[ao]s?|embarazo)\b", re.I)
MED_WEAK = [re.compile(r"\b(?:" + w + r")\b", re.I) for w in (
    # partes del cuerpo
    r"pies?|dedos?|manos?|mu[ñn]ecas?|codos?|brazos?|antebrazo|hombros?|cuello|espalda|columna|cadera|rodillas?|piernas?|gemelos?|tobillos?|tal[oó]n|costillas?|"
    r"pecho|cabeza|ojos?|o[ií]dos?|nariz|garganta|boca|dientes?|muelas?|enc[ií]as?|piel|uñas?|est[oó]mago|barriga|ri[ñn][oó]n|ri[ñn]ones|pulm[oó]n|pulmones|"
    r"coraz[oó]n|cerebro|huesos?|m[uú]sculos?|articulaci[oó]n|articulaciones|sangre|orina|heces",
    # qué pasa
    r"fisuras?|fracturas?|fractur\w+|rot[oa]s?|rotura|roturas|heridas?|quemaduras?|quemad[oa]|cortes?|golpes?|ca[ií]das?|picaduras?|mordeduras?|llagas?|ampollas?|bultos?|"
    r"manchas?|granos?|hinchad[oa]s?|hinchaz[oó]n|inflamad[oa]s?|inflamaci[oó]n|infectad[oa]s?|infecci[oó]n|dolor|duele|molestias?|sangrado|sangra|lesi[oó]n|lesiones|lesionad[oa]|"
    r"torcid[oa]|torcedura|cansancio|fatiga|insomnio|ansiedad|depresi[oó]n|estr[eé]s|sobrepeso|virus|bacterias?|contagi\w+",
    # qué se hace
    r"tratamientos?|tratar(?:se|lo|la)?|curar(?:se|lo|la)?|cura|curas|dosis|pastillas?|comprimidos?|jarabe|pomada|crema|inyecci[oó]n|reposo|rehabilitaci[oó]n|operar(?:se|me)?|"
    r"operaci[oó]n|recuperaci[oó]n|diagn[oó]stico|urgencias|vendaje|vendar|inmovilizar|receta|recetar|tomar(?:se|me)?|cicatriz\w*",
    # a quién
    r"beb[eé]s?|ni[ñn][oa]s?|ancian[oa]s?|adultos?|al[eé]rgic[oa]s?|lactancia|a[ñn]os de edad")]
FOLLOW_RX = re.compile(  # pregunta corta que sigue con lo anterior: «¿y cuánto tarda en curar?»
    r"^\W*(?:y|e|pero|entonces|vale|ok|gracias|adem[aá]s|tambi[eé]n)\b|^\W*(?:cu[aá]nto (?:tarda|dura|tiempo|suele)|cu[aá]ndo (?:debo|debería|puedo|hay)|es (?:grave|normal|peligroso|necesario|"
    r"contagios[oa]|hereditari[oa])|(?:puedo|debo|deber[ií]a|tengo que|hay que|se puede|se cura)\b|qu[eé] (?:hago|puedo|debo|pasa si|m[aá]s|otr[oa]s)|por qu[eé]\W*$|"
    r"expl[ií]ca(?:lo|me)|ampl[ií]a|res[uú]me|resumen|m[aá]s (?:detalles|informaci[oó]n))|\b(?:eso|esto|ello)\b", re.I)


def looks_medical(text):
    words = len(text.split())
    strong = {x.lower() for x in MED_RX.findall(text)}
    if words > 150:  # documento o texto largo: una mención suelta no lo hace médico
        return len(strong) >= 3
    return bool(strong) or sum(bool(rx.search(text)) for rx in MED_WEAK) >= 2 and not CODE_RX.search(text)


def medical_topic(users):
    """¿Es médica la última pregunta? Una corta que continúa la conversación hereda el tema de las anteriores."""
    for t in reversed(users[-4:]):
        if looks_medical(t):
            return True
        if len(t.split()) > 14 or not FOLLOW_RX.search(t):
            return False
    return False


CODE_FENCE = re.compile(r"```(?!text|txt|plain|plaintext|markdown|md|ascii|diagram|mermaid)[a-z][\w+#-]*", re.I)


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
    # el hilo sigue siendo de programación si hay código en los últimos mensajes: en los del usuario vale cualquier
    # bloque ```; en las respuestas, sólo los marcados con un lenguaje (```python…), porque los modelos usan ``` o
    # ```text también para esquemas y dibujos
    recent = messages[-3:-1]
    code = bool(CODE_RX.search(last)) or "```" in last or any(
        ("```" in text_of(m)) if m.get("role") == "user" else bool(CODE_FENCE.search(text_of(m)))
        for m in recent if m.get("role") in ("user", "assistant"))
    reasoning = bool(think or REASON_RX.search(last) or words > 150)
    simple = words <= 14 and not code and not reasoning and tokens < 3000
    a = {"tokens": tokens, "need_ctx": int(tokens * 1.15) + (max_tokens or 2048), "vision": has_images,
         "code": code, "reasoning": reasoning, "simple": simple, "long": tokens > 24000, "think": bool(think),
         "medical": medical_topic([text_of(m) for m in users]), "medical_sure": looks_medical(last)}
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


def quota(prov, mid):
    """Cupo diario de un modelo: {frac, rem, lim, unit, rolling} (frac 1 = entero, 0 = agotado) o None si no se sabe."""
    try:
        if prov.id == "cf":
            rem = Ctx.cf_remaining()
            return None if rem is None else {"frac": rem / 10000, "rem": rem, "lim": 10000, "unit": "neuronas"}
        u = prov.usage(mid=mid)
        if u and u.get("limit") and not u.get("neurons"):
            if u.get("tokens"):
                unit = "tokens"
            else:
                unit = "consultas"
            rem = max(0, u.get("remaining", u["limit"] - u.get("used", 0)))
            return {"frac": rem / u["limit"], "rem": rem, "lim": u["limit"], "unit": unit, "rolling": bool(u.get("rolling")),
                    "hourly": bool(u.get("hourly"))}
        lim = prov.model_limits(mid).get("rpd")
        if lim:
            rem = max(0, lim - Ctx.daily_count(prov.id, mid, prov.daily_reset_tz))
            return {"frac": rem / lim, "rem": rem, "lim": lim, "unit": "consultas"}
    except Exception as e:
        print("router quota:", type(e).__name__, e)
    return None


def _next_midnight(tz):
    """Cuándo empieza el día siguiente en esa zona horaria (segundos), o None si no se conoce la zona."""
    try:
        z = ZoneInfo(tz)
    except Exception:  # Windows sin tzdata
        if tz != "UTC":
            return None
        z = datetime.timezone.utc
    d = datetime.datetime.now(z).date() + datetime.timedelta(days=1)
    return int(datetime.datetime(d.year, d.month, d.day, tzinfo=z).timestamp())


def limits(prov, mid):
    """Límites de peticiones de un modelo de la nube, para los programas externos. Lo que no se sabe va como None.
    `estimated`: lo cuenta Miolo, porque el proveedor no lo dice; lo gastado fuera de Miolo no se ve.
    `used_today` sólo va si no se conoce el cupo de ese modelo (Gemini, mientras nadie lo escriba)."""
    q = quota(prov, mid)
    out = {"remaining": None, "limit": None, "unit": "requests", "window": None, "resets_at": None, "estimated": False,
           "per_minute": prov.rpm_limit_for(mid)}
    if q:
        window = "hour" if q.get("hourly") else "24h" if q.get("rolling") or prov.id == "gq" else "day"  # Groq: 24 h, también antes de que lo diga
        out.update(remaining=round(q["rem"]), limit=q["lim"], window=window,
                   unit={"neuronas": "neurons", "tokens": "tokens"}.get(q["unit"], "requests"),
                   resets_at=_next_midnight(prov.daily_reset_tz) if window == "day" else None,
                   estimated=prov.id in ("cf", "kl") or not prov.usage(mid=mid))
    elif prov.limits_per_model:
        out["used_today"] = Ctx.daily_count(prov.id, mid, prov.daily_reset_tz)
    return out


def quota_left(prov, mid):
    q = quota(prov, mid)
    return q["frac"] if q else None


def quota_text(q):
    n = lambda x: f"{x:,}".replace(",", ".")
    if q["unit"] == "neuronas":
        return f"quedan {n(round(q['rem']))} de {n(q['lim'])} neuronas del cupo diario de Cloudflare (para todos)"
    per = 'de la última hora' if q.get('hourly') else 'de 24 h' if q.get('rolling') else 'diario'
    return f"le quedan {n(q['rem'])} de {n(q['lim'])} {q['unit']} de su cupo {per}" + (
        f" (al elegirlo; recupera una cada ~{round(86400 / q['lim'])} s)" if q.get('rolling') and not q.get('hourly') and q['lim'] else "")


def candidates(a, only=None):
    """Todos los modelos que pueden contestar a esta pregunta, con sus características. «only»: sólo los de ese
    proveedor, aunque esté en «sólo a mano»; los que acaban de fallar no se quitan (quizá no haya otro), van al final."""
    out = []
    stats = learned.get(Ctx.lines)
    for prov in providers.PROVIDERS.values():
        if only and prov.id != only:
            continue
        if not prov.available() or not (only or prov.in_auto()):  # desinstalado, sin clave o «sólo a mano»
            continue
        for m in prov.models():
            mid = m["id"]
            if SKIP.search(mid) or (prov.id == "or" and mid == prov.auto_id):
                continue  # el «automático» de OpenRouter elige a ciegas: sólo como último recurso (ver plan)
            ctxlen = m.get("context") or 32768
            if ctxlen < max(8000, a["need_ctx"]) or (a["vision"] and not m.get("vision")):
                continue
            cold = cooling(prov.id, mid)
            if cold and not only:
                continue
            qd = quota(prov, mid)
            left = qd["frac"] if qd else None
            if left is not None and left <= 0.01:
                continue
            tpm = prov.model_limits(mid).get("tpm")  # p. ej. Groq: 8.000 tokens por minuto (pregunta + respuesta)
            if tpm and a["need_ctx"] > tpm:
                continue
            rpm = prov.rpm(mid)
            wait = rpm.get("free_in") or 0
            sp = speed_prior(prov.id, mid)
            ln = stats.get((prov.id, mid))
            if ln and ln["n"] >= 1:  # corregir con lo medido (una respuesta muy lenta ya cuenta): segundos para una respuesta de ~400 tokens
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
                "speed": sp, "code": code_affinity(mid), "med": bool(MED_MODEL.search(mid)), "failed": bool(cold), "left": left, "quota": qd, "wait": wait,
                "uptime": (h or {}).get("uptime_5m"), "measured": bool(ln and ln["n"] >= 2),
                "scarce": bool(re.search(r"-pro\b|-pro-|gemini-pro", mid)) or (prov.model_limits(mid).get("rpd") or 999) <= 100
                      or prov.id == "mr",  # Merge: 15 consultas al día para toda la web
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
    elif BY_ID[prof].get("consensus"):
        v = 0.75 * q + 0.25 * s
    else:  # auto: lo sencillo, rápido; lo difícil, capaz
        wq = 0.3 if a["simple"] else 0.65 if (a["reasoning"] or a["code"] or a["long"]) else 0.5
        v = wq * q + (1 - wq) * s
        if a["code"]:
            v += 0.6 * c["code"]
        if a["reasoning"] and c["reasoning"]:
            v += 0.6
    if BY_ID[prof].get("only"):  # pocos modelos: el diminuto sólo de reserva y el de medicina, para medicina
        v += (-4 if q < 5 else 0) + (0 if not c["med"] else 2 if a.get("medical") else -2) - (8 if c["failed"] else 0)
    # cupos: no gastar lo escaso en preguntas sencillas, ni lo que está casi agotado
    if c["scarce"] and prof not in ("think", "consensus", "spark-consensus") and not (a["reasoning"] or a["code"]):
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
    if prof in ("think", "research", "consensus", "spark-consensus") or (prof == "auto" and (a["reasoning"] or a["long"])):
        bits.append("de los más capaces")
    if (prof == "code" or a["code"]) and c["code"] >= 1.2:
        bits.append("bueno con código")
    if BY_ID[prof].get("only") and c["med"] and a.get("medical"):
        bits.append("especializado en medicina")
    if a["vision"]:
        bits.append("admite imágenes")
    if a["long"]:
        bits.append(f"contexto de {c['context'] // 1000}k")
    if c.get("quota"):
        bits.append(quota_text(c["quota"]))
    return ", ".join(bits) or "el mejor disponible ahora"


def plan(prof, a, n=5):
    """Lista ordenada de candidatos (el primero es el elegido) para un perfil. Cada uno lleva su motivo."""
    only = BY_ID[prof].get("only")
    cs = candidates(a, only)
    for c in cs:
        c["score"] = score(c, prof, a)
    cs.sort(key=lambda c: -c["score"])
    if only:
        return [dict(c, reason=why(c, prof, a)) for c in cs[:n]]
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
    if orp and orp.available() and orp.in_auto() and orp.auto_id and not a["vision"]:
        out.append({"prov": orp, "pid": "or", "id": orp.auto_id, "key": "or:" + orp.auto_id, "name": "Automático de OpenRouter",
                    "provider": orp.name, "reason": "último recurso: cualquier modelo gratuito libre"})
    loc = Ctx.local()
    if loc.get("ready") and (not a["vision"] or loc.get("vision")) and a["need_ctx"] <= (loc.get("ctx") or 0):
        out.append({"local": True, "pid": "local", "id": loc.get("file"), "key": "local", "name": loc.get("name"),
                    "provider": loc.get("host") or "este equipo", "reason": "último recurso: el modelo local"})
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


def only_members(a, prof):
    """Consenso dentro de un solo proveedor (Spark): los modelos marcados por el administrador que ahora sirvan o, si no
    hay marcados, los mejores (los diminutos, sólo si no hay otros). Redacta el que él diga o el mejor de los que responden.
    El que redacta va el último: si no caben todos en memoria, así ya está cargado cuando le toca redactar."""
    only = BY_ID[prof]["only"]
    cs, conf = candidates(a, only), providers.by_id(only).consensus()
    for c in cs:
        c["score"] = score(c, prof, a)
        c["reason"] = why(c, prof, a)
    cs.sort(key=lambda c: -c["score"])
    members = [c for c in cs if c["id"] in conf["members"]]
    if len(members) < 2:
        members = ([c for c in cs if c["quality"] >= 5] or cs)[:3]
    first = next((c for c in cs if c["id"] == conf["synth"]), members[0] if members else None)
    synth = [first] + [c for c in members if c is not first] if first else []
    return [c for c in members if c is not first] + [c for c in members if c is first], synth


def public(prof_id):
    p = BY_ID[prof_id]
    if p.get("only"):  # con el nombre que le haya puesto el administrador
        n = providers.by_id(p["only"]).name
        p = dict(p, name=p["name"].replace("Spark", n), desc=p["desc"].replace("Spark", n), short=n)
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
    samples = SAMPLES[:2] + [("medicina", {"medical": True})] + SAMPLES[2:] if BY_ID[prof].get("only") else SAMPLES
    for label, extra in samples:
        a = {"tokens": 300, "vision": False, "code": False, "reasoning": prof == "think", "simple": False,
             "long": False, "think": prof == "think"}
        a.update(extra)
        a["need_ctx"] = int(a["tokens"] * 1.15) + 2048
        a["category"] = label
        if BY_ID[prof].get("consensus"):
            members, synth = only_members(a, prof) if BY_ID[prof].get("only") else consensus_members(a)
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
        FEEDBACK["votes"] = json.loads(path.read_text(encoding="utf-8")).get("votes", {})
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
            tmp.write_text(json.dumps({"votes": FEEDBACK["votes"]}, ensure_ascii=False, indent=1), encoding="utf-8")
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
