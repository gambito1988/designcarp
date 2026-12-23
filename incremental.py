"""MuebleIA: proyectos, documentos y reconocimiento incremental (Fases 1-6).

No reemplaza nada de recetas.py/muebles.py/planos.py/desarme.py/geometria.py: los consume
sin tocarlos. Cada plano subido se guarda igual que antes (tabla 'planos', carpeta
'planos'); lo nuevo es agruparlo en un proyecto, detectar si ya se había subido (hash del
archivo), reprocesar solo lo que cambió (hash por página), proponer coincidencias entre
muebles del mismo proyecto para que una persona las revise — nunca se fusionan solas — y,
una vez confirmada una instancia, generar su despiece en borrador reutilizando
geometria.leer + desarme.desarmar tal cual existen, sin reescribirlos.
"""
import hashlib
import json
import uuid
from datetime import date, datetime

from flask import Blueprint, jsonify, request

import desarme
import geometria
import normalizador
from db import Error, actualizar, config, db, fila, filas, insertar, numero, texto
from detector import analizar
from muebleia import eventos, ocr
from muebleia.pdf import pagina as lectura_pdf
from muebleia.recognition import asociar
from muebleia.recognition import vistas as reconocer_vistas
from planos import CANDADO, CARPETA, borrar_archivos, cotas, guardar_archivos, pagina_de, preparar, texto_de

rutas = Blueprint("incremental", __name__, url_prefix="/api/incremental")
VERSION_MOTOR = "1.2.0"  # 1.1.0: lectura de página (Fase 2); 1.2.0: vistas y asociación entre vistas (Fase 3)
# Perfil constructivo por defecto cuando el proyecto no tiene uno propio (ver perfil_de()).
# espesor/luz/retiro en mm; fondo en décimas de mm (el mismo /10 que ya usa desarme.ver()).
PERFIL_DEFAULT = {"espesor": 18, "luz": 3, "retiro": 0, "fondo": 30}


def cuerpo():
    return request.get_json(silent=True) or {}


def _pesos():
    """Puntaje mínimo y pesos de generar_candidatos(), configurables sin tocar código
    (tabla 'config', mismo mecanismo que el resto de los ajustes de la app)."""
    c = config()
    return {k: int(c.get(k, v)) for k, v in {
        "incremental_puntaje_minimo": 40, "incremental_peso_fingerprint": 50, "incremental_peso_ambiente": 15,
        "incremental_peso_tipo": 15, "incremental_peso_dimension_cerca": 7, "incremental_peso_dimension_lejos": 10,
    }.items()}


def registrar_proyecto(nombre, cliente_id=None):
    nombre = texto(nombre, "nombre")
    pid = insertar("proyectos", nombre=nombre, cliente_id=cliente_id, estado="activo",
                   creado=date.today().isoformat())
    eventos.registrar(pid, "proyecto", pid, "proyecto_creado", despues={"nombre": nombre, "cliente_id": cliente_id})
    db().commit()
    return {"id": pid}


def registrar_documento(proyecto_id, contenido, nombre_original, reemplaza_documento_id=None):
    """Guarda un PDF, JPG o PNG en el proyecto. El hash es el del archivo TAL COMO LLEGÓ (no el del PDF
    derivado de una imagen, que cambia en cada conversión), así que subir dos veces la misma foto
    también se detecta como repetida."""
    fila("SELECT id FROM proyectos WHERE id=?", proyecto_id)  # valida que exista
    hash_sha256 = hashlib.sha256(contenido).hexdigest()
    existente = filas("SELECT id FROM documentos WHERE proyecto_id=? AND hash_sha256=?", proyecto_id, hash_sha256)
    if existente:
        return {"id": existente[0]["id"], "duplicado": True}
    pdf, original, formato, paginas_total, metadatos = preparar(contenido)
    # Todas las validaciones que pueden fallar se hacen antes de crear el archivo
    # y la fila legacy. Así una referencia de versión inválida no deja residuos.
    anterior, version, cadena_id = None, 1, 0
    if reemplaza_documento_id:
        anterior = fila("SELECT * FROM documentos WHERE id=? AND proyecto_id=?", reemplaza_documento_id, proyecto_id)
        if anterior["estado"] == "superado":
            raise Error("Ese plano ya tiene una versión más nueva: elegí la última versión para reemplazarla.")
        version, cadena_id = anterior["version_documento"] + 1, anterior["cadena_id"]
    nombre = str(nombre_original)[:150]
    archivo = guardar_archivos(pdf, original, formato)
    try:
        plano_id = insertar("planos", nombre=nombre, archivo=archivo, paginas=paginas_total,
                            subido=date.today().isoformat())
        did = insertar("documentos", proyecto_id=proyecto_id, plano_id_legacy=plano_id,
                       nombre_original=nombre, hash_sha256=hash_sha256, tamano_bytes=len(contenido),
                       version_documento=version, cadena_id=cadena_id, reemplaza_documento_id=reemplaza_documento_id,
                       estado="activo", subido=date.today().isoformat(), formato_original=formato,
                       metadatos_json=json.dumps(metadatos, ensure_ascii=False))
        if not cadena_id:  # primer documento de una cadena: la cadena es él mismo
            actualizar("documentos", did, cadena_id=did)
        descripcion = {"nombre": nombre, "version": version, "formato": formato, "paginas": paginas_total,
                       "sha256": hash_sha256, "bytes": len(contenido)}
        if anterior:
            actualizar("documentos", anterior["id"], estado="superado")
            eventos.registrar(proyecto_id, "documento", anterior["id"], "documento_superado",
                              {"estado": anterior["estado"]}, {"estado": "superado", "reemplazado_por": did})
            eventos.registrar(proyecto_id, "documento", did, "documento_nueva_version",
                              {"documento_anterior": anterior["id"]}, descripcion)
        else:
            eventos.registrar(proyecto_id, "documento", did, "documento_subido", despues=descripcion)
        db().commit()
    except Exception:
        db().rollback()
        borrar_archivos(archivo)
        raise
    return {"id": did, "duplicado": False, "plano_id": plano_id}


def huella_pagina(pagina, texto_pagina, cotas_pagina):
    """Huella de contenido visible, no solo de texto.

    El texto y las cotas detectadas no cambian cuando se modifica únicamente una línea,
    una división o una puerta del dibujo. Se suma un render pequeño de la página para
    que esas revisiones sigan entrando al análisis incremental.
    """
    mapa = pagina.render(scale=0.5)
    try:
        visual = bytes(mapa.buffer)
        dimensiones = f"{mapa.width}x{mapa.height}x{mapa.stride}".encode()
    finally:
        mapa.close()
    h = hashlib.sha256()
    h.update(texto_pagina.encode("utf-8"))
    h.update(repr(cotas_pagina).encode("utf-8"))
    h.update(dimensiones)
    h.update(visual)
    return h.hexdigest()


def extraer_paginas(documento_id):
    """Crea una fila en 'paginas' por cada página del PDF que todavía no tenga una (idempotente)."""
    d = fila("SELECT * FROM documentos WHERE id=?", documento_id)
    plano = fila("SELECT * FROM planos WHERE id=?", d["plano_id_legacy"])
    existentes = {p["numero"] for p in filas("SELECT numero FROM paginas WHERE documento_id=?", documento_id)}
    for n in range(1, plano["paginas"] + 1):
        if n in existentes:
            continue
        texto_pagina, cotas_pagina, hash_contenido = pagina_de(
            plano["id"], n,
            lambda p: (texto_de(p), cotas(p), huella_pagina(p, texto_de(p), cotas(p)))
        )
        insertar("paginas", documento_id=documento_id, numero=n, hash_contenido=hash_contenido,
                 texto_extraido=texto_pagina, estado_procesamiento="pendiente", procesado=None)
    db().commit()
    return filas("SELECT * FROM paginas WHERE documento_id=? ORDER BY numero", documento_id)


def heredar_analisis(pagina_id, pagina_anterior_id, procesamiento_id, mapa_vistas=None):
    """Copia la evidencia de una página idéntica a la nueva versión.

    No se vuelve a reconocer nada: las evidencias siguen apuntando a la página fuente
    original, pero la nueva página queda vinculada a las mismas instancias y se puede
    revisar como parte de la versión actual del documento.
    """
    anterior = fila("SELECT * FROM paginas WHERE id=?", pagina_anterior_id)
    actualizar("paginas", pagina_id, **{k: anterior[k] for k in COLUMNAS_LECTURA})
    vistas = {}
    for vista in filas("SELECT * FROM vistas WHERE pagina_id=? ORDER BY id", pagina_anterior_id):
        # la vista se copia entera, con su corrección y su estado de revisión
        vistas[vista["id"]] = insertar(
            "vistas", **{k: vista[k] for k in vista if k not in ("id", "pagina_id", "creado")},
            pagina_id=pagina_id, creado=datetime.now().isoformat())
        for v in filas("SELECT * FROM vistas_instancias WHERE vista_id=? ORDER BY id", vista["id"]):
            insertar("vistas_instancias", instancia_id=v["instancia_id"], vista_id=vistas[vista["id"]],
                     relacion=v["relacion"], asociacion_id=None, estado_revision=v["estado_revision"],
                     creado=datetime.now().isoformat())
    if mapa_vistas is not None:
        mapa_vistas.update(vistas)
    cantidad = 0
    for observacion in filas("SELECT * FROM observaciones WHERE pagina_id=? ORDER BY id", pagina_anterior_id):
        oid = insertar(
            "observaciones", pagina_id=pagina_id, vista_id=vistas.get(observacion["vista_id"]),
            instancia_id=observacion["instancia_id"], tipo=observacion["tipo"],
            valor_json=observacion["valor_json"], bounding_box=observacion["bounding_box"],
            confianza=observacion["confianza"], origen=observacion["origen"],
            procesamiento_id=procesamiento_id, creado=datetime.now().isoformat())
        nuevas_evidencias = {}
        for evidencia in filas("SELECT * FROM evidencias WHERE observacion_id=? ORDER BY id", observacion["id"]):
            nuevas_evidencias[evidencia["id"]] = insertar(
                "evidencias", observacion_id=oid, documento_id=evidencia["documento_id"],
                pagina_id=evidencia["pagina_id"], metodo=evidencia["metodo"],
                bounding_box=evidencia["bounding_box"], valor_original=evidencia["valor_original"],
                confianza=evidencia["confianza"], bbox_pdf=evidencia["bbox_pdf"], creado=datetime.now().isoformat())
        for m in filas("SELECT * FROM medidas WHERE observacion_id=? ORDER BY id", observacion["id"]):
            # la medida se copia con su estado de revisión: si alguien ya la revisó, sigue revisada
            insertar("medidas", **{**{k: m[k] for k in m if k not in ("id", "observacion_id", "evidencia_id", "creado")},
                                   "observacion_id": oid, "evidencia_id": nuevas_evidencias.get(m["evidencia_id"]),
                                   "creado": datetime.now().isoformat()})
        cantidad += 1
    return cantidad


def clasificar_paginas(documento_id):
    """numero -> nueva|igual|modificada|eliminada, comparando con el documento que reemplaza (si hay)."""
    d = fila("SELECT * FROM documentos WHERE id=?", documento_id)
    actuales = {p["numero"]: p for p in filas("SELECT * FROM paginas WHERE documento_id=?", documento_id)}
    anterior_id = d["reemplaza_documento_id"]
    anteriores = ({p["numero"]: p for p in filas("SELECT * FROM paginas WHERE documento_id=?", anterior_id)}
                  if anterior_id else {})
    clasificacion = {}
    for n, p in actuales.items():
        if n not in anteriores:
            clasificacion[n] = "nueva"
        elif p["hash_contenido"] == anteriores[n]["hash_contenido"]:
            clasificacion[n] = "igual"
        else:
            clasificacion[n] = "modificada"
    for n in anteriores:
        if n not in actuales:
            clasificacion[n] = "eliminada"
    return clasificacion


def _bucket(mm):
    return "sin-medida" if not mm else str(50 * round(mm / 50))


def fingerprint_de(tipo, ambiente, ancho=None, alto=None, prof=None, proyecto_id=None):
    """Determinista, sin IA: mismo proyecto + tipo + ambiente + medidas redondeadas a 50 mm."""
    partes = "|".join([str(proyecto_id or ""), (tipo or "").strip().lower(), (ambiente or "").strip().lower(),
                       _bucket(ancho), _bucket(alto), _bucket(prof)])
    return hashlib.sha256(partes.encode()).hexdigest()


def _instancia_de(proyecto_id, tipo, ambiente, ancho=None, alto=None, prof=None, nombre=""):
    """Crea siempre una instancia nueva: nunca se fusiona sola, ni siquiera con fingerprint exacto.

    Que dos instancias terminen con el mismo fingerprint es justamente lo que generar_candidatos()
    usa para proponerlas como coincidencia — la fusión queda para una revisión humana explícita."""
    fp = fingerprint_de(tipo, ambiente, ancho, alto, prof, proyecto_id)
    ahora = datetime.now().isoformat()
    return insertar("muebles_instancias", proyecto_id=proyecto_id, nombre=nombre[:150], fingerprint=fp,
                    estado="borrador", creado=ahora, actualizado=ahora)


def _atributos(instancia_id):
    """Junta ambiente/tipo/medidas de las observaciones ya vinculadas a esta instancia."""
    ambiente = tipo_mueble = None
    dims = {}
    for o in filas("SELECT tipo, valor_json FROM observaciones WHERE instancia_id=?", instancia_id):
        v = json.loads(o["valor_json"])
        if o["tipo"] == "ambiente":
            ambiente = v
        elif o["tipo"] == "mueble_detectado" and not tipo_mueble:
            tipo_mueble = v.get("tipo")
        elif o["tipo"] == "cuerpo_geometria":
            dims.setdefault("ancho", v.get("ancho"))
            dims.setdefault("alto", v.get("alto"))
        elif o["tipo"] == "dimension" and v.get("nombre") == "profundidad":
            dims.setdefault("prof", v.get("mm"))
    return ambiente, tipo_mueble, dims


def _puntuar(a, b, pesos):
    """Puntaje 0-100 explicable: cada término queda en las razones, nunca se fusiona solo."""
    amb_a, tipo_a, dim_a = _atributos(a["id"])
    amb_b, tipo_b, dim_b = _atributos(b["id"])
    razones, puntaje = [], 0
    if a["fingerprint"] == b["fingerprint"]:
        puntaje += pesos["incremental_peso_fingerprint"]
        razones.append("mismo fingerprint")
    if amb_a and amb_a == amb_b:
        puntaje += pesos["incremental_peso_ambiente"]
        razones.append(f"mismo ambiente ({amb_a})")
    if tipo_a and tipo_a == tipo_b:
        puntaje += pesos["incremental_peso_tipo"]
        razones.append(f"mismo tipo ({tipo_a})")
    for campo in ("ancho", "alto", "prof"):
        da, dbb = dim_a.get(campo), dim_b.get(campo)
        if da and dbb:
            delta = abs(da - dbb)
            if delta <= 20:
                puntaje += pesos["incremental_peso_dimension_cerca"]
                razones.append(f"{campo} similar (±{delta} mm)")
            elif delta > 100:
                puntaje -= pesos["incremental_peso_dimension_lejos"]
                razones.append(f"{campo} muy distinto ({delta} mm de diferencia)")
    return max(puntaje, 0), razones


def generar_candidatos(instancia_id):
    """Propone coincidencias dentro del mismo proyecto; queda pendiente de revisión humana.

    El puntaje mínimo y los pesos de cada criterio salen de _pesos() (tabla 'config'): se
    pueden ajustar sin tocar código, y cada corrida usa los valores vigentes en ese momento."""
    pesos = _pesos()
    nueva = fila("SELECT * FROM muebles_instancias WHERE id=?", instancia_id)
    creadas = []
    for otra in filas("""SELECT * FROM muebles_instancias WHERE proyecto_id=? AND id<>?
                         AND estado NOT IN ('fusionada', 'descartada')""", nueva["proyecto_id"], instancia_id):
        ya = filas("""SELECT id FROM posibles_coincidencias WHERE
                      (instancia_nueva_id=? AND instancia_existente_id=?) OR
                      (instancia_nueva_id=? AND instancia_existente_id=?)""",
                   instancia_id, otra["id"], otra["id"], instancia_id)
        if ya:
            continue
        puntaje, razones = _puntuar(nueva, otra, pesos)
        if puntaje >= pesos["incremental_puntaje_minimo"]:
            creadas.append(insertar("posibles_coincidencias", instancia_nueva_id=instancia_id,
                                    instancia_existente_id=otra["id"], puntaje=puntaje,
                                    razones_json=json.dumps(razones), estado_revision="pendiente",
                                    creado=datetime.now().isoformat()))
    db().commit()
    return creadas


def _fusionar(nueva_id, existente_id):
    """Fusión EXPLÍCITA por decisión humana (ver /coincidencias/<id>/resolver): nunca automática.

    La instancia disuelta no se borra (se marca 'fusionada', queda trazable); sus
    observaciones pasan a la que sobrevive, y cualquier otra coincidencia pendiente que
    la involucraba queda resuelta automáticamente, porque ya no tiene sentido revisarla."""
    db().execute("UPDATE observaciones SET instancia_id=? WHERE instancia_id=?", (existente_id, nueva_id))
    ahora = datetime.now().isoformat()
    actualizar("muebles_instancias", nueva_id, estado="fusionada", actualizado=ahora)
    db().execute("""UPDATE posibles_coincidencias SET estado_revision='resuelta_por_fusion', revisado=?
                    WHERE estado_revision='pendiente' AND (instancia_nueva_id=? OR instancia_existente_id=?)""",
                 (ahora, nueva_id, nueva_id))


def _origen_geometria(instancia_id):
    """(plano_id, número de página) de donde salió esta instancia, si vino de geometria.leer()."""
    obs = filas("""SELECT pagina_id FROM observaciones WHERE instancia_id=? AND tipo='cuerpo_geometria'
                  ORDER BY id LIMIT 1""", instancia_id)
    if not obs:
        return None
    pagina = fila("SELECT * FROM paginas WHERE id=?", obs[0]["pagina_id"])
    documento = fila("SELECT * FROM documentos WHERE id=?", pagina["documento_id"])
    return documento["plano_id_legacy"], pagina["numero"]


def perfil_de(proyecto_id):
    """El perfil constructivo más reciente del proyecto, o el default de desarme.py si no cargó uno."""
    propio = filas("SELECT * FROM perfiles_constructivos WHERE proyecto_id=? ORDER BY id DESC LIMIT 1", proyecto_id)
    p = propio[0] if propio else PERFIL_DEFAULT
    return {"espesor": p["espesor"], "luz": p["luz"], "retiro": p["retiro"], "fondo": p["fondo"] / 10}


def confirmar_instancia(instancia_id, opciones=None):
    """Genera una versión de despiece en borrador para una instancia reconocida por geometría,
    reutilizando geometria.leer()/desarme.desarmar() sin cambiarlos — no reinterpreta a mano lo
    que ya se leyó del plano. No hay despiece automático para lo detectado solo por texto
    (mueble_detectado): ahí no hay medidas leídas, y adivinarlas violaría el principio de no
    inventar lo que no está en el plano.

    Nunca pisa una versión anterior: cada llamada agrega una fila nueva en 'recetas_versiones'
    (version = siguiente), así que el historial de despieces de esta instancia queda completo."""
    origen = _origen_geometria(instancia_id)
    if not origen:
        raise Error("Esta instancia no viene de un cuerpo reconocido por geometría (dibujo vectorial): "
                     "no hay medidas leídas para generar un despiece automático. Usá una receta manualmente.")
    plano_id, numero_pagina = origen
    instancia = fila("SELECT * FROM muebles_instancias WHERE id=?", instancia_id)
    perfil = {**perfil_de(instancia["proyecto_id"]), **(opciones or {})}
    plano = fila("SELECT * FROM planos WHERE id=?", plano_id)
    marcadas = pagina_de(plano_id, numero_pagina, cotas)
    with CANDADO:
        lectura = geometria.leer(CARPETA / plano["archivo"], numero_pagina, marcadas)
    resultado = desarme.desarmar(lectura, perfil["espesor"], None, perfil["luz"], perfil["retiro"], perfil["fondo"])
    siguiente = fila("SELECT COALESCE(MAX(version), 0) AS v FROM recetas_versiones WHERE instancia_id=?",
                     instancia_id)["v"] + 1
    vid = insertar("recetas_versiones", instancia_id=instancia_id, version=siguiente,
                   parametros_json=json.dumps(perfil),
                   despiece_json=json.dumps({"piezas": resultado["piezas"], "herrajes": resultado["herrajes"],
                                             "avisos": resultado["avisos"], "profundidad": resultado["profundidad"]}),
                   estado="borrador", motivo="generado desde el plano (geometría)", creado=datetime.now().isoformat())
    actualizar("muebles_instancias", instancia_id, estado="confirmada", actualizado=datetime.now().isoformat())
    eventos.registrar(instancia["proyecto_id"], "instancia", instancia_id, "despiece_generado",
                      {"estado": instancia["estado"]}, {"estado": "confirmada", "version": siguiente, "perfil": perfil})
    db().commit()
    return {"id": vid, "version": siguiente}


def _vincular_instancia(proyecto_id, observacion, ambiente, resumen):
    """Si la observación describe un mueble, crea su instancia y busca posibles coincidencias."""
    if observacion["tipo"] == "mueble_detectado":
        iid = _instancia_de(proyecto_id, observacion["valor"]["tipo"], ambiente,
                            nombre=observacion["valor"]["tipo"])
    elif observacion["tipo"] == "cuerpo_geometria":
        iid = _instancia_de(proyecto_id, observacion["valor"]["nombre"], ambiente,
                            observacion["valor"].get("ancho"), observacion["valor"].get("alto"),
                            nombre=observacion["valor"]["nombre"])
    else:
        return None
    resumen["instancias_nuevas"] += 1
    resumen["candidatos"] += len(generar_candidatos(iid))
    return iid


COLUMNAS_LECTURA = ("tipo_contenido", "ancho_pt", "alto_pt", "transformacion_json", "metricas_json", "ocr_json",
                    "texto_ocr")


def _guardar_vistas(pagina_id, analisis, con_geometria=False):
    """Las vistas que se leyeron en la página (Fase 3). Devuelve sus ids, en el orden de analisis["vistas"].

    Si no se separó ninguna vista, la página queda con una vista "desconocida" de la hoja entera
    (confianza 30), igual que antes de la Fase 3: cada página procesada tiene al menos una vista."""
    if not analisis["vistas"] and not con_geometria:
        insertar("vistas", pagina_id=pagina_id, tipo="desconocida", tipo_detectado="desconocida",
                 bounding_box=json.dumps([0, 0, 100, 100]), confianza=30, limites="pagina", datos_json="{}",
                 creado=datetime.now().isoformat())
        return []
    ids = []
    for v in analisis["vistas"]:
        datos = {k: v[k] for k in ("ejes", "caja_vis", "caja_dibujo", "tamano_hoja", "tipo_fuente", "compartida")}
        ids.append(insertar(
            "vistas", pagina_id=pagina_id, tipo=v["tipo"], tipo_detectado=v["tipo"],
            bounding_box=json.dumps(v["caja"]), confianza=v["confianza"], rotulo=v["rotulo"],
            codigo=v["codigo"] or "", codigo_detectado=v["codigo"] or "", referencia=v["referencia"] or "",
            bbox_pdf=json.dumps([round(x, 2) for x in v["caja_pt"]]), limites=v["limites"],
            escala_denominador=v["escala"]["denominador"] if v["escala"] else None,
            escala_origen=v["escala"]["origen"] if v["escala"] else "", unidad=analisis["unidad_aplicada"] or "",
            datos_json=json.dumps(datos), creado=datetime.now().isoformat()))
    return ids


def _vista_interior(pagina_id, analisis, ids_vistas):
    """La vista de donde salen los cuerpos que lee geometria.py: la vista interior rotulada, o (si el
    lector de vistas no la separó) una vista de toda la página, como antes de la Fase 3."""
    for v, vid in zip(analisis["vistas"], ids_vistas):
        if v["tipo"] == "interior":
            return vid
    return insertar("vistas", pagina_id=pagina_id, tipo="interior", tipo_detectado="interior",
                    bounding_box=json.dumps([0, 0, 100, 100]), confianza=60, limites="pagina",
                    rotulo="VISTA INTERIOR (leída por geometria.py)", datos_json="{}", creado=datetime.now().isoformat())


def _guardar_observacion(o, pagina_id, documento_id, vista_id, instancia_id, proc_id):
    """Observación + su evidencia + sus medidas (§16), en la transacción en curso."""
    caja = json.dumps(o["bounding_box"]) if o["bounding_box"] else ""
    oid = insertar("observaciones", pagina_id=pagina_id, vista_id=vista_id,
                   instancia_id=instancia_id, tipo=o["tipo"], valor_json=json.dumps(o["valor"], ensure_ascii=False),
                   bounding_box=caja, confianza=o["confianza"], origen=o["metodo"], procesamiento_id=proc_id,
                   creado=datetime.now().isoformat())
    eid = insertar("evidencias", observacion_id=oid, documento_id=documento_id, pagina_id=pagina_id,
                   metodo=o["metodo"], bounding_box=caja, valor_original=json.dumps(o["valor"], ensure_ascii=False),
                   confianza=o["confianza"], bbox_pdf=json.dumps(o["bbox_pdf"]) if o.get("bbox_pdf") else "",
                   creado=datetime.now().isoformat())
    for m in o.get("medidas", []):
        insertar("medidas", observacion_id=oid, evidencia_id=eid, creado=datetime.now().isoformat(), **m)
    return len(o.get("medidas", []))


def procesar_documento(documento_id):
    """Idempotente: una página ya procesada, o igual a su versión anterior, no vuelve a analizarse."""
    d = fila("SELECT * FROM documentos WHERE id=?", documento_id)
    plano = fila("SELECT * FROM planos WHERE id=?", d["plano_id_legacy"])
    extraer_paginas(documento_id)
    clasificacion = clasificar_paginas(documento_id)
    motor_ocr = ocr.motor(config().get("ocr_motor", "auto"))
    proc_id = insertar("procesamientos", documento_id=documento_id, version_motor=VERSION_MOTOR,
                       iniciado=datetime.now().isoformat(), finalizado=None, resumen_json="{}", errores_json="[]",
                       estado="en_curso")
    db().commit()
    resumen = {"paginas_nuevas": 0, "paginas_modificadas": 0, "paginas_sin_cambios": 0,
               "observaciones": 0, "observaciones_heredadas": 0, "instancias_nuevas": 0, "candidatos": 0,
               "medidas": 0, "paginas_por_tipo": {}, "paginas_sin_ocr": 0, "paginas_con_ocr": 0,
               "vistas": 0, "asociaciones": 0,
               "ocr": motor_ocr.estado()}
    errores, mapa_vistas = [], {}
    for p in filas("SELECT * FROM paginas WHERE documento_id=? ORDER BY numero", documento_id):
        ya_procesada = p["estado_procesamiento"] == "procesada"
        estado = clasificacion.get(p["numero"], "nueva")
        if ya_procesada or estado == "igual":
            resumen["paginas_sin_cambios"] += 1
            if not ya_procesada:  # página igual: conserva su análisis y no se vuelve a reconocer
                anterior_id = d["reemplaza_documento_id"]
                pagina_anterior = fila("SELECT id FROM paginas WHERE documento_id=? AND numero=?", anterior_id, p["numero"])
                resumen["observaciones_heredadas"] += heredar_analisis(p["id"], pagina_anterior["id"], proc_id,
                                                                       mapa_vistas)
                actualizar("paginas", p["id"], estado_procesamiento="procesada", procesado=datetime.now().isoformat())
            continue
        resumen["paginas_nuevas" if estado == "nueva" else "paginas_modificadas"] += 1
        try:
            def leer(pg):
                try:
                    return texto_de(pg), lectura_pdf.analizar_pagina(pg, motor_ocr)
                except Error:
                    raise
                except Exception as e:  # PDF con una estructura que PDFium no puede recorrer
                    raise Error(f"No se pudo leer la página: {e}")
            texto_digital, analisis = pagina_de(plano["id"], p["numero"], leer)
            # el detector de muebles lee el texto digital (igual que antes) y, si hubo OCR, también ese texto
            resultado_det = analizar(texto_digital + ("\n" + analisis["texto_ocr"] if analisis["texto_ocr"] else ""))
            cotas_pag = pagina_de(plano["id"], p["numero"], cotas)  # geometria.leer sigue usando planos.cotas()
            try:
                with CANDADO:
                    lectura_geom = geometria.leer(CARPETA / plano["archivo"], p["numero"], cotas_pag)
            except Exception:  # la mayoría de páginas no cumplen el mínimo que exige geometria.leer
                lectura_geom = None
            actualizar("paginas", p["id"], tipo_contenido=analisis["tipo_contenido"],
                       ancho_pt=analisis["tamano_pt"][0], alto_pt=analisis["tamano_pt"][1],
                       transformacion_json=json.dumps(analisis["transformacion"]),
                       metricas_json=json.dumps(analisis["metricas"]), ocr_json=json.dumps(analisis["ocr"]),
                       texto_ocr=analisis["texto_ocr"])
            tipos = resumen["paginas_por_tipo"]
            tipos[analisis["tipo_contenido"]] = tipos.get(analisis["tipo_contenido"], 0) + 1
            if analisis["ocr"]["estado"] == "aplicado":
                resumen["paginas_con_ocr"] += 1
            elif analisis["ocr"]["estado"] in ("no_disponible", "error"):
                resumen["paginas_sin_ocr"] += 1
            # Fase 3: una fila por cada vista real de la hoja (muebleia.recognition.vistas). Los cuerpos
            # de geometria.py van a la vista interior (geometria.py no se modifica).
            ids_vistas = _guardar_vistas(p["id"], analisis, bool(lectura_geom))
            resumen["vistas"] += len(ids_vistas)
            interior_id = _vista_interior(p["id"], analisis, ids_vistas) if lectura_geom else None
            ambiente = resultado_det.get("ambiente") if not resultado_det.get("general") else None
            for o in normalizador.normalizar_analisis(resultado_det, analisis, lectura_geom, p["numero"]):
                instancia_id = _vincular_instancia(d["proyecto_id"], o, ambiente, resumen)
                if o["metodo"] == "geometria":
                    vista_id = interior_id
                else:
                    vista_id = ids_vistas[o["vista"]] if o.get("vista") is not None else None
                if instancia_id and vista_id:
                    insertar("vistas_instancias", instancia_id=instancia_id, vista_id=vista_id, relacion="origen",
                             creado=datetime.now().isoformat())
                resumen["medidas"] += _guardar_observacion(o, p["id"], documento_id, vista_id, instancia_id, proc_id)
                resumen["observaciones"] += 1
            actualizar("paginas", p["id"], estado_procesamiento="procesada", procesado=datetime.now().isoformat())
        except Error as e:
            errores.append({"pagina": p["numero"], "error": str(e)})
            actualizar("paginas", p["id"], estado_procesamiento="error", procesado=datetime.now().isoformat())
    if d["reemplaza_documento_id"]:
        _heredar_asociaciones(mapa_vistas, proc_id)
    resumen["asociaciones"] = asociar_documento(documento_id, proc_id)["nuevas"]
    actualizar("procesamientos", proc_id, finalizado=datetime.now().isoformat(), resumen_json=json.dumps(resumen),
               errores_json=json.dumps(errores), estado="con_errores" if errores else "completo")
    db().commit()
    return {"procesamiento_id": proc_id, "resumen": resumen, "errores": errores}


def _heredar_asociaciones(mapa_vistas, proc_id):
    """Copia a la nueva versión las asociaciones entre vistas heredadas, con su revisión: si alguien ya
    confirmó o rechazó que dos vistas son del mismo mueble, no tiene que volver a hacerlo."""
    if not mapa_vistas:
        return
    marcas = ",".join("?" * len(mapa_vistas))
    for a in filas(f"""SELECT * FROM asociaciones_vistas WHERE vista_a_id IN ({marcas}) AND vista_b_id IN ({marcas})
                      ORDER BY id""", *mapa_vistas, *mapa_vistas):
        x, y = sorted((mapa_vistas[a["vista_a_id"]], mapa_vistas[a["vista_b_id"]]))
        insertar("asociaciones_vistas", vista_a_id=x, vista_b_id=y, puntaje=a["puntaje"],
                 a_favor_json=a["a_favor_json"], en_contra_json=a["en_contra_json"],
                 estado_revision=a["estado_revision"], motivo=a["motivo"], usuario=a["usuario"],
                 revisado=a["revisado"], procesamiento_id=proc_id, creado=datetime.now().isoformat())


def _para_asociar(v):
    datos = json.loads(v["datos_json"] or "{}")
    return {"id": v["id"], "pagina": v["pagina_id"], "tipo": v["tipo"], "codigo": v["codigo"] or None,
            "dimensiones": reconocer_vistas.dimensiones_de(v["tipo"], datos.get("ejes") or {}),
            "caja_dibujo": datos.get("caja_dibujo"), "tamano_hoja": datos.get("tamano_hoja") or [1, 1]}


def asociar_documento(documento_id, proc_id=None):
    """Propone asociaciones entre las vistas del documento (muebleia.recognition.asociar).

    Las ya revisadas (confirmadas o rechazadas) no se tocan. Las pendientes se recalculan con el tipo y el
    código vigentes (una corrección puede subir o bajar el puntaje): si dejan de alcanzar el umbral
    quedan 'obsoleta', y si lo vuelven a alcanzar, 'pendiente'. En la transacción en curso."""
    vistas = [_para_asociar(v) for v in filas("""SELECT v.* FROM vistas v JOIN paginas p ON p.id=v.pagina_id
                                                 WHERE p.documento_id=? AND v.tipo_detectado<>'' ORDER BY v.id""",
                                              documento_id)]
    existentes = {(a["vista_a_id"], a["vista_b_id"]): a for a in filas(
        """SELECT a.* FROM asociaciones_vistas a JOIN vistas v ON v.id=a.vista_a_id JOIN paginas p ON p.id=v.pagina_id
           WHERE p.documento_id=?""", documento_id)}
    cuenta = {"nuevas": 0, "recalculadas": 0}
    for i, a in enumerate(vistas):
        for b in vistas[i + 1:]:
            r = asociar.evaluar(a, b)
            alcanza = bool(r) and r["puntaje"] >= asociar.UMBRAL
            previa = existentes.get((a["id"], b["id"]))
            if previa:
                if previa["estado_revision"] in ("pendiente", "obsoleta"):
                    actualizar("asociaciones_vistas", previa["id"], puntaje=r["puntaje"] if r else 0,
                               a_favor_json=json.dumps(r["a_favor"] if r else [], ensure_ascii=False),
                               en_contra_json=json.dumps(r["en_contra"] if r else [], ensure_ascii=False),
                               estado_revision="pendiente" if alcanza else "obsoleta")
                    cuenta["recalculadas"] += 1
            elif alcanza:
                insertar("asociaciones_vistas", vista_a_id=a["id"], vista_b_id=b["id"], puntaje=r["puntaje"],
                         a_favor_json=json.dumps(r["a_favor"], ensure_ascii=False),
                         en_contra_json=json.dumps(r["en_contra"], ensure_ascii=False),
                         procesamiento_id=proc_id, creado=datetime.now().isoformat())
                cuenta["nuevas"] += 1
    return cuenta


def _proyecto_de_vista(vista_id):
    return fila("""SELECT d.proyecto_id, d.id AS documento_id FROM vistas v JOIN paginas p ON p.id=v.pagina_id
                   JOIN documentos d ON d.id=p.documento_id WHERE v.id=?""", vista_id)


def revisar_vista(vista_id, tipo=None, codigo=None):
    """Confirma lo leído de una vista o corrige su tipo o su código. Lo leído (tipo_detectado,
    codigo_detectado) no cambia; queda un evento con el antes y el después."""
    v = fila("SELECT * FROM vistas WHERE id=?", vista_id)
    if not v["tipo_detectado"]:
        raise Error("Esta vista es de una lectura anterior a la Fase 3: volvé a procesar el plano para revisarla.")
    tipo = v["tipo"] if tipo is None else tipo
    if tipo not in reconocer_vistas.TIPOS:
        raise Error(f"Tipo de vista desconocido: {tipo}. Puede ser: {', '.join(reconocer_vistas.TIPOS)}.")
    codigo = v["codigo"] if codigo is None else str(codigo).strip().upper()[:20]
    cambia = (tipo, codigo) != (v["tipo"], v["codigo"])
    estado = "corregida" if cambia or v["estado_revision"] == "corregida" else "confirmada"
    origen = _proyecto_de_vista(vista_id)
    actualizar("vistas", vista_id, tipo=tipo, codigo=codigo, estado_revision=estado)
    eventos.registrar(origen["proyecto_id"], "vista", vista_id, "vista_corregida" if cambia else "vista_confirmada",
                      {"tipo": v["tipo"], "codigo": v["codigo"], "estado_revision": v["estado_revision"]},
                      {"tipo": tipo, "codigo": codigo, "estado_revision": estado})
    if cambia:
        asociar_documento(origen["documento_id"])
    db().commit()
    return {"id": vista_id, "tipo": tipo, "codigo": codigo, "estado_revision": estado}


def resolver_asociacion(asociacion_id, decision, motivo=""):
    """confirmar: las dos vistas son del mismo mueble; los muebles de una se vinculan también a la otra.
    rechazar: no lo son; se anulan los vínculos que había creado esta asociación."""
    if decision not in ("confirmar", "rechazar"):
        raise Error("La decisión tiene que ser 'confirmar' o 'rechazar'.")
    a = fila("SELECT * FROM asociaciones_vistas WHERE id=?", asociacion_id)
    nuevo = "confirmada" if decision == "confirmar" else "rechazada"
    if a["estado_revision"] == nuevo:
        raise Error(f"La asociación ya está {nuevo}.")
    ahora = datetime.now().isoformat()
    actualizar("asociaciones_vistas", asociacion_id, estado_revision=nuevo, motivo=str(motivo or "")[:300],
               usuario="local", revisado=ahora)
    vinculos = 0
    if nuevo == "confirmada":
        db().execute("UPDATE vistas_instancias SET estado_revision='confirmada' WHERE asociacion_id=?", (asociacion_id,))
        for desde, hacia in ((a["vista_a_id"], a["vista_b_id"]), (a["vista_b_id"], a["vista_a_id"])):
            for v in filas("""SELECT instancia_id FROM vistas_instancias WHERE vista_id=? AND estado_revision<>'rechazada'
                              AND instancia_id NOT IN (SELECT instancia_id FROM vistas_instancias WHERE vista_id=?)""",
                           desde, hacia):
                insertar("vistas_instancias", instancia_id=v["instancia_id"], vista_id=hacia, relacion="asociada",
                         asociacion_id=asociacion_id, estado_revision="confirmada", creado=ahora)
                vinculos += 1
    else:
        db().execute("UPDATE vistas_instancias SET estado_revision='rechazada' WHERE asociacion_id=?", (asociacion_id,))
    eventos.registrar(_proyecto_de_vista(a["vista_a_id"])["proyecto_id"], "asociacion_vistas", asociacion_id,
                      f"asociacion_{nuevo}", {"estado_revision": a["estado_revision"]},
                      {"estado_revision": nuevo, "motivo": motivo or "", "vinculos_nuevos": vinculos})
    db().commit()
    return {"id": asociacion_id, "estado_revision": nuevo, "vinculos_nuevos": vinculos}


# --- rutas HTTP: API de proyectos/documentos (CRUD), subida con historial de versiones,
# y pantalla de revisión (coincidencias, confirmar/descartar instancias, perfil constructivo) ---

@rutas.post("/proyectos")
def crear_proyecto():
    f = cuerpo()
    return jsonify(registrar_proyecto(f.get("nombre"), f.get("cliente_id") or None))


@rutas.get("/proyectos")
def listar_proyectos():
    proyectos = filas("SELECT * FROM proyectos ORDER BY id DESC")
    for p in proyectos:
        p["documentos"] = db().execute("SELECT COUNT(*) FROM documentos WHERE proyecto_id=? AND estado='activo'",
                                       (p["id"],)).fetchone()[0]
        p["instancias"] = db().execute("""SELECT COUNT(*) FROM muebles_instancias
                                          WHERE proyecto_id=? AND estado NOT IN ('fusionada','descartada')""",
                                       (p["id"],)).fetchone()[0]
        p["pendientes"] = db().execute("""SELECT COUNT(*) FROM posibles_coincidencias
                                          WHERE estado_revision='pendiente' AND instancia_nueva_id IN
                                          (SELECT id FROM muebles_instancias WHERE proyecto_id=?)""",
                                       (p["id"],)).fetchone()[0]
    return jsonify(proyectos)


@rutas.post("/proyectos/<int:proyecto_id>/estado")
def cambiar_estado_proyecto(proyecto_id):
    estado = cuerpo().get("estado")
    if estado not in ("activo", "archivado"):
        raise Error("Estado de proyecto no válido.")
    anterior = fila("SELECT estado FROM proyectos WHERE id=?", proyecto_id)["estado"]
    actualizar("proyectos", proyecto_id, estado=estado)
    if anterior != estado:
        eventos.registrar(proyecto_id, "proyecto", proyecto_id, "proyecto_estado", {"estado": anterior}, {"estado": estado})
    db().commit()
    return jsonify({})


@rutas.post("/proyectos/<int:proyecto_id>/documentos")
def subir_documento(proyecto_id):
    import base64
    import binascii
    f = cuerpo()
    try:
        contenido = base64.b64decode(f.get("contenido", ""), validate=True)
    except (binascii.Error, ValueError, TypeError):
        raise Error("No se pudo leer el archivo.")
    if len(contenido) > 20 * 1024 * 1024:
        raise Error("El archivo supera los 20 MB.")
    r = registrar_documento(proyecto_id, contenido, str(f.get("nombre") or "plano.pdf"),
                            f.get("reemplaza_documento_id") or None)
    db().commit()
    return jsonify(r)


@rutas.get("/proyectos/<int:proyecto_id>/documentos")
def listar_documentos(proyecto_id):
    """Cada documento con su historial: versiones anteriores de la misma cadena."""
    documentos = filas("SELECT * FROM documentos WHERE proyecto_id=? ORDER BY id DESC", proyecto_id)
    for d in documentos:
        d["historial"] = filas("""SELECT id, version_documento, estado, subido FROM documentos
                                  WHERE cadena_id=? ORDER BY version_documento DESC""", d["cadena_id"])
    return jsonify(documentos)


@rutas.post("/documentos/<int:documento_id>/procesar")
def procesar(documento_id):
    return jsonify(procesar_documento(documento_id))


@rutas.get("/documentos/<int:documento_id>")
def ver_documento(documento_id):
    d = fila("SELECT * FROM documentos WHERE id=?", documento_id)
    paginas = filas("SELECT * FROM paginas WHERE documento_id=? ORDER BY numero", documento_id)
    for p in paginas:
        p["observaciones"] = filas("SELECT * FROM observaciones WHERE pagina_id=? ORDER BY id", p["id"])
    return jsonify({**d, "paginas": paginas})


@rutas.get("/proyectos/<int:proyecto_id>/instancias")
def listar_instancias(proyecto_id):
    instancias = filas("SELECT * FROM muebles_instancias WHERE proyecto_id=? ORDER BY id", proyecto_id)
    for i in instancias:
        i["candidatos"] = [c for c in filas("""SELECT * FROM posibles_coincidencias
                           WHERE (instancia_nueva_id=? OR instancia_existente_id=?) AND estado_revision='pendiente'""",
                           i["id"], i["id"])]
        for c in i["candidatos"]:
            c["razones"] = json.loads(c["razones_json"])
            otra_id = c["instancia_existente_id"] if c["instancia_nueva_id"] == i["id"] else c["instancia_nueva_id"]
            c["otra"] = fila("SELECT id, nombre, estado FROM muebles_instancias WHERE id=?", otra_id)
        i["versiones"] = filas("SELECT * FROM recetas_versiones WHERE instancia_id=? ORDER BY version DESC", i["id"])
        i["origen_geometria"] = _origen_geometria(i["id"]) is not None
        i["ambientes_sugeridos"] = ambientes_sugeridos(i["id"])
        i["vistas"] = filas("""SELECT v.id, v.tipo, v.rotulo, v.codigo, p.numero AS pagina, d.nombre_original AS documento,
                                   vi.relacion, vi.estado_revision FROM vistas_instancias vi
                              JOIN vistas v ON v.id=vi.vista_id JOIN paginas p ON p.id=v.pagina_id
                              JOIN documentos d ON d.id=p.documento_id
                              WHERE vi.instancia_id=? AND vi.estado_revision<>'rechazada' ORDER BY vi.id""", i["id"])
    return jsonify(instancias)


@rutas.post("/coincidencias/<int:cid>/resolver")
def resolver_coincidencia(cid):
    decision = cuerpo().get("decision")
    if decision not in ("fusionar", "rechazar"):
        raise Error("Decisión no válida: elegí fusionar o rechazar.")
    fc = fila("SELECT * FROM posibles_coincidencias WHERE id=?", cid)
    if fc["estado_revision"] != "pendiente":
        raise Error("Esta coincidencia ya fue revisada.")
    nueva = fila("SELECT * FROM muebles_instancias WHERE id=?", fc["instancia_nueva_id"])
    if decision == "fusionar":
        _fusionar(fc["instancia_nueva_id"], fc["instancia_existente_id"])
        actualizar("posibles_coincidencias", cid, estado_revision="fusionada", revisado=datetime.now().isoformat())
        eventos.registrar(nueva["proyecto_id"], "instancia", nueva["id"], "instancia_fusionada",
                          {"estado": nueva["estado"]},
                          {"estado": "fusionada", "en_instancia": fc["instancia_existente_id"], "coincidencia": cid,
                           "puntaje": fc["puntaje"], "razones": json.loads(fc["razones_json"])})
    else:
        actualizar("posibles_coincidencias", cid, estado_revision="rechazada", revisado=datetime.now().isoformat())
        eventos.registrar(nueva["proyecto_id"], "coincidencia", cid, "coincidencia_rechazada",
                          {"estado_revision": "pendiente"},
                          {"estado_revision": "rechazada", "instancias": [fc["instancia_nueva_id"], fc["instancia_existente_id"]],
                           "puntaje": fc["puntaje"]})
    db().commit()
    return jsonify({})


@rutas.post("/instancias/<int:instancia_id>/confirmar")
def confirmar(instancia_id):
    return jsonify(confirmar_instancia(instancia_id, cuerpo().get("opciones")))


@rutas.post("/instancias/<int:instancia_id>/descartar")
def descartar(instancia_id):
    i = fila("SELECT * FROM muebles_instancias WHERE id=?", instancia_id)
    actualizar("muebles_instancias", instancia_id, estado="descartada", actualizado=datetime.now().isoformat())
    eventos.registrar(i["proyecto_id"], "instancia", instancia_id, "instancia_descartada",
                      {"estado": i["estado"]}, {"estado": "descartada"})
    db().commit()
    return jsonify({})


@rutas.get("/proyectos/<int:proyecto_id>/perfil")
def ver_perfil(proyecto_id):
    fila("SELECT id FROM proyectos WHERE id=?", proyecto_id)
    return jsonify(perfil_de(proyecto_id))


@rutas.post("/proyectos/<int:proyecto_id>/perfil")
def guardar_perfil(proyecto_id):
    fila("SELECT id FROM proyectos WHERE id=?", proyecto_id)
    f = cuerpo()
    antes = perfil_de(proyecto_id)
    pid = insertar("perfiles_constructivos", proyecto_id=proyecto_id,
                   nombre=texto(f.get("nombre") or "Perfil del proyecto", "nombre"),
                   espesor=numero(f.get("espesor") or "18", 0), luz=numero(f.get("luz") or "3", 0, True),
                   retiro=numero(f.get("retiro") or "0", 0, True), fondo=numero(f.get("fondo") or "3", 1, True),
                   creado=date.today().isoformat())
    eventos.registrar(proyecto_id, "perfil", pid, "perfil_guardado", antes, perfil_de(proyecto_id))
    db().commit()
    return jsonify(perfil_de(proyecto_id))


# --- ambientes (Fase 1) e historial de cambios ---

def ambientes_sugeridos(instancia_id):
    """Ambientes que el TEXTO de las páginas donde aparece este mueble menciona. Es solo una pista
    para quien revisa (§7 de la especificación): nunca se asigna sola."""
    return [json.loads(r["valor_json"]) for r in filas(
        """SELECT DISTINCT valor_json FROM observaciones WHERE tipo='ambiente' AND pagina_id IN
           (SELECT pagina_id FROM observaciones WHERE instancia_id=?) ORDER BY valor_json""", instancia_id)]


@rutas.get("/proyectos/<int:proyecto_id>/ambientes")
def listar_ambientes(proyecto_id):
    fila("SELECT id FROM proyectos WHERE id=?", proyecto_id)
    ambientes = filas("SELECT * FROM ambientes WHERE proyecto_id=? ORDER BY nombre COLLATE NOCASE", proyecto_id)
    for a in ambientes:
        a["muebles"] = db().execute("""SELECT COUNT(*) FROM muebles_instancias WHERE ambiente_id=?
                                       AND estado NOT IN ('fusionada','descartada')""", (a["id"],)).fetchone()[0]
    return jsonify(ambientes)


@rutas.post("/proyectos/<int:proyecto_id>/ambientes")
def crear_ambiente(proyecto_id):
    fila("SELECT id FROM proyectos WHERE id=?", proyecto_id)
    f = cuerpo()
    nombre = texto(f.get("nombre"), "nombre del ambiente")[:100]
    codigo = str(f.get("codigo_ubicacion") or "").strip()[:50]
    if filas("SELECT id FROM ambientes WHERE proyecto_id=? AND nombre=? COLLATE NOCASE", proyecto_id, nombre):
        raise Error(f"Ya hay un ambiente «{nombre}» en este proyecto.")
    aid = insertar("ambientes", proyecto_id=proyecto_id, nombre=nombre, codigo_ubicacion=codigo,
                   creado=date.today().isoformat())
    eventos.registrar(proyecto_id, "ambiente", aid, "ambiente_creado", despues={"nombre": nombre, "codigo_ubicacion": codigo})
    db().commit()
    return jsonify({"id": aid})


@rutas.post("/instancias/<int:instancia_id>/ambiente")
def asignar_ambiente(instancia_id):
    """Asigna (o quita, con ambiente_id vacío) el ambiente de un mueble. Decisión humana: queda en el historial."""
    i = fila("SELECT * FROM muebles_instancias WHERE id=?", instancia_id)
    if i["estado"] in ("fusionada", "descartada"):
        raise Error("Ese mueble ya no está activo (fue fusionado o descartado).")
    valor = cuerpo().get("ambiente_id")
    nuevo = None
    if valor not in (None, ""):
        try:
            nuevo = fila("SELECT id FROM ambientes WHERE id=? AND proyecto_id=?", int(valor), i["proyecto_id"])["id"]
        except (TypeError, ValueError):
            raise Error("Ambiente no válido.")
    if nuevo != i["ambiente_id"]:
        actualizar("muebles_instancias", instancia_id, ambiente_id=nuevo, actualizado=datetime.now().isoformat())
        eventos.registrar(i["proyecto_id"], "instancia", instancia_id, "instancia_ambiente",
                          {"ambiente_id": i["ambiente_id"]}, {"ambiente_id": nuevo})
    db().commit()
    return jsonify({})


@rutas.get("/proyectos/<int:proyecto_id>/eventos")
def listar_eventos(proyecto_id):
    fila("SELECT id FROM proyectos WHERE id=?", proyecto_id)
    return jsonify(eventos.del_proyecto(proyecto_id))


# --- lectura de documentos (Fase 2) ---

@rutas.get("/ocr")
def estado_ocr():
    """Qué motor de OCR se va a usar y por qué (instalado, versión, idiomas o motivo si no está)."""
    return jsonify(ocr.motor(config().get("ocr_motor", "auto")).estado())


@rutas.get("/documentos/<int:documento_id>/lectura")
def lectura_documento(documento_id):
    """Lo que se leyó de cada página: tipo, OCR, escalas, avisos y todas las medidas con su procedencia."""
    d = fila("SELECT * FROM documentos WHERE id=?", documento_id)
    paginas = []
    for p in filas("SELECT * FROM paginas WHERE documento_id=? ORDER BY numero", documento_id):
        obs = filas("""SELECT tipo, valor_json FROM observaciones WHERE pagina_id=? AND tipo IN ('escala','aviso',
                       'unidad_declarada') ORDER BY id""", p["id"])
        paginas.append({"numero": p["numero"], "estado": p["estado_procesamiento"],
                        "tipo_contenido": p["tipo_contenido"], "tamano_pt": [p["ancho_pt"], p["alto_pt"]],
                        "metricas": json.loads(p["metricas_json"]), "ocr": json.loads(p["ocr_json"]),
                        "escalas": [json.loads(o["valor_json"]) for o in obs if o["tipo"] == "escala"],
                        "unidades": [json.loads(o["valor_json"]) for o in obs if o["tipo"] == "unidad_declarada"],
                        "avisos": [json.loads(o["valor_json"]) for o in obs if o["tipo"] == "aviso"]})
    medidas = filas("""SELECT m.*, p.numero AS pagina, o.tipo AS observacion, o.bounding_box, o.valor_json,
                              e.bbox_pdf FROM medidas m
                       JOIN observaciones o ON o.id=m.observacion_id JOIN paginas p ON p.id=o.pagina_id
                       LEFT JOIN evidencias e ON e.id=m.evidencia_id
                       WHERE p.documento_id=? ORDER BY p.numero, m.id""", documento_id)
    for m in medidas:
        valor = json.loads(m.pop("valor_json"))
        m["texto_original"] = valor.get("texto_original", m["valor_original"])
        m["bounding_box"] = json.loads(m["bounding_box"]) if m["bounding_box"] else None
        m["bbox_pdf"] = json.loads(m["bbox_pdf"]) if m["bbox_pdf"] else None
    vistas = filas("""SELECT v.*, p.numero AS pagina,
                             (SELECT COUNT(*) FROM observaciones o WHERE o.vista_id=v.id AND o.tipo='dimension') AS cotas
                      FROM vistas v JOIN paginas p ON p.id=v.pagina_id
                      WHERE p.documento_id=? AND v.tipo_detectado<>'' ORDER BY p.numero, v.id""", documento_id)
    for v in vistas:
        datos = json.loads(v.pop("datos_json") or "{}")
        v["bounding_box"] = json.loads(v["bounding_box"]) if v["bounding_box"] else None
        v["bbox_pdf"] = json.loads(v["bbox_pdf"]) if v["bbox_pdf"] else None
        v["dimensiones"] = reconocer_vistas.dimensiones_de(v["tipo"], datos.get("ejes") or {})
        v["compartida"] = bool(datos.get("compartida"))
    ids = [v["id"] for v in vistas]
    asociaciones = []
    if ids:
        marcas = ",".join("?" * len(ids))
        asociaciones = filas(f"""SELECT * FROM asociaciones_vistas WHERE vista_a_id IN ({marcas})
                                 AND estado_revision<>'obsoleta' ORDER BY puntaje DESC, id""", *ids)
    for a in asociaciones:
        a["a_favor"] = json.loads(a.pop("a_favor_json"))
        a["en_contra"] = json.loads(a.pop("en_contra_json"))
    grupos = asociar.grupos(ids, [(a["vista_a_id"], a["vista_b_id"], a["estado_revision"]) for a in asociaciones])
    return jsonify({"documento": {k: d[k] for k in ("id", "nombre_original", "version_documento", "formato_original")}
                    | {"metadatos": json.loads(d["metadatos_json"])}, "paginas": paginas, "medidas": medidas,
                    "vistas": vistas, "asociaciones": asociaciones, "grupos": grupos,
                    "tipos_vista": list(reconocer_vistas.TIPOS)})


@rutas.post("/vistas/<int:vista_id>/revision")
def revision_vista(vista_id):
    """{} confirma lo leído; {"tipo": ..., "codigo": ...} lo corrige."""
    c = cuerpo()
    return jsonify(revisar_vista(vista_id, c.get("tipo"), c.get("codigo")))


@rutas.post("/asociaciones/<int:asociacion_id>/resolver")
def resolver_asociacion_vistas(asociacion_id):
    c = cuerpo()
    return jsonify(resolver_asociacion(asociacion_id, c.get("decision"), c.get("motivo", "")))
