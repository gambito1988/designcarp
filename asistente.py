"""Asistente de MuebleIA (Fase 10, §13 y §19): pedidos en lenguaje natural -> acciones estructuradas confirmadas.

Flujo:
1. contexto(): un resumen del proyecto (ambientes, muebles con sus módulos, documentos y reglas).
2. Un intérprete convierte el pedido en acciones del catálogo (muebleia/ai/acciones.py). Por defecto es el
   intérprete local (sin internet). Claude es opcional y queda desactivado salvo que se active aceptando qué se
   envía (contexto_para_enviar(): sin PDF, clientes, precios, ni nombres del proyecto o de archivos).
3. Cada acción se valida contra el esquema y el alcance (los ids tienen que ser de este proyecto).
4. Las consultas se ejecutan enseguida. Los cambios quedan "propuesta", con su vista previa calculada por las
   funciones deterministas de siempre (vista previa del editor, o simulando la operación en una transacción que
   se deshace) y con la "base" sobre la que se calcularon.
5. Una persona confirma o descarta. Al confirmar, si la base cambió, se rechaza. Si toca algo aprobado (una
   receta liberada o un presupuesto aprobado), hace falta además aceptar eso explícitamente. Lo aprobado nunca
   se modifica: los cambios crean revisiones nuevas en borrador.
Todo queda en asistente_acciones y en el historial del proyecto.
"""
import json
from datetime import datetime

from flask import Blueprint, jsonify, request

import catalogo
import incremental as inc
from db import Error, db, fila, filas, insertar, texto
from muebleia import eventos
from muebleia.ai import acciones as A
from muebleia.ai import claude, local
from muebleia.editor import modelo as editor

rutas = Blueprint("asistente", __name__, url_prefix="/api/asistente")

PROVEEDORES = ("local", "claude")
QUE_SE_ENVIA = ("Se envía a Anthropic el pedido que escribís y un resumen del proyecto: los ambientes, los muebles "
                "(código, nombre, medidas y cantidades de cada módulo, estado de la receta), los documentos (número, "
                "versión, páginas y si ya se analizaron) y el espesor y la placa de la caja. No se envían los PDF, los "
                "clientes, los precios, ni el nombre del proyecto o de los archivos. La credencial se toma de "
                "`ant auth login` o de ANTHROPIC_API_KEY y no se guarda en el programa.")


# --- configuración del proveedor (§19: explicar qué se envía y poder desactivarlo) ---

def configuracion():
    c = {r["clave"]: r["valor"] for r in filas("SELECT * FROM config WHERE clave LIKE 'asistente_%'")}
    try:
        import anthropic  # noqa: F401
        sdk = True
    except ImportError:
        sdk = False
    return {"proveedor": c.get("asistente_proveedor", "local"), "modelo": c.get("asistente_modelo", claude.MODELO),
            "aceptado": c.get("asistente_aceptado", ""), "sdk_instalado": sdk, "que_se_envia": QUE_SE_ENVIA}


def guardar_configuracion(f):
    proveedor = f.get("proveedor") or "local"
    if proveedor not in PROVEEDORES:
        raise Error("Proveedor no válido: local o claude.")
    valores = {"asistente_proveedor": proveedor}
    if proveedor == "claude":
        if not f.get("acepto_envio"):
            raise Error("Para usar Claude tenés que aceptar qué datos se envían.")
        modelo = texto(f.get("modelo") or claude.MODELO, "modelo")[:60]
        if not modelo.startswith("claude-"):
            raise Error("El modelo tiene que ser uno de Claude (por ejemplo claude-opus-5-5).")
        valores.update(asistente_modelo=modelo, asistente_aceptado=datetime.now().isoformat(timespec="seconds"))
    antes = configuracion()
    for clave, valor in valores.items():
        db().execute("INSERT OR REPLACE INTO config(clave, valor) VALUES(?, ?)", (clave, valor))
    eventos.registrar(None, "asistente", 0, "asistente_configurado", {"proveedor": antes["proveedor"]},
                      {"proveedor": proveedor, "modelo": valores.get("asistente_modelo")})
    db().commit()
    return configuracion()


# --- contexto ---

def _ultima(instancia_id):
    v = filas("SELECT * FROM recetas_versiones WHERE instancia_id=? ORDER BY version DESC LIMIT 1", instancia_id)
    return v[0] if v else None


def contexto(proyecto_id):
    fila("SELECT id FROM proyectos WHERE id=?", proyecto_id)
    ambientes = filas("SELECT id, nombre FROM ambientes WHERE proyecto_id=? ORDER BY id", proyecto_id)
    nombre_ambiente = {a["id"]: a["nombre"] for a in ambientes}
    muebles = []
    for i in filas("""SELECT id, nombre, estado, ambiente_id FROM muebles_instancias
                      WHERE proyecto_id=? AND estado NOT IN ('fusionada','descartada') ORDER BY id""", proyecto_id):
        v = _ultima(i["id"])
        receta = json.loads(v["receta_json"] or "{}") if v else {}
        lectura = (json.loads(v["despiece_json"]).get("lectura") or {}) if v else {}
        muebles.append({
            "id": i["id"], "codigo": (receta.get("identificacion") or {}).get("codigo"), "nombre": i["nombre"],
            "ambiente_id": i["ambiente_id"], "ambiente": nombre_ambiente.get(i["ambiente_id"]), "estado": i["estado"],
            "revision": v["version"] if v else None, "estado_receta": v["estado"] if v else None,
            "profundidad": lectura.get("profundidad"), "zocalo": lectura.get("zocalo"),
            "modulos": [{"numero": k + 1, "nombre": m.get("nombre"), "ancho": m.get("ancho"), "alto": m.get("alto"),
                         **{c: m.get(c, 0) for c in A.COMPONENTES}, "puertas": len(m.get("puertas", [])),
                         "cajones": len(m.get("cajones", []))} for k, m in enumerate(lectura.get("modulos", []))]})
    documentos = filas("""SELECT d.id, d.nombre_original AS nombre, d.version_documento AS version,
                                 COUNT(p.id) AS paginas,
                                 SUM(CASE WHEN p.estado_procesamiento='procesada' THEN 0 ELSE 1 END) AS sin_analizar
                          FROM documentos d LEFT JOIN paginas p ON p.documento_id=d.id
                          WHERE d.proyecto_id=? AND d.estado='activo' GROUP BY d.id ORDER BY d.id""", proyecto_id)
    for d in documentos:
        d["analizado"] = bool(d["paginas"]) and not d.pop("sin_analizar")
    vig = catalogo.vigentes(proyecto_id)
    placa = vig["selecciones"].get("placa_caja")
    return {"ambientes": ambientes, "muebles": muebles, "documentos": documentos,
            "reglas": {"espesor_caja_mm": vig["reglas"]["espesor"]["valor"],
                       "placa_caja": fila("SELECT nombre FROM materiales WHERE id=?", placa)["nombre"] if placa else None}}


def contexto_para_enviar(ctx):
    """Lo que se manda a un proveedor externo: sin nombres de archivo (pueden llevar datos del cliente)."""
    return {**ctx, "documentos": [{k: v for k, v in d.items() if k != "nombre"} for d in ctx["documentos"]]}


# --- alcance, base y lo aprobado ---

def _instancia(proyecto_id, instancia_id):
    i = filas("SELECT * FROM muebles_instancias WHERE id=? AND proyecto_id=?", instancia_id, proyecto_id)
    if not i or i[0]["estado"] in ("fusionada", "descartada"):
        raise Error(f"El mueble {instancia_id} no es de este proyecto.")
    return i[0]


def _alcance(proyecto_id, accion, p):
    """§13: permisos. Cada id tiene que ser de este proyecto."""
    if "instancia_id" in p:
        _instancia(proyecto_id, p["instancia_id"])
    if "ambiente_id" in p and not filas("SELECT id FROM ambientes WHERE id=? AND proyecto_id=?", p["ambiente_id"],
                                        proyecto_id):
        raise Error(f"El ambiente {p['ambiente_id']} no es de este proyecto.")
    if "documento_id" in p and not filas("SELECT id FROM documentos WHERE id=? AND proyecto_id=?", p["documento_id"],
                                         proyecto_id):
        raise Error(f"El documento {p['documento_id']} no es de este proyecto.")


def _pendientes(proyecto_id):
    return [d["id"] for d in contexto(proyecto_id)["documentos"] if not d["analizado"]]


def _base(proyecto_id, accion, p):
    """El estado sobre el que se calculó la vista previa: si cambia antes de confirmar, la propuesta vence."""
    if accion == "analizar_planos":
        return {"pendientes": _pendientes(proyecto_id)}
    if accion == "cambiar_espesor":
        muebles = [m["id"] for m in contexto(proyecto_id)["muebles"]]
        return {"aprobados": _aprobados(muebles), "reglas": fila("SELECT COALESCE(MAX(id), 0) AS n FROM reglas_constructivas")["n"],
                "revisiones": fila("""SELECT COALESCE(MAX(v.id), 0) AS n FROM recetas_versiones v
                                      JOIN muebles_instancias i ON i.id=v.instancia_id WHERE i.proyecto_id=?""",
                                   proyecto_id)["n"]}
    v = _ultima(p["instancia_id"])
    # "aprobados": si algo se libera o se aprueba después de proponer, la persona tiene que ver ese aviso primero
    return {"revision": v["id"] if v else None, "aprobados": _aprobados([p["instancia_id"]]),
            "correcciones": fila("SELECT COALESCE(MAX(id), 0) AS n FROM correcciones WHERE instancia_id=?",
                                 p["instancia_id"])["n"]}


def _aprobados(instancias):
    """Recetas liberadas y presupuestos aprobados de esos muebles: no se tocan, pero la persona tiene que saberlo."""
    if not instancias:
        return []
    marcas = ",".join("?" * len(instancias))
    salida = [f"La receta de {r['nombre']} revisión {r['version']} está liberada: no se modifica; el cambio crea una "
              "revisión nueva en borrador que habrá que validar y liberar."
              for r in filas(f"""SELECT v.version, i.nombre FROM recetas_versiones v
                                  JOIN muebles_instancias i ON i.id=v.instancia_id
                                  WHERE v.instancia_id IN ({marcas}) AND v.estado='liberada'""", *instancias)]
    salida += [f"El presupuesto N.º {p['id']} está aprobado con este mueble: no cambia; para cobrar el cambio hay que "
               "duplicarlo." for p in filas(f"""SELECT DISTINCT pr.id FROM muebles m
                                               JOIN presupuestos pr ON pr.id=m.presupuesto_id
                                               WHERE m.instancia_id IN ({marcas}) AND pr.estado='aprobado'""",
                                            *instancias)]
    return salida


def _simular(funcion):
    """Ejecuta una operación sin commit y la deshace: la vista previa sale del mismo código que la ejecución."""
    db().commit()
    try:
        return funcion()
    finally:
        db().rollback()


# --- consultas ---

def _tabla(titulo, columnas, filas_):
    return {"titulo": titulo, "columnas": columnas, "filas": [[("—" if v is None else v) for v in f] for f in filas_]}


def consultar(proyecto_id, accion, p):
    ctx = contexto(proyecto_id)
    muebles = {m["id"]: m for m in ctx["muebles"]}
    if accion == "resumen_proyecto":
        pendientes = fila("""SELECT COUNT(*) AS n FROM hallazgos WHERE proyecto_id=? AND estado_revision='pendiente'""",
                          proyecto_id)["n"]
        sin_analizar = sum(not d["analizado"] for d in ctx["documentos"])
        filas_ = []
        for m in ctx["muebles"]:
            v = _ultima(m["id"])
            bloqueos = (sum(x["nivel"] == "BLOCKER" for x in json.loads(v["despiece_json"]).get("validacion", []))
                        if v else 0) + len(inc.bloqueos_de(m["id"]))
            filas_.append([m["codigo"], m["nombre"], m["ambiente"], m["revision"], m["estado_receta"] or "sin receta",
                           bloqueos])
        return {"texto": f"{len(ctx['muebles'])} muebles, {len(ctx['documentos'])} documentos ({sin_analizar} sin "
                         f"analizar) y {pendientes} hallazgos pendientes de revisar.",
                "tablas": [_tabla("Muebles", ["Código", "Mueble", "Ambiente", "Revisión", "Receta", "Bloqueos"],
                                  filas_)]}
    if accion == "muebles_de_ambiente":
        ambiente = fila("SELECT nombre FROM ambientes WHERE id=?", p["ambiente_id"])["nombre"]
        filas_ = []
        for m in (x for x in ctx["muebles"] if x["ambiente_id"] == p["ambiente_id"]):
            vistas = filas("""SELECT d.nombre_original AS documento, pg.numero AS pagina, v.tipo, v.rotulo,
                                     vi.estado_revision FROM vistas_instancias vi
                              JOIN vistas v ON v.id=vi.vista_id JOIN paginas pg ON pg.id=v.pagina_id
                              JOIN documentos d ON d.id=pg.documento_id
                              WHERE vi.instancia_id=? AND vi.estado_revision<>'rechazada' AND v.vigente=1
                              ORDER BY vi.id""", m["id"])
            filas_.append([m["codigo"], m["nombre"], m["estado_receta"] or "sin receta",
                           "; ".join(f"{x['documento']} p.{x['pagina']} {x['tipo'] or ''} {x['rotulo'] or ''} "
                                     f"({x['estado_revision']})".replace("  ", " ") for x in vistas) or "sin vistas"])
        return {"texto": f"En {ambiente} hay {len(filas_)} muebles." if filas_ else
                f"En {ambiente} no hay muebles asignados.",
                "tablas": [_tabla("Muebles", ["Código", "Mueble", "Receta", "Evidencia (documento, página, vista)"],
                                  filas_)] if filas_ else []}
    if accion == "comparar_documento":
        d = fila("SELECT * FROM documentos WHERE id=?", p["documento_id"])
        proc = filas("""SELECT * FROM procesamientos WHERE documento_id=? AND estado<>'en_curso'
                        ORDER BY id DESC LIMIT 1""", d["id"])
        if not proc:
            return {"texto": f"{d['nombre_original']} (versión {d['version_documento']}) todavía no se analizó: pedí "
                             "«analizá los planos».", "tablas": []}
        resumen = json.loads(proc[0]["resumen_json"])
        hallazgos = filas("""SELECT h.estado, h.motivo, h.estado_revision, i.nombre AS mueble FROM hallazgos h
                             LEFT JOIN muebles_instancias i ON i.id=COALESCE(h.instancia_existente_id, h.instancia_id)
                             WHERE h.procesamiento_id=? ORDER BY h.id""", proc[0]["id"])
        anterior = (f", reemplaza la versión {d['version_documento'] - 1}" if d["reemplaza_documento_id"] else "")
        cuenta = ", ".join(f"{n} {e}" for e, n in sorted((resumen.get("hallazgos") or {}).items())) or "sin hallazgos"
        return {"texto": f"{d['nombre_original']} versión {d['version_documento']}{anterior}: "
                         f"{resumen.get('paginas_nuevas', 0)} páginas nuevas, {resumen.get('paginas_modificadas', 0)} "
                         f"modificadas, {resumen.get('paginas_sin_cambios', 0)} sin cambios; {cuenta}.",
                "tablas": [_tabla("Hallazgos", ["Estado", "Mueble", "Motivo", "Revisión"],
                                  [[h["estado"], h["mueble"], h["motivo"], h["estado_revision"]] for h in hallazgos])]}
    m = muebles[p["instancia_id"]]
    v = _ultima(m["id"])
    if not v:
        return {"texto": f"{m['nombre']} todavía no tiene receta: pedí «generá la receta».", "tablas": []}
    if accion == "explicar_receta":
        r = inc._revision(v["id"])
        if not r["receta"]:
            return {"texto": "Es una revisión anterior a las recetas completas: generá la receta de nuevo.",
                    "tablas": []}
        problemas = inc._problemas(r, False)
        bloqueos = [x for x in problemas if x["nivel"] == "BLOCKER"]
        falta = ("Para validarla hay que resolver los bloqueos de la tabla y revisar las medidas exteriores contra el "
                 "plano." if bloqueos else "No tiene bloqueos: falta revisar las medidas exteriores y validarla."
                 if v["estado"] in ("borrador", "en_revision") else "")
        return {"texto": f"{m['codigo'] or m['nombre']}, revisión {v['version']}: {v['estado']}. "
                         f"{len(bloqueos)} bloqueos y {len(problemas) - len(bloqueos)} avisos. {falta}".strip(),
                "tablas": [_tabla("Bloqueos y avisos", ["Nivel", "Origen", "Qué pasa"],
                                  [[x["nivel"], x.get("origen", ""), x["texto"]] for x in problemas])]}
    if accion == "calcular_placas":
        doc = inc.orden_de_receta(v["id"], (4, 10, 100))
        plan = next(s for s in doc["secciones"] if s["clave"] == "plan")
        return {"texto": f"Plan de corte de la revisión {v['version']} (corte de sierra 4 mm, margen 10 mm). "
                         + (doc["aviso"] or "Receta liberada.") + " Para cambiar los parámetros o descargarlo, abrí "
                         "«Orden y plan de corte».",
                "tablas": [_tabla("Plan de corte", [c["titulo"] for c in plan["columnas"]], plan["textos"])],
                "receta_version_id": v["id"], "huella": doc["huella"]}
    raise Error(f"La acción {accion} no es una consulta.")


# --- vista previa y ejecución de los cambios ---

def _cambios_editor(proyecto_id, p):
    """{campo: valor} para el editor (Fase 7) a partir de la acción."""
    _, _, _, plano, _ = inc._estado_editor(p["instancia_id"])
    actual, _, _ = editor.aplicar(plano, inc._correcciones(p["instancia_id"]))
    if "componente" in p:
        if p["modulo"] > len(actual["modulos"]):
            raise Error(f"El mueble tiene {len(actual['modulos'])} módulos.")
        campo = f"modulos.{p['modulo'] - 1}.{p['componente']}"
        hay = editor.leer(actual, campo) or 0
        nuevo = {"sumar": hay + p["cantidad"], "restar": hay - p["cantidad"], "fijar": p["cantidad"]}[p["operacion"]]
        if nuevo < 0:
            raise Error(f"Hay {hay:g} {p['componente']}: no se pueden sacar {p['cantidad']}.")
        if nuevo == hay:
            raise Error(f"Ya tiene {hay:g} {p['componente']}: no cambia nada.")
        return {campo: nuevo}
    if p["campo"] in ("ancho", "alto"):
        if p["modulo"] > len(actual["modulos"]):
            raise Error(f"El mueble tiene {len(actual['modulos'])} módulos.")
        return {f"modulos.{p['modulo'] - 1}.{p['campo']}": p["valor_mm"]}
    return {p["campo"]: p["valor_mm"]}


def _seleccion_espesor(proyecto_id, espesor):
    """Cómo se cambia el espesor sin inventar: si hay placa de caja elegida, se elige la placa del catálogo con ese
    espesor (si hay una sola); si no hay placa elegida, se cambia el valor de la regla del proyecto."""
    vig = catalogo.vigentes(proyecto_id)
    if vig["reglas"]["espesor"]["valor"] == espesor:
        raise Error(f"El espesor de la caja ya es {espesor:g} mm.")
    if not vig["selecciones"].get("placa_caja"):
        return {"valores": {"espesor": espesor}}, f"regla del proyecto: espesor de la caja {espesor:g} mm"
    placas = filas("SELECT id, nombre FROM materiales WHERE categoria='placa' AND espesor=? AND disponible=1 ORDER BY nombre",
                   round(espesor * 10))
    if not placas:
        raise Error(f"No hay ninguna placa de {espesor:g} mm en Materiales: cargala primero (con su espesor).")
    if len(placas) > 1:
        raise Error(f"Hay varias placas de {espesor:g} mm ({', '.join(x['nombre'] for x in placas)}): elegí cuál en "
                    "Reglas constructivas.")
    return {"selecciones": {"placa_caja": placas[0]["id"]}}, f"placa de la caja: {placas[0]['nombre']}"


def _resumen_recalculos(recalculos):
    filas_ = []
    for r in recalculos:
        cambios = r.get("cambios") or []
        filas_.append([r["nombre"], {"recalculado": f"revisión {r.get('version')}", "sin_cambios": "sin cambios",
                                     "omitido": "no se recalcula"}[r["resultado"]],
                       "; ".join(f"{c['que']}: {c['antes'] or '—'} → {c['despues'] or '—'}" for c in cambios[:8])
                       + (f" y {len(cambios) - 8} más" if len(cambios) > 8 else "") or r.get("motivo", "")])
    return _tabla("Muebles afectados", ["Mueble", "Resultado", "Qué cambia"], filas_)


def vista_previa(proyecto_id, accion, p):
    """El impacto de un cambio, calculado por las funciones de siempre, sin guardar nada."""
    if accion == "analizar_planos":
        pendientes = _pendientes(proyecto_id)
        if not pendientes:
            raise Error("Todos los planos del proyecto ya están analizados.")
        docs = [d for d in contexto(proyecto_id)["documentos"] if d["id"] in pendientes]
        return {"texto": f"Se van a leer {len(docs)} documentos. Lo reconocido queda en la bandeja para revisar; no se "
                         "aprueba ni se duplica ningún mueble.",
                "tablas": [_tabla("Documentos", ["Documento", "Versión", "Páginas"],
                                  [[d["nombre"], d["version"], d["paginas"]] for d in docs])], "aprobados": []}
    if accion in ("cambiar_cantidad", "corregir_medida"):
        cambios = _cambios_editor(proyecto_id, p)
        previa = inc.vista_previa(p["instancia_id"], cambios)
        return {"texto": "Se crea una revisión nueva de la receta con esta corrección. Lo que dice el plano no se pierde.",
                "cambios_editor": cambios,
                "tablas": [_tabla("Valores", ["Campo", "Plano", "Antes", "Después"],
                                  [[c["texto"], c["plano"], c["antes"], c["despues"]] for c in previa["campos"]]),
                           _tabla("Piezas y herrajes que cambian", ["Qué", "Antes", "Después"],
                                  [[c["que"], c["antes"], c["despues"]] for c in previa["cambios"]])],
                "bloqueos": [b["texto"] for b in previa["nuevos_bloqueos"]],
                "aprobados": _aprobados([p["instancia_id"]])}
    if accion == "cambiar_espesor":
        f, como = _seleccion_espesor(proyecto_id, p["espesor_mm"])
        res = _simular(lambda: inc.guardar_reglas(proyecto_id, {**f, "motivo": "vista previa del asistente"}))
        return {"texto": f"Se guarda una versión nueva de las reglas del proyecto ({como}) y se recalculan sus muebles: "
                         "cada uno que cambie queda en una revisión nueva en borrador.",
                "reglas": f, "tablas": [_resumen_recalculos(res["recalculos"])],
                "aprobados": _aprobados([r["instancia"] for r in res["recalculos"] if r["resultado"] == "recalculado"])}
    if accion == "generar_receta":
        if _ultima(p["instancia_id"]):
            r = _simular(lambda: inc.recalcular_instancia(p["instancia_id"], "vista previa del asistente"))
            if r["resultado"] == "sin_cambios":
                raise Error("La receta ya está al día con el plano y las reglas vigentes: no hay nada que generar.")
            if r["resultado"] == "omitido":
                raise Error(f"No se puede recalcular: {r['motivo']}.")
            return {"texto": f"Se recalcula la receta con las reglas vigentes: queda la revisión {r['version']} en "
                             "borrador, con sus bloqueos y pendientes.",
                    "tablas": [_resumen_recalculos([r])], "aprobados": _aprobados([p["instancia_id"]])}
        bloqueos = inc.bloqueos_de(p["instancia_id"])
        if bloqueos:
            raise Error("Primero resolvé la bandeja de revisión: " + "; ".join(b["texto"] for b in bloqueos) + ".")
        if not inc._origen_geometria(p["instancia_id"]):
            raise Error("Este mueble no viene de un cuerpo dibujado en el plano: no hay medidas para generar la "
                        "receta sin inventarlas.")
        return {"texto": "Se genera la revisión 1 de la receta en borrador desde el plano, con sus bloqueos, fuentes, "
                         "reglas y pendientes.", "tablas": [], "aprobados": []}
    raise Error(f"La acción {accion} no es un cambio.")


def _ejecutar(proyecto_id, a, p, previa):
    motivo = f"pedido al asistente: {a['pedido']}"[:300]
    if a["accion"] == "analizar_planos":
        salida = []
        for d in json.loads(a["base_json"])["pendientes"]:
            r = inc.procesar_documento(d)
            salida.append({"documento": d, "resumen": r["resumen"], "errores": r["errores"]})
        return {"documentos": salida}
    if a["accion"] in ("cambiar_cantidad", "corregir_medida"):
        return inc.aplicar_correcciones(p["instancia_id"], previa["cambios_editor"], motivo)
    if a["accion"] == "cambiar_espesor":
        r = inc.guardar_reglas(proyecto_id, {**previa["reglas"], "motivo": motivo})
        db().commit()
        return {"version_reglas": r["version"], "recalculos": [{k: x.get(k) for k in ("nombre", "resultado", "version")}
                                                               for x in r["recalculos"]]}
    if a["accion"] == "generar_receta":
        if _ultima(p["instancia_id"]):
            r = inc.recalcular_instancia(p["instancia_id"], motivo)
            db().commit()
            return {k: r.get(k) for k in ("resultado", "version")}
        return inc.confirmar_instancia(p["instancia_id"])
    raise Error("Acción desconocida.")


# --- pedidos, confirmación y registro ---

def _fila(a):
    a = dict(a)
    for k in ("parametros", "vista_previa", "base", "resultado"):
        a[k] = json.loads(a.pop(k + "_json"))
    a["titulo"] = A.ACCIONES[a["accion"]]["titulo"]
    return a


def historial(proyecto_id, limite=50):
    return [_fila(a) for a in filas("SELECT * FROM asistente_acciones WHERE proyecto_id=? ORDER BY id DESC LIMIT ?",
                                    proyecto_id, limite)]


def interpretar(proyecto_id, pedido):
    """El pedido interpretado por el proveedor configurado, sin validar todavía."""
    c = configuracion()
    ctx = contexto(proyecto_id)
    if c["proveedor"] == "claude":
        if not c["aceptado"]:
            raise Error("Para usar Claude primero aceptá qué datos se envían.")
        return f"claude:{c['modelo']}", ctx, claude.interpretar(pedido, contexto_para_enviar(ctx), c["modelo"])
    return "local", ctx, local.interpretar(pedido, ctx)


def pedir(proyecto_id, pedido):
    pedido = texto(pedido, "pedido")[:500]
    proveedor, ctx, interpretado = interpretar(proyecto_id, pedido)
    mensajes = [interpretado["texto"]] if interpretado["texto"] else []
    ids = []
    for propuesta in interpretado["acciones"]:
        accion = propuesta.get("accion")
        try:
            p = A.validar(accion, propuesta.get("parametros") or {})
            _alcance(proyecto_id, accion, p)
            tipo = A.ACCIONES[accion]["tipo"]
            base = previa = resultado = {}
            if tipo == "consulta":
                resultado = consultar(proyecto_id, accion, p)
            else:
                base = _base(proyecto_id, accion, p)
                previa = vista_previa(proyecto_id, accion, p)
        except Error as e:
            db().rollback()
            mensajes.append(f"{A.ACCIONES.get(accion, {}).get('titulo', accion)}: {e}")
            continue
        ids.append(insertar("asistente_acciones", proyecto_id=proyecto_id, pedido=pedido, proveedor=proveedor,
                            accion=accion, tipo=tipo, parametros_json=json.dumps(p, ensure_ascii=False),
                            descripcion=A.describir(accion, p, ctx),
                            vista_previa_json=json.dumps(previa, ensure_ascii=False),
                            base_json=json.dumps(base), estado="consultada" if tipo == "consulta" else "propuesta",
                            resultado_json=json.dumps(resultado, ensure_ascii=False), usuario=eventos.USUARIO,
                            creado=datetime.now().isoformat(timespec="seconds")))
        db().commit()
    acciones = [_fila(fila("SELECT * FROM asistente_acciones WHERE id=?", i)) for i in ids]
    return {"proveedor": proveedor, "texto": " ".join(mensajes), "acciones": acciones}


def confirmar(accion_id, acepto_aprobados=False):
    a = fila("SELECT * FROM asistente_acciones WHERE id=?", accion_id)
    if a["estado"] != "propuesta":
        raise Error("Esa acción del asistente ya fue decidida.")
    p, previa = json.loads(a["parametros_json"]), json.loads(a["vista_previa_json"])
    try:
        A.validar(a["accion"], p)
        _alcance(a["proyecto_id"], a["accion"], p)
        if _base(a["proyecto_id"], a["accion"], p) != json.loads(a["base_json"]):
            raise Error("El proyecto cambió desde que se calculó esta propuesta: descartala y pedila de nuevo.")
    except Error:
        db().rollback()
        raise
    if previa.get("aprobados") and not acepto_aprobados:
        raise Error("Este cambio toca algo aprobado: confirmá que lo entendiste (no se modifica lo aprobado; se crea "
                    "una revisión nueva).")
    ahora = datetime.now().isoformat(timespec="seconds")
    db().execute("UPDATE asistente_acciones SET estado='confirmada', decidido_por=?, decidido=? WHERE id=?",
                 (eventos.USUARIO, ahora, accion_id))
    db().commit()
    try:
        resultado = _ejecutar(a["proyecto_id"], a, p, previa)
    except Exception as e:  # noqa: BLE001 — se registra la falla y se informa
        db().rollback()
        db().execute("UPDATE asistente_acciones SET estado='fallida', resultado_json=? WHERE id=?",
                     (json.dumps({"error": str(e)}, ensure_ascii=False), accion_id))
        eventos.registrar(a["proyecto_id"], "asistente", accion_id, "asistente_fallo", {},
                          {"accion": a["accion"], "error": str(e)})
        db().commit()
        if isinstance(e, Error):
            raise
        raise Error(f"No se pudo ejecutar: {e}")
    db().execute("UPDATE asistente_acciones SET estado='ejecutada', resultado_json=? WHERE id=?",
                 (json.dumps(resultado, ensure_ascii=False, default=str), accion_id))
    eventos.registrar(a["proyecto_id"], "asistente", accion_id, "asistente_ejecuto", {"estado": "propuesta"},
                      {"accion": a["accion"], "parametros": p, "pedido": a["pedido"], "proveedor": a["proveedor"]})
    db().commit()
    return _fila(fila("SELECT * FROM asistente_acciones WHERE id=?", accion_id))


def descartar(accion_id):
    a = fila("SELECT * FROM asistente_acciones WHERE id=?", accion_id)
    if a["estado"] != "propuesta":
        raise Error("Esa acción del asistente ya fue decidida.")
    db().execute("UPDATE asistente_acciones SET estado='descartada', decidido_por=?, decidido=? WHERE id=?",
                 (eventos.USUARIO, datetime.now().isoformat(timespec="seconds"), accion_id))
    db().commit()
    return _fila(fila("SELECT * FROM asistente_acciones WHERE id=?", accion_id))


# --- rutas ---

def _cuerpo():
    return request.get_json(silent=True) or {}


@rutas.get("/configuracion")
def ver_configuracion():
    return jsonify(configuracion())


@rutas.post("/configuracion")
def cambiar_configuracion():
    return jsonify(guardar_configuracion(_cuerpo()))


@rutas.get("/proyectos/<int:proyecto_id>")
def ver_asistente(proyecto_id):
    ctx = contexto(proyecto_id)
    return jsonify({"configuracion": configuracion(), "historial": historial(proyecto_id),
                    "se_enviaria": contexto_para_enviar(ctx)})


@rutas.post("/proyectos/<int:proyecto_id>/pedir")
def pedir_ruta(proyecto_id):
    return jsonify(pedir(proyecto_id, _cuerpo().get("pedido")))


@rutas.post("/acciones/<int:accion_id>/confirmar")
def confirmar_ruta(accion_id):
    return jsonify(confirmar(accion_id, bool(_cuerpo().get("acepto_aprobados"))))


@rutas.post("/acciones/<int:accion_id>/descartar")
def descartar_ruta(accion_id):
    return jsonify(descartar(accion_id))
