"""Catálogo de acciones del asistente (§13): lo único que puede proponer un intérprete, sea local o externo.

Cada acción tiene un tipo:
- consulta: lee y muestra; no cambia nada, se ejecuta enseguida;
- cambio: queda propuesta con su vista previa y solo se ejecuta cuando una persona la confirma.

Validar y aprobar o liberar una receta no son acciones del asistente: son decisiones de una persona en la
pantalla de la receta. Tampoco hay acciones para borrar.

validar() controla el esquema (sin campos de más, tipos, rangos y valores permitidos) y devuelve los parámetros
normalizados. esquema_json() da el mismo esquema en JSON Schema para un proveedor externo (herramientas estrictas).
Funciones puras.
"""
import math

from db import Error

COMPONENTES = ("estantes", "barrales", "divisiones", "bandejas")
OPERACIONES = ("sumar", "restar", "fijar")
CAMPOS_MEDIDA = ("ancho", "alto", "profundidad", "zocalo")

# parámetro: (tipo, requerido, opciones) — tipo: "entero", "numero", "texto" o una tupla de valores permitidos
ACCIONES = {
    "resumen_proyecto": {
        "tipo": "consulta", "titulo": "Resumen del proyecto",
        "descripcion": "Estado del proyecto: muebles, revisión y estado de cada receta, bloqueos y pendientes de "
                       "revisión. Para pedidos como '¿cómo está el proyecto?' o '¿qué falta?'.",
        "parametros": {}},
    "muebles_de_ambiente": {
        "tipo": "consulta", "titulo": "Muebles de un ambiente",
        "descripcion": "Qué muebles hay en un ambiente, con la evidencia de cada uno (documento, página y vista). "
                       "Para '¿qué muebles hay en la cocina?'.",
        "parametros": {"ambiente_id": ("entero", True, "id del ambiente, del contexto")}},
    "comparar_documento": {
        "tipo": "consulta", "titulo": "Qué cambió con un plano",
        "descripcion": "Resultado de la última lectura incremental de un documento: altas, coincidencias con muebles "
                       "existentes, cambios, posibles duplicados y conflictos. Para 'compará este PDF con el anterior'.",
        "parametros": {"documento_id": ("entero", True, "id del documento, del contexto")}},
    "explicar_receta": {
        "tipo": "consulta", "titulo": "Explicar la receta",
        "descripcion": "Estado de la última revisión de la receta de un mueble, sus bloqueos y advertencias y qué "
                       "falta para validarla. Para '¿por qué no puedo liberar?' o 'explicame la receta'.",
        "parametros": {"instancia_id": ("entero", True, "id del mueble, del contexto")}},
    "calcular_placas": {
        "tipo": "consulta", "titulo": "Calcular placas",
        "descripcion": "Plan de corte de la última revisión de un mueble con el optimizador (veta, corte de sierra y "
                       "margen): placas, aprovechamiento y sobrantes. Para 'calculá las placas'.",
        "parametros": {"instancia_id": ("entero", True, "id del mueble, del contexto")}},
    "analizar_planos": {
        "tipo": "cambio", "titulo": "Analizar los planos",
        "descripcion": "Lee los planos del proyecto que todavía no se analizaron y reconoce los muebles, sin duplicar "
                       "los existentes. Para 'analizá todos los planos'.",
        "parametros": {}},
    "cambiar_cantidad": {
        "tipo": "cambio", "titulo": "Cambiar una cantidad",
        "descripcion": "Corrige la cantidad de estantes, barrales, divisiones o bandejas de un módulo de un mueble; "
                       "crea una revisión nueva de la receta. Para 'agregá dos estantes' o 'sacá un barral'.",
        "parametros": {"instancia_id": ("entero", True, "id del mueble"),
                       "modulo": ("entero", True, "número de módulo, desde 1"),
                       "componente": (COMPONENTES, True, "qué se cambia"),
                       "operacion": (OPERACIONES, True, "sumar o restar a lo que hay, o fijar la cantidad"),
                       "cantidad": ("entero", True, "cuántos sumar o restar, o la cantidad final")}},
    "corregir_medida": {
        "tipo": "cambio", "titulo": "Corregir una medida",
        "descripcion": "Corrige una medida que leyó mal el plano: ancho o alto de un módulo, profundidad o zócalo "
                       "del mueble. Crea una revisión nueva. Solo con un valor que dio la persona.",
        "parametros": {"instancia_id": ("entero", True, "id del mueble"),
                       "campo": (CAMPOS_MEDIDA, True, "qué medida"),
                       "modulo": ("entero", False, "número de módulo, desde 1 (para ancho y alto)"),
                       "valor_mm": ("numero", True, "valor nuevo en milímetros, dicho por la persona")}},
    "cambiar_espesor": {
        "tipo": "cambio", "titulo": "Cambiar el espesor de la caja",
        "descripcion": "Cambia el espesor de las placas de la caja en las reglas del proyecto (o elige la placa del "
                       "catálogo con ese espesor) y recalcula los muebles: cada uno queda en una revisión nueva. "
                       "Solo con un valor que dio la persona.",
        "parametros": {"espesor_mm": ("numero", True, "espesor nuevo en milímetros, dicho por la persona")}},
    "generar_receta": {
        "tipo": "cambio", "titulo": "Generar la receta",
        "descripcion": "Genera o recalcula la receta en borrador de un mueble desde el plano y las reglas vigentes, "
                       "con sus bloqueos, fuentes y pendientes. Para 'generá la receta'.",
        "parametros": {"instancia_id": ("entero", True, "id del mueble")}},
}

RANGOS = {"cantidad": (0, 50), "modulo": (1, 50), "valor_mm": (1, 10000), "espesor_mm": (3, 60),
          "instancia_id": (1, 10 ** 12), "ambiente_id": (1, 10 ** 12), "documento_id": (1, 10 ** 12)}


def validar(accion, parametros):
    """Parámetros normalizados de una acción del catálogo, o Error con el motivo (§13: validación de esquema)."""
    if accion not in ACCIONES:
        raise Error(f"El asistente propuso una acción que no existe: '{accion}'.")
    if not isinstance(parametros, dict):
        raise Error("Los parámetros de la acción no son un objeto.")
    definicion = ACCIONES[accion]["parametros"]
    sobrantes = set(parametros) - set(definicion)
    if sobrantes:
        raise Error(f"La acción {accion} no lleva {', '.join(sorted(sobrantes))}.")
    salida = {}
    for nombre, (tipo, requerido, _) in definicion.items():
        v = parametros.get(nombre)
        if v is None:
            if requerido:
                raise Error(f"A la acción {accion} le falta {nombre}.")
            continue
        if isinstance(v, float) and not math.isfinite(v):
            raise Error(f"{nombre} tiene que ser un número.")
        if isinstance(tipo, tuple):
            if v not in tipo:
                raise Error(f"{nombre} tiene que ser {', '.join(tipo)}.")
        elif tipo == "entero":
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v != int(v):
                raise Error(f"{nombre} tiene que ser un número entero.")
            v = int(v)
        elif tipo == "numero":
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise Error(f"{nombre} tiene que ser un número.")
            v = int(v) if v == int(v) else round(float(v), 1)
        elif not isinstance(v, str):
            raise Error(f"{nombre} tiene que ser texto.")
        if nombre in RANGOS and not RANGOS[nombre][0] <= v <= RANGOS[nombre][1]:
            raise Error(f"{nombre} fuera de rango ({RANGOS[nombre][0]} a {RANGOS[nombre][1]}).")
        salida[nombre] = v
    if accion == "corregir_medida" and salida["campo"] in ("ancho", "alto") and "modulo" not in salida:
        raise Error("Para corregir el ancho o el alto hay que decir de qué módulo.")
    return salida


def esquema_json(accion):
    """El JSON Schema estricto de los parámetros (todas las propiedades requeridas; las opcionales admiten null)."""
    propiedades = {}
    for nombre, (tipo, requerido, ayuda) in ACCIONES[accion]["parametros"].items():
        if isinstance(tipo, tuple):
            p = {"type": "string", "enum": list(tipo)}
        else:
            p = {"type": {"entero": "integer", "numero": "number", "texto": "string"}[tipo]}
        if not requerido:
            p = {**p, "type": [p["type"], "null"]}
            if "enum" in p:
                p["enum"] = p["enum"] + [None]
        propiedades[nombre] = {**p, "description": ayuda}
    return {"type": "object", "properties": propiedades, "required": list(propiedades), "additionalProperties": False}


def herramientas():
    """Las acciones como herramientas estrictas para un proveedor externo: solo proponen, no ejecutan nada."""
    return [{"name": nombre, "description": f"[{a['tipo']}] {a['descripcion']}", "input_schema": esquema_json(nombre),
             "strict": True} for nombre, a in ACCIONES.items()]


def describir(accion, p, contexto):
    """Una línea en castellano de lo que hace la acción, con los nombres del contexto."""
    muebles = {m["id"]: m for m in contexto.get("muebles", [])}
    mueble = lambda: (lambda m: f"{m['codigo'] or ''} {m['nombre']}".strip() if m else f"mueble {p['instancia_id']}")(
        muebles.get(p.get("instancia_id")))
    if accion == "muebles_de_ambiente":
        nombre = next((a["nombre"] for a in contexto.get("ambientes", []) if a["id"] == p["ambiente_id"]), "?")
        return f"Muebles de {nombre}"
    if accion == "comparar_documento":
        return f"Qué cambió con el documento {p['documento_id']}"
    if accion in ("explicar_receta", "calcular_placas", "generar_receta"):
        return f"{ACCIONES[accion]['titulo']}: {mueble()}"
    if accion == "cambiar_cantidad":
        verbo = {"sumar": "sumar", "restar": "restar", "fijar": "dejar en"}[p["operacion"]]
        return f"{mueble()}, módulo {p['modulo']}: {verbo} {p['cantidad']} {p['componente']}"
    if accion == "corregir_medida":
        donde = f", módulo {p['modulo']}" if p.get("modulo") else ""
        return f"{mueble()}{donde}: {p['campo']} = {p['valor_mm']:g} mm"
    if accion == "cambiar_espesor":
        return f"Espesor de la caja: {p['espesor_mm']:g} mm"
    return ACCIONES[accion]["titulo"]
