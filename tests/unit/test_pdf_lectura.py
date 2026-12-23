"""Fase 2, piezas sueltas: transformación de coordenadas, medidas, cotas/escalas/unidades,
clasificación de páginas y adaptador de OCR."""
import io
import json
import sys
from pathlib import Path

import pypdfium2 as pdfium
import pytest

import pdf_sintetico as S
from muebleia import ocr
from muebleia.domain import medida as M
from muebleia.pdf import clasificar, cotas
from muebleia.pdf.texto import TextoConCajas, de_palabras, extraer_digital
from muebleia.pdf.transformacion import Transformacion

FALSO = Path(__file__).resolve().parents[1] / "fixtures" / "tesseract_falso.py"


def texto(s, confianza=None):
    """Una letra cada 5 pt, todas en la misma línea."""
    return TextoConCajas(s, [(i * 5.0, 0.0, i * 5.0 + 4, 8.0) for i in range(len(s))],
                         confianzas=[confianza] * len(s) if confianza is not None else None)


def resumen(lista):
    return [(c["texto"], c["valor_mm"], c["unidad"], c["unidad_origen"], c["subtipo"]) for c in lista]


# --- transformación ---

@pytest.mark.parametrize("rotacion", [0, 90, 180, 270])
def test_transformacion_coincide_con_pdfium(rotacion):
    doc = pdfium.PdfDocument.new()
    pg = doc.new_page(600, 400)
    pg.set_rotation(rotacion)
    pg.set_cropbox(50, 30, 550, 380)
    b = io.BytesIO()
    doc.save(b)
    pg = pdfium.PdfDocument(b.getvalue())[0]
    escala = 1.7
    mapa = pg.render(scale=escala)
    conv, t = mapa.get_posconv(pg), Transformacion.de_pagina(pg)
    assert [round(v * escala) for v in t.tamano_visible] == [mapa.width, mapa.height]
    for x, y in ((50, 30), (550, 380), (123, 321), (400, 77)):
        esperado, calculado = conv.to_bitmap(x, y), t.pt_a_px(x, y, escala)
        assert abs(esperado[0] - calculado[0]) <= 1.5 and abs(esperado[1] - calculado[1]) <= 1.5
        vuelta = t.px_a_pt(*calculado, escala)
        assert vuelta == pytest.approx((x, y))
    assert Transformacion.de_dict(json.loads(json.dumps(t.a_dict()))) == t


def test_caja_en_porcentaje_de_la_pagina_visible():
    t = Transformacion((0, 0, 600, 400), 0)
    assert t.caja_pt_a_porcentaje((60, 360, 120, 400)) == [10.0, 0.0, 10.0, 10.0]  # arriba a la izquierda
    t90 = Transformacion((0, 0, 600, 400), 90)  # la hoja se ve de 400 x 600
    assert t90.caja_pt_a_porcentaje((0, 0, 60, 40)) == [0.0, 0.0, 10.0, 10.0]


# --- medidas ---

@pytest.mark.parametrize("valor,unidad,mm", [
    ("600", "mm", 600.0), ("1.200", "mm", 1200.0), ("12,5", "mm", 12.5), ("60", "cm", 600.0),
    ("60,5", "cm", 605.0), ("2,40", "m", 2400.0), ("2.40", "metros", 2400.0), ("0,333", "m", 333.0),
    ("0", "mm", None), ("200", "m", None), ("abc", "mm", None), ("10", "pulgadas", None)])
def test_conversion_a_mm(valor, unidad, mm):
    assert M.a_mm(valor, unidad) == mm


def test_medida_valida_lo_que_guarda():
    m = M.nueva("cota", 600.0, "600", "mm", M.UNIDAD_EXPLICITA, M.EXPLICIT, 140)
    assert m["confianza"] == 100 and m["estado_revision"] == "pendiente"
    with pytest.raises(ValueError):
        M.nueva("cota", 1.0, "1", "mm", M.UNIDAD_EXPLICITA, "ADIVINADO", 50)
    with pytest.raises(ValueError):
        M.nueva("cota", 1.0, "1", "pulgadas", M.UNIDAD_EXPLICITA, M.EXPLICIT, 50)


# --- cotas, escalas, unidades ---

def test_cotas_con_unidad_y_por_convencion():
    t = texto("Ancho 600 mm, alto 2,40 m y 60cm; 12 m2; 30.09.2026; +2,80; 0,52; ESC 1:50; 1.200 mm")
    assert resumen(cotas.detectar(t)) == [
        ("600 mm", 600.0, "mm", "explicita", "cota"), ("2,40 m", 2400.0, "m", "explicita", "cota"),
        ("60cm", 600.0, "cm", "explicita", "cota"), ("+2,80", 2800.0, "m", "convencion", "nivel"),
        ("0,52", 520.0, "m", "convencion", "cota"), ("1.200 mm", 1200.0, "mm", "explicita", "cota")]


def test_enteros_sin_unidad_solo_con_unidad_declarada():
    assert cotas.detectar(texto("600 120 lamina 12")) == []  # sin declaración: no se adivina
    con_cm = cotas.detectar(texto("COTAS EN CM 60 120 2,40 1:50 1/2 3-4"), "cm")
    assert resumen(con_cm) == [("60", 600.0, "cm", "rotulo", "cota"), ("120", 1200.0, "cm", "rotulo", "cota"),
                               ("2,40", None, None, "rotulo", "ambigua")]
    assert [c["confianza"] for c in con_cm] == [60, 60, 30]
    en_m = cotas.detectar(texto("2,40"), "m")
    assert resumen(en_m) == [("2,40", 2400.0, "m", "rotulo", "cota")]


def test_escalas_y_unidades_declaradas():
    t = texto("ESCALA 1:50 - esc. 1/20 - Medidas expresadas en milímetros")
    assert [(e["denominador"], e["texto"]) for e in cotas.escalas(t)] == [(50, "ESCALA 1:50"), (20, "esc. 1/20")]
    assert list(cotas.unidades_declaradas([t])) == ["mm"]
    assert sorted(cotas.unidades_declaradas([texto("cotas en cm"), texto("cotas en mm")])) == ["cm", "mm"]


def test_cota_de_ocr_hereda_la_confianza_del_ocr():
    t = de_palabras([{"texto": "600", "caja_pt": (0, 0, 20, 8), "confianza": 55, "linea": 1},
                     {"texto": "mm", "caja_pt": (22, 0, 35, 8), "confianza": 95, "linea": 1}])
    assert t.texto == "600 mm"
    (c,) = cotas.detectar(t)
    assert c["valor_mm"] == 600.0 and c["confianza"] == 55 and c["caja_pt"] == (0, 0, 35, 8)  # la mínima


# --- clasificación ---

@pytest.mark.parametrize("pagina,tipo", [
    ({"textos": [("600 mm", 50, 700)], "rectangulos": S.dibujo()}, "vectorial"),
    ({"textos": [("Plano de detalle de cocina", 50, 700)], "imagenes": [(500, 780, 60, 40)]}, "vectorial"),  # logo
    ({"imagenes": [(0, 0, 595, 842)]}, "escaneada"),
    ({"imagenes": [(0, 0, 595, 421)], "textos": [("Notas del plano de obra", 50, 700)]}, "mixta"),
    ({}, "vacia")])
def test_clasificacion_de_paginas(pagina, tipo):
    pg = pdfium.PdfDocument(S.construir([pagina]))[0]
    assert clasificar.clasificar(clasificar.metricas(pg, extraer_digital(pg))) == tipo


def test_texto_digital_con_coordenadas_pdf():
    pg = pdfium.PdfDocument(S.construir([{"textos": [("600 mm", 100, 500)]}]))[0]
    t = extraer_digital(pg)
    assert t.texto.strip() == "600 mm"
    caja = t.caja_de(0, len(t.texto))
    assert 99 <= caja[0] <= 102 and 498 <= caja[1] <= 502 and caja[2] > caja[0] and caja[3] > caja[1]


# --- OCR ---

def falso(monkeypatch, palabras=(), falla=False):
    monkeypatch.setenv("TESSERACT_FALSO_PALABRAS", json.dumps(list(palabras)))
    if falla:
        monkeypatch.setenv("TESSERACT_FALSO_FALLA", "1")
    return ocr.MotorTesseract([sys.executable, str(FALSO)])


def test_tesseract_version_idiomas_y_palabras(monkeypatch):
    from PIL import Image
    m = falso(monkeypatch, [{"texto": "600", "x0": 0.1, "y0": 0.2, "x1": 0.2, "y1": 0.25, "conf": 91.4, "linea": 1},
                            {"texto": "mm", "x0": 0.21, "y0": 0.2, "x1": 0.26, "y1": 0.25, "conf": 88, "linea": 1}])
    assert m.disponible and m.version == "tesseract 5.9.9-falso" and m.idiomas == ("spa", "eng")
    palabras = m.reconocer(Image.new("RGB", (1000, 800), "white"))
    assert [(p["texto"], p["caja_px"], p["confianza"]) for p in palabras] == [
        ("600", (100, 160, 200, 200), 91), ("mm", (210, 160, 260, 200), 88)]
    assert m.estado()["disponible"] is True


def test_tesseract_que_falla_informa_el_error(monkeypatch):
    from PIL import Image
    m = falso(monkeypatch, falla=True)
    with pytest.raises(ocr.ErrorOCR, match="falla simulada"):
        m.reconocer(Image.new("RGB", (10, 10)))


def test_tesseract_inexistente_o_desactivado(monkeypatch):
    m = ocr.MotorTesseract([str(Path("no") / "existe" / "tesseract.exe")])
    assert not m.disponible and "No se pudo ejecutar" in m.motivo
    assert ocr.motor("ninguno").disponible is False
    monkeypatch.setattr(ocr, "buscar_tesseract", lambda: None)
    nulo = ocr.motor("auto")
    assert not nulo.disponible and "winget install" in nulo.motivo and nulo.reconocer(None) == []


def test_leer_tsv_ignora_filas_que_no_son_palabras():
    tsv = ("level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
           "4\t1\t1\t1\t1\t0\t0\t0\t10\t10\t-1\t\n5\t1\t1\t1\t1\t1\t5\t6\t7\t8\t96.5\tALACENA\n"
           "5\t1\t1\t1\t1\t2\t5\t6\t7\t8\t50\t \nroto\n")
    assert ocr.leer_tsv(tsv) == [{"texto": "ALACENA", "caja_px": (5, 6, 12, 14), "confianza": 96,
                                  "linea": ("1", "1", "1", "1")}]
