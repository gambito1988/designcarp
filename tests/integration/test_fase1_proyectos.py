"""Fase 1: documentos PDF/JPG/PNG en proyectos, límite de páginas, original inmutable,
borrado protegido, ambientes y registro de cambios."""
import base64
import io
import sqlite3
from pathlib import Path

import pypdfium2 as pdfium
import pytest
from PIL import Image

import app as aplicacion
import db
import planos

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


def b64(contenido):
    return base64.b64encode(contenido).decode()


def imagen(formato, color=(200, 180, 150)):
    salida = io.BytesIO()
    Image.new("RGB", (60, 40), color).save(salida, formato)
    return salida.getvalue()


def pdf_de(paginas):
    doc = pdfium.PdfDocument.new()
    for _ in range(paginas):
        doc.new_page(595, 842)
    salida = io.BytesIO()
    doc.save(salida)
    doc.close()
    return salida.getvalue()


def proyecto(cliente, nombre="Obra"):
    return cliente.post("incremental/proyectos", {"nombre": nombre})["id"]


def subir(cliente, pid, contenido, nombre="plano.pdf", ok=200, **extra):
    return cliente.post(f"incremental/proyectos/{pid}/documentos",
                        {"nombre": nombre, "contenido": b64(contenido), **extra}, ok)


def tipos_de_eventos(cliente, pid):
    return [e["tipo"] for e in reversed(cliente.get(f"incremental/proyectos/{pid}/eventos"))]


# --- documentos ---

@pytest.mark.parametrize("formato,extension", [("PNG", "png"), ("JPEG", "jpg")])
def test_imagen_en_proyecto_conserva_el_original_y_se_procesa(cliente, formato, extension):
    pid = proyecto(cliente)
    original = imagen(formato)
    d = subir(cliente, pid, original, f"foto.{extension}")
    assert d["duplicado"] is False
    doc = cliente.sql("SELECT * FROM documentos WHERE id=?", d["id"])[0]
    assert doc["formato_original"] == extension and doc["tamano_bytes"] == len(original)
    archivo = cliente.sql("SELECT archivo FROM planos WHERE id=?", d["plano_id"])[0]["archivo"]
    assert (planos.CARPETA / archivo).with_suffix("." + extension).read_bytes() == original  # byte a byte
    assert (planos.CARPETA / archivo).read_bytes().startswith(b"%PDF")
    r = cliente.post(f"incremental/documentos/{d['id']}/procesar")
    assert r["errores"] == [] and r["resumen"]["paginas_nuevas"] == 1
    # la misma imagen otra vez: el hash es del original, no del PDF derivado
    assert subir(cliente, pid, original, "otra.png") == {"id": d["id"], "duplicado": True}
    assert len(cliente.sql("SELECT id FROM documentos")) == 1


def test_archivo_que_no_es_pdf_ni_imagen_se_rechaza_sin_residuos(cliente):
    pid = proyecto(cliente)
    antes = set(planos.CARPETA.iterdir()) if planos.CARPETA.exists() else set()
    assert "PDF, JPG o PNG" in subir(cliente, pid, b"hola, soy un .txt", "notas.txt", 400)["error"]
    assert cliente.sql("SELECT id FROM documentos") == [] and cliente.sql("SELECT id FROM planos") == []
    assert (set(planos.CARPETA.iterdir()) if planos.CARPETA.exists() else set()) == antes


def test_limite_de_paginas(cliente, monkeypatch):
    monkeypatch.setattr(planos, "MAX_PAGINAS", 2)
    pid = proyecto(cliente)
    assert "máximo es 2" in subir(cliente, pid, pdf_de(3), ok=400)["error"]
    assert cliente.sql("SELECT id FROM documentos") == [] and cliente.sql("SELECT id FROM planos") == []
    subir(cliente, pid, pdf_de(2))
    # la sección Planos aplica el mismo límite
    r = cliente.c.post("/api/planos", json={"nombre": "x.pdf", "contenido": b64(pdf_de(3))}, base_url="http://127.0.0.1:5001")
    assert r.status_code == 400 and "máximo es 2" in r.get_json()["error"]


def test_solo_se_reemplaza_la_ultima_version(cliente):
    pid = proyecto(cliente)
    v1 = subir(cliente, pid, (FIXTURES / "placard_v1.pdf").read_bytes())
    subir(cliente, pid, (FIXTURES / "placard_v2.pdf").read_bytes(), reemplaza_documento_id=v1["id"])
    r = subir(cliente, pid, pdf_de(1), reemplaza_documento_id=v1["id"], ok=400)
    assert "más nueva" in r["error"]
    assert len(cliente.sql("SELECT id FROM documentos")) == 2


def test_documento_original_inmutable_en_la_base(cliente):
    pid = proyecto(cliente)
    d = subir(cliente, pid, pdf_de(1))
    con = sqlite3.connect(db.RUTA)
    try:
        for sql in ("DELETE FROM documentos WHERE id=?", "UPDATE documentos SET hash_sha256='x' WHERE id=?",
                    "UPDATE documentos SET nombre_original='x' WHERE id=?"):
            with pytest.raises(sqlite3.IntegrityError):
                con.execute(sql, (d["id"],))
        con.execute("UPDATE documentos SET estado='superado' WHERE id=?", (d["id"],))  # el estado sí cambia
        con.rollback()
    finally:
        con.close()


def test_borrar_plano_de_un_proyecto_da_error_legible(cliente):
    pid = proyecto(cliente, "Casa Pérez")
    d = subir(cliente, pid, pdf_de(1))
    r = cliente.delete(f"planos/{d['plano_id']}", ok=400)
    assert "Casa Pérez" in r["error"] and "no se borran" in r["error"]
    assert cliente.sql("SELECT id FROM planos WHERE id=?", d["plano_id"])
    # un plano suelto (sección Planos) se sigue pudiendo borrar, con sus archivos
    suelto = cliente.post("planos", {"nombre": "foto.png", "contenido": b64(imagen("PNG"))})["id"]
    archivo = cliente.sql("SELECT archivo FROM planos WHERE id=?", suelto)[0]["archivo"]
    cliente.delete(f"planos/{suelto}")
    assert not (planos.CARPETA / archivo).exists() and not (planos.CARPETA / archivo).with_suffix(".png").exists()


# --- ambientes ---

def test_ambientes_crear_listar_y_no_repetir(cliente):
    pid, otro = proyecto(cliente), proyecto(cliente, "Otra obra")
    a = cliente.post(f"incremental/proyectos/{pid}/ambientes", {"nombre": "Cocina", "codigo_ubicacion": "PB-01"})["id"]
    assert "Ya hay" in cliente.post(f"incremental/proyectos/{pid}/ambientes", {"nombre": "COCINA"}, 400)["error"]
    cliente.post(f"incremental/proyectos/{otro}/ambientes", {"nombre": "Cocina"})  # otro proyecto: permitido
    cliente.post(f"incremental/proyectos/{pid}/ambientes", {}, 400)
    lista = cliente.get(f"incremental/proyectos/{pid}/ambientes")
    assert [(x["id"], x["nombre"], x["codigo_ubicacion"], x["muebles"]) for x in lista] == [(a, "Cocina", "PB-01", 0)]


def test_asignar_ambiente_a_un_mueble(cliente):
    pid, otro = proyecto(cliente), proyecto(cliente, "Otra obra")
    d = subir(cliente, pid, (FIXTURES / "placard_v1.pdf").read_bytes())
    cliente.post(f"incremental/documentos/{d['id']}/procesar")
    instancias = cliente.get(f"incremental/proyectos/{pid}/instancias")
    placard = next(i for i in instancias if i["nombre"] == "Placard / ropero")
    # el ambiente leído del texto queda solo como sugerencia: no se asigna solo
    assert placard["ambientes_sugeridos"] == ["Dormitorio"] and placard["ambiente_id"] is None
    dorm = cliente.post(f"incremental/proyectos/{pid}/ambientes", {"nombre": "Dormitorio principal"})["id"]
    ajeno = cliente.post(f"incremental/proyectos/{otro}/ambientes", {"nombre": "Living"})["id"]
    cliente.post(f"incremental/instancias/{placard['id']}/ambiente", {"ambiente_id": ajeno}, 400)
    cliente.post(f"incremental/instancias/{placard['id']}/ambiente", {"ambiente_id": "abc"}, 400)
    cliente.post(f"incremental/instancias/{placard['id']}/ambiente", {"ambiente_id": dorm})
    cliente.post(f"incremental/instancias/{placard['id']}/ambiente", {"ambiente_id": dorm})  # sin cambio: sin evento
    assert cliente.get(f"incremental/proyectos/{pid}/ambientes")[0]["muebles"] == 1
    cliente.post(f"incremental/instancias/{placard['id']}/ambiente", {"ambiente_id": ""})  # quitar
    eventos = [e for e in cliente.get(f"incremental/proyectos/{pid}/eventos") if e["tipo"] == "instancia_ambiente"]
    assert [(e["antes"], e["despues"]) for e in reversed(eventos)] == [
        ({"ambiente_id": None}, {"ambiente_id": dorm}), ({"ambiente_id": dorm}, {"ambiente_id": None})]
    cliente.post(f"incremental/instancias/{placard['id']}/descartar")
    assert "ya no está activo" in cliente.post(f"incremental/instancias/{placard['id']}/ambiente",
                                               {"ambiente_id": dorm}, 400)["error"]


# --- historial ---

def test_historial_de_cambios_del_proyecto(cliente):
    pid = proyecto(cliente, "Casa Pérez")
    v1 = subir(cliente, pid, (FIXTURES / "placard_v1.pdf").read_bytes())
    subir(cliente, pid, (FIXTURES / "placard_v1.pdf").read_bytes())  # repetido: no deja evento
    v2 = subir(cliente, pid, (FIXTURES / "placard_v2.pdf").read_bytes(), reemplaza_documento_id=v1["id"])
    cliente.post(f"incremental/proyectos/{pid}/perfil", {"espesor": "16", "luz": "3", "retiro": "0", "fondo": "5,5"})
    cliente.post(f"incremental/proyectos/{pid}/estado", {"estado": "archivado"})
    cliente.post(f"incremental/proyectos/{pid}/estado", {"estado": "archivado"})  # sin cambio: sin evento
    assert tipos_de_eventos(cliente, pid) == ["proyecto_creado", "documento_subido", "documento_superado",
                                              "documento_nueva_version", "perfil_guardado", "proyecto_estado"]
    ev = {e["tipo"]: e for e in cliente.get(f"incremental/proyectos/{pid}/eventos")}
    assert ev["documento_superado"]["entidad_id"] == v1["id"]
    assert ev["documento_superado"]["despues"] == {"estado": "superado", "reemplazado_por": v2["id"]}
    assert ev["documento_nueva_version"]["despues"]["version"] == 2
    assert ev["perfil_guardado"]["antes"]["espesor"] == 18 and ev["perfil_guardado"]["despues"]["espesor"] == 16
    assert all(e["usuario"] == "local" for e in ev.values())
    con = sqlite3.connect(db.RUTA)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            con.execute("DELETE FROM eventos_cambio")
        with pytest.raises(sqlite3.IntegrityError):
            con.execute("UPDATE eventos_cambio SET tipo='otro'")
    finally:
        con.close()


def test_historial_de_decisiones_sobre_muebles(cliente):
    pid = proyecto(cliente)
    for nombre in ("placard_v1.pdf", "placard_v2.pdf"):  # dos documentos independientes: muebles parecidos
        d = subir(cliente, pid, (FIXTURES / nombre).read_bytes(), nombre)
        cliente.post(f"incremental/documentos/{d['id']}/procesar")
    candidatas = cliente.sql("SELECT * FROM posibles_coincidencias WHERE estado_revision='pendiente' ORDER BY id")
    assert len(candidatas) >= 2
    cliente.post(f"incremental/coincidencias/{candidatas[0]['id']}/resolver", {"decision": "fusionar"})
    restante = cliente.sql("SELECT * FROM posibles_coincidencias WHERE estado_revision='pendiente' ORDER BY id")[0]
    cliente.post(f"incremental/coincidencias/{restante['id']}/resolver", {"decision": "rechazar"})
    ev = {e["tipo"]: e for e in cliente.get(f"incremental/proyectos/{pid}/eventos")}
    fusion = ev["instancia_fusionada"]
    assert fusion["entidad_id"] == candidatas[0]["instancia_nueva_id"]
    assert fusion["despues"]["en_instancia"] == candidatas[0]["instancia_existente_id"]
    assert fusion["despues"]["razones"]  # el porqué de la decisión queda guardado
    assert ev["coincidencia_rechazada"]["entidad_id"] == restante["id"]


def test_pantalla_de_error_al_abrir_escapa_el_mensaje():
    html = aplicacion.pantalla_de_error("La base es <más nueva> & otra cosa")
    assert "&lt;más nueva&gt; &amp; otra" in html and "<más nueva>" not in html
