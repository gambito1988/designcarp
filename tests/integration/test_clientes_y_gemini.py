"""Pruebas de integración para ABM de clientes, presupuestos borrador, config incremental y Gemini."""
import base64
import sqlite3

import pytest

import db
from muebleia.ai import gemini_vision as gemini
from tests.pdf_sintetico import construir


def _respuesta_ejemplo():
    return {
        "proveedor": "gemini",
        "modelo": "gemini-prueba",
        "interpretacion": {
            "tipo_mueble": "placard",
            "unidad_medida": "mm",
            "dimensiones_generales": {"ancho_mm": 1800, "alto_mm": 2200, "profundidad_mm": 600},
            "vistas": [
                {"tipo": "frente", "pagina": 1, "codigo_mueble": "M1", "evidencia": "VISTA FRONTAL"},
            ],
            "componentes": [{
                "nombre": "lateral izquierdo", "tipo": "panel", "cantidad": 1,
                "ancho_mm": 600, "alto_mm": 2200, "profundidad_mm": None, "espesor_mm": 18,
                "evidencia": "Contorno lateral",
            }],
            "advertencias": [],
            "preguntas": [],
        },
        "medidas_pendientes": [
            {"campo": "ancho_mm", "valor_mm": 1800, "origen": "AI_INFERRED", "estado_revision": "pendiente"},
            {"campo": "alto_mm", "valor_mm": 2200, "origen": "AI_INFERRED", "estado_revision": "pendiente"},
            {"campo": "profundidad_mm", "valor_mm": 600, "origen": "AI_INFERRED", "estado_revision": "pendiente"},
            {"campo": "componentes[0].espesor_mm", "valor_mm": 18, "origen": "AI_INFERRED",
             "estado_revision": "pendiente"},
        ],
        "estado_revision": "pendiente",
        "puede_generar_despiece": False,
    }


def test_clientes_editar_y_borrar(cliente):
    cid = cliente.post("clientes", {"nombre": "Ana Pérez", "telefono": "111", "domicilio": "Calle 1"})["id"]
    cliente.post(f"clientes/{cid}", {"nombre": "Ana G. Pérez", "telefono": "222", "domicilio": "Calle 2"})
    lista = cliente.get("datos")["clientes"]
    assert len(lista) == 1
    assert lista[0]["nombre"] == "Ana G. Pérez"
    assert lista[0]["telefono"] == "222"
    assert lista[0]["domicilio"] == "Calle 2"

    cliente.post("presupuestos", {"cliente_id": cid, "descripcion": "Placard", "plazo": "15 días"})
    r = cliente.delete(f"clientes/{cid}", ok=400)
    assert "presupuestos" in r["error"]

    cid2 = cliente.post("clientes", {"nombre": "Juan", "telefono": "", "domicilio": ""})["id"]
    cliente.delete(f"clientes/{cid2}")
    assert [c["id"] for c in cliente.get("datos")["clientes"]] == [cid]


def test_presupuestos_editar_y_borrar_borrador(cliente):
    c1 = cliente.post("clientes", {"nombre": "Cliente Uno"})["id"]
    c2 = cliente.post("clientes", {"nombre": "Cliente Dos"})["id"]
    pid = cliente.post("presupuestos", {"cliente_id": c1, "descripcion": "Bajo mesada", "plazo": "10 días"})["id"]
    cliente.post(f"presupuestos/{pid}/items", {"tipo": "otro", "detalle": "Flete chico", "precio": "5000"})

    cliente.post(f"presupuestos/{pid}", {
        "cliente_id": c2, "descripcion": "Placard dormitorio", "plazo": "20 días",
        "validez": "15", "garantia": "12 meses",
    })
    p = next(x for x in cliente.get("datos")["presupuestos"] if x["id"] == pid)
    assert p["cliente_id"] == c2
    assert p["descripcion"] == "Placard dormitorio"
    assert p["plazo"] == "20 días"
    assert p["validez"] == 15
    assert p["garantia"] == "12 meses"

    cliente.post(f"presupuestos/{pid}/estado", {"estado": "aprobado"})
    cliente.post(f"presupuestos/{pid}", {"descripcion": "Cambio prohibido"}, ok=400)
    cliente.delete(f"presupuestos/{pid}", ok=400)

    pid2 = cliente.post("presupuestos", {"cliente_id": c1, "descripcion": "Borrador", "plazo": ""})["id"]
    cliente.post(f"presupuestos/{pid2}/items", {"tipo": "otro", "detalle": "Extra", "precio": "100"})
    cliente.delete(f"presupuestos/{pid2}")
    assert [x["id"] for x in cliente.get("datos")["presupuestos"]] == [pid]
    assert cliente.sql("SELECT * FROM items WHERE presupuesto_id=?", pid2) == []


def test_config_valida_ocr_motor_y_pesos_incrementales(cliente):
    cliente.post("config", {"ocr_motor": "ninguno", "incremental_puntaje_minimo": "55",
                            "incremental_peso_fingerprint": "45"})
    cfg = cliente.get("datos")["config"]
    assert cfg["ocr_motor"] == "ninguno"
    assert cfg["incremental_puntaje_minimo"] == "55"
    assert cfg["incremental_peso_fingerprint"] == "45"
    assert "OCR" in cliente.post("config", {"ocr_motor": "invalido"}, ok=400)["error"]
    assert "0 y 200" in cliente.post("config", {"incremental_puntaje_minimo": "250"}, ok=400)["error"]
    assert "0 y 200" in cliente.post("config", {"incremental_peso_tipo": "-5"}, ok=400)["error"]


def test_gemini_configuracion_no_expone_clave(cliente, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "clave-falsa-no-exponer")
    monkeypatch.setattr(gemini, "_sdk_instalado", lambda: True)
    est = cliente.get("gemini/configuracion")
    assert est["configurado"] is True
    assert est["clave_configurada"] is True
    assert est["sdk_instalado"] is True
    assert "clave-falsa-no-exponer" not in str(est)


def test_gemini_interpretar_exige_consentimiento_y_magic_bytes(cliente):
    pdf_b64 = base64.b64encode(b"%PDF-1.4\nprueba").decode()
    r = cliente.post("gemini/interpretar", {"nombre": "p.pdf", "contenido": pdf_b64, "consentimiento": False}, ok=400)
    assert "Confirmá" in r["error"]

    falso_b64 = base64.b64encode(b"no soy un pdf").decode()
    r = cliente.post("gemini/interpretar", {"nombre": "p.pdf", "contenido": falso_b64, "consentimiento": True}, ok=400)
    assert "no es un PDF" in r["error"]

    png_en_pdf = base64.b64encode(b"\x89PNG\r\n\x1a\n1234").decode()
    r = cliente.post("gemini/interpretar", {"nombre": "p.pdf", "contenido": png_en_pdf, "consentimiento": True}, ok=400)
    assert "no coincide" in r["error"]


def test_gemini_persistencia_comparacion_revision_e_inmutabilidad(cliente, monkeypatch, sin_ocr):
    monkeypatch.setattr(gemini, "interpretar_plano", lambda ruta, consentimiento_explicito=False: _respuesta_ejemplo())
    proy_id = cliente.post("incremental/proyectos", {"nombre": "Obra Gemini"})["id"]
    pdf_bytes = construir([{"textos": [("VISTA FRONTAL", 100, 700), ("1800 mm", 100, 650),
                                       ("2150 mm", 100, 630)]}])
    doc_id = cliente.post(f"incremental/proyectos/{proy_id}/documentos", {
        "nombre": "placard.pdf",
        "contenido": base64.b64encode(pdf_bytes).decode(),
    })["id"]
    cliente.post(f"incremental/documentos/{doc_id}/procesar", {})

    guardada = cliente.post("gemini/interpretar", {
        "proyecto_id": proy_id,
        "documento_id": doc_id,
        "consentimiento": True,
    })
    assert guardada["id"] > 0
    assert guardada["documento_id"] == doc_id
    assert guardada["comparacion"]["vinculado"] is True
    por_campo = {m["campo"]: m for m in guardada["comparacion"]["medidas"]}
    assert por_campo["ancho_mm"]["estado"] == "coincide"
    assert por_campo["alto_mm"]["estado"] == "difiere"
    assert guardada["resumen_revision"]["pendientes"] == 4

    # Revisión humana: confirmar ancho, corregir alto (exige motivo), descartar espesor
    cliente.post(f"gemini/interpretaciones/{guardada['id']}/revisar",
                 {"campo": "ancho_mm", "decision": "confirmar"})
    cliente.post(f"gemini/interpretaciones/{guardada['id']}/revisar",
                 {"campo": "alto_mm", "decision": "corregir", "valor_mm": "2150"}, ok=400)
    cliente.post(f"gemini/interpretaciones/{guardada['id']}/revisar",
                 {"campo": "alto_mm", "decision": "corregir", "valor_mm": "2150", "motivo": "Cota real en obra"})
    actualizada = cliente.post(f"gemini/interpretaciones/{guardada['id']}/revisar",
                               {"campo": "componentes[0].espesor_mm", "decision": "descartar", "motivo": "No se ve"})

    assert actualizada["resumen_revision"] == {
        "total": 4, "confirmadas": 1, "corregidas": 1, "descartadas": 1, "pendientes": 1,
    }
    # Propuesta original de IA intacta
    assert actualizada["interpretacion"]["dimensiones_generales"]["alto_mm"] == 2200
    assert actualizada["revisiones"]["alto_mm"]["valor_confirmado_mm"] == 2150
    assert len(cliente.get(f"gemini/proyectos/{proy_id}")) == 1

    # Triggers impiden modificar o borrar interpretaciones y revisiones
    with cliente.app.app_context():
        with pytest.raises(sqlite3.IntegrityError, match="no se modifica"):
            db.db().execute("UPDATE gemini_interpretaciones SET modelo='otro' WHERE id=?", (guardada["id"],))
        with pytest.raises(sqlite3.IntegrityError, match="no se borra"):
            db.db().execute("DELETE FROM gemini_interpretaciones WHERE id=?", (guardada["id"],))
        with pytest.raises(sqlite3.IntegrityError, match="no se modifica"):
            db.db().execute("UPDATE gemini_revisiones SET valor_confirmado_mm=1")
        with pytest.raises(sqlite3.IntegrityError, match="no se borra"):
            db.db().execute("DELETE FROM gemini_revisiones")

    tipos_eventos = {e["tipo"] for e in cliente.get(f"incremental/proyectos/{proy_id}/eventos")}
    assert {"gemini_interpretado", "gemini_medida_revisada"} <= tipos_eventos


def test_descargar_backup_sqlite_consistente(cliente, tmp_path):
    cliente.post("clientes", {"nombre": "Cliente Respaldo"})
    r = cliente.c.get("/api/config/backup", base_url="http://127.0.0.1:5001")
    assert r.status_code == 200
    assert r.data.startswith(b"SQLite format 3\x00")
    copia = tmp_path / "backup.db"
    copia.write_bytes(r.data)
    con = sqlite3.connect(copia)
    try:
        nombres = [row[0] for row in con.execute("SELECT nombre FROM clientes").fetchall()]
        assert "Cliente Respaldo" in nombres
        assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        con.close()


def test_gemini_aplicar_revisadas_al_editor(cliente, monkeypatch, sin_ocr):
    from tests.integration.test_fase5_reglas import LECTURA
    from tests.integration.test_fase7_editor import preparar

    proy_id, inst_id, _ = preparar(cliente, monkeypatch, LECTURA)
    cliente.post(f"incremental/instancias/{inst_id}/confirmar", {})

    monkeypatch.setattr(gemini, "interpretar_plano", lambda ruta, consentimiento_explicito=False: _respuesta_ejemplo())
    pdf_b64 = base64.b64encode(construir([{"textos": [("VISTA FRONTAL", 100, 700)]}])).decode()
    interp = cliente.post("gemini/interpretar", {
        "proyecto_id": proy_id, "nombre": "medidas.pdf", "contenido": pdf_b64, "consentimiento": True,
    })

    # Sin revisar ninguna medida: se rechaza
    assert "No hay medidas confirmadas" in cliente.post(
        f"gemini/interpretaciones/{interp['id']}/aplicar-editor", {"instancia_id": inst_id}, ok=400
    )["error"]

    # Revisar ancho (corregido) y profundidad (confirmada)
    cliente.post(f"gemini/interpretaciones/{interp['id']}/revisar",
                 {"campo": "ancho_mm", "decision": "corregir", "valor_mm": "1100", "motivo": "Verificado en obra"})
    cliente.post(f"gemini/interpretaciones/{interp['id']}/revisar",
                 {"campo": "profundidad_mm", "decision": "confirmar"})

    # No permite aplicar a un mueble de otro proyecto
    otro_proy = cliente.post("incremental/proyectos", {"nombre": "Otra Obra"})["id"]
    interp_otro = cliente.post("gemini/interpretar", {
        "proyecto_id": otro_proy, "nombre": "otro.pdf", "contenido": pdf_b64, "consentimiento": True,
    })
    cliente.post(f"gemini/interpretaciones/{interp_otro['id']}/revisar",
                 {"campo": "profundidad_mm", "decision": "confirmar"})
    assert "no pertenece" in cliente.post(
        f"gemini/interpretaciones/{interp_otro['id']}/aplicar-editor", {"instancia_id": inst_id}, ok=400
    )["error"]

    # Aplica al mueble del mismo proyecto y crea revisión nueva
    res = cliente.post(f"gemini/interpretaciones/{interp['id']}/aplicar-editor", {"instancia_id": inst_id})
    assert res["version"] == 2
    assert res["cambios_aplicados"]["modulos.0.ancho"] == 1100.0
    assert res["cambios_aplicados"]["profundidad"] == 600.0
    tipos_eventos = {e["tipo"] for e in cliente.get(f"incremental/proyectos/{proy_id}/eventos")}
    assert "gemini_aplicado_editor" in tipos_eventos
