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


def _pdftotext(raw, timeout):
    exe = os.environ.get("MIOLO_PDFTOTEXT") or shutil.which("pdftotext")
    if not exe:
        return None
    try:
        r = subprocess.run([exe, "-layout", "-enc", "UTF-8", "-", "-"], input=raw, capture_output=True,
                           timeout=timeout, creationflags=_NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise PdfError("El PDF tarda demasiado en procesarse.")
    if r.returncode != 0:
        raise PdfError("No se pudo leer el PDF (¿protegido o dañado?).")
    return r.stdout.decode("utf-8", "replace")


def _pypdf(raw):
    try:
        import io
        import pypdf
    except ImportError:
        raise PdfError("No se pueden leer PDF en este equipo (falta pdftotext o pypdf).")
    try:
        rd = pypdf.PdfReader(io.BytesIO(raw), strict=False)
        if rd.is_encrypted:
            rd.decrypt("")  # muchos PDF sólo tienen contraseña de permisos
        return "\n\n".join((p.extract_text() or "") for p in rd.pages)
    except Exception:
        raise PdfError("No se pudo leer el PDF (¿protegido o dañado?).")


def to_text(raw, timeout=90):
    text = _pdftotext(raw, timeout)
    if text is None:
        text = _pypdf(raw)
    return _clean(text)
