"""Entrada para programas externos (VS Code, Continue, Cline…): compatible con la API de OpenAI.

Aquí están las claves personales y la traducción de las respuestas; las rutas (api/v1/…), en app.py.
- Cada persona crea sus claves en la web. Sólo se guarda su SHA-256: {sha256: {"user","id","name","created","seen"}}.
- Una clave sólo sirve para preguntar: no da acceso a sesiones, memoria, ajustes ni administración."""
import hashlib
import json
import re
import secrets
import threading
import time
import uuid

PREFIX = "miolo_"
MAX_KEYS = 20  # por persona
lock = threading.Lock()
_file = _write = None


def init(path, write):
    """write(ruta, texto): escritura atómica y con permisos 600."""
    global _file, _write
    _file, _write = path, write


def _load():
    try:
        return json.loads(_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(d):
    _write(_file, json.dumps(d, ensure_ascii=False, indent=1))


def _ms():
    return int(time.time() * 1000)


def create(user, name):
    """Crea una clave y la devuelve: es la única vez que se puede ver."""
    name = re.sub(r"\s+", " ", str(name or "")).strip()[:60] or "Programa"
    with lock:
        d = _load()
        if sum(v["user"] == user for v in d.values()) >= MAX_KEYS:
            raise ValueError(f"Ya tienes {MAX_KEYS} claves: borra alguna que no uses.")
        tok = PREFIX + secrets.token_urlsafe(32)
        d[hashlib.sha256(tok.encode()).hexdigest()] = {"user": user, "id": uuid.uuid4().hex[:12], "name": name,
                                                       "created": _ms(), "seen": None}
        _save(d)
    return tok


def listing(user):
    with lock:
        rows = [{k: v.get(k) for k in ("id", "name", "created", "seen")} for v in _load().values() if v["user"] == user]
    return sorted(rows, key=lambda x: -x["created"])


def revoke(user, kid=None):
    """Borra una clave de esa persona (o todas). Devuelve cuántas."""
    with lock:
        d = _load()
        keep = {k: v for k, v in d.items() if v["user"] != user or kid not in (None, v["id"])}
        if len(keep) != len(d):
            _save(keep)
        return len(d) - len(keep)


def find(header):
    """Datos de la clave de una cabecera «Authorization: Bearer …», o None."""
    kind, _, tok = (header or "").partition(" ")
    tok = tok.strip()
    if kind.lower() != "bearer" or not tok.startswith(PREFIX):
        return None
    h = hashlib.sha256(tok.encode()).hexdigest()
    with lock:
        d = _load()
        k = d.get(h)
        if k and _ms() - (k.get("seen") or 0) > 60_000:
            k["seen"] = _ms()
            _save(d)
    return dict(k, key=h) if k else None


FIELDS = ("messages", "temperature", "top_p", "max_tokens", "stop", "tools", "tool_choice", "parallel_tool_calls")


def payload_of(b):
    """Petición de OpenAI -> la que usa Miolo. Lo que no se conoce se ignora."""
    msgs = b.get("messages")
    if not isinstance(msgs, list) or not msgs or not all(isinstance(m, dict) for m in msgs):
        raise ValueError("Falta la conversación (messages).")
    p = {k: b[k] for k in FIELDS if b.get(k) is not None}
    p["messages"] = [dict(m, role="system") if m.get("role") == "developer" else m for m in msgs]
    if "max_tokens" not in p and b.get("max_completion_tokens") is not None:
        p["max_tokens"] = b["max_completion_tokens"]
    p["chat_template_kwargs"] = {"enable_thinking": b.get("reasoning_effort") in ("medium", "high", "xhigh")}
    p["links"] = False  # las direcciones que haya en el código no se descargan
    return p


class Sink:
    """Ocupa el sitio de `wfile` mientras Miolo responde y traduce su SSE al de OpenAI: quita los avisos propios
    (llm_*), salvo que se pidan con «X-Miolo-Events: 1», y junta la respuesta si no se pidió en streaming.
    La cabecera HTTP se manda con el primer dato, para que un error anterior lleve su código."""
    IDLE = 15  # segundos sin nada que mandar antes de abrir la respuesta con un comentario (que no se corte la espera)

    def __init__(self, handler, model, stream, usage, events):
        self.h, self.raw = handler, handler.wfile
        self.model, self.stream, self.usage, self.events = model, stream, usage, events and stream
        self.id, self.t = "chatcmpl-" + uuid.uuid4().hex, time.time()
        self.buf, self.started, self.error, self.seen = b"", False, None, False
        self.text, self.reasoning, self.calls, self.finish_reason, self.tokens = [], [], {}, None, None

    # ---- lo que usa el resto de app.py
    def write(self, data):
        self.buf += data
        *lines, self.buf = self.buf.split(b"\n")
        for ln in lines:
            self._line(ln.strip())
        return len(data)

    def flush(self):
        if self.started:
            self.raw.flush()

    # ---- traducción
    def _line(self, ln):
        if ln.startswith(b":"):
            return self._idle()
        if not ln.startswith(b"data:"):
            return
        try:
            j = json.loads(ln[5:])
        except ValueError:  # también «[DONE]»: el final lo pone finish()
            return
        if not isinstance(j, dict):
            return
        if j.get("error"):
            return self._error(j["error"])
        if any(k.startswith("llm_") for k in j):
            return self._send(j) if self.events else self._idle()
        if "choices" not in j and not j.get("usage"):
            return
        self.seen = True
        if not self.stream:
            return self._collect(j)
        if not j.get("choices") and not self.usage:
            return  # los tokens, sólo a quien los pide (stream_options.include_usage)
        self._send({**j, "id": j.get("id") or self.id, "object": "chat.completion.chunk",
                    "created": j.get("created") or int(self.t), "model": j.get("model") or self.model,
                    "choices": j.get("choices") or []})

    def _collect(self, j):
        self.model, self.tokens = j.get("model") or self.model, j.get("usage") or self.tokens
        for ch in (j.get("choices") or [])[:1]:
            d = ch.get("delta") or {}
            self.text.append(d.get("content") or "")
            self.reasoning.append(d.get("reasoning_content") or d.get("reasoning") or "")
            self.finish_reason = ch.get("finish_reason") or self.finish_reason
            for c in d.get("tool_calls") or []:
                f = c.get("function") or {}
                x = self.calls.setdefault(c.get("index", len(self.calls)), {"id": None, "type": "function", "function": {"name": "", "arguments": ""}})
                x.update({k: v for k, v in c.items() if k not in ("index", "function") and v})
                x["function"]["name"] += f.get("name") or ""
                x["function"]["arguments"] += f.get("arguments") or ""

    def _error(self, e):
        e = e if isinstance(e, dict) else {"message": str(e)}
        if self.error:
            return
        try:
            code = int(e.get("code"))
        except (TypeError, ValueError):
            code = 502
        # un 401 o 403 es de la clave del proveedor, no de la de Miolo: el programa no debe pedir otra
        self.error = (code if 400 <= code < 600 and code not in (401, 403) else 502, str(e.get("message") or "Error del modelo"))
        if self.started:
            self._send(error_obj(*self.error))

    def _open(self):
        if self.started:
            return
        self.started = True
        self.h.wfile = self.raw  # las cabeceras se escriben en wfile
        self.h.send_response(200)
        self.h.send_header("Content-Type", "text/event-stream")
        self.h.send_header("Cache-Control", "no-cache")
        self.h.end_headers()
        self.h.wfile = self

    def _send(self, obj):
        self._open()
        self.raw.write(b"data: " + json.dumps(obj, ensure_ascii=False).encode() + b"\n\n")

    def _idle(self):
        if self.stream and (self.started or time.time() - self.t > self.IDLE):
            self._open()
            self.raw.write(b": espera\n\n")

    def finish(self):
        """Cierra la respuesta. Deja `wfile` como estaba."""
        self.write(b"\n")
        self.h.wfile = self.raw
        if not self.seen and not self.error:
            self._error({"message": "El modelo no ha respondido.", "code": 502})
        if self.started:
            self.raw.write(b"data: [DONE]\n\n")
        elif self.error:
            self.h.send_json(error_obj(*self.error), self.error[0])
        elif self.stream:  # sólo llegaron tokens, sin texto
            self._send({"id": self.id, "object": "chat.completion.chunk", "created": int(self.t), "model": self.model,
                        "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]})
            self.h.wfile = self.raw
            self.raw.write(b"data: [DONE]\n\n")
        else:
            msg = {"role": "assistant", "content": "".join(self.text)}
            if any(self.reasoning):
                msg["reasoning_content"] = "".join(self.reasoning)
            if self.calls:
                msg.update(content=msg["content"] or None, tool_calls=[self.calls[i] for i in sorted(self.calls)])
            self.h.send_json({"id": self.id, "object": "chat.completion", "created": int(self.t), "model": self.model,
                              "choices": [{"index": 0, "message": msg,
                                           "finish_reason": self.finish_reason or ("tool_calls" if self.calls else "stop")}],
                              "usage": self.tokens or {}})


def error_obj(code, msg):
    return {"error": {"message": msg, "code": code, "type": "invalid_request_error" if code < 500 else "server_error"}}
