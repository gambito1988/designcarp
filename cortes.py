"""Optimizador de cortes: acomoda piezas en placas con cortes guillotina (de lado a lado). Medidas en mm.

Es una heurística: busca una buena distribución, no garantiza la mejor posible. Es un plan para cortar en
escuadradora o seccionadora: no es un programa CNC (no tiene postprocesador ni validación de máquina, §17).

Cada pieza puede traer "gira": si se puede girar 90°. Por defecto se puede girar salvo que la placa tenga veta;
con veta, el largo de la pieza va a lo largo de la placa.
"""
from db import Error, db, filas, insertar, numero

TOPE_PIEZAS = 1500
ORDENES = (lambda p: p["l"] * p["a"], lambda p: max(p["l"], p["a"]), lambda p: p["l"], lambda p: p["a"])
NOMBRE_ORDEN = ("área", "lado mayor", "largo", "ancho")
SOBRANTE_MINIMO = 100  # mm; parámetro de pantalla: un retazo con los dos lados de al menos esto se lista como reutilizable
EPS = 1e-6


def parametros(fuente):
    """Corte de sierra, margen y sobrante mínimo (mm) de un formulario o de la URL, con coma decimal."""
    kerf = numero(str(fuente.get("kerf") or "4"), 1, cero=True) / 10
    margen = numero(str(fuente.get("margen") or "10"), 1, cero=True) / 10
    sobrante = numero(str(fuente.get("sobrante") or SOBRANTE_MINIMO), 0, cero=True)
    if kerf > 20 or margen > 100:
        raise Error("El corte de sierra va hasta 20 mm y el margen hasta 100 mm.")
    if sobrante > 2000:
        raise Error("El sobrante reutilizable mínimo va hasta 2000 mm.")
    return kerf, margen, sobrante


def _gira(p, veta):
    return p.get("gira", not veta)


def _armar(piezas, largo, ancho, kerf, veta, corto):
    """Una pasada. Cada pieza y la placa se agrandan en un kerf: así la sierra queda descontada.

    Cada rectángulo libre incluye, a su derecha y abajo, el kerf del corte que lo separa (o el de la placa
    agrandada): su medida real es la suya menos un kerf."""
    placas = []
    for p in piezas:
        mejor = None
        for i, placa in enumerate(placas + [None]):
            if placa is None and mejor:
                break
            libres = placa["libres"] if placa else [(0, 0, largo + kerf, ancho + kerf)]
            for j, (x, y, w, h) in enumerate(libres):
                for girada in ((False, True) if _gira(p, veta) else (False,)):
                    pw, ph = (p["a"], p["l"]) if girada else (p["l"], p["a"])
                    sobra = (w - pw - kerf, h - ph - kerf)
                    if min(sobra) < -EPS:
                        continue
                    puntaje = (min(sobra), max(sobra))
                    if mejor is None or puntaje < mejor[0]:
                        mejor = (puntaje, i, j, pw, ph, girada)
        _, i, j, pw, ph, girada = mejor
        if i == len(placas):
            placas.append({"libres": [(0, 0, largo + kerf, ancho + kerf)], "piezas": [], "cortes": []})
        placa = placas[i]
        x, y, w, h = placa["libres"].pop(j)
        placa["piezas"].append({**{k: v for k, v in p.items() if k not in ("l", "a")},
                                "x": x, "y": y, "w": pw, "h": ph, "girada": girada})
        cw, ch = pw + kerf, ph + kerf
        horizontal = (w - cw < h - ch) == corto
        if horizontal:  # primero un corte horizontal de lado a lado del rectángulo, después uno vertical en la franja
            nuevos = [(x + cw, y, w - cw, ch), (x, y + ch, w, h - ch)]
            cortes = [("horizontal", h - ch, w - kerf), ("vertical", w - cw, ph)]
        else:
            nuevos = [(x + cw, y, w - cw, h), (x, y + ch, cw, h - ch)]
            cortes = [("vertical", w - cw, h - kerf), ("horizontal", h - ch, pw)]
        placa["cortes"] += [(sentido, largo_corte) for sentido, resto, largo_corte in cortes if resto > EPS]
        placa["libres"] += [r for r in nuevos if r[2] > kerf and r[3] > kerf]
    return placas


def _intentos(sirven, util_l, util_a, kerf, veta):
    for n, orden in enumerate(ORDENES):
        for corto in (True, False):
            estrategia = (f"guillotina; piezas de mayor a menor por {NOMBRE_ORDEN[n]}; "
                          + ("conserva entero el retazo más grande" if corto else "conserva entero el retazo más chico"))
            yield _armar(sorted(sirven, key=orden, reverse=True), util_l, util_a, kerf, veta, corto), estrategia


def optimizar(piezas, largo, ancho, kerf=4, margen=10, veta=False, sobrante_min=SOBRANTE_MINIMO, detalle=None):
    """piezas: [{nombre, mueble, l, a, gira?, ...}] una por unidad (los demás datos pasan a la pieza ubicada).

    Devuelve (placas, piezas que no entran). Cada placa: piezas {x, y, w, h, girada}, uso (%), sobrantes
    [{x, y, w, h, reutilizable}] y cortes [{sentido, largo}]. Si se pasa un diccionario en detalle, deja ahí
    la estrategia elegida."""
    util_l, util_a = largo - 2 * margen, ancho - 2 * margen
    if util_l <= 0 or util_a <= 0:
        raise Error("El margen es más grande que la placa.")

    def entra(p):
        return (p["l"] <= util_l and p["a"] <= util_a) or (_gira(p, veta) and p["a"] <= util_l and p["l"] <= util_a)

    sirven, fuera = [p for p in piezas if entra(p)], [p for p in piezas if not entra(p)]
    if not sirven:
        return [], fuera
    # menos placas; a igualdad, la última lo más vacía posible (deja un retazo más grande)
    mejor, estrategia = min(_intentos(sirven, util_l, util_a, kerf, veta),
                            key=lambda r: (len(r[0]), sum(p["w"] * p["h"] for p in r[0][-1]["piezas"])))
    if detalle is not None:
        detalle["estrategia"] = estrategia
    for placa in mejor:
        placa["sobrantes"] = sorted(
            ({"x": round(x + margen, 1), "y": round(y + margen, 1), "w": round(w - kerf, 1), "h": round(h - kerf, 1),
              "reutilizable": min(w - kerf, h - kerf) >= sobrante_min}
             for x, y, w, h in placa.pop("libres")),
            key=lambda s: (-s["w"] * s["h"], s["y"], s["x"]))
        placa["cortes"] = [{"sentido": s, "largo": round(c, 1)} for s, c in placa["cortes"]]
        for p in placa["piezas"]:
            p["x"] += margen
            p["y"] += margen
        placa["uso"] = round(100 * sum(p["w"] * p["h"] for p in placa["piezas"]) / (largo * ancho), 1)
    return mejor, fuera


def metricas(placas, largo, ancho):
    """§17: número de placas, aprovechamiento, desperdicio, sobrantes reutilizables y cortes."""
    area_placas = len(placas) * largo * ancho
    area_piezas = sum(p["w"] * p["h"] for placa in placas for p in placa["piezas"])
    reutilizables = [s for placa in placas for s in placa["sobrantes"] if s["reutilizable"]]
    area_sobrantes = sum(s["w"] * s["h"] for s in reutilizables)
    return {"placas": len(placas), "piezas": sum(len(p["piezas"]) for p in placas),
            "m2_placas": round(area_placas / 1e6, 3), "m2_piezas": round(area_piezas / 1e6, 3),
            "aprovechamiento": round(100 * area_piezas / area_placas, 1) if area_placas else 0.0,
            "desperdicio": round(100 * (area_placas - area_piezas - area_sobrantes) / area_placas, 1)
            if area_placas else 0.0,
            "sobrantes": len(reutilizables), "m2_sobrantes": round(area_sobrantes / 1e6, 3),
            "cortes": sum(len(p["cortes"]) for p in placas),
            "metros_corte": round(sum(c["largo"] for p in placas for c in p["cortes"]) / 1000, 2)}


def validar(placas, fuera, piezas, largo, ancho, kerf, margen, veta=False):
    """Controles de §17 sobre un plan: ninguna pieza fuera de la placa útil, ninguna superpuesta (ni a menos
    de un corte de sierra de otra), ninguna girada si no se podía girar, y todas las piezas contadas una vez."""
    errores = []
    for n, placa in enumerate(placas, 1):
        ps = placa["piezas"]
        for p in ps:
            if p["x"] < margen - EPS or p["y"] < margen - EPS or p["x"] + p["w"] > largo - margen + EPS \
                    or p["y"] + p["h"] > ancho - margen + EPS:
                errores.append(f"Placa {n}: {p['nombre']} queda fuera de la placa útil.")
        for i, a in enumerate(ps):
            for b in ps[i + 1:]:
                if a["x"] < b["x"] + b["w"] + kerf - EPS and b["x"] < a["x"] + a["w"] + kerf - EPS \
                        and a["y"] < b["y"] + b["h"] + kerf - EPS and b["y"] < a["y"] + a["h"] + kerf - EPS:
                    errores.append(f"Placa {n}: {a['nombre']} y {b['nombre']} se superponen o no dejan lugar a la sierra.")
    ubicadas = [p for placa in placas for p in placa["piezas"]]
    if len(ubicadas) + len(fuera) != len(piezas):
        errores.append(f"Se ubicaron {len(ubicadas)} piezas y quedaron afuera {len(fuera)}, pero eran {len(piezas)}.")
    for p in ubicadas:
        if p["girada"] and not _gira(p, veta):
            errores.append(f"{p['nombre']} está girada y no se puede girar (veta).")
    return errores


AJUSTE = "Placa entera: "


def quitar_ajuste(pid):
    db().execute("DELETE FROM items WHERE presupuesto_id=? AND tipo='material' AND mueble_id IS NULL AND detalle LIKE ?",
                 (pid, AJUSTE + "%"))


def cobrar_enteras(pid, resultado, items):
    """Agrega, por material, lo que falta para llegar a las placas enteras del plano de cortes."""
    if resultado["perdidos"] or any(g["fuera"] for g in resultado["grupos"]):
        raise Error("Hay piezas que no entran en el plano de cortes. Resolvé eso primero.")
    quitar_ajuste(pid)
    agregados = 0
    for g in resultado["grupos"]:
        precios = [i["precio"] for i in items if i["mueble_id"] and i["detalle"] == g["material"]]
        falta = len(g["placas"]) * 1000 - round(g["presupuestado"] * 1000)
        if precios and falta > 0:
            insertar("items", presupuesto_id=pid, tipo="material", detalle=AJUSTE + g["material"], unidad="placa",
                     cantidad=falta, precio=max(precios))
            agregados += 1
    return agregados


def del_presupuesto(muebles, items, kerf, margen, sobrante_min=SOBRANTE_MINIMO):
    """Agrupa el despiece de todos los muebles por material de placa."""
    materiales = filas("SELECT * FROM materiales")
    por_id = {m["id"]: m for m in materiales}
    por_nombre = {m["nombre"]: m for m in materiales}
    grupos, perdidos, total = {}, set(), 0
    for mueble in muebles:
        for p in mueble["datos"]["piezas"]:
            m = por_id.get(p.get("material_id")) or por_nombre.get(p["material"])
            if m is None:
                perdidos.add(p["material"])
                continue
            if m["unidad"] != "placa" or not m["largo"] or not m["ancho"]:
                continue  # mesadas, vidrio, LED: no se cortan de placa
            total += p["cantidad"]
            if total > TOPE_PIEZAS:
                raise Error(f"Son más de {TOPE_PIEZAS} piezas: dividí el presupuesto.")
            grupos.setdefault(m["id"], []).extend(
                {"nombre": p["nombre"], "mueble": mueble["nombre"], "l": p["largo"], "a": p["ancho"]}
                for _ in range(p["cantidad"]))
    salida = []
    for mid, piezas in grupos.items():
        m = por_id[mid]
        detalle = {}
        placas, fuera = optimizar(piezas, m["largo"], m["ancho"], kerf, margen, bool(m["veta"]), sobrante_min,
                                  detalle)
        presupuestado = sum(i["cantidad"] for i in items
                            if i["mueble_id"] and i["detalle"] == m["nombre"]) / 1000
        salida.append({"material": m["nombre"], "largo": m["largo"], "ancho": m["ancho"], "veta": bool(m["veta"]),
                       "placas": placas, "fuera": fuera, "presupuestado": presupuestado,
                       "metricas": metricas(placas, m["largo"], m["ancho"]),
                       "estrategia": detalle.get("estrategia", ""),
                       "errores": validar(placas, fuera, piezas, m["largo"], m["ancho"], kerf, margen,
                                          bool(m["veta"]))})
    return {"grupos": salida, "perdidos": sorted(perdidos), "kerf": kerf, "margen": margen,
            "sobrante_min": sobrante_min}


def de_receta(receta, kerf, margen, sobrante_min=SOBRANTE_MINIMO):
    """Plan de corte de una receta guardada (§17, §18): usa solo el snapshot (placa, medida y veta de cada
    pieza tal como quedaron en la receta), así se reproduce igual mientras la receta no cambie.

    Las piezas sin material o de un material sin medida de placa no se planifican: se listan en sin_plan."""
    grupos, sin_plan = {}, []
    for x in receta["piezas"]:
        m = x["material"]
        if not m or not m.get("largo") or not m.get("ancho"):
            sin_plan.append({"codigo": x["codigo"], "nombre": x["nombre"], "cantidad": x["cantidad"],
                             "motivo": "sin material elegido" if not m else f"{m['nombre']} no tiene medida de placa"})
            continue
        g = grupos.setdefault(m["id"], {"material": m, "piezas": []})
        g["piezas"].extend({"codigo": x["codigo"], "nombre": x["nombre"], "modulo": x["modulo"], "unidad": u,
                            "l": x["largo"], "a": x["ancho"], "gira": not m["veta"]}
                           for u in range(1, x["cantidad"] + 1))
    if sum(len(g["piezas"]) for g in grupos.values()) > TOPE_PIEZAS:
        raise Error(f"Son más de {TOPE_PIEZAS} piezas: el plan de corte no se calcula.")
    salida = []
    for g in grupos.values():
        m, detalle = g["material"], {}
        placas, fuera = optimizar(g["piezas"], m["largo"], m["ancho"], kerf, margen, m["veta"], sobrante_min, detalle)
        salida.append({"material": m, "placas": placas,
                       "fuera": [{k: p[k] for k in ("codigo", "nombre", "unidad", "l", "a")} for p in fuera],
                       "metricas": metricas(placas, m["largo"], m["ancho"]),
                       "estrategia": detalle.get("estrategia", ""),
                       "errores": validar(placas, fuera, g["piezas"], m["largo"], m["ancho"], kerf, margen,
                                          m["veta"])})
    return {"grupos": salida, "sin_plan": sin_plan,
            "parametros": {"kerf": kerf, "margen": margen, "sobrante_min": sobrante_min}}
