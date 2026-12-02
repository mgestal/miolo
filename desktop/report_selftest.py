"""Muestra el resultado del autotest de Miolo (Windows y Mac) en el registro y como anotaciones de GitHub (visibles sin
permisos de administrador en la página de la compilación)."""
import json
import os
import sys
from pathlib import Path


def ann(level, title, text):
    text = str(text)[-3500:].replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    print(f"::{level} title={title}::{text}")


out, code = Path(sys.argv[1]), sys.argv[2]
base = (Path.home() / "Library/Application Support/Miolo") if sys.platform == "darwin" \
    else Path(os.environ.get("LOCALAPPDATA", ".")) / "Miolo"
if out.exists():
    res = json.loads(out.read_text(encoding="utf-8"))
    print(json.dumps(res, ensure_ascii=False, indent=1))
    lines = [f"{'OK ' if s['ok'] else 'FALLO'} {s['step']}: {json.dumps(s['info'], ensure_ascii=False)[:300]}"
             for s in res.get("steps", [])]
    ann("notice" if res.get("ok") else "error", "Autotest " + ("correcto" if res.get("ok") else "fallido"),
        "\n".join(lines) + (f"\nERROR: {res.get('error')}" if res.get("error") else ""))
else:
    ann("error", "Autotest", f"No se generó {out} (código {code})")
for name in ("miolo.log", "data/llama-server.log"):
    f = base / name
    if f.exists():
        tail = "\n".join(f.read_text(encoding="utf-8", errors="replace").splitlines()[-40:])
        print(f"--- {name} ---\n{tail}")
        if code != "0":
            ann("warning", name, tail)
