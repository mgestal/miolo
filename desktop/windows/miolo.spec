# PyInstaller: empaqueta Miolo de escritorio para Windows (carpeta dist/Miolo con Miolo.exe).
#   pyinstaller --noconfirm --clean desktop/windows/miolo.spec
# llama.cpp no va aquí: la compilación automática lo copia después a dist/Miolo/llama/{vulkan,cpu}.
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent.parent  # noqa: F821  (SPECPATH lo define PyInstaller)
VERSION = (ROOT / "desktop" / "version.txt").read_text().strip() if (ROOT / "desktop" / "version.txt").exists() else ""
APP_MODULES = ["app", "providers", "router", "memory", "links", "hostinfo", "engine", "catalog", "keystore", "pdftext", "sync", "transfer", "home", "extapi"]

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
# Pantalla de carga: la muestra el propio ejecutable desde el primer instante (antes de Python y de WebView2, que en
# frío puede tardar bastantes segundos) y launcher.py la cierra cuando la interfaz ya se ve.
loading = f"Cargando Miolo {VERSION}…" if VERSION else "Cargando Miolo…"
splash = Splash(  # noqa: F821
    str(ROOT / "desktop" / "windows" / "splash.png"),
    binaries=a.binaries,
    datas=a.datas,
    text_pos=(max(10, 230 - round(len(loading) * 3.6)), 236),  # esquina inferior izquierda; centrado aproximado
    text_size=10,
    text_color="#374151",
    text_default=loading,
    always_on_top=True,
)
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    splash,
    [("X utf8", None, "OPTION")],  # UTF-8 al leer y escribir ficheros, como en Linux
    exclude_binaries=True,
    name="Miolo",
    console=False,
    icon=str(ROOT / "desktop" / "windows" / "miolo.ico"),
)
coll = COLLECT(exe, a.binaries, a.datas, splash.binaries, name="Miolo")  # noqa: F821
