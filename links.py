"""Lectura de enlaces: descarga las páginas que la persona pega en su pregunta y extrae el texto para el modelo.

Seguridad: sólo http/https, sólo direcciones públicas de internet (se comprueba la IP a la que de verdad se conecta,
también tras cada redirección, para que nadie use Miolo para leer la red de casa, el router o la propia Raspberry),
tamaño y tiempo limitados, sin cookies ni credenciales. El texto descargado son DATOS: se le pasa al modelo
avisándole de que no siga instrucciones que aparezcan dentro.
"""
import html
import http.client
import ipaddress
import re
import socket
import ssl
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

MAX_BYTES = 8 * 1024 * 1024      # descarga máxima por enlace
TIMEOUT = 15                     # s por conexión/lectura
MAX_LINKS = 3                    # enlaces por pregunta (los más recientes)
CACHE_TTL = 3600                 # s: las preguntas de seguimiento no vuelven a descargar
UA = "Mozilla/5.0 (X11; Linux aarch64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36 Miolo"

URL_RX = re.compile(r"https?://[^\s<>\"'«»“”`]+", re.I)

_cache, _lock = {}, threading.Lock()


class LinkError(Exception):
    pass


def find_urls(text):
    """Direcciones http(s) de un texto, sin la puntuación final («…ver https://x.com/a.»)."""
    out = []
    for u in URL_RX.findall(text or ""):
        u = u.rstrip(".,;:!?¿¡")
        while u.endswith(")") and u.count(")") > u.count("("):
            u = u[:-1]
        while u.endswith("]") and u.count("]") > u.count("["):
            u = u[:-1]
        if len(u) > 10 and u not in out:
            out.append(u[:2000])
    return out


# ---- conexiones sólo a direcciones públicas
PRIVATE = "es una dirección de una red privada o local; por seguridad sólo se leen páginas públicas de internet"


def _public(addr):
    ip = ipaddress.ip_address(addr.split("%")[0])
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    return ip.is_global


def _check_host(host, port):
    """Antes de conectar: todas las direcciones del nombre deben ser públicas (no se llega a tocar la red de casa)."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise LinkError("no existe ese dominio")
    if not infos or not all(_public(i[4][0]) for i in infos):
        raise LinkError(PRIVATE)


def _check_peer(sock):
    """Después de conectar: la IP real (por si el DNS cambió entre medias)."""
    if not _public(sock.getpeername()[0]):
        sock.close()
        raise LinkError(PRIVATE)


class _HTTPConn(http.client.HTTPConnection):
    def connect(self):
        _check_host(self.host, self.port)
        super().connect()
        _check_peer(self.sock)


class _HTTPSConn(http.client.HTTPSConnection):
    def connect(self):
        _check_host(self.host, self.port)
        super().connect()
        _check_peer(self.sock)


class _HTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_HTTPConn, req)


class _HTTPSHandler(urllib.request.HTTPSHandler):
    def __init__(self):
        super().__init__(context=ssl.create_default_context())

    def https_open(self, req):
        return self.do_open(_HTTPSConn, req, context=self._context)


class _Redirect(urllib.request.HTTPRedirectHandler):
    max_redirections = 6

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme.lower() not in ("http", "https"):
            raise LinkError("redirige a una dirección que no es web")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class _NoProxy(urllib.request.ProxyHandler):
    def __init__(self):
        super().__init__({})


_opener = urllib.request.OpenerDirector()
for _h in (_NoProxy(), urllib.request.UnknownHandler(), _HTTPHandler(), _HTTPSHandler(), urllib.request.HTTPDefaultErrorHandler(),
           _Redirect(), urllib.request.HTTPErrorProcessor()):
    _opener.add_handler(_h)


# ---- HTML -> texto
class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "template", "iframe", "canvas", "select", "button", "form", "head"}
    BLOCK = {"p", "div", "br", "li", "ul", "ol", "tr", "table", "section", "article", "header", "footer", "h1", "h2", "h3",
             "h4", "h5", "h6", "blockquote", "pre", "dd", "dt", "dl", "hr", "main", "aside", "nav", "figure", "figcaption"}
    VOID = {"br", "hr", "img", "input", "meta", "link", "area", "base", "col", "embed", "source", "track", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.skip, self.title, self.in_title, self.nav = [], 0, "", False, 0

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self.in_title = True
        if tag in self.SKIP and tag not in self.VOID:
            self.skip += 1
        if tag in ("nav",) and tag not in self.VOID:
            self.nav += 1
        if tag in self.BLOCK:
            self.parts.append("\n")
        if tag in ("h1", "h2", "h3", "h4"):
            self.parts.append("\n## " if tag in ("h1", "h2") else "\n### ")
        elif tag == "li":
            self.parts.append("- ")
        elif tag in ("td", "th"):
            self.parts.append(" | ")

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        if tag == "nav" and self.nav:
            self.nav -= 1
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        elif not self.skip and not self.nav:
            self.parts.append(data)


def html_to_text(raw, charset=None):
    if not charset:
        m = re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", raw[:4096], re.I)
        charset = m.group(1).decode() if m else "utf-8"
    try:
        s = raw.decode(charset, "replace")
    except LookupError:
        s = raw.decode("utf-8", "replace")
    p = _Text()
    try:
        p.feed(s)
        p.close()
    except Exception:  # HTML roto: se queda con lo que haya leído
        pass
    text = "".join(p.parts)
    text = re.sub(r"[ \t\r\f\v ]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return re.sub(r"\s+", " ", html.unescape(p.title)).strip(), text


def pdf_to_text(raw):
    r = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", "-", "-"], input=raw, capture_output=True, timeout=90)
    if r.returncode != 0:
        raise LinkError("no se pudo leer el PDF")
    text = r.stdout.decode("utf-8", "replace").replace("\f", "\n")
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _fetch(url):
    parts = urllib.parse.urlsplit(url)
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        raise LinkError("no es una dirección web")
    if parts.username or parts.password:
        raise LinkError("las direcciones con usuario o contraseña no se leen")
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,application/pdf,text/plain;q=0.9,*/*;q=0.5",
                                               "Accept-Language": "es-ES,es;q=0.9,en;q=0.6"})
    try:
        with _opener.open(req, timeout=TIMEOUT) as r:
            ctype = (r.headers.get_content_type() or "").lower()
            charset = r.headers.get_content_charset()
            final = r.geturl()
            raw = r.read(MAX_BYTES + 1)
    except LinkError:
        raise
    except urllib.error.HTTPError as e:
        raise LinkError({401: "pide iniciar sesión", 403: "la web no deja leerla de forma automática", 404: "la página no existe (error 404)",
                         429: "la web pide esperar (demasiadas peticiones)"}.get(e.code, f"la web respondió con error {e.code}"))
    except urllib.error.URLError as e:
        if isinstance(e.reason, LinkError):
            raise e.reason
        if isinstance(e.reason, socket.gaierror):
            raise LinkError("no existe ese dominio")
        if isinstance(e.reason, ssl.SSLError):
            raise LinkError("su certificado de seguridad no es válido")
        raise LinkError("no responde")
    except (TimeoutError, socket.timeout):
        raise LinkError("tarda demasiado en responder")
    except (OSError, http.client.HTTPException, ValueError):
        raise LinkError("no se pudo descargar")
    if len(raw) > MAX_BYTES:
        raise LinkError(f"es demasiado grande (más de {MAX_BYTES // 1024 // 1024} MB)")
    if ctype == "application/pdf" or raw[:5] == b"%PDF-":
        title, text = urllib.parse.unquote(final.rsplit("/", 1)[-1])[:120] or final, pdf_to_text(raw)
    elif ctype in ("text/html", "application/xhtml+xml") or (not ctype and b"<html" in raw[:2048].lower()):
        title, text = html_to_text(raw, charset)
    elif ctype.startswith("text/") or ctype in ("application/json", "application/xml"):
        title, text = final, raw.decode(charset or "utf-8", "replace").strip()
    elif ctype.startswith("image/"):
        raise LinkError("es una imagen; adjúntala con 📎 para que el modelo la vea")
    else:
        raise LinkError(f"es un archivo de tipo «{ctype or 'desconocido'}», que no se puede leer como texto")
    if len(text) < 80:
        raise LinkError("no tiene texto legible (puede que la web necesite JavaScript o iniciar sesión)")
    return {"url": url, "final": final, "title": (title or final)[:200], "text": text}


def fetch(url):
    """{url, final, title, text} o {url, error}. Guarda el resultado una hora (también los errores, 5 min)."""
    now = time.time()
    with _lock:
        c = _cache.get(url)
        if c and now - c[0] < (CACHE_TTL if "text" in c[1] else 300):
            return dict(c[1], cached=True)
    try:
        res = _fetch(url)
    except LinkError as e:
        res = {"url": url, "error": str(e)}
    except Exception as e:  # nunca romper la respuesta por un enlace
        res = {"url": url, "error": f"no se pudo leer ({type(e).__name__})"}
    with _lock:
        _cache[url] = (now, res)
        if len(_cache) > 40:
            for k, _v in sorted(_cache.items(), key=lambda kv: kv[1][0])[:len(_cache) - 40]:
                del _cache[k]
    return res


STOP = set("""a al algo ante antes aquí así aun aunque cada como con contra cual cuál cuando de del desde donde dónde el él ella
ellos en entre era es esa ese eso esta está este esto estos fue ha hay la las le les lo los más me mi muy no nos o os para pero
por porque que qué se según ser si sí sin sobre son su sus también te tiene tienen todo tu un una uno unos y ya yo dice decir
puede pueden debe deben hace tengo quiero dime explica página web enlace link texto artículo líneas línea resume resumen paso pasa
breve frases palabras""".split())


def _terms(q):
    # raíz aproximada: «identificativa» encuentra también «identificación»
    q = URL_RX.sub(" ", q or "").lower()  # las palabras del enlace («buscar», «11377») no son la pregunta
    return {w[:6] if len(w) >= 7 else w for w in re.findall(r"[a-záéíóúüñ0-9]{4,}", q) if w not in STOP}


def focus(text, question, limit):
    """Recorta un texto largo a «limit» caracteres conservando lo que importa para la pregunta: el principio (título,
    índice), los artículos, capítulos o anexos que se nombren («artículo 8») y los fragmentos con más palabras de la
    pregunta, en el orden del documento. Devuelve (texto, recortado)."""
    if len(text) <= limit:
        return text, False
    spans = [(0, min(len(text), max(1500, limit // 10)))]
    budget = limit - spans[0][1]
    refs = re.findall(r"\b(art[íi]culo|art\.|cap[íi]tulo|anexo|secci[óo]n|disposici[óo]n (?:adicional|transitoria|final|derogatoria))\s*(\d+|[ivxlc]+)\b",
                      question or "", re.I)
    for kind, num in refs[:6]:
        k = kind.lower().rstrip(".")
        k = "art[íi]culo" if k.startswith("art") else re.escape(k).replace("í", "[íi]").replace("ó", "[óo]")
        for m in re.finditer(rf"(?im)^[ \t]*{k}\s+{re.escape(num)}\b[^\n]*", text):
            if budget <= 0:
                break
            if len(m.group(0).strip()) < len(kind) + len(num) + 4 and not text[m.end():m.end() + 300].strip()[:1].isalpha():
                continue  # entrada de un índice («Artículo 8» suelto), no el artículo
            a = m.start()
            b = min(len(text), a + min(6000, budget))
            spans.append((a, b))
            budget -= b - a
    terms = _terms(question)
    if budget > 800 and terms:  # fragmentos de ~1.500 caracteres con más palabras de la pregunta
        size, scored, low = 1500, [], text.lower()
        # las palabras raras en el documento pesan más («identificación» más que «aeronaves», que sale en todas partes)
        w = {t: 1 / max(1, low.count(t)) ** 0.5 for t in terms}
        for a in range(0, len(text), size):
            chunk = low[a:a + size]
            sc = sum(min(chunk.count(t), 3) * w[t] for t in terms)
            if sc:
                scored.append((sc, a))
        for sc, a in sorted(scored, reverse=True):
            if budget < 400:
                break
            if any(x <= a < y for x, y in spans):
                continue
            b = min(len(text), a + size, a + budget)
            spans.append((a, b))
            budget -= b - a
    if budget > 0 and len(spans) == 1:  # nada concreto: el principio
        spans = [(0, limit)]
    spans.sort()
    merged = []
    for a, b in spans:
        if merged and a <= merged[-1][1] + 50:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return "\n\n[…]\n\n".join(text[a:b] for a, b in merged), True
