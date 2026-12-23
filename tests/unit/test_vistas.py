"""Fase 3: vistas de una hoja (límites, tipo, rótulo, código, escala, cotas) y asociación entre vistas.
Con PDFs sintéticos (tests/pdf_sintetico.py); ningún plano real."""
import pypdfium2 as pdfium
import pypdfium2.raw as raw
import pytest

import pdf_sintetico as S
from muebleia.ocr import MotorNulo
from muebleia.pdf import objetos
from muebleia.pdf.pagina import analizar_pagina
from muebleia.pdf.texto import TextoConCajas
from muebleia.pdf.transformacion import Transformacion
from muebleia.recognition import asociar, vistas

A4 = Transformacion((0, 0, 595, 842), 0)


def leer(*paginas):
    doc = pdfium.PdfDocument(S.construir(list(paginas)))
    return [analizar_pagina(doc[i], MotorNulo()) for i in range(len(doc))]


def texto(s, x=50, y=100, paso=7):
    """Un renglón con una caja por letra (los espacios también ocupan lugar)."""
    return TextoConCajas(s, [(x + i * paso, y, x + i * paso + 6, y + 10) for i in range(len(s))])


def por_tipo(analisis):
    return {v["tipo"]: v for v in analisis["vistas"]}


@pytest.mark.parametrize("renglon, tipo, codigo, referencia, escala", [
    ("VISTA FRONTAL M1 ESC 1:20", "frente", "M1", None, 20),
    ("PLANTA - MUEBLE 2", "planta", "MUEBLE 2", None, None),
    ("Vista lateral izquierda", "lateral", None, None, None),
    ("VISTA INTERIOR AL-03", "interior", "AL3", None, None),
    ("ELEVACIÓN P-01", "frente", "P1", None, None),
    ("CORTE A-A", "seccion", None, "A-A", None),
    ("DETALLE 3", "detalle", None, "3", None),
    ("LISTA DE CORTE", "planilla", None, None, None),
    ("VISTA ISOMÉTRICA", "otra", None, None, None),
])
def test_rotulos_de_vista(renglon, tipo, codigo, referencia, escala):
    [r] = vistas.rotulos([texto(renglon)], A4)
    assert (r["tipo"], r["codigo"], r["referencia"], r["escala"]) == (tipo, codigo, referencia, escala)
    assert r["rotulo"] == renglon and r["tipo_fuente"] == "EXPLICIT"


@pytest.mark.parametrize("renglon", ["frente de cajón", "lateral izquierdo", "PLANO DE DETALLE - COCINA",
                                     "estante regulable 600 mm"])
def test_nombres_de_piezas_y_titulos_no_son_rotulos(renglon):
    assert vistas.rotulos([texto(renglon)], A4) == []


def test_dos_rotulos_en_el_mismo_renglon():
    renglon = "VISTA FRONTAL M1" + " " * 30 + "VISTA LATERAL M2"
    hallados = vistas.rotulos([texto(renglon)], A4)
    assert [(r["tipo"], r["codigo"], r["rotulo"]) for r in hallados] == [
        ("frente", "M1", "VISTA FRONTAL M1"), ("lateral", "M2", "VISTA LATERAL M2")]


def test_agrupar_trazos_por_cercania():
    cerca = [(0, 0, 10, 10), (20, 0, 30, 10)]          # 10 pt de separación: mismo dibujo
    lejos = [(0, 0, 10, 10), (50, 0, 60, 10)]          # 40 pt: dos dibujos
    adentro = [(0, 0, 100, 100), (40, 40, 45, 45)]     # uno dentro de otro: uno solo
    assert vistas.agrupar(cerca) == [((0, 0, 30, 10), 2)]
    assert len(vistas.agrupar(lejos)) == 2
    assert vistas.agrupar(adentro) == [((0, 0, 100, 100), 2)]


def test_tres_vistas_de_un_mueble():
    [a] = leer(S.tres_vistas())
    v = por_tipo(a)
    assert set(v) == {"frente", "planta", "lateral"} and a["avisos"] == []
    assert all(x["codigo"] == "M1" and x["limites"] == "dibujo" for x in v.values())
    # "PLANTA" solo puede ser la planta de un ambiente: menos confianza que "VISTA FRONTAL"
    assert {k: x["confianza"] for k, x in v.items()} == {"frente": 90, "planta": 75, "lateral": 90}
    # el marco de la hoja no es una vista ni junta todo en un solo dibujo
    assert all(x["caja"][2] < 50 and x["caja"][3] < 50 for x in v.values())
    # la escala del rótulo es solo de su vista
    assert v["frente"]["escala"] == {"denominador": 20, "origen": "rotulo"}
    assert v["planta"]["escala"] is None and v["lateral"]["escala"] is None
    # cada cota quedó en su vista, y las dimensiones según el tipo de vista
    cotas = lambda x: sorted(a["cotas"][i]["texto"] for i in x["cotas"])  # noqa: E731
    assert cotas(v["frente"]) == ["1200 mm", "2000 mm"] and cotas(v["planta"]) == ["1200 mm", "600 mm"]
    assert cotas(v["lateral"]) == ["2000 mm", "600 mm"]
    mm = lambda x: {k: d["mm"] for k, d in x["dimensiones"].items()}  # noqa: E731
    assert mm(v["frente"]) == {"ancho": 1200, "alto": 2000}
    assert mm(v["planta"]) == {"ancho": 1200, "prof": 600}
    assert mm(v["lateral"]) == {"prof": 600, "alto": 2000}
    assert all(c["vista"] is not None for c in a["cotas"])


def test_hoja_girada_ubica_la_vista_en_la_hoja_como_se_ve():
    [derecha] = leer(S.tres_vistas())
    [girada] = leer({**S.tres_vistas(), "rotacion": 90})
    f, g = por_tipo(derecha)["frente"], por_tipo(girada)["frente"]
    assert g["codigo"] == "M1" and sorted(g["cotas"]) == sorted(f["cotas"])
    x, y, w, h = f["caja"]
    # girada 90°: lo que estaba abajo queda a la izquierda, y ancho y alto se intercambian
    assert g["caja"] == pytest.approx([100 - (y + h), x, h, w], abs=0.01)


def test_dibujo_sin_rotulo():
    con_cotas = S.hoja(S.frente(100, 450, rotulo="", codigo=""))
    chico = S.hoja({"rectangulos": [(400, 100, 20, 20), (405, 105, 10, 10)]})
    [a, b] = leer(con_cotas, chico)
    assert [(v["tipo"], v["confianza"], len(v["cotas"])) for v in a["vistas"]] == [("desconocida", 30, 2)]
    assert b["vistas"] == []  # un recuadro chico sin cotas (un logo, una leyenda) no es una vista


def test_rotulo_sin_dibujo():
    solo_texto = S.hoja({"textos": [("VISTA FRONTAL M1", 100, 400)]}, marco=False)
    con_imagen = {**solo_texto, "imagenes": [(80, 420, 300, 300)]}
    [a, b] = leer(solo_texto, con_imagen)
    assert a["vistas"] == [] and [x["tipo"] for x in a["avisos"]] == ["rotulo_sin_dibujo"]
    # con una imagen (el dibujo puede estar escaneado) el rótulo sí da una vista, sin límites conocidos
    [v] = b["vistas"]
    assert (v["tipo"], v["codigo"], v["limites"], v["confianza"]) == ("frente", "M1", "rotulo", 40)
    assert "vista_sin_limites" in [x["tipo"] for x in b["avisos"]]


def test_dos_rotulos_sobre_un_mismo_dibujo():
    juntas = S.hoja(S.frente(100, 450, rotulo="VISTA FRONTAL", codigo="M1"),
                    {"rectangulos": [(282, 450, 120, 200)], "textos": [("VISTA LATERAL M1", 290, 425)]})
    [a] = leer(juntas)
    assert sorted((v["tipo"], v["compartida"], v["confianza"]) for v in a["vistas"]) == [
        ("frente", True, 50), ("lateral", True, 50)]
    assert [x["tipo"] for x in a["avisos"]] == ["vistas_superpuestas"]


def test_escala_de_la_hoja():
    una = S.hoja(S.frente(100, 450, extra=""), {"textos": [("ESC 1:25", 450, 40)]})
    dos = S.hoja(S.frente(100, 450, extra=""), {"textos": [("ESC 1:25", 450, 40), ("ESC 1:50", 450, 60)]})
    [a, b] = leer(una, dos)
    assert a["vistas"][0]["escala"] == {"denominador": 25, "origen": "hoja"}
    assert b["vistas"][0]["escala"] is None  # dos escalas sueltas: ninguna vale para toda la hoja


def test_objetos_dentro_de_forms_en_coordenadas_de_pagina():
    origen = pdfium.PdfDocument.new()
    p = origen.new_page(200, 200)
    o = raw.FPDFPageObj_CreateNewRect(10, 10, 20, 30)
    raw.FPDFPath_SetDrawMode(o, 0, True)
    raw.FPDFPage_InsertObject(p.raw, o)
    p.gen_content()
    medio = pdfium.PdfDocument.new()
    m = medio.new_page(300, 300)
    f = origen.page_as_xobject(0, medio).as_pageobject()
    f.set_matrix(pdfium.PdfMatrix().translate(5, 7))
    m.insert_obj(f)
    m.gen_content()
    destino = pdfium.PdfDocument.new()
    q = destino.new_page(595, 842)
    f2 = medio.page_as_xobject(0, destino).as_pageobject()
    f2.set_matrix(pdfium.PdfMatrix().scale(2, 2).translate(100, 300))
    q.insert_obj(f2)
    q.gen_content()
    # el rectángulo (con su borde) está dentro de dos forms: trasladado y después escalado y trasladado
    assert objetos.recorrer(q) == [(raw.FPDF_PAGEOBJ_PATH, pytest.approx((128.0, 332.0, 172.0, 396.0)))]


def vista(tipo, codigo=None, pagina=1, caja=None, **dimensiones):
    return {"tipo": tipo, "codigo": codigo, "pagina": pagina, "caja_dibujo": caja, "tamano_hoja": [595, 842],
            "dimensiones": {k: {"mm": v, "texto": f"{v} mm"} for k, v in dimensiones.items()}}


def test_asociacion_por_codigo_dimensiones_y_proyeccion():
    f = vista("frente", "M1", caja=(100, 180, 280, 390), ancho=1200, alto=2000)
    p = vista("planta", "M1", caja=(100, 470, 280, 600), ancho=1200, prof=600)
    r = asociar.evaluar(f, p)
    assert r["puntaje"] == 100 and r["en_contra"] == []
    assert any("código" in t for t in r["a_favor"]) and any("ancho 1200 mm" in t for t in r["a_favor"])
    assert any("proyección" in t for t in r["a_favor"])
    # en otra hoja no hay proyección, pero el código y el ancho alcanzan
    assert asociar.evaluar(f, {**p, "pagina": 2})["puntaje"] == 85


def test_asociacion_con_evidencias_en_contra():
    r = asociar.evaluar(vista("frente", "M1", ancho=1200), vista("planta", "M2", ancho=900))
    assert r["puntaje"] == 0 and len(r["en_contra"]) == 2  # códigos y ancho distintos
    r = asociar.evaluar(vista("frente", ancho=600, alto=720), vista("frente", ancho=600, alto=720))
    assert r["puntaje"] == 30 and "mismo tipo" in r["en_contra"][0]  # dos frentes iguales: a revisar, no se propone
    assert r["puntaje"] < asociar.UMBRAL
    # el alto solo no alcanza para decir que un frente y un lateral son del mismo mueble
    assert asociar.evaluar(vista("frente", alto=720), vista("lateral", alto=720))["puntaje"] < asociar.UMBRAL
    assert asociar.evaluar(vista("planilla", "M1"), vista("frente", "M1")) is None


def test_grupos_de_vistas():
    asociaciones = [(1, 2, "pendiente"), (2, 3, "confirmada"), (4, 5, "rechazada"), (5, 6, "obsoleta")]
    assert asociar.grupos([1, 2, 3, 4, 5, 6], asociaciones) == [[1, 2, 3]]
