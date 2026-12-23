"""Fase 6: receta completa, revisiones, validación, aprobación y presupuesto (§9, §11, §16, §18, §21).
Casos de §21: no se libera con BLOCKER; aprobar deja registro; una liberada no se modifica; una revisión
nueva reemplaza a la liberada; presupuestar una revisión la vincula; presupuesto aprobado bloqueado."""
import base64
import json
import sqlite3

import pytest

import db
import incremental
import migraciones
import pdf_sintetico as S
from tests.integration.test_fase5_reglas import LECTURA, FICHA_BISAGRA  # noqa: F401 (mismo mueble)


@pytest.fixture
def mueble(cliente, sin_ocr, monkeypatch):
    monkeypatch.setattr(incremental.geometria, "leer", lambda archivo, pagina, *a: LECTURA if pagina == 1 else None)
    pid = cliente.post("incremental/proyectos", {"nombre": "Obra"})["id"]
    pdf = base64.b64encode(S.construir([S.hoja(S.frente(100, 450, ancho="1040 mm", rotulo="VISTA INTERIOR"))])).decode()
    d = cliente.post(f"incremental/proyectos/{pid}/documentos", {"nombre": "p.pdf", "contenido": pdf})
    cliente.post(f"incremental/documentos/{d['id']}/procesar")
    [i] = cliente.get(f"incremental/proyectos/{pid}/instancias")
    cliente.post(f"incremental/instancias/{i['id']}/confirmar")
    return pid, i["id"]


def revisiones(cliente, pid, iid):
    i = next(x for x in cliente.get(f"incremental/proyectos/{pid}/instancias") if x["id"] == iid)
    return i["versiones"]  # la más nueva primero


def completo(cliente, pid, iid):
    """Carga todo lo que la receta necesita: placas, canto, bisagra y corredera verificadas, reglas confirmadas."""
    m = {}
    for nombre, cat, extra in (("Melamina 18", "placa", {"espesor": "18", "largo": "2750", "ancho": "1830"}),
                               ("Fibro 3", "placa", {"espesor": "3", "largo": "2750", "ancho": "1830"}),
                               ("Canto 0,45", "canto", {}), ("Bisagra B-110", "", {}), ("Corredera 500", "", {})):
        m[nombre] = cliente.post("materiales", {"nombre": nombre, "unidad": "placa" if cat == "placa" else "unidad",
                                                "precio": "1000", "categoria": cat, **extra})["id"]
    b = cliente.post("catalogo/herrajes", {"tipo": "bisagra", "fabricante": "Marca", "modelo": "B-110",
                                           "parametros": FICHA_BISAGRA, "verificado": "1",
                                           "material_id": m["Bisagra B-110"]})["id"]
    c = cliente.post("catalogo/herrajes", {"tipo": "corredera", "fabricante": "Marca", "modelo": "C-500",
                                           "parametros": {"holgura": 13, "largos": [300, 400, 500], "margen_fondo": 10},
                                           "verificado": "1", "material_id": m["Corredera 500"]})["id"]
    cliente.post(f"incremental/proyectos/{pid}/reglas", {"selecciones": {
        "placa_caja": m["Melamina 18"], "placa_frente": m["Melamina 18"], "placa_fondo": m["Fibro 3"],
        "canto": m["Canto 0,45"], "canto_frente": m["Canto 0,45"], "bisagra": b, "corredera": c}})
    i = next(x for x in cliente.get(f"incremental/proyectos/{pid}/instancias") if x["id"] == iid)
    pendientes = [x["clave"] for x in i["validacion"] if x["nivel"] == "BLOCKER"]
    if pendientes:
        cliente.post("incremental/reglas", {"confirmar": pendientes, "motivo": "revisadas"})
    return m


def test_la_revision_guarda_la_receta_completa_con_codigos_y_hash(cliente, mueble):
    pid, iid = mueble
    [v] = revisiones(cliente, pid, iid)
    assert v["estado"] == "borrador" and len(v["hash_receta"]) == 64
    r = cliente.get(f"incremental/recetas/{v['id']}")
    rec = r["receta"]
    assert rec["formato"] == "muebleia-receta" and rec["identificacion"]["revision"] == 1
    assert rec["origen"]["documentos"][0]["documento"] == "p.pdf"
    codigos = [p["codigo"] for p in rec["piezas"]]
    assert len(codigos) == len(set(codigos)) and all(c.startswith(rec["identificacion"]["codigo"] + "-C1-") for c in codigos)
    assert {"placa_caja", "placa_frente", "placa_fondo"} <= {c["clave"] for c in rec["conflictos"]}
    assert all(p["material"] is None for p in rec["piezas"])  # no inventa placas
    assert r["estado_spec"] == "DRAFT" and any(x["nivel"] == "BLOCKER" for x in r["problemas"])


def test_no_se_valida_con_bloqueos_ni_sin_revisar_las_medidas(cliente, mueble):
    pid, iid = mueble
    [v] = revisiones(cliente, pid, iid)
    r = cliente.post(f"incremental/recetas/{v['id']}/validar", {"medidas_revisadas": True})
    assert r["estado"] == "en_revision" and r["estado_spec"] == "NEEDS_REVIEW"
    assert "validada" in cliente.post(f"incremental/recetas/{v['id']}/liberar", ok=400)["error"]
    completo(cliente, pid, iid)
    v = revisiones(cliente, pid, iid)[0]
    r = cliente.post(f"incremental/recetas/{v['id']}/validar", {})
    assert r["estado"] == "en_revision"
    assert [x["origen"] for x in r["problemas"] if x["nivel"] == "BLOCKER"] == ["campos críticos"]
    r = cliente.post(f"incremental/recetas/{v['id']}/validar", {"medidas_revisadas": True})
    assert r["estado"] == "validada"
    tipos = [e["tipo"] for e in cliente.get(f"incremental/proyectos/{pid}/eventos")]
    assert tipos[:2] == ["receta_validada", "receta_en_revision"]


def test_aprobar_libera_deja_registro_y_la_liberada_no_se_toca(cliente, mueble):
    pid, iid = mueble
    completo(cliente, pid, iid)
    v = revisiones(cliente, pid, iid)[0]
    cliente.post(f"incremental/recetas/{v['id']}/validar", {"medidas_revisadas": True})
    r = cliente.post(f"incremental/recetas/{v['id']}/liberar", {"notas": "ok taller"})
    assert r["estado"] == "liberada"
    [a] = cliente.sql("SELECT * FROM aprobaciones")
    assert a["receta_version_id"] == v["id"] and a["hash_receta"] == v["hash_receta"] and a["notas"] == "ok taller"
    assert a["usuario"] and a["aprobado"]
    x = cliente.get(f"incremental/recetas/{v['id']}/exportar")
    assert x["orden_de_fabricacion"] is True and x["estado_spec"] == "RELEASED_FOR_PRODUCTION"
    assert x["aprobacion"]["notas"] == "ok taller" and x["aviso"] == ""
    assert "no se vuelve a validar" in cliente.post(f"incremental/recetas/{v['id']}/validar", ok=400)["error"]
    con = sqlite3.connect(db.RUTA)
    for sql in ("UPDATE recetas_versiones SET despiece_json='{}' WHERE id=?",
                "UPDATE recetas_versiones SET receta_json='{}' WHERE id=?",
                "UPDATE recetas_versiones SET estado='borrador' WHERE id=?",
                "DELETE FROM recetas_versiones WHERE id=?"):
        with pytest.raises(sqlite3.DatabaseError):
            con.execute(sql, (v["id"],))
    with pytest.raises(sqlite3.DatabaseError):
        con.execute("UPDATE aprobaciones SET notas='x'")
    with pytest.raises(sqlite3.DatabaseError):
        con.execute("DELETE FROM aprobaciones")
    con.close()


def test_una_revision_nueva_reemplaza_a_la_liberada_recien_al_liberarse(cliente, mueble):
    pid, iid = mueble
    completo(cliente, pid, iid)
    v1 = revisiones(cliente, pid, iid)[0]
    cliente.post(f"incremental/recetas/{v1['id']}/validar", {"medidas_revisadas": True})
    cliente.post(f"incremental/recetas/{v1['id']}/liberar", {})
    cliente.post(f"incremental/proyectos/{pid}/reglas", {"valores": {"retiro": "2"}})
    i = next(x for x in cliente.get(f"incremental/proyectos/{pid}/instancias") if x["id"] == iid)
    nuevas = [x["clave"] for x in i["validacion"] if x["nivel"] == "BLOCKER"]
    if nuevas:  # el retiro hace usar otra regla: se confirma como cualquier otra (otra revisión más)
        cliente.post("incremental/reglas", {"confirmar": nuevas})
    v2, *_ = revisiones(cliente, pid, iid)
    v1b = next(v for v in revisiones(cliente, pid, iid) if v["id"] == v1["id"])
    assert v2["version"] > v1["version"] and v2["estado"] == "borrador" and v1b["estado"] == "liberada"
    x = cliente.get(f"incremental/recetas/{v2['id']}/exportar")
    assert x["orden_de_fabricacion"] is False and "NO ES UNA ORDEN" in x["aviso"]
    assert "vigente" in cliente.post(f"incremental/recetas/{v1['id']}/liberar", ok=400)["error"]
    r = cliente.post(f"incremental/recetas/{v2["id"]}/validar", {"medidas_revisadas": True})
    assert r["estado"] == "validada", r["problemas"]
    cliente.post(f"incremental/recetas/{v2['id']}/liberar", {})
    estados = {v["version"]: v["estado"] for v in revisiones(cliente, pid, iid)}
    assert estados[v1["version"]] == "reemplazada" and estados[v2["version"]] == "liberada"
    assert all(e == "reemplazada" for k, e in estados.items() if k < v1["version"])


def test_recalcular_sin_cambios_no_crea_revision(cliente, mueble):
    pid, iid = mueble
    assert cliente.post(f"incremental/instancias/{iid}/recalcular")["resultado"] == "sin_cambios"
    assert len(revisiones(cliente, pid, iid)) == 1


def test_un_conflicto_nuevo_en_la_bandeja_impide_liberar(cliente, mueble, monkeypatch):
    pid, iid = mueble
    completo(cliente, pid, iid)
    v = revisiones(cliente, pid, iid)[0]
    cliente.post(f"incremental/recetas/{v['id']}/validar", {"medidas_revisadas": True})
    monkeypatch.setattr(incremental, "bloqueos_de", lambda i: [{"texto": "Cambió el ancho en el plano nuevo."}])
    assert "Cambió el ancho" in cliente.post(f"incremental/recetas/{v['id']}/liberar", {}, ok=400)["error"]


def test_presupuestar_una_revision_la_vincula(cliente, mueble):
    pid, iid = mueble
    [v] = revisiones(cliente, pid, iid)
    cli = cliente.post("clientes", {"nombre": "Ana"})["id"]
    pres = cliente.post("presupuestos", {"cliente_id": cli, "descripcion": "Placard"})["id"]
    assert "Faltan materiales" in cliente.post(f"incremental/recetas/{v['id']}/presupuestar",
                                               {"presupuesto_id": pres}, ok=400)["error"]
    completo(cliente, pid, iid)
    v = revisiones(cliente, pid, iid)[0]
    receta = cliente.get(f"incremental/recetas/{v['id']}")["receta"]
    sueltos = {h["rol"] for h in receta["herrajes"] if not h["material"]}
    assert "bisagra" not in sueltos  # la bisagra sale del material vinculado a su modelo
    tornillo = cliente.post("materiales", {"nombre": "Varios", "unidad": "unidad", "precio": "10"})["id"]
    r = cliente.post(f"incremental/recetas/{v['id']}/presupuestar",
                     {"presupuesto_id": pres, "horas": "0", "materiales": {rol: tornillo for rol in sueltos}})
    [m] = cliente.sql("SELECT * FROM muebles WHERE id=?", r["mueble_id"])
    assert m["receta_version_id"] == v["id"] and m["instancia_id"] == iid and m["presupuesto_id"] == pres
    assert f"revisión {v['version']}" in m["nombre"]
    assert json.loads(m["datos"])["medidas"] == {"ancho": 1040, "alto": 2000, "prof": 600}
    assert cliente.sql("SELECT COUNT(*) AS n FROM items WHERE mueble_id=?", r["mueble_id"])[0]["n"] > 0


def test_revision_vieja_sin_receta_pide_recalcular(cliente, mueble):
    pid, iid = mueble
    [v] = revisiones(cliente, pid, iid)
    con = sqlite3.connect(db.RUTA)
    triggers = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='trigger' "
                                          "AND tbl_name='recetas_versiones'")]
    for t in triggers:
        con.execute(f"DROP TRIGGER {t}")
    con.execute("UPDATE recetas_versiones SET receta_json='{}', hash_receta='' WHERE id=?", (v["id"],))
    con.commit()
    con.close()
    assert "recalculá" in cliente.post(f"incremental/recetas/{v['id']}/validar", {}, ok=400)["error"]
    r = cliente.post(f"incremental/instancias/{iid}/recalcular")
    assert r["resultado"] == "recalculado"


def test_presupuesto_aprobado_queda_bloqueado_y_se_duplica(cliente):
    cli = cliente.post("clientes", {"nombre": "Ana"})["id"]
    pres = cliente.post("presupuestos", {"cliente_id": cli, "descripcion": "Placard"})["id"]
    mat = cliente.post("materiales", {"nombre": "Pino", "unidad": "unidad", "precio": "500"})["id"]
    cliente.post(f"presupuestos/{pres}/items", {"tipo": "material", "material_id": mat, "cantidad": "3"})
    cliente.post(f"presupuestos/{pres}/estado", {"estado": "aprobado"})
    assert "duplic" in cliente.post(f"presupuestos/{pres}/estado", {"estado": "borrador"}, ok=400)["error"]
    nuevo = cliente.post(f"presupuestos/{pres}/duplicar")["id"]
    [p] = cliente.sql("SELECT * FROM presupuestos WHERE id=?", nuevo)
    assert p["estado"] == "borrador" and p["duplicado_de"] == pres and p["cliente_id"] == cli
    a = cliente.sql("SELECT tipo, detalle, cantidad, precio FROM items WHERE presupuesto_id=?", pres)
    b = cliente.sql("SELECT tipo, detalle, cantidad, precio FROM items WHERE presupuesto_id=?", nuevo)
    assert a == b
    cliente.post(f"presupuestos/{nuevo}/estado", {"estado": "enviado"})


def test_migracion_m007_pasa_estados_viejos_a_borrador(tmp_path):
    ruta = tmp_path / "vieja.db"
    db.migrar(ruta, migraciones.MIGRACIONES[:6])
    con = sqlite3.connect(ruta)
    con.executescript("""
        INSERT INTO proyectos(id, nombre, estado, creado) VALUES (1, 'Obra', 'activo', '2026-01-01');
        INSERT INTO muebles_instancias(id, proyecto_id, nombre, fingerprint, estado, creado, actualizado)
            VALUES (1, 1, 'm', 'f', 'confirmada', 'x', 'x');
        INSERT INTO recetas_versiones(instancia_id, version, parametros_json, despiece_json, estado, motivo, creado)
            VALUES (1, 1, '{}', '{}', 'vigente', 'x', 'x');
    """)
    con.commit()
    con.close()
    r = db.migrar(ruta)
    assert (r["antes"], r["despues"]) == (6, migraciones.ultima())
    con = sqlite3.connect(ruta)
    try:
        assert con.execute("SELECT estado, receta_json FROM recetas_versiones").fetchone() == ("borrador", "{}")
        with pytest.raises(sqlite3.DatabaseError):
            con.execute("UPDATE recetas_versiones SET estado='otra'")
    finally:
        con.close()
