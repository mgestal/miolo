"""Memoria personal de Miolo: notas cortas de cada usuario que se añaden como contexto cuando la sesión
(o la pregunta) tiene la memoria activada.

Cada nota:  {id, text, on, pin, local, src, created, updated, used}
  on     activa (las inactivas se guardan pero nunca se envían)
  pin    «siempre»: se envía en todas las preguntas; si no, sólo cuando la pregunta tiene que ver (por palabras)
  local  🔒 sólo modelos locales: nunca se manda a un proveedor en la nube
Se guarda en DATA_DIR/memory/<usuario>.json (entra en la copia de seguridad de data/)."""
import json
import re
import threading
import time
import unicodedata
import uuid
from pathlib import Path

DIR = None
lock = threading.Lock()
MAX_ITEMS = 300
MAX_TEXT = 600
BUDGET = 800          # tokens como mucho por pregunta
HEADER = ("Memoria personal del usuario (datos que él mismo ha guardado en Miolo). Tenlos en cuenta sólo cuando "
          "sean relevantes para la pregunta; no los menciones ni los repitas si no vienen al caso.")

STOP = set("""a al algo algun alguna algunas alguno algunos ante antes aqui asi aun bien cada casi como con contra cual cuales
cuando de del desde donde dos el ella ellas ellos en entre era eran es esa esas ese eso esos esta estaba estan estar
este esto estos fue fueron ha habia han hasta hay la las le les lo los mas me mi mia mis mucho muy nada ni no nos
nosotros o otra otras otro otros para pero poco por porque que quien se ser si sido sin sobre solo son su sus tambien
tan te tener tengo ti tiene tienen todo todos tu tus un una uno unos usted ya yo the and for you your with what how
dime dame puedes podrias quiero quieres hacer hago hace sabes saber explica explicame cosa cosas ahora hoy""".split())


def init(data_dir):
    global DIR
    DIR = Path(data_dir) / "memory"
    DIR.mkdir(parents=True, exist_ok=True)
    try:
        DIR.chmod(0o700)  # datos personales: sólo el usuario del servicio
    except OSError:
        pass


def _path(user):
    safe = re.sub(r"[^\w.-]", "_", str(user))
    return DIR / f"{safe}.json"


def load(user):
    try:
        d = json.loads(_path(user).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("items", [])
    d.setdefault("suggest", True)
    d.setdefault("dismissed", [])  # sugerencias rechazadas (para no volver a proponerlas)
    d.setdefault("deleted", {})    # id -> fecha de borrado (para que la sincronización no la resucite)
    d.setdefault("prefs_t", 0)     # cuándo se cambió «suggest» (gana el cambio más reciente al sincronizar)
    return d


TOMB_DAYS = 60


def prune_deleted(d):
    lim = int(time.time() * 1000) - TOMB_DAYS * 86400_000
    d["deleted"] = {k: t for k, t in d.get("deleted", {}).items() if t >= lim}


def save(user, d):
    p = _path(user)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.chmod(0o600)
    tmp.replace(p)


def delete_user(user):
    with lock:
        _path(user).unlink(missing_ok=True)


def tokens(text):
    return max(1, round(len(text) / 3.5))


def _norm(s):
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


SUFFIXES = ("aciones", "acion", "amente", "mente", "ando", "iendo", "ados", "adas", "idos", "idas", "ado", "ada", "ido", "ida",
            "ar", "er", "ir", "os", "as", "es", "o", "a", "e", "s")
# temas: palabras distintas que tratan de lo mismo («estatura» ↔ «mido», «snack» ↔ «alérgico»)
TOPICS = {
    "cuerpo": "altura estatura mido medir alto alta talla peso pesar pesas kilos kg imc adelgazar engordar complexion",
    "comida": "alergia alergico alergica intolerancia intolerante celiaco comer comida snack merienda receta recetas menu cena cenar "
              "desayuno almuerzo comer cocinar restaurante plato ingrediente dieta vegetariano vegano frutos lactosa gluten",
    "salud": "salud medico medica medicina medicamento enfermedad diabetes diabetico tension alergia alergico dolor tratamiento "
             "hospital pastilla deporte ejercicio entrenar",
    "nombre": "llamo llamas nombre nombres quien",
    "lugar": "vivo vivir ciudad pueblo donde clima tiempo cerca zona barrio direccion casa provincia pais",
    "familia": "hijo hija hijos hijas mujer marido esposa esposo pareja novia novio familia padre madre padres hermano hermana "
               "abuelo abuela nieto nieta",
    "mascota": "perro perra gato gata mascota mascotas veterinario pienso cachorro",
    "trabajo": "trabajo trabajar empresa oficina jefe jefa profesion empleo compañeros cliente clientes universidad clase alumnos",
    "idioma": "idioma gallego castellano español ingles responde respuestas escribe traduce",
    "equipo": "ordenador portatil movil linux windows mac raspberry telefono tablet programa software",
}


def stem(w):
    for suf in SUFFIXES:
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            w = w[: -len(suf)]
            break
    return w[:6]


TOPIC_OF = {}
for _t, _ws in TOPICS.items():
    for _w in _ws.split():
        TOPIC_OF.setdefault(stem(_norm(_w)), set()).add("#" + _t)


def stems(text):
    """Raíces de las palabras con contenido (sin terminaciones: «pesar»/«peso», «hijos»/«hija»), más los temas que tocan."""
    out = set()
    for w in re.findall(r"[a-zñ0-9]+", _norm(text)):
        if len(w) < 3 or w in STOP or w.isdigit():
            continue
        st = stem(w)
        out.add(st)
        out |= TOPIC_OF.get(st, set())
    return out


def public(d):
    items = d["items"]
    return {"items": items, "suggest": d["suggest"],
            "tokens_on": sum(tokens(x["text"]) for x in items if x.get("on")),
            "budget": BUDGET, "max_items": MAX_ITEMS, "max_text": MAX_TEXT}


def clean_text(t):
    return re.sub(r"\s+", " ", str(t or "")).strip()[:MAX_TEXT]


def add(user, text, pin=False, local=False, src="manual"):
    text = clean_text(text)
    if not text:
        raise ValueError("La nota está vacía.")
    with lock:
        d = load(user)
        if len(d["items"]) >= MAX_ITEMS:
            raise ValueError(f"Ya tienes {MAX_ITEMS} notas: borra alguna antes de añadir más.")
        if any(_norm(x["text"]) == _norm(text) for x in d["items"]):
            raise ValueError("Ya tienes una nota igual.")
        t = int(time.time() * 1000)
        it = {"id": uuid.uuid4().hex[:10], "text": text, "on": True, "pin": bool(pin), "local": bool(local),
              "src": src if src in ("manual", "recordar", "sugerida") else "manual", "created": t, "updated": t, "used": 0}
        d["items"].append(it)
        save(user, d)
    return it


def update(user, iid, b):
    with lock:
        d = load(user)
        it = next((x for x in d["items"] if x["id"] == iid), None)
        if not it:
            return None
        if "text" in b:
            text = clean_text(b["text"])
            if not text:
                raise ValueError("La nota está vacía.")
            it["text"] = text
        for k in ("on", "pin", "local"):
            if k in b:
                it[k] = bool(b[k])
        it["updated"] = int(time.time() * 1000)
        save(user, d)
    return it


def remove(user, iid):
    with lock:
        d = load(user)
        n = len(d["items"])
        d["items"] = [x for x in d["items"] if x["id"] != iid]
        if len(d["items"]) < n:
            d["deleted"][iid] = int(time.time() * 1000)
            prune_deleted(d)
        save(user, d)
    return len(d["items"]) < n


def set_prefs(user, b):
    with lock:
        d = load(user)
        if "suggest" in b:
            d["suggest"] = bool(b["suggest"])
            d["prefs_t"] = int(time.time() * 1000)
        save(user, d)
    return d


def dismiss(user, text):
    with lock:
        d = load(user)
        d["dismissed"] = (d["dismissed"] + [_norm(clean_text(text))])[-200:]
        save(user, d)


def select(user, query, local_ok, count=True):
    """Notas que se envían con esta pregunta: las fijas y las relacionadas con ella, sin pasar de BUDGET tokens.
    Devuelve (texto del bloque o "", info para el navegador)."""
    d = load(user)
    q = stems(query)
    scored, hidden = [], []
    for x in d["items"]:
        if not x.get("on"):
            continue
        s = len(q & stems(x["text"]))
        if not (x.get("pin") or s):
            continue
        if x.get("local") and not local_ok:
            hidden.append(x)  # habría ido, pero es 🔒 y el modelo está en la nube
            continue
        scored.append((1 if x.get("pin") else 0, s, x))
    scored.sort(key=lambda t: (-t[0], -t[1], -t[2]["updated"]))
    chosen, used, cut = [], 0, 0
    for _pin, _s, x in scored:
        n = tokens(x["text"])
        if used + n > BUDGET:
            cut += 1
            continue
        chosen.append(x)
        used += n
    info = {"n": len(chosen), "tokens": used, "cut": cut, "hidden_local": len(hidden),
            "items": [{"id": x["id"], "text": x["text"], "pin": bool(x.get("pin")), "local": bool(x.get("local"))} for x in chosen]}
    if not chosen:
        return "", info
    if count:
        ids = {x["id"] for x in chosen}
        with lock:
            d2 = load(user)
            for x in d2["items"]:
                if x["id"] in ids:
                    x["used"] = x.get("used", 0) + 1
            save(user, d2)
    return HEADER + "\n" + "\n".join("- " + x["text"] for x in chosen), info


# ---- sugerencias automáticas: sólo si el mensaje parece contar algo de uno mismo
FIRST_PERSON = re.compile(
    r"\b(me llamo|mi nombre|soy (un|una|de|del|profesor|ingenier|médic|medic|estudiante|al[eé]rgic|vegetarian|vegan|diab[eé]tic)"
    r"|tengo \d|tengo (un|una|dos|tres) (hij|perr|gat|herman)|mis? (hij[oa]s?|mujer|marido|pareja|novi[oa]|padre|madre|herman[oa]s?|perr[oa]|gat[oa]|email|correo|tel[eé]fono|direcci[oó]n|casa|coche|trabajo|empresa|cumpleaños|jef[ea])"
    r"|vivo en|trabajo (en|de|como)|nac[ií] en|peso \d|mido \d|prefiero|me gusta|no me gusta|odio|soy al[eé]rgic|uso (un|una|linux|windows|mac)"
    r"|estoy (casad|divorciad|embarazad|estudiando|aprendiendo)|mi edad|tengo \d+ años)", re.I)


def worth_suggesting(text):
    return bool(text) and len(text) < 6000 and bool(FIRST_PERSON.search(text))


def suggest_prompt(user, question):
    d = load(user)
    known = "\n".join("- " + x["text"] for x in d["items"][-80:]) or "(ninguna)"
    return [
        {"role": "system", "content":
            "Extraes datos personales duraderos que una persona cuenta sobre sí misma, para guardarlos en su memoria personal. "
            "Sólo datos estables y útiles en conversaciones futuras: nombre, familia, mascotas, dónde vive, trabajo o estudios, "
            "medidas, salud, alergias, gustos, preferencias de respuesta, herramientas y equipos que usa. Nada de datos "
            "pasajeros (lo que va a hacer hoy, la pregunta en sí) ni de terceros que no sean de su entorno. "
            "No repitas lo que ya está en su memoria. Escribe cada dato en primera persona, breve y completo "
            "(p. ej. «Tengo dos hijas: Ana y Sara»). Marca \"local\": true sólo si es un dato que no conviene sacar de casa (dirección, teléfono, "
            "documentos de identidad, cuentas o dinero). Responde SÓLO con JSON: {\"notes\": [{\"text\": \"...\", \"local\": false}]} "
            "y {\"notes\": []} si no hay nada que merezca guardarse."},
        {"role": "user", "content": f"Memoria actual:\n{known}\n\nMensaje de la persona:\n«{question[:4000]}»"},
    ]


SIMILAR = 0.7  # parte de las palabras de una sugerencia que, si ya están en una nota, la hacen repetida


def _words(text):  # raíces de las palabras con significado (sin las etiquetas «#nombre», «#lugar»… de stems)
    return {w for w in stems(text) if not w.startswith("#")}


def _repeated(words, known):  # «Mi nombre completo es X» frente a «Nombre completo: X»
    return len(words) >= 3 and any(len(words & k) >= SIMILAR * len(words) for k in known)


def parse_suggestions(user, text):
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return []
    try:
        notes = json.loads(m.group(0)).get("notes") or []
    except (ValueError, AttributeError):
        return []
    d = load(user)
    have = {_norm(x["text"]) for x in d["items"]} | set(d["dismissed"])
    known = [_words(x["text"]) for x in d["items"]] + [_words(t) for t in d["dismissed"]]  # también lo ya rechazado
    out = []
    for n in notes[:5]:
        t = clean_text(n.get("text") if isinstance(n, dict) else n)
        if t and len(t) >= 4 and _norm(t) not in have and not _repeated(w := _words(t), known):
            out.append({"text": t, "local": bool(isinstance(n, dict) and n.get("local"))})
            have.add(_norm(t))
            known.append(w)
    return out
