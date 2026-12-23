"""Regresión: los scripts de prueba originales (raíz del repo) siguen pasando, cada uno en su
propio proceso, y ninguno escribe en la carpeta real del taller (base, planos/, copias/)."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]


def foto_carpeta_real():
    """Estado de lo que el taller no puede perder: nombres y fechas de modificación."""
    salida = {}
    for nombre in ("designcarp.db", "planos", "copias"):
        ruta = RAIZ / nombre
        if ruta.is_file():
            salida[nombre] = ruta.stat().st_mtime_ns
        elif ruta.is_dir():
            salida[nombre] = sorted((p.name, p.stat().st_mtime_ns) for p in ruta.iterdir())
    return salida


@pytest.mark.parametrize("script", ["test_calculo.py", "test_recetas.py", "test_incremental.py"])
def test_script_legado(script):
    antes = foto_carpeta_real()
    entorno = {k: v for k, v in os.environ.items() if k != "DESIGNCARP_DATOS"}
    r = subprocess.run([sys.executable, script], cwd=RAIZ, capture_output=True, timeout=600, env=entorno,
                       encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-4000:]
    assert foto_carpeta_real() == antes, "el script tocó la carpeta real del taller"
