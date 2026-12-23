"""Fase 2 de punta a punta: un PDF vectorial y uno escaneado producen hallazgos trazables (criterio
de cierre de la fase), con y sin OCR, sin duplicar medidas al reprocesar ni al versionar."""
import base64
import json
import sqlite3
import sys
from pathlib import Path

import pytest

import db
import incremental
import pdf_sintetico as S
from muebleia import ocr

FALSO = Path(__file__).resolve().parents[1] / "fixtures" / "tesseract_falso.py"
H_PAGINA = 842

VECTORIAL = [
    {"textos": [("PLANO DE DETALLE - COCINA", 50, 800), ("ALACENA", 50, 770), ("Ancho 600 mm", 50, 740),
                ("2,40", 50, 710), ("+2,80", 200, 710), ("ESC 1:50", 400, 60), ("30.09.2026", 400, 40)],
     "rectangulos": S.dibujo()},
    {"textos": [("COTAS EN CM", 50, 800), ("60", 50, 770), ("2,40", 50, 740)], "rectangulos": S.dibujo()},
]


def b64(x):
    return base64.b64encode(x).decode()


def preparar(cliente, contenido, nombre="plano.pdf", **extra):
    pid = extra.pop("pid", None) or cliente.post("incremental/proyectos", {"nombre": "Obra"})["id"]
    d = cliente.post(f"incremental/proyectos/{pid}/documentos", {"nombre": nombre, "contenido": b64(contenido), **extra})
    return pid, d


def medidas(cliente, documento_id):
    return cliente.sql("""SELECT m.* , p.numero FROM medidas m JOIN observaciones o ON o.id=m.observacion_id
                          JOIN paginas p ON p.id=o.pagina_id WHERE p.documento_id=? ORDER BY p.numero, m.id""",
                       documento_id)


def caja_fraccion(x0, y0, x1, y1):
    """Caja en puntos PDF (página A4 sin rotar) -> fracciones de la imagen, como las pide el OCR falso."""
    return {"x0": x0 / 595, "x1": x1 / 595, "y0": (H_PAGINA - y1) / H_PAGINA, "y1": (H_PAGINA - y0) / H_PAGINA}


@pytest.fixture
def sin_ocr(monkeypatch):
    monkeypatch.setattr(ocr, "buscar_tesseract", lambda: None)


@pytest.fixture
def ocr_falso(monkeypatch):
    def configurar(palabras):
        monkeypatch.setenv("TESSERACT_FALSO_PALABRAS", json.dumps(palabras))
        motor = ocr.MotorTesseract([sys.executable, str(FALSO)])
        monkeypatch.setattr(incremental.ocr, "motor", lambda preferencia="auto": motor)
        return motor
    return configurar


def test_pdf_vectorial_produce_medidas_trazables(cliente, sin_ocr):
    pid, d = preparar(cliente, S.construir(VECTORIAL))
    r = cliente.post(f"incremental/documentos/{d['id']}/procesar")
    assert r["errores"] == [] and r["resumen"]["paginas_por_tipo"] == {"vectorial": 2}
    assert r["resumen"]["ocr"]["disponible"] is False and r["resumen"]["paginas_sin_ocr"] == 0  # no hacía falta

    ms = medidas(cliente, d["id"])
    assert [(m["numero"], m["nombre"], m["valor_mm"], m["valor_original"], m["unidad_original"], m["unidad_origen"],
             m["tipo_fuente"], m["estado_revision"]) for m in ms] == [
        (1, "cota", 600.0, "600", "mm", "explicita", "EXPLICIT", "pendiente"),
        (1, "cota", 2400.0, "2,40", "m", "convencion", "EXPLICIT", "pendiente"),
        (1, "nivel", 2800.0, "2,80", "m", "convencion", "EXPLICIT", "pendiente"),
        (2, "cota", 600.0, "60", "cm", "rotulo", "EXPLICIT", "pendiente"),
        (2, "ambigua", None, "2,40", None, "rotulo", "EXPLICIT", "pendiente")]
    # cada medida apunta a su evidencia, con la caja en puntos PDF y en % de página
    for m in ms:
        ev = cliente.sql("SELECT * FROM evidencias WHERE id=?", m["evidencia_id"])[0]
        x0, y0, x1, y1 = json.loads(ev["bbox_pdf"])
        assert 0 <= x0 < x1 <= 595 and 0 <= y0 < y1 <= 842
        assert all(0 <= v <= 100 for v in json.loads(ev["bounding_box"]))
    ancho = cliente.sql("SELECT e.bbox_pdf FROM evidencias e WHERE e.id=?", ms[0]["evidencia_id"])[0]
    assert json.loads(ancho["bbox_pdf"])[1] == pytest.approx(740, abs=3)  # donde se escribió "Ancho 600 mm"

    lectura = cliente.get(f"incremental/documentos/{d['id']}/lectura")
    p1, p2 = lectura["paginas"]
    assert p1["tipo_contenido"] == "vectorial" and p1["tamano_pt"] == [595, 842]
    assert [e["denominador"] for e in p1["escalas"]] == [50]
    assert p2["unidades"] == [{"unidad": "cm", "texto_original": "COTAS EN CM"}]
    assert lectura["documento"]["metadatos"]["version_pdf"] >= 14
    assert [m["texto_original"] for m in lectura["medidas"]] == ["600 mm", "2,40", "+2,80", "60", "2,40"]
    # el detector de muebles sigue leyendo el texto digital igual que antes
    assert cliente.sql("SELECT id FROM observaciones WHERE tipo='mueble_detectado' AND valor_json LIKE '%Alacena%'")


def test_reprocesar_y_versionar_no_duplica_medidas(cliente, sin_ocr):
    pid, d = preparar(cliente, S.construir(VECTORIAL))
    cliente.post(f"incremental/documentos/{d['id']}/procesar")
    antes = len(cliente.sql("SELECT id FROM medidas"))
    cliente.post(f"incremental/documentos/{d['id']}/procesar")
    assert len(cliente.sql("SELECT id FROM medidas")) == antes
    # versión nueva: la página 1 queda igual (hereda sus medidas) y la 2 cambia
    paginas_v2 = [VECTORIAL[0], {**VECTORIAL[1], "textos": [("COTAS EN CM", 50, 800), ("75", 50, 770)]}]
    _, d2 = preparar(cliente, S.construir(paginas_v2), "plano v2.pdf", pid=pid, reemplaza_documento_id=d["id"])
    r = cliente.post(f"incremental/documentos/{d2['id']}/procesar")
    assert r["resumen"]["paginas_sin_cambios"] == 1 and r["resumen"]["paginas_modificadas"] == 1
    v1, v2 = medidas(cliente, d["id"]), medidas(cliente, d2["id"])
    clave = lambda m: (m["numero"], m["nombre"], m["valor_mm"], m["unidad_original"], m["tipo_fuente"])
    assert [clave(m) for m in v2 if m["numero"] == 1] == [clave(m) for m in v1 if m["numero"] == 1]
    assert [clave(m) for m in v2 if m["numero"] == 2] == [(2, "cota", 750.0, "cm", "EXPLICIT")]
    # la página heredada conserva también su lectura (tipo, tamaño) y sus medidas apuntan a evidencias nuevas
    pagina1_v2 = cliente.sql("SELECT * FROM paginas WHERE documento_id=? AND numero=1", d2["id"])[0]
    assert pagina1_v2["tipo_contenido"] == "vectorial" and pagina1_v2["ancho_pt"] == 595
    for m in v2:
        assert cliente.sql("SELECT o.pagina_id FROM evidencias e JOIN observaciones o ON o.id=e.observacion_id "
                           "WHERE e.id=?", m["evidencia_id"])


def test_escaneado_sin_ocr_avisa_que_no_se_leyo(cliente, sin_ocr):
    pid, d = preparar(cliente, S.foto("JPEG"), "escaneo.jpg")
    r = cliente.post(f"incremental/documentos/{d['id']}/procesar")
    assert r["resumen"]["paginas_por_tipo"] == {"escaneada": 1} and r["resumen"]["paginas_sin_ocr"] == 1
    assert medidas(cliente, d["id"]) == []
    (pagina,) = cliente.get(f"incremental/documentos/{d['id']}/lectura")["paginas"]
    assert pagina["ocr"]["estado"] == "no_disponible"
    assert [a["tipo"] for a in pagina["avisos"]] == ["sin_ocr"] and "winget" in pagina["avisos"][0]["texto"]
    assert cliente.get(f"incremental/documentos/{d['id']}/lectura")["documento"]["metadatos"]["ancho_px"] == 400


def test_escaneado_con_ocr_produce_medidas_ocr(cliente, ocr_falso):
    ocr_falso([{"texto": "ALACENA", "conf": 93, "linea": 1, **caja_fraccion(100, 700, 200, 714)},
               {"texto": "600", "conf": 88, "linea": 2, **caja_fraccion(100, 600, 130, 614)},
               {"texto": "mm", "conf": 95, "linea": 2, **caja_fraccion(134, 600, 160, 614)},
               {"texto": "2,40", "conf": 41, "linea": 3, **caja_fraccion(100, 500, 140, 514)}])
    escaneo = S.construir([{"imagenes": [(0, 0, 595, 842)]}])
    pid, d = preparar(cliente, escaneo, "escaneo.pdf")
    r = cliente.post(f"incremental/documentos/{d['id']}/procesar")
    assert r["errores"] == [] and r["resumen"]["paginas_con_ocr"] == 1
    ms = medidas(cliente, d["id"])
    assert [(m["valor_mm"], m["unidad_original"], m["tipo_fuente"], m["confianza"]) for m in ms] == [
        (600.0, "mm", "OCR", 88), (2400.0, "m", "OCR", 41)]
    caja = json.loads(cliente.sql("SELECT bbox_pdf FROM evidencias WHERE id=?", ms[0]["evidencia_id"])[0]["bbox_pdf"])
    assert caja == pytest.approx([100, 600, 160, 614], abs=1.5)  # vuelve a puntos PDF desde los píxeles del OCR
    (pagina,) = cliente.get(f"incremental/documentos/{d['id']}/lectura")["paginas"]
    assert pagina["ocr"]["estado"] == "aplicado" and pagina["ocr"]["version"] == "tesseract 5.9.9-falso"
    assert [a["tipo"] for a in pagina["avisos"]] == ["ocr_confianza_baja"]
    assert "ALACENA" in cliente.sql("SELECT texto_ocr FROM paginas WHERE documento_id=?", d["id"])[0]["texto_ocr"]
    # el texto leído por OCR también alimenta al detector de muebles
    assert cliente.sql("SELECT id FROM observaciones WHERE tipo='mueble_detectado' AND valor_json LIKE '%Alacena%'")


def test_pagina_mixta_ocr_solo_en_la_imagen_y_sin_duplicar_texto_digital(cliente, ocr_falso):
    motor = ocr_falso([
        {"texto": "600 mm", "conf": 90, "linea": 1, **caja_fraccion(50, 298, 110, 312)},  # = texto digital
        {"texto": "1,20", "conf": 90, "linea": 2, **caja_fraccion(300, 100, 330, 112)},   # solo en la imagen
        {"texto": "3,00", "conf": 90, "linea": 3, **caja_fraccion(300, 700, 330, 712)}])  # fuera de la imagen
    mixta = S.construir([{"imagenes": [(0, 0, 595, 421)], "textos": [("600 mm", 50, 300), ("Notas de obra", 50, 780)]}])
    pid, d = preparar(cliente, mixta)
    r = cliente.post(f"incremental/documentos/{d['id']}/procesar")
    assert r["resumen"]["paginas_por_tipo"] == {"mixta": 1}
    ms = medidas(cliente, d["id"])
    assert sorted((m["valor_mm"], m["tipo_fuente"]) for m in ms) == [(600.0, "EXPLICIT"), (1200.0, "OCR")]
    (pagina,) = cliente.get(f"incremental/documentos/{d['id']}/lectura")["paginas"]
    assert pagina["ocr"]["palabras"] == 1 and pagina["ocr"]["descartadas"] == 2
    assert motor.disponible


def test_ocr_que_falla_no_frena_el_procesamiento(cliente, ocr_falso, monkeypatch):
    ocr_falso([])
    monkeypatch.setenv("TESSERACT_FALSO_FALLA", "1")
    pid, d = preparar(cliente, S.construir([{"imagenes": [(0, 0, 595, 842)]}]))
    r = cliente.post(f"incremental/documentos/{d['id']}/procesar")
    assert r["errores"] == [] and r["resumen"]["paginas_sin_ocr"] == 1
    (pagina,) = cliente.get(f"incremental/documentos/{d['id']}/lectura")["paginas"]
    assert pagina["ocr"]["estado"] == "error" and [a["tipo"] for a in pagina["avisos"]] == ["error_ocr"]


def test_dos_unidades_declaradas_es_un_conflicto(cliente, sin_ocr):
    pid, d = preparar(cliente, S.construir([{"textos": [("COTAS EN CM", 50, 800), ("medidas en mm", 50, 770),
                                                         ("600", 50, 740), ("1,20", 50, 710)],
                                             "rectangulos": S.dibujo()}]))
    cliente.post(f"incremental/documentos/{d['id']}/procesar")
    (pagina,) = cliente.get(f"incremental/documentos/{d['id']}/lectura")["paginas"]
    assert [(a["tipo"], a["nivel"]) for a in pagina["avisos"]] == [("conflicto_unidades", "BLOCKER")]
    # sin unidad aplicable: el entero no se toma; "1,20" queda en metros por convención
    assert [(m["valor_mm"], m["unidad_origen"]) for m in medidas(cliente, d["id"])] == [(1200.0, "convencion")]


def test_valores_de_una_medida_no_se_modifican(cliente, sin_ocr):
    pid, d = preparar(cliente, S.construir(VECTORIAL[:1]))
    cliente.post(f"incremental/documentos/{d['id']}/procesar")
    mid = medidas(cliente, d["id"])[0]["id"]
    con = sqlite3.connect(db.RUTA)
    try:
        with pytest.raises(sqlite3.IntegrityError, match="medida nueva"):
            con.execute("UPDATE medidas SET valor_mm=1 WHERE id=?", (mid,))
        with pytest.raises(sqlite3.IntegrityError):
            con.execute("UPDATE medidas SET tipo_fuente='USER_CONFIRMED' WHERE id=?", (mid,))
        with pytest.raises(sqlite3.IntegrityError):
            con.execute("UPDATE medidas SET estado_revision='inventado' WHERE id=?", (mid,))
        con.execute("UPDATE medidas SET estado_revision='confirmada' WHERE id=?", (mid,))  # esto sí
        con.rollback()
    finally:
        con.close()


def test_estado_del_ocr(cliente, sin_ocr):
    estado = cliente.get("incremental/ocr")
    assert estado["disponible"] is False and "Tesseract no está instalado" in estado["motivo"]
