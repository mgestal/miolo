"""Proveedor Spark (un equipo propio), Spark Auto y Spark Consensus, cuentas y tipos de servidor, contra uno falso."""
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
AUTH = []       # con qué clave ha llegado cada pregunta
KEYS = {"sk-prueba": None, "sk-bea": {"gemma4:31b-it-q4_K_M", "gemma3:1b"}}  # clave -> modelos que ve (None: todos)


class FakeOpenWebUI(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, raw, mime="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def key(self):
        return (self.headers.get("Authorization") or "").replace("Bearer ", "")

    def do_GET(self):
        # el mismo servidor falso hace de Ollama (/ol) y de compatible con OpenAI (/oa), sin clave
        if self.path == "/ol/api/tags":
            return self.reply(200, json.dumps({"models": [{"model": i, "name": i} for i, _c, _k in MODELS]}).encode())
        if self.path == "/ol/api/ps":
            return self.reply(200, b'{"models": [{"model": "gemma3:1b"}]}')
        if self.path == "/oa/v1/models":
            return self.reply(200, b'{"data": [{"id": "qwen3-32b", "max_model_len": 40000}, {"id": "bge-embed"}]}')
        if self.path.startswith("/o"):
            if self.path != "/ollama/api/ps":
                return self.reply(404, b"{}")
        if self.key() not in KEYS:
            return self.reply(401, b'{"detail": "Not authenticated"}')
        if self.path == "/ollama/api/ps":
            return self.reply(200, json.dumps({"models": [{"model": m} for m in LOADED]}).encode())
        self.reply(200, json.dumps({"data": [{"id": i, "name": i, "ollama": {"model": i, "details": {"context_length": c}, "capabilities": k}}
                                             for i, c, k in MODELS if KEYS[self.key()] is None or i in KEYS[self.key()]]}).encode())

    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/ol/api/show":
            c, k = next((c, k) for i, c, k in MODELS if i == b["model"])
            return self.reply(200, json.dumps({"capabilities": k, "model_info": {"gemma3.context_length": c}}).encode())
        ASKED.append(b)
        AUTH.append((self.path, self.key()))
        if not b.get("stream"):  # clasificar la pregunta: una palabra
            if b["model"] in BROKEN:
                return self.reply(500, b"{}")
            return self.reply(200, json.dumps({"choices": [{"message": {"content": "SALUD" if "clavo" in b["messages"][-1]["content"] else "OTRO."}}]}).encode())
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
        AUTH.clear()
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

    def as_bea(self, fn):
        """Ejecuta fn() con la sesión web de zzbea."""
        cls = type(self)
        admin, cls.cookie = cls.cookie, getattr(cls, "bea", None)
        try:
            if not cls.cookie:
                self.assertEqual(self.call("POST", "api/login", {"username": "zzbea", "password": "clave-bea-123"})[0], 200)
                cls.bea = cls.cookie
            return fn()
        finally:
            cls.cookie = admin

    def models(self, desk=False):
        sp = next(p for p in self.call("GET", "api/config", desk=desk)[1]["providers"] if p["id"] == "sp")
        return [m["id"] for m in sp["models"]], sp["conn"]

    def conf(self, **new):
        return self.call("PUT", "api/spark", {"name": "Spark", "kind": "openwebui", "url": f"http://127.0.0.1:{self.fake.server_port}", **new})

    def test_3d_own_account(self):
        """Cada persona con su cuenta en la web; la común, sólo si el administrador la deja usar."""
        code, v = self.as_bea(lambda: self.call("GET", "api/spark"))
        self.assertEqual((code, v["own"], v["conn"]["account"]), (200, False, "shared"))
        self.assertNotIn("key_set", v)
        for path, body in (("api/spark", {"url": "http://127.0.0.1:1", "kind": "ollama"}), ("api/spark/test", {"url": "http://127.0.0.1:1"})):
            self.assertEqual(self.as_bea(lambda: self.call("PUT", path, body))[0], 403)   # la dirección, sólo el administrador
        r = self.as_bea(lambda: self.call("PUT", "api/spark/mine", {"key": "sk-mala"}))[1]
        self.assertEqual((r["ok"], r["saved"]), (False, False))
        self.assertIn("rechaza la clave", r["message"])
        self.assertTrue(self.as_bea(lambda: self.call("PUT", "api/spark/mine", {"key": "sk-bea"}))[1]["saved"])
        self.assertEqual(self.as_bea(self.models), (["gemma3:1b", "gemma4:31b-it-q4_K_M"], {"mode": "web", "account": "own"}))
        self.assertEqual(len(self.models()[0]), 3)                                        # el administrador, con la común
        self.as_bea(lambda: self.use("auto:spark"))
        self.as_bea(lambda: self.ask("¿Qué síntomas tiene la gripe?"))
        self.assertEqual(AUTH, [("/api/chat/completions", "sk-bea")])                     # nunca medgemma: su cuenta no lo ve
        self.assertEqual(self.call("GET", "api/spark", desk=True)[1]["conn"], {"mode": "server", "account": "own"})
        self.ask("¿Qué tal?", desk=True)                                                  # su escritorio, por el servidor: también con su cuenta
        self.assertEqual({k for _p, k in AUTH}, {"sk-bea"})
        self.use("auto:spark")
        self.ask("hola")
        self.assertEqual({k for _p, k in AUTH}, {"sk-prueba"})
        # sin la cuenta común, quien no tiene la suya se queda sin Spark; los administradores no
        self.assertEqual(self.conf(shared=False)[0], 200)
        self.assertEqual(len(self.as_bea(self.models)[0]), 2)
        self.assertEqual(self.as_bea(lambda: self.call("DELETE", "api/spark/mine"))[1]["conn"], None)
        self.assertEqual(self.as_bea(self.models), ([], None))
        self.assertNotEqual(self.as_bea(lambda: self.call("GET", "api/config"))[1]["my_active"], "auto:spark")
        self.assertEqual(len(self.models()[0]), 3)
        self.assertEqual(self.conf(shared=True)[0], 200)
        self.assertEqual(len(self.as_bea(self.models)[0]), 3)

    def test_3e_desktop_direct(self):
        """El escritorio con cuenta propia va directo; si no llega a Spark, a través del servidor."""
        url = f"http://127.0.0.1:{self.fake.server_port}"
        v = self.call("GET", "api/spark", desk=True)[1]
        self.assertEqual((v["conn"]["mode"], v["server"]["url"]), ("server", url))
        code, v = self.call("PUT", "api/spark", {"name": "Mi Spark", "kind": "openwebui", "url": url, "key": "sk-bea"}, desk=True)
        self.assertEqual((code, v["conn"]), (200, {"mode": "direct", "account": "own"}))
        self.assertIn("Mi Spark Auto", [p["name"] for p in self.call("GET", "api/config", desk=True)[1]["auto_profiles"]])
        self.use("sp:gemma3:1b", desk=True)
        self.ask("hola", desk=True)
        self.assertEqual(AUTH, [("/api/chat/completions", "sk-bea")])
        self.assertFalse((_env.TMP / "keys-spark" / "spark-users" / "zzbea.key").exists())   # la clave no sale del equipo
        self.call("POST", "api/server/sync", {"kinds": [], "keys": True}, desk=True)
        # cambiar la dirección obliga a escribir la clave: la guardada no se manda a otro servidor
        bad = f"http://127.0.0.1:{free_port()}"
        self.assertEqual(self.call("PUT", "api/spark", {"kind": "openwebui", "url": bad}, desk=True)[0], 400)
        code, v = self.call("PUT", "api/spark", {"kind": "openwebui", "url": bad, "key": "sk-bea"}, desk=True)
        self.assertEqual((code, v["conn"]["mode"]), (200, "server"))
        self.ask("hola", desk=True)
        self.assertEqual(AUTH, [("/api/chat/completions", "sk-prueba")])
        self.assertEqual(self.call("DELETE", "api/spark", desk=True)[1]["url"], "")

    def test_3f_consensus(self):
        """Spark Consensus: responden varios de Spark a la vez y uno redacta. En la web y en el escritorio."""
        g, m, t = "gemma4:31b-it-q4_K_M", "medgemma2:26b-gguf-bf16", "gemma3:1b"
        for desk, writer in ((False, m), (True, g)):   # en el servidor, gemma4 acaba de fallar (test_3): no redacta
            self.use("auto:spark-consensus", desk)
            out, models = self.ask("¿Por qué el cielo es azul?", desk)
            self.assertEqual((sorted(models[:2]), models[2:]), ([g, m], [writer]))         # ni el diminuto
            self.assertIn("llm_consensus", out)
            self.assertIn("Hola desde " + (g if writer == m else m), json.dumps(ASKED[2], ensure_ascii=False))     # con las respuestas de los demás
            self.assertIn("Spark Consensus", out)
        try:
            self.assertEqual(self.conf(members=[t, m], synth=m)[0], 200)                   # los que marque el administrador
            models = self.ask("hola")[1]
            self.assertEqual((sorted(models[:2]), models[2:]), ([t, m], [m]))
            BROKEN.add(t)                                                                 # si uno falla, sigue con el otro
            out, models = self.ask("hola")
            self.assertIn("Hola desde " + m, out)
            BROKEN.clear()
            self.conf(hidden=[g, t], members=[], synth=None)                               # un solo modelo visible
            self.assertEqual(self.models()[0], [m])
            out, models = self.ask("hola")
            self.assertEqual(models, [m])
            self.assertIn("sin consenso", out)
        finally:
            BROKEN.clear()
            self.conf(hidden=[], members=[], synth=None)

    def test_3h_medical_classifier(self):
        """Un modelo ligero (aunque esté oculto) decide las preguntas que las palabras no aclaran; si falla, deciden ellas."""
        g, m, t = "gemma4:31b-it-q4_K_M", "medgemma2:26b-gguf-bf16", "gemma3:1b"
        try:
            self.assertEqual(self.conf(classifier=t, hidden=[t])[1]["classifier"], t)
            for desk in (True, False):                                            # en el escritorio, lo pregunta al servidor
                self.call("GET", "api/spark", desk=desk)
                self.use("auto:spark", desk)
                q = f"He pisado un clavo oxidado {desk}"
                self.assertEqual(self.ask(q, desk)[1], [t, m])
                self.assertEqual(self.ask(q, desk)[1], [m])                       # ya clasificada
                self.assertEqual(self.ask("Me duele la rodilla", desk)[1], [m])   # evidente: no se pregunta
                self.assertEqual(self.ask(f"Dime un color {desk}", desk)[1][0], t)
                if desk:                                                          # (en el servidor, gemma4 acaba de fallar en test_3)
                    self.assertEqual([b["model"] for b in ASKED], [t, g])
            BROKEN.add(t)
            self.assertEqual(self.ask("He pisado un clavo muy viejo")[1][0], t)
            self.assertIn("Hola desde", self.ask("He pisado un clavo muy viejo")[0])
        finally:
            BROKEN.clear()
            self.assertEqual(self.conf(classifier=None, hidden=[])[1]["classifier"], None)

    def test_3i_options_apart_from_connection(self):
        """Los ajustes de Auto y Consensus se guardan aparte: guardar la conexión no los toca, ni al revés."""
        g, t, m = "gemma4:31b-it-q4_K_M", "gemma3:1b", "medgemma2:26b-gguf-bf16"
        keys = ("name", "kind", "url", "shared", "key_set")
        before = self.call("GET", "api/spark")[1]
        try:
            code, r = self.call("PUT", "api/spark/options", {"members": [g, m], "synth": m, "classifier": t, "hidden": []})
            self.assertEqual((code, r["members"], r["synth"], r["classifier"]), (200, [g, m], m, t))
            self.assertEqual([r[k] for k in keys], [before[k] for k in keys])
            code, r = self.call("PUT", "api/spark", {k: before[k] for k in ("name", "kind", "url", "shared")})
            self.assertEqual((code, r["members"], r["synth"], r["classifier"]), (200, [g, m], m, t))
        finally:
            r = self.call("PUT", "api/spark/options", {"members": [], "synth": None, "classifier": None, "hidden": []})[1]
        self.assertEqual((r["members"], r["synth"], r["classifier"]), ([], None, None))

    def test_3g_other_servers(self):
        """Ollama directo y un servidor compatible con OpenAI, sin clave."""
        root = f"http://127.0.0.1:{self.fake.server_port}"
        test = lambda **b: self.call("PUT", "api/spark/test", b)[1]
        self.assertIn("No se llega", test(kind="ollama", url=f"http://127.0.0.1:{free_port()}")["message"])
        self.assertIn("rechaza la clave", test(kind="openwebui", url=root, key="sk-otra")["message"])
        self.assertIn("tipo de servidor", test(kind="openai", url=root + "/ol")["message"])
        self.assertTrue(test(kind="openwebui", url=root)["ok"])                            # con la clave guardada
        self.assertFalse(test(kind="openwebui", url=root + "/ol")["ok"])                   # que no se manda a otra dirección
        self.call("DELETE", "api/spark")
        try:
            self.assertEqual(self.conf(kind="ollama", url=root + "/ol")[0], 200)
            sp = next(p for p in self.call("GET", "api/config")[1]["providers"] if p["id"] == "sp")
            self.assertEqual([(m["id"], m["context"], m["reasoning"]) for m in sp["models"]][0], ("gemma3:1b", 32768, False))
            self.assertTrue(sp["loaded"]["gemma3:1b"])
            self.use("sp:gemma4:31b-it-q4_K_M")
            self.ask("hola", chat_template_kwargs={"enable_thinking": False})
            self.assertEqual((AUTH[0][0], ASKED[0]["reasoning_effort"]), ("/ol/v1/chat/completions", "none"))
            self.ask("hola", chat_template_kwargs={"enable_thinking": True})
            self.assertNotIn("reasoning_effort", ASKED[0])
            self.assertEqual(self.conf(kind="openai", url=root + "/oa/v1")[0], 200)
            self.assertEqual(self.models()[0], ["qwen3-32b"])
            self.use("sp:qwen3-32b")
            self.ask("hola")
            self.assertEqual(AUTH[0][0], "/oa/v1/chat/completions")
        finally:
            self.assertEqual(self.conf(key="sk-prueba")[0], 200)

    def test_3j_refresh_says_why_and_does_not_wait(self):
        """«Actualizar lista» dice por qué falla y vuelve a consultar aunque acabe de fallar, también por el servidor."""
        refresh = lambda desk=False: self.call("GET", "api/remote-models?provider=sp&force=1", desk=desk)[1]["providers"][0]
        allowed = KEYS.pop("sk-prueba")
        try:
            self.assertIn("rechaza la clave (error 401)", refresh()["error"])
            self.assertIn("rechaza la clave (error 401)", refresh(desk=True)["error"])
        finally:
            KEYS["sk-prueba"] = allowed
        for desk in (True, False):          # arreglado: sin esperar los 30 s
            r = refresh(desk)
            self.assertEqual((r["error"], len(r["models"])), (None, 3))
        url = f"http://127.0.0.1:{self.fake.server_port}"
        try:                                # conexión directa desde el escritorio
            self.call("PUT", "api/spark", {"kind": "openwebui", "url": url, "key": "sk-mala"}, desk=True)
            r = refresh(desk=True)
            self.assertEqual((r["conn"]["mode"], r["models"]), ("direct", []))
            self.assertIn("rechaza la clave (error 401)", r["error"])
        finally:
            self.call("DELETE", "api/spark", desk=True)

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
        r = self.call("GET", "api/remote-models?provider=sp&force=1")[1]["providers"][0]
        self.assertIn("No se llega", r["error"])
        out = self.ask("hola", desk=True)[0]                   # también lo explica en el escritorio
        self.assertIn("Spark no responde", out)


if __name__ == "__main__":
    unittest.main()
