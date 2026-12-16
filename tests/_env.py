"""Entorno aislado para las pruebas: carpeta de claves vacía y temporal, para no leer ni tocar las reales.
Se importa antes que los módulos de Miolo (las rutas de las claves se fijan al importarlos)."""
import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="miolo-test-"))
atexit.register(shutil.rmtree, TMP, ignore_errors=True)
os.environ["MIOLO_KEY_DIR"] = str(TMP / "keys")
(TMP / "keys").mkdir()
os.environ["MODELS_DIR"] = str(TMP / "models")  # nunca la carpeta de modelos real (al arrancar, Miolo la ordena)
for k in [k for k in os.environ if k.endswith("_KEY_FILE") or k.startswith("TELEGRAM_")]:
    del os.environ[k]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
