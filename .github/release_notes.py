"""Texto de una release: las novedades de la versión (CHANGELOG.md) y debajo cómo instalarla (release_notes.md).

Uso: python .github/release_notes.py VERSIÓN LLAMA_TAG SALIDA
Termina con error si CHANGELOG.md no tiene una sección «## VERSIÓN» con contenido, para no publicar una
release sin novedades.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def section(changelog, version):
    """Texto de la sección «## VERSIÓN …» hasta la siguiente «## ». «2.0.1» no coincide con «2.0.10» ni «2.0.1-beta.1»."""
    m = re.search(rf"^## {re.escape(version)}(?=[ \t(]|$)[^\n]*\n(.*?)(?=^## |\Z)", changelog, re.M | re.S)
    return m.group(1).strip() if m else ""


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    version, llama_tag, out = sys.argv[1:]
    body = section((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), version)
    if not body:
        sys.exit(f"CHANGELOG.md no tiene novedades para la versión {version}: añade una sección «## {version}».")
    install = (ROOT / ".github" / "release_notes.md").read_text(encoding="utf-8")
    install = install.replace("VERSION", version).replace("LLAMA_TAG", llama_tag).strip()
    Path(out).write_text(f"## Novedades\n\n{body}\n\n## Descarga e instalación\n\n{install}\n", encoding="utf-8")
    print(f"Novedades de {version}: {len(body.splitlines())} líneas")


if __name__ == "__main__":
    main()
