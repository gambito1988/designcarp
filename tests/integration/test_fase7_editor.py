"""Fase 7: editor 2D (§12). Criterio de cierre: una corrección recalcula y conserva de dónde salió el dato.
Casos: vista previa sin escribir; corregir crea una revisión con la procedencia; lo que deja de cerrar bloquea;
revisión campo por campo; retirar vuelve al plano; un plano nuevo que contradice una corrección es conflicto."""
import base64
import copy
import json
import sqlite3

import pytest

import db
import incremental
import pdf_sintetico as S
from tests.integration.test_fase5_reglas import LECTURA


def preparar(cliente, monkeypatch, lectura):
    estado = {"lectura": lectura}
    monkeypatch.setattr(incremental.geometria, "leer",
                        lambda archivo, pagina, *a: copy.deepcopy(estado["lectura"]) if pagina == 1 else None)
    pid = cliente.post("incremental/proyectos", {"nombre": "Obra"})["id"]
    pdf = base64.b64encode(S.construir([S.hoja(S.frente(100, 450, ancho="1040 mm", rotulo="VISTA INTERIOR"))])).decode()
    d = cliente.post(f"incremental/proyectos/{pid}/documentos", {"nombre": "p.pdf", "contenido": pdf})
    cliente.post(f"incremental/documentos/{d['id']}/procesar")
    [i] = cliente.get(f"incremental/proyectos/{pid}/instancias")
    return pid, i["id"], estado


@pytest.fixture
def mueble(cliente, sin_ocr, monkeypatch):
    pid, iid, estado = preparar(cliente, monkeypatch, LECTURA)
    cliente.post(f"incremental/instancias/{iid}/confirmar")
    return pid, iid, estado


def campo(modelo, nombre):
    return next(c for c in modelo["campos"] if c["campo"] == nombre)


def ultima(cliente, pid, iid):
    i = next(x for x in cliente.get(f"incremental/proyectos/{pid}/instancias") if x["id"] == iid)
    return i["versiones"][0], i


def pieza(revision, nombre):
    return next(p for p in json.loads(revision["despiece_json"])["piezas"] if p["nombre"] == nombre)


def test_modelo_del_editor_con_procedencia_y_evidencias(cliente, mueble):
    pid, iid, _ = mueble
    m = cliente.get(f"incremental/instancias/{iid}/editor")
    ancho = campo(m, "modulos.0.ancho")
    assert ancho["valor"] == 1040 and ancho["fuente"] == "VECTOR_DERIVED" and not ancho["revisado"]
    assert ancho["exterior"] and campo(m, "modulos.0.estantes")["unidad"] == "unidades"
    [pg] = m["evidencias"]
    assert pg["imagen"].endswith("/imagen/1") and pg["documento"] == "p.pdf" and pg["vistas"]
    cota = next(c for c in pg["cotas"] if c["valor_mm"] == 1040)
    assert "modulos.0.ancho" in cota["campos"] and len(cota["caja"]) == 4
    codigos = [p["codigo"] for p in m["piezas"]]
    puertas = [e for e in m["esquema"]["frente"]["elementos"] if e["tipo"] == "puerta"]
    assert len(puertas) == 2 and all(e["codigos"][0] in codigos for e in puertas)
    assert puertas[0]["codigos"] != puertas[1]["codigos"]
    assert [c["componente"] for c in m["arbol"][0]["componentes"]][:2] == ["Caja", "Fondo"]


def test_vista_previa_no_escribe_y_muestra_lo_afectado(cliente, mueble):
    pid, iid, _ = mueble
    antes = cliente.sql("SELECT COUNT(*) AS n FROM recetas_versiones")[0]["n"]
    r = cliente.post(f"incremental/instancias/{iid}/correcciones/vista-previa", {"cambios": {"modulos.0.ancho": "1000"}})
    assert r["campos"] == [{"campo": "modulos.0.ancho", "texto": "Cuerpo 1 · Ancho", "plano": 1040, "antes": 1040,
                            "despues": 1000}]
    assert any(c["que"] == "Cuerpo 1 · Techo y piso" for c in r["cambios"])
    assert any("las puertas suman 1040" in b["texto"] for b in r["nuevos_bloqueos"])
    assert r["esquema"]["frente"]["ancho"] == 1000
    assert cliente.sql("SELECT COUNT(*) AS n FROM recetas_versiones")[0]["n"] == antes
    assert cliente.sql("SELECT COUNT(*) AS n FROM correcciones")[0]["n"] == 0
    assert "número" in cliente.post(f"incremental/instancias/{iid}/correcciones/vista-previa",
                                    {"cambios": {"modulos.0.ancho": "mucho"}}, ok=400)["error"]
    assert "No cambió" in cliente.post(f"incremental/instancias/{iid}/correcciones/vista-previa",
                                       {"cambios": {"modulos.0.ancho": "1040"}}, ok=400)["error"]
    assert "no tiene" in cliente.post(f"incremental/instancias/{iid}/correcciones/vista-previa",
                                      {"cambios": {"modulos.3.ancho": "10"}}, ok=400)["error"]


def test_corregir_crea_revision_y_conserva_la_procedencia(cliente, mueble):
    pid, iid, _ = mueble
    v1, _ = ultima(cliente, pid, iid)
    assert "motivo" in cliente.post(f"incremental/instancias/{iid}/correcciones",
                                    {"cambios": {"modulos.0.ancho": "1000"}}, ok=400)["error"]
    r = cliente.post(f"incremental/instancias/{iid}/correcciones",
                     {"cambios": {"modulos.0.ancho": "1000"}, "motivo": "medido en obra"})
    assert r["version"] == v1["version"] + 1 and any(b["clave"] == "coherencia" for b in r["bloqueos"])
    v2, _ = ultima(cliente, pid, iid)
    assert pieza(v2, "Techo y piso")["largo"] == pieza(v1, "Techo y piso")["largo"] - 40
    assert "corrección manual: Cuerpo 1 · Ancho 1040 → 1000 (medido en obra)" == v2["motivo"]
    [c] = cliente.sql("SELECT * FROM correcciones")
    assert (c["valor_plano"], c["valor_anterior"], c["valor_nuevo"], c["tipo"]) == (1040, 1040, 1000, "correccion")
    assert c["receta_version_id"] == v2["id"] and c["usuario"] and c["motivo"] == "medido en obra"
    receta = json.loads(v2["receta_json"])
    d = receta["dimensiones"][0]
    assert d["campos"]["ancho"] == {"valor": 1000, "fuente": "MANUAL", "revisado": True, "valor_plano": 1040,
                                    "correccion": c["id"]}
    assert d["fuente"] == "MANUAL" and receta["correcciones"][0]["valor_plano"] == 1040
    assert all(p["evidencia"]["correcciones"] == [c["id"]] for p in receta["piezas"])
    assert json.loads(v1["despiece_json"])["lectura"]["modulos"][0]["ancho"] == 1040  # la revisión 1 intacta
    ev = cliente.get(f"incremental/proyectos/{pid}/eventos")[0]
    assert ev["tipo"] == "correccion_aplicada" and ev["antes"] == {"modulos.0.ancho": 1040}
    assert ev["despues"]["plano"] == {"modulos.0.ancho": 1040}
    # se corrigen las puertas: el módulo vuelve a cerrar
    r = cliente.post(f"incremental/instancias/{iid}/correcciones",
                     {"cambios": {"modulos.0.puertas.0.ancho": "500", "modulos.0.puertas.1.ancho": "500"},
                      "motivo": "puertas a medida"})
    assert not [b for b in r["bloqueos"] if b["clave"] == "coherencia"]
    v3, _ = ultima(cliente, pid, iid)
    assert [p["ancho"] for p in json.loads(v3["despiece_json"])["piezas"] if p["nombre"] == "Puerta"] == [497, 497]  # 500 − luz de 3


def test_correcciones_no_se_modifican_ni_borran(cliente, mueble):
    pid, iid, _ = mueble
    cliente.post(f"incremental/instancias/{iid}/correcciones", {"cambios": {"modulos.0.estantes": "3"}, "motivo": "x"})
    con = sqlite3.connect(db.RUTA)
    try:
        for sql in ("UPDATE correcciones SET valor_nuevo=9", "DELETE FROM correcciones",
                    "UPDATE correcciones SET receta_version_id=NULL"):
            with pytest.raises(sqlite3.DatabaseError):
                con.execute(sql)
    finally:
        con.close()


def test_revision_campo_por_campo_cumple_los_campos_criticos(cliente, mueble):
    pid, iid, _ = mueble
    r = cliente.post(f"incremental/instancias/{iid}/confirmar-campos",
                     {"campos": ["modulos.0.ancho", "modulos.0.alto", "profundidad"]})
    v, _ = ultima(cliente, pid, iid)
    assert r["version"] == v["version"] and "revisado contra el plano" in v["motivo"]
    d = json.loads(v["receta_json"])["dimensiones"][0]
    assert d["revisado"] and d["fuente"] == "VECTOR_DERIVED"
    problemas = cliente.post(f"incremental/recetas/{v['id']}/validar", {})["problemas"]
    assert "campos críticos" not in [p["origen"] for p in problemas]
    assert "ya estaban revisados" in cliente.post(f"incremental/instancias/{iid}/confirmar-campos",
                                                  {"campos": ["profundidad"]}, ok=400)["error"]
    assert campo(cliente.get(f"incremental/instancias/{iid}/editor"), "profundidad")["revisado"]


def test_retirar_vuelve_al_plano_sin_perder_el_historial(cliente, mueble):
    pid, iid, _ = mueble
    cliente.post(f"incremental/instancias/{iid}/correcciones", {"cambios": {"profundidad": "550"}, "motivo": "obra"})
    v, _ = ultima(cliente, pid, iid)
    assert pieza(v, "Lateral")["ancho"] < 577
    cliente.post(f"incremental/instancias/{iid}/correcciones/retirar", {"campo": "profundidad", "motivo": "era 600"})
    v, _ = ultima(cliente, pid, iid)
    assert pieza(v, "Lateral")["ancho"] == 577
    m = cliente.get(f"incremental/instancias/{iid}/editor")
    assert campo(m, "profundidad")["fuente"] == "VECTOR_DERIVED"
    assert [h["tipo"] for h in m["historial"]] == ["correccion", "retiro"]
    assert "no tiene una corrección" in cliente.post(f"incremental/instancias/{iid}/correcciones/retirar",
                                                     {"campo": "profundidad", "motivo": "x"}, ok=400)["error"]


def test_plano_nuevo_que_contradice_una_correccion_es_conflicto(cliente, mueble):
    pid, iid, estado = mueble
    cliente.post(f"incremental/instancias/{iid}/correcciones", {"cambios": {"modulos.0.alto": "1950"}, "motivo": "obra"})
    nueva = copy.deepcopy(LECTURA)
    nueva["modulos"][0]["alto"] = 2100
    estado["lectura"] = nueva
    cliente.post(f"incremental/instancias/{iid}/confirmar")  # vuelve a leer el plano
    _, i = ultima(cliente, pid, iid)
    [c] = [x for x in i["validacion"] if x["clave"] == "correccion"]
    assert c["nivel"] == "BLOCKER" and "decía 2000" in c["texto"] and "dice 2100" in c["texto"]
    cliente.post(f"incremental/instancias/{iid}/correcciones", {"cambios": {"modulos.0.alto": "2050"}, "motivo": "otra"})
    _, i = ultima(cliente, pid, iid)
    assert not [x for x in i["validacion"] if x["clave"] == "correccion"]


def test_profundidad_que_el_plano_no_indica_se_carga_en_el_editor(cliente, sin_ocr, monkeypatch):
    sin_prof = {**copy.deepcopy(LECTURA), "profundidad": None}
    pid, iid, _ = preparar(cliente, monkeypatch, sin_prof)
    assert "profundidad" in cliente.post(f"incremental/instancias/{iid}/confirmar", ok=400)["error"]
    m = cliente.get(f"incremental/instancias/{iid}/editor")
    assert m["revision"] is None and campo(m, "profundidad")["valor"] is None
    r = cliente.post(f"incremental/instancias/{iid}/correcciones", {"cambios": {"profundidad": "450"},
                                                                    "motivo": "medido en obra"})
    assert r["version"] == 1
    v, i = ultima(cliente, pid, iid)
    assert i["estado"] == "confirmada" and json.loads(v["despiece_json"])["profundidad"] == 450
    assert json.loads(v["receta_json"])["dimensiones"][0]["campos"]["profundidad"]["valor_plano"] is None


def test_arbol_del_proyecto(cliente, mueble):
    pid, iid, _ = mueble
    amb = cliente.post(f"incremental/proyectos/{pid}/ambientes", {"nombre": "Dormitorio"})["id"]
    arbol = cliente.get(f"incremental/proyectos/{pid}/arbol")
    assert [g["ambiente"] for g in arbol] == ["Dormitorio", "Sin ambiente"]
    cliente.post(f"incremental/instancias/{iid}/ambiente", {"ambiente_id": amb})
    [g] = cliente.get(f"incremental/proyectos/{pid}/arbol")
    [m] = g["muebles"]
    assert m["id"] == iid and m["codigo"] == "M1" and m["estado_receta"] == "borrador"
    caja = m["modulos"][0]["componentes"][0]
    assert caja["componente"] == "Caja" and caja["piezas"][0]["codigo"] == "M1-C1-01"


def test_modelo_3d_en_el_editor_y_en_la_vista_previa(cliente, mueble):
    """Fase 8: el 3D sale de la misma receta que el despiece y coincide con el 2D, también en la vista previa."""
    pid, iid, _ = mueble
    m = cliente.get(f"incremental/instancias/{iid}/editor")
    m3 = m["modelo3d"]
    assert m3["coherencia"] == [] and len(m3["solidos"]) == sum(p["cantidad"] for p in m["piezas"])
    assert m3["medidas"] == {"ancho": 1040, "alto": 2000, "profundidad": 600}
    r = cliente.post(f"incremental/instancias/{iid}/correcciones/vista-previa",
                     {"cambios": {"modulos.0.ancho": "1000", "modulos.0.puertas.0.ancho": "500",
                                  "modulos.0.puertas.1.ancho": "500"}})
    assert r["modelo3d"]["medidas"]["ancho"] == 1000 and r["modelo3d"]["coherencia"] == []
