# PyInstaller: empaqueta Miolo de escritorio para Windows (carpeta dist/Miolo con Miolo.exe).
#   pyinstaller --noconfirm --clean desktop/windows/miolo.spec
# llama.cpp no va aquí: la compilación automática lo copia después a dist/Miolo/llama/{vulkan,cpu}.
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent.parent  # noqa: F821  (SPECPATH lo define PyInstaller)
APP_MODULES = ["app", "providers", "router", "memory", "links", "hostinfo", "engine", "catalog", "keystore", "pdftext", "sync", "transfer"]

datas = [
    (str(ROOT / "index.html"), "."),
    (str(ROOT / "modelos.html"), "."),
    (str(ROOT / "sw.js"), "."),
    (str(ROOT / "manual"), "manual"),
    (str(ROOT / "vendor"), "vendor"),
    (str(ROOT / "icons"), "icons"),
    (str(ROOT / "desktop" / "windows" / "miolo.ico"), "."),
] + ([(str(ROOT / "desktop" / "version.txt"), ".")] if (ROOT / "desktop" / "version.txt").exists() else []) + collect_data_files("tzdata") + collect_data_files("webview")

a = Analysis(
    [str(ROOT / "desktop" / "launcher.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=APP_MODULES + collect_submodules("tzdata") + collect_submodules("pypdf") + ["webview.platforms.edgechromium",
                                                                 "webview.platforms.winforms"],
    excludes=["unittest", "pydoc_data", "lib2to3", "test"],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [("X utf8", None, "OPTION")],  # UTF-8 al leer y escribir ficheros, como en Linux
    exclude_binaries=True,
    name="Miolo",
    console=False,
    icon=str(ROOT / "desktop" / "windows" / "miolo.ico"),
)
coll = COLLECT(exe, a.binaries, a.datas, name="Miolo")  # noqa: F821
