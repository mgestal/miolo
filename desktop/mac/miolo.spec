# PyInstaller: empaqueta Miolo de escritorio para macOS con chip Apple (dist/Miolo.app).
#   pyinstaller --noconfirm --clean desktop/mac/miolo.spec
# llama.cpp (Metal) no va aquí: la compilación automática lo copia después a Miolo.app/Contents/MacOS/llama/metal.
# MLX (mlx y mlx-lm) sí: el servidor MLX es el mismo ejecutable con --mlx-server (ver mlxserve.py).
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules, copy_metadata

ROOT = Path(SPECPATH).parent.parent  # noqa: F821  (SPECPATH lo define PyInstaller)
APP_MODULES = ["app", "providers", "router", "memory", "links", "hostinfo", "engine", "catalog", "keystore", "pdftext",
               "sync", "transfer", "mlxserve", "home", "extapi"]
VERSION = (ROOT / "desktop" / "version.txt").read_text().strip() if (ROOT / "desktop" / "version.txt").exists() else "0.0.0"

datas = [
    (str(ROOT / "index.html"), "."),
    (str(ROOT / "modelos.html"), "."),
    (str(ROOT / "sw.js"), "."),
    (str(ROOT / "models_mlx.json"), "."),
    (str(ROOT / "manual"), "manual"),
    (str(ROOT / "vendor"), "vendor"),
    (str(ROOT / "icons"), "icons"),
] + ([(str(ROOT / "desktop" / "version.txt"), ".")] if (ROOT / "desktop" / "version.txt").exists() else []) \
  + collect_data_files("webview")
binaries = []
hidden = APP_MODULES + collect_submodules("pypdf") + ["webview.platforms.cocoa", "certifi"]
datas += collect_data_files("certifi")  # cacert.pem: certificados para HTTPS (ver use_bundled_certs en launcher.py)

# MLX: bibliotecas nativas y mlx.metallib (los núcleos de la gráfica)
for pkg in ("mlx", "mlx_lm"):
    d, b, h = collect_all(pkg)
    datas, binaries, hidden = datas + d, binaries + b, hidden + h
# transformers (sólo el tokenizador de cada modelo): carga sus clases por nombre, así que se incluyen todos los
# tokenizadores y configuraciones, pero no los modelos de PyTorch.
hidden += collect_submodules(
    "transformers",
    filter=lambda n: not n.startswith("transformers.models.") or n.count(".") <= 2
    or n.rsplit(".", 1)[-1].startswith(("tokenization_", "configuration_", "auto", "modeling_auto")) or ".auto." in n)
datas += collect_data_files("transformers", include_py_files=False)


def _meta(*names):  # transformers comprueba las versiones de sus dependencias al importarse
    out = []
    for n in names:
        try:
            out += copy_metadata(n)
        except Exception as e:
            print("sin metadatos:", n, e)
    return out


datas += _meta("transformers", "tokenizers", "huggingface_hub", "safetensors", "numpy", "tqdm", "regex", "pyyaml",
               "filelock", "packaging", "fsspec", "httpx2", "typer", "click", "kernels", "hf-xet", "sentencepiece",
               "protobuf", "jinja2", "mlx", "mlx-lm", "mlx-metal")

a = Analysis(  # noqa: F821
    [str(ROOT / "desktop" / "launcher.py")],
    pathex=[str(ROOT)],
    datas=datas,
    binaries=binaries,
    hiddenimports=hidden,
    excludes=["unittest", "pydoc_data", "lib2to3", "test", "torch", "tensorflow", "flax", "jax", "tkinter.test"],
    noarchive=False,
    module_collection_mode={"transformers": "pyz+py", "mlx_lm": "pyz+py"},  # leen su propio código fuente
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [("X utf8", None, "OPTION")],
    exclude_binaries=True,
    name="Miolo",
    console=False,
    argv_emulation=False,
    target_arch="arm64",
)
coll = COLLECT(exe, a.binaries, a.datas, name="Miolo")  # noqa: F821
app = BUNDLE(  # noqa: F821
    coll,
    name="Miolo.app",
    icon=str(ROOT / "desktop" / "mac" / "miolo.icns") if (ROOT / "desktop" / "mac" / "miolo.icns").exists() else None,
    bundle_identifier="io.github.miolo",
    version=VERSION,
    info_plist={
        "CFBundleName": "Miolo",
        "CFBundleDisplayName": "Miolo",
        "CFBundleShortVersionString": VERSION.split("-")[0],
        "CFBundleVersion": VERSION,
        "LSMinimumSystemVersion": "14.0",
        "LSApplicationCategoryType": "public.app-category.productivity",
        "NSHighResolutionCapable": True,
        "NSMicrophoneUsageDescription": "Miolo usa el micrófono para dictar preguntas cuando lo pides.",
        "NSHumanReadableCopyright": "Miolo",
    },
)
