"""Fase 5: reglas constructivas versionadas y catálogos (§10, §11). Casos de §21: cambio de espesor o
material y cambio de herraje recalculan el despiece y registran la versión de reglas, sin pisar nada."""
import base64
import json
import sqlite3

import pytest

import db
import incremental
import migraciones
import pdf_sintetico as S

LECTURA = {"modulos": [{"nombre": "Cuerpo 1", "ancho": 1040, "alto": 2000, "interior": 1000, "espesor": 18,
                        "estantes": 2, "barrales": 0, "divisiones": 0, "cajones": [200], "bandejas": 0,
                        "puertas": [{"ancho": 520, "alto": 2000}] * 2, "avisos": []}],
           "zocalo": 0, "profundidad": 600, "ancho_total": 1040, "avisos": [], "marcas": []}
FICHA_BISAGRA = {"luz": 2, "junta": 1, "tabla": [[1500, 2], [None, 3]], "cazoleta_diametro": 35,
                 "cazoleta_profundidad": 12, "distancia_borde": 4, "distancia_extremos": 100,
                 "reparto": "equidistante", "alto_max_puerta": 2400}


@pytest.fixture
def mueble(cliente, sin_ocr, monkeypatch):
    """Un proyecto con un mueble reconocido por geometría y su despiece v1, sin reglas cargadas."""
    monkeypatch.setattr(incremental.geometria, "leer", lambda archivo, pagina, *a: LECTURA if pagina == 1 else None)
    pid = cliente.post("incremental/proyectos", {"nombre": "Obra"})["id"]
    pdf = base64.b64encode(S.construir([S.hoja(S.frente(100, 450, ancho="1040 mm", rotulo="VISTA INTERIOR"))])).decode()
    d = cliente.post(f"incremental/proyectos/{pid}/documentos", {"nombre": "p.pdf", "contenido": pdf})
    cliente.post(f"incremental/documentos/{d['id']}/procesar")
    [i] = instancias(cliente, pid)
    cliente.post(f"incremental/instancias/{i['id']}/confirmar")
    return pid, i["id"]


def instancias(cliente, pid):
    return [i for i in cliente.get(f"incremental/proyectos/{pid}/instancias") if i["estado"] not in ("fusionada",)]


def ultima(cliente, pid, iid):
    i = next(x for x in instancias(cliente, pid) if x["id"] == iid)
    v = i["versiones"][0]
    return i, v, json.loads(v["despiece_json"]), json.loads(v["parametros_json"])


def pieza(despiece, nombre):
    return next(p for p in despiece["piezas"] if p["nombre"] == nombre)


def placa(cliente, nombre, espesor):
    return cliente.post("materiales", {"nombre": nombre, "unidad": "placa", "precio": "1000", "categoria": "placa",
                                       "espesor": espesor, "largo": "2750", "ancho": "1830"})["id"]


def bisagra(cliente, verificado=True, **ficha):
    return cliente.post("catalogo/herrajes", {"tipo": "bisagra", "fabricante": "Marca", "modelo": "B-110",
                                              "parametros": {**FICHA_BISAGRA, **ficha},
                                              "verificado": "1" if verificado else "0"})["id"]


def test_sin_reglas_el_despiece_es_el_de_siempre_pero_no_se_puede_liberar(cliente, mueble):
    pid, iid = mueble
    i, v, d, p = ultima(cliente, pid, iid)
    assert pieza(d, "Lateral")["ancho"] == 577 and pieza(d, "Puerta")["largo"] == 1997  # mismos números que antes
    assert pieza(d, "Lateral")["formula"]["ancho"].endswith("= 577")
    assert p["espesor"] == 18 and p["reglas"] == {"taller": None, "proyecto": None, "version_taller": None,
                                                    "version_proyecto": None}
    bloqueos = [x for x in i["validacion"] if x["nivel"] == "BLOCKER"]
    assert {x["clave"] for x in bloqueos} >= {"espesor", "junta", "holgura_corredera", "bisagras_por_alto"}
    assert all("no se puede liberar" in x["texto"] for x in bloqueos)
    assert i["reglas_cambiadas"] == []


def test_cambio_de_espesor_recalcula_y_registra_la_version_de_reglas(cliente, mueble):
    pid, iid = mueble
    _, v1, d1, _ = ultima(cliente, pid, iid)
    r = cliente.post(f"incremental/proyectos/{pid}/reglas", {"valores": {"espesor": "25"}, "motivo": "placa gruesa"})
    assert r["version"] == 1
    [rec] = r["recalculos"]
    assert rec["resultado"] == "recalculado" and rec["version"] == 2
    cambios = {c["que"]: c for c in rec["cambios"]}
    assert cambios["Cuerpo 1 · Techo y piso"] == {"que": "Cuerpo 1 · Techo y piso", "antes": "2 × 1004 × 577",
                                                    "despues": "2 × 990 × 570"}
    i, v2, d2, p2 = ultima(cliente, pid, iid)
    assert v2["version"] == 2 and v2["reglas_id"] == r["id"] and p2["reglas"]["version_proyecto"] == 1
    assert p2["reglas_vigentes"]["espesor"] == {"valor": 25, "estado": "confirmada", "origen": "regla del proyecto"}
    assert "espesor" not in {x["clave"] for x in i["validacion"]}
    assert v2["motivo"] == "reglas del proyecto v1: placa gruesa"
    viejo = cliente.sql("SELECT despiece_json FROM recetas_versiones WHERE id=?", v1["id"])[0]
    assert json.loads(viejo["despiece_json"]) == d1  # la versión 1 sigue intacta
    tipos = [e["tipo"] for e in cliente.get(f"incremental/proyectos/{pid}/eventos")]
    assert tipos[:2] == ["despiece_recalculado", "reglas_guardadas"]
    ev = next(e for e in cliente.get(f"incremental/proyectos/{pid}/eventos") if e["tipo"] == "reglas_guardadas")
    assert ev["antes"]["espesor"]["valor"] == 18 and ev["despues"]["espesor"]["valor"] == 25


def test_cambio_de_material_el_espesor_sale_de_la_placa(cliente, mueble):
    pid, iid = mueble
    mdf = placa(cliente, "MDF 15", "15")
    r = cliente.post(f"incremental/proyectos/{pid}/reglas", {"selecciones": {"placa_caja": mdf}})
    assert r["recalculos"][0]["resultado"] == "recalculado"
    i, _, d, p = ultima(cliente, pid, iid)
    assert p["espesor"] == 15 and p["reglas_vigentes"]["espesor"]["origen"] == "placa MDF 15"
    assert pieza(d, "Techo y piso")["largo"] == 1040 - 30
    # se corrige el espesor de la placa en el catálogo: el despiece queda marcado y se recalcula a pedido
    cliente.post(f"materiales/{mdf}", {"nombre": "MDF 15", "unidad": "placa", "precio": "1000", "espesor": "16"})
    i, *_ = ultima(cliente, pid, iid)
    assert i["reglas_cambiadas"] == ["espesor"]
    r = cliente.post(f"incremental/instancias/{iid}/recalcular")
    assert r["resultado"] == "recalculado" and r["version"] == 3
    i, _, d, _ = ultima(cliente, pid, iid)
    assert pieza(d, "Techo y piso")["largo"] == 1040 - 32 and i["reglas_cambiadas"] == []
    assert cliente.post(f"incremental/instancias/{iid}/recalcular")["resultado"] == "sin_cambios"
    # una placa elegida por las reglas no se puede borrar
    assert "reglas" in cliente.delete(f"materiales/{mdf}", ok=400)["error"]


def test_cambio_de_herraje_recalcula_holguras_y_mecanizados_segun_la_ficha(cliente, mueble):
    pid, iid = mueble
    b1 = bisagra(cliente)
    r = cliente.post(f"incremental/proyectos/{pid}/reglas", {"selecciones": {"bisagra": b1}})
    i, _, d, p = ultima(cliente, pid, iid)
    puerta = pieza(d, "Puerta")
    assert (puerta["largo"], puerta["ancho"]) == (1998, 518)  # luz 2 de la ficha
    assert pieza(d, "Lateral")["ancho"] == 600 - 3 - (18 + 1)  # junta 1 de la ficha
    assert [m["y"] for m in puerta["mecanizados"]] == [100, 999, 1898]  # 3 bisagras: puerta de 2000 > 1500
    assert puerta["mecanizados"][0]["referencia"] == "ficha Marca B-110"
    cambios = {c["que"] for c in r["recalculos"][0]["cambios"]}
    assert {"Cuerpo 1 · Puerta", "Cuerpo 1 · Puerta (2)"} <= cambios  # cada puerta con su diferencia
    h = next(x for x in d["herrajes"] if x["rol"].startswith("bisagra"))
    assert h["nombre"] == "Bisagras Marca B-110" and h["cantidad"] == 6
    assert {"luz", "junta", "bisagras_por_alto"}.isdisjoint({x["clave"] for x in i["validacion"]})
    # se corrige la ficha (versión nueva del herraje): las reglas pasan a usarla y el despiece queda marcado
    b2 = cliente.post(f"catalogo/herrajes/{b1}", {"fabricante": "Marca", "modelo": "B-110",
                                                   "parametros": {**FICHA_BISAGRA, "luz": 4}, "verificado": "1"})["id"]
    assert b2 != b1
    i, *_ = ultima(cliente, pid, iid)
    assert "luz" in i["reglas_cambiadas"]
    cliente.post(f"incremental/instancias/{iid}/recalcular")
    _, _, d, _ = ultima(cliente, pid, iid)
    assert pieza(d, "Puerta")["largo"] == 1996
    with pytest.raises(sqlite3.IntegrityError):  # la ficha cargada no se modifica
        con = sqlite3.connect(db.RUTA)
        try:
            con.execute("UPDATE herrajes_modelos SET parametros_json='{}' WHERE id=?", (b1,))
        finally:
            con.close()


def test_ficha_sin_verificar_y_puerta_fuera_de_rango_bloquean(cliente, mueble):
    pid, iid = mueble
    b = bisagra(cliente, verificado=False, alto_max_puerta=1800)
    cliente.post(f"incremental/proyectos/{pid}/reglas", {"selecciones": {"bisagra": b}})
    i, *_ = ultima(cliente, pid, iid)
    textos = {x["clave"]: x["texto"] for x in i["validacion"]}
    assert "ficha sin verificar" in textos["luz"]
    assert "supera el alto máximo de la bisagra" in textos["bisagra"]
    cliente.post(f"catalogo/herrajes/{b}/confirmar")
    cliente.post(f"catalogo/herrajes/{b}/confirmar", ok=400)
    i, *_ = ultima(cliente, pid, iid)
    assert "luz" in i["reglas_cambiadas"]


def test_reglas_del_taller_valen_para_todos_y_el_proyecto_manda(cliente, mueble):
    pid, iid = mueble
    usadas = [x["clave"] for x in ultima(cliente, pid, iid)[0]["validacion"]]
    r = cliente.post("incremental/reglas", {"confirmar": usadas, "motivo": "valores del taller revisados"})
    assert r["recalculos"][0]["resultado"] == "recalculado"  # mismas piezas, pero ya sin bloqueos
    i, _, d, p = ultima(cliente, pid, iid)
    assert i["validacion"] == [] and d["cambios"] == [] and p["reglas"]["version_taller"] == 1
    cliente.post(f"incremental/proyectos/{pid}/reglas", {"valores": {"luz": "4"}})
    vista = cliente.get(f"incremental/proyectos/{pid}/reglas")
    luz = next(x for x in vista["reglas"] if x["clave"] == "luz")
    assert (luz["valor"], luz["origen"]) == (4, "regla del proyecto")
    assert vista["version_taller"] == 1 and vista["version_proyecto"] == 1 and vista["sin_confirmar"] > 0
    assert cliente.get("incremental/reglas")["reglas"][0]["origen"].startswith("regla del taller")
    ev = cliente.sql("SELECT * FROM eventos_cambio WHERE proyecto_id IS NULL AND tipo='reglas_guardadas'")
    assert len(ev) == 1 and json.loads(ev[0]["despues_json"])["ambito"] == "taller"


def test_errores_al_guardar_reglas(cliente, mueble):
    pid, _ = mueble
    assert "No cambió" in cliente.post(f"incremental/proyectos/{pid}/reglas", {"valores": {}}, ok=400)["error"]
    assert cliente.sql("SELECT id FROM reglas_constructivas") == []  # no quedó una versión vacía
    assert "número" in cliente.post(f"incremental/proyectos/{pid}/reglas", {"valores": {"luz": "x"}}, ok=400)["error"]
    assert "opciones" in cliente.post(f"incremental/proyectos/{pid}/reglas",
                                      {"valores": {"fondo_montaje": "embutido"}}, ok=400)["error"]
    canto = cliente.post("materiales", {"nombre": "Canto", "unidad": "metro", "precio": "1", "categoria": "canto"})["id"]
    assert "placa" in cliente.post(f"incremental/proyectos/{pid}/reglas",
                                   {"selecciones": {"placa_caja": canto}}, ok=400)["error"]
    sin_espesor = cliente.post("materiales", {"nombre": "Placa X", "unidad": "placa", "precio": "1",
                                              "categoria": "placa"})["id"]
    assert "espesor" in cliente.post(f"incremental/proyectos/{pid}/reglas",
                                     {"selecciones": {"placa_caja": sin_espesor}}, ok=400)["error"]


def test_las_versiones_de_reglas_no_se_modifican_ni_se_borran(cliente, mueble):
    pid, _ = mueble
    cliente.post(f"incremental/proyectos/{pid}/reglas", {"valores": {"espesor": "25"}})
    cliente.post(f"incremental/proyectos/{pid}/reglas", {"valores": {"espesor": "18"}})
    assert [v["version"] for v in cliente.get(f"incremental/proyectos/{pid}/reglas")["versiones"]] == [2, 1]
    con = sqlite3.connect(db.RUTA)
    try:
        for sql in ("UPDATE reglas_constructivas SET valores_json='{}'", "DELETE FROM reglas_constructivas"):
            with pytest.raises(sqlite3.IntegrityError):
                con.execute(sql)
    finally:
        con.close()


def test_un_mueble_con_conflicto_no_se_recalcula(cliente, mueble):
    pid, iid = mueble
    h = cliente.sql("SELECT id FROM hallazgos WHERE instancia_id=?", iid)[0]["id"]
    with cliente.app.app_context():
        db.db().execute("UPDATE hallazgos SET estado_revision='pendiente' WHERE id=?", (h,))
        db.db().execute("""INSERT INTO hallazgos(proyecto_id, documento_id, origen, estado, motivo, instancia_id,
                           creado) SELECT proyecto_id, documento_id, 'vistas', 'CONFLICT', 'cotas distintas', ?,
                           creado FROM hallazgos WHERE id=?""", (iid, h))
        db.db().commit()
    r = cliente.post(f"incremental/proyectos/{pid}/reglas", {"valores": {"espesor": "25"}})
    assert r["recalculos"][0]["resultado"] == "omitido" and "conflicto" in r["recalculos"][0]["motivo"]
    assert len(ultima(cliente, pid, iid)[0]["versiones"]) == 1


def test_el_perfil_de_la_fase_1_sigue_funcionando_como_reglas(cliente, mueble):
    pid, iid = mueble
    cliente.post(f"incremental/proyectos/{pid}/perfil", {"espesor": "16", "luz": "3", "retiro": "0", "fondo": "5,5"})
    assert cliente.get(f"incremental/proyectos/{pid}/perfil") == {"espesor": 16, "luz": 3, "retiro": 0, "fondo": 5.5}
    _, v, d, p = ultima(cliente, pid, iid)
    assert v["version"] == 2 and p["espesor"] == 16 and pieza(d, "Lateral")["ancho"] == 576  # 600 − 5,5 − (16 + 2), hacia abajo
    # un ajuste puntual de un mueble queda como ajuste, también al recalcular
    cliente.post(f"incremental/instancias/{iid}/confirmar", {"opciones": {"espesor": 18}})
    cliente.post(f"incremental/proyectos/{pid}/reglas", {"valores": {"espesor": "25"}})
    _, _, d, p = ultima(cliente, pid, iid)
    assert p["ajustes"] == {"espesor": 18} and p["espesor"] == 18
    assert "ajustar" in cliente.post(f"incremental/instancias/{iid}/confirmar", {"opciones": {"holgura_corredera": 1}},
                                     ok=400)["error"]


def test_catalogo_se_exporta_e_importa_en_json_sin_pisar_nada(cliente, tmp_path, monkeypatch):
    placa(cliente, "Melamina blanca 18", "18")
    cliente.post("materiales", {"nombre": "Canto PVC 2", "unidad": "metro", "precio": "5", "categoria": "canto",
                                "codigo": "C2", "canto_espesor": "2", "canto_ancho": "22"})
    bisagra(cliente)
    exportado = cliente.get("catalogo/exportar")
    assert exportado["formato"] == "muebleia-catalogo" and len(exportado["placas"]) == 1
    assert exportado["cantos"][0]["canto_espesor"] == 20 and exportado["herrajes"][0]["parametros"]["luz"] == 2
    # en otra base (otro taller): se importa, y los herrajes quedan para verificar
    monkeypatch.setattr(db, "RUTA", tmp_path / "otro.db")
    db.iniciar()
    r = cliente.post("catalogo/importar", exportado)
    assert r == {"placas": 1, "cantos": 1, "herrajes": 1, "repetidos": 0}
    assert cliente.post("catalogo/importar", exportado) == {"placas": 0, "cantos": 0, "herrajes": 0, "repetidos": 3}
    catalogo = cliente.get("catalogo")
    assert catalogo["bisagras"][0]["estado"] == "sin_confirmar" and catalogo["bisagras"][0]["origen"] == "importado"
    assert catalogo["placas"][0]["espesor"] == 180
    assert "formato" in cliente.post("catalogo/importar", {"placas": []}, ok=400)["error"]


def test_migracion_006_convierte_los_perfiles_en_reglas_y_marca_categorias(tmp_path):
    ruta = tmp_path / "d.db"
    db.migrar(ruta, migraciones.MIGRACIONES[:5])
    con = sqlite3.connect(ruta)
    con.executescript("""
        INSERT INTO materiales(id, nombre, unidad, precio, actualizado) VALUES
            (1, 'Melamina 18 mm - caja', 'placa', 100, '2026-01-01'),
            (2, 'Tapacanto 0,45 mm', 'metro', 10, '2026-01-01'),
            (3, 'Bisagra cazoleta 35 mm', 'unidad', 5, '2026-01-01');
        INSERT INTO recetas(id, nombre, ancho, alto, prof, espesor, zocalo, luz, puertas, estantes, cajones, horas)
            VALUES (1, 'Living: biblioteca', 900, 2000, 300, 180, 60, 30, 0, 5, 0, 0),
                   (2, 'Mi receta', 900, 2000, 300, 180, 60, 30, 0, 5, 0, 0);
        INSERT INTO proyectos(id, nombre, estado, creado) VALUES (1, 'Obra', 'activo', '2026-01-01');
        INSERT INTO perfiles_constructivos(proyecto_id, nombre, espesor, luz, retiro, fondo, creado)
            VALUES (1, 'Primero', 18, 3, 0, 30, '2026-01-01'), (1, 'Fino', 16, 2, 0, 55, '2026-01-02');
    """)
    con.commit()
    con.close()
    db.migrar(ruta)
    con = sqlite3.connect(ruta)
    try:
        filas = con.execute("SELECT proyecto_id, version, nombre, valores_json FROM reglas_constructivas "
                            "ORDER BY version").fetchall()
        assert [(f[0], f[1], f[2]) for f in filas] == [(1, 1, "Primero"), (1, 2, "Fino")]
        assert json.loads(filas[1][3]) == {"espesor": 16, "luz": 2, "retiro": 0, "fondo": 5.5}
        assert con.execute("SELECT id, categoria FROM materiales ORDER BY id").fetchall() == [
            (1, "placa"), (2, "canto"), (3, "")]
        assert con.execute("SELECT id, familia FROM recetas ORDER BY id").fetchall() == [(1, "biblioteca"), (2, "")]
        assert con.execute("SELECT COUNT(*) FROM perfiles_constructivos").fetchone()[0] == 2  # se conservan
    finally:
        con.close()


def test_la_biblioteca_carga_cada_receta_con_su_familia(cliente):
    cliente.post("biblioteca")
    familias = {r["nombre"]: r["familia"] for r in cliente.sql("SELECT nombre, familia FROM recetas")}
    assert familias["Living: biblioteca"] == "biblioteca" and familias["Placard: vestidor abierto"] == "vestidor"
    assert familias["Mesada: granito"] == ""  # no es una familia de mueble: no se le inventa una
