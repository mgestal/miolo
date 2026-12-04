"""Miolo de escritorio: arranca el servidor de Miolo en este equipo y lo muestra en su propia ventana.

* Un solo usuario y sin contraseña: en cada arranque se genera un token aleatorio que sólo conoce la ventana
  de Miolo; el servidor sólo escucha en 127.0.0.1 y rechaza cualquier otra petición.
* Datos (sesiones, memoria, configuración), claves y modelos se guardan en la carpeta del usuario:
  Windows: %LOCALAPPDATA%\\Miolo · macOS: ~/Library/Application Support/Miolo · Linux: ~/.local/share/miolo
* La ventana es pywebview (WebView2 en Windows, WebKit en macOS). Si no se puede crear, se abre el navegador
  y una ventanita para cerrar Miolo.
* Al cerrar la ventana se para el modelo local y el servidor.

Opciones: --browser (usar el navegador en vez de la ventana), --selftest <fichero.json> (pruebas sin ventana,
para la compilación automática). --mlx-server … es de uso interno: el servidor de modelos MLX en el Mac
(mlxserve.py), que Miolo arranca como proceso aparte con el mismo ejecutable.
"""
import json
import os
import secrets
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
HERE = Path(sys._MEIPASS) if FROZEN else Path(__file__).resolve().parent  # noqa: SLF001
APP_DIR = HERE if FROZEN else HERE.parent  # código de Miolo (app.py, index.html…); en el paquete, junto al resto
LLAMA_DIR = (Path(sys.executable).parent / "llama") if FROZEN else Path(os.environ.get("MIOLO_LLAMA_DIR", HERE / "llama"))


def use_bundled_certs():
    """Mac: el Python del paquete no ve los certificados del sistema (Llavero), así que toda conexión HTTPS
    (servidor Miolo, modelos en la nube, buscador, avisos de versión) fallaría con CERTIFICATE_VERIFY_FAILED.
    Se usan los de certifi, que van dentro del paquete; también los heredan los procesos hijos (servidor MLX)."""
    if sys.platform != "darwin" or not FROZEN or os.environ.get("SSL_CERT_FILE"):
        return
    try:
        import certifi
        os.environ["SSL_CERT_FILE"] = certifi.where()
    except Exception as e:  # sin certifi: HTTPS fallará, pero el resto de Miolo funciona
        print("Miolo: sin certificados de certifi:", e, file=sys.stderr)


use_bundled_certs()


def mlx_cmd():
    """Orden para arrancar el servidor MLX, o None si este equipo no puede (sólo Mac con chip Apple y mlx-lm)."""
    if os.environ.get("MIOLO_MLX_CMD"):  # pruebas: la orden ya viene puesta
        return os.environ["MIOLO_MLX_CMD"]
    import platform
    if sys.platform != "darwin" or platform.machine() != "arm64":
        return None
    import importlib.util
    if importlib.util.find_spec("mlx_lm") is None:
        return None
    return json.dumps([sys.executable, "--mlx-server"] if FROZEN else [sys.executable, str(APP_DIR / "mlxserve.py")])


def user_dir():
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "Miolo"
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/Miolo"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "miolo"


def write_private(path, text):
    """Fichero que sólo puede leer este usuario (lleva el token de la ventana)."""
    path = Path(path)
    tmp = path.with_name(f"{path.name}.{secrets.token_hex(4)}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)
    if os.name != "nt":
        os.chmod(path, 0o600)


def free_port(preferred=8090, exclude=()):
    for p in [preferred] + list(range(8091, 8190)):
        if p in exclude:
            continue
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    while True:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            if s.getsockname()[1] not in exclude:
                return s.getsockname()[1]


def ping(port, timeout=1.0):
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/ping", headers={"Host": f"127.0.0.1:{port}"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r).get("app") == "miolo"
    except Exception:
        return False


def setup_logging(base):
    """Sin consola (aplicación de ventana): lo que se imprima va a un registro que se recorta al arrancar."""
    log = base / "miolo.log"
    try:
        if log.exists() and log.stat().st_size > 2_000_000:
            log.replace(base / "miolo.old.log")
        f = open(log, "a", encoding="utf-8", buffering=1)
        f.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} Miolo ===\n")
        sys.stdout = sys.stderr = f
    except OSError:
        pass


def app_version():
    """Versión de esta compilación (la escribe la compilación automática en version.txt)."""
    try:
        return (HERE / "version.txt").read_text(encoding="utf-8").strip() or "0.0.0-dev"
    except OSError:
        return "0.0.0-dev"


class Api:
    """Funciones que la página puede llamar desde la ventana (window.pywebview.api)."""

    def __init__(self, base_url):
        self.base = base_url

    def open_url(self, url):
        url = str(url)
        if url.startswith(self.base):  # páginas de Miolo (manual, detalles…): otra ventana con la misma sesión
            import webview
            webview.create_window("Miolo", url, width=1100, height=820)
        elif url.startswith(("https://", "http://")):
            webbrowser.open(url)

    # Exportar / importar la configuración: la ventana nativa de Windows para elegir el fichero. Devuelve la ruta
    # (la página se la pasa al servidor local, que es quien lee o escribe el fichero) o None si se cancela.
    @staticmethod
    def _dialog(kind, name=""):
        import webview
        fd = getattr(webview, "FileDialog", None)
        mode = getattr(fd, kind) if fd else getattr(webview, kind + "_DIALOG")
        res = webview.windows[0].create_file_dialog(mode, save_filename=name,
                                                    file_types=("Configuración de Miolo (*.miolo)", "Todos (*.*)"))
        if not res:
            return None
        return res if isinstance(res, str) else res[0]

    def save_dialog(self, name):
        path = self._dialog("SAVE", str(name))
        if path and not path.lower().endswith(".miolo"):
            path += ".miolo"
        return path

    def open_dialog(self):
        return self._dialog("OPEN")

    # Aviso al terminar una respuesta con la ventana en segundo plano. WebView2 no deja a la página pedir permiso
    # de notificaciones, así que lo hace el lanzador: botón de la barra de tareas parpadeando y, en Windows,
    # notificación del sistema (globo del área de notificación, que Windows 10/11 muestra como notificación).
    _tray = None

    def notify(self, title, body=""):
        if sys.platform == "darwin":
            return self._notify_mac(str(title), str(body))
        if sys.platform != "win32":
            return False
        import webview
        win = webview.windows[0] if webview.windows else None
        form = getattr(win, "native", None)
        if form is None:
            return False
        shown = False
        try:
            import ctypes
            from ctypes import wintypes

            class FLASHWINFO(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.UINT), ("hwnd", wintypes.HWND), ("dwFlags", wintypes.DWORD),
                            ("uCount", wintypes.UINT), ("dwTimeout", wintypes.DWORD)]
            hwnd = int(str(form.Handle.ToInt64())) if hasattr(form.Handle, "ToInt64") else int(form.Handle)
            fi = FLASHWINFO(ctypes.sizeof(FLASHWINFO), hwnd, 0x3 | 0xC, 0, 0)  # FLASHW_ALL | FLASHW_TIMERNOFG
            ctypes.windll.user32.FlashWindowEx(ctypes.byref(fi))
            shown = True
        except Exception as e:
            print("notify flash:", type(e).__name__, e)
        try:
            import clr  # pythonnet: lo usa ya pywebview para la ventana (WinForms)
            clr.AddReference("System.Windows.Forms")
            clr.AddReference("System.Drawing")
            from System import Action
            from System.Drawing import Icon
            from System.Windows.Forms import NotifyIcon, ToolTipIcon

            def show():
                if Api._tray is None:
                    t = NotifyIcon()
                    ico = HERE / "miolo.ico"
                    t.Icon = Icon(str(ico)) if ico.exists() else form.Icon
                    t.Text = "Miolo"
                    t.BalloonTipClicked += lambda *_: (win.restore(), form.Activate())
                    Api._tray = t
                Api._tray.Visible = True
                Api._tray.ShowBalloonTip(6000, str(title)[:63], str(body)[:255] or " ", ToolTipIcon.Info)
            form.Invoke(Action(show))
            shown = True
        except Exception as e:
            print("notify toast:", type(e).__name__, e)
        return shown


    @staticmethod
    def _notify_mac(title, body):
        """Mac: el icono del Dock da un salto y aparece una notificación del sistema."""
        shown = False
        try:
            from AppKit import NSApp
            from PyObjCTools import AppHelper
            AppHelper.callAfter(lambda: NSApp.requestUserAttention_(10))  # NSInformationalRequest
            shown = True
        except Exception as e:
            print("notify dock:", type(e).__name__, e)
        try:  # el texto va como argumento, nunca dentro del guion
            import subprocess
            subprocess.Popen(["osascript", "-e", "on run argv", "-e",
                              "display notification (item 2 of argv) with title (item 1 of argv)", "-e", "end run",
                              title[:100], body[:250] or " "], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            shown = True
        except Exception as e:
            print("notify mac:", type(e).__name__, e)
        return shown


def has_splash():
    """Hay pantalla de carga si el ejecutable la dejó preparada (variable que pyi_splash borra al importarse,
    por eso también vale que ya esté importado). Sin ella (Mac, o sin empaquetar) ni se intenta: avisaría de error."""
    return "pyi_splash" in sys.modules or "_PYI_SPLASH_IPC" in os.environ


def splash_alive():
    """¿Se está viendo la pantalla de carga del ejecutable (sólo en el paquete de Windows)?"""
    if not has_splash():
        return False
    try:
        import pyi_splash
        return pyi_splash.is_alive()
    except Exception:
        return False


def splash_close():
    if not has_splash():
        return False
    try:
        import pyi_splash
        if pyi_splash.is_alive():
            pyi_splash.close()
    except Exception:
        pass


def run_window(url, base_url, storage):
    import webview
    webview.settings["ALLOW_DOWNLOADS"] = True
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    splash = splash_alive()
    # con pantalla de carga, la ventana espera oculta hasta que la página se ve (si no, se vería en blanco detrás)
    window = webview.create_window("Miolo", url, width=1280, height=860, min_size=(420, 520), js_api=Api(base_url),
                                   text_select=True, hidden=splash)
    if splash:
        shown = threading.Event()

        def reveal(*_):
            if shown.is_set():
                return
            shown.set()
            try:
                window.show()
            finally:
                splash_close()
        window.events.loaded += reveal
        t = threading.Timer(60, reveal)  # pase lo que pase, no dejar la ventana oculta
        t.daemon = True
        t.start()
    icon = HERE / ("miolo.ico" if sys.platform == "win32" else "icons/icon-512.png")
    webview.start(private_mode=False, storage_path=str(storage), icon=str(icon) if icon.exists() else None)
    if Api._tray is not None:  # quitar el icono del área de notificación al cerrar
        try:
            Api._tray.Visible = False
            Api._tray.Dispose()
        except Exception:
            pass


def run_fallback(url):
    """Sin ventana integrada: navegador del sistema y una ventanita para cerrar Miolo."""
    webbrowser.open(url)
    try:
        import tkinter as tk
        root = tk.Tk()
        root.title("Miolo")
        root.geometry("340x130")
        tk.Label(root, text="Miolo está funcionando en tu navegador.", pady=12).pack()
        row = tk.Frame(root)
        row.pack()
        tk.Button(row, text="Abrir otra vez", command=lambda: webbrowser.open(url)).pack(side="left", padx=6)
        tk.Button(row, text="Cerrar Miolo", command=root.destroy).pack(side="left", padx=6)
        root.mainloop()
    except Exception:
        while True:  # sin interfaz alguna: seguir sirviendo hasta que se cierre el proceso
            time.sleep(3600)



def _tiny_pdf(text):
    """PDF mínimo pero válido (con tabla xref), para probar la lectura de PDF."""
    stream = f"BT /F1 18 Tf 20 40 Td ({text}) Tj ET".encode()
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 100]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
            b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream),
            b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, offs = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (i, o)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer\n<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return bytes(out)

def selftest(app, port, token, out_file):
    """Pruebas sin ventana para la compilación automática: servidor, token, detección de gráficas, PDF, claves
    y, si se indica MIOLO_SELFTEST_MODEL, descarga del modelo pequeño, arranque y una respuesta."""
    import hostinfo
    import keystore
    res = {"ok": False, "steps": []}

    def step(name, ok, info=None):
        res["steps"].append({"step": name, "ok": bool(ok), "info": info})
        if not ok:
            raise AssertionError(name)

    def call(path, method="GET", body=None, cookie=True, timeout=30):
        h = {"Host": f"127.0.0.1:{port}", "X-LLM": "1", "Content-Type": "application/json"}
        if cookie:
            h["Cookie"] = f"llm_sess={token}"
        req = urllib.request.Request(f"http://127.0.0.1:{port}/{path}", method=method, headers=h,
                                     data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    try:
        step("utf8_mode", sys.flags.utf8_mode == 1 or not FROZEN, sys.flags.utf8_mode)
        if sys.platform == "darwin" and FROZEN:  # certificados para HTTPS (ver use_bundled_certs)
            ca = os.environ.get("SSL_CERT_FILE", "")
            step("certificados del paquete", ca and Path(ca).is_file() and str(HERE) in ca, ca)
            try:  # vale cualquier respuesta HTTP (GitHub puede dar 403 por límite de peticiones): la conexión
                with urllib.request.urlopen("https://api.github.com/", timeout=20) as r:  # segura ya se hizo
                    https = r.status
            except urllib.error.HTTPError as e:
                https = e.code
            except Exception as e:
                https = repr(e)[:200]
            step("HTTPS con certificado válido", isinstance(https, int), https)
        code, _ = call("api/status", cookie=False)
        step("sin token: 401", code == 401, code)
        t0 = time.time()  # la primera vez lee el equipo (gráfica, memoria…): en los Mac de compilación puede tardar
        code, body = call("api/status", timeout=150)
        st = json.loads(body)
        step("estado con token", code == 200 and st.get("desktop") is True,
             {"seconds": round(time.time() - t0, 1), "host": st.get("host"), "engine": st.get("engine")})
        code, _ = call("")
        step("página principal", code == 200, code)
        step("datos del equipo", st["host"].get("ram_total") and st["system"].get("mem_total"), st["system"])
        keystore.write(keystore.KEY_DIR / "selftest.key", "abc123")
        step("claves cifradas", keystore.read(keystore.KEY_DIR / "selftest.key") == "abc123",
             sorted(p.name for p in keystore.KEY_DIR.iterdir()))
        keystore.delete(keystore.KEY_DIR / "selftest.key")
        import pdftext
        pdf = _tiny_pdf("Hola Miolo")
        txt = pdftext.to_text(pdf)
        step("leer PDF", "Hola Miolo" in txt, txt[:80])
        code, body = call("api/memory", "POST", {"text": "Dato de prueba del autotest"})
        xf = Path(out_file).with_name("selftest.miolo")
        code, body = call("api/export", "POST", {"password": "autotest-123", "path": str(xf)})
        step("exportar configuración cifrada", code == 200 and xf.exists() and b"autotest" not in xf.read_bytes(),
             body.decode()[:200])
        code, body = call("api/import", "POST", {"password": "autotest-123", "path": str(xf)})
        step("importar configuración", code == 200 and json.loads(body).get("memory") == 0, body.decode()[:200])
        code, body = call("api/import", "POST", {"password": "otra-cosa-1", "path": str(xf)})
        step("contraseña mala rechazada", code == 400, body.decode()[:200])
        xf.unlink(missing_ok=True)
        code, body = call("api/server", cookie=True)
        step("servidor sin configurar", code == 200 and json.loads(body).get("user") is None, body.decode()[:200])
        code, body = call("api/downloads")
        step("catálogo de modelos", code == 200 and len(json.loads(body)["models"]) >= 5)
        step("gráficas que ve llama.cpp", True, app.LOCAL.info())
        def try_model(mid, tag):
            """Descarga ese modelo del catálogo, lo elige, lo arranca y le pide una respuesta."""
            code, body = call(f"api/downloads/{mid}", "POST")
            step(f"{tag}: empezar descarga", code == 202, body.decode()[:200])
            for _ in range(900):
                time.sleep(1)
                m = next(m for m in json.loads(call("api/downloads")[1])["models"] if m["id"] == mid)
                j = m["job"]
                if j["state"] not in ("descargando", "comprobando"):
                    break
            step(f"{tag}: descarga comprobada", j["state"] == "hecho", j)
            code, body = call("api/config", "PUT", {"model": m["file"]})
            step(f"{tag}: elegir el modelo", code == 200, body.decode()[:200])
            code, body = call("api/start", "POST")
            step(f"{tag}: arrancar", code == 200, body.decode()[:300])
            for _ in range(240):
                time.sleep(1)
                st = json.loads(call("api/status")[1])
                if st.get("ready") or st.get("service") == "failed":
                    break
            step(f"{tag}: modelo listo", st.get("ready"), {"proc": st.get("proc"), "engine": st.get("engine"),
                                                         "log": app.LOCAL.last_log(25) if not st.get("ready") else None})
            code, body = call("api/chat", "POST", {"messages": [{"role": "user", "content": "Responde sólo: hola"}],
                                                   "max_tokens": 200}, timeout=240)
            text = body.decode("utf-8", "replace")
            step(f"{tag}: respuesta del modelo", code == 200 and '"choices"' in text, text[-400:])
            st = json.loads(call("api/status")[1])
            step(f"{tag}: contadores", True, {"counters": st.get("counters"), "model": st.get("model")})
            call("api/stop", "POST")
            time.sleep(2)

        mid = os.environ.get("MIOLO_SELFTEST_MODEL")
        if mid:
            try_model(mid, "llama.cpp")
        mid = os.environ.get("MIOLO_SELFTEST_MLX")
        if mid:
            step("MLX disponible", app.LOCAL.info().get("mlx"), app.LOCAL.info())
            try_model(mid, "MLX")
        res["ok"] = True
    except Exception as e:
        res["error"] = f"{type(e).__name__}: {e}"
    finally:
        res["host"] = hostinfo.host_info()
        Path(out_file).write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return 0 if res["ok"] else 1


def main():
    args = sys.argv[1:]
    if args[:1] == ["--mlx-server"]:  # proceso del servidor MLX (lo arranca engine.py)
        sys.path.insert(0, str(APP_DIR))
        import mlxserve
        mlxserve.main(args[1:])
        return 0
    base = user_dir()
    (base / "data").mkdir(parents=True, exist_ok=True)
    if FROZEN:
        setup_logging(base)
    lock = base / "instance.json"

    # ¿ya está abierto? Se abre otra ventana del mismo Miolo en lugar de arrancar otro servidor
    try:
        inst = json.loads(lock.read_text(encoding="utf-8"))
        if "--selftest" not in args and ping(inst["port"]):
            url = f"http://127.0.0.1:{inst['port']}/desktop-auth?k={inst['token']}"
            if "--browser" in args:
                splash_close()
                webbrowser.open(url)
            else:
                run_window(url, f"http://127.0.0.1:{inst['port']}/", base / "webview")
            return 0
    except (OSError, ValueError, KeyError):
        pass

    port, token = free_port(), secrets.token_urlsafe(32)
    os.environ.update({
        "MIOLO_DESKTOP": "1", "MIOLO_DESKTOP_TOKEN": token, "WEBUI_HOST": "127.0.0.1", "WEBUI_PORT": str(port),
        "DATA_DIR": str(base / "data"), "MODELS_DIR": str(base / "models"), "MIOLO_KEY_DIR": str(base / "keys"),
        "MIOLO_ENGINE": "process", "MIOLO_LLAMA_DIR": str(LLAMA_DIR), "MIOLO_VERSION": app_version(),
        "LLM_URL": f"http://127.0.0.1:{free_port(port + 1 if port < 8189 else 8091, exclude={port})}",
    })
    if mlx_cmd():
        os.environ["MIOLO_MLX_CMD"] = mlx_cmd()
    sys.path.insert(0, str(APP_DIR))
    import app  # noqa: E402  (lee la configuración de las variables de entorno de arriba)

    srv = app.start_server("127.0.0.1", port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    for _ in range(50):
        if ping(port):
            break
        time.sleep(0.1)
    if "--selftest" in args:
        splash_close()
        out = args[args.index("--selftest") + 1] if len(args) > args.index("--selftest") + 1 else str(base / "selftest.json")
        rc = selftest(app, port, token, out)
        app.shutdown(srv)
        return rc
    write_private(lock, json.dumps({"port": port, "token": token, "pid": os.getpid()}))
    base_url = f"http://127.0.0.1:{port}/"
    url = f"{base_url}desktop-auth?k={token}"
    try:
        if "--browser" in args:
            splash_close()
            run_fallback(url)
        else:
            try:
                run_window(url, base_url, base / "webview")
            except Exception as e:  # sin WebView2 u otro problema con la ventana
                print("ventana:", type(e).__name__, e)
                splash_close()
                run_fallback(url)
    finally:
        try:
            lock.unlink()
        except OSError:
            pass
        app.shutdown(srv)
    return 0


if __name__ == "__main__":
    sys.exit(main())
