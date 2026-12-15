"""🏠 Equipos de casa y Miolo MyNetwork, de extremo a extremo y sin nada real:
un Miolo servidor, un Miolo de escritorio que comparte su modelo con él y un llama.cpp falso (un hilo de este proceso)
que hace de modelo del escritorio. Comprueba quién puede usar el equipo, que la respuesta llega por el servidor y que
las notas 🔒 sólo van al equipo de quien pregunta."""
import http.cookiejar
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
import keystore  # noqa: E402  (después de _env: carpeta de claves temporal)

RECEIVED = []
PROCS, FAKE = [], None
STOP = []  # equipos con un modelo que hay que parar al acabar (aunque falle una prueba)
SRV = DESK = None
DESK_TOKEN = "zz-token-escritorio"


class FakeLlama(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        b = json.dumps({"status": "ok"}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        RECEIVED.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for part in ("Hola ", "desde ", "el equipo de casa ñandú."):
            self.wfile.write(b"data: " + json.dumps({"choices": [{"index": 0, "delta": {"content": part}}]}).encode() + b"\n\n")
            self.wfile.flush()
            time.sleep(0.2)
        self.wfile.write(b'data: {"choices":[{"index":0,"delta":{},"finish_reason":"stop"}],'
                         b'"usage":{"prompt_tokens":12,"completion_tokens":6,"total_tokens":18}}\n\ndata: [DONE]\n\n')


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start(name, **env):
    port = free_port()
    e = dict(os.environ, DATA_DIR=str(_env.TMP / ("data-" + name)), WEBUI_PORT=str(port), WEBUI_HOST="127.0.0.1",
             MIOLO_ENGINE="process", MIOLO_LLAMA_DIR=str(_env.TMP / "no-llama"),
             MIOLO_KEY_DIR=str(_env.TMP / ("keys-" + name)))  # cada equipo guarda su propio token
    e.update(env)
    for k in ("MIOLO_DESKTOP", "MIOLO_DESKTOP_TOKEN"):
        if k not in env:
            e.pop(k, None)
    PROCS.append(subprocess.Popen([sys.executable, str(_env.ROOT / "app.py")], env=e, cwd=str(_env.TMP),
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    for _ in range(100):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=1)
            return f"http://127.0.0.1:{port}"
        except urllib.error.HTTPError:
            return f"http://127.0.0.1:{port}"
        except OSError:
            time.sleep(0.2)
    raise RuntimeError(f"{name} no arrancó")


class Client:
    def __init__(self, base, cookie=None):
        self.base = base
        self.jar = http.cookiejar.CookieJar()
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.cookie = cookie

    def call(self, method, path, body=None, raw=False, timeout=60, headers=None):
        h = {"X-LLM": "1", "Content-Type": "application/json", **(headers or {})}
        if self.cookie:
            h["Cookie"] = self.cookie
        req = urllib.request.Request(self.base + "/" + path, None if body is None else json.dumps(body).encode(), h,
                                     method=method)
        try:
            with self.op.open(req, timeout=timeout) as r:
                data = r.read()
                return r.status, (data.decode() if raw else json.loads(data or b"{}"))
        except urllib.error.HTTPError as e:
            data = e.read()
            return e.code, (data.decode() if raw else json.loads(data or b"{}"))

    def login(self, user, new_password):
        code, me = self.call("POST", "api/login", {"username": user, "password": user})
        assert code == 200, me
        assert self.call("POST", "api/password", {"current": user, "new": new_password})[0] == 200
        return self


def wait(cond, secs=30):
    t0 = time.time()
    while time.time() - t0 < secs:
        v = cond()
        if v:
            return v
        time.sleep(0.3)
    raise AssertionError("no ha pasado a tiempo")


def chat(client, text, memory=False):
    code, out = client.call("POST", "api/chat", {"messages": [{"role": "user", "content": text}], "stream": True,
                                                  "memory": memory}, raw=True, timeout=120)
    content, auto, err = "", None, None
    for ln in out.splitlines():
        if not ln.startswith("data: ") or ln == "data: [DONE]":
            continue
        try:
            j = json.loads(ln[6:])
        except ValueError:
            continue
        auto = j.get("llm_auto") or auto
        err = j.get("error") or err
        for ch in j.get("choices") or []:
            content += (ch.get("delta") or {}).get("content") or ""
    return code, content, auto, err or (out if code >= 400 else None)


FAKE_SERVER = r"""
import json, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
port = int(sys.argv[sys.argv.index("--port") + 1])
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        b = b'{"status": "ok"}'; self.send_response(200); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
        self.wfile.write(b'data: {"choices":[{"index":0,"delta":{"content":"Recien arrancado."}}]}\n\n'
                         b'data: {"choices":[{"index":0,"delta":{},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n')
time.sleep(2)  # «cargando el modelo»
ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
"""


def fake_llama_dir():
    """llama.cpp falso para el motor «process»: un llama-server que tarda 2 s en «cargar» y luego responde."""
    d = _env.TMP / "fake-llama" / "cpu"
    d.mkdir(parents=True, exist_ok=True)
    (d.parent / "server.py").write_text(FAKE_SERVER, encoding="utf-8")
    exe = d / ("llama-server.exe" if sys.platform == "win32" else "llama-server")
    exe.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{d.parent / "server.py"}" "$@"\n', encoding="utf-8")
    exe.chmod(0o755)
    models = _env.TMP / "fake-models"
    models.mkdir(exist_ok=True)
    (models / "Qwen3.5-4B-Q4_K_M.gguf").write_bytes(b"GGUF")
    return d.parent, models


def setUpModule():
    global FAKE, SRV, DESK, ANA, BEA, PC
    FAKE = ThreadingHTTPServer(("127.0.0.1", 0), FakeLlama)
    threading.Thread(target=FAKE.serve_forever, daemon=True).start()
    SRV = start("srv-home", INITIAL_USERS="zzana:admin,zzbea:user", LLM_URL="http://127.0.0.1:9")
    DESK = start("desk-home", MIOLO_DESKTOP="1", MIOLO_DESKTOP_TOKEN=DESK_TOKEN,
                 LLM_URL=f"http://127.0.0.1:{FAKE.server_address[1]}")
    ANA = Client(SRV).login("zzana", "clave-ana-123")
    BEA = Client(SRV).login("zzbea", "clave-bea-123")
    PC = Client(DESK, cookie=f"llm_sess={DESK_TOKEN}")
    code, r = PC.call("POST", "api/server/login", {"url": SRV, "username": "zzana", "password": "clave-ana-123"})
    assert code == 200, r
    # comparte con todos (lo decide el dueño); sin batería ni «mantener despierto»
    code, r = PC.call("PUT", "api/server/share", {"on": True, "all": True, "ac_only": False, "awake": False})
    assert code == 200 and r["on"], r
    wait(lambda: ANA.call("GET", "api/home")[1]["devices"])

    for c in (ANA, BEA):
        assert c.call("PUT", "api/config", {"active": "auto:mynetwork"})[0] == 200


def tearDownModule():
    for c in STOP:
        try:
            c.call("POST", "api/stop", timeout=10)
        except OSError:
            pass
    for p in PROCS:
        p.terminate()
        p.wait(10)
    if FAKE:
        FAKE.shutdown()


class HomeTest(unittest.TestCase):
    def setUp(self):
        RECEIVED.clear()

    def test_1_owner_sees_and_uses_the_device(self):
        d = ANA.call("GET", "api/home")[1]["devices"][0]
        self.assertEqual((d["owner"], d["state"], d["all"], d["on"]), ("zzana", "ready", True, True))  # suyo: marcado
        code, content, auto, err = chat(ANA, "¿Qué tal?")
        self.assertEqual(code, 200, err)
        self.assertEqual(content, "Hola desde el equipo de casa ñandú.")
        self.assertTrue(auto["home"])
        self.assertEqual(auto["profile"], "mynetwork")
        self.assertEqual(len(RECEIVED), 1)

    def test_2_others_choose_shared_devices(self):
        # el dueño lo ofrece a todos (sin permiso del administrador); los demás lo ven, pero sin marcar
        devs = BEA.call("GET", "api/home")[1]["devices"]
        self.assertEqual([(d["owner"], d["on"]) for d in devs], [("zzana", False)])
        code, _c, _a, err = chat(BEA, "Hola")
        self.assertEqual(code, 503)
        self.assertIn("Ninguno de tus modelos de casa", err)
        BEA.call("PUT", "api/home/mine", {"chosen": [devs[0]["id"]]})
        self.assertTrue(BEA.call("GET", "api/home")[1]["devices"][0]["on"])
        code, content, _a, err = chat(BEA, "Hola")
        self.assertEqual((code, content), (200, "Hola desde el equipo de casa ñandú."), err)

    def test_3_private_notes_only_to_own_device(self):
        BEA.call("POST", "api/memory", {"text": "Mi dirección es calle de Prueba 1", "pin": True, "local": True})
        ANA.call("POST", "api/memory", {"text": "Mi teléfono es el 600 000 000", "pin": True, "local": True})
        chat(BEA, "Hola otra vez", memory=True)
        chat(ANA, "Hola otra vez", memory=True)
        sent = [json.dumps(r["messages"], ensure_ascii=False) for r in RECEIVED]
        self.assertEqual(len(sent), 2)
        self.assertNotIn("calle de Prueba", sent[0])     # el equipo es de zzana: la 🔒 de zzbea no va
        self.assertIn("600 000 000", sent[1])             # el equipo es suyo: la 🔒 de zzana sí va

    def test_3b_queue_when_busy(self):
        outs = []

        def ask(c):
            outs.append(c.call("POST", "api/chat", {"messages": [{"role": "user", "content": "¿En cola?"}],
                                                    "stream": True}, raw=True, timeout=120))
        ts = [threading.Thread(target=ask, args=(c,)) for c in (ANA, BEA)]
        for t in ts:
            t.start()
            time.sleep(0.15)
        for t in ts:
            t.join()
        self.assertEqual([o[0] for o in outs], [200, 200])
        self.assertTrue(all("equipo de casa" in o[1] for o in outs), outs)
        self.assertTrue(any('"home_queue"' in o[1] for o in outs), [o[1][:600] for o in outs])  # la segunda esperó en la cola del equipo

    @unittest.skipIf(sys.platform == "win32", "el llama-server falso es un guion de shell")
    def test_3c_stopped_model_starts_on_demand(self):
        # segundo equipo, de zzbea, con el modelo parado: se arranca al llegar una pregunta
        llama_dir, models = fake_llama_dir()
        desk2 = start("desk2-home", MIOLO_DESKTOP="1", MIOLO_DESKTOP_TOKEN=DESK_TOKEN, MODELS_DIR=str(models),
                      MIOLO_LLAMA_DIR=str(llama_dir), LLM_URL=f"http://127.0.0.1:{free_port()}")
        pc2 = Client(desk2, cookie=f"llm_sess={DESK_TOKEN}")
        STOP.append(pc2)
        self.assertEqual(pc2.call("POST", "api/server/login", {"url": SRV, "username": "zzbea",
                                                               "password": "clave-bea-123"})[0], 200)
        pc2.call("PUT", "api/server/share", {"on": True, "ac_only": False, "awake": False})
        wait(lambda: any(d["owner"] == "zzbea" for d in BEA.call("GET", "api/home")[1]["devices"]))
        d = next(d for d in BEA.call("GET", "api/home")[1]["devices"] if d["owner"] == "zzbea")
        self.assertEqual((d["state"], d["can_start"]), ("stopped", True))
        BEA.call("PUT", "api/home/mine", {"chosen": [d["id"]]})
        code, out = BEA.call("POST", "api/chat", {"messages": [{"role": "user", "content": "¿Estás?"}], "stream": True},
                             raw=True, timeout=120)
        self.assertEqual(code, 200, out)
        self.assertIn('"home_loading"', out)            # «Arrancando el modelo en …»
        self.assertIn("Recien arrancado.", out)
        BEA.call("PUT", "api/home/mine", {"chosen": None})  # vuelve a lo de entrada: sólo los suyos
        self.assertIsNone(BEA.call("GET", "api/home")[1]["chosen"])
        pc2.call("PUT", "api/server/share", {"on": False})
        pc2.call("POST", "api/stop")

    def test_3d_desktop_uses_mynetwork_through_the_server(self):
        # otro Miolo de escritorio de zzana, sin modelo: pregunta por MyNetwork y responde el equipo que comparte
        d3 = Client(start("desk3-home", MIOLO_DESKTOP="1", MIOLO_DESKTOP_TOKEN=DESK_TOKEN, LLM_URL="http://127.0.0.1:9"),
                    cookie=f"llm_sess={DESK_TOKEN}")
        self.assertNotIn("mynetwork", [x["id"] for x in d3.call("GET", "api/config")[1]["auto_profiles"]])  # sin servidor
        self.assertEqual(d3.call("POST", "api/server/login", {"url": SRV, "username": "zzana",
                                                              "password": "clave-ana-123"})[0], 200)
        self.assertIn("mynetwork", [x["id"] for x in d3.call("GET", "api/config")[1]["auto_profiles"]])
        self.assertEqual(d3.call("PUT", "api/config", {"active": "auto:mynetwork"})[0], 200)
        devs = d3.call("GET", "api/home")[1]["devices"]
        self.assertEqual([(d["owner"], d["on"]) for d in devs], [("zzana", True)])
        d3.call("POST", "api/memory", {"text": "Mi bicicleta es azul", "pin": True, "local": True})
        code, content, auto, err = chat(d3, "¿Desde otro equipo?", memory=True)
        self.assertEqual((code, content), (200, "Hola desde el equipo de casa ñandú."), err)
        self.assertTrue(auto["home"])
        self.assertIn("bicicleta es azul", json.dumps(RECEIVED[-1]["messages"], ensure_ascii=False))  # 🔒 a su equipo

        # el equipo que comparte no se usa a sí mismo, y escoger desde él conserva su propia casilla
        self.assertEqual(PC.call("GET", "api/home")[1]["devices"], [])
        self.assertEqual(PC.call("PUT", "api/home/mine", {"chosen": []})[0], 200)
        own = ANA.call("GET", "api/home")[1]["devices"][0]
        self.assertTrue(own["on"])
        self.assertEqual(PC.call("PUT", "api/config", {"active": "auto:mynetwork"})[0], 200)
        code, _c, _a, err = chat(PC, "¿Y a mí mismo?")
        self.assertEqual(code, 503)
        self.assertIn("Ninguno de tus modelos de casa", err)
        PC.call("PUT", "api/config", {"active": "local"})
        ANA.call("PUT", "api/home/mine", {"chosen": None})
        d3.call("POST", "api/server/logout", {})

    def test_4_choosing_models_and_stopping_sharing(self):
        self.assertEqual(ANA.call("PUT", "api/home/mine", {"chosen": []})[0], 200)  # ninguno escogido
        self.assertEqual(chat(ANA, "Hola")[0], 503)
        did = ANA.call("GET", "api/home")[1]["devices"][0]["id"]
        ANA.call("PUT", "api/home/mine", {"chosen": [did]})
        self.assertEqual(chat(ANA, "Hola")[0], 200)
        PC.call("PUT", "api/server/share", {"on": False})
        wait(lambda: not ANA.call("GET", "api/home")[1]["devices"])
        self.assertEqual(chat(ANA, "Hola")[0], 503)


class WebKeysTest(unittest.TestCase):
    """🔑 Claves de servicios desde la web del servidor: sólo el administrador y sólo por una conexión segura."""

    def test_admin_writes_keys(self):
        self.assertEqual(BEA.call("GET", "api/keys")[0], 403)
        self.assertEqual(BEA.call("PUT", "api/keys/or", {"value": "sk-prueba-bea"})[0], 403)
        code, ks = ANA.call("GET", "api/keys")
        self.assertEqual(code, 200)
        self.assertFalse(next(k for k in ks if k["id"] == "or")["set"])
        # desde Internet sin https (la última IP la pone Apache): rechazada
        code, r = ANA.call("PUT", "api/keys/or", {"value": "sk-prueba-ana"}, headers={"X-Forwarded-For": "8.8.8.8"})
        self.assertEqual(code, 403, r)
        code, r = ANA.call("PUT", "api/keys/or", {"value": "sk-prueba-ana"},
                           headers={"X-Forwarded-For": "8.8.8.8", "X-Forwarded-Proto": "https"})
        self.assertEqual(code, 200, r)
        f = _env.TMP / "keys-srv-home" / "openrouter.key"
        self.assertEqual(keystore.read(f), "sk-prueba-ana")  # en Windows, cifrada con DPAPI (openrouter.key.dpapi)
        if sys.platform != "win32":
            self.assertEqual(f.stat().st_mode & 0o777, 0o600)
        code, ks = ANA.call("GET", "api/keys")
        k = next(k for k in ks if k["id"] == "or")
        self.assertTrue(k["set"])
        self.assertNotIn("sk-prueba-ana", json.dumps(ks))  # nunca se devuelve
        self.assertEqual(ANA.call("DELETE", "api/keys/or")[0], 200)  # 127.0.0.1: red local
        self.assertIsNone(keystore.read(f))


if __name__ == "__main__":
    unittest.main()
