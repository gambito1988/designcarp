"""Fase 9: orden de fabricación y plan de corte desde el snapshot (§17, §18, §21).
Criterio de cierre: pantalla, Excel, PDF y JSON coinciden (misma huella y mismos valores)."""
import io
import json

import pdfplumber
from openpyxl import load_workbook

import db
import exportar
from tests.conftest import H
from tests.integration.test_fase6_recetas import completo, mueble, revisiones  # noqa: F401 (fixture)


def archivo(cliente, ruta, ok=200):
    r = cliente.c.get("/api/" + ruta, **H)
    assert r.status_code == ok, (ruta, r.status_code, r.get_json(silent=True))
    return r


def liberada(cliente, pid, iid):
    completo(cliente, pid, iid)
    v = revisiones(cliente, pid, iid)[0]
    cliente.post(f"incremental/recetas/{v['id']}/validar", {"medidas_revisadas": True})
    cliente.post(f"incremental/recetas/{v['id']}/liberar", {"notas": "ok taller"})
    return v["id"]


def test_pantalla_excel_pdf_y_json_coinciden(cliente, mueble):
    pid, iid = mueble
    rid = liberada(cliente, pid, iid)
    q = "kerf=3,2&margen=10&sobrante=150"
    pantalla = cliente.get(f"incremental/recetas/{rid}/orden?{q}")
    assert pantalla["orden_de_fabricacion"] and pantalla["aviso"] == ""
    assert pantalla["parametros"] == {"kerf": 3.2, "margen": 10, "sobrante_min": 150}
    plan = next(s for s in pantalla["secciones"] if s["clave"] == "plan")
    avisos = next(s for s in pantalla["secciones"] if s["clave"] == "advertencias")["filas"]
    assert plan["filas"] and not [a for a in avisos if a[1] == "plan de corte"]  # todo entra y pasa los controles

    j = archivo(cliente, f"incremental/recetas/{rid}/orden.json?{q}")
    assert j.mimetype == "application/json" and "orden-" in j.headers["Content-Disposition"]
    salida = json.loads(j.data)
    assert salida["orden"] == pantalla and salida["receta"]["piezas"]  # el JSON trae la receta y el mismo documento
    assert salida["hash"] == pantalla["hash_receta"] and salida["orden_de_fabricacion"]

    x = archivo(cliente, f"incremental/recetas/{rid}/orden.xlsx?{q}")
    wb = load_workbook(io.BytesIO(x.data))
    cabecera = {f[0].value: f[1].value for f in wb["Orden"].iter_rows()}
    assert cabecera["Huella del documento"] == pantalla["huella"] and cabecera["Estado"].startswith("Liberada")
    for s in pantalla["secciones"]:
        filas = [[c.value for c in f] for f in wb[exportar.HOJAS_ORDEN[s["clave"]]].iter_rows(min_row=2)]
        if s["filas"]:
            assert [[v if c["tipo"] not in ("texto", "sino") or v is None else t for v, t, c in
                     zip(f, ts, s["columnas"])] for f, ts in zip(s["filas"], s["textos"])] == filas

    p = archivo(cliente, f"incremental/recetas/{rid}/orden.pdf?{q}")
    assert p.mimetype == "application/pdf" and p.data.startswith(b"%PDF")
    with pdfplumber.open(io.BytesIO(p.data)) as f:
        texto = "\n".join(pg.extract_text() or "" for pg in f.pages)
    assert pantalla["huella"] in texto and "NO ES UNA ORDEN" not in texto
    palabras = set(texto.split())
    piezas = next(s for s in pantalla["secciones"] if s["clave"] == "piezas")
    for fila in piezas["textos"]:
        assert {fila[0], fila[3], fila[4], fila[5]} <= palabras  # código, cantidad, largo y ancho


def test_sale_del_snapshot_aunque_cambie_el_catalogo(cliente, mueble):
    pid, iid = mueble
    rid = liberada(cliente, pid, iid)
    antes = cliente.get(f"incremental/recetas/{rid}/orden")
    with cliente.app.app_context():
        db.db().execute("UPDATE materiales SET largo=2440, ancho=1220")
        db.db().commit()
    despues = cliente.get(f"incremental/recetas/{rid}/orden")
    assert despues["huella"] == antes["huella"]
    assert any("2750 × 1830" in f for s in despues["secciones"] if s["clave"] == "materiales" for t in s["textos"]
               for f in t)


def test_no_liberada_lo_dice_en_las_cuatro_salidas(cliente, mueble):
    pid, iid = mueble
    [v] = revisiones(cliente, pid, iid)
    pantalla = cliente.get(f"incremental/recetas/{v['id']}/orden")
    assert pantalla["aviso"].startswith("NO ES UNA ORDEN") and not pantalla["orden_de_fabricacion"]
    # sin placas elegidas no se inventa ningún plan: cada pieza queda como bloqueo del plan de corte
    assert pantalla["placas"] == []
    avisos = next(s for s in pantalla["secciones"] if s["clave"] == "advertencias")["filas"]
    assert sum(1 for a in avisos if a[1] == "plan de corte") == len(
        next(s for s in pantalla["secciones"] if s["clave"] == "piezas")["filas"])
    wb = load_workbook(io.BytesIO(archivo(cliente, f"incremental/recetas/{v['id']}/orden.xlsx").data))
    assert wb["Orden"]["B2"].value.startswith("NO ES UNA ORDEN")
    with pdfplumber.open(io.BytesIO(archivo(cliente, f"incremental/recetas/{v['id']}/orden.pdf").data)) as f:
        assert "NO ES UNA ORDEN DE FABRICACIÓN" in f.pages[0].extract_text()
    assert json.loads(archivo(cliente, f"incremental/recetas/{v['id']}/orden.json").data)["orden"]["aviso"]


def test_parametros_y_formato_invalidos(cliente, mueble):
    pid, iid = mueble
    [v] = revisiones(cliente, pid, iid)
    assert "sierra" in cliente.get(f"incremental/recetas/{v['id']}/orden?kerf=99", ok=400)["error"]
    assert "Formato" in archivo(cliente, f"incremental/recetas/{v['id']}/orden.doc", ok=400).get_json()["error"]


def test_plano_de_cortes_del_presupuesto_trae_metricas_y_controles(cliente, mueble):
    pid, iid = mueble
    completo(cliente, pid, iid)
    v = revisiones(cliente, pid, iid)[0]
    cli = cliente.post("clientes", {"nombre": "Ana"})["id"]
    pres = cliente.post("presupuestos", {"cliente_id": cli, "descripcion": "Placard"})["id"]
    receta = cliente.get(f"incremental/recetas/{v['id']}")["receta"]
    varios = cliente.post("materiales", {"nombre": "Varios", "unidad": "unidad", "precio": "10"})["id"]
    cliente.post(f"incremental/recetas/{v['id']}/presupuestar", {"presupuesto_id": pres, "horas": "0", "materiales": {
        h["rol"]: varios for h in receta["herrajes"] if not h["material"]}})
    r = cliente.get(f"presupuestos/{pres}/cortes?sobrante=200")
    assert r["sobrante_min"] == 200 and r["grupos"]
    for g in r["grupos"]:
        assert g["errores"] == [] and g["metricas"]["placas"] == len(g["placas"]) and g["estrategia"]
        assert all(s["reutilizable"] == (min(s["w"], s["h"]) >= 200) for p in g["placas"] for s in p["sobrantes"])
    wb = load_workbook(io.BytesIO(archivo(cliente, f"presupuestos/{pres}/excel").data))
    assert wb.sheetnames[-1] == "Placas" and wb["Placas"].max_row == len(r["grupos"]) + 1
