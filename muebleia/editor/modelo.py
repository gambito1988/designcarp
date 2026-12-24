"""Modelo editable de un mueble (§12): correcciones con procedencia, árbol y esquema 2D. Funciones puras.

La lectura del plano (geometria.leer) no se toca: las correcciones se aplican encima, sobre una copia, y cada
campo dice de dónde sale su valor (del dibujo vectorial o de una corrección manual) y si alguien lo revisó.

Campos (rutas dentro de la lectura):
- 'profundidad', 'zocalo';
- 'modulos.<i>.ancho', 'modulos.<i>.alto', 'modulos.<i>.estantes', '.barrales', '.divisiones', '.bandejas';
- 'modulos.<i>.puertas.<j>.ancho', 'modulos.<i>.puertas.<j>.alto', 'modulos.<i>.cajones.<j>' (alto).
Agregar o quitar puertas y cajones no se hace acá: hace falta saber sus medidas (Fase 10, con el asistente,
o una nueva lectura del plano).
"""
import json

TOLERANCIA = 0.5  # mm: dos valores a menos de esto son el mismo
CANTIDADES = {"estantes": "Estantes", "barrales": "Barrales", "divisiones": "Divisiones verticales",
              "bandejas": "Bandejas extraíbles"}
MEDIDAS_MODULO = {"ancho": "Ancho", "alto": "Alto"}
GLOBALES = {"profundidad": "Profundidad", "zocalo": "Alto del zócalo"}
EXTERIORES = ("profundidad", "ancho", "alto")  # los campos críticos de §16 que se revisan contra el plano

COMPONENTES = [("Caja", ("Lateral", "Techo y piso", "División")), ("Fondo", ("Fondo",)),
               ("Zócalo", ("Zócalo",)), ("Interior", ("Estante",)), ("Puertas", ("Puerta",)),
               ("Cajones y bandejas", ("Frente de cajón", "Lateral de cajón", "Contrafrente", "Fondo de cajón",
                                       "Bandeja", "Suplemento"))]
# se busca primero lo más específico: "Lateral de cajón" no es un lateral de la caja
_ORDEN_BUSQUEDA = sorted(((t, p) for t, ps in COMPONENTES for p in ps), key=lambda x: -len(x[1]))


def _partes(campo):
    return [int(p) if p.isdigit() else p for p in campo.split(".")]


def leer(lectura, campo):
    """Valor de un campo; KeyError/IndexError si no existe en esta lectura."""
    x = lectura
    for p in _partes(campo):
        x = x[p]
    return x


def escribir(lectura, campo, valor):
    partes = _partes(campo)
    x = lectura
    for p in partes[:-1]:
        x = x[p]
    x[partes[-1]]  # que exista
    x[partes[-1]] = valor


def descripcion(lectura, campo):
    """(texto, unidad, exterior) de un campo, en palabras del taller."""
    p = _partes(campo)
    if p[0] in GLOBALES and len(p) == 1:
        return GLOBALES[p[0]], "mm", p[0] == "profundidad"
    if p[0] != "modulos" or len(p) < 3 or not isinstance(p[1], int):
        raise ValueError(f"No se puede corregir «{campo}».")
    modulo = lectura["modulos"][p[1]]["nombre"]
    if len(p) == 3 and p[2] in MEDIDAS_MODULO:
        return f"{modulo} · {MEDIDAS_MODULO[p[2]]}", "mm", True
    if len(p) == 3 and p[2] in CANTIDADES:
        return f"{modulo} · {CANTIDADES[p[2]]}", "unidades", False
    if len(p) == 5 and p[2] == "puertas" and isinstance(p[3], int) and p[4] in ("ancho", "alto"):
        return f"{modulo} · Puerta {p[3] + 1} · {p[4]}", "mm", False
    if len(p) == 4 and p[2] == "cajones" and isinstance(p[3], int):
        return f"{modulo} · Cajón {p[3] + 1} · alto", "mm", False
    raise ValueError(f"No se puede corregir «{campo}».")


def validar(lectura, campo, valor):
    """El número que vale para ese campo, o ValueError con un texto para el usuario."""
    texto, unidad, _ = descripcion(lectura, campo)
    leer(lectura, campo)  # existe
    try:
        n = float(str(valor).replace(",", "."))
    except (TypeError, ValueError):
        raise ValueError(f"{texto}: escribí un número.")
    if unidad == "unidades":
        if n != int(n) or not 0 <= n <= 50:
            raise ValueError(f"{texto}: tiene que ser un número entero entre 0 y 50.")
        return int(n)
    minimo = 0 if campo == "zocalo" else 1
    if not minimo <= n <= 10000:
        raise ValueError(f"{texto}: tiene que estar entre {minimo} y 10000 mm.")
    return int(n) if n == int(n) else round(n, 1)


def campos(lectura):
    """Todos los campos que se pueden corregir en esta lectura, en orden."""
    salida = [c for c in GLOBALES if c in lectura]
    for i, m in enumerate(lectura["modulos"]):
        salida += [f"modulos.{i}.{k}" for k in MEDIDAS_MODULO]
        salida += [f"modulos.{i}.puertas.{j}.{k}" for j in range(len(m["puertas"])) for k in ("ancho", "alto")]
        salida += [f"modulos.{i}.cajones.{j}" for j in range(len(m["cajones"]))]
        salida += [f"modulos.{i}.{k}" for k in CANTIDADES if k in m]
    return salida


def _igual(a, b):
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) < TOLERANCIA


def vigentes(correcciones):
    """La última decisión de cada campo (las filas vienen en orden de carga)."""
    salida = {}
    for c in sorted(correcciones, key=lambda c: c["id"]):
        salida[c["campo"]] = c
    return salida


def aplicar(lectura_plano, correcciones):
    """(lectura corregida, procedencia por campo, conflictos BLOCKER).

    Un conflicto es una corrección o confirmación hecha sobre un valor del plano que ya no es el que el plano
    dice ahora (llegó una versión nueva del plano): hay dos fuentes distintas y decide una persona."""
    lectura = json.loads(json.dumps(lectura_plano))
    procedencia = {c: {"campo": c, "valor": leer(lectura_plano, c), "valor_plano": leer(lectura_plano, c),
                       "fuente": "VECTOR_DERIVED", "revisado": False, "correccion": None}
                   for c in campos(lectura_plano)}
    conflictos = []
    for campo, c in vigentes(correcciones).items():
        if c["tipo"] == "retiro":
            continue
        try:
            texto = descripcion(lectura_plano, campo)[0]
            plano = leer(lectura_plano, campo)
        except (KeyError, IndexError, ValueError):
            conflictos.append({"nivel": "BLOCKER", "clave": "correccion", "campo": campo, "origen": "correcciones",
                               "texto": f"La corrección de «{campo}» ya no corresponde: el plano no tiene ese "
                                        "elemento. Retirala."})
            continue
        if not _igual(plano, c["valor_plano"]):
            antes = "no lo indicaba" if c["valor_plano"] is None else f"decía {c['valor_plano']:g}"
            ahora = "no lo indica" if plano is None else f"dice {plano:g}"
            hecho = (f"lo corregiste a {c['valor_nuevo']:g}" if c["tipo"] == "correccion"
                     else "confirmaste ese valor")
            conflictos.append({"nivel": "BLOCKER", "clave": "correccion", "campo": campo, "origen": "correcciones",
                               "texto": f"{texto}: el plano {antes} cuando {hecho}, y ahora {ahora}. "
                                        "Decidí cuál vale (corregí de nuevo, confirmá o retirá la corrección)."})
        if c["tipo"] == "correccion":
            # la base guarda el valor como REAL: un entero vuelve a ser entero (4, no 4.0: cantidades y huellas)
            v = int(c["valor_nuevo"]) if float(c["valor_nuevo"]) == int(c["valor_nuevo"]) else c["valor_nuevo"]
            escribir(lectura, campo, v)
            procedencia[campo].update(valor=v, fuente="MANUAL", revisado=True)
        elif _igual(plano, c["valor_plano"]):
            procedencia[campo]["revisado"] = True
        procedencia[campo]["correccion"] = {k: c[k] for k in ("id", "tipo", "valor_plano", "valor_anterior",
                                                                "valor_nuevo", "motivo", "usuario", "creado")}
    if any(p["fuente"] == "MANUAL" for k, p in procedencia.items() if k.endswith(".ancho") and "puertas" not in k):
        lectura["ancho_total"] = sum(m["ancho"] for m in lectura["modulos"])
    return lectura, procedencia, conflictos


def coherencia(lectura, tocados):
    """Lo que deja de cerrar en un módulo después de corregirlo (solo en los módulos corregidos: lo leído del
    plano sin tocar se revisa en la bandeja, no acá)."""
    salida = []
    modulos = sorted({_partes(c)[1] for c in tocados if c.startswith("modulos.")})
    for i in modulos:
        m = lectura["modulos"][i]
        n, W, H = m["nombre"], m["ancho"], m["alto"]
        if m["puertas"]:
            suma = sum(p["ancho"] for p in m["puertas"])
            if abs(suma - W) > 3:
                salida.append({"nivel": "BLOCKER", "clave": "coherencia", "origen": "correcciones",
                               "texto": f"{n}: las puertas suman {suma:g} mm de ancho y el módulo mide {W:g} mm. "
                                        "Corregí también el ancho de las puertas (o el del módulo)."})
            for j, p in enumerate(m["puertas"]):
                if p["alto"] > H + 3:
                    salida.append({"nivel": "BLOCKER", "clave": "coherencia", "origen": "correcciones",
                                   "texto": f"{n}: la puerta {j + 1} ({p['alto']:g} mm) es más alta que el módulo "
                                            f"({H:g} mm)."})
        if sum(m["cajones"]) > H:
            salida.append({"nivel": "BLOCKER", "clave": "coherencia", "origen": "correcciones",
                           "texto": f"{n}: los cajones suman {sum(m['cajones']):g} mm y el módulo mide {H:g} mm."})
    return salida


def componente_de(nombre):
    for titulo, prefijo in _ORDEN_BUSQUEDA:
        if nombre.startswith(prefijo):
            return titulo
    return "Otros"


def arbol_mueble(receta):
    """Mueble > módulos > componentes > piezas, desde la receta de una revisión."""
    modulos = []
    for j in receta.get("jerarquia", []):
        piezas = [p for p in receta["piezas"] if p["modulo"] == j["modulo"]]
        grupos = []
        for titulo, _ in COMPONENTES + [("Otros", ())]:
            de_este = [p for p in piezas if componente_de(p["nombre"]) == titulo]
            if de_este:
                grupos.append({"componente": titulo, "piezas": [
                    {"codigo": p["codigo"], "nombre": p["nombre"], "cantidad": p["cantidad"], "largo": p["largo"],
                     "ancho": p["ancho"], "espesor": p["espesor"]} for p in de_este]})
        modulos.append({"modulo": j["modulo"], "codigo": j["codigo"], "componentes": grupos})
    return modulos


def esquema(lectura, piezas):
    """Dibujo 2D del modelo en mm (frente, planta y lateral), con origen arriba a la izquierda.

    Es un esquema derivado de las medidas, no un calco del plano: el plano no dice dónde va cada estante o
    cajón, así que los estantes se reparten parejo y los cajones van abajo (marcados como 'aproximado').
    Cada elemento lleva los códigos de las piezas que representa, para resaltarlas al elegirlas."""
    codigos = {}
    for p in piezas:
        codigos.setdefault((p["modulo"], p["nombre"]), []).append(p["codigo"])

    def cod(modulo, nombre, k=None):
        lista = codigos.get((modulo, nombre), [])
        if k is None:
            return lista
        return [lista[k]] if k < len(lista) else []

    z = lectura.get("zocalo") or 0
    alto_max = max((m["alto"] for m in lectura["modulos"]), default=0)
    total = sum(m["ancho"] for m in lectura["modulos"])
    prof = lectura.get("profundidad") or 0
    frente, lateral, planta, cotas = [], [], [], []
    x = 0
    for i, m in enumerate(lectura["modulos"]):
        n, W, H, e = m["nombre"], m["ancho"], m["alto"], m.get("espesor") or 18
        y0 = alto_max - H
        base = {"modulo": n, "indice": i}
        frente.append({**base, "tipo": "modulo", "x": x, "y": y0, "w": W, "h": H, "campo": f"modulos.{i}.ancho",
                       "codigos": []})
        frente += [{**base, "tipo": "lateral", "x": xx, "y": y0, "w": e, "h": H, "codigos": cod(n, "Lateral")}
                   for xx in (x, x + W - e)]
        frente += [{**base, "tipo": "techo", "x": x + e, "y": yy, "w": W - 2 * e, "h": e,
                    "codigos": cod(n, "Techo y piso")} for yy in (y0, y0 + H - e)]
        alto_cajones = sum(m["cajones"])
        yc = y0 + H - e
        for j, a in enumerate(m["cajones"]):
            yc -= a
            frente.append({**base, "tipo": "cajon", "x": x + e, "y": yc, "w": W - 2 * e, "h": a, "aproximado": True,
                           "campo": f"modulos.{i}.cajones.{j}", "codigos": cod(n, "Frente de cajón", j)})
        libre_arriba, libre_abajo = y0 + e, y0 + H - e - alto_cajones
        for k in range(m["estantes"]):
            yy = libre_arriba + (libre_abajo - libre_arriba) * (k + 1) / (m["estantes"] + 1)
            frente.append({**base, "tipo": "estante", "x": x + e, "y": yy - e / 2, "w": W - 2 * e, "h": e,
                           "aproximado": True, "campo": f"modulos.{i}.estantes", "codigos": cod(n, "Estante")})
        for k in range(m["divisiones"]):
            xx = x + e + (W - 2 * e) * (k + 1) / (m["divisiones"] + 1)
            frente.append({**base, "tipo": "division", "x": xx - e / 2, "y": y0 + e, "w": e, "h": H - 2 * e,
                           "aproximado": True, "campo": f"modulos.{i}.divisiones", "codigos": cod(n, "División vertical")})
        xp = x
        for j, p in enumerate(m["puertas"]):
            frente.append({**base, "tipo": "puerta", "x": xp, "y": y0, "w": p["ancho"], "h": p["alto"],
                           "campo": f"modulos.{i}.puertas.{j}.ancho", "codigos": cod(n, "Puerta", j)})
            xp += p["ancho"]
        cotas.append({"vista": "frente", "eje": "x", "desde": x, "hasta": x + W, "en": alto_max + z,
                      "valor": W, "campo": f"modulos.{i}.ancho"})
        cotas.append({"vista": "frente", "eje": "y", "desde": y0, "hasta": y0 + H, "en": x + W,
                      "valor": H, "campo": f"modulos.{i}.alto"})
        planta.append({**base, "tipo": "modulo", "x": x, "y": 0, "w": W, "h": prof, "codigos": []})
        x += W
    if z:
        frente.append({"tipo": "zocalo", "modulo": "Zócalo", "x": 0, "y": alto_max, "w": total, "h": z,
                       "campo": "zocalo", "codigos": [c for (mod, nom), l in codigos.items()
                                                     if nom.startswith("Zócalo") for c in l]})
        cotas.append({"vista": "frente", "eje": "y", "desde": alto_max, "hasta": alto_max + z, "en": 0,
                      "valor": z, "campo": "zocalo"})
    if lectura["modulos"]:
        m0 = lectura["modulos"][0]
        e = m0.get("espesor") or 18
        lateral.append({"modulo": m0["nombre"], "tipo": "lateral", "x": 0, "y": alto_max - m0["alto"], "w": prof,
                        "h": m0["alto"], "campo": "profundidad", "codigos": cod(m0["nombre"], "Lateral")})
        lateral.append({"modulo": m0["nombre"], "tipo": "fondo", "x": prof - 3, "y": alto_max - m0["alto"] + e,
                        "w": 3, "h": m0["alto"] - 2 * e, "aproximado": True, "codigos": cod(m0["nombre"], "Fondo")})
    cotas.append({"vista": "planta", "eje": "y", "desde": 0, "hasta": prof, "en": total, "valor": prof,
                  "campo": "profundidad"})
    cotas.append({"vista": "planta", "eje": "x", "desde": 0, "hasta": total, "en": prof, "valor": total,
                  "campo": None})
    cotas.append({"vista": "lateral", "eje": "x", "desde": 0, "hasta": prof, "en": alto_max + z, "valor": prof,
                  "campo": "profundidad"})
    return {"frente": {"ancho": total, "alto": alto_max + z, "elementos": frente},
            "planta": {"ancho": total, "alto": prof, "elementos": planta},
            "lateral": {"ancho": prof, "alto": alto_max + z, "elementos": lateral},
            "cotas": cotas, "aviso": "Esquema derivado de las medidas del modelo: la posición de estantes, "
                                     "divisiones y cajones es aproximada (el plano no la indica)."}
