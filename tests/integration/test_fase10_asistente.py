"""Fase 10: asistente (§13, §19). Criterio de cierre: no cambia nada aprobado sin confirmación.
Casos: proponer no escribe nada; confirmar ejecuta y registra; lo liberado queda igual y pide una aceptación aparte;
una propuesta vencida se rechaza; el alcance es el proyecto; Claude está desactivado y no recibe datos privados."""
import json
import sqlite3

import pytest

import asistente
import db
from tests.integration.test_fase5_reglas import ultima
from tests.integration.test_fase6_recetas import completo, mueble, revisiones  # noqa: F401 (fixture)
from tests.integration.test_fase9_orden import liberada

PROPIAS = ("asistente_acciones",)


def foto(cliente):
    """Todo el contenido de la base, salvo el registro del asistente."""
    tablas = [t["name"] for t in cliente.sql("SELECT name FROM sqlite_master WHERE type='table'")]
    return {t: cliente.sql(f"SELECT * FROM {t}") for t in tablas if t not in PROPIAS and not t.startswith("sqlite_")}


def pedir(cliente, pid, pedido):
    return cliente.post(f"asistente/proyectos/{pid}/pedir", {"pedido": pedido})


def propuesta(cliente, pid, pedido):
    r = pedir(cliente, pid, pedido)
    assert len(r["acciones"]) == 1 and r["acciones"][0]["estado"] == "propuesta", r
    return r["acciones"][0]


def confirmar(cliente, a, ok=200, **cuerpo):
    return cliente.post(f"asistente/acciones/{a['id']}/confirmar", cuerpo, ok=ok)


@pytest.mark.parametrize("pedido", ["agregá un estante", "cambiá el espesor a 25 mm", "corregí el ancho a 1000 mm",
                                    "¿cómo está el proyecto?", "calculá las placas", "¿por qué no puedo liberar?",
                                    "compará este PDF con el anterior"])
def test_pedir_no_cambia_nada(cliente, mueble, pedido):
    pid, _ = mueble
    antes = foto(cliente)
    r = pedir(cliente, pid, pedido)
    assert len(r["acciones"]) == 1, r
    assert foto(cliente) == antes


def test_confirmar_una_cantidad_crea_una_revision_en_borrador(cliente, mueble):
    pid, iid = mueble
    a = propuesta(cliente, pid, "agregá dos estantes")
    assert a["vista_previa"]["tablas"][0]["filas"] and not a["vista_previa"]["aprobados"]
    r = confirmar(cliente, a)
    assert r["estado"] == "ejecutada" and r["decidido_por"]
    nueva, vieja = revisiones(cliente, pid, iid)[:2]
    assert (vieja["version"], nueva["version"], nueva["estado"]) == (1, 2, "borrador")
    lectura = json.loads(nueva["despiece_json"])["lectura"]["modulos"][0]
    assert lectura["estantes"] == 4 and isinstance(lectura["estantes"], int)
    [c] = cliente.sql("SELECT motivo FROM correcciones")
    assert "agregá dos estantes" in c["motivo"]
    assert "asistente_ejecuto" in [e["tipo"] for e in cliente.sql("SELECT tipo FROM eventos_cambio WHERE proyecto_id=?", pid)]
    assert "ya fue decidida" in confirmar(cliente, a, ok=400)["error"]  # una sola vez
    assert len(revisiones(cliente, pid, iid)) == 2


def test_cambiar_el_espesor_coincide_con_su_vista_previa(cliente, mueble):
    pid, iid = mueble
    a = propuesta(cliente, pid, "cambiá el espesor a 25 mm")
    confirmar(cliente, a)
    _, v, _, perfil = ultima(cliente, pid, iid)
    assert v["version"] == 2 and perfil["espesor"] == 25
    assert a["vista_previa"]["tablas"][0]["filas"][0][1] == "revisión 2"


def test_lo_liberado_no_cambia_y_exige_aceptarlo(cliente, mueble):
    pid, iid = mueble
    rid = liberada(cliente, pid, iid)
    antes = cliente.sql("SELECT * FROM recetas_versiones WHERE id=?", rid)
    a = propuesta(cliente, pid, "agregá un estante")
    assert "liberada" in a["vista_previa"]["aprobados"][0]
    previo = foto(cliente)
    assert "toca algo aprobado" in confirmar(cliente, a, ok=400)["error"]
    assert foto(cliente) == previo  # sin la aceptación no se escribe nada, y la propuesta sigue en pie
    confirmar(cliente, a, acepto_aprobados=True)
    assert cliente.sql("SELECT * FROM recetas_versiones WHERE id=?", rid) == antes
    assert revisiones(cliente, pid, iid)[0]["estado"] == "borrador"


def test_si_se_libera_despues_de_proponer_la_propuesta_vence(cliente, mueble):
    pid, iid = mueble
    completo(cliente, pid, iid)
    a = propuesta(cliente, pid, "agregá un estante")
    assert not a["vista_previa"]["aprobados"]
    v = revisiones(cliente, pid, iid)[0]
    cliente.post(f"incremental/recetas/{v['id']}/validar", {"medidas_revisadas": True})
    cliente.post(f"incremental/recetas/{v['id']}/liberar", {"notas": "ok"})
    # ni aceptando a ciegas: hay que pedirlo de nuevo, y ahí sí se ve que toca algo aprobado
    assert "cambió desde" in confirmar(cliente, a, ok=400, acepto_aprobados=True)["error"]
    assert len(revisiones(cliente, pid, iid)) == v["version"]
    assert propuesta(cliente, pid, "agregá un estante")["vista_previa"]["aprobados"]


def test_propuesta_vencida(cliente, mueble):
    pid, iid = mueble
    a, b = propuesta(cliente, pid, "agregá un estante"), propuesta(cliente, pid, "agregá dos estantes")
    confirmar(cliente, a)
    assert "cambió desde" in confirmar(cliente, b, ok=400)["error"]
    assert len(revisiones(cliente, pid, iid)) == 2


def test_descartar(cliente, mueble):
    pid, _ = mueble
    a = propuesta(cliente, pid, "agregá un estante")
    antes = foto(cliente)
    assert cliente.post(f"asistente/acciones/{a['id']}/descartar")["estado"] == "descartada"
    assert foto(cliente) == antes
    assert "ya fue decidida" in confirmar(cliente, a, ok=400)["error"]


def test_no_alcanza_a_otro_proyecto_ni_acciones_inventadas(cliente, mueble, monkeypatch):
    _, iid = mueble
    otro = cliente.post("incremental/proyectos", {"nombre": "Otra"})["id"]
    monkeypatch.setattr(asistente.local, "interpretar", lambda pedido, ctx: {"texto": "", "acciones": [
        {"accion": "generar_receta", "parametros": {"instancia_id": iid}},
        {"accion": "liberar_receta", "parametros": {"instancia_id": iid}}]})
    r = pedir(cliente, otro, "x")
    assert r["acciones"] == [] and "no es de este proyecto" in r["texto"] and "no existe" in r["texto"]


def test_una_falla_queda_registrada_y_no_deja_nada_a_medias(cliente, mueble, monkeypatch):
    pid, _ = mueble
    a = propuesta(cliente, pid, "cambiá el espesor a 25 mm")

    def romper(*args, **k):
        db.insertar("ambientes", proyecto_id=pid, nombre="a medias", creado="2026-12-23")
        raise RuntimeError("se cortó")
    monkeypatch.setattr(asistente.inc, "guardar_reglas", romper)
    assert "se cortó" in confirmar(cliente, a, ok=400)["error"]
    assert not cliente.sql("SELECT * FROM ambientes")
    [x] = cliente.sql("SELECT estado, resultado_json FROM asistente_acciones")
    assert x["estado"] == "fallida" and "se cortó" in x["resultado_json"]


def test_analizar_planos_y_generar_la_primera_receta(cliente, sin_ocr, monkeypatch):
    import base64
    import incremental
    import pdf_sintetico as S
    from tests.integration.test_fase5_reglas import LECTURA
    monkeypatch.setattr(incremental.geometria, "leer", lambda archivo, pagina, *a: LECTURA if pagina == 1 else None)
    pid = cliente.post("incremental/proyectos", {"nombre": "Obra"})["id"]
    pdf = base64.b64encode(S.construir([S.hoja(S.frente(100, 450, ancho="1040 mm", rotulo="VISTA INTERIOR"))])).decode()
    cliente.post(f"incremental/proyectos/{pid}/documentos", {"nombre": "p.pdf", "contenido": pdf})
    a = propuesta(cliente, pid, "analizá todos los planos")
    assert cliente.get(f"incremental/proyectos/{pid}/instancias") == []
    confirmar(cliente, a)
    [i] = cliente.get(f"incremental/proyectos/{pid}/instancias")
    assert "ya están analizados" in pedir(cliente, pid, "analizá todos los planos")["texto"]
    confirmar(cliente, propuesta(cliente, pid, "generá la receta"))
    assert revisiones(cliente, pid, i["id"])[0]["version"] == 1
    assert "al día" in pedir(cliente, pid, "generá la receta")["texto"]


def test_el_registro_no_se_modifica_ni_se_borra(cliente, mueble):
    pid, _ = mueble
    a = propuesta(cliente, pid, "agregá un estante")
    for sql in ("UPDATE asistente_acciones SET pedido='otro'", "UPDATE asistente_acciones SET estado='ejecutada'",
                "DELETE FROM asistente_acciones"):
        with cliente.app.app_context(), pytest.raises(sqlite3.IntegrityError):
            db.db().execute(sql)
    assert cliente.get(f"asistente/proyectos/{pid}")["historial"][0] == a


def test_claude_desactivado_por_defecto_y_se_puede_desactivar(cliente, mueble, monkeypatch):
    pid, _ = mueble
    llamadas = []
    monkeypatch.setattr(asistente.claude, "interpretar", lambda pedido, ctx, modelo: llamadas.append(ctx) or
                        {"acciones": [], "texto": "¿De qué mueble?"})
    pedir(cliente, pid, "¿cómo está el proyecto?")
    assert not llamadas and cliente.get("asistente/configuracion")["proveedor"] == "local"
    assert "aceptar" in cliente.post("asistente/configuracion", {"proveedor": "claude"}, ok=400)["error"]
    cliente.post("asistente/configuracion", {"proveedor": "claude", "acepto_envio": True})
    assert pedir(cliente, pid, "hola")["proveedor"].startswith("claude:")
    enviado = json.dumps(llamadas, ensure_ascii=False)
    assert "p.pdf" not in enviado and "Obra" not in enviado and "precio" not in enviado
    assert cliente.get(f"asistente/proyectos/{pid}")["se_enviaria"] == llamadas[0]  # lo que se muestra es lo que se manda
    cliente.post("asistente/configuracion", {"proveedor": "local"})
    pedir(cliente, pid, "¿cómo está el proyecto?")
    assert len(llamadas) == 1
