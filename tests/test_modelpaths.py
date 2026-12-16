"""📁 Dónde se guardan los modelos locales: <autor>/<repositorio>/ dentro de la carpeta de modelos (la estructura de
Hugging Face, la que esperan otras aplicaciones para importarlos). Al arrancar, Miolo mueve ahí los que estaban donde
se guardaban antes (sueltos o en mlx/), con su mmproj, y cambia por el archivo los enlaces que se hicieron a mano."""
import http.cookiejar
import json
import os
import socket
import subprocess
import sys
import time
import unittest
import urllib.request

import _env
import catalog

QWEN = "unsloth/Qwen3.5-4B-GGUF/Qwen3.5-4B-Q4_K_M.gguf"
MED = "unsloth/medgemma-2-26B-A4B-it-GGUF/medgemma-2-26B-A4B-it-UD-Q8_K_XL.gguf"
MLX = "mlx-community/Qwen3.5-0.8B-MLX-4bit"


def old_layout(d):
    """Una carpeta de modelos como la de antes de la 2.0.12."""
    d.mkdir(parents=True)
    (d / "Qwen3.5-4B-Q4_K_M.gguf").write_bytes(b"q" * 10)
    (d / "mmproj-Qwen3.5-4B-Q4_K_M.gguf").write_bytes(b"v" * 5)
    (d / "medgemma-2-26B-A4B-it-UD-Q8_K_XL.gguf").write_bytes(b"m" * 7)  # del buscador: no está en el catálogo
    link = d / MED
    link.parent.mkdir(parents=True)
    link.symlink_to(d / "medgemma-2-26B-A4B-it-UD-Q8_K_XL.gguf")  # el enlace hecho a mano
    (d / "otro.gguf").write_bytes(b"o")  # copiado a mano: se queda donde está
    m = d / "mlx" / "Qwen3.5-0.8B-MLX-4bit"
    m.mkdir(parents=True)
    (m / "config.json").write_text("{}")
    (m / "model.safetensors").write_bytes(b"s")


class Migrate(unittest.TestCase):
    def test_moves_to_author_repo(self):
        d = _env.TMP / "models-migrate"
        old_layout(d)
        moved = catalog.migrate(d)
        self.assertEqual(moved, {"Qwen3.5-4B-Q4_K_M.gguf": QWEN, "mlx/Qwen3.5-0.8B-MLX-4bit": MLX,
                                 "medgemma-2-26B-A4B-it-UD-Q8_K_XL.gguf": MED})
        self.assertEqual((d / QWEN).read_bytes(), b"q" * 10)
        self.assertTrue((d / "unsloth/Qwen3.5-4B-GGUF/mmproj-Qwen3.5-4B-Q4_K_M.gguf").is_file())
        self.assertEqual(catalog.find_mmproj(d, QWEN), d / "unsloth/Qwen3.5-4B-GGUF/mmproj-Qwen3.5-4B-Q4_K_M.gguf")
        self.assertFalse((d / MED).is_symlink())  # el enlace se ha cambiado por el archivo
        self.assertEqual((d / MED).read_bytes(), b"m" * 7)
        self.assertTrue((d / MLX / "config.json").is_file())
        self.assertFalse((d / "mlx").exists())
        self.assertTrue((d / "otro.gguf").is_file())
        self.assertEqual(catalog.migrate(d), {})  # la segunda vez no hay nada que hacer


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class App(unittest.TestCase):
    """El escritorio arranca con la carpeta antigua: lista los modelos en su sitio nuevo y sigue con el elegido."""

    @classmethod
    def setUpClass(cls):
        cls.models, data = _env.TMP / "models-app", _env.TMP / "data-modelpaths"
        old_layout(cls.models)
        data.mkdir()
        (data / "config.json").write_text(json.dumps({"model": "medgemma-2-26B-A4B-it-UD-Q8_K_XL.gguf"}))
        cls.port, token = free_port(), "zz-token-de-prueba"
        env = dict(os.environ, DATA_DIR=str(data), MODELS_DIR=str(cls.models), WEBUI_PORT=str(cls.port),
                   WEBUI_HOST="127.0.0.1", MIOLO_DESKTOP="1", MIOLO_DESKTOP_TOKEN=token, MIOLO_ENGINE="process",
                   MIOLO_LLAMA_DIR=str(_env.TMP / "no-llama"), LLM_URL=f"http://127.0.0.1:{free_port()}")
        cls.proc = subprocess.Popen([sys.executable, str(_env.ROOT / "app.py")], env=env, cwd=str(_env.TMP),
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.web = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        for _ in range(100):
            try:
                cls.web.open(f"http://127.0.0.1:{cls.port}/desktop-auth?k={token}", timeout=2)
                return
            except OSError:
                time.sleep(0.1)
        raise RuntimeError("Miolo no arrancó")

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(10)

    def api(self, path, method="GET"):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/{path}", method=method, headers={"X-LLM": "1"})
        with self.web.open(req, timeout=10) as r:
            return json.load(r)

    def test_list_and_delete(self):
        c = self.api("config")
        self.assertEqual(c["config"]["model"], MED)  # el elegido sigue elegido, con su ruta nueva
        self.assertEqual([m["file"] for m in c["models"]], ["otro.gguf", MED, QWEN])  # sin MLX: no es un Mac
        qwen = next(m for m in c["models"] if m["file"] == QWEN)
        self.assertEqual(sorted(f["name"] for f in qwen["files"]),
                         ["Qwen3.5-4B-Q4_K_M.gguf", "mmproj-Qwen3.5-4B-Q4_K_M.gguf"])
        r = self.api("models?file=" + urllib.parse.quote(QWEN, safe=""), "DELETE")
        self.assertTrue(r["ok"])
        self.assertFalse((self.models / "unsloth/Qwen3.5-4B-GGUF").exists())  # sin carpetas vacías
        self.assertTrue((self.models / MED).is_file())


if __name__ == "__main__":
    unittest.main()
