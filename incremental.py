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

from flask import Blueprint, Response, jsonify, request, send_file

import catalogo
import cortes
import desarme
import geometria
import normalizador
from db import Error, actualizar, config, db, fila, filas, insertar, numero, texto
from detector import analizar
from muebleia import eventos, ocr
from muebleia.pdf import pagina as lectura_pdf
from muebleia.pdf.transformacion import Transformacion
from muebleia.recognition import asociar, identidad
from muebleia.recognition import vistas as reconocer_vistas
from muebleia.editor import modelo as editor
from muebleia.exports import orden as orden_fab
from muebleia.exports import pdf as orden_pdf
from muebleia.modelo3d import ensamble
from muebleia.recipes import estados as estados_receta
from muebleia.recipes import receta as recetas_fab
from muebleia.rules import catalogo as fichas
from muebleia.rules import reglas as R
from planos import CANDADO, CARPETA, borrar_archivos, cotas, guardar_archivos, pagina_de, preparar, texto_de

rutas = Blueprint("incremental", __name__, url_prefix="/api/incremental")
VERSION_MOTOR = "1.3.0"  # 1.1.0: lectura de página (Fase 2); 1.2.0: vistas (Fase 3); 1.3.0: hallazgos (Fase 4)
# Los cuatro valores del "perfil constructivo" (Fase 1) son ahora reglas de muebleia.rules.reglas (Fase 5).
PERFIL = ("espesor", "luz", "retiro", "fondo")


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
    for vista in filas("SELECT * FROM vistas WHERE pagina_id=? AND vigente=1 ORDER BY id", pagina_anterior_id):
        # la vista se copia entera, con su corrección y su estado de revisión
        vistas[vista["id"]] = insertar(
            "vistas", **{k: vista[k] for k in vista if k not in ("id", "pagina_id", "creado")},
            pagina_id=pagina_id, creado=datetime.now().isoformat())
        for v in filas("SELECT * FROM vistas_instancias WHERE vista_id=? ORDER BY id", vista["id"]):
            insertar("vistas_instancias", instancia_id=v["instancia_id"], vista_id=vistas[vista["id"]],
                     relacion=v["relacion"], asociacion_id=None, hallazgo_id=v["hallazgo_id"],
                     estado_revision=v["estado_revision"], creado=datetime.now().isoformat())
    if mapa_vistas is not None:
        mapa_vistas.update(vistas)
    cantidad = 0
    for observacion in filas("SELECT * FROM observaciones WHERE pagina_id=? AND vigente=1 ORDER BY id",
                             pagina_anterior_id):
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


def emparejar_paginas(documento_id):
    """numero -> (estado, id de la página anterior), comparando por CONTENIDO y no por número (§8.3).

    Contra el documento que este reemplaza (si hay): una página con la misma huella que una anterior es
    'igual' aunque haya cambiado de lugar (páginas reordenadas); una sin par con el mismo número que una
    anterior sin par es 'modificada'; el resto es 'nueva'. Las anteriores sin par quedan en
    eliminadas (lista de números de la versión anterior)."""
    d = fila("SELECT * FROM documentos WHERE id=?", documento_id)
    actuales = filas("SELECT * FROM paginas WHERE documento_id=? ORDER BY numero", documento_id)
    anteriores = (filas("SELECT * FROM paginas WHERE documento_id=? ORDER BY numero", d["reemplaza_documento_id"])
                  if d["reemplaza_documento_id"] else [])
    por_huella = {}
    for a in anteriores:
        por_huella.setdefault(a["hash_contenido"], []).append(a)
    usadas, pares = set(), {}
    for p in actuales:
        libres = [a for a in por_huella.get(p["hash_contenido"], []) if a["id"] not in usadas]
        if libres:
            a = min(libres, key=lambda a: abs(a["numero"] - p["numero"]))  # a igualdad, la del mismo número
            usadas.add(a["id"])
            pares[p["numero"]] = ("igual", a["id"])
    sin_par = {a["numero"]: a for a in anteriores if a["id"] not in usadas}
    for p in actuales:
        if p["numero"] not in pares:
            a = sin_par.pop(p["numero"], None)
            pares[p["numero"]] = ("modificada", a["id"]) if a else ("nueva", None)
    return pares, sorted(sin_par)


def clasificar_paginas(documento_id):
    """numero -> nueva|igual|modificada|eliminada (ver emparejar_paginas)."""
    pares, eliminadas = emparejar_paginas(documento_id)
    clasificacion = {n: estado for n, (estado, _) in pares.items()}
    for n in eliminadas:
        clasificacion.setdefault(n, "eliminada")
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


def ambiente_de_instancia(instancia_id):
    """El ambiente (categoría que lee el detector) de las páginas donde aparece el mueble.

    Las observaciones de ambiente son de la página, no de un mueble (instancia_id vacío): por eso antes de
    la Fase 4 el criterio "mismo ambiente" del puntaje nunca sumaba (auditoría #20)."""
    r = filas("""SELECT o.valor_json FROM observaciones o WHERE o.tipo='ambiente' AND o.vigente=1 AND o.pagina_id IN (
                     SELECT pagina_id FROM observaciones WHERE instancia_id=? AND vigente=1
                     UNION SELECT v.pagina_id FROM vistas_instancias vi JOIN vistas v ON v.id=vi.vista_id
                           WHERE vi.instancia_id=? AND vi.estado_revision<>'rechazada' AND v.vigente=1)
                 ORDER BY o.id LIMIT 1""", instancia_id, instancia_id)
    return json.loads(r[0]["valor_json"]) if r else None


def _atributos(instancia_id):
    """Junta ambiente/tipo/medidas de las observaciones vigentes vinculadas a esta instancia."""
    ambiente = ambiente_de_instancia(instancia_id)
    tipo_mueble = None
    dims = {}
    for o in filas("SELECT tipo, valor_json FROM observaciones WHERE instancia_id=? AND vigente=1", instancia_id):
        v = json.loads(o["valor_json"])
        if o["tipo"] == "mueble_detectado" and not tipo_mueble:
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


def generar_candidatos(instancia_id, confirmar=True):
    """Propone coincidencias dentro del mismo proyecto; queda pendiente de revisión humana.
    confirmar=False: no hace commit (dentro de procesar_documento, que es una sola transacción).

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
    if confirmar:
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
    obs = filas("""SELECT pagina_id FROM observaciones WHERE instancia_id=? AND tipo='cuerpo_geometria' AND vigente=1
                  ORDER BY id LIMIT 1""", instancia_id)
    if not obs:
        return None
    pagina = fila("SELECT * FROM paginas WHERE id=?", obs[0]["pagina_id"])
    documento = fila("SELECT * FROM documentos WHERE id=?", pagina["documento_id"])
    return documento["plano_id_legacy"], pagina["numero"]


def bloqueos_de(instancia_id):
    """Hallazgos pendientes que impiden generar el despiece de un mueble: un conflicto (fuentes que se
    contradicen) o un cambio de medidas que nadie revisó todavía (BLOCKER)."""
    return [{"nivel": "BLOCKER", "hallazgo_id": h["id"], "estado": h["estado"],
             "texto": ("hay un conflicto sin resolver" if h["estado"] == "CONFLICT" else
                       "hay un cambio de medidas sin revisar") + f" ({h['motivo']})"}
            for h in filas("""SELECT * FROM hallazgos WHERE estado_revision='pendiente'
                              AND estado IN ('CONFLICT','MODIFIED') AND (instancia_id=? OR instancia_existente_id=?)
                              ORDER BY id""", instancia_id, instancia_id)]


def perfil_de(proyecto_id):
    """Los cuatro valores del perfil constructivo (compatibilidad con la Fase 1), tomados de las reglas vigentes."""
    v = catalogo.vigentes(proyecto_id)["reglas"]
    return {k: v[k]["valor"] for k in PERFIL}


def _calcular(proyecto_id, lectura, ajustes=None):
    """Despiece de una lectura con las reglas vigentes del proyecto y los ajustes de este mueble.

    Devuelve (reglas vigentes, resultado de desarme.desarmar, validación de §16)."""
    vig = catalogo.vigentes(proyecto_id)
    vig = {**vig, "reglas": {k: dict(r) for k, r in vig["reglas"].items()}}
    for k, valor in (ajustes or {}).items():
        vig["reglas"][k].update(valor=valor, estado="confirmada", origen="ajuste de este mueble")
    v = R.valores(vig)
    resultado = desarme.desarmar(lectura, v["espesor"], None, v["luz"], v["retiro"], v["fondo"], reglas=v,
                                 herrajes=vig["herrajes"])
    validacion = R.validar(vig, resultado["reglas_usadas"])
    puertas = [p for m in lectura["modulos"] for p in m["puertas"]]
    validacion += [{"nivel": "BLOCKER", "clave": "bisagra", "texto": t}
                   for t in fichas.fuera_de_rango(vig["herrajes"].get("bisagra"), puertas)]
    return vig, resultado, validacion


def _correcciones(instancia_id):
    return filas("SELECT * FROM correcciones WHERE instancia_id=? ORDER BY id", instancia_id)


def _calcular_modelo(instancia, lectura_plano, ajustes=None, extra=()):
    """Como _calcular, pero sobre la lectura del plano con las correcciones de la persona encima (Fase 7).
    extra: correcciones todavía no guardadas (vista previa). Devuelve (vig, resultado, validacion, lectura,
    procedencia): la validación suma los conflictos entre plano y correcciones y lo que dejó de cerrar."""
    correcciones = _correcciones(instancia["id"]) + list(extra)
    lectura, procedencia, conflictos = editor.aplicar(lectura_plano, correcciones)
    tocados = [c for c, p in procedencia.items() if p["fuente"] == "MANUAL"]
    vig, resultado, validacion = _calcular(instancia["proyecto_id"], lectura, ajustes)
    return vig, resultado, validacion + conflictos + editor.coherencia(lectura, tocados), lectura, procedencia


def _lectura_plano(instancia_id, despiece=None):
    """Lo que dice el plano (sin correcciones): de la última revisión o, si no hay, leyéndolo de nuevo."""
    if despiece:
        lectura = despiece.get("lectura_plano") or despiece.get("lectura")
        if lectura is not None:
            return lectura
    origen = _origen_geometria(instancia_id)
    if not origen:
        raise Error("Esta instancia no viene de un cuerpo reconocido por geometría (dibujo vectorial): no hay "
                    "medidas leídas para editar.")
    return _leer_geometria(*origen)


def _ajustes(opciones):
    """Valores puntuales para un mueble (espesor, luz, retiro, fondo), validados como cualquier regla."""
    salida = {}
    for k, valor in (opciones or {}).items():
        if k not in PERFIL:
            raise Error(f"No se puede ajustar '{k}' para un mueble: cambialo en las reglas.")
        try:
            salida[k] = R.validar_valor(k, valor)
        except ValueError as e:
            raise Error(str(e))
    return salida


def _identificacion(instancia, version):
    a = atributos_de_instancia(instancia["id"])
    ambiente = (fila("SELECT nombre FROM ambientes WHERE id=?", instancia["ambiente_id"])["nombre"]
                if instancia.get("ambiente_id") else None)
    proyecto = fila("SELECT nombre FROM proyectos WHERE id=?", instancia["proyecto_id"])["nombre"]
    return {"instancia_id": instancia["id"], "nombre": instancia["nombre"],
            "codigo": sorted(a["codigos"])[0] if a["codigos"] else None, "proyecto": proyecto,
            "ambiente": ambiente, "ubicacion": a["ubicacion"], "revision": version}


def _origen_receta(instancia_id):
    documentos = filas("""SELECT DISTINCT d.nombre_original AS documento, d.version_documento AS version,
                                 d.hash_sha256 AS hash, p.numero AS pagina
                          FROM vistas_instancias vi JOIN vistas v ON v.id=vi.vista_id JOIN paginas p ON p.id=v.pagina_id
                          JOIN documentos d ON d.id=p.documento_id
                          WHERE vi.instancia_id=? AND vi.estado_revision<>'rechazada' AND v.vigente=1
                          ORDER BY d.id, p.numero""", instancia_id)
    return {"metodo": "geometría del dibujo vectorial (geometria.py) y reglas constructivas",
            "documentos": documentos}


def _receta(instancia, version, vig, resultado, validacion, lectura, procedencia=None):
    materiales = {m["id"]: m for m in filas("SELECT * FROM materiales")}
    return recetas_fab.armar(_identificacion(instancia, version), _origen_receta(instancia["id"]), lectura,
                             resultado, vig, materiales, validacion, procedencia)


def _guardar_version(instancia, vig, resultado, validacion, lectura, ajustes, motivo, cambios=None, receta=None,
                     lectura_plano=None, procedencia=None):
    siguiente = fila("SELECT COALESCE(MAX(version), 0) AS v FROM recetas_versiones WHERE instancia_id=?",
                     instancia["id"])["v"] + 1
    receta = receta or _receta(instancia, siguiente, vig, resultado, validacion, lectura, procedencia)
    usadas = resultado["reglas_usadas"]
    parametros = {**{k: vig["reglas"][k]["valor"] for k in PERFIL}, "ajustes": ajustes,
                  "reglas": {"taller": vig["reglas_taller_id"], "proyecto": vig["reglas_proyecto_id"],
                             "version_taller": vig["version_taller"], "version_proyecto": vig["version_proyecto"]},
                  "reglas_vigentes": {k: {c: vig["reglas"][k][c] for c in ("valor", "estado", "origen")}
                                      for k in usadas},
                  "elegidos": vig["elegidos"]}
    vid = insertar("recetas_versiones", instancia_id=instancia["id"], version=siguiente,
                   reglas_id=vig["reglas_proyecto_id"] or vig["reglas_taller_id"],
                   parametros_json=json.dumps(parametros, ensure_ascii=False),
                   despiece_json=json.dumps({"piezas": resultado["piezas"], "herrajes": resultado["herrajes"],
                                             "avisos": resultado["avisos"], "profundidad": resultado["profundidad"],
                                             "reglas_usadas": usadas, "validacion": validacion,
                                             "cambios": cambios or [], "lectura": lectura,
                                             "lectura_plano": lectura_plano if lectura_plano is not None else lectura,
                                             "procedencia": procedencia or {}}, ensure_ascii=False),
                   receta_json=json.dumps(receta, ensure_ascii=False), hash_receta=recetas_fab.hash_de(receta),
                   estado="borrador", motivo=motivo, creado=datetime.now().isoformat())
    return vid, siguiente


def _diferencias(antes, despues):
    """Qué piezas y herrajes cambiaron entre dos despieces: [{"que", "antes", "despues"}]."""
    def numerar(lista, clave, texto):  # dos puertas del mismo módulo: "Puerta" y "Puerta (2)"
        salida, vistos = {}, {}
        for x in lista:
            k = clave(x)
            vistos[k] = vistos.get(k, 0) + 1
            salida[(k[0], k[1] + (f" ({vistos[k]})" if vistos[k] > 1 else ""))] = texto(x)
        return salida

    def piezas(d):
        return numerar(d["piezas"], lambda p: (p["modulo"], p["nombre"]),
                       lambda p: f"{p['cantidad']} × {p['largo']} × {p['ancho']}")

    def herrajes(d):
        return numerar(d["herrajes"], lambda h: (h["modulo"], h["rol"]), lambda h: f"{h['cantidad']} {h['nombre']}")
    salida = []
    for a, b in ((piezas(antes), piezas(despues)), (herrajes(antes), herrajes(despues))):
        for k in list(a) + [k for k in b if k not in a]:
            if a.get(k) != b.get(k):
                salida.append({"que": f"{k[0]} · {k[1]}", "antes": a.get(k), "despues": b.get(k)})
    return salida


def _desactualizado(version, vig):
    """Las reglas que usó una versión de despiece, ¿siguen valiendo lo mismo?"""
    p = json.loads(version["parametros_json"])
    if "reglas_vigentes" not in p:  # despiece anterior a la Fase 5
        return [k for k in PERFIL if p.get(k) != vig["reglas"][k]["valor"]]
    distintas = [k for k, r in p["reglas_vigentes"].items()
                 if (r["valor"], r["estado"]) != (vig["reglas"][k]["valor"], vig["reglas"][k]["estado"])
                 and k not in (p.get("ajustes") or {})]
    for s in ("bisagra", "corredera", "placa_caja", "placa_frente", "placa_fondo", "canto", "canto_frente"):
        if (p.get("elegidos") or {}).get(s) != vig["elegidos"].get(s):
            distintas.append(s)
    return distintas


def confirmar_instancia(instancia_id, opciones=None):
    """Genera una versión de despiece en borrador para una instancia reconocida por geometría,
    reutilizando geometria.leer()/desarme.desarmar() sin cambiarlos — no reinterpreta a mano lo
    que ya se leyó del plano. No hay despiece automático para lo detectado solo por texto
    (mueble_detectado): ahí no hay medidas leídas, y adivinarlas violaría el principio de no
    inventar lo que no está en el plano.

    Nunca pisa una versión anterior: cada llamada agrega una fila nueva en 'recetas_versiones'
    (version = siguiente), así que el historial de despieces de esta instancia queda completo."""
    bloqueos = bloqueos_de(instancia_id)
    if bloqueos:
        raise Error("No se puede generar el despiece: " + "; ".join(b["texto"] for b in bloqueos)
                    + ". Resolvelo en la bandeja de revisión.")
    origen = _origen_geometria(instancia_id)
    if not origen:
        raise Error("Esta instancia no viene de un cuerpo reconocido por geometría (dibujo vectorial): "
                     "no hay medidas leídas para generar un despiece automático. Usá una receta manualmente.")
    instancia = fila("SELECT * FROM muebles_instancias WHERE id=?", instancia_id)
    ajustes = _ajustes(opciones)
    plano = _leer_geometria(*origen)
    vig, resultado, validacion, lectura, procedencia = _calcular_modelo(instancia, plano, ajustes)
    vid, siguiente = _guardar_version(instancia, vig, resultado, validacion, lectura, ajustes,
                                      "generado desde el plano (geometría)", lectura_plano=plano,
                                      procedencia=procedencia)
    actualizar("muebles_instancias", instancia_id, estado="confirmada", actualizado=datetime.now().isoformat())
    eventos.registrar(instancia["proyecto_id"], "instancia", instancia_id, "despiece_generado",
                      {"estado": instancia["estado"]},
                      {"estado": "confirmada", "version": siguiente, "perfil": {k: vig["reglas"][k]["valor"] for k in PERFIL},
                       "reglas": {"taller": vig["version_taller"], "proyecto": vig["version_proyecto"]},
                       "bloqueos_de_reglas": sum(v["nivel"] == "BLOCKER" for v in validacion)})
    db().commit()
    return {"id": vid, "version": siguiente}


def _leer_geometria(plano_id, numero_pagina):
    plano = fila("SELECT * FROM planos WHERE id=?", plano_id)
    marcadas = pagina_de(plano_id, numero_pagina, cotas)
    with CANDADO:
        return geometria.leer(CARPETA / plano["archivo"], numero_pagina, marcadas)


def recalcular_instancia(instancia_id, motivo):
    """Vuelve a calcular el último despiece de un mueble con las reglas vigentes (§21: cambio de espesor,
    material o herraje). Nunca pisa: si algo cambió, agrega una versión con las diferencias. No hace commit.

    Devuelve {"instancia", "nombre", "resultado": "recalculado"|"sin_cambios"|"omitido", ...}."""
    instancia = fila("SELECT * FROM muebles_instancias WHERE id=?", instancia_id)
    base = {"instancia": instancia_id, "nombre": instancia["nombre"]}
    ultima = filas("SELECT * FROM recetas_versiones WHERE instancia_id=? ORDER BY version DESC LIMIT 1", instancia_id)
    if not ultima:
        return {**base, "resultado": "omitido", "motivo": "todavía no tiene despiece"}
    ultima = ultima[0]
    bloqueos = bloqueos_de(instancia_id)
    if bloqueos:
        return {**base, "resultado": "omitido", "motivo": "; ".join(b["texto"] for b in bloqueos)}
    despiece, parametros = json.loads(ultima["despiece_json"]), json.loads(ultima["parametros_json"])
    try:  # un despiece anterior a la Fase 5 no guardó la lectura: se vuelve a leer el plano
        plano = _lectura_plano(instancia_id, despiece)
    except Error:
        return {**base, "resultado": "omitido", "motivo": "no se encuentra el plano de donde salió"}
    ajustes = parametros.get("ajustes") or {}
    try:
        vig, resultado, validacion, lectura, procedencia = _calcular_modelo(instancia, plano, ajustes)
    except Error as e:
        return {**base, "resultado": "omitido", "motivo": str(e)}
    cambios = _diferencias(despiece, resultado)
    receta = _receta(instancia, ultima["version"], vig, resultado, validacion, lectura, procedencia)
    # una revisión anterior a la Fase 6 no tiene receta: recalcular le da una revisión nueva con receta
    if ultima["hash_receta"] and recetas_fab.hash_de(receta) == ultima["hash_receta"]:
        return {**base, "resultado": "sin_cambios"}
    vid, siguiente = _guardar_version(instancia, vig, resultado, validacion, lectura, ajustes, motivo, cambios,
                                      lectura_plano=plano, procedencia=procedencia)
    eventos.registrar(instancia["proyecto_id"], "instancia", instancia_id, "despiece_recalculado",
                      {"version": ultima["version"]},
                      {"version": siguiente, "motivo": motivo, "cambios": len(cambios),
                       "reglas": {"taller": vig["version_taller"], "proyecto": vig["version_proyecto"]}})
    return {**base, "resultado": "recalculado", "version": siguiente, "cambios": cambios}


def recalcular_proyecto(proyecto_id, motivo):
    salida = []
    for i in filas("""SELECT DISTINCT i.id FROM muebles_instancias i JOIN recetas_versiones v ON v.instancia_id=i.id
                      WHERE i.proyecto_id=? AND i.estado NOT IN ('fusionada','descartada') ORDER BY i.id""",
                   proyecto_id):
        salida.append(recalcular_instancia(i["id"], motivo))
    return salida


# --- editor 2D: correcciones con procedencia y vista previa (Fase 7, §7, §9, §12) ---

PREVIA = 10 ** 12  # ids de las correcciones de una vista previa: van después de todas las guardadas


def _estado_editor(instancia_id):
    instancia = fila("SELECT * FROM muebles_instancias WHERE id=?", instancia_id)
    if instancia["estado"] in ("fusionada", "descartada"):
        raise Error("Este mueble está " + instancia["estado"] + ": no se edita.")
    ultima = filas("SELECT * FROM recetas_versiones WHERE instancia_id=? ORDER BY version DESC LIMIT 1", instancia_id)
    ultima = ultima[0] if ultima else None
    despiece = json.loads(ultima["despiece_json"]) if ultima else None
    ajustes = (json.loads(ultima["parametros_json"]).get("ajustes") or {}) if ultima else {}
    return instancia, ultima, despiece, _lectura_plano(instancia_id, despiece), ajustes


def _fila_correccion(instancia_id, campo, tipo, valor_plano, valor_anterior, valor_nuevo, unidad, motivo, k=0):
    return {"id": PREVIA + k, "instancia_id": instancia_id, "campo": campo, "tipo": tipo, "valor_plano": valor_plano,
            "valor_anterior": valor_anterior, "valor_nuevo": valor_nuevo, "unidad": unidad, "motivo": motivo,
            "usuario": eventos.USUARIO, "creado": datetime.now().isoformat(timespec="seconds"),
            "receta_version_id": None}


def _correcciones_pedidas(instancia_id, plano, cambios, motivo):
    """Las filas de corrección para {campo: valor}, validadas; sin las que no cambian nada."""
    if not isinstance(cambios, dict) or not cambios:
        raise Error("Indicá qué valor corregir.")
    actual, procedencia, _ = editor.aplicar(plano, _correcciones(instancia_id))
    salida = []
    for campo, valor in cambios.items():
        try:
            _, unidad, _ = editor.descripcion(plano, str(campo))
            nuevo = editor.validar(plano, str(campo), valor)
        except (KeyError, IndexError):
            raise Error(f"El mueble no tiene «{campo}».")
        except ValueError as e:
            raise Error(str(e))
        antes = editor.leer(actual, campo)
        if antes is not None and abs(float(nuevo) - float(antes)) < editor.TOLERANCIA:
            continue
        salida.append(_fila_correccion(instancia_id, campo, "correccion", editor.leer(plano, campo), antes, nuevo,
                                       unidad, motivo, len(salida)))
    if not salida:
        raise Error("No cambió ningún valor.")
    return salida


def _receta_previa(instancia, ultima, vig, resultado, validacion, lectura, procedencia):
    version = (ultima["version"] + 1) if ultima else 1
    return _receta(instancia, version, vig, resultado, validacion, lectura, procedencia)


def _modelo3d(lectura, receta, esquema):
    """Sólidos 3D de la receta y lo que no coincide entre despiece, 3D y 2D (Fase 8)."""
    if not receta or not receta.get("piezas"):
        return None
    m = ensamble.ensamblar(lectura, receta)
    return {**m, "coherencia": ensamble.verificar(m, receta, esquema, lectura)}


def vista_previa(instancia_id, cambios):
    """Lo que pasaría con el despiece si se corrigen esos valores. No guarda nada."""
    instancia, ultima, despiece, plano, ajustes = _estado_editor(instancia_id)
    pedidas = _correcciones_pedidas(instancia_id, plano, cambios, "")
    vig, resultado, validacion, lectura, procedencia = _calcular_modelo(instancia, plano, ajustes, pedidas)
    receta = _receta_previa(instancia, ultima, vig, resultado, validacion, lectura, procedencia)
    return {"campos": [{"campo": c["campo"], "texto": editor.descripcion(plano, c["campo"])[0],
                        "plano": c["valor_plano"], "antes": c["valor_anterior"], "despues": c["valor_nuevo"]}
                       for c in pedidas],
            "cambios": _diferencias(despiece, resultado) if despiece else [],
            "bloqueos": [v for v in validacion if v["nivel"] == "BLOCKER"],
            "nuevos_bloqueos": [v for v in validacion if v["nivel"] == "BLOCKER" and v["clave"] in
                                ("correccion", "coherencia")],
            "esquema": (esq := editor.esquema(lectura, receta["piezas"])), "avisos": resultado["avisos"],
            "modelo3d": _modelo3d(lectura, receta, esq)}


def _revision_del_editor(instancia_id, nuevas, motivo, tipo_evento, antes, despues):
    """Guarda las decisiones y calcula la revisión nueva con ellas, todo en una transacción."""
    instancia, ultima, despiece, plano, ajustes = _estado_editor(instancia_id)
    bloqueos = bloqueos_de(instancia_id)
    if bloqueos:
        raise Error("Primero resolvé la bandeja de revisión: " + "; ".join(b["texto"] for b in bloqueos) + ".")
    try:
        ids = [insertar("correcciones", **{k: v for k, v in c.items() if k != "id"}) for c in nuevas]
        vig, resultado, validacion, lectura, procedencia = _calcular_modelo(instancia, plano, ajustes)
        cambios = _diferencias(despiece, resultado) if despiece else []
        vid, siguiente = _guardar_version(instancia, vig, resultado, validacion, lectura, ajustes, motivo, cambios,
                                          lectura_plano=plano, procedencia=procedencia)
        db().execute(f"UPDATE correcciones SET receta_version_id=? WHERE id IN ({','.join('?' * len(ids))})",
                     (vid, *ids))
        if instancia["estado"] != "confirmada":
            actualizar("muebles_instancias", instancia_id, estado="confirmada", actualizado=datetime.now().isoformat())
        eventos.registrar(instancia["proyecto_id"], "instancia", instancia_id, tipo_evento, antes,
                          {**despues, "version": siguiente, "correcciones": ids})
    except Exception:
        db().rollback()
        raise
    db().commit()
    return {"id": vid, "version": siguiente, "cambios": cambios,
            "bloqueos": [v for v in validacion if v["nivel"] == "BLOCKER"]}


def aplicar_correcciones(instancia_id, cambios, motivo):
    motivo = texto(motivo, "motivo de la corrección")[:300]
    _, _, _, plano, _ = _estado_editor(instancia_id)
    nuevas = _correcciones_pedidas(instancia_id, plano, cambios, motivo)
    textos = ", ".join(f"{editor.descripcion(plano, c['campo'])[0]} {c['valor_anterior']:g} → {c['valor_nuevo']:g}"
                       if c["valor_anterior"] is not None else
                       f"{editor.descripcion(plano, c['campo'])[0]} → {c['valor_nuevo']:g}" for c in nuevas)
    return _revision_del_editor(instancia_id, nuevas, f"corrección manual: {textos} ({motivo})", "correccion_aplicada",
                                {c["campo"]: c["valor_anterior"] for c in nuevas},
                                {"valores": {c["campo"]: c["valor_nuevo"] for c in nuevas},
                                 "plano": {c["campo"]: c["valor_plano"] for c in nuevas}, "motivo": motivo})


def confirmar_campos(instancia_id, campos):
    """Revisión campo por campo: la persona confirma que lo leído del plano es correcto."""
    _, _, _, plano, _ = _estado_editor(instancia_id)
    _, procedencia, _ = editor.aplicar(plano, _correcciones(instancia_id))
    nuevas = []
    for campo in campos or []:
        if campo not in procedencia:
            raise Error(f"El mueble no tiene «{campo}».")
        p = procedencia[campo]
        if p["revisado"]:
            continue
        nuevas.append(_fila_correccion(instancia_id, campo, "confirmacion", p["valor_plano"], p["valor"], p["valor"],
                                       editor.descripcion(plano, campo)[1], "coincide con el plano", len(nuevas)))
    if not nuevas:
        raise Error("Esos valores ya estaban revisados.")
    textos = ", ".join(editor.descripcion(plano, c["campo"])[0] for c in nuevas)
    return _revision_del_editor(instancia_id, nuevas, f"revisado contra el plano: {textos}", "campos_confirmados",
                                {}, {"campos": {c["campo"]: c["valor_nuevo"] for c in nuevas}})


def retirar_correccion(instancia_id, campo, motivo):
    motivo = texto(motivo, "motivo")[:300]
    _, _, _, plano, _ = _estado_editor(instancia_id)
    vigente = editor.vigentes(_correcciones(instancia_id)).get(campo)
    if not vigente or vigente["tipo"] == "retiro":
        raise Error("Ese valor no tiene una corrección para retirar.")
    try:
        del_plano = editor.leer(plano, campo)
        unidad = editor.descripcion(plano, campo)[1]
    except (KeyError, IndexError, ValueError):
        del_plano, unidad = None, vigente["unidad"]
    actual = vigente["valor_nuevo"] if vigente["tipo"] == "correccion" else vigente["valor_plano"]
    nueva = _fila_correccion(instancia_id, campo, "retiro", del_plano, actual, del_plano, unidad, motivo)
    return _revision_del_editor(instancia_id, [nueva], f"corrección retirada: {campo} vuelve al plano ({motivo})",
                                "correccion_retirada", {campo: actual}, {"campo": campo, "valor": del_plano,
                                                                          "motivo": motivo})


def _caja(bounding_box, bbox_pdf, transformacion):
    """Caja en % de la página visible ([x, y, ancho, alto]), como la usa la interfaz."""
    if bounding_box:
        caja = json.loads(bounding_box) if isinstance(bounding_box, str) else bounding_box
        if isinstance(caja, list) and len(caja) == 4:
            return caja
    if bbox_pdf and transformacion:
        return Transformacion.de_dict(transformacion).caja_pt_a_porcentaje(
            json.loads(bbox_pdf) if isinstance(bbox_pdf, str) else bbox_pdf)
    return None


def evidencias_de(instancia_id, campos_plano):
    """Páginas donde está el mueble, con sus vistas y cotas (capas del lienzo). Cada cota dice qué campos del
    modelo tienen ese mismo valor en el plano (así, elegir una pieza resalta de dónde salió su medida)."""
    paginas = {}
    for v in filas("""SELECT v.*, p.numero, p.transformacion_json, p.ancho_pt, p.alto_pt, d.plano_id_legacy,
                             d.nombre_original, d.version_documento, vi.relacion
                      FROM vistas_instancias vi JOIN vistas v ON v.id=vi.vista_id JOIN paginas p ON p.id=v.pagina_id
                      JOIN documentos d ON d.id=p.documento_id
                      WHERE vi.instancia_id=? AND vi.estado_revision<>'rechazada' AND v.vigente=1
                      ORDER BY d.id, p.numero, v.id""", instancia_id):
        t = json.loads(v["transformacion_json"] or "{}") or None
        pg = paginas.setdefault(v["pagina_id"], {
            "pagina_id": v["pagina_id"], "documento": v["nombre_original"], "version": v["version_documento"],
            "pagina": v["numero"], "imagen": f"/api/planos/{v['plano_id_legacy']}/imagen/{v['numero']}",
            "tamano_pt": [v["ancho_pt"], v["alto_pt"]], "transformacion": t, "vistas": [], "cotas": []})
        pg["vistas"].append({"id": v["id"], "tipo": v["tipo"], "rotulo": v["rotulo"], "codigo": v["codigo"],
                             "relacion": v["relacion"], "caja": _caja(v["bounding_box"], v["bbox_pdf"], t)})
    origen = _origen_geometria(instancia_id)
    if origen and not paginas:
        p = filas("""SELECT p.*, d.nombre_original, d.version_documento FROM paginas p
                     JOIN documentos d ON d.id=p.documento_id WHERE d.plano_id_legacy=? AND p.numero=?""", *origen)
        if p:
            p = p[0]
            paginas[p["id"]] = {"pagina_id": p["id"], "documento": p["nombre_original"],
                                "version": p["version_documento"], "pagina": p["numero"],
                                "imagen": f"/api/planos/{origen[0]}/imagen/{origen[1]}",
                                "tamano_pt": [p["ancho_pt"], p["alto_pt"]],
                                "transformacion": json.loads(p["transformacion_json"] or "{}") or None,
                                "vistas": [], "cotas": []}
    for pg in paginas.values():
        vistas = [v["id"] for v in pg["vistas"]]
        cotas = filas(f"""SELECT m.id, m.valor_mm, m.valor_original, m.unidad_original, m.tipo_fuente, m.confianza,
                                 o.vista_id, o.bounding_box, o.valor_json, e.bbox_pdf
                          FROM medidas m JOIN observaciones o ON o.id=m.observacion_id
                          LEFT JOIN evidencias e ON e.id=m.evidencia_id
                          WHERE o.pagina_id=? AND o.vigente=1 AND o.tipo='dimension'
                          {"AND (o.vista_id IS NULL OR o.vista_id IN (" + ",".join("?" * len(vistas)) + "))"
                           if vistas else ""} ORDER BY m.id""", pg["pagina_id"], *vistas)
        for c in cotas:
            valor = json.loads(c["valor_json"] or "{}")
            pg["cotas"].append({
                "id": c["id"], "valor_mm": c["valor_mm"], "texto": valor.get("texto_original", c["valor_original"]),
                "tipo_fuente": c["tipo_fuente"], "confianza": c["confianza"], "vista_id": c["vista_id"],
                "caja": _caja(c["bounding_box"], c["bbox_pdf"], pg["transformacion"]),
                "campos": [k for k, v in campos_plano.items() if v is not None and c["valor_mm"] is not None
                           and abs(float(v) - float(c["valor_mm"])) < 1]})
    return list(paginas.values())


def modelo_editor(instancia_id):
    instancia, ultima, despiece, plano, _ = _estado_editor(instancia_id)
    lectura, procedencia, conflictos = editor.aplicar(plano, _correcciones(instancia_id))
    receta = json.loads(ultima["receta_json"]) if ultima else {}
    piezas = receta.get("piezas", [])
    campos = [{**procedencia[c], "texto": editor.descripcion(plano, c)[0], "unidad": editor.descripcion(plano, c)[1],
               "exterior": editor.descripcion(plano, c)[2]} for c in editor.campos(plano)]
    medidas_plano = {c["campo"]: c["valor_plano"] for c in campos if c["unidad"] == "mm"}
    historial = _correcciones(instancia_id)
    return {"instancia": {k: instancia[k] for k in ("id", "nombre", "estado", "proyecto_id")},
            "revision": {k: ultima[k] for k in ("id", "version", "estado", "motivo", "creado")} if ultima else None,
            "lectura": lectura, "campos": campos, "conflictos": conflictos,
            "coherencia": editor.coherencia(lectura, [c["campo"] for c in campos if c["fuente"] == "MANUAL"]),
            "arbol": editor.arbol_mueble(receta) if receta else [],
            "piezas": [{k: p[k] for k in ("codigo", "modulo", "nombre", "cantidad", "largo", "ancho", "espesor")}
                       | {"material": (p["material"] or {}).get("nombre"), "formula": p.get("formula", {}),
                          "correcciones": p["evidencia"].get("correcciones", [])} for p in piezas],
            "esquema": (esq := editor.esquema(lectura, piezas)), "modelo3d": _modelo3d(lectura, receta, esq),
            "evidencias": evidencias_de(instancia_id, medidas_plano),
            "historial": [{**c, "texto": (editor.descripcion(plano, c["campo"])[0]
                                          if c["campo"] in procedencia else c["campo"])} for c in historial]}


def arbol_proyecto(proyecto_id):
    """Ambiente > mueble > módulos > componentes > piezas (§12), con la última revisión de cada mueble."""
    fila("SELECT id FROM proyectos WHERE id=?", proyecto_id)
    ambientes = filas("SELECT id, nombre FROM ambientes WHERE proyecto_id=? ORDER BY nombre", proyecto_id)
    muebles = filas("""SELECT i.id, i.nombre, i.estado, i.ambiente_id,
                              (SELECT receta_json FROM recetas_versiones v WHERE v.instancia_id=i.id
                               ORDER BY version DESC LIMIT 1) AS receta_json,
                              (SELECT estado FROM recetas_versiones v WHERE v.instancia_id=i.id
                               ORDER BY version DESC LIMIT 1) AS estado_receta,
                              (SELECT version FROM recetas_versiones v WHERE v.instancia_id=i.id
                               ORDER BY version DESC LIMIT 1) AS revision
                       FROM muebles_instancias i WHERE i.proyecto_id=? AND i.estado NOT IN ('fusionada','descartada')
                       ORDER BY i.id""", proyecto_id)
    grupos = [{"ambiente": a["nombre"], "ambiente_id": a["id"], "muebles": []} for a in ambientes]
    sin = {"ambiente": "Sin ambiente", "ambiente_id": None, "muebles": []}
    por_id = {g["ambiente_id"]: g for g in grupos}
    for m in muebles:
        receta = json.loads(m.pop("receta_json") or "{}")
        m["codigo"] = (receta.get("identificacion") or {}).get("codigo")
        m["modulos"] = editor.arbol_mueble(receta) if receta else []
        por_id.get(m["ambiente_id"], sin)["muebles"].append(m)
    return [g for g in grupos + [sin] if g["muebles"] or g["ambiente_id"]]


# --- revisiones de receta: validar, liberar, exportar y presupuestar (Fase 6, §9, §16, §18) ---

def _revision(receta_version_id):
    r = fila("SELECT * FROM recetas_versiones WHERE id=?", receta_version_id)
    ultima = fila("SELECT MAX(version) AS v FROM recetas_versiones WHERE instancia_id=?", r["instancia_id"])["v"]
    r["vigente"] = r["version"] == ultima
    r["receta"] = json.loads(r["receta_json"])
    return r


def _problemas(r, campos_revisados):
    if not r["receta"]:
        raise Error("Esta revisión es anterior a las recetas completas: recalculá el despiece para obtener una nueva.")
    materiales = {m["id"]: m for m in filas("SELECT * FROM materiales")}
    return estados_receta.problemas(r["receta"], bloqueos_de(r["instancia_id"]), campos_revisados, materiales)


def _cambiar_estado(r, estado, motivo):
    db().execute("UPDATE recetas_versiones SET estado=?, estado_motivo=?, estado_cambiado=? WHERE id=?",
                 (estado, motivo[:300], datetime.now().isoformat(timespec="seconds"), r["id"]))


def validar_receta(receta_version_id, campos_revisados=False):
    r = _revision(receta_version_id)
    error = estados_receta.puede_validar(r["estado"], r["vigente"])
    if error:
        raise Error(error)
    lista = _problemas(r, campos_revisados)
    bloqueos = [x for x in lista if x["nivel"] == "BLOCKER"]
    nuevo = "en_revision" if bloqueos else "validada"
    _cambiar_estado(r, nuevo, f"{len(bloqueos)} bloqueos" if bloqueos else "sin bloqueos; medidas revisadas")
    i = fila("SELECT proyecto_id FROM muebles_instancias WHERE id=?", r["instancia_id"])
    eventos.registrar(i["proyecto_id"], "receta", r["id"], "receta_validada" if not bloqueos else "receta_en_revision",
                      {"estado": r["estado"], "version": r["version"]},
                      {"estado": nuevo, "bloqueos": [b["texto"] for b in bloqueos],
                       "medidas_revisadas": bool(campos_revisados), "hash": r["hash_receta"]})
    db().commit()
    return {"id": r["id"], "estado": nuevo, "estado_spec": estados_receta.ESTADOS[nuevo], "problemas": lista}


def liberar_receta(receta_version_id, notas=""):
    """Aprobación explícita (§16): queda quién, cuándo, la revisión exacta (hash de su receta) y las notas."""
    r = _revision(receta_version_id)
    error = estados_receta.puede_liberar(r["estado"], r["vigente"])
    if error:
        raise Error(error)
    bloqueos = [x for x in _problemas(r, True) if x["nivel"] == "BLOCKER"]
    if bloqueos:  # algo cambió desde la validación (por ejemplo, un conflicto nuevo en la bandeja)
        raise Error("No se puede liberar: " + "; ".join(b["texto"] for b in bloqueos))
    ahora = datetime.now().isoformat(timespec="seconds")
    aid = insertar("aprobaciones", receta_version_id=r["id"], usuario=eventos.USUARIO, aprobado=ahora,
                   hash_receta=r["hash_receta"], notas=str(notas or "")[:500])
    _cambiar_estado(r, "liberada", f"aprobación {aid}")
    for anterior in filas("SELECT * FROM recetas_versiones WHERE instancia_id=? AND version<? AND estado<>'reemplazada'",
                          r["instancia_id"], r["version"]):
        _cambiar_estado(anterior, "reemplazada", f"reemplazada por la versión {r['version']}")
    i = fila("SELECT proyecto_id FROM muebles_instancias WHERE id=?", r["instancia_id"])
    eventos.registrar(i["proyecto_id"], "receta", r["id"], "receta_liberada", {"estado": "validada"},
                      {"estado": "liberada", "version": r["version"], "aprobacion": aid, "hash": r["hash_receta"],
                       "notas": str(notas or "")[:500]})
    db().commit()
    return {"id": r["id"], "estado": "liberada", "aprobacion": aid}


def exportar_receta(receta_version_id):
    """JSON versionado de la receta tal cual se guardó (§18). Solo una liberada es orden de fabricación."""
    r = _revision(receta_version_id)
    if not r["receta"]:
        raise Error("Esta revisión es anterior a las recetas completas: recalculá el despiece para exportarla.")
    aprobacion = filas("SELECT usuario, aprobado, hash_receta, notas FROM aprobaciones WHERE receta_version_id=? "
                       "ORDER BY id DESC LIMIT 1", r["id"])
    return {"formato": recetas_fab.FORMATO, "version_formato": recetas_fab.VERSION_FORMATO,
            "revision": r["version"], "estado": r["estado"], "estado_spec": estados_receta.ESTADOS[r["estado"]],
            "orden_de_fabricacion": r["estado"] == "liberada",
            "aviso": "" if r["estado"] == "liberada" else
            "NO ES UNA ORDEN DE FABRICACIÓN: la receta no está liberada.",
            "aprobacion": aprobacion[0] if aprobacion else None, "hash": r["hash_receta"],
            "receta_version_id": r["id"], "creado": r["creado"], "receta": r["receta"]}


def orden_de_receta(receta_version_id, parametros):
    """Documento de orden de fabricación y plan de corte (§17, §18), armado solo desde el snapshot guardado.
    Pantalla, Excel, PDF y JSON salen de este mismo documento."""
    exp = exportar_receta(receta_version_id)
    kerf, margen, sobrante = parametros
    return orden_fab.documento(exp, cortes.de_receta(exp["receta"], kerf, margen, sobrante))


def presupuestar_receta(receta_version_id, presupuesto_id, horas="0", elegidos=None):
    """Agrega la revisión a un presupuesto en borrador, vinculada a ella (§18). Placas y cantos salen de la
    receta; los herrajes, del material vinculado a su modelo o del que se elija acá."""
    from muebles import borrador, guardar_mueble
    r = _revision(receta_version_id)
    receta = r["receta"]
    if not receta:
        raise Error("Esta revisión es anterior a las recetas completas: recalculá el despiece para presupuestarla.")
    p = borrador(presupuesto_id)
    materiales = {m["id"]: m for m in filas("SELECT * FROM materiales")}
    elegidos = elegidos or {}
    faltan, lineas = [], []
    for x in receta["piezas"]:
        if not x["material"]:
            faltan.append(f"{x['codigo']} {x['nombre']} (placa)")
            continue
        canto = x["cantos"]["material"]
        if (x["cantos"]["lados_largo"] or x["cantos"]["lados_ancho"]) and not canto:
            faltan.append(f"{x['codigo']} {x['nombre']} (canto)")
            continue
        lineas.append({"tipo": "pieza", "nombre": f"{x['codigo']} {x['nombre']}", "material_id": x["material"]["id"],
                       "cantidad": str(x["cantidad"]), "largo": str(x["largo"]), "ancho": str(x["ancho"]),
                       "canto_id": canto["id"] if canto else None, "canto_largos": x["cantos"]["lados_largo"],
                       "canto_anchos": x["cantos"]["lados_ancho"]})
    for h in receta["herrajes"]:
        material = (h["material"] or {}).get("id") or elegidos.get(h["rol"])
        if not material:
            faltan.append(f"{h['nombre']} (elegí su material)")
            continue
        lineas.append({"tipo": "herraje", "nombre": h["nombre"], "material_id": int(material),
                       "cantidad": str(h["cantidad"]), "largo": "", "ancho": "", "canto_id": None,
                       "canto_largos": 0, "canto_anchos": 0})
    if faltan:
        raise Error("Faltan materiales para presupuestar: " + "; ".join(faltan) + ".")
    for x in lineas:
        if x["material_id"] not in materiales:
            raise Error("Un material de la receta ya no está en el catálogo.")
    dims = receta["dimensiones"]
    medidas = {"ancho": round(sum(d["ancho"] for d in dims)), "alto": round(max((d["alto"] for d in dims), default=0)),
               "prof": round(max((d["profundidad"] or 0 for d in dims), default=0))}
    mid = guardar_mueble(p, lineas, materiales, {}, f"{receta['identificacion']['nombre']} (revisión {r['version']})", 1,
                         numero(str(horas or "0"), 3, True), None,
                         {"medidas": medidas, "cambios": {}, "origen": "receta",
                          "receta_version": r["version"], "estado_receta": r["estado"], "hash": r["hash_receta"]})
    db().execute("UPDATE muebles SET receta_version_id=?, instancia_id=? WHERE id=?", (r["id"], r["instancia_id"], mid))
    i = fila("SELECT proyecto_id FROM muebles_instancias WHERE id=?", r["instancia_id"])
    eventos.registrar(i["proyecto_id"], "receta", r["id"], "receta_presupuestada", {},
                      {"presupuesto": p["id"], "mueble": mid, "version": r["version"], "estado": r["estado"]})
    db().commit()
    return {"mueble_id": mid}


def guardar_reglas(proyecto_id, f):
    """Guarda una versión nueva de reglas (del taller si proyecto_id es None), la deja en el historial y
    recalcula los despieces que dependen de ella. Todo en una transacción."""
    if proyecto_id is not None:
        fila("SELECT id FROM proyectos WHERE id=?", proyecto_id)
    antes = catalogo.vigentes(proyecto_id)
    rid = catalogo.guardar(proyecto_id, f, f.get("nombre") or "", f.get("motivo") or "")
    despues = catalogo.vigentes(proyecto_id)
    a, d = R.cambios(antes, despues)
    if not a and not d and not f.get("forzar"):
        db().rollback()
        raise Error("No cambió ninguna regla.")
    version = fila("SELECT version FROM reglas_constructivas WHERE id=?", rid)["version"]
    eventos.registrar(proyecto_id, "reglas", rid, "reglas_guardadas", a,
                      {**d, "version": version, "ambito": "proyecto" if proyecto_id else "taller"})
    motivo = (f"reglas {'del proyecto' if proyecto_id else 'del taller'} v{version}"
              + (f": {f['motivo']}" if f.get("motivo") else ""))
    proyectos = [proyecto_id] if proyecto_id is not None else [p["id"] for p in filas("SELECT id FROM proyectos")]
    recalculos = [r for p in proyectos for r in recalcular_proyecto(p, motivo)]
    return {"id": rid, "version": version, "recalculos": recalculos}


COLUMNAS_LECTURA = ("tipo_contenido", "ancho_pt", "alto_pt", "transformacion_json", "metricas_json", "ocr_json",
                    "texto_ocr", "version_motor")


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
    return oid


def _archivar_lectura(pagina_id):
    """Antes de releer una página: lo leído antes queda como historia (vigente=0), no se borra."""
    db().execute("UPDATE observaciones SET vigente=0 WHERE pagina_id=?", (pagina_id,))
    db().execute("UPDATE vistas SET vigente=0 WHERE pagina_id=?", (pagina_id,))
    db().execute("""UPDATE asociaciones_vistas SET estado_revision='obsoleta' WHERE estado_revision='pendiente'
                    AND (vista_a_id IN (SELECT id FROM vistas WHERE pagina_id=?)
                         OR vista_b_id IN (SELECT id FROM vistas WHERE pagina_id=?))""", (pagina_id, pagina_id))


def procesar_documento(documento_id):
    """Lee las páginas nuevas, modificadas o leídas con otra versión del motor, y reconcilia los muebles.

    Idempotente: una página ya leída con esta versión, o igual (por contenido) a una de la versión anterior
    del plano, no vuelve a analizarse ni crea muebles. Todo el reconocimiento es una sola transacción: si algo
    inesperado falla, no queda nada a medias (solo el registro del procesamiento fallido)."""
    d = fila("SELECT * FROM documentos WHERE id=?", documento_id)
    plano = fila("SELECT * FROM planos WHERE id=?", d["plano_id_legacy"])
    extraer_paginas(documento_id)
    try:
        return _procesar(d, plano)
    except Exception as e:
        db().rollback()
        insertar("procesamientos", documento_id=documento_id, version_motor=VERSION_MOTOR,
                 iniciado=datetime.now().isoformat(), finalizado=datetime.now().isoformat(), resumen_json="{}",
                 errores_json=json.dumps([{"pagina": None, "error": str(e)}]), estado="fallido")
        db().commit()
        raise


def _procesar(d, plano):
    documento_id = d["id"]
    pares, _ = emparejar_paginas(documento_id)
    motor_ocr = ocr.motor(config().get("ocr_motor", "auto"))
    proc_id = insertar("procesamientos", documento_id=documento_id, version_motor=VERSION_MOTOR,
                       iniciado=datetime.now().isoformat(), finalizado=None, resumen_json="{}", errores_json="[]",
                       estado="en_curso")
    resumen = {"paginas_nuevas": 0, "paginas_modificadas": 0, "paginas_sin_cambios": 0, "paginas_releidas": 0,
               "observaciones": 0, "observaciones_heredadas": 0, "instancias_nuevas": 0, "candidatos": 0,
               "medidas": 0, "paginas_por_tipo": {}, "paginas_sin_ocr": 0, "paginas_con_ocr": 0,
               "vistas": 0, "asociaciones": 0, "hallazgos": {}, "ocr": motor_ocr.estado()}
    errores, mapa_vistas, leidas = [], {}, []
    for p in filas("SELECT * FROM paginas WHERE documento_id=? ORDER BY numero", documento_id):
        estado, anterior_id = pares.get(p["numero"], ("nueva", None))
        ya_procesada = p["estado_procesamiento"] == "procesada"
        if ya_procesada and p["version_motor"] == VERSION_MOTOR:
            resumen["paginas_sin_cambios"] += 1
            continue
        if not ya_procesada and estado == "igual":
            anterior = fila("SELECT * FROM paginas WHERE id=?", anterior_id)
            if anterior["estado_procesamiento"] == "procesada" and anterior["version_motor"] == VERSION_MOTOR:
                # igual a una página de la versión anterior (aunque haya cambiado de lugar): hereda su lectura,
                # sus vistas y sus muebles; no se vuelve a reconocer
                resumen["paginas_sin_cambios"] += 1
                resumen["observaciones_heredadas"] += heredar_analisis(p["id"], anterior_id, proc_id, mapa_vistas)
                actualizar("paginas", p["id"], estado_procesamiento="procesada", procesado=datetime.now().isoformat())
                continue
        if ya_procesada:  # leída con otra versión del motor (auditoría #22)
            _archivar_lectura(p["id"])
            resumen["paginas_releidas"] += 1
        else:
            resumen["paginas_nuevas" if estado == "nueva" else "paginas_modificadas"] += 1
        try:
            leidas.append(_leer_pagina(d, plano, p, motor_ocr, proc_id, resumen))
        except Error as e:
            errores.append({"pagina": p["numero"], "error": str(e)})
            actualizar("paginas", p["id"], estado_procesamiento="error", procesado=datetime.now().isoformat())
    if d["reemplaza_documento_id"]:
        _heredar_asociaciones(mapa_vistas, proc_id)
    resumen["asociaciones"] = asociar_documento(documento_id, proc_id)["nuevas"]
    reconciliar(d, leidas, proc_id, resumen)
    actualizar("procesamientos", proc_id, finalizado=datetime.now().isoformat(), resumen_json=json.dumps(resumen),
               errores_json=json.dumps(errores), estado="con_errores" if errores else "completo")
    db().commit()
    return {"procesamiento_id": proc_id, "resumen": resumen, "errores": errores}


def _leer_pagina(d, plano, p, motor_ocr, proc_id, resumen):
    """Lee una página y guarda lo leído (sin crear muebles: eso es reconciliar()). Devuelve lo que hace
    falta para reconciliar: vistas, cuerpos de geometria.py y muebles nombrados en el texto."""
    def leer(pg):
        try:
            return texto_de(pg), lectura_pdf.analizar_pagina(pg, motor_ocr)
        except Error:
            raise
        except Exception as e:  # PDF con una estructura que PDFium no puede recorrer
            raise Error(f"No se pudo leer la página: {e}")
    texto_digital, analisis = pagina_de(plano["id"], p["numero"], leer)
    texto = texto_digital + ("\n" + analisis["texto_ocr"] if analisis["texto_ocr"] else "")
    # el detector de muebles lee el texto digital (igual que antes) y, si hubo OCR, también ese texto
    resultado_det = analizar(texto)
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
               texto_ocr=analisis["texto_ocr"], version_motor=VERSION_MOTOR)
    tipos = resumen["paginas_por_tipo"]
    tipos[analisis["tipo_contenido"]] = tipos.get(analisis["tipo_contenido"], 0) + 1
    if analisis["ocr"]["estado"] == "aplicado":
        resumen["paginas_con_ocr"] += 1
    elif analisis["ocr"]["estado"] in ("no_disponible", "error"):
        resumen["paginas_sin_ocr"] += 1
    # Fase 3: una fila por cada vista real de la hoja. Los cuerpos de geometria.py van a la vista interior.
    ids_vistas = _guardar_vistas(p["id"], analisis, bool(lectura_geom))
    resumen["vistas"] += len(ids_vistas)
    interior_id = _vista_interior(p["id"], analisis, ids_vistas) if lectura_geom else None
    leida = {"pagina": p, "texto": texto,
             "ambiente": None if resultado_det.get("general") else (resultado_det.get("ambiente") or None),
             "vistas": ids_vistas, "interior_id": interior_id, "cuerpos": [], "muebles": []}
    for o in normalizador.normalizar_analisis(resultado_det, analisis, lectura_geom, p["numero"]):
        if o["metodo"] == "geometria":
            vista_id = interior_id
        else:
            vista_id = ids_vistas[o["vista"]] if o.get("vista") is not None else None
        oid = _guardar_observacion(o, p["id"], d["id"], vista_id, None, proc_id)
        resumen["medidas"] += len(o.get("medidas", []))
        resumen["observaciones"] += 1
        if o["tipo"] == "cuerpo_geometria":
            leida["cuerpos"].append({"observacion_id": oid, "valor": o["valor"]})
        elif o["tipo"] == "mueble_detectado":
            leida["muebles"].append({"observacion_id": oid, "tipo": o["valor"]["tipo"]})
    actualizar("paginas", p["id"], estado_procesamiento="procesada", procesado=datetime.now().isoformat())
    return leida


# --- reconciliación (Fase 4, §8): cada mueble candidato se compara con los muebles del proyecto ---

TIPOS_DE_MUEBLE = ("interior", "frente", "planta", "lateral")  # una vista suelta de estos tipos es un candidato
PRIORIDAD_VISTA = {"interior": 0, "frente": 1, "planta": 2, "lateral": 3}


def _umbrales():
    """Pesos y umbrales de identidad.puntuar(), configurables en la tabla 'config' (identidad_<clave>)."""
    c = config()
    return {k: int(c.get(f"identidad_{k}", v)) for k, v in identidad.PESOS.items()}


def _vista_dict(v):
    datos = json.loads(v["datos_json"] or "{}")
    return {"id": v["id"], "pagina_id": v["pagina_id"], "tipo": v["tipo"], "codigo": v["codigo"] or None,
            "dimensiones": {k: d["mm"] for k, d in
                            reconocer_vistas.dimensiones_de(v["tipo"], datos.get("ejes") or {}).items()}}


def _juntar(vistas_c, extra_dims=None):
    """Código, dimensiones y contradicciones entre las vistas de un candidato."""
    conflictos, dims, codigos = [], {}, sorted({v["codigo"] for v in vistas_c if v["codigo"]})
    if len(codigos) > 1:
        conflictos.append("códigos distintos en sus vistas: " + ", ".join(codigos))
    valores = {}
    for v in vistas_c:
        for k, mm in v["dimensiones"].items():
            valores.setdefault(k, []).append((mm, v["tipo"]))
    for k, mm in (extra_dims or {}).items():
        valores.setdefault(k, []).append((float(mm), "dibujo"))
    for k, lista in valores.items():
        if max(x for x, _ in lista) - min(x for x, _ in lista) > identidad.TOLERANCIA_DISTINTA:
            conflictos.append(f"{identidad.NOMBRES[k]}: " + ", ".join(f"{x:g} mm en {t}" for x, t in lista))
        dims[k] = lista[0][0]
    return (codigos[0] if len(codigos) == 1 else None), dims, conflictos


def _candidatos(d, leidas):
    """Muebles candidatos de las páginas leídas en esta corrida (§8.2 paso 13)."""
    vistas = {v["id"]: _vista_dict(v) for l in leidas for v in filas(
        "SELECT * FROM vistas WHERE pagina_id=? AND vigente=1 AND tipo_detectado<>''", l["pagina"]["id"])}
    por_pagina = {l["pagina"]["id"]: l for l in leidas}
    asociaciones = filas("""SELECT a.* FROM asociaciones_vistas a JOIN vistas v ON v.id=a.vista_a_id
                            JOIN paginas p ON p.id=v.pagina_id WHERE p.documento_id=? AND v.vigente=1""", d["id"])
    pares = [(a["vista_a_id"], a["vista_b_id"], a["estado_revision"]) for a in asociaciones]
    grupos = asociar.grupos(list(vistas), [x for x in pares if x[0] in vistas and x[1] in vistas])
    agrupadas = {i for g in grupos for i in g}
    grupos += [[i] for i, v in vistas.items() if i not in agrupadas and v["tipo"] in TIPOS_DE_MUEBLE]
    salida, usadas = [], set()

    def base(pagina_id, origen):
        l = por_pagina[pagina_id]
        lugares = identidad.ubicaciones(l["texto"])
        return {"origen": origen, "pagina_id": pagina_id, "ambiente": l["ambiente"],
                "ubicacion": next(iter(lugares)) if len(lugares) == 1 else None,
                "tipo_mueble": l["muebles"][0]["tipo"] if len({m["tipo"] for m in l["muebles"]}) == 1 else None,
                "cadena": d["cadena_id"], "documento_id": d["id"], "observaciones": []}

    for l in leidas:  # cuerpos de geometria.py: cada uno es un mueble (o módulo) candidato
        for c in l["cuerpos"]:
            v = c["valor"]
            vistas_c = [l["interior_id"]]
            grupo = next((g for g in grupos if l["interior_id"] in g), None)
            if grupo and len(l["cuerpos"]) == 1:  # un solo cuerpo: el grupo de vistas es el de ese mueble
                vistas_c = sorted(grupo, key=lambda i: (PRIORIDAD_VISTA.get(vistas[i]["tipo"], 9), i))
            usadas.update(vistas_c)
            codigo, dims, conflictos = _juntar([vistas[i] for i in vistas_c if i in vistas],
                                               {k: v[k] for k in ("ancho", "alto") if v.get(k)})
            salida.append({**base(l["pagina"]["id"], "geometria"), "nombre": v["nombre"], "vistas": vistas_c,
                           "codigo": codigo, "dimensiones": dims, "conflictos": conflictos,
                           "observaciones": [c["observacion_id"]]})
    for g in grupos:
        if usadas & set(g):
            continue
        ordenadas = sorted(g, key=lambda i: (PRIORIDAD_VISTA.get(vistas[i]["tipo"], 9), i))
        principal = vistas[ordenadas[0]]
        codigo, dims, conflictos = _juntar([vistas[i] for i in ordenadas])
        numero = por_pagina[principal["pagina_id"]]["pagina"]["numero"]
        nombre = f"Mueble {codigo}" if codigo else f"Mueble sin código ({principal['tipo']}, pág. {numero})"
        salida.append({**base(principal["pagina_id"], "vistas"), "nombre": nombre, "vistas": ordenadas,
                       "codigo": codigo, "dimensiones": dims, "conflictos": conflictos})
    con_candidato = {c["pagina_id"] for c in salida}
    for l in leidas:
        if l["pagina"]["id"] in con_candidato:
            # hay dibujo: lo que nombra el texto es una pista del candidato de esa página, no otro mueble
            solos = [c for c in salida if c["pagina_id"] == l["pagina"]["id"]]
            if len(solos) == 1:
                solos[0]["observaciones"] += [m["observacion_id"] for m in l["muebles"]]
            continue
        for m in l["muebles"]:  # sin dibujo: el mueble que nombra el texto (como antes de la Fase 4)
            salida.append({**base(l["pagina"]["id"], "texto"), "nombre": m["tipo"], "tipo_mueble": m["tipo"],
                           "vistas": [], "codigo": None, "dimensiones": {}, "conflictos": [],
                           "observaciones": [m["observacion_id"]]})
    for c in salida:
        c["tipos_vista"] = sorted({vistas[i]["tipo"] for i in c["vistas"] if i in vistas})
    return salida


def atributos_de_instancia(instancia_id):
    """Lo que se sabe de un mueble, para compararlo (identidad.puntuar): de sus vistas, de los hallazgos
    que lo formaron, de sus observaciones y del ambiente asignado a mano."""
    i = fila("SELECT * FROM muebles_instancias WHERE id=?", instancia_id)
    m = {"id": instancia_id, "codigos": set(), "dimensiones": {}, "tipos_vista": set(), "cadenas": set(),
         "documentos": set(), "ambiente": ambiente_de_instancia(instancia_id), "ubicacion": None, "tipo_mueble": None}

    def dimension(k, mm, documento_id):
        if not any(abs(e["mm"] - mm) <= identidad.TOLERANCIA_IGUAL and e["documento_id"] == documento_id
                   for e in m["dimensiones"].get(k, [])):
            m["dimensiones"].setdefault(k, []).append({"mm": mm, "documento_id": documento_id})

    for v in filas("""SELECT v.*, p.documento_id, d.cadena_id FROM vistas_instancias vi JOIN vistas v ON v.id=vi.vista_id
                      JOIN paginas p ON p.id=v.pagina_id JOIN documentos d ON d.id=p.documento_id
                      WHERE vi.instancia_id=? AND vi.estado_revision<>'rechazada' AND v.vigente=1""", instancia_id):
        x = _vista_dict(v)
        if x["codigo"]:
            m["codigos"].add(x["codigo"])
        if v["tipo"] in TIPOS_DE_MUEBLE:
            m["tipos_vista"].add(v["tipo"])
        m["cadenas"].add(v["cadena_id"])
        m["documentos"].add(v["documento_id"])
        for k, mm in x["dimensiones"].items():
            dimension(k, mm, v["documento_id"])
    for h in filas("""SELECT h.atributos_json, h.documento_id, d.cadena_id FROM hallazgos h
                      JOIN documentos d ON d.id=h.documento_id
                      WHERE (h.instancia_id=? OR h.decision_instancia_id=?)
                      AND NOT (h.estado_revision='resuelto' AND h.decision='descartar')""", instancia_id, instancia_id):
        a = json.loads(h["atributos_json"])
        m["cadenas"].add(h["cadena_id"])
        if a.get("codigo"):
            m["codigos"].add(a["codigo"])
        m["tipos_vista"].update(a.get("tipos_vista") or [])
        for k, mm in (a.get("dimensiones") or {}).items():
            dimension(k, mm, h["documento_id"])
        m["ubicacion"] = m["ubicacion"] or a.get("ubicacion")
        m["tipo_mueble"] = m["tipo_mueble"] or a.get("tipo_mueble")
    for o in filas("""SELECT o.tipo, o.valor_json, p.documento_id, d.cadena_id FROM observaciones o
                      JOIN paginas p ON p.id=o.pagina_id JOIN documentos d ON d.id=p.documento_id
                      WHERE o.instancia_id=? AND o.vigente=1""", instancia_id):
        v = json.loads(o["valor_json"])
        m["cadenas"].add(o["cadena_id"])
        if o["tipo"] == "mueble_detectado":
            m["tipo_mueble"] = m["tipo_mueble"] or v.get("tipo")
        elif o["tipo"] == "cuerpo_geometria":
            for k in ("ancho", "alto"):
                if v.get(k):
                    dimension(k, float(v[k]), o["documento_id"])
    if i["ambiente_id"]:  # el ambiente asignado a mano manda sobre la ubicación leída
        a = fila("SELECT * FROM ambientes WHERE id=?", i["ambiente_id"])
        lugares = identidad.ubicaciones(a["nombre"])
        m["ubicacion"] = next(iter(lugares)) if len(lugares) == 1 else a["nombre"].upper()
    return m


def _vincular_vistas(instancia_id, vistas_ids, hallazgo_id, estado, principal_origen):
    """Vincula las vistas del candidato al mueble. La principal es 'origen' si el mueble nace de este
    candidato; las demás quedan 'asociada', ligadas a la asociación entre vistas que las une (si se
    rechaza esa asociación, el vínculo cae con ella)."""
    if not vistas_ids:
        return
    principal = vistas_ids[0]
    marcas = ",".join("?" * len(vistas_ids))
    asociaciones = filas(f"""SELECT * FROM asociaciones_vistas WHERE estado_revision IN ('pendiente','confirmada')
                             AND vista_a_id IN ({marcas}) AND vista_b_id IN ({marcas})""", *vistas_ids, *vistas_ids)
    enlace, alcanzadas, frontera = {}, {principal}, [principal]
    while frontera:  # recorrido desde la vista principal por las asociaciones del grupo
        actual = frontera.pop()
        for a in asociaciones:
            for x, y in ((a["vista_a_id"], a["vista_b_id"]), (a["vista_b_id"], a["vista_a_id"])):
                if x == actual and y not in alcanzadas:
                    alcanzadas.add(y)
                    enlace[y] = a["id"]
                    frontera.append(y)
    for vid in vistas_ids:
        if filas("SELECT id FROM vistas_instancias WHERE instancia_id=? AND vista_id=?", instancia_id, vid):
            continue
        insertar("vistas_instancias", instancia_id=instancia_id, vista_id=vid,
                 relacion="origen" if principal_origen and vid == principal else "asociada",
                 asociacion_id=enlace.get(vid), hallazgo_id=hallazgo_id, estado_revision=estado,
                 creado=datetime.now().isoformat())


def _asignar_observaciones(instancia_id, observaciones):
    if observaciones:
        db().execute(f"UPDATE observaciones SET instancia_id=? WHERE id IN ({','.join('?' * len(observaciones))})",
                     (instancia_id, *observaciones))


def _crear_instancia(d, c, hallazgo_id, estado_vinculo="pendiente"):
    dims = c["dimensiones"]
    iid = _instancia_de(d["proyecto_id"], c.get("tipo_mueble") or c["nombre"], c.get("ambiente"), dims.get("ancho"),
                        dims.get("alto"), dims.get("prof"), nombre=c["nombre"])
    _vincular_vistas(iid, c["vistas"], hallazgo_id, estado_vinculo, True)
    _asignar_observaciones(iid, c["observaciones"])
    return iid


def reconciliar(d, leidas, proc_id, resumen):
    """§8.2 pasos 13-19: cada candidato termina en un estado de §8.1 y queda en la bandeja de revisión.
    NEW crea un mueble (en borrador, nunca aprobado solo); MATCHED_EXISTING suma la evidencia al mueble
    existente; los demás estados no crean ni cambian muebles hasta que decida una persona."""
    umbrales = _umbrales()
    for c in _candidatos(d, leidas):
        ya = filas(f"""SELECT DISTINCT vi.instancia_id FROM vistas_instancias vi JOIN muebles_instancias i
                       ON i.id=vi.instancia_id WHERE vi.estado_revision<>'rechazada'
                       AND i.estado NOT IN ('fusionada','descartada')
                       AND vi.vista_id IN ({",".join("?" * len(c["vistas"])) or "NULL"})""", *c["vistas"])
        existentes = [r["id"] for r in filas("""SELECT id FROM muebles_instancias WHERE proyecto_id=?
                                                AND estado NOT IN ('fusionada','descartada') ORDER BY id""",
                                             d["proyecto_id"])]
        muebles = {i: atributos_de_instancia(i) for i in existentes}
        comparaciones = [identidad.puntuar(c, m, umbrales) for m in muebles.values()]
        if len(ya) == 1:  # una vista del grupo ya es de un mueble (heredada de una página igual)
            estado, motivo, existente = "MATCHED_EXISTING", "una de sus vistas ya es de este mueble", ya[0]["instancia_id"]
        else:
            estado, motivo, elegida = identidad.decidir(c, comparaciones, c["conflictos"], muebles, umbrales)
            existente = elegida["instancia_id"] if elegida else None
        atributos = {k: c[k] for k in ("nombre", "codigo", "dimensiones", "ambiente", "ubicacion", "tipo_mueble",
                                       "tipos_vista")}
        hid = insertar("hallazgos", proyecto_id=d["proyecto_id"], documento_id=d["id"], pagina_id=c["pagina_id"],
                       procesamiento_id=proc_id, origen=c["origen"], estado=estado, motivo=motivo,
                       atributos_json=json.dumps(atributos, ensure_ascii=False),
                       comparaciones_json=json.dumps(sorted(comparaciones, key=lambda r: -r["puntaje"])[:3],
                                                     ensure_ascii=False),
                       conflictos_json=json.dumps(c["conflictos"], ensure_ascii=False),
                       observaciones_json=json.dumps(c["observaciones"]), instancia_existente_id=existente,
                       creado=datetime.now().isoformat())
        for vid in c["vistas"]:
            insertar("hallazgos_vistas", hallazgo_id=hid, vista_id=vid)
        if estado == "NEW":
            iid = _crear_instancia(d, c, hid)
            actualizar("hallazgos", hid, instancia_id=iid)
            resumen["instancias_nuevas"] += 1
            resumen["candidatos"] += len(generar_candidatos(iid, confirmar=False))
        elif estado == "MATCHED_EXISTING":
            _vincular_vistas(existente, c["vistas"], hid, "pendiente", False)
            _asignar_observaciones(existente, c["observaciones"])
            actualizar("hallazgos", hid, instancia_id=existente)
        resumen["hallazgos"][estado] = resumen["hallazgos"].get(estado, 0) + 1


DECISIONES = {"mismo": "es el mismo mueble", "distinto": "es otro mueble", "descartar": "no es un mueble"}


def resolver_hallazgo(hallazgo_id, decision, instancia_id=None, motivo=""):
    """La decisión de una persona sobre un hallazgo (§8.2 paso 20): queda con su puntaje y sus factores en
    el historial. 'mismo': su evidencia pasa al mueble elegido; 'distinto': es un mueble aparte; 'descartar':
    no es un mueble (si había creado uno, queda descartado). Nada se borra."""
    if decision not in DECISIONES:
        raise Error("La decisión tiene que ser 'mismo', 'distinto' o 'descartar'.")
    h = fila("SELECT * FROM hallazgos WHERE id=?", hallazgo_id)
    if h["estado_revision"] == "resuelto":
        raise Error("Este hallazgo ya se resolvió.")
    d = fila("SELECT * FROM documentos WHERE id=?", h["documento_id"])
    a = json.loads(h["atributos_json"])
    vistas_ids = [v["vista_id"] for v in filas("SELECT vista_id FROM hallazgos_vistas WHERE hallazgo_id=? "
                                               "ORDER BY rowid", hallazgo_id)]
    observaciones = json.loads(h["observaciones_json"])
    ahora = datetime.now().isoformat()
    destino = None
    if decision == "mismo":
        try:
            destino = int(instancia_id or h["instancia_existente_id"] or 0)
        except (TypeError, ValueError):
            raise Error("El mueble elegido no es válido.")
        if not destino:
            raise Error("Elegí con qué mueble es el mismo.")
        otro = fila("SELECT * FROM muebles_instancias WHERE id=?", destino)
        if otro["proyecto_id"] != h["proyecto_id"] or otro["estado"] in ("fusionada", "descartada"):
            raise Error("Ese mueble no está activo en este proyecto.")
        if h["instancia_id"] and h["instancia_id"] != destino:  # había creado su propio mueble: se fusiona
            _fusionar(h["instancia_id"], destino)
            eventos.registrar(h["proyecto_id"], "instancia", h["instancia_id"], "instancia_fusionada",
                              {"estado": "borrador"}, {"estado": "fusionada", "en_instancia": destino,
                                                       "hallazgo": hallazgo_id})
        db().execute("UPDATE vistas_instancias SET estado_revision='confirmada' WHERE hallazgo_id=? AND instancia_id=?",
                     (hallazgo_id, destino))
        _vincular_vistas(destino, vistas_ids, hallazgo_id, "confirmada", False)
        _asignar_observaciones(destino, observaciones)
        if h["estado"] == "MODIFIED":
            cambios = next((c["cambios"] for c in json.loads(h["comparaciones_json"])
                            if c["instancia_id"] == destino), [])
            eventos.registrar(h["proyecto_id"], "instancia", destino, "instancia_modificada",
                              {x["dimension"]: x["antes"] for x in cambios},
                              {**{x["dimension"]: x["despues"] for x in cambios}, "hallazgo": hallazgo_id,
                               "documento": d["nombre_original"]})
    elif decision == "distinto":
        if h["instancia_id"] and h["estado"] == "MATCHED_EXISTING":  # se había sumado a otro mueble: se separa
            db().execute("UPDATE vistas_instancias SET estado_revision='rechazada' WHERE hallazgo_id=? AND instancia_id=?",
                         (hallazgo_id, h["instancia_id"]))
        if h["estado"] == "NEW" and h["instancia_id"]:
            destino = h["instancia_id"]
            db().execute("UPDATE vistas_instancias SET estado_revision='confirmada' WHERE hallazgo_id=? AND instancia_id=?",
                         (hallazgo_id, destino))
        else:
            destino = _crear_instancia(d, {**a, "vistas": vistas_ids, "observaciones": observaciones},
                                       hallazgo_id, "confirmada")
    else:
        if h["instancia_id"] and h["estado"] == "NEW":
            actualizar("muebles_instancias", h["instancia_id"], estado="descartada", actualizado=ahora)
        db().execute("UPDATE vistas_instancias SET estado_revision='rechazada' WHERE hallazgo_id=?", (hallazgo_id,))
    actualizar("hallazgos", hallazgo_id, estado_revision="resuelto", decision=decision, decision_instancia_id=destino,
               decision_motivo=str(motivo or "")[:300], usuario="local", revisado=ahora,
               instancia_id=h["instancia_id"] if decision == "descartar" else destino)
    comparacion = next((c for c in json.loads(h["comparaciones_json"]) if c["instancia_id"] == destino), None)
    eventos.registrar(h["proyecto_id"], "hallazgo", hallazgo_id, "hallazgo_resuelto",
                      {"estado": h["estado"], "motivo": h["motivo"]},
                      {"decision": decision, "instancia": destino,
                       "puntaje": comparacion["puntaje"] if comparacion else None,
                       "factores": (comparacion["a_favor"] + comparacion["en_contra"]) if comparacion else [],
                       "motivo": motivo or ""})
    db().commit()
    return {"id": hallazgo_id, "decision": decision, "instancia_id": destino}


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
                                                 WHERE p.documento_id=? AND v.tipo_detectado<>'' AND v.vigente=1
                                                 ORDER BY v.id""",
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
    vig = catalogo.vigentes(proyecto_id)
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
                              WHERE vi.instancia_id=? AND vi.estado_revision<>'rechazada' AND v.vigente=1
                              ORDER BY vi.id""", i["id"])
        i["bloqueos"] = bloqueos_de(i["id"])
        if i["versiones"]:
            ultima = i["versiones"][0]
            i["validacion"] = json.loads(ultima["despiece_json"]).get("validacion", [])
            i["reglas_cambiadas"] = _desactualizado(ultima, vig)
        else:
            i["validacion"], i["reglas_cambiadas"] = [], []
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
    """Compatibilidad con la Fase 1: guarda los cuatro valores como reglas del proyecto (confirmadas)."""
    fila("SELECT id FROM proyectos WHERE id=?", proyecto_id)
    f = cuerpo()
    antes = perfil_de(proyecto_id)
    valores = {"espesor": numero(f.get("espesor") or "18", 0), "luz": numero(f.get("luz") or "3", 0, True),
               "retiro": numero(f.get("retiro") or "0", 0, True), "fondo": numero(f.get("fondo") or "3", 1, True) / 10}
    rid = catalogo.guardar(proyecto_id, {"valores": valores}, f.get("nombre") or "Perfil del proyecto",
                           "perfil constructivo")
    eventos.registrar(proyecto_id, "perfil", rid, "perfil_guardado", antes, perfil_de(proyecto_id))
    recalcular_proyecto(proyecto_id, "perfil constructivo del proyecto")
    db().commit()
    return jsonify(perfil_de(proyecto_id))


@rutas.get("/proyectos/<int:proyecto_id>/reglas")
def ver_reglas(proyecto_id):
    fila("SELECT id FROM proyectos WHERE id=?", proyecto_id)
    return jsonify(catalogo.vista(proyecto_id))


@rutas.post("/proyectos/<int:proyecto_id>/reglas")
def guardar_reglas_proyecto(proyecto_id):
    r = guardar_reglas(proyecto_id, cuerpo())
    db().commit()
    return jsonify({**r, "reglas": catalogo.vista(proyecto_id)})


@rutas.get("/reglas")
def ver_reglas_taller():
    return jsonify(catalogo.vista(None))


@rutas.post("/reglas")
def guardar_reglas_taller():
    r = guardar_reglas(None, cuerpo())
    db().commit()
    return jsonify({**r, "reglas": catalogo.vista(None)})


@rutas.get("/recetas/<int:receta_version_id>")
def ver_receta(receta_version_id):
    r = _revision(receta_version_id)
    revisada = r["estado"] in ("validada", "liberada", "reemplazada")
    problemas = _problemas(r, revisada) if r["receta"] else []
    aprobaciones = filas("SELECT * FROM aprobaciones WHERE receta_version_id=? ORDER BY id", r["id"])
    return jsonify({"id": r["id"], "version": r["version"], "estado": r["estado"],
                    "estado_spec": estados_receta.ESTADOS[r["estado"]], "vigente": r["vigente"],
                    "motivo": r["motivo"], "estado_motivo": r["estado_motivo"], "hash": r["hash_receta"],
                    "receta": r["receta"], "problemas": problemas, "aprobaciones": aprobaciones})


@rutas.post("/recetas/<int:receta_version_id>/validar")
def validar_receta_ruta(receta_version_id):
    return jsonify(validar_receta(receta_version_id, bool(cuerpo().get("medidas_revisadas"))))


@rutas.post("/recetas/<int:receta_version_id>/liberar")
def liberar_receta_ruta(receta_version_id):
    return jsonify(liberar_receta(receta_version_id, cuerpo().get("notas", "")))


@rutas.get("/recetas/<int:receta_version_id>/exportar")
def exportar_receta_ruta(receta_version_id):
    return jsonify(exportar_receta(receta_version_id))


@rutas.get("/recetas/<int:receta_version_id>/orden")
def orden_ruta(receta_version_id):
    return jsonify(orden_de_receta(receta_version_id, cortes.parametros(request.args)))


@rutas.get("/recetas/<int:receta_version_id>/orden.<formato>")
def orden_archivo(receta_version_id, formato):
    import exportar
    if formato not in ("xlsx", "pdf", "json"):
        raise Error("Formato no válido: xlsx, pdf o json.")
    doc = orden_de_receta(receta_version_id, cortes.parametros(request.args))
    nombre = orden_fab.nombre_archivo(doc, formato)
    if formato == "xlsx":
        return send_file(exportar.libro_orden(doc), as_attachment=True, download_name=nombre)
    if formato == "pdf":
        return Response(orden_pdf.documento_pdf(doc), mimetype="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="{nombre}"'})
    salida = {**exportar_receta(receta_version_id), "orden": doc}
    return Response(json.dumps(salida, ensure_ascii=False, indent=2), mimetype="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


@rutas.post("/recetas/<int:receta_version_id>/presupuestar")
def presupuestar_receta_ruta(receta_version_id):
    c = cuerpo()
    return jsonify(presupuestar_receta(receta_version_id, c.get("presupuesto_id"), c.get("horas") or "0",
                                       c.get("materiales") or {}))


@rutas.get("/instancias/<int:instancia_id>/editor")
def editor_ruta(instancia_id):
    return jsonify(modelo_editor(instancia_id))


@rutas.post("/instancias/<int:instancia_id>/correcciones/vista-previa")
def vista_previa_ruta(instancia_id):
    return jsonify(vista_previa(instancia_id, cuerpo().get("cambios")))


@rutas.post("/instancias/<int:instancia_id>/correcciones")
def correcciones_ruta(instancia_id):
    c = cuerpo()
    return jsonify(aplicar_correcciones(instancia_id, c.get("cambios"), c.get("motivo")))


@rutas.post("/instancias/<int:instancia_id>/confirmar-campos")
def confirmar_campos_ruta(instancia_id):
    return jsonify(confirmar_campos(instancia_id, cuerpo().get("campos")))


@rutas.post("/instancias/<int:instancia_id>/correcciones/retirar")
def retirar_ruta(instancia_id):
    c = cuerpo()
    return jsonify(retirar_correccion(instancia_id, c.get("campo"), c.get("motivo")))


@rutas.get("/proyectos/<int:proyecto_id>/arbol")
def arbol_ruta(proyecto_id):
    return jsonify(arbol_proyecto(proyecto_id))


@rutas.post("/instancias/<int:instancia_id>/recalcular")
def recalcular(instancia_id):
    r = recalcular_instancia(instancia_id, "recalculado a pedido")
    if r["resultado"] == "omitido":
        db().rollback()
        raise Error(f"No se recalculó: {r['motivo']}.")
    db().commit()
    return jsonify(r)


# --- ambientes (Fase 1) e historial de cambios ---

def ambientes_sugeridos(instancia_id):
    """Ambientes que el TEXTO de las páginas donde aparece este mueble menciona. Es solo una pista
    para quien revisa (§7 de la especificación): nunca se asigna sola."""
    return [json.loads(r["valor_json"]) for r in filas(
        """SELECT DISTINCT valor_json FROM observaciones WHERE tipo='ambiente' AND vigente=1 AND pagina_id IN
           (SELECT pagina_id FROM observaciones WHERE instancia_id=? AND vigente=1
            UNION SELECT v.pagina_id FROM vistas_instancias vi JOIN vistas v ON v.id=vi.vista_id
                  WHERE vi.instancia_id=? AND vi.estado_revision<>'rechazada' AND v.vigente=1)
           ORDER BY valor_json""", instancia_id, instancia_id)]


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
        obs = filas("""SELECT tipo, valor_json FROM observaciones WHERE pagina_id=? AND vigente=1 AND tipo IN
                       ('escala','aviso','unidad_declarada') ORDER BY id""", p["id"])
        paginas.append({"numero": p["numero"], "estado": p["estado_procesamiento"], "version_motor": p["version_motor"],
                        "tipo_contenido": p["tipo_contenido"], "tamano_pt": [p["ancho_pt"], p["alto_pt"]],
                        "metricas": json.loads(p["metricas_json"]), "ocr": json.loads(p["ocr_json"]),
                        "escalas": [json.loads(o["valor_json"]) for o in obs if o["tipo"] == "escala"],
                        "unidades": [json.loads(o["valor_json"]) for o in obs if o["tipo"] == "unidad_declarada"],
                        "avisos": [json.loads(o["valor_json"]) for o in obs if o["tipo"] == "aviso"]})
    medidas = filas("""SELECT m.*, p.numero AS pagina, o.tipo AS observacion, o.bounding_box, o.valor_json,
                              e.bbox_pdf FROM medidas m
                       JOIN observaciones o ON o.id=m.observacion_id JOIN paginas p ON p.id=o.pagina_id
                       LEFT JOIN evidencias e ON e.id=m.evidencia_id
                       WHERE p.documento_id=? AND o.vigente=1 ORDER BY p.numero, m.id""", documento_id)
    for m in medidas:
        valor = json.loads(m.pop("valor_json"))
        m["texto_original"] = valor.get("texto_original", m["valor_original"])
        m["bounding_box"] = json.loads(m["bounding_box"]) if m["bounding_box"] else None
        m["bbox_pdf"] = json.loads(m["bbox_pdf"]) if m["bbox_pdf"] else None
    vistas = filas("""SELECT v.*, p.numero AS pagina,
                             (SELECT COUNT(*) FROM observaciones o WHERE o.vista_id=v.id AND o.tipo='dimension'
                              AND o.vigente=1) AS cotas
                      FROM vistas v JOIN paginas p ON p.id=v.pagina_id
                      WHERE p.documento_id=? AND v.tipo_detectado<>'' AND v.vigente=1
                      ORDER BY p.numero, v.id""", documento_id)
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


@rutas.get("/proyectos/<int:proyecto_id>/hallazgos")
def listar_hallazgos(proyecto_id):
    """Bandeja de revisión (§8.1): los hallazgos del proyecto, primero los pendientes."""
    fila("SELECT id FROM proyectos WHERE id=?", proyecto_id)
    nombres = {i["id"]: i["nombre"] for i in filas("SELECT id, nombre FROM muebles_instancias WHERE proyecto_id=?",
                                                    proyecto_id)}
    salida = filas("""SELECT h.*, d.nombre_original AS documento, d.version_documento, p.numero AS pagina
                      FROM hallazgos h JOIN documentos d ON d.id=h.documento_id LEFT JOIN paginas p ON p.id=h.pagina_id
                      WHERE h.proyecto_id=? ORDER BY h.estado_revision='resuelto', h.id DESC""", proyecto_id)
    for h in salida:
        h["atributos"] = json.loads(h.pop("atributos_json"))
        h["comparaciones"] = json.loads(h.pop("comparaciones_json"))
        h["conflictos"] = json.loads(h.pop("conflictos_json"))
        h.pop("observaciones_json")
        for c in h["comparaciones"]:
            c["nombre"] = nombres.get(c["instancia_id"], "")
        h["instancia"] = nombres.get(h["instancia_id"])
        h["instancia_existente"] = nombres.get(h["instancia_existente_id"])
        h["vistas"] = filas("""SELECT v.id, v.tipo, v.rotulo, v.codigo, pg.numero AS pagina FROM hallazgos_vistas hv
                               JOIN vistas v ON v.id=hv.vista_id JOIN paginas pg ON pg.id=v.pagina_id
                               WHERE hv.hallazgo_id=? ORDER BY hv.rowid""", h["id"])
    return jsonify(salida)


@rutas.post("/hallazgos/<int:hallazgo_id>/resolver")
def resolver_hallazgo_ruta(hallazgo_id):
    c = cuerpo()
    return jsonify(resolver_hallazgo(hallazgo_id, c.get("decision"), c.get("instancia_id"), c.get("motivo", "")))


@rutas.post("/vistas/<int:vista_id>/revision")
def revision_vista(vista_id):
    """{} confirma lo leído; {"tipo": ..., "codigo": ...} lo corrige."""
    c = cuerpo()
    return jsonify(revisar_vista(vista_id, c.get("tipo"), c.get("codigo")))


@rutas.post("/asociaciones/<int:asociacion_id>/resolver")
def resolver_asociacion_vistas(asociacion_id):
    c = cuerpo()
    return jsonify(resolver_asociacion(asociacion_id, c.get("decision"), c.get("motivo", "")))
