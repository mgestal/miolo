"""Texto de un PDF. Usa pdftotext (poppler) si está instalado, que respeta mejor las columnas y tablas;
si no (Windows, macOS sin poppler) usa pypdf, que va incluido en la versión de escritorio."""
import os
import re
import shutil
import subprocess
import sys

_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


class PdfError(ValueError):
    pass


def _clean(text):
    text = text.replace("\f", "\n")
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _pdftotext_exe():
    return os.environ.get("MIOLO_PDFTOTEXT") or shutil.which("pdftotext")


def _pdftotext(raw, timeout):
    exe = _pdftotext_exe()
    if not exe:
        return None
    try:
        r = subprocess.run([exe, "-layout", "-enc", "UTF-8", "-", "-"], input=raw, capture_output=True,
                           timeout=timeout, creationflags=_NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise PdfError("El PDF tarda demasiado en procesarse.")
    if r.returncode != 0:
        return None  # otro pdftotext (p. ej. el de Git para Windows) que no lee de la entrada: probamos pypdf
    return r.stdout.decode("utf-8", "replace")


def _pypdf_limited(raw, timeout, tried_pdftotext=False):
    """pypdf con el mismo límite de tiempo que pdftotext. Si se pasa, se responde con error y el hilo (que no se
    puede interrumpir) termina por su cuenta en segundo plano."""
    import threading
    box = {}

    def run():
        try:
            box["text"] = _pypdf(raw, tried_pdftotext)
        except Exception as e:
            box["error"] = e
    t = threading.Thread(target=run, daemon=True, name="pypdf")
    t.start()
    t.join(timeout)
    if t.is_alive():
        raise PdfError("El PDF tarda demasiado en procesarse.")
    if "error" in box:
        raise box["error"]
    return box["text"]


def _pypdf(raw, tried_pdftotext=False):
    try:
        import io
        import pypdf
    except ImportError:
        if tried_pdftotext:
            raise PdfError("No se pudo leer el PDF (¿protegido o dañado?).")
        raise PdfError("No se pueden leer PDF en este equipo (falta pdftotext o pypdf).")
    try:
        rd = pypdf.PdfReader(io.BytesIO(raw), strict=False)
        if rd.is_encrypted:
            rd.decrypt("")  # muchos PDF sólo tienen contraseña de permisos
        return "\n\n".join((p.extract_text() or "") for p in rd.pages)
    except Exception as e:
        raise PdfError(f"No se pudo leer el PDF (¿protegido o dañado?): {type(e).__name__}.")


def to_text(raw, timeout=90):
    text = _pdftotext(raw, timeout)
    if text is None:
        text = _pypdf_limited(raw, timeout, tried_pdftotext=bool(_pdftotext_exe()))
    return _clean(text)


# ----------------------------------------------- Word (.docx) y LibreOffice (.odt)
OFFICE_MAX = 60 * 2**20  # XML descomprimido como mucho (contra ficheros ZIP «bomba»)
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_TX = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
_TB = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"
_OF = "{urn:oasis:names:tc:opendocument:xmlns:office:1.0}"


def office_kind(raw):
    """«docx», «odt» o None según el contenido (no el nombre)."""
    import io
    import zipfile
    if not raw.startswith(b"PK"):
        return None
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            names = set(z.namelist())
            if "word/document.xml" in names:
                return "docx"
            if "content.xml" in names and z.read("mimetype")[:60].startswith(b"application/vnd.oasis.opendocument.text"):
                return "odt"
    except (zipfile.BadZipFile, KeyError, OSError, RuntimeError):
        return None
    return None


def _xml(raw, name):
    import io
    import zipfile
    import xml.etree.ElementTree as ET
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            info = z.getinfo(name)
            if info.file_size > OFFICE_MAX:
                raise PdfError("El documento es demasiado grande.")
            with z.open(info) as f:
                data = f.read(OFFICE_MAX + 1)
        if len(data) > OFFICE_MAX:
            raise PdfError("El documento es demasiado grande.")
        return ET.fromstring(data)
    except PdfError:
        raise
    except Exception as e:  # ZIP o XML dañado, protegido con contraseña…
        raise PdfError(f"No se pudo leer el documento (¿protegido o dañado?): {type(e).__name__}.")


def _docx_par(p):
    out = []
    for el in p.iter():
        if el.tag == _W + "t" and el.text:
            out.append(el.text)
        elif el.tag == _W + "tab":
            out.append("\t")
        elif el.tag in (_W + "br", _W + "cr"):
            out.append("\n")
    return "".join(out)


def _docx_block(el, lines):
    for ch in el:
        if ch.tag == _W + "p":
            lines.append(_docx_par(ch))
        elif ch.tag == _W + "tbl":  # una fila por línea, celdas separadas por « | »
            for tr in ch.iter(_W + "tr"):
                cells = [" ".join(_docx_par(p) for p in tc.iter(_W + "p")).strip() for tc in tr.findall(_W + "tc")]
                lines.append(" | ".join(cells))
            lines.append("")
        elif ch.tag in (_W + "sdt", _W + "sdtContent", _W + "customXml"):  # controles de contenido: lo de dentro
            _docx_block(ch, lines)


def _odt_text(el):
    """Texto de un párrafo de ODF, con sus espacios (text:s), tabuladores y saltos de línea."""
    out = [el.text or ""]
    for ch in el:
        if ch.tag == _TX + "s":
            out.append(" " * int(ch.get(_TX + "c") or 1))
        elif ch.tag == _TX + "tab":
            out.append("\t")
        elif ch.tag == _TX + "line-break":
            out.append("\n")
        elif ch.tag not in (_TX + "note", "{urn:oasis:names:tc:opendocument:xmlns:office:1.0}annotation"):
            out.append(_odt_text(ch))
        out.append(ch.tail or "")
    return "".join(out)


def _odt_block(el, lines):
    for ch in el:
        if ch.tag in (_TX + "p", _TX + "h"):
            lines.append(_odt_text(ch))
        elif ch.tag == _TB + "table":
            for tr in ch.iter(_TB + "table-row"):
                cells = [" ".join(_odt_text(p) for p in tc.iter(_TX + "p")).strip()
                         for tc in tr if tc.tag == _TB + "table-cell"]
                lines.append(" | ".join(cells))
            lines.append("")
        else:  # listas, secciones, marcos…: lo de dentro
            _odt_block(ch, lines)


def office_to_text(raw):
    """Texto de un .docx o un .odt: párrafos en orden y tablas fila a fila. Sin imágenes."""
    kind = office_kind(raw)
    lines = []
    if kind == "docx":
        body = _xml(raw, "word/document.xml").find(_W + "body")
        if body is not None:
            _docx_block(body, lines)
    elif kind == "odt":
        text = _xml(raw, "content.xml").find(f"{_OF}body/{_OF}text")
        if text is not None:
            _odt_block(text, lines)
    else:
        raise PdfError("No es un documento de Word (.docx) ni de LibreOffice (.odt).")
    return _clean("\n".join(lines))
