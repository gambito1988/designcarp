"""Fase 4: reconocimiento incremental. Los casos de documentos de §21 (criterio de cierre de la fase), con
PDFs sintéticos: ningún mueble se duplica, lo dudoso se pregunta y nada se aprueba ni se borra solo."""
import base64

import pytest

import incremental
import pdf_sintetico as S

LECTURA_GEOMETRIA = {"modulos": [{"nombre": "Cuerpo 1", "ancho": 1200, "alto": 2000, "interior": 1160, "espesor": 18,
                                  "estantes": 1, "barrales": 0, "divisiones": 0, "cajones": [], "bandejas": 0,
                                  "puertas": [], "avisos": []}],
                     "zocalo": 0, "profundidad": None, "ancho_total": 1200, "avisos": [], "marcas": []}


def proyecto(cliente):
    return cliente.post("incremental/proyectos", {"nombre": "Obra"})["id"]


def subir(cliente, pid, paginas, nombre="plano.pdf", **extra):
    contenido = base64.b64encode(paginas if isinstance(paginas, bytes) else S.construir(paginas)).decode()
    d = cliente.post(f"incremental/proyectos/{pid}/documentos", {"nombre": nombre, "contenido": contenido, **extra})
    r = cliente.post(f"incremental/documentos/{d['id']}/procesar")
    assert r["errores"] == []
    return d, r


def muebles(cliente, pid):
    return [i for i in cliente.get(f"incremental/proyectos/{pid}/instancias")
            if i["estado"] not in ("fusionada", "descartada")]


def hallazgos(cliente, pid, documento_id=None):
    return [h for h in cliente.get(f"incremental/proyectos/{pid}/hallazgos")
            if documento_id in (None, h["documento_id"])]


def con_titulo(titulo, *partes):
    return S.hoja(*partes, {"textos": [(titulo, 40, 800)]})


def test_mismo_pdf_dos_veces_no_duplica(cliente, sin_ocr):
    pid = proyecto(cliente)
    pdf = S.construir([S.tres_vistas()])
    d, r = subir(cliente, pid, pdf)
    assert r["resumen"]["hallazgos"] == {"NEW": 1} and len(muebles(cliente, pid)) == 1
    contenido = base64.b64encode(pdf).decode()
    otra = cliente.post(f"incremental/proyectos/{pid}/documentos", {"nombre": "copia.pdf", "contenido": contenido})
    assert otra["duplicado"] is True and otra["id"] == d["id"]
    r2 = cliente.post(f"incremental/documentos/{d['id']}/procesar")
    assert r2["resumen"]["hallazgos"] == {} and r2["resumen"]["paginas_sin_cambios"] == 1
    assert len(muebles(cliente, pid)) == 1 and len(hallazgos(cliente, pid)) == 1


def test_pdf_complementario_con_vista_nueva_suma_evidencia_al_mismo_mueble(cliente, sin_ocr):
    pid = proyecto(cliente)
    subir(cliente, pid, [S.hoja(S.frente(100, 450), S.planta(100, 250))], "frente y planta.pdf")
    [m1] = muebles(cliente, pid)
    d2, r = subir(cliente, pid, [S.hoja(S.lateral(330, 450))], "lateral.pdf")
    assert r["resumen"]["hallazgos"] == {"MATCHED_EXISTING": 1} and r["resumen"]["instancias_nuevas"] == 0
    [h] = hallazgos(cliente, pid, d2["id"])
    assert h["instancia_id"] == m1["id"] and "agrega vistas" in h["motivo"]
    [m] = muebles(cliente, pid)
    assert sorted(v["tipo"] for v in m["vistas"]) == ["frente", "lateral", "planta"]


def test_pdf_complementario_con_dos_muebles_nuevos_no_toca_los_existentes(cliente, sin_ocr):
    pid = proyecto(cliente)
    subir(cliente, pid, [S.tres_vistas()])
    [antes] = muebles(cliente, pid)
    _, r = subir(cliente, pid, [S.hoja(S.frente(100, 450, "M2", ancho="900 mm")),
                                S.hoja(S.frente(100, 450, "M3", ancho="600 mm"))], "nuevos.pdf")
    assert r["resumen"]["hallazgos"] == {"NEW": 2}
    ahora = {m["nombre"]: m for m in muebles(cliente, pid)}
    assert set(ahora) == {"Mueble M1", "Mueble M2", "Mueble M3"}
    assert ahora["Mueble M1"]["vistas"] == antes["vistas"]


def test_dos_muebles_iguales_en_habitaciones_distintas_son_dos_muebles(cliente, sin_ocr):
    pid = proyecto(cliente)
    igual = S.frente(100, 450, codigo="")
    subir(cliente, pid, [con_titulo("DORMITORIO 1", igual)], "dorm1.pdf")
    d2, r = subir(cliente, pid, [con_titulo("DORMITORIO 2", igual)], "dorm2.pdf")
    assert r["resumen"]["hallazgos"] == {"NEW": 1}
    [h] = hallazgos(cliente, pid, d2["id"])
    assert any("ubicación distinta" in t for t in h["comparaciones"][0]["en_contra"])
    assert len(muebles(cliente, pid)) == 2


def test_mueble_con_dimensiones_modificadas_propone_revision_con_diferencias(cliente, sin_ocr, monkeypatch):
    pid = proyecto(cliente)
    d1, _ = subir(cliente, pid, [S.hoja(S.frente(100, 450))], "v1.pdf")
    [m1] = muebles(cliente, pid)
    d2, r = subir(cliente, pid, [S.hoja(S.frente(100, 450, ancho="1500 mm"))], "v2.pdf",
                  reemplaza_documento_id=d1["id"])
    assert r["resumen"]["paginas_modificadas"] == 1 and r["resumen"]["hallazgos"] == {"MODIFIED": 1}
    [h] = hallazgos(cliente, pid, d2["id"])
    assert h["instancia_existente_id"] == m1["id"] and h["instancia_id"] is None
    assert h["comparaciones"][0]["cambios"] == [{"dimension": "ancho", "antes": 1200.0, "despues": 1500.0}]
    assert len(muebles(cliente, pid)) == 1  # no se duplicó ni se pisó
    # mientras nadie lo revise, el mueble tiene un bloqueo
    [m] = muebles(cliente, pid)
    assert [b["estado"] for b in m["bloqueos"]] == ["MODIFIED"]
    cliente.post(f"incremental/hallazgos/{h['id']}/resolver", {"decision": "mismo"})
    [m] = muebles(cliente, pid)
    assert m["bloqueos"] == [] and len(m["vistas"]) == 2
    ev = next(e for e in cliente.get(f"incremental/proyectos/{pid}/eventos") if e["tipo"] == "instancia_modificada")
    assert ev["antes"] == {"ancho": 1200.0} and ev["despues"]["ancho"] == 1500.0


def test_paginas_reordenadas_no_cambian_la_identidad(cliente, sin_ocr):
    pid = proyecto(cliente)
    a, b = S.tres_vistas(), S.hoja(S.frente(100, 450, "M2", ancho="900 mm"))
    d1, _ = subir(cliente, pid, [a, b], "v1.pdf")
    antes = sorted((m["id"], m["nombre"]) for m in muebles(cliente, pid))
    d2, r = subir(cliente, pid, [b, a], "v2.pdf", reemplaza_documento_id=d1["id"])
    assert r["resumen"]["paginas_sin_cambios"] == 2 and r["resumen"]["hallazgos"] == {}
    assert sorted((m["id"], m["nombre"]) for m in muebles(cliente, pid)) == antes
    with cliente.app.app_context():
        assert incremental.clasificar_paginas(d2["id"]) == {1: "igual", 2: "igual"}
    # las vistas heredadas siguen siendo de los mismos muebles (página 2 de la v2 = página 1 de la v1)
    m1 = next(m for m in muebles(cliente, pid) if m["nombre"] == "Mueble M1")
    assert {v["documento"] for v in m1["vistas"]} == {"v1.pdf", "v2.pdf"}
    assert {v["pagina"] for v in m1["vistas"] if v["documento"] == "v2.pdf"} == {2}


def test_vista_duplicada_en_otro_archivo_se_pregunta(cliente, sin_ocr):
    pid = proyecto(cliente)
    subir(cliente, pid, [S.hoja(S.frente(100, 450))], "plano.pdf")
    d2, r = subir(cliente, pid, [con_titulo("copia enviada por la obra", S.frente(100, 450))], "copia.pdf")
    assert r["resumen"]["hallazgos"] == {"POSSIBLE_DUPLICATE": 1} and r["resumen"]["instancias_nuevas"] == 0
    [h] = hallazgos(cliente, pid, d2["id"])
    assert h["instancia_id"] is None and h["estado_revision"] == "pendiente"
    # la persona decide que es otro mueble igual: recién ahí se crea
    r = cliente.post(f"incremental/hallazgos/{h['id']}/resolver", {"decision": "distinto", "motivo": "hay dos"})
    assert len(muebles(cliente, pid)) == 2 and r["instancia_id"]
    cliente.post(f"incremental/hallazgos/{h['id']}/resolver", {"decision": "mismo"}, ok=400)  # ya resuelto
    ev = next(e for e in cliente.get(f"incremental/proyectos/{pid}/eventos") if e["tipo"] == "hallazgo_resuelto")
    assert ev["antes"]["estado"] == "POSSIBLE_DUPLICATE" and ev["despues"]["decision"] == "distinto"


def test_cotas_contradictorias_generan_conflicto_y_bloquean_el_despiece(cliente, sin_ocr, monkeypatch):
    pid = proyecto(cliente)
    monkeypatch.setattr(incremental.geometria, "leer", lambda archivo, pagina, *a: LECTURA_GEOMETRIA
                        if pagina == 1 else None)
    # hoja 1: vista interior (con el cuerpo de geometria.py, 1200 de ancho); hoja 2: planta del mismo M1 con 1300
    d, r = subir(cliente, pid, [S.hoja(S.frente(100, 450, rotulo="VISTA INTERIOR")),
                                S.hoja(S.planta(100, 450, ancho="1300 mm"))])
    assert sorted(h["estado"] for h in hallazgos(cliente, pid)) == ["CONFLICT", "NEW"]
    conflicto = next(h for h in hallazgos(cliente, pid) if h["estado"] == "CONFLICT")
    assert "mismo plano" in conflicto["motivo"]
    mueble = next(m for m in muebles(cliente, pid) if m["id"] == conflicto["instancia_existente_id"])
    assert mueble["bloqueos"] and mueble["bloqueos"][0]["nivel"] == "BLOCKER"
    error = cliente.post(f"incremental/instancias/{mueble['id']}/confirmar", {}, ok=400)["error"]
    assert "conflicto" in error
    assert cliente.sql("SELECT id FROM recetas_versiones") == []


def test_vistas_del_mismo_plano_que_se_contradicen(cliente, sin_ocr):
    pid = proyecto(cliente)
    # frente y planta de M1 alineadas, pero con anchos distintos: se agrupan y el grupo queda en conflicto
    d, r = subir(cliente, pid, [S.hoja(S.frente(100, 450), S.planta(100, 250, ancho="1300 mm"))])
    assert r["resumen"]["hallazgos"] == {"CONFLICT": 1} and muebles(cliente, pid) == []
    [h] = hallazgos(cliente, pid)
    assert h["conflictos"] and "ancho" in h["conflictos"][0]


def test_releer_paginas_de_un_motor_anterior_sin_duplicar_ni_borrar(cliente, sin_ocr):
    pid = proyecto(cliente)
    d, _ = subir(cliente, pid, [S.tres_vistas()])
    [m] = muebles(cliente, pid)
    obs_antes = cliente.sql("SELECT id FROM observaciones")
    with cliente.app.app_context():
        from db import db
        db().execute("UPDATE paginas SET version_motor='1.2.0'")
        db().commit()
    r = cliente.post(f"incremental/documentos/{d['id']}/procesar")
    assert r["resumen"]["paginas_releidas"] == 1 and r["resumen"]["hallazgos"] == {"MATCHED_EXISTING": 1}
    assert [x["id"] for x in muebles(cliente, pid)] == [m["id"]]
    # lo leído antes sigue en la base, como historia
    archivadas = cliente.sql("SELECT id FROM observaciones WHERE vigente=0")
    assert [o["id"] for o in archivadas] == [o["id"] for o in obs_antes]
    l = cliente.get(f"incremental/documentos/{d['id']}/lectura")
    assert len(l["vistas"]) == 3 and len(l["medidas"]) == 6  # solo lo vigente, sin duplicados
    assert l["paginas"][0]["version_motor"] == incremental.VERSION_MOTOR


def test_un_error_inesperado_no_deja_nada_a_medias(cliente, sin_ocr, monkeypatch):
    pid = proyecto(cliente)
    contenido = base64.b64encode(S.construir([S.tres_vistas()])).decode()
    d = cliente.post(f"incremental/proyectos/{pid}/documentos", {"nombre": "p.pdf", "contenido": contenido})

    def falla(*a, **k):
        raise RuntimeError("falla simulada")
    with monkeypatch.context() as m:
        m.setattr(incremental.identidad, "decidir", falla)
        with pytest.raises(RuntimeError):
            with cliente.app.app_context():
                incremental.procesar_documento(d["id"])
    for tabla in ("observaciones", "vistas", "medidas", "hallazgos", "muebles_instancias", "asociaciones_vistas"):
        assert cliente.sql(f"SELECT id FROM {tabla}") == [], tabla
    assert [p["estado"] for p in cliente.sql("SELECT estado FROM procesamientos")] == ["fallido"]
    assert {p["estado_procesamiento"] for p in cliente.sql("SELECT * FROM paginas")} == {"pendiente"}
    r = cliente.post(f"incremental/documentos/{d['id']}/procesar")  # se puede volver a intentar
    assert r["resumen"]["hallazgos"] == {"NEW": 1}


def test_mismo_ambiente_suma_en_el_puntaje_de_coincidencias(cliente, sin_ocr):
    """Auditoría #20: el criterio de ambiente nunca sumaba porque el ambiente es de la página."""
    pid = proyecto(cliente)
    for n in (1, 2):  # dos documentos independientes que nombran un placard en un dormitorio
        subir(cliente, pid, [{"textos": [("PLANO DORMITORIO", 50, 800), ("PLACARD", 50, 770)]}], f"d{n}.pdf")
    razones = [r for c in cliente.sql("SELECT razones_json FROM posibles_coincidencias") for r in
               __import__("json").loads(c["razones_json"])]
    assert "mismo ambiente (Dormitorio)" in razones


def test_hallazgo_sin_datos_para_identificarlo_queda_sin_resolver(cliente, sin_ocr):
    pid = proyecto(cliente)
    hoja = S.hoja({"rectangulos": [(100, 450, 180, 200), (105, 455, 170, 190)],
                   "textos": [("VISTA FRONTAL", 100, 425)]})
    _, r = subir(cliente, pid, [hoja])
    assert r["resumen"]["hallazgos"] == {"UNRESOLVED": 1} and muebles(cliente, pid) == []
    [h] = hallazgos(cliente, pid)
    r = cliente.post(f"incremental/hallazgos/{h['id']}/resolver", {"decision": "distinto"})
    [m] = muebles(cliente, pid)
    assert m["id"] == r["instancia_id"] and [v["tipo"] for v in m["vistas"]] == ["frente"]
    cliente.post(f"incremental/hallazgos/{h['id']}/resolver", {"decision": "otra"}, ok=400)


def test_confirmar_lo_que_ya_estaba_no_duplica_vinculos(cliente, sin_ocr):
    pid = proyecto(cliente)
    subir(cliente, pid, [S.hoja(S.frente(100, 450), S.planta(100, 250))], "frente y planta.pdf")
    d2, _ = subir(cliente, pid, [S.hoja(S.lateral(330, 450))], "lateral.pdf")
    [h] = hallazgos(cliente, pid, d2["id"])
    cliente.post(f"incremental/hallazgos/{h['id']}/resolver", {"decision": "mismo", "instancia_id": h["instancia_id"]})
    [m] = muebles(cliente, pid)
    assert sorted(v["tipo"] for v in m["vistas"]) == ["frente", "lateral", "planta"]
    lateral = next(v for v in m["vistas"] if v["tipo"] == "lateral")
    assert lateral["estado_revision"] == "confirmada"
