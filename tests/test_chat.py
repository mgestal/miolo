"""💬 Lo que Miolo manda al modelo local: las notas de 🧠 memoria van delante de la última pregunta, no en el prompt
de sistema, para que el principio de la conversación no cambie y llama.cpp reutilice lo ya calculado.
Arranca un Miolo de escritorio aparte con un llama.cpp falso (un hilo de este proceso que apunta lo que recibe)."""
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

RECEIVED = []
PROC = FAKE = None
PORT = TOKEN = None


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
        self.wfile.write(b'data: {"choices":[{"index":0,"delta":{"content":"Vale."}}]}\n\n'
                         b'data: {"choices":[{"index":0,"delta":{},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n')


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def setUpModule():
    global PROC, FAKE, PORT, TOKEN
    FAKE = ThreadingHTTPServer(("127.0.0.1", 0), FakeLlama)
    threading.Thread(target=FAKE.serve_forever, daemon=True).start()
    PORT, TOKEN = free_port(), "zz-token-de-prueba"
    env = dict(os.environ, DATA_DIR=str(_env.TMP / "data-chat"), WEBUI_PORT=str(PORT), WEBUI_HOST="127.0.0.1",
               LLM_URL=f"http://127.0.0.1:{FAKE.server_address[1]}", MIOLO_DESKTOP="1", MIOLO_DESKTOP_TOKEN=TOKEN,
               MIOLO_ENGINE="process", MIOLO_LLAMA_DIR=str(_env.TMP / "no-llama"))
    PROC = subprocess.Popen([sys.executable, str(_env.ROOT / "app.py")], env=env, cwd=str(_env.TMP),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/ping", timeout=1)
            return
        except urllib.error.HTTPError:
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


def call(path, body=None):
    h = {"X-LLM": "1", "Content-Type": "application/json", "Cookie": f"llm_sess={TOKEN}"}
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/{path}", None if body is None else json.dumps(body).encode(), h)
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read()
    return raw if path == "api/chat" else json.loads(raw or b"{}")


class MemoryPlacementTest(unittest.TestCase):
    def setUp(self):
        RECEIVED.clear()

    def test_notes_go_before_the_last_question(self):
        call("api/memory", {"text": "Prefiero respuestas cortas", "pin": True})
        call("api/memory", {"text": "Tengo una Raspberry Pi 5 con 8 GB"})
        sysm = {"role": "system", "content": "Eres un asistente."}
        q1 = {"role": "user", "content": "¿Qué es un GPIO?"}
        q2 = {"role": "user", "content": "¿Y cuántos tiene mi Raspberry?"}
        call("api/chat", {"messages": [sysm, q1], "memory": True, "stream": True})
        call("api/chat", {"messages": [sysm, q1, {"role": "assistant", "content": "Vale."}, q2], "memory": True, "stream": True})
        self.assertEqual(len(RECEIVED), 2)
        first, second = RECEIVED[0]["messages"], RECEIVED[1]["messages"]
        # el prompt de sistema y la pregunta anterior llegan igual que los mandó el navegador
        self.assertEqual(second[0]["content"], first[0]["content"])
        self.assertNotIn("Prefiero respuestas cortas", second[0]["content"])
        self.assertEqual(second[1]["content"], q1["content"])
        # las notas, delante de la última pregunta: la fija y la relacionada
        last = second[-1]["content"]
        self.assertTrue(last.endswith(q2["content"]))
        self.assertIn("Prefiero respuestas cortas", last)
        self.assertIn("Tengo una Raspberry Pi 5 con 8 GB", last)
        self.assertNotIn("Raspberry Pi 5", first[-1]["content"])  # en la 1.ª pregunta no venía al caso

    def test_no_memory_no_change(self):
        call("api/chat", {"messages": [{"role": "user", "content": "hola"}], "stream": True})
        self.assertEqual(RECEIVED[0]["messages"][-1]["content"], "hola")


if __name__ == "__main__":
    unittest.main()
