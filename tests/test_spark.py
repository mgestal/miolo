"""Proveedor Spark (un equipo propio con Open WebUI) y Spark Auto, contra un Open WebUI falso."""
import json
import os
import socket
import subprocess
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import _env

ASKED = []  # cuerpos de las preguntas que han llegado al Open WebUI falso
MODELS = [("gemma4:31b-it-q4_K_M", 262144, ["completion", "vision", "thinking"]), ("gemma3:1b", 32768, ["completion"]),
          ("medgemma2:26b-gguf-bf16", 262144, ["completion", "vision", "thinking"]), ("nomic-embed", 8192, ["embedding"])]
BROKEN = set()  # modelos que fallan
LOADED = set()  # modelos cargados en memoria


class FakeOpenWebUI(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, raw, mime="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.headers.get("Authorization") != "Bearer sk-prueba":
            return self.reply(401, b'{"detail": "Not authenticated"}')
        if self.path == "/ollama/api/ps":
            return self.reply(200, json.dumps({"models": [{"model": m} for m in LOADED]}).encode())
        self.reply(200, json.dumps({"data": [{"id": i, "name": i, "ollama": {"model": i, "details": {"context_length": c}, "capabilities": k}}
                                             for i, c, k in MODELS]}).encode())

    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        ASKED.append(b)
        if b["model"] in BROKEN:
            return self.reply(500, b'{"detail": "sin memoria"}')
        LOADED.add(b["model"])
        out = [{"model": b["model"], "choices": [{"index": 0, "delta": {"content": "Hola desde " + b["model"]}}]},
               {"model": b["model"], "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 4}}]
        self.reply(200, "".join(f"data: {json.dumps(x)}\n\n" for x in out).encode() + b"data: [DONE]\n\n", "text/event-stream")


def start(name, **env):
    """Arranca un Miolo aparte (datos y claves propios) y devuelve (puerto, proceso)."""
    port = free_port()
    e = dict(os.environ, DATA_DIR=str(_env.TMP / f"data-{name}"), MIOLO_KEY_DIR=str(_env.TMP / f"keys-{name}"),
             WEBUI_PORT=str(port), WEBUI_HOST="127.0.0.1", LLM_URL="http://127.0.0.1:9", MIOLO_ENGINE="process",
             MIOLO_LLAMA_DIR=str(_env.TMP / "no-llama"))
    for k in ("MIOLO_DESKTOP", "MIOLO_DESKTOP_TOKEN"):
        e.pop(k, None)
    e.update(env)
    proc = subprocess.Popen([sys.executable, str(_env.ROOT / "app.py")], env=e, cwd=str(_env.TMP),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2).close()
            break
        except urllib.error.HTTPError:
            break
        except OSError:
            time.sleep(0.2)
    return port, proc


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class SparkTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeOpenWebUI)
        threading.Thread(target=cls.fake.serve_forever, daemon=True).start()
        cls.port, cls.proc = start("spark", INITIAL_USERS="zzadmin:admin,zzbea:user")
        cls.cookie = None
        cls.call("POST", "api/login", {"username": "zzadmin", "password": "zzadmin"})
        cls.call("POST", "api/password", {"current": "zzadmin", "new": "zzadmin-2"})
        cls.call("PUT", "api/keys/sp", {"value": "sk-prueba"})  # por la web: en Windows se guardan cifradas
        cls.call("PUT", "api/keys/sp-url", {"value": f"http://127.0.0.1:{cls.fake.server_port}/"})
        cls.call("PUT", "api/providers/kl", {"state": "off"})  # Kilo no necesita clave: que no salga a internet

    @classmethod
    def tearDownClass(cls):
        for p in (cls.proc, getattr(cls, "desk_proc", None)):
            if p:
                p.terminate()
                p.wait(10)
        cls.fake.server_close()

    @classmethod
    def call(cls, method, path, body=None, desk=False):
        h = {"X-LLM": "1", "Content-Type": "application/json", "Cookie": "llm_sess=zz-token" if desk else cls.cookie or ""}
        req = urllib.request.Request(f"http://127.0.0.1:{cls.desk_port if desk else cls.port}/{path}", None if body is None else json.dumps(body).encode(),
                                     h, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                if r.headers.get("Set-Cookie") and not desk:
                    cls.cookie = r.headers["Set-Cookie"].split(";")[0]
                code, raw = r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            code, raw = e.code, e.read().decode()
        try:
            return code, json.loads(raw)
        except ValueError:
            return code, raw

    def ask(self, text, desk=False, **extra):
        """(respuesta completa, modelos a los que se ha preguntado)."""
        ASKED.clear()
        raw = self.call("POST", "api/chat", {"messages": [{"role": "user", "content": text}], **extra}, desk)[1]
        return raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False), [b["model"] for b in ASKED]

    def use(self, active, desk=False):
        code, r = self.call("PUT", "api/config", {"active": active}, desk)
        self.assertEqual(code, 200, r)

    def test_1_listed_and_manual_by_default(self):
        cfg = self.call("GET", "api/config")[1]
        sp = next(p for p in cfg["providers"] if p["id"] == "sp")
        self.assertEqual([m["id"] for m in sp["models"]], ["gemma3:1b", "gemma4:31b-it-q4_K_M", "medgemma2:26b-gguf-bf16"])
        g = sp["models"][1]
        self.assertEqual((g["context"], g["vision"], g["reasoning"]), (262144, True, True))
        self.assertIn("auto:spark", [p["key"] for p in cfg["auto_profiles"]])
        state = {p["id"]: p["state"] for p in self.call("GET", "api/providers")[1]}
        self.assertEqual(state["sp"], "manual")   # Miolo automático no lo usa si el administrador no lo cambia
        self.assertNotIn("sk-prueba", json.dumps(cfg))

    def test_2_chosen_model_and_think(self):
        self.use("sp:gemma4:31b-it-q4_K_M")
        for think in (True, False):
            out, models = self.ask("hola", chat_template_kwargs={"enable_thinking": think})
            self.assertEqual(models, ["gemma4:31b-it-q4_K_M"])
            self.assertEqual(ASKED[0]["params"], {"think": think})
            self.assertIn("Hola desde gemma4", out)

    def test_3_spark_auto(self):
        self.use("auto:spark")
        out, models = self.ask("¿Cuál es la capital de Francia?")
        self.assertEqual(models, ["gemma4:31b-it-q4_K_M"])   # ni el diminuto ni el de medicina
        self.assertIn("Spark Auto", out)
        self.assertEqual(self.ask("¿Qué síntomas tiene la diabetes?")[1], ["medgemma2:26b-gguf-bf16"])
        BROKEN.add("gemma4:31b-it-q4_K_M")
        try:
            out, models = self.ask("Escribe un saludo")
            self.assertEqual(models[0], "gemma4:31b-it-q4_K_M")
            self.assertEqual(len(models), 2)                  # falla el primero: responde otro de Spark
            self.assertIn("Hola desde " + models[1], out)
        finally:
            BROKEN.clear()

    def test_3b_desktop_through_the_server(self):
        """Miolo de escritorio de un usuario normal, sin clave ni dirección de Spark: lo usa a través del servidor."""
        cls = type(self)
        cls.desk_port, cls.desk_proc = start("spark-desk", MIOLO_DESKTOP="1", MIOLO_DESKTOP_TOKEN="zz-token")
        autos = lambda: [p["key"] for p in self.call("GET", "api/config", desk=True)[1]["auto_profiles"]]
        self.assertNotIn("auto:spark", autos())                # sin conectar a un servidor
        admin, cls.cookie = cls.cookie, None                   # zzbea estrena su contraseña en la web
        self.call("POST", "api/login", {"username": "zzbea", "password": "zzbea"})
        self.call("POST", "api/password", {"current": "zzbea", "new": "clave-bea-123"})
        cls.cookie = admin
        code, r = self.call("POST", "api/server/login", {"url": f"http://127.0.0.1:{self.port}", "username": "zzbea",
                                                         "password": "clave-bea-123"}, desk=True)
        self.assertEqual(code, 200, r)
        self.assertIn("auto:spark", autos())
        self.use("auto:spark", desk=True)
        self.call("POST", "api/memory", {"text": "Mi bicicleta es azul", "pin": True, "local": True}, desk=True)
        out, models = self.ask("¿Qué síntomas tiene la gripe?", desk=True, memory=True)
        self.assertEqual(models, ["medgemma2:26b-gguf-bf16"], out)
        self.assertIn("Hola desde medgemma2", out)
        self.assertNotIn("bicicleta", json.dumps(ASKED, ensure_ascii=False))   # las notas 🔒 no salen
        self.use("sp:gemma4:31b-it-q4_K_M", desk=True)
        self.assertIn("Hola desde gemma4", self.ask("hola", desk=True, chat_template_kwargs={"enable_thinking": True})[0])
        self.assertEqual(ASKED[0]["params"], {"think": True})
        self.assertFalse((_env.TMP / "keys-spark-desk" / "spark.key").exists())   # la clave no sale del servidor
        # sin la sesión del equipo, el puente no responde
        self.assertEqual(self.call("POST", "api/share/spark/chat/completions", {"model": "gemma3:1b", "messages": []})[0], 401)

    def test_3c_loaded_or_stopped(self):
        """La lista dice qué modelos están cargados y, al preguntar a uno parado, se avisa de que se está cargando."""
        g, m = "gemma4:31b-it-q4_K_M", "medgemma2:26b-gguf-bf16"
        for desk in (False, True):                              # en la web y en el escritorio, a través del servidor
            LOADED.clear()
            time.sleep(1.1)                                     # el estado se recuerda un segundo
            self.use("sp:" + g, desk)
            self.assertIn('"type": "loading"', self.ask("hola", desk)[0])
            time.sleep(1.1)
            self.assertNotIn('"type": "loading"', self.ask("hola", desk)[0])
            self.use("auto:spark", desk)
            out, models = self.ask("¿Qué síntomas tiene la gripe?", desk)
            self.assertEqual(models, [m])
            self.assertIn('"type": "loading", "name": "' + m, out)
        time.sleep(5.1)                                     # la lista lo recuerda cinco
        sp = next(p for p in self.call("GET", "api/config", desk=True)[1]["providers"] if p["id"] == "sp")
        self.assertEqual(sp["loaded"], {g: True, m: True, "gemma3:1b": False})

    def test_4_uninstalled(self):
        self.call("PUT", "api/providers/sp", {"state": "off"})
        cfg = self.call("GET", "api/config")[1]
        self.assertNotIn("auto:spark", [p["key"] for p in cfg["auto_profiles"]])
        self.assertNotEqual(cfg["my_active"], "auto:spark")
        self.assertEqual(self.call("PUT", "api/config", {"active": "auto:spark"})[0], 400)
        self.call("PUT", "api/providers/sp", {"state": "auto"})   # «automático» se guarda aunque no sea su estado inicial
        self.assertEqual({p["id"]: p["state"] for p in self.call("GET", "api/providers")[1]}["sp"], "auto")

    def test_5_switched_off(self):
        self.fake.shutdown()
        self.fake.server_close()
        for active in ("sp:gemma4:31b-it-q4_K_M", "auto:spark"):
            self.use(active)
            t = time.time()
            self.assertIn("Spark no responde", self.ask("hola")[0])
            self.assertLess(time.time() - t, 20)
        out = self.ask("hola", desk=True)[0]                   # también lo explica en el escritorio
        self.assertIn("Spark no responde", out)


if __name__ == "__main__":
    unittest.main()
