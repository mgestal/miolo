"""Catálogo de modelos locales que se pueden descargar desde Miolo (de Hugging Face).

* GGUF (llama.cpp, todos los equipos): un archivo por modelo.
* MLX (sólo Mac con chip Apple, ver mlxserve.py): una carpeta por modelo, con la lista de archivos en
  models_mlx.json y la revisión del repositorio fijada.
Cada archivo lleva el tamaño exacto y la suma SHA-256: la descarga se comprueba entera antes de darla por buena.
Sólo se descargan los archivos de estas listas (nunca una dirección que mande el navegador).

Buscador de Hugging Face (sólo el administrador, ver hf_search/hf_files): modelos de unos pocos autores de confianza
que no están en la lista. El servidor lee de Hugging Face la lista de archivos de la revisión actual del repositorio
y la fija: se descarga esa revisión y cada archivo se comprueba con la suma que da Hugging Face (SHA-256 los
grandes, huella de git los pequeños). Son modelos sin probar con Miolo.

fit(): estima si un modelo irá fluido en este equipo según la memoria de la gráfica (o la memoria unificada
del Mac) y la RAM.
"""
import hashlib
import importlib.util
import json
import re
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

GB = 1024 ** 3
UA = {"User-Agent": "Miolo (+https://github.com/mgestal/miolo)"}

# repo, archivo, bytes, sha256, parámetros totales / activos, descripción
MODELS = [
    {"id": "qwen3.5-0.8b", "name": "Qwen 3.5 0.8B", "repo": "unsloth/Qwen3.5-0.8B-GGUF", "file": "Qwen3.5-0.8B-Q4_K_M.gguf",
     "size": 532517120, "sha256": "bd258782e35f7f458f8aced1adc053e6e92e89bc735ba3be89d38a06121dc517",
     "params": "0,8B", "desc": "Diminuto: para probar o para equipos muy justos. Comete bastantes errores."},
    {"id": "qwen3.5-2b", "name": "Qwen 3.5 2B", "repo": "unsloth/Qwen3.5-2B-GGUF", "file": "Qwen3.5-2B-Q4_K_M.gguf",
     "size": 1280835840, "sha256": "aaf42c8b7c3cab2bf3d69c355048d4a0ee9973d48f16c731c0520ee914699223",
     "params": "2B", "desc": "Muy ligero y rápido incluso sin gráfica. Respuestas sencillas."},
    {"id": "qwen3.5-4b", "name": "Qwen 3.5 4B", "repo": "unsloth/Qwen3.5-4B-GGUF", "file": "Qwen3.5-4B-Q4_K_M.gguf",
     "size": 2740937888, "sha256": "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4",
     "params": "4B", "desc": "Buen equilibrio para portátiles sin gráfica dedicada. Razona (modo pensar)."},
    {"id": "gemma-4-e4b", "name": "Gemma 4 E4B", "repo": "unsloth/gemma-4-E4B-it-GGUF", "file": "gemma-4-E4B-it-Q4_K_M.gguf",
     "size": 4977171584, "sha256": "85a896a047553e842f25297ee5b031d64ff30147d9c4af17b1e4b394cd1fab87",
     "params": "8B (4B efectivos)", "desc": "De Google, pensado para equipos modestos. Buen español."},
    {"id": "qwen3.5-9b", "name": "Qwen 3.5 9B", "repo": "unsloth/Qwen3.5-9B-GGUF", "file": "Qwen3.5-9B-Q4_K_M.gguf",
     "size": 5680522464, "sha256": "03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8",
     "params": "9B", "desc": "Muy capaz para su tamaño. Ideal con una gráfica de 8 GB o más."},
    {"id": "gemma-4-12b", "name": "Gemma 4 12B", "repo": "unsloth/gemma-4-12b-it-GGUF", "file": "gemma-4-12b-it-Q4_K_M.gguf",
     "size": 7121861440, "sha256": "0a270ec9fe6b34f4a0d33992b6135117b484ebc4766ab76b51d4ae8c457e4c42",
     "params": "12B", "desc": "De Google. Redacta muy bien; necesita una gráfica de 10–12 GB para ir fluido."},
    {"id": "gpt-oss-20b", "name": "GPT-OSS 20B", "repo": "ggml-org/gpt-oss-20b-GGUF", "file": "gpt-oss-20b-MXFP4.gguf",
     "size": 12109566624, "sha256": "27cd6c432c7672cb812a92f611cf3ba7bbc35928262bb1e1253ff4ee6ae35901",
     "params": "21B (3,6B activos)", "moe": True,
     "desc": "De OpenAI. Modelo de expertos: rápido aunque no quepa entero en la gráfica. Razona."},
    {"id": "qwen3.6-35b-a3b", "name": "Qwen 3.6 35B-A3B", "repo": "unsloth/Qwen3.6-35B-A3B-GGUF",
     "file": "Qwen3.6-35B-A3B-UD-Q4_K_M.gguf", "size": 22134528992,
     "sha256": "ac0e2c1189e055faa36eff361580e79c5bd6f8e76bffb4ce547f167d53e31a61",
     "params": "35B (3B activos)", "moe": True,
     "desc": "Modelo de expertos muy completo y fluido. Pide unos 24 GB entre gráfica y RAM."},
    {"id": "qwen3.6-27b", "name": "Qwen 3.6 27B", "repo": "unsloth/Qwen3.6-27B-GGUF", "file": "Qwen3.6-27B-Q4_K_M.gguf",
     "size": 16817244384, "sha256": "5ed60d0af4650a854b1755bd392f9aef4872643dc25a254bc68043fa638392a0",
     "params": "27B", "desc": "El más potente de la lista para razonar y programar. Necesita una gráfica de 24 GB."},
    {"id": "gemma-4-31b", "name": "Gemma 4 31B", "repo": "unsloth/gemma-4-31B-it-GGUF", "file": "gemma-4-31B-it-Q4_K_M.gguf",
     "size": 18323733440, "sha256": "38bd64c852c4b460434cc7162fa9bdcf242faf86502581a754cb72956bb17f84",
     "params": "31B", "desc": "El mayor de Google. Excelente redacción; necesita una gráfica de 24 GB."},
]
# proyector de visión (mmproj, F16) de los modelos que ven imágenes: archivo en el repositorio, bytes, sha256.
# Se guarda junto al modelo como «mmproj-<archivo del modelo>» y llama-server lo carga con --mmproj.
MMPROJ = {
    "qwen3.5-0.8b": ["mmproj-F16.gguf", 204987232, "56e4c6cfe73b0c82e3e82bc518d7591997e61d81f723fc41a586f4fa69ea2453"],
    "qwen3.5-2b": ["mmproj-F16.gguf", 668227264, "7035e9cb8d7c6a9681d07eef9a364783e86ea4cd73faab2eabb4f43a101830c7"],
    "qwen3.5-4b": ["mmproj-F16.gguf", 672423616, "cd88edcf8d031894960bb0c9c5b9b7e1fea6ebee02b9f7ce925a00d12891f864"],
    "gemma-4-e4b": ["mmproj-F16.gguf", 990372672, "ddf46c21d7078e95338cfc22306b19b276a29a5ad089023449dd54d4b6170a51"],
    "qwen3.5-9b": ["mmproj-F16.gguf", 918166080, "f70dc3509053962b0d0d3ee8a7eacebf5d60aa560cad78254ae8698516ae029f"],
    "gemma-4-12b": ["mmproj-F16.gguf", 175115840, "91f086971e56d7a7d8d39e271873fccdb49541bd259d6e02c401a4f1cb7a219e"],
    "qwen3.6-35b-a3b": ["mmproj-F16.gguf", 899283680, "8971ee4f331ff0a4c609374f32984b3d4e6dc086c0aa35f1d637fad1829e887f"],
    "qwen3.6-27b": ["mmproj-F16.gguf", 927607360, "eacf610d1ee4bd5ed0197a0777dd8f4fceb8eefa27009067c7d496cb68fbde45"],
    "gemma-4-31b": ["mmproj-F16.gguf", 1198957024, "6edcca228213c28d3567a35d22f849eea52d8360875093851959adf5d2f270eb"],
}
def model_path(repo, fn=None):
    """Dónde se guarda un modelo dentro de la carpeta de modelos: <autor>/<repositorio>/<archivo>.gguf, o la carpeta
    <autor>/<repositorio> si es MLX. Es la estructura de Hugging Face (y de LM Studio), la que esperan otras
    aplicaciones (como Bionic) para importar los modelos."""
    return f"{repo}/{fn}" if fn else repo


for _m in MODELS:
    _m["format"] = "gguf"
    _m["src"] = _m["file"]  # nombre en Hugging Face; se guarda en <autor>/<repositorio>/ (ver model_path)
    _m["file"] = model_path(_m["repo"], _m["src"])
    if _m["id"] in MMPROJ:
        _m["mmproj"] = MMPROJ[_m["id"]]


def legacy_path(m):
    """Dónde se guardaba antes de la 2.0.12: en la carpeta de modelos (GGUF) o en mlx/<repositorio> (MLX)."""
    return m["src"] if m["format"] == "gguf" else "mlx/" + m["repo"].split("/")[-1]


def _load_mlx():
    try:
        data = json.loads(Path(__file__).with_name("models_mlx.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    for m in data:
        m["format"] = "mlx"
        m["file"] = model_path(m["repo"])  # carpeta <autor>/<repositorio>
    return data


MLX_MODELS = _load_mlx()
MLX = False  # lo activa app.py si este equipo puede usar MLX (Mac con chip Apple)
BY_ID = {m["id"]: m for m in MODELS + MLX_MODELS}


def entries():
    return MODELS + (MLX_MODELS if MLX else [])


_QUANT = re.compile(r"[-_.](I?Q\d\w*|BF16|F16|F32)\.gguf$", re.I)


def mmproj_name(model_file):
    """«mmproj-<archivo>» en la misma carpeta que el modelo."""
    p = Path(model_file)
    return (p.parent / ("mmproj-" + p.name)).as_posix()


def find_mmproj(models_dir, model_file):
    """El proyector de visión de un modelo GGUF: «mmproj-<archivo>» o, si se copió a mano, cualquier mmproj*.gguf
    cuyo nombre lleve el del modelo sin la cuantización. None si no hay (o si es MLX)."""
    if not model_file or not model_file.lower().endswith(".gguf") or ".." in Path(model_file).parts:
        return None
    rel = Path(model_file)
    d = Path(models_dir) / rel.parent
    p = d / ("mmproj-" + rel.name)
    if p.is_file():
        return p
    base = _QUANT.sub("", rel.name).removesuffix(".gguf").lower()
    try:
        return next((x for x in sorted(d.glob("mmproj*.gguf")) if base in x.name.lower()), None)
    except OSError:
        return None


def vision_view(m, models_dir, installed):
    """vision: el modelo puede ver imágenes; vision_missing: está descargado pero le falta el mmproj."""
    v = bool(m.get("mmproj"))
    return {"vision": v, "vision_missing": v and installed and not find_mmproj(models_dir, m["file"]),
            "mmproj_size": m["mmproj"][1] if v else None}


def is_installed(m, models_dir):
    p = Path(models_dir) / m["file"]
    return (p / "config.json").is_file() if m["format"] == "mlx" else p.is_file()


def _need(m):
    """Memoria aproximada para usarlo con un contexto de 16k: archivo + caché de contexto y margen."""
    return m["size"] * 1.1 + 1.5 * GB


def fit(m, host, sysm, gpu_ok=True):
    """('fluido'|'lento'|'no', explicación) para ese modelo en este equipo."""
    need = _need(m)
    ram = host.get("ram_total") or sysm.get("mem_total") or 0
    gpus = host.get("gpus") or []
    unified = any(g.get("kind") == "unified" for g in gpus)
    vram = max([g.get("vram") or 0 for g in gpus if g.get("kind") == "dedicated"] or [0]) if gpu_ok else 0
    gb = lambda x: f"{x / GB:.0f} GB"
    if unified:
        if need <= ram * 0.7:
            return "fluido", f"Cabe en la memoria unificada ({gb(ram)})."
        return "no", f"Necesita unos {gb(need)}; el equipo tiene {gb(ram)}."
    if vram and need <= vram * 0.95:
        return "fluido", f"Cabe entero en la gráfica ({gb(vram)})."
    if vram and need <= vram + ram * 0.6:
        if m.get("moe"):
            return "fluido", f"No cabe entero en la gráfica ({gb(vram)}), pero al ser de expertos va bien repartido con la RAM."
        return "lento", f"No cabe entero en la gráfica ({gb(vram)}): una parte irá en la RAM y responderá más despacio."
    if need <= ram * 0.6:
        small = m["size"] < 6 * GB or m.get("moe")
        return ("fluido" if small and m["size"] < 3.5 * GB else "lento"), \
            f"Irá en el procesador y la RAM ({gb(ram)})" + ("." if m["size"] < 3.5 * GB else ": funciona, pero despacio.")
    return "no", f"Necesita unos {gb(need)} de memoria; no cabe en este equipo."


# ---------------------------------------------------------------- descargas
jobs = {}            # id -> {state, done, total, speed, error, t}
_lock = threading.Lock()


def view(models_dir, host, sysm, gpu_ok=True):
    out = []
    best = {}
    for m in entries():
        f, why = fit(m, host, sysm, gpu_ok)
        e = {k: m[k] for k in ("id", "name", "file", "size", "params", "desc", "repo", "format")}
        inst = is_installed(m, models_dir)
        e.update(moe=bool(m.get("moe")), fit=f, why=why, installed=inst,
                 url=f"https://huggingface.co/{m['repo']}", job=public(jobs.get(m["id"])), **vision_view(m, models_dir, inst))
        if f == "fluido":
            best[m["format"]] = m["id"]  # cada lista va de menor a mayor: el último que va fluido
        out.append(e)
    for e in out:
        e["recommended"] = e["id"] == best.get(e["format"])
    return out


def _part(m, models_dir):
    """Archivo (GGUF) o carpeta (MLX) donde se va descargando."""
    return Path(models_dir) / (m["file"] + ".part")


def _have(m, part):
    if m["format"] == "mlx":
        return sum(min((part / fn).stat().st_size, size) for fn, size, _ in m["files"] if (part / fn).is_file())
    return part.stat().st_size if part.exists() else 0


def start(mid, models_dir):
    m = HF.get(mid) or (BY_ID.get(mid) if BY_ID.get(mid) in entries() else None)
    if not m:
        raise ValueError("modelo desconocido")
    models_dir = Path(models_dir)
    models_dir.mkdir(parents=True, exist_ok=True)
    mm = m.get("mmproj") if m["format"] == "gguf" and not find_mmproj(models_dir, m["file"]) else None
    if (models_dir / m["file"]).exists() and not mm:
        raise ValueError("Ese modelo ya está descargado.")
    total = (0 if (models_dir / m["file"]).exists() else m["size"]) + (mm[1] if mm else 0)
    have = 0 if (models_dir / m["file"]).exists() else _have(m, _part(m, models_dir))
    free = shutil.disk_usage(models_dir).free
    if free < (total - have) + 1 * GB:
        raise ValueError(f"No hay espacio en el disco: hacen falta {(total - have) / GB:.1f} GB y quedan {free / GB:.1f} GB.")
    with _lock:
        j = jobs.get(mid)
        if j and j["state"] in ("descargando", "comprobando"):
            raise ValueError("Ya se está descargando.")
        j = jobs[mid] = {"state": "descargando", "done": have, "total": total, "speed": None, "error": None,
                         "t": time.time(), "cancel": False}
    threading.Thread(target=_download, args=(m, models_dir, j), daemon=True).start()
    return public(j)


def cancel(mid):
    j = jobs.get(mid)
    if j and j["state"] in ("descargando", "comprobando"):
        j["cancel"] = True
        return True
    return False


def public(j):
    return {k: v for k, v in j.items() if k != "cancel"} if j else None


def _hasher(sha, size):
    """SHA-256, o «git:<sha1>»: la huella de git de un archivo pequeño (sha1 de «blob <tamaño>\\0» + contenido)."""
    if sha.startswith("git:"):
        h = hashlib.sha1()
        h.update(b"blob %d\0" % size)
        return h, sha[4:]
    return hashlib.sha256(), sha


def _fetch(url, part, size, sha, j, base):
    """Descarga (o termina de descargar) un archivo en `part` y comprueba tamaño y suma (_hasher).
    j["done"] = base + lo descargado de este archivo."""
    h, want = _hasher(sha, size)
    have = part.stat().st_size if part.exists() else 0
    if have > size:
        part.unlink()
        have = 0
    if have:  # reanudar: la suma se calcula sobre lo que ya hay
        with open(part, "rb") as f:
            for blk in iter(lambda: f.read(1 << 20), b""):
                if j["cancel"]:
                    raise InterruptedError
                h.update(blk)
    j["done"] = base + have
    for attempt in range(6):
        if have >= size:
            break
        req = urllib.request.Request(url, headers=dict(UA, Range=f"bytes={have}-") if have else UA)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                if have and r.status != 206:  # el servidor no reanuda: empezar de cero
                    have, h = 0, _hasher(sha, size)[0]
                    part.unlink(missing_ok=True)
                t0, n0 = time.time(), have
                with open(part, "ab") as f:
                    while True:
                        if j["cancel"]:
                            raise InterruptedError
                        blk = r.read(1 << 20)
                        if not blk:
                            break
                        f.write(blk)
                        h.update(blk)
                        have += len(blk)
                        j["done"] = base + have
                        dt = time.time() - t0
                        if dt > 1:
                            j["speed"] = round((have - n0) / dt)
        except InterruptedError:
            raise  # cancelada: no es un fallo de conexión (InterruptedError hereda de OSError)
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            if isinstance(e, urllib.error.HTTPError) and e.code in (401, 403, 404):
                raise ValueError(f"Hugging Face respondió {e.code}: el archivo ya no está disponible.")
            if attempt == 5:
                raise ValueError("Se cortó la conexión varias veces. Vuelve a intentarlo para seguir donde se quedó.")
            time.sleep(3 * (attempt + 1))
    if have != size or h.hexdigest() != want:
        part.unlink(missing_ok=True)
        raise ValueError(f"El archivo descargado ({part.name}) no coincide con el original (suma distinta). "
                         "Se ha borrado: vuelve a intentarlo.")


def _safe_name(fn):
    p = Path(fn)
    if p.is_absolute() or ".." in p.parts or not p.parts:
        raise ValueError(f"nombre de archivo no válido en el catálogo: {fn}")
    return p


def _download(m, models_dir, j):
    part = _part(m, models_dir)
    mpart = Path(models_dir) / (mmproj_name(m["file"]) + ".part")
    try:
        part.parent.mkdir(parents=True, exist_ok=True)
        if m["format"] == "mlx":
            part.mkdir(parents=True, exist_ok=True)
            base = 0
            for fn, size, sha in m["files"]:
                dest = part / _safe_name(fn)
                dest.parent.mkdir(parents=True, exist_ok=True)
                url = f"https://huggingface.co/{m['repo']}/resolve/{m['rev']}/{urllib.parse.quote(fn)}"
                _fetch(url, dest, size, sha, j, base)
                base += size
            j["state"] = "comprobando"
        else:
            base = 0
            if not (Path(models_dir) / m["file"]).exists():  # si ya está, sólo falta el proyector de visión
                url = f"https://huggingface.co/{m['repo']}/resolve/{m.get('rev', 'main')}/{urllib.parse.quote(m['src'])}"
                _fetch(url, part, m["size"], m["sha256"], j, 0)
                part.replace(Path(models_dir) / m["file"])
                base = m["size"]
            mm = m.get("mmproj")
            if mm and not find_mmproj(models_dir, m["file"]):
                url = f"https://huggingface.co/{m['repo']}/resolve/{m.get('rev', 'main')}/{urllib.parse.quote(mm[0])}"
                _fetch(url, mpart, mm[1], mm[2], j, base)
                mpart.replace(Path(models_dir) / mmproj_name(m["file"]))
            j.update(state="hecho", done=j["total"], speed=None)
            return
        part.replace(Path(models_dir) / m["file"])
        j.update(state="hecho", done=m["size"], speed=None)
    except InterruptedError:
        if part.is_dir():
            shutil.rmtree(part, ignore_errors=True)
        else:
            part.unlink(missing_ok=True)
        mpart.unlink(missing_ok=True)
        j.update(state="cancelado", done=0, speed=None)
    except (ValueError, OSError) as e:
        j.update(state="error", error=str(e), speed=None)


def migrate(models_dir):
    """Pasa a <autor>/<repositorio>/ (model_path) los modelos del catálogo que estaban donde se guardaban antes de la
    2.0.12, con su mmproj, y los archivos sueltos que se enlazaron a mano en esa estructura (el enlace se cambia por
    el archivo). No toca lo que no reconoce. Devuelve {ruta antigua: ruta nueva}."""
    d = Path(models_dir)
    moved = {}
    if not d.is_dir():
        return moved

    def move(old_rel, new_rel):
        old, new = d / old_rel, d / new_rel
        if new.is_symlink():  # enlace hecho a mano al archivo antiguo: se cambia por el archivo
            try:
                if new.resolve() != old.resolve():
                    return False
            except OSError:
                return False
            new.unlink()
        elif new.exists():
            return False
        new.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(old), str(new))
        return True

    pairs = [(legacy_path(m), m["file"]) for m in MODELS + MLX_MODELS]
    root = d.resolve()
    for link in d.rglob("*.gguf"):
        if link.is_symlink() and link.parent != d and not link.name.startswith("mmproj"):
            try:
                t = link.resolve()
            except OSError:
                continue
            if t.parent == root and t.is_file():
                pairs.append((t.name, link.relative_to(d).as_posix()))
    for old_rel, new_rel in pairs:
        old = d / old_rel
        if old_rel == new_rel or new_rel in moved.values() or not old.exists() or old.is_symlink():
            continue
        try:
            if not move(old_rel, new_rel):
                continue
            moved[old_rel] = new_rel
            om = d / ("mmproj-" + Path(old_rel).name)
            if new_rel.endswith(".gguf") and om.is_file() and not om.is_symlink():
                move(om.name, mmproj_name(new_rel))
        except OSError:
            pass  # p. ej. en Windows, si otro programa tiene el archivo abierto: se intentará la próxima vez
    try:
        (d / "mlx").rmdir()  # sólo si se ha quedado vacía
    except OSError:
        pass
    return moved


# ---------------------------------------------------------------- buscador de Hugging Face (administrador)
HF_API = "https://huggingface.co/api/models"
HF_AUTHORS = {"gguf": ["unsloth", "bartowski", "ggml-org", "lmstudio-community"],
              "mlx": ["mlx-community", "lmstudio-community"]}
HF_SKIP = ("uncensored", "abliterat", "obliterat", "heretic", "nsfw", "erotic", "roleplay", "rp-")
MLX_EXT = (".json", ".safetensors", ".jinja", ".txt", ".model", ".tiktoken")  # lo que necesita mlx-lm
HF = {}              # id -> entrada creada desde el buscador (para start/cancel)
_hf_cache = {}       # url -> (t, datos)
_REPO = re.compile(r"^[A-Za-z0-9][\w.-]{0,95}/[A-Za-z0-9][\w.-]{0,95}$")
_SPLIT = re.compile(r"-\d{5}-of-\d{5}\.gguf$", re.I)


def _hf_get(url, ttl=300):
    c = _hf_cache.get(url)
    if c and time.time() - c[0] < ttl:
        return c[1]
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        raise ValueError("Ese modelo no existe en Hugging Face." if e.code in (401, 404)
                         else f"Hugging Face respondió {e.code}. Prueba dentro de un rato.")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        raise ValueError("No se pudo consultar Hugging Face: comprueba la conexión a internet.")
    if len(_hf_cache) > 200:
        _hf_cache.clear()
    _hf_cache[url] = (time.time(), data)
    return data


def hf_formats():
    return ["gguf", "mlx"] if MLX else ["gguf"]


def _skip(repo):
    return any(w in repo.lower() for w in HF_SKIP)


def hf_search(q, fmt):
    """Repositorios de los autores de confianza que coinciden con q, de más a menos descargados."""
    q = " ".join(str(q).split())[:80]
    if len(q) < 2:
        raise ValueError("Escribe al menos 2 letras del nombre del modelo.")
    if fmt not in hf_formats():
        raise ValueError("Formato no disponible en este equipo.")
    out, errs = [], []

    def one(author):
        qs = urllib.parse.urlencode([("search", q), ("author", author), ("filter", fmt), ("sort", "downloads"),
                                     ("direction", "-1"), ("limit", "30")] +
                                    [("expand[]", k) for k in ("downloads", "likes", "lastModified", "tags", "gated")])
        try:
            out.extend(_hf_get(f"{HF_API}?{qs}"))
        except ValueError as e:
            errs.append(str(e))
    ts = [threading.Thread(target=one, args=(a,)) for a in HF_AUTHORS[fmt]]
    [t.start() for t in ts]
    [t.join() for t in ts]
    if errs and not out:
        raise ValueError(errs[0])
    res = []
    for d in out:
        repo = d.get("id") or ""
        if not _REPO.match(repo) or _skip(repo) or d.get("gated") or fmt not in (d.get("tags") or []):
            continue
        res.append({"repo": repo, "author": repo.split("/")[0], "name": repo.split("/")[1],
                    "downloads": d.get("downloads") or 0, "likes": d.get("likes") or 0,
                    "updated": (d.get("lastModified") or "")[:10], "url": f"https://huggingface.co/{repo}"})
    res.sort(key=lambda x: -x["downloads"])
    return res[:40]


def _is_moe(repo, cfg=None):
    cfg = cfg or {}
    tc = cfg.get("text_config") if isinstance(cfg.get("text_config"), dict) else {}
    if any((c.get(k) or 0) > 1 for c in (cfg, tc) for k in ("num_experts", "num_local_experts", "n_routed_experts")):
        return True
    return bool(re.search(r"(?i)[-_]A\d+(\.\d+)?B\b", repo))


def _mlx_supports(model_type):
    """True/False si mlx-lm sabe cargar ese tipo de modelo; None si no se puede saber."""
    if not model_type or not re.fullmatch(r"\w+", model_type):
        return None
    try:
        if importlib.util.find_spec(f"mlx_lm.models.{model_type}") is not None:
            return True
        from mlx_lm.utils import MODEL_REMAPPING  # p. ej. «mistral» se carga como «llama»
        mt = MODEL_REMAPPING.get(model_type)
        return bool(mt and importlib.util.find_spec(f"mlx_lm.models.{mt}") is not None)
    except Exception:
        return None


def _hf_id(repo, fn):
    return "hf-" + hashlib.sha1(f"{repo}\0{fn}".encode()).hexdigest()[:16]


def hf_files(repo, fmt, models_dir, host, sysm, gpu_ok=True):
    """Lo que se puede descargar de un repositorio: cada cuantización (GGUF) o la carpeta entera (MLX)."""
    repo = str(repo)
    if fmt not in hf_formats() or not _REPO.match(repo) or repo.split("/")[0] not in HF_AUTHORS[fmt] or _skip(repo):
        raise ValueError("Sólo se pueden descargar modelos de los autores de la lista.")
    d = _hf_get(f"{HF_API}/{urllib.parse.quote(repo, safe='/')}?blobs=true")
    rev = d.get("sha") or ""
    if not re.fullmatch(r"[0-9a-f]{40}", rev) or d.get("gated") or d.get("private") or d.get("disabled"):
        raise ValueError("Ese modelo no se puede descargar sin cuenta de Hugging Face.")
    sib = [s for s in d.get("siblings") or [] if isinstance(s.get("rfilename"), str) and isinstance(s.get("size"), int)]
    cfg = d.get("config") if isinstance(d.get("config"), dict) else {}
    name = repo.split("/")[1]
    info = {"repo": repo, "rev": rev, "format": fmt, "url": f"https://huggingface.co/{repo}", "variants": [],
            "updated": (d.get("lastModified") or "")[:10], "arch": None, "supported": None}
    entries_ = []
    if fmt == "gguf":
        info["arch"] = (d.get("gguf") or {}).get("architecture")
        mms = {s["rfilename"].lower(): [s["rfilename"], s["size"], (s.get("lfs") or {}).get("sha256")] for s in sib
               if "/" not in s["rfilename"] and s["rfilename"].lower().startswith("mmproj")
               and s["rfilename"].lower().endswith(".gguf") and (s.get("lfs") or {}).get("sha256")}
        mmproj = next((mms[k] for k in ("mmproj-f16.gguf", "mmproj-bf16.gguf", "mmproj-f32.gguf") if k in mms),
                      next(iter(mms.values()), None))  # visión: el proyector del repositorio (F16 si lo hay)
        if mmproj:
            _safe_name(mmproj[0])
        for s in sib:
            fn = s["rfilename"]
            low = fn.lower()
            sha = (s.get("lfs") or {}).get("sha256")
            if ("/" in fn or not low.endswith(".gguf") or low.startswith(("mmproj", "mtp-", "imatrix")) or "imatrix" in low
                    or _SPLIT.search(fn) or not sha or s["size"] < 50 * 1024 ** 2):
                continue
            _safe_name(fn)
            quant = re.sub(r"(?i)\.gguf$", "", fn)
            quant = quant[len(name.removesuffix("-GGUF")):].lstrip("-_.") if quant.lower().startswith(
                name.lower().removesuffix("-gguf")) else quant
            entries_.append({"id": _hf_id(repo, fn), "name": f"{name.removesuffix('-GGUF')} · {quant or fn}",
                             "label": quant or fn, "repo": repo, "rev": rev, "src": fn, "file": model_path(repo, fn),
                             "size": s["size"],
                             "sha256": sha, "format": "gguf", "moe": _is_moe(repo), "hf": True, "mmproj": mmproj})
        entries_.sort(key=lambda e: e["size"])
    else:
        info["arch"] = cfg.get("model_type")
        info["supported"] = _mlx_supports(info["arch"])
        files = []
        for s in sib:
            fn = s["rfilename"]
            if not fn.lower().endswith(MLX_EXT) or fn.startswith("."):
                continue
            _safe_name(fn)
            sha = (s.get("lfs") or {}).get("sha256")
            blob = s.get("blobId") or ""
            if sha:
                files.append([fn, s["size"], sha])
            elif re.fullmatch(r"[0-9a-f]{40}", blob):
                files.append([fn, s["size"], "git:" + blob])
        if any(f[0] == "config.json" for f in files) and any(f[0].endswith(".safetensors") for f in files):
            size = sum(f[1] for f in files)
            entries_.append({"id": _hf_id(repo, ""), "name": name, "label": "Carpeta completa", "repo": repo, "rev": rev,
                             "file": model_path(repo), "files": files, "size": size, "format": "mlx",
                             "moe": _is_moe(repo, cfg), "hf": True})
    for e in entries_:
        old = HF.get(e["id"])
        j = jobs.get(e["id"])
        if not (old and j and j["state"] in ("descargando", "comprobando")):
            HF[e["id"]] = e  # mientras se descarga se queda la revisión con la que empezó
        f, why = fit(e, host, sysm, gpu_ok)
        inst = is_installed(e, models_dir)
        info["variants"].append({"id": e["id"], "label": e["label"], "name": e["name"], "size": e["size"], "fit": f,
                                 "why": why, "installed": inst, "job": public(j), **vision_view(e, models_dir, inst)})
    return info
