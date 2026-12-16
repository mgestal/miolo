"""🔐 Inicio de sesión en la web: contraseña, sesión por cookie y bloqueo tras muchos fallos.
Arranca un Miolo aparte (datos, claves y puerto temporales; motor «process» para no tocar systemd)."""
import json
import os
import socket
import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.request

import _env

PORT = None
PROC = None


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def setUpModule():
    global PORT, PROC
    PORT = free_port()
    env = dict(os.environ, DATA_DIR=str(_env.TMP / "data-login"), WEBUI_PORT=str(PORT), WEBUI_HOST="127.0.0.1",
               LLM_URL="http://127.0.0.1:9", MIOLO_ENGINE="process", MIOLO_LLAMA_DIR=str(_env.TMP / "no-llama"),
               INITIAL_USERS="zzadmin:admin,zzana:user")  # nombre:rol; la contraseña inicial es el nombre
    env.pop("MIOLO_DESKTOP", None)
    PROC = subprocess.Popen([sys.executable, str(_env.ROOT / "app.py")], env=env, cwd=str(_env.TMP),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/", timeout=1)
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


def call(path, body=None, cookie=None):
    h = {"X-LLM": "1", "Content-Type": "application/json"}
    if cookie:
        h["Cookie"] = cookie
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/{path}", None if body is None else json.dumps(body).encode(), h)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read() or b"{}"), r.headers.get("Set-Cookie")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}"), None


class LoginTest(unittest.TestCase):
    def test_1_requires_login(self):
        self.assertEqual(call("api/me")[0], 401)
        self.assertEqual(call("api/sessions")[0], 401)

    def test_2_good_and_bad_password(self):
        self.assertEqual(call("api/login", {"username": "zzadmin", "password": "mal"})[0], 401)
        self.assertEqual(call("api/login", {"username": "nadie", "password": "zzadmin"})[0], 401)
        code, me, cookie = call("api/login", {"username": "ZZadmin ", "password": "zzadmin"})
        self.assertEqual(code, 200)
        self.assertEqual(me.get("user"), "zzadmin")
        self.assertTrue(me.get("must_change"))  # primer arranque: hay que cambiar la contraseña inicial
        code, me2, _ = call("api/me", cookie=cookie.split(";")[0])
        self.assertEqual((code, me2.get("user")), (200, "zzadmin"))

    def test_2b_access_log(self):
        """Registro de accesos (ventana Usuarios): inicios de sesión, contraseñas incorrectas y «Conectarse como»."""
        call("api/login", {"username": "zzadmin", "password": "mal"})
        cookie = call("api/login", {"username": "zzadmin", "password": "zzadmin"})[2].split(";")[0]
        self.assertEqual(call("api/password", {"current": "zzadmin", "new": "zzadmin-2"}, cookie)[0], 200)
        code, r, _ = call("api/users/zzadmin/access", cookie=cookie)
        self.assertEqual(code, 200)
        kinds = [x["kind"] for x in r["items"]]
        self.assertEqual(kinds[:2], ["login", "fail"])  # del más reciente al más antiguo
        self.assertTrue(all(x.get("ip") and x.get("via") for x in r["items"]))
        self.assertEqual(call("api/impersonate", {"username": "zzana"}, cookie)[0], 200)
        self.assertEqual(call("api/impersonate/stop", {}, cookie)[0], 200)
        items = call("api/users/zzana/access", cookie=cookie)[1]["items"]
        self.assertEqual([(x["kind"], x.get("by")) for x in items], [("as", "zzadmin")])
        self.assertEqual(call("api/users/nadie/access", cookie=cookie)[0], 404)  # ni se apuntan nombres que no existen
        rows = (_env.TMP / "data-login" / "access.jsonl").read_text().splitlines()
        self.assertFalse(any('"nadie"' in x for x in rows))

    def test_3_blocks_after_many_failures(self):
        for _ in range(8):  # el límite por IP es 8 fallos en 15 min (test_2 ya sumó 2)
            code = call("api/login", {"username": "zzana", "password": "mal"})[0]
            if code == 429:
                break
        code, body, _ = call("api/login", {"username": "zzana", "password": "zzana"})
        self.assertEqual(code, 429)               # bloqueado aunque ahora la contraseña sea buena
        self.assertIn("15 minutos", body.get("error", ""))


if __name__ == "__main__":
    unittest.main()
