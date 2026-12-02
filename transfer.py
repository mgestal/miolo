"""Exportar e importar la configuración de un usuario de Miolo en un fichero cifrado con contraseña.

El fichero (.miolo) lleva, según quién exporta: las claves de los proveedores, la memoria personal, las carpetas
(con sus documentos), las sesiones (con sus imágenes) y las plantillas de instrucciones.

Cifrado, sólo con la biblioteca estándar de Python (la Raspberry no instala nada más):
  * clave a partir de la contraseña con scrypt (N=2^15, r=8, p=1) y una sal aleatoria de 16 bytes;
  * cifrado de flujo con SHAKE-256(clave ‖ nonce) (función de salida extensible usada como generador de flujo);
  * autenticación con HMAC-SHA256 (cifrar y después autenticar): un fichero alterado o una contraseña
    incorrecta se rechazan sin descifrar nada.
Formato: MAGIC ‖ sal(16) ‖ nonce(16) ‖ datos cifrados ‖ HMAC(32). Los datos son JSON comprimido con zlib.
"""
import hashlib
import hmac
import json
import os
import zlib

MAGIC = b"MIOLO-EXPORT\x01"
FORMAT = "miolo-export"
VERSION = 1
MAX_PLAIN = 600 * 2**20  # tope al descomprimir (evita «bombas zip»)


class TransferError(ValueError):
    pass


def _keys(password, salt):
    k = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 2**20, dklen=64)
    return k[:32], k[32:]


def _stream(key, nonce, n):
    return hashlib.shake_256(b"Miolo/stream/1" + key + nonce).digest(n)


def _xor(data, ks):
    return (int.from_bytes(data, "little") ^ int.from_bytes(ks, "little")).to_bytes(len(data), "little")


def encrypt(obj, password):
    if len(password or "") < 8:
        raise TransferError("La contraseña del fichero debe tener al menos 8 caracteres.")
    plain = zlib.compress(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 6)
    salt, nonce = os.urandom(16), os.urandom(16)
    k_enc, k_mac = _keys(password, salt)
    ct = _xor(plain, _stream(k_enc, nonce, len(plain)))
    head = MAGIC + salt + nonce
    return head + ct + hmac.new(k_mac, head + ct, hashlib.sha256).digest()


def decrypt(blob, password):
    if not blob.startswith(MAGIC) or len(blob) < len(MAGIC) + 32 + 32:
        raise TransferError("No es un fichero de configuración de Miolo.")
    head, ct, tag = blob[:len(MAGIC) + 32], blob[len(MAGIC) + 32:-32], blob[-32:]
    salt, nonce = head[len(MAGIC):len(MAGIC) + 16], head[len(MAGIC) + 16:]
    k_enc, k_mac = _keys(password or "", salt)
    if not hmac.compare_digest(tag, hmac.new(k_mac, head + ct, hashlib.sha256).digest()):
        raise TransferError("Contraseña incorrecta o fichero dañado.")
    d = zlib.decompressobj()
    plain = d.decompress(_xor(ct, _stream(k_enc, nonce, len(ct))), MAX_PLAIN)
    if d.unconsumed_tail:
        raise TransferError("El fichero es demasiado grande.")
    try:
        obj = json.loads(plain)
    except ValueError:
        raise TransferError("El fichero está dañado.")
    if not isinstance(obj, dict) or obj.get("format") != FORMAT:
        raise TransferError("No es un fichero de configuración de Miolo.")
    if obj.get("version", 0) > VERSION:
        raise TransferError("El fichero es de una versión más nueva de Miolo: actualiza Miolo para importarlo.")
    return obj


def newer(a, b):
    """¿a es más reciente que b? (por fecha de modificación o, si no hay, de creación)."""
    def t(x):
        return max(x.get("updated") or 0, x.get("created") or 0)
    return t(a) > t(b)
