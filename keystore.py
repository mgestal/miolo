"""Claves de los servicios en la nube (OpenRouter, Gemini, Tavily…): dónde se guardan y cómo se leen.

* En la Raspberry (servidor) cada clave es un fichero de texto en ~/.config/llm-web/<nombre>.key con permisos 600.
  Lo puede poner a mano el administrador o escribirlo desde la web (Menú → Configuración → Claves de servicios,
  sólo el administrador y sólo por https, Tailscale o la red local). La web nunca las muestra.
* En la versión de escritorio para Windows se escriben desde Ajustes y se guardan cifradas con la cuenta de
  Windows (DPAPI): el fichero <nombre>.key.dpapi sólo lo puede descifrar el mismo usuario en el mismo PC.
  En macOS y Linux de escritorio se guardan como en el servidor (fichero con permisos 600 en la carpeta del usuario).

Las claves nunca se devuelven al navegador: la web sólo sabe si cada una está puesta o no.
"""
import os
import secrets
import sys
from pathlib import Path

KEY_DIR = Path(os.environ.get("MIOLO_KEY_DIR") or Path.home() / ".config/llm-web")
WINDOWS = sys.platform == "win32"


# ------------------------------------------------------------- DPAPI (Windows)
if WINDOWS:
    import ctypes
    from ctypes import wintypes

    class _Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    _crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _crypt32.CryptProtectData.argtypes = [ctypes.POINTER(_Blob), wintypes.LPCWSTR, ctypes.POINTER(_Blob),
                                          ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob)]
    _crypt32.CryptUnprotectData.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.POINTER(_Blob),
                                            ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob)]
    _kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    _ENTROPY = b"Miolo/keystore/1"
    _UI_FORBIDDEN = 0x1

    def _blob(data):
        buf = ctypes.create_string_buffer(data, len(data))
        return _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf

    def _call(fn, data):
        src, _keep1 = _blob(data)
        ent, _keep2 = _blob(_ENTROPY)
        out = _Blob()
        if fn is _crypt32.CryptProtectData:
            ok = fn(ctypes.byref(src), "Miolo", ctypes.byref(ent), None, None, _UI_FORBIDDEN, ctypes.byref(out))
        else:
            ok = fn(ctypes.byref(src), None, ctypes.byref(ent), None, None, _UI_FORBIDDEN, ctypes.byref(out))
        if not ok:
            raise OSError(ctypes.get_last_error(), "DPAPI")
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            _kernel32.LocalFree(out.pbData)

    def protect(data: bytes) -> bytes:
        return _call(_crypt32.CryptProtectData, data)

    def unprotect(data: bytes) -> bytes:
        return _call(_crypt32.CryptUnprotectData, data)


# ------------------------------------------------------------------ lectura
def read(path):
    """Contenido de la clave (sin espacios) o None. Acepta el fichero en claro o su versión cifrada (.dpapi)."""
    path = Path(path)
    try:
        return path.read_text(encoding="utf-8").strip() or None
    except OSError:
        pass
    if WINDOWS:
        try:
            return unprotect(path.with_name(path.name + ".dpapi").read_bytes()).decode("utf-8").strip() or None
        except (OSError, UnicodeDecodeError):
            return None
    return None


def exists(path):
    return read(path) is not None


# ----------------------------------------------------------------- escritura
def write(path, value):
    """Guarda la clave: cifrada con DPAPI en Windows; en los demás sistemas, fichero con permisos 600."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    value = (value or "").strip()
    if WINDOWS:
        target = path.with_name(path.name + ".dpapi")
        tmp = target.with_name(f"{target.name}.{secrets.token_hex(4)}.tmp")  # uno por escritura
        try:
            tmp.write_bytes(protect(value.encode("utf-8")))
            os.replace(tmp, target)
        finally:
            tmp.unlink(missing_ok=True)
        try:
            path.unlink()  # por si había una copia en claro
        except OSError:
            pass
        return
    tmp = path.with_name(f"{path.name}.{secrets.token_hex(4)}.tmp")  # uno por escritura (guardados simultáneos)
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(value + "\n")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def delete(path):
    path = Path(path)
    for p in (path, path.with_name(path.name + ".dpapi")):
        try:
            p.unlink()
        except OSError:
            pass
