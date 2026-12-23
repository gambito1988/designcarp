"""Configuración común de pytest.

DESIGNCARP_DATOS se fija ANTES de importar cualquier módulo de la app: db.DATOS y planos.CARPETA
se calculan al importarse, así que ninguna prueba de este proceso puede escribir en la carpeta
real del taller (base, planos/, copias/).
"""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["DESIGNCARP_DATOS"] = tempfile.mkdtemp(prefix="designcarp-pruebas-")

import pytest  # noqa: E402

import db  # noqa: E402

H = {"base_url": "http://127.0.0.1:5001"}


class Cliente:
    """Atajos sobre el test_client de Flask con el host que exige app.solo_local()."""

    def __init__(self, app):
        self.app, self.c = app, app.test_client()

    def post(self, ruta, cuerpo=None, ok=200):
        r = self.c.post("/api/" + ruta, json=cuerpo or {}, **H)
        assert r.status_code == ok, (ruta, r.status_code, r.get_json())
        return r.get_json()

    def get(self, ruta, ok=200):
        r = self.c.get("/api/" + ruta, **H)
        assert r.status_code == ok, (ruta, r.status_code, r.get_json())
        return r.get_json()

    def delete(self, ruta, ok=200):
        r = self.c.delete("/api/" + ruta, json={}, **H)
        assert r.status_code == ok, (ruta, r.status_code, r.get_json())
        return r.get_json()

    def sql(self, consulta, *args):
        with self.app.app_context():
            return db.filas(consulta, *args)


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    """App con una base nueva y vacía para cada prueba."""
    monkeypatch.setattr(db, "RUTA", tmp_path / "designcarp.db")
    db.iniciar()
    from app import app
    return Cliente(app)


FALSO = Path(__file__).resolve().parent / "fixtures" / "tesseract_falso.py"


@pytest.fixture
def sin_ocr(monkeypatch):
    """Como en una PC sin Tesseract."""
    from muebleia import ocr
    monkeypatch.setattr(ocr, "buscar_tesseract", lambda: None)


@pytest.fixture
def ocr_falso(monkeypatch):
    """Tesseract simulado (tests/fixtures/tesseract_falso.py) que devuelve las palabras indicadas."""
    import incremental
    from muebleia import ocr

    def configurar(palabras):
        monkeypatch.setenv("TESSERACT_FALSO_PALABRAS", json.dumps(palabras))
        motor = ocr.MotorTesseract([sys.executable, str(FALSO)])
        monkeypatch.setattr(incremental.ocr, "motor", lambda preferencia="auto": motor)
        return motor
    return configurar
