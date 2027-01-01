"""🧩 API para programas externos (api/v1) y claves personales: quién entra, qué recibe un cliente de OpenAI, errores
y herramientas. Arranca un Miolo de servidor con un llama.cpp falso y un Spark falso (tipo OpenAI)."""
import json
import os
import subprocess
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import _env
from test_login import free_port

PROC = FAKE = PORT = None
GOT = []
DATA = _env.TMP / "data-extapi"


class Fake(BaseHTTPRequestHandler):
    """Hace de llama-server y de Spark. El texto de la última pregunta decide qué contesta."""
    def log_message(self, *a):
        pass

    def reply(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self.reply({"data": [{"id": "coder-30b"}]} if self.path.endswith("/models") else {"status": "ok"})

    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        GOT.append(b)
        q = b["messages"][-1].get("content")
        if q == "falla":
            return self.reply({"error": {"message": "roto", "code": 401}}, 401)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        if q == "herramienta":
            out = [{"delta": {"tool_calls": [{"index": 0, "id": "c1", "type": "function", "function": {"name": "leer", "arguments": "{\"f\":"}}]}},
                   {"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "\"a.py\"}"}}]}}, {"delta": {}, "finish_reason": "tool_calls"}]
        else:
            out = [{"delta": {"content": "Ho"}}, {"delta": {"content": "la ñ"}}, {"delta": {}, "finish_reason": "stop"}]
        for ch in out:
            self.wfile.write(b"data: " + json.dumps({"choices": [dict(ch, index=0)]}).encode() + b"\n\n")
        self.wfile.write(b'data: {"choices":[],"usage":{"prompt_tokens":3,"completion_tokens":2}}\n\ndata: [DONE]\n\n')


def setUpModule():
    global PROC, FAKE, PORT
    FAKE = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=FAKE.serve_forever, daemon=True).start()
    url, PORT = f"http://127.0.0.1:{FAKE.server_address[1]}", free_port()
    DATA.mkdir()
    (DATA / "providers.json").write_text(json.dumps({"kl": "off"}))  # Kilo no pide clave: sin esto saldría a internet
    (DATA / "spark.json").write_text(json.dumps({"kind": "openai"}))
    (_env.TMP / "extapi-spark.url").write_text(url)
    env = dict(os.environ, DATA_DIR=str(DATA), WEBUI_PORT=str(PORT), WEBUI_HOST="127.0.0.1", LLM_URL=url,
               MIOLO_ENGINE="process", MIOLO_LLAMA_DIR=str(_env.TMP / "no-llama"), INITIAL_USERS="zzadmin:admin,zzana:user",
               SPARK_URL_FILE=str(_env.TMP / "extapi-spark.url"), SPARK_KEY_FILE=str(_env.TMP / "extapi-spark.key"))
    env.pop("MIOLO_DESKTOP", None)
    PROC = subprocess.Popen([sys.executable, str(_env.ROOT / "app.py")], env=env, cwd=str(_env.TMP),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/ping", timeout=1)
            return
        except OSError:
            time.sleep(0.2)
    raise RuntimeError("Miolo no arrancó")


def tearDownModule():
    if PROC:
        PROC.terminate()
        PROC.wait(10)
    if FAKE:
        FAKE.shutdown()


def call(path, body=None, method=None, **h):
    """(código, cuerpo, tipo). Las cabeceras, con «_» en lugar de «-»."""
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/{path}", None if body is None else json.dumps(body).encode(),
                                 {"Content-Type": "application/json", **{k.replace("_", "-"): v for k, v in h.items()}}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read().decode(), r.headers.get("Content-Type")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), e.headers.get("Content-Type")


def login(name):
    """Cookie de una persona que ya ha cambiado la contraseña inicial."""
    for pw in (name, "clave-" + name):
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/login", json.dumps({"username": name, "password": pw}).encode(), {"X-LLM": "1"})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                ck, me = r.headers["Set-Cookie"].split(";")[0], json.loads(r.read())
        except urllib.error.HTTPError:
            continue
        if me["must_change"]:
            call("password", {"current": pw, "new": "clave-" + name}, Cookie=ck, X_LLM="1")
        return ck


def events(raw):
    return [ln[6:] for ln in raw.splitlines() if ln.startswith("data: ")]


class ExtApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ana, cls.admin = login("zzana"), login("zzadmin")
        cls.key = cls.new_key(cls.ana)

    def setUp(self):
        GOT.clear()

    @staticmethod
    def new_key(cookie, name="VS Code"):
        return json.loads(call("apikeys", {"name": name}, Cookie=cookie, X_LLM="1")[1])["key"]

    def ask(self, q="hola", model="local", key=None, hdr=None, **body):
        msgs = q if isinstance(q, list) else [{"role": "user", "content": q}]
        return call("v1/chat/completions", dict(body, model=model, messages=msgs), Authorization="Bearer " + (key or self.key), **(hdr or {}))

    def test_key_is_required_and_only_asks(self):
        self.assertEqual(call("v1/models")[0], 401)
        self.assertEqual(call("v1/models", Authorization="Bearer miolo_falsa")[0], 401)
        self.assertEqual(call("v1/models", Cookie=self.ana)[0], 401)           # la cookie no vale aquí
        self.assertEqual(call("sessions", Authorization="Bearer " + self.key)[0], 401)  # ni la clave en lo demás
        self.assertEqual(call("apikeys", {"name": "x"}, Cookie=self.ana)[0], 403)  # falta X-LLM

    def test_key_is_not_stored_nor_listed(self):
        self.assertNotIn(self.key, (DATA / "api_keys.json").read_text())
        self.assertNotIn(self.key, call("apikeys", Cookie=self.ana)[1])

    def test_revoke(self):
        k = self.new_key(self.ana, "Otra")
        kid = next(x["id"] for x in json.loads(call("apikeys", Cookie=self.ana)[1])["keys"] if x["name"] == "Otra")
        self.assertEqual(call("apikeys/" + kid, method="DELETE", Cookie=self.admin, X_LLM="1")[0], 404)  # no es suya
        self.assertEqual(call("v1/models", Authorization="Bearer " + k)[0], 200)
        self.assertEqual(call("apikeys/" + kid, method="DELETE", Cookie=self.ana, X_LLM="1")[0], 200)
        self.assertEqual(call("v1/models", Authorization="Bearer " + k)[0], 401)

    def test_password_reset_revokes(self):
        call("users", {"username": "zzluis", "password": "zzluis"}, Cookie=self.admin, X_LLM="1")
        k = self.new_key(login("zzluis"))
        self.assertEqual(call("v1/models", Authorization="Bearer " + k)[0], 200)
        call("users/zzluis", {"password": "otra1"}, "PUT", Cookie=self.admin, X_LLM="1")
        self.assertNotIn("zzluis", (DATA / "api_keys.json").read_text())

    def test_models(self):
        ms = {m["id"]: m for m in json.loads(call("v1/models", Authorization="Bearer " + self.key)[1])["data"]}
        self.assertEqual(ms["auto:code"]["where"], "cloud")
        self.assertEqual(ms["sp:coder-30b"]["where"], "own")
        self.assertIs(ms["sp:coder-30b"]["vision"], False)
        self.assertNotIn("vision", ms["auto:code"])  # un automático elige uno que las vea

    def test_limits(self):
        get = lambda m: call("v1/limits?model=" + m, Authorization="Bearer " + self.key)  # noqa: E731
        self.assertEqual(call("v1/limits?model=local")[0], 401)
        self.assertEqual(get("no-existe")[0], 404)
        self.assertEqual(get("kl:x")[0], 404)  # desinstalado
        self.assertTrue(json.loads(get("local")[1])["unlimited"])
        self.assertTrue(json.loads(get("sp:coder-30b")[1])["unlimited"])
        self.assertTrue(json.loads(get("auto:spark")[1])["unlimited"])
        self.assertEqual(json.loads(get("auto:code")[1]), {"object": "limits", "model": "auto:code", "auto": True})

    def test_stream_is_pure_openai(self):
        code, raw, ctype = self.ask(stream=True)
        ev = events(raw)
        self.assertEqual((code, ctype, ev[-1], ev.count("[DONE]")), (200, "text/event-stream", "[DONE]", 1))
        chunks = [json.loads(e) for e in ev[:-1]]
        self.assertEqual("".join(c["choices"][0]["delta"].get("content", "") for c in chunks), "Hola ñ")
        for c in chunks:
            self.assertEqual(c["object"], "chat.completion.chunk")
            self.assertTrue(c["id"] and c["choices"])
        self.assertIn('"usage"', self.ask(stream=True, stream_options={"include_usage": True})[1])

    def test_own_events_only_on_request(self):
        self.assertNotIn("llm_", self.ask(model="auto:spark", stream=True)[1])
        self.assertIn("llm_auto", self.ask(model="auto:spark", stream=True, hdr={"X_Miolo_Events": "1"})[1])

    def test_without_stream(self):
        code, raw, _ = self.ask()
        d = json.loads(raw)
        self.assertEqual((code, d["choices"][0]["message"]["content"], d["choices"][0]["finish_reason"]), (200, "Hola ñ", "stop"))
        self.assertEqual(d["usage"]["completion_tokens"], 2)

    def test_tools(self):
        tools = [{"type": "function", "function": {"name": "leer", "parameters": {"type": "object"}}}]
        for model in ("local", "sp:coder-30b", "auto:spark"):
            d = json.loads(self.ask("herramienta", model, tools=tools)[1])["choices"][0]
            self.assertEqual(d["finish_reason"], "tool_calls", model)
            self.assertEqual(d["message"]["tool_calls"][0]["function"], {"name": "leer", "arguments": '{"f":"a.py"}'})
            self.assertEqual(GOT[-1]["tools"], tools)
        conv = [{"role": "user", "content": "lee"}, {"role": "assistant", "content": None, "tool_calls": d["message"]["tool_calls"]},
                {"role": "tool", "tool_call_id": "c1", "content": "x = 1"}]
        self.assertEqual(self.ask(conv, "auto:spark", tools=tools)[0], 200)
        self.assertEqual(GOT[-1]["messages"], conv)

    def test_errors(self):
        for stream in (True, False):
            code, raw, _ = self.ask("falla", "sp:coder-30b", stream=stream)
            self.assertEqual(code, 502)  # el 401 es de la clave de Spark, no de la de Miolo
            self.assertTrue(json.loads(raw)["error"]["message"])
        self.assertEqual(self.ask(model="no-existe")[0], 404)
        self.assertEqual(self.ask(model="or:algo/de-pago")[0], 404)
        self.assertEqual(self.ask([])[0], 400)
        self.assertEqual(self.ask([{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "http://x/a.png"}}]}])[0], 400)

    def test_no_memory_nor_links(self):
        call("memory", {"text": "Secreto de prueba", "pin": True}, Cookie=self.ana, X_LLM="1")
        self.ask("mira https://example.com/a", memory=True, web={"query": "x"}, folder="p1")
        self.assertEqual(GOT[-1]["messages"], [{"role": "user", "content": "mira https://example.com/a"}])

    def test_usage_is_logged(self):
        self.ask()
        last = json.loads((DATA / "usage.jsonl").read_text().splitlines()[-1])
        self.assertEqual((last["user"], last["ok"]), ("zzana", True))


if __name__ == "__main__":
    unittest.main()
