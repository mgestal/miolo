"""Servidor de modelos MLX (Mac con chip Apple) para Miolo: mlx-lm con las mismas protecciones que llama-server.

Miolo lo arranca como proceso hijo (engine.ProcessEngine) cuando el modelo elegido es una carpeta MLX. Sobre el
servidor de mlx-lm (compatible con la API de OpenAI) añade:
  * clave obligatoria (cabecera «Authorization: Bearer», llega por la variable MIOLO_MLX_KEY): sin ella no responde
    ni a otras páginas web ni a otros programas del equipo;
  * sin cabeceras CORS: ninguna página web puede leer sus respuestas;
  * sólo el modelo con el que se arranca (mlx-lm cargaría o descargaría cualquier otro que se pida por nombre);
  * /health («loading» mientras carga), /props y /metrics como los de llama-server, que es lo que lee Miolo.

Uso: python mlxserve.py --model <carpeta> --port <n> [--ctx <tokens>]   (en el paquete: Miolo --mlx-server …)
"""
import argparse
import hmac
import io
import json
import os
import sys
import threading
import time
from pathlib import Path


def main(argv=None):
    ap = argparse.ArgumentParser(prog="mlxserve")
    ap.add_argument("--model", required=True)
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--ctx", type=int, default=16384)
    a = ap.parse_args(argv)
    key = os.environ.pop("MIOLO_MLX_KEY", "")
    if len(key) < 16:
        sys.exit("mlxserve: falta la clave (MIOLO_MLX_KEY)")
    model = str(Path(a.model).resolve())
    parent = os.getppid()

    def watchdog():  # si Miolo se cierra de golpe, no dejar este proceso ocupando memoria y el puerto
        while True:
            time.sleep(2)
            if os.getppid() != parent:
                os._exit(0)
    threading.Thread(target=watchdog, daemon=True).start()

    import mlx_lm
    from mlx_lm import server as S

    counters = {"prompt": 0, "predicted": 0, "processing": 0}
    lock = threading.Lock()

    class Handler(S.APIHandler):
        def _authorized(self):
            got = self.headers.get("Authorization", "")
            if hmac.compare_digest(got.encode(), ("Bearer " + key).encode()):
                return True
            self._json(401, {"error": {"message": "Invalid API Key", "type": "authentication_error"}})
            return False

        def _set_cors_headers(self):  # nada de CORS: sólo Miolo (que no es un navegador) habla con este servidor
            pass

        def _json(self, code, obj):
            data = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_OPTIONS(self):
            self._json(403, {"error": "forbidden"})

        def do_GET(self):
            if not self._authorized():
                return
            mp = self.response_generator.model_provider
            path = self.path.split("?", 1)[0]
            if path == "/health":
                if not self.response_generator.is_healthy:
                    return self._json(500, {"status": "error"})
                if mp.model is None:
                    return self._json(503, {"status": "loading"})
                return self._json(200, {"status": "ok"})
            if path == "/props":
                return self._json(200, {"default_generation_settings": {"n_ctx": a.ctx}, "total_slots": 1,
                                        "model_path": model, "build_info": f"mlx-lm {mlx_lm.__version__}"})
            if path == "/v1/models":
                return self._json(200, {"object": "list", "data": [{"id": Path(model).name, "object": "model",
                                                                     "owned_by": "mlx", "meta": {}}]})
            if path == "/metrics":
                with lock:
                    text = (f"llamacpp:prompt_tokens_total {counters['prompt']}\n"
                            f"llamacpp:tokens_predicted_total {counters['predicted']}\n"
                            f"llamacpp:requests_processing {counters['processing']}\n").encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; version=0.0.4")
                self.send_header("Content-Length", str(len(text)))
                self.end_headers()
                return self.wfile.write(text)
            self._json(404, {"error": "not found"})

        def do_POST(self):
            if not self._authorized():
                return
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return self._json(400, {"error": "JSON no válido"})
            if not isinstance(body, dict):
                return self._json(400, {"error": "JSON no válido"})
            body["model"] = "default_model"  # nunca otro modelo, adaptador ni borrador que pida la petición
            for k in ("adapters", "draft_model"):
                body.pop(k, None)
            data = json.dumps(body).encode()
            self.rfile = io.BytesIO(data)
            self.headers.replace_header("Content-Length", str(len(data))) if "Content-Length" in self.headers \
                else self.headers.add_header("Content-Length", str(len(data)))
            with lock:
                counters["processing"] += 1
            try:
                super().do_POST()
            finally:
                with lock:
                    counters["processing"] -= 1

        def completion_usage_response(self, *args, **kwargs):  # cuenta los tokens (también en las respuestas por partes)
            r = super().completion_usage_response(*args, **kwargs)
            try:
                u = r.get("usage") or {}
                with lock:
                    counters["prompt"] += int(u.get("prompt_tokens") or 0)
                    counters["predicted"] += int(u.get("completion_tokens") or 0)
            except Exception:
                pass
            return r

        def generate_response(self, *args, **kwargs):
            r = super().generate_response(*args, **kwargs)
            try:
                u = r.get("usage") if isinstance(r, dict) and not getattr(self, "stream", False) else None
                if u:
                    with lock:
                        counters["prompt"] += int(u.get("prompt_tokens") or 0)
                        counters["predicted"] += int(u.get("completion_tokens") or 0)
            except Exception:
                pass
            return r

        def log_message(self, fmt, *args):  # sin una línea por petición en el registro
            pass

    def run(host, port, model_provider, server_class=S.ThreadingHTTPServer, handler_class=None):
        cache = S.LRUPromptCache(model_provider.cli_args.prompt_cache_size)
        S._run_http_server(host, port, S.ResponseGenerator(model_provider, cache), server_class, Handler)  # noqa: SLF001

    S.run = run
    sys.argv = ["mlx_lm.server", "--model", model, "--host", "127.0.0.1", "--port", str(a.port),
                "--allowed-origins", f"http://127.0.0.1:{a.port}", "--max-tokens", str(min(a.ctx, 32768)),
                "--prompt-cache-size", "4", "--decode-concurrency", "1", "--prompt-concurrency", "1",
                "--log-level", "WARNING"]
    S.main()


if __name__ == "__main__":
    main()
