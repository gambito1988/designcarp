"""Rutas HTTP y persistencia para la interpretación visual opcional con Gemini.

La respuesta de IA se guarda inmutable en gemini_interpretaciones. Las decisiones humanas
(confirmar, corregir o descartar) se agregan en gemini_revisiones sin sobrescribir la propuesta
original, y nunca generan despieces ni liberan órdenes de fabricación por sí solas.
"""
import base64
import binascii
import hashlib
import json
import math
import os
import tempfile
from datetime import datetime
from pathlib import Path

from flask import Blueprint, jsonify, request

import incremental
import planos
from db import Error, db, fila, filas, insertar
from muebleia import eventos
from muebleia.ai import gemini_vision

rutas = Blueprint("gemini", __name__, url_prefix="/api/gemini")
TOLERANCIA_MM = 2.0


def _cuerpo():
    return request.get_json(silent=True) or {}


def _lectura_determinista(documento_id):
    medidas = filas(
        """SELECT m.nombre, m.valor_mm, m.valor_original, m.unidad_original, m.tipo_fuente, p.numero AS pagina
           FROM medidas m
           JOIN observaciones o ON o.id=m.observacion_id
           JOIN paginas p ON p.id=o.pagina_id
           WHERE p.documento_id=? AND o.vigente=1 AND m.valor_mm IS NOT NULL
           ORDER BY p.numero, m.id""",
        documento_id,
    )
    vistas = filas(
        """SELECT v.tipo, v.rotulo, v.codigo, p.numero AS pagina
           FROM vistas v
           JOIN paginas p ON p.id=v.pagina_id
           WHERE p.documento_id=? AND v.vigente=1
           ORDER BY p.numero, v.id""",
        documento_id,
    )
    return medidas, vistas


def comparar_con_lectura(interpretacion, documento_id):
    """Compara cotas y vistas propuestas por Gemini contra la lectura determinista guardada."""
    if not documento_id:
        return {"vinculado": False, "medidas_deterministas": 0, "vistas_deterministas": 0,
                "medidas": [], "vistas_solo_ia": [], "vistas_solo_local": []}
    medidas_det, vistas_det = _lectura_determinista(documento_id)
    propuestas = []
    dims = (interpretacion or {}).get("dimensiones_generales") or {}
    for campo in ("ancho_mm", "alto_mm", "profundidad_mm"):
        val = dims.get(campo)
        if val is not None:
            propuestas.append((campo, float(val)))
    for i, comp in enumerate((interpretacion or {}).get("componentes") or []):
        for campo in ("ancho_mm", "alto_mm", "profundidad_mm", "espesor_mm"):
            val = comp.get(campo)
            if val is not None:
                propuestas.append((f"componentes[{i}].{campo}", float(val)))

    comparacion_medidas = []
    for campo, val in propuestas:
        coincidencias = [m for m in medidas_det if abs(float(m["valor_mm"]) - val) <= TOLERANCIA_MM]
        if not medidas_det:
            estado = "sin_lectura_local"
            mejor = None
        elif coincidencias:
            mejor = min(coincidencias, key=lambda m: abs(float(m["valor_mm"]) - val))
            estado = "coincide"
        else:
            mejor = min(medidas_det, key=lambda m: abs(float(m["valor_mm"]) - val))
            estado = "difiere"
        comparacion_medidas.append({
            "campo": campo,
            "valor_ia_mm": val,
            "estado": estado,
            "valor_local_mm": float(mejor["valor_mm"]) if mejor else None,
            "diferencia_mm": round(val - float(mejor["valor_mm"]), 1) if mejor else None,
            "fuente_local": mejor["tipo_fuente"] if mejor else None,
            "pagina_local": mejor["pagina"] if mejor else None,
        })

    clave_vista = lambda v: (str(v.get("tipo") or "").strip().lower(), int(v.get("pagina") or 0))
    ia_vistas = {clave_vista(v) for v in (interpretacion or {}).get("vistas") or []}
    loc_vistas = {clave_vista(v) for v in vistas_det}
    return {
        "vinculado": True,
        "tolerancia_mm": TOLERANCIA_MM,
        "medidas_deterministas": len(medidas_det),
        "vistas_deterministas": len(vistas_det),
        "medidas": comparacion_medidas,
        "vistas_solo_ia": [{"tipo": t, "pagina": p} for t, p in sorted(ia_vistas - loc_vistas)],
        "vistas_solo_local": [{"tipo": t, "pagina": p} for t, p in sorted(loc_vistas - ia_vistas)],
    }


def _revisiones_vigentes(interpretacion_id):
    todas = filas(
        "SELECT * FROM gemini_revisiones WHERE interpretacion_id=? ORDER BY id ASC",
        interpretacion_id,
    )
    vigentes = {}
    for r in todas:
        vigentes[r["campo"]] = r
    return vigentes


def _serializar(interp_row):
    interpretacion = json.loads(interp_row["interpretacion_json"])
    pendientes = json.loads(interp_row["medidas_pendientes_json"])
    doc_id = interp_row["documento_id"]
    comparacion = (comparar_con_lectura(interpretacion, doc_id) if doc_id
                   else json.loads(interp_row["comparacion_json"] or "{}"))
    vigentes = _revisiones_vigentes(interp_row["id"])
    resumen = {"total": len(pendientes), "confirmadas": 0, "corregidas": 0, "descartadas": 0, "pendientes": 0}
    for m in pendientes:
        rev = vigentes.get(m["campo"])
        if not rev:
            resumen["pendientes"] += 1
        elif rev["decision"] == "confirmar":
            resumen["confirmadas"] += 1
        elif rev["decision"] == "corregir":
            resumen["corregidas"] += 1
        elif rev["decision"] == "descartar":
            resumen["descartadas"] += 1
    return {
        "id": interp_row["id"],
        "proyecto_id": interp_row["proyecto_id"],
        "documento_id": doc_id,
        "nombre_archivo": interp_row["nombre_archivo"],
        "hash_sha256": interp_row["hash_sha256"],
        "proveedor": interp_row["proveedor"],
        "modelo": interp_row["modelo"],
        "creado": interp_row["creado"],
        "interpretacion": interpretacion,
        "medidas_pendientes": pendientes,
        "comparacion": comparacion,
        "revisiones": vigentes,
        "resumen_revision": resumen,
        "estado_revision": "pendiente" if resumen["pendientes"] else "revisada",
        "puede_generar_despiece": False,
    }


def _resolver_documento(documento_id, proyecto_id):
    doc = fila(
        """SELECT d.*, p.archivo FROM documentos d
           LEFT JOIN planos p ON p.id=d.plano_id_legacy
           WHERE d.id=?""",
        documento_id,
    )
    if proyecto_id is not None and int(proyecto_id) != doc["proyecto_id"]:
        raise Error("Ese documento no pertenece al proyecto seleccionado.")
    if not doc["archivo"]:
        raise Error("Ese documento no tiene un archivo local asociado.")
    ruta_pdf = planos.CARPETA / doc["archivo"]
    formato = (doc.get("formato_original") or "pdf").lower()
    ruta_elegida = ruta_pdf
    if formato in ("png", "jpg", "jpeg"):
        candidata = ruta_pdf.with_suffix("." + ("jpg" if formato == "jpeg" else formato))
        if candidata.is_file():
            ruta_elegida = candidata
    if not ruta_elegida.is_file():
        raise Error("No se encontró el archivo del documento en la carpeta 'planos'.")
    datos = ruta_elegida.read_bytes()
    return doc, datos, doc["nombre_original"], Path(ruta_elegida).suffix.lower()


@rutas.get("/configuracion")
def configuracion():
    return jsonify(gemini_vision.estado())


@rutas.get("/proyectos/<int:proyecto_id>")
def listar_proyecto(proyecto_id):
    fila("SELECT id FROM proyectos WHERE id=?", proyecto_id)
    registros = filas(
        "SELECT * FROM gemini_interpretaciones WHERE proyecto_id=? ORDER BY id DESC",
        proyecto_id,
    )
    return jsonify([_serializar(r) for r in registros])


@rutas.post("/interpretar")
def interpretar():
    """Interpreta un archivo puntual o un documento existente del proyecto con consentimiento explícito."""
    f = _cuerpo()
    if f.get("consentimiento") is not True:
        raise Error("Confirmá que aceptás enviar este plano a Google Gemini.")

    proyecto_id = f.get("proyecto_id")
    documento_id = f.get("documento_id")
    temporal = None
    doc = None

    try:
        if documento_id:
            documento_id = int(documento_id)
            doc, datos_archivo, nombre, extension = _resolver_documento(documento_id, proyecto_id)
            proyecto_id = doc["proyecto_id"]
            if extension not in gemini_vision.TIPOS_ARCHIVO:
                raise Error("Formato no admitido. Usá PDF, PNG, JPG o WEBP.")
            if not datos_archivo or len(datos_archivo) > gemini_vision.TAMANO_MAXIMO:
                raise Error("El documento está vacío o supera el límite de 15 MB para Gemini.")
        else:
            if proyecto_id is not None:
                proyecto_id = int(proyecto_id)
                fila("SELECT id FROM proyectos WHERE id=?", proyecto_id)
            nombre = os.path.basename(str(f.get("nombre") or "plano.pdf"))
            extension = os.path.splitext(nombre)[1].lower()
            if extension not in gemini_vision.TIPOS_ARCHIVO:
                raise Error("Formato no admitido. Usá PDF, PNG, JPG o WEBP.")
            contenido = f.get("contenido")
            if not isinstance(contenido, str) or len(contenido) > 21 * 1024 * 1024:
                raise Error("El archivo está vacío o supera el límite permitido.")
            try:
                datos_archivo = base64.b64decode(contenido, validate=True)
            except (binascii.Error, ValueError):
                raise Error("El archivo recibido no tiene una codificación válida.")
            if not datos_archivo or len(datos_archivo) > gemini_vision.TAMANO_MAXIMO:
                raise Error("El archivo está vacío o supera el límite de 15 MB.")

        mime_real = gemini_vision.detectar_tipo_archivo(datos_archivo)
        if not mime_real:
            raise Error("El contenido del archivo no es un PDF, PNG, JPG o WEBP válido.")
        if mime_real != gemini_vision.TIPOS_ARCHIVO[extension]:
            raise Error("La extensión del archivo no coincide con su contenido real.")

        with tempfile.NamedTemporaryFile(prefix="designcarp-gemini-", suffix=extension, delete=False) as tmp:
            temporal = tmp.name
            tmp.write(datos_archivo)
        resultado = gemini_vision.interpretar_plano(temporal, consentimiento_explicito=True)

        if proyecto_id is not None:
            comparacion = comparar_con_lectura(resultado["interpretacion"], documento_id)
            ahora = datetime.now().isoformat(timespec="seconds")
            digest = hashlib.sha256(datos_archivo).hexdigest()
            interp_id = insertar(
                "gemini_interpretaciones",
                proyecto_id=proyecto_id,
                documento_id=documento_id,
                nombre_archivo=nombre,
                hash_sha256=digest,
                proveedor=resultado["proveedor"],
                modelo=resultado["modelo"],
                interpretacion_json=json.dumps(resultado["interpretacion"], ensure_ascii=False),
                medidas_pendientes_json=json.dumps(resultado["medidas_pendientes"], ensure_ascii=False),
                comparacion_json=json.dumps(comparacion, ensure_ascii=False),
                usuario=eventos.USUARIO,
                creado=ahora,
            )
            eventos.registrar(
                proyecto_id, "gemini_interpretacion", interp_id, "gemini_interpretado",
                {},
                {"documento_id": documento_id, "archivo": nombre, "modelo": resultado["modelo"],
                 "medidas": len(resultado["medidas_pendientes"])},
            )
            db().commit()
            guardada = fila("SELECT * FROM gemini_interpretaciones WHERE id=?", interp_id)
            return jsonify(_serializar(guardada))

        return jsonify({**resultado, "nombre_archivo": nombre, "documento_id": None,
                        "comparacion": {"vinculado": False, "medidas": [], "vistas_solo_ia": [],
                                        "vistas_solo_local": []},
                        "revisiones": {}})
    finally:
        if temporal and os.path.exists(temporal):
            os.remove(temporal)


@rutas.post("/interpretaciones/<int:interp_id>/revisar")
def revisar_medida(interp_id):
    interp = fila("SELECT * FROM gemini_interpretaciones WHERE id=?", interp_id)
    pendientes = {m["campo"]: m for m in json.loads(interp["medidas_pendientes_json"])}
    f = _cuerpo()
    campo = str(f.get("campo") or "").strip()
    if campo not in pendientes:
        raise Error("Ese campo no pertenece a esta interpretación.")
    decision = str(f.get("decision") or "").strip()
    if decision not in ("confirmar", "corregir", "descartar"):
        raise Error("Decisión no válida: usá confirmar, corregir o descartar.")
    motivo = str(f.get("motivo") or "").strip()[:400]
    valor_ia = pendientes[campo].get("valor_mm")

    if decision == "descartar":
        valor_conf = None
    else:
        crudo = valor_ia if (decision == "confirmar" and f.get("valor_mm") in (None, "")) else f.get("valor_mm")
        if crudo is None or isinstance(crudo, bool):
            raise Error("Indicá un valor en mm válido para confirmar o corregir esta medida.")
        try:
            valor_conf = float(str(crudo).replace(",", "."))
        except ValueError:
            raise Error("Indicá un valor numérico válido en mm.")
        if not math.isfinite(valor_conf) or not 0 < valor_conf <= 100000:
            raise Error("La medida tiene que ser mayor que 0 y hasta 100000 mm.")
        if decision == "corregir" and not motivo:
            raise Error("Indicá el motivo de la corrección.")

    anterior = _revisiones_vigentes(interp_id).get(campo)
    ahora = datetime.now().isoformat(timespec="seconds")
    rev_id = insertar(
        "gemini_revisiones",
        interpretacion_id=interp_id,
        campo=campo,
        valor_ia_mm=valor_ia,
        decision=decision,
        valor_confirmado_mm=valor_conf,
        motivo=motivo,
        usuario=eventos.USUARIO,
        creado=ahora,
    )
    eventos.registrar(
        interp["proyecto_id"], "gemini_revision", rev_id, "gemini_medida_revisada",
        {"campo": campo, "decision": anterior["decision"], "valor_mm": anterior["valor_confirmado_mm"]}
        if anterior else {"campo": campo, "estado": "pendiente", "valor_ia_mm": valor_ia},
        {"interpretacion_id": interp_id, "campo": campo, "decision": decision,
         "valor_mm": valor_conf, "motivo": motivo},
    )
    db().commit()
    return jsonify(_serializar(interp))


@rutas.post("/interpretaciones/<int:interp_id>/aplicar-editor")
def aplicar_al_editor(interp_id):
    """Pasa al editor 2D las medidas revisadas (confirmadas o corregidas) de una interpretación Gemini.

    Nunca aplica medidas pendientes ni descartadas: reutiliza incremental.aplicar_correcciones() para
    conservar trazabilidad, validación y versionado de recetas.
    """
    interp = fila("SELECT * FROM gemini_interpretaciones WHERE id=?", interp_id)
    f = _cuerpo()
    try:
        instancia_id = int(f.get("instancia_id"))
    except (TypeError, ValueError):
        raise Error("Elegí un mueble válido del proyecto.")
    inst = fila("SELECT * FROM muebles_instancias WHERE id=?", instancia_id)
    if inst["proyecto_id"] != interp["proyecto_id"]:
        raise Error("Ese mueble no pertenece al proyecto de esta interpretación.")

    vigentes = _revisiones_vigentes(interp_id)
    aprobadas = {k: v["valor_confirmado_mm"] for k, v in vigentes.items()
                 if v["decision"] in ("confirmar", "corregir") and v["valor_confirmado_mm"] is not None}
    if not aprobadas:
        raise Error("No hay medidas confirmadas ni corregidas para aplicar. Revisalas primero.")

    filtro = set(f["campos"]) if isinstance(f.get("campos"), list) and f["campos"] else None
    _, _, _, plano, _ = incremental._estado_editor(instancia_id)
    modulos = plano.get("modulos") or []
    modulo_param = f.get("modulo")
    if modulo_param is None or modulo_param == "":
        modulo_idx = 0
    else:
        try:
            modulo_idx = int(modulo_param)
        except (TypeError, ValueError):
            raise Error("El número de módulo no es válido.")

    cambios = {}
    if "profundidad_mm" in aprobadas and (filtro is None or "profundidad_mm" in filtro):
        cambios["profundidad"] = aprobadas["profundidad_mm"]
    necesita_modulo = [c for c in ("ancho_mm", "alto_mm") if c in aprobadas and (filtro is None or c in filtro)]
    if necesita_modulo:
        if not modulos:
            raise Error("El mueble no tiene módulos detectados para asignar ancho o alto.")
        if (modulo_param is None or modulo_param == "") and len(modulos) > 1:
            raise Error("Este mueble tiene varios módulos: indicá a cuál aplicar ancho o alto.")
        if not 0 <= modulo_idx < len(modulos):
            raise Error(f"El módulo indicado no existe (hay {len(modulos)}).")
        if "ancho_mm" in necesita_modulo:
            cambios[f"modulos.{modulo_idx}.ancho"] = aprobadas["ancho_mm"]
        if "alto_mm" in necesita_modulo:
            cambios[f"modulos.{modulo_idx}.alto"] = aprobadas["alto_mm"]

    if not cambios:
        raise Error("Ninguna de las medidas generales (ancho, alto o profundidad) está confirmada o corregida.")

    motivo_extra = str(f.get("motivo") or "").strip()[:200]
    motivo = f"Gemini #{interp_id}" + (f": {motivo_extra}" if motivo_extra else " (medidas revisadas)")
    resultado = incremental.aplicar_correcciones(instancia_id, cambios, motivo)
    eventos.registrar(
        interp["proyecto_id"], "gemini_interpretacion", interp_id, "gemini_aplicado_editor",
        {},
        {"instancia_id": instancia_id, "cambios": cambios, "receta_version_id": resultado["id"],
         "version": resultado["version"]},
    )
    db().commit()
    return jsonify({**resultado, "cambios_aplicados": cambios, "instancia_id": instancia_id})
