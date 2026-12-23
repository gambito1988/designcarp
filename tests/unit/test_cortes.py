"""Fase 9: optimizador de cortes (§17) — métricas, sobrantes, veta por pieza y controles del plan —, documento
de orden (§18) y su PDF y Excel."""
import copy
import io
import random

import pdfplumber
import pytest
from openpyxl import load_workbook

import cortes
import exportar
from muebleia.exports import orden, pdf
from tests.unit.test_recetas import MATERIALES, TODAS, armar

PLACA = (2750, 1830)


def pieza(l, a, nombre="p", **extra):
    return {"nombre": nombre, "mueble": "m", "l": l, "a": a, **extra}


def al_azar(rnd, n):
    return [pieza(rnd.randint(40, 2700), rnd.randint(40, 1800), f"p{i}") for i in range(n)]


@pytest.mark.parametrize("veta", [False, True])
def test_ningun_plan_al_azar_se_sale_de_la_placa_ni_se_superpone(veta):
    rnd = random.Random(7 + veta)
    for _ in range(60):
        piezas = al_azar(rnd, rnd.randint(1, 35))
        kerf, margen = rnd.choice([0, 3.2, 4]), rnd.choice([0, 10, 15])
        placas, fuera = cortes.optimizar(copy.deepcopy(piezas), *PLACA, kerf, margen, veta)
        assert cortes.validar(placas, fuera, piezas, *PLACA, kerf, margen, veta) == []
        if veta:
            assert not any(p["girada"] for pl in placas for p in pl["piezas"])


def test_la_validacion_detecta_superposicion_salida_de_placa_y_piezas_perdidas():
    piezas = [pieza(1000, 500, "A"), pieza(1000, 500, "B")]
    placas, fuera = cortes.optimizar(copy.deepcopy(piezas), *PLACA, 4, 10)
    assert cortes.validar(placas, fuera, piezas, *PLACA, 4, 10) == []
    roto = copy.deepcopy(placas)
    a, b = roto[0]["piezas"]
    b["x"], b["y"] = a["x"] + 500, a["y"]
    assert "se superponen" in " ".join(cortes.validar(roto, fuera, piezas, *PLACA, 4, 10))
    roto = copy.deepcopy(placas)
    roto[0]["piezas"][0]["x"] = PLACA[0] - roto[0]["piezas"][0]["w"]  # pasa el margen derecho
    assert "fuera de la placa" in " ".join(cortes.validar(roto, fuera, piezas, *PLACA, 4, 10))
    assert "eran 3" in " ".join(cortes.validar(placas, fuera, piezas + [pieza(10, 10)], *PLACA, 4, 10))
    pegadas = copy.deepcopy(placas)  # tocarse sin dejar el corte de sierra también es un error
    a, b = pegadas[0]["piezas"]
    b["x"], b["y"] = a["x"] + a["w"] + 2, a["y"]
    assert "sierra" in " ".join(cortes.validar(pegadas, fuera, piezas, *PLACA, 4, 10))


def test_pieza_con_veta_restringida_respeta_la_orientacion():
    # §21: el optimizador respeta la orientación. 1700 × 600 solo entraría girada en una placa de 1830 de largo.
    piezas = [pieza(600, 1700, "veta", gira=False), pieza(600, 1700, "libre", gira=True)]
    placas, fuera = cortes.optimizar(copy.deepcopy(piezas), 1830, 2750, 4, 0)
    assert [p["nombre"] for p in fuera] == []
    ubicadas = {p["nombre"]: p for pl in placas for p in pl["piezas"]}
    assert ubicadas["veta"]["girada"] is False and (ubicadas["veta"]["w"], ubicadas["veta"]["h"]) == (600, 1700)
    # la que no se puede girar y no entra derecha queda afuera; la que se puede girar entra
    placas, fuera = cortes.optimizar([pieza(2000, 500, "veta", gira=False), pieza(2000, 500, "libre")], 1830, 2750, 4, 0)
    assert [p["nombre"] for p in fuera] == ["veta"]
    assert placas[0]["piezas"][0]["girada"] is True
    girada = copy.deepcopy(placas)
    girada[0]["piezas"][0]["gira"] = False
    assert "no se puede girar" in " ".join(cortes.validar(girada, [], [1], 1830, 2750, 4, 0))


def test_metricas_cortes_y_sobrantes():
    # dos piezas que llenan la placa justo con un corte de sierra entre ellas: un solo corte, nada sobra
    placas, _ = cortes.optimizar([pieza(1000, 500), pieza(1000, 500)], 2004, 500, 4, 0)
    m = cortes.metricas(placas, 2004, 500)
    assert m["placas"] == 1 and m["cortes"] == 1 and m["metros_corte"] == 0.5
    assert m["sobrantes"] == 0 and m["aprovechamiento"] == round(100 * 1e6 / (2004 * 500), 1)
    # una pieza chica en una placa grande: los retazos grandes son reutilizables y no tocan la pieza
    placas, _ = cortes.optimizar([pieza(1000, 600)], *PLACA, 4, 10, sobrante_min=100)
    [pl] = placas
    p = pl["piezas"][0]
    assert all(s["x"] >= p["x"] + p["w"] + 4 - 1e-6 or s["y"] >= p["y"] + p["h"] + 4 - 1e-6 for s in pl["sobrantes"])
    util = (PLACA[0] - 20) * (PLACA[1] - 20)
    usado = (p["w"] + 4) * (p["h"] + 4) + sum((s["w"] + 4) * (s["h"] + 4) for s in pl["sobrantes"])
    assert usado == pytest.approx(util + 4 * (PLACA[0] - 20) + 4 * (PLACA[1] - 20) + 16)  # cubre toda la placa útil
    m = cortes.metricas(placas, *PLACA)
    assert m["sobrantes"] == 2 and m["aprovechamiento"] + m["desperdicio"] + 100 * m["m2_sobrantes"] / m["m2_placas"] \
        == pytest.approx(100, abs=0.2)
    assert cortes.metricas(cortes.optimizar([pieza(1000, 600)], *PLACA, 4, 10, sobrante_min=1900)[0], *PLACA)[
        "sobrantes"] == 0


def test_parametros_validan_los_limites():
    assert cortes.parametros({}) == (4, 10, 100)
    assert cortes.parametros({"kerf": "3,2", "margen": "0", "sobrante": "250"}) == (3.2, 0, 250)
    for malo in ({"kerf": "21"}, {"margen": "101"}, {"sobrante": "2001"}, {"kerf": "abc"}):
        with pytest.raises(cortes.Error):
            cortes.parametros(malo)


def exportado(receta, estado="liberada"):
    return {"receta": receta, "estado": estado, "estado_spec": "RELEASED_FOR_PRODUCTION" if estado == "liberada"
            else "DRAFT", "revision": 3, "orden_de_fabricacion": estado == "liberada",
            "aprobacion": {"usuario": "local", "aprobado": "2026-12-23T11:00:00", "notas": ""} if estado == "liberada"
            else None, "hash": "a" * 64, "creado": "2026-12-23T10:00:00", "receta_version_id": 9}


def test_plan_desde_la_receta_usa_cada_unidad_una_vez_y_respeta_la_veta_del_snapshot():
    r = armar(TODAS)
    plan = cortes.de_receta(r, 4, 10)
    esperadas = sorted((p["codigo"], u) for p in r["piezas"] for u in range(1, p["cantidad"] + 1))
    ubicadas = sorted((p["codigo"], p["unidad"]) for g in plan["grupos"] for pl in g["placas"] for p in pl["piezas"])
    assert ubicadas == esperadas and plan["sin_plan"] == [] and all(not g["errores"] for g in plan["grupos"])
    con_veta = copy.deepcopy(MATERIALES)
    con_veta[1]["veta"] = 1
    r = armar(TODAS, materiales=con_veta)
    plan = cortes.de_receta(r, 4, 10)
    melamina = next(g for g in plan["grupos"] if g["material"]["id"] == 1)
    assert not any(p["girada"] for pl in melamina["placas"] for p in pl["piezas"])
    sin_material = cortes.de_receta(armar({}), 4, 10)
    assert sin_material["grupos"] == [] and len(sin_material["sin_plan"]) == len(armar({})["piezas"])


def test_documento_formatea_una_vez_y_la_huella_cambia_con_el_contenido():
    r = armar(TODAS)
    d = orden.documento(exportado(r), cortes.de_receta(r, 4, 10))
    assert d["formato"] == "muebleia-orden" and d["aviso"] == "" and len(d["huella"]) == 64
    for s in d["secciones"]:
        assert s["textos"] == [[orden.texto(v, c["tipo"]) for v, c in zip(f, s["columnas"])] for f in s["filas"]]
    piezas = next(s for s in d["secciones"] if s["clave"] == "piezas")
    assert [f[0] for f in piezas["filas"]] == [p["codigo"] for p in r["piezas"]]
    assert d == orden.documento(exportado(r), cortes.de_receta(r, 4, 10))  # determinista
    otro = orden.documento(exportado(r), cortes.de_receta(r, 3, 10))
    assert otro["huella"] != d["huella"]
    borrador = orden.documento(exportado(r, "borrador"), cortes.de_receta(r, 4, 10))
    assert borrador["aviso"].startswith("NO ES UNA ORDEN") and borrador["huella"] != d["huella"]
    assert orden.texto(2.008, "m") == "2,008" and orden.texto(72.0, "pct") == "72 %" and orden.texto(None, "mm") == "—"
    assert orden.nombre_archivo(d, "pdf") == "orden-M1-rev3-liberada.pdf"


def palabras_pdf(contenido):
    with pdfplumber.open(io.BytesIO(contenido)) as f:
        texto = "\n".join(p.extract_text() or "" for p in f.pages)
        return texto, len(f.pages)


def test_el_pdf_dice_lo_mismo_que_el_documento():
    r = armar(TODAS)
    d = orden.documento(exportado(r, "borrador"), cortes.de_receta(r, 4, 10))
    contenido = pdf.documento_pdf(d)
    assert contenido.startswith(b"%PDF-1.4") and contenido.rstrip().endswith(b"%%EOF")
    texto, paginas = palabras_pdf(contenido)
    assert d["huella"] in texto and texto.count(d["huella"][:16]) >= paginas  # cada página lleva la huella
    assert "NO ES UNA ORDEN DE FABRICACIÓN" in texto and "Revisión" in texto  # tildes en WinAnsi
    palabras = set(texto.split())
    for s in d["secciones"]:
        assert s["titulo"].split()[0] in palabras
        for fila in s["textos"]:
            for celda, c in zip(fila, s["columnas"]):
                if c["tipo"] != "texto" or celda.startswith("M1-"):  # números y códigos: palabra por palabra
                    assert set(celda.split()) <= palabras, (s["clave"], celda)
    for p in d["placas"]:
        assert f"placa {p['numero']} de {p['de']}" in texto


def test_el_excel_guarda_los_mismos_valores_que_el_documento():
    r = armar(TODAS)
    d = orden.documento(exportado(r), cortes.de_receta(r, 4, 10))
    wb = load_workbook(exportar.libro_orden(d))
    assert wb.sheetnames == ["Orden"] + [exportar.HOJAS_ORDEN[s["clave"]] for s in d["secciones"]]
    cabecera = {f[0].value: f[1].value for f in wb["Orden"].iter_rows()}
    assert cabecera["Huella del documento"] == d["huella"] and cabecera["Mueble"] == "M1 · Placard"
    for s in d["secciones"]:
        filas = [[c.value for c in f] for f in wb[exportar.HOJAS_ORDEN[s["clave"]]].iter_rows(min_row=2)]
        if not s["filas"]:
            continue
        assert len(filas) == len(s["filas"])
        for fila_excel, fila, textos in zip(filas, s["filas"], s["textos"]):
            for v, original, t, c in zip(fila_excel, fila, textos, s["columnas"]):
                if c["tipo"] in ("texto", "sino"):
                    assert v == (t if original is not None else None)
                else:
                    assert v == original and orden.texto(v, c["tipo"]) == t
