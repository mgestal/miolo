"""Catálogo de modelos locales que se pueden descargar desde Miolo (de Hugging Face).

* GGUF (llama.cpp, todos los equipos): un archivo por modelo.
* MLX (sólo Mac con chip Apple, ver mlxserve.py): una carpeta por modelo, con la lista de archivos en
  models_mlx.json y la revisión del repositorio fijada.
Cada archivo lleva el tamaño exacto y la suma SHA-256: la descarga se comprueba entera antes de darla por buena.
Sólo se descargan los archivos de estas listas (nunca una dirección que mande el navegador).

fit(): estima si un modelo irá fluido en este equipo según la memoria de la gráfica (o la memoria unificada
del Mac) y la RAM.
"""
import hashlib
import json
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
for _m in MODELS:
    _m["format"] = "gguf"


def _load_mlx():
    try:
        data = json.loads(Path(__file__).with_name("models_mlx.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    for m in data:
        m["format"] = "mlx"
        m["file"] = "mlx/" + m["repo"].split("/")[-1]  # carpeta dentro de la de modelos
    return data


MLX_MODELS = _load_mlx()
MLX = False  # lo activa app.py si este equipo puede usar MLX (Mac con chip Apple)
BY_ID = {m["id"]: m for m in MODELS + MLX_MODELS}


def entries():
    return MODELS + (MLX_MODELS if MLX else [])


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
        e.update(moe=bool(m.get("moe")), fit=f, why=why, installed=is_installed(m, models_dir),
                 url=f"https://huggingface.co/{m['repo']}", job=public(jobs.get(m["id"])))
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
    m = BY_ID.get(mid)
    if not m or m not in entries():
        raise ValueError("modelo desconocido")
    models_dir = Path(models_dir)
    models_dir.mkdir(parents=True, exist_ok=True)
    if (models_dir / m["file"]).exists():
        raise ValueError("Ese modelo ya está descargado.")
    part = _part(m, models_dir)
    have = _have(m, part)
    free = shutil.disk_usage(models_dir).free
    if free < (m["size"] - have) + 1 * GB:
        raise ValueError(f"No hay espacio en el disco: hacen falta {(m['size'] - have) / GB:.1f} GB y quedan {free / GB:.1f} GB.")
    with _lock:
        j = jobs.get(mid)
        if j and j["state"] in ("descargando", "comprobando"):
            raise ValueError("Ya se está descargando.")
        j = jobs[mid] = {"state": "descargando", "done": have, "total": m["size"], "speed": None, "error": None,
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


def _fetch(url, part, size, sha, j, base):
    """Descarga (o termina de descargar) un archivo en `part` y comprueba tamaño y SHA-256.
    j["done"] = base + lo descargado de este archivo."""
    h = hashlib.sha256()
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
                    have, h = 0, hashlib.sha256()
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
    if have != size or h.hexdigest() != sha:
        part.unlink(missing_ok=True)
        raise ValueError("El archivo descargado no coincide con el original (suma SHA-256 distinta). "
                         "Se ha borrado: vuelve a intentarlo.")


def _safe_name(fn):
    p = Path(fn)
    if p.is_absolute() or ".." in p.parts or not p.parts:
        raise ValueError(f"nombre de archivo no válido en el catálogo: {fn}")
    return p


def _download(m, models_dir, j):
    part = _part(m, models_dir)
    try:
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
            url = f"https://huggingface.co/{m['repo']}/resolve/main/{m['file']}"
            _fetch(url, part, m["size"], m["sha256"], j, 0)
            j["state"] = "comprobando"
        part.replace(Path(models_dir) / m["file"])
        j.update(state="hecho", done=m["size"], speed=None)
    except InterruptedError:
        if part.is_dir():
            shutil.rmtree(part, ignore_errors=True)
        else:
            part.unlink(missing_ok=True)
        j.update(state="cancelado", done=0, speed=None)
    except (ValueError, OSError) as e:
        j.update(state="error", error=str(e), speed=None)
