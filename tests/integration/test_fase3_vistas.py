"""Fase 3 de punta a punta: las vistas de cada hoja quedan separadas y clasificadas, y las vistas del mismo
mueble quedan agrupadas, a revisar (criterio de cierre de la fase). Nunca se asocian solas: una persona
confirma o rechaza, y queda en el historial."""
import base64
import sqlite3

import pytest

import incremental
import pdf_sintetico as S
from pdf_sintetico import caja_fraccion

LECTURA_GEOMETRIA = {"modulos": [{"nombre": "Cuerpo 1", "ancho": 1200, "alto": 2000, "interior": 1160, "espesor": 18,
                                  "estantes": 1, "barrales": 0, "divisiones": 0, "cajones": [], "bandejas": 0,
                                  "puertas": [], "avisos": []}],
                     "zocalo": 0, "profundidad": None, "ancho_total": 1200, "avisos": [], "marcas": []}


def subir(cliente, paginas, nombre="plano.pdf", pid=None, **extra):
    pid = pid or cliente.post("incremental/proyectos", {"nombre": "Obra"})["id"]
    contenido = base64.b64encode(S.construir(paginas)).decode()
    d = cliente.post(f"incremental/proyectos/{pid}/documentos", {"nombre": nombre, "contenido": contenido, **extra})
    r = cliente.post(f"incremental/documentos/{d['id']}/procesar")
    assert r["errores"] == []
    return pid, d, r


def lectura(cliente, documento_id):
    return cliente.get(f"incremental/documentos/{documento_id}/lectura")


def por_tipo(l, pagina=None):
    return {v["tipo"]: v for v in l["vistas"] if pagina in (None, v["pagina"])}


def asociacion(l, a, b):
    ids = sorted((a["id"], b["id"]))
    return next(x for x in l["asociaciones"] if [x["vista_a_id"], x["vista_b_id"]] == ids)


def test_vistas_del_mismo_mueble_quedan_agrupadas_a_revisar(cliente, sin_ocr):
    _, d, r = subir(cliente, [S.tres_vistas()])
    assert r["resumen"]["vistas"] == 3 and r["resumen"]["asociaciones"] == 3
    l = lectura(cliente, d["id"])
    v = por_tipo(l)
    assert {(x["tipo"], x["codigo"], x["limites"], x["estado_revision"]) for x in l["vistas"]} == {
        ("frente", "M1", "dibujo", "pendiente"), ("planta", "M1", "dibujo", "pendiente"),
        ("lateral", "M1", "dibujo", "pendiente")}
    assert v["frente"]["escala_denominador"] == 20 and v["frente"]["escala_origen"] == "rotulo"
    assert all(x["cotas"] == 2 for x in l["vistas"])
    # las tres asociaciones, con sus evidencias, pendientes; y un solo grupo con las tres vistas
    assert all(a["estado_revision"] == "pendiente" and a["a_favor"] for a in l["asociaciones"])
    assert asociacion(l, v["frente"], v["planta"])["puntaje"] == 100
    assert l["grupos"] == [sorted(x["id"] for x in l["vistas"])]
    # cada cota apunta a su vista
    sin_vista = cliente.sql("""SELECT o.id FROM observaciones o JOIN paginas p ON p.id=o.pagina_id
                               WHERE p.documento_id=? AND o.tipo='dimension' AND o.vista_id IS NULL""", d["id"])
    assert sin_vista == []
    # reprocesar no duplica vistas ni asociaciones
    cliente.post(f"incremental/documentos/{d['id']}/procesar")
    assert len(cliente.sql("SELECT id FROM vistas")) == 3
    assert len(cliente.sql("SELECT id FROM asociaciones_vistas")) == 3


def test_vistas_de_otra_hoja_se_asocian_por_codigo(cliente, sin_ocr):
    _, d, _ = subir(cliente, [S.hoja(S.frente(100, 450)), S.hoja(S.planta(100, 450))])
    l = lectura(cliente, d["id"])
    f, p = por_tipo(l)["frente"], por_tipo(l)["planta"]
    assert (f["pagina"], p["pagina"]) == (1, 2)
    a = asociacion(l, f, p)
    assert a["puntaje"] == 85 and not any("proyección" in t for t in a["a_favor"])


def test_dos_muebles_distintos_no_se_asocian(cliente, sin_ocr):
    hoja = S.hoja(S.frente(60, 450, "M1"), S.frente(330, 450, "M2", ancho="900 mm"))
    _, d, r = subir(cliente, [hoja])
    l = lectura(cliente, d["id"])
    assert sorted(x["codigo"] for x in l["vistas"]) == ["M1", "M2"]
    assert l["asociaciones"] == [] and l["grupos"] == [] and r["resumen"]["asociaciones"] == 0


def test_escaneado_con_ocr_da_vistas_sin_limites_que_se_asocian_por_codigo(cliente, ocr_falso):
    ocr_falso([{"texto": t, "conf": 90, "linea": n, **caja_fraccion(x, y, x + 60, y + 14)}
               for t, n, x, y in [("VISTA", 1, 100, 700), ("FRONTAL", 1, 165, 700), ("M1", 1, 230, 700),
                                  ("PLANTA", 2, 100, 400), ("M1", 2, 165, 400)]])
    _, d, _ = subir(cliente, [{"imagenes": [(50, 300, 450, 500)]}])
    l = lectura(cliente, d["id"])
    v = por_tipo(l)
    assert {(x["tipo"], x["codigo"], x["limites"]) for x in l["vistas"]} == {
        ("frente", "M1", "rotulo"), ("planta", "M1", "rotulo")}
    assert asociacion(l, v["frente"], v["planta"])["puntaje"] == 60


def test_corregir_y_confirmar_una_vista(cliente, sin_ocr):
    pid, d, _ = subir(cliente, [S.hoja(S.frente(100, 450), S.planta(100, 250, codigo="M2"))])
    l = lectura(cliente, d["id"])
    f, p = por_tipo(l)["frente"], por_tipo(l)["planta"]
    assert l["asociaciones"] == []  # códigos distintos: no se propone
    # el código de la planta estaba mal escrito en el plano: se corrige y ahora sí se propone la asociación
    r = cliente.post(f"incremental/vistas/{p['id']}/revision", {"codigo": "m1"})
    assert r == {"id": p["id"], "tipo": "planta", "codigo": "M1", "estado_revision": "corregida"}
    l = lectura(cliente, d["id"])
    assert por_tipo(l)["planta"]["codigo_detectado"] == "M2"  # lo leído no cambia
    assert asociacion(l, f, p)["estado_revision"] == "pendiente"
    # confirmar lo leído del frente
    assert cliente.post(f"incremental/vistas/{f['id']}/revision")["estado_revision"] == "confirmada"
    eventos = cliente.get(f"incremental/proyectos/{pid}/eventos")
    tipos = [e["tipo"] for e in eventos]
    assert "vista_corregida" in tipos and "vista_confirmada" in tipos
    corregida = next(e for e in eventos if e["tipo"] == "vista_corregida")
    assert corregida["antes"]["codigo"] == "M2" and corregida["despues"]["codigo"] == "M1"
    # un tipo inexistente se rechaza; lo leído de la vista no se puede pisar ni desde SQL
    cliente.post(f"incremental/vistas/{f['id']}/revision", {"tipo": "isometrica"}, ok=400)
    with pytest.raises(sqlite3.DatabaseError, match="no se modifica"):
        with cliente.app.app_context():
            from db import db
            db().execute("UPDATE vistas SET tipo_detectado='planta' WHERE id=?", (f["id"],))
    # al corregir el tipo y que deje de alcanzar el puntaje, la propuesta queda obsoleta (no se borra)
    cliente.post(f"incremental/vistas/{p['id']}/revision", {"codigo": "M9"})
    assert lectura(cliente, d["id"])["asociaciones"] == []
    assert cliente.sql("SELECT estado_revision FROM asociaciones_vistas")[0]["estado_revision"] == "obsoleta"


def test_confirmar_asociacion_suma_la_vista_al_mueble(cliente, sin_ocr, monkeypatch):
    monkeypatch.setattr(incremental.geometria, "leer", lambda *a, **k: LECTURA_GEOMETRIA)
    hoja = S.hoja(S.frente(100, 450, rotulo="VISTA INTERIOR"), S.planta(100, 250))
    pid, d, _ = subir(cliente, [hoja])
    l = lectura(cliente, d["id"])
    i, p = por_tipo(l)["interior"], por_tipo(l)["planta"]
    [mueble] = cliente.get(f"incremental/proyectos/{pid}/instancias")
    # el cuerpo que leyó geometria.py sale de la vista interior; la planta asociada queda a revisar (Fase 4)
    assert [(x["id"], x["relacion"], x["estado_revision"]) for x in mueble["vistas"]] == [
        (i["id"], "origen", "pendiente"), (p["id"], "asociada", "pendiente")]
    a = asociacion(l, i, p)
    r = cliente.post(f"incremental/asociaciones/{a['id']}/resolver", {"decision": "confirmar"})
    assert r["vinculos_nuevos"] == 0  # ya estaba vinculada: se confirma el vínculo
    [mueble] = cliente.get(f"incremental/proyectos/{pid}/instancias")
    assert [(x["id"], x["relacion"], x["estado_revision"]) for x in mueble["vistas"]] == [
        (i["id"], "origen", "pendiente"), (p["id"], "asociada", "confirmada")]
    # la misma decisión dos veces es un error; cambiar de opinión, no
    cliente.post(f"incremental/asociaciones/{a['id']}/resolver", {"decision": "confirmar"}, ok=400)
    cliente.post(f"incremental/asociaciones/{a['id']}/resolver", {"decision": "rechazar", "motivo": "otro mueble"})
    [mueble] = cliente.get(f"incremental/proyectos/{pid}/instancias")
    assert [x["id"] for x in mueble["vistas"]] == [i["id"]]
    l = lectura(cliente, d["id"])
    assert l["grupos"] == [] and asociacion(l, i, p)["motivo"] == "otro mueble"
    tipos = [e["tipo"] for e in cliente.get(f"incremental/proyectos/{pid}/eventos")]
    assert "asociacion_confirmada" in tipos and "asociacion_rechazada" in tipos


def test_version_nueva_conserva_vistas_y_revisiones_de_las_hojas_iguales(cliente, sin_ocr):
    otra = S.hoja(S.frente(100, 450, "M2"))
    pid, d, _ = subir(cliente, [S.tres_vistas(), otra])
    l = lectura(cliente, d["id"])
    v = por_tipo(l, 1)
    rechazada = asociacion(l, v["planta"], v["lateral"])
    cliente.post(f"incremental/asociaciones/{rechazada['id']}/resolver", {"decision": "rechazar"})
    cliente.post(f"incremental/vistas/{v['frente']['id']}/revision")
    # la hoja 1 queda igual; la 2 cambia
    _, d2, r = subir(cliente, [S.tres_vistas(), S.hoja(S.frente(100, 450, "M3"))], "plano v2.pdf", pid=pid,
                     reemplaza_documento_id=d["id"])
    assert r["resumen"]["paginas_sin_cambios"] == 1 and r["resumen"]["paginas_modificadas"] == 1
    l2 = lectura(cliente, d2["id"])
    v2 = por_tipo(l2, 1)
    assert v2["frente"]["estado_revision"] == "confirmada" and v2["frente"]["id"] != v["frente"]["id"]
    assert asociacion(l2, v2["planta"], v2["lateral"])["estado_revision"] == "rechazada"
    assert asociacion(l2, v2["frente"], v2["planta"])["estado_revision"] == "pendiente"
    assert sorted(x["codigo"] for x in l2["vistas"]) == ["M1", "M1", "M1", "M3"]
    # la versión anterior no cambió
    assert asociacion(lectura(cliente, d["id"]), v["planta"], v["lateral"])["estado_revision"] == "rechazada"
