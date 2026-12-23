"""Reglas constructivas (§10, §11): los valores que el despiece usa y que NO salen del plano.

Cada regla tiene un valor habitual del taller (los que desarme.py tenía fijos). Ese valor se sigue usando
para que el despiece se genere igual que antes, pero queda "sin confirmar": impide liberar para fabricación
(BLOCKER de §16) hasta que alguien lo confirme, cargue otro valor o elija una placa o un herraje que lo defina.

Precedencia, de menor a mayor:
1. valor habitual del taller (sin confirmar);
2. conjunto de reglas del taller (para todos los proyectos);
3. conjunto de reglas del proyecto;
4. la placa o el herraje elegidos, si su ficha define ese dato (§11: el espesor sale del material; las
   holguras, del herraje).

Funciones puras: reciben diccionarios y devuelven diccionarios.
"""

# clave: valor habitual, unidad, grupo, texto, de dónde puede salir (selección, parámetro de la ficha)
DEFINICIONES = {
    "espesor": (18, "mm", "caja", "Espesor de las placas de la caja", ("placa_caja", "espesor")),
    "fondo": (3, "mm", "caja", "Espesor del fondo", ("placa_fondo", "espesor")),
    "fondo_montaje": ("aplicado", "opción", "caja", "Montaje del fondo: aplicado por detrás, atornillado", None),
    "union_caja": ("tornillos", "opción", "caja", "Unión de laterales con techo y piso", None),
    "descuento_estante": (20, "mm", "caja", "Retiro de estantes y divisiones respecto del frente de la caja", None),
    "juego_estante": (1, "mm", "caja", "Juego total del estante regulable entre laterales", None),
    "luz": (3, "mm", "puertas", "Luz entre frentes (puertas y cajones)", ("bisagra", "luz")),
    "junta": (2, "mm", "puertas", "Separación entre la puerta cerrada y el cuerpo", ("bisagra", "junta")),
    "bisagras_por_alto": ([[900, 2], [1600, 3], [2000, 4], [2400, 5], [None, 6]], "tabla", "puertas",
                          "Bisagras por puerta según su alto (hasta tantos mm: tantas bisagras)", ("bisagra", "tabla")),
    "puerta_alta": (2000, "mm", "puertas", "Alto desde el que se avisa que una puerta puede torcerse", None),
    "retiro": (0, "mm", "cajones", "Retiro por lado de cajones o bandejas detrás de puertas", None),
    "holgura_corredera": (26, "mm", "cajones", "Holgura total de la corredera (los dos lados)",
                          ("corredera", "holgura")),
    "corredera_margen": (50, "mm", "cajones", "Espacio libre detrás de la corredera", ("corredera", "margen_fondo")),
    "corredera_largos": ([550, 500, 450, 400, 350, 300, 250], "lista mm", "cajones",
                         "Largos de corredera disponibles", ("corredera", "largos")),
    "cajon_descuento_alto": (60, "mm", "cajones", "Diferencia entre el alto del frente y el de la caja del cajón",
                             None),
    "bandeja_alto": (80, "mm", "cajones", "Alto del frente de una bandeja extraíble", None),
    "bandeja_zona": (100, "mm", "cajones", "Alto que ocupa cada bandeja al calcular suplementos", None),
    "soportes_por_estante": (4, "u", "herrajes", "Soportes por estante", None),
    "tornillos_caja": (12, "u", "herrajes", "Tornillos de armado por cuerpo", None),
    "tornillos_por_cajon": (8, "u", "herrajes", "Tornillos por cajón", None),
    "tornillos_por_bandeja": (4, "u", "herrajes", "Tornillos por bandeja o división", None),
    "tornillos_fondo_paso": (150, "mm", "herrajes", "Un tornillo de fondo cada tantos mm de perímetro", None),
    "zocalo_travesanos": (3, "u", "zocalo", "Travesaños del zócalo", None),
    "zocalo_retiro": (60, "mm", "zocalo", "Retiro de los travesaños del zócalo", None),
    "tornillos_zocalo": (12, "u", "zocalo", "Tornillos de armado del zócalo", None),
    "pandeo_estante": (900, "mm", "avisos", "Largo de estante desde el que se avisa que puede pandearse", None),
}
VALORES_TALLER = {k: d[0] for k, d in DEFINICIONES.items()}
# el desarme solo sabe armar el fondo aplicado y la caja atornillada (los tornillos de armado salen de las reglas)
OPCIONES = {"fondo_montaje": ("aplicado",), "union_caja": ("tornillos",)}
SELECCIONES = ("placa_caja", "placa_frente", "placa_fondo", "canto", "canto_frente", "bisagra", "corredera")
# lista (no diccionario): el orden se conserva al pasar por JSON
GRUPOS = [["caja", "Caja"], ["puertas", "Puertas"], ["cajones", "Cajones y bandejas"],
          ["herrajes", "Herrajes y tornillos"], ["zocalo", "Zócalo"], ["avisos", "Avisos"]]


def vacio():
    return {"valores": {}, "confirmadas": [], "selecciones": {}}


def validar_valor(clave, valor):
    """El valor que una persona carga para una regla, limpio, o ValueError con un mensaje legible."""
    if clave not in DEFINICIONES:
        raise ValueError(f"No existe la regla '{clave}'.")
    defecto, unidad, _, texto, _ = DEFINICIONES[clave]
    if clave in OPCIONES:
        if valor not in OPCIONES[clave]:
            raise ValueError(f"{texto}: las opciones son {', '.join(OPCIONES[clave])}.")
        return valor
    if clave == "bisagras_por_alto":
        return validar_tabla(valor, texto)
    if clave == "corredera_largos":
        return validar_largos(valor, texto)
    try:
        n = float(str(valor).replace(",", "."))
    except (TypeError, ValueError):
        raise ValueError(f"{texto}: tiene que ser un número.")
    if n < 0 or n > 5000:
        raise ValueError(f"{texto}: {n:g} {unidad} está fuera de rango.")
    if unidad == "u" and n != int(n):
        raise ValueError(f"{texto}: tiene que ser un número entero.")
    return int(n) if n == int(n) else n


def validar_tabla(valor, texto="Bisagras por alto"):
    """[[tope mm, cantidad], ..., [None, cantidad]]: topes crecientes y la última fila sin tope."""
    try:
        filas = [[None if t in (None, "") else float(t), int(n)] for t, n in valor]
    except (TypeError, ValueError):
        raise ValueError(f"{texto}: la tabla no es válida.")
    if not filas or filas[-1][0] is not None or any(t is None for t, _ in filas[:-1]):
        raise ValueError(f"{texto}: la última fila tiene que ser 'más alto' (sin tope) y las demás con tope.")
    topes = [t for t, _ in filas[:-1]]
    if topes != sorted(topes) or len(set(topes)) != len(topes) or any(n < 1 for _, n in filas):
        raise ValueError(f"{texto}: los topes tienen que crecer y cada cantidad ser al menos 1.")
    return [[None if t is None else (int(t) if t == int(t) else t), n] for t, n in filas]


def validar_largos(valor, texto="Largos de corredera"):
    try:
        largos = sorted({int(float(x)) for x in valor}, reverse=True)
    except (TypeError, ValueError):
        raise ValueError(f"{texto}: tienen que ser números.")
    if not largos or any(x <= 0 for x in largos):
        raise ValueError(f"{texto}: cargá al menos un largo.")
    return largos


def por_alto(tabla, alto):
    """Cantidad de bisagras para una puerta de ese alto, según la tabla."""
    return next(n for tope, n in tabla if tope is None or alto <= tope)


def resolver(capas, placas=None, herrajes=None):
    """Reglas vigentes a partir de las capas [(nombre, conjunto)] en orden de precedencia creciente.

    conjunto: {"valores": {clave: valor}, "confirmadas": [clave], "selecciones": {nombre: id}}.
    placas: {id: fila de materiales}; herrajes: {id: modelo con "parametros" y "estado"}.
    Devuelve {"reglas": {clave: {...}}, "selecciones": {nombre: id}, "elegidos": {nombre: descripción},
    "herrajes": {"bisagra": modelo|None, "corredera": modelo|None}, "avisos": [texto]}."""
    placas, herrajes = placas or {}, herrajes or {}
    reglas, selecciones, avisos = {}, {}, []
    for clave, (valor, unidad, grupo, texto, _) in DEFINICIONES.items():
        reglas[clave] = {"clave": clave, "valor": valor, "unidad": unidad, "grupo": grupo, "texto": texto,
                         "estado": "sin_confirmar", "origen": "valor habitual del taller"}
    for nombre, c in capas:
        for clave, valor in (c.get("valores") or {}).items():
            if clave in reglas:
                reglas[clave].update(valor=valor, estado="confirmada", origen=nombre)
        for clave in c.get("confirmadas") or ():
            if clave in reglas and reglas[clave]["estado"] == "sin_confirmar":
                reglas[clave].update(estado="confirmada", origen=f"{nombre} (valor habitual confirmado)")
        for s, i in (c.get("selecciones") or {}).items():
            if s in SELECCIONES and i:
                selecciones[s] = int(i)
    elegidos, modelos = {}, {"bisagra": None, "corredera": None}
    for s, i in selecciones.items():
        if s.startswith("placa") or s.startswith("canto"):
            p = placas.get(i)
            elegidos[s] = p["nombre"] if p else None
            if not p:
                avisos.append(f"La {s.replace('_', ' ')} elegida ya no está en el catálogo.")
        else:
            h = herrajes.get(i)
            modelos[s] = h
            elegidos[s] = f"{h['fabricante']} {h['modelo']}".strip() if h else None
            if not h:
                avisos.append(f"El modelo de {s} elegido ya no está en el catálogo.")
    for clave, (_, unidad, _, texto, fuente) in DEFINICIONES.items():
        if not fuente or fuente[0] not in selecciones:
            continue
        s, parametro = fuente
        if s.startswith("placa"):
            p = placas.get(selecciones[s])
            if not p or not p.get("espesor"):
                continue
            valor, estado, origen = p["espesor"] / 10, "confirmada", f"placa {p['nombre']}"
            valor = int(valor) if valor == int(valor) else valor
        else:
            h = modelos.get(s)
            if not h or parametro not in (h.get("parametros") or {}):
                continue
            valor = h["parametros"][parametro]
            estado = "confirmada" if h.get("estado") == "confirmado" else "sin_confirmar"
            origen = f"ficha de {s} {elegidos[s]}" + ("" if estado == "confirmada" else " (ficha sin verificar)")
        anterior = reglas[clave]
        if anterior["estado"] == "confirmada" and anterior["valor"] != valor and "habitual" not in anterior["origen"]:
            avisos.append(f"{texto}: el valor cargado ({_mostrar(anterior['valor'], unidad)}) no se usa; "
                          f"manda la {origen} ({_mostrar(valor, unidad)}).")
        anterior.update(valor=valor, estado=estado, origen=origen)
    return {"reglas": reglas, "selecciones": selecciones, "elegidos": elegidos, "herrajes": modelos,
            "avisos": avisos}


def _mostrar(valor, unidad):
    if isinstance(valor, list):
        return "tabla" if unidad == "tabla" else ", ".join(map(str, valor)) + " mm"
    return f"{valor:g} {unidad}" if isinstance(valor, (int, float)) else str(valor)


def valores(vigentes):
    """{clave: valor} para pasarle a desarme.desarmar()."""
    return {k: r["valor"] for k, r in vigentes["reglas"].items()}


def validar(vigentes, usadas):
    """Validación de §16 de las reglas que un despiece usó: lista de {nivel, clave, texto}."""
    salida = []
    for clave in sorted(usadas, key=list(DEFINICIONES).index):
        r = vigentes["reglas"][clave]
        if r["estado"] != "confirmada":
            fuente = DEFINICIONES[clave][4]
            sugerencia = {"bisagra": " o elegí un modelo de bisagra con su ficha",
                          "corredera": " o elegí un modelo de corredera con su ficha",
                          "placa_caja": " o elegí la placa", "placa_fondo": " o elegí la placa del fondo"}.get(
                fuente[0] if fuente else "", "")
            salida.append({"nivel": "BLOCKER", "clave": clave,
                           "texto": f"Regla sin confirmar: {r['texto']} = {_mostrar(r['valor'], r['unidad'])} "
                                    f"({r['origen']}). Confirmala{sugerencia}: hasta entonces el despiece es un "
                                    "borrador y no se puede liberar para fabricación."})
    salida += [{"nivel": "WARNING", "clave": "", "texto": a} for a in vigentes["avisos"]]
    return salida


def cambios(antes, despues):
    """Diferencias entre dos conjuntos de reglas vigentes, para el historial: ({clave: antes}, {clave: después})."""
    a, d = {}, {}
    for k, r in despues["reglas"].items():
        previa = antes["reglas"].get(k, {})
        if previa.get("valor") != r["valor"] or previa.get("estado") != r["estado"]:
            a[k] = {"valor": previa.get("valor"), "estado": previa.get("estado")}
            d[k] = {"valor": r["valor"], "estado": r["estado"], "origen": r["origen"]}
    for s in SELECCIONES:
        if antes["elegidos"].get(s) != despues["elegidos"].get(s):
            a[s], d[s] = antes["elegidos"].get(s), despues["elegidos"].get(s)
    return a, d
