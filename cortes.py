"""Optimizador de cortes: acomoda piezas en placas con cortes guillotina (de lado a lado). Medidas en mm.

Es una heurística: busca una buena distribución, no garantiza la mejor posible.
"""
from db import Error, db, filas, insertar

TOPE_PIEZAS = 1500
ORDENES = (lambda p: p["l"] * p["a"], lambda p: max(p["l"], p["a"]), lambda p: p["l"], lambda p: p["a"])


def _armar(piezas, largo, ancho, kerf, veta, corto):
    """Una pasada. Cada pieza y la placa se agrandan en un kerf: así la sierra queda descontada."""
    placas = []
    for p in piezas:
        mejor = None
        for i, placa in enumerate(placas + [None]):
            if placa is None and mejor:
                break
            libres = placa["libres"] if placa else [(0, 0, largo + kerf, ancho + kerf)]
            for j, (x, y, w, h) in enumerate(libres):
                for girada in ((False,) if veta else (False, True)):
                    pw, ph = (p["a"], p["l"]) if girada else (p["l"], p["a"])
                    sobra = (w - pw - kerf, h - ph - kerf)
                    if min(sobra) < -1e-6:
                        continue
                    puntaje = (min(sobra), max(sobra))
                    if mejor is None or puntaje < mejor[0]:
                        mejor = (puntaje, i, j, pw, ph, girada)
        _, i, j, pw, ph, girada = mejor
        if i == len(placas):
            placas.append({"libres": [(0, 0, largo + kerf, ancho + kerf)], "piezas": []})
        placa = placas[i]
        x, y, w, h = placa["libres"].pop(j)
        placa["piezas"].append({"nombre": p["nombre"], "mueble": p["mueble"], "x": x, "y": y,
                                "w": pw, "h": ph, "girada": girada})
        cw, ch = pw + kerf, ph + kerf
        horizontal = (w - cw < h - ch) == corto
        nuevos = ([(x + cw, y, w - cw, ch), (x, y + ch, w, h - ch)] if horizontal
                  else [(x + cw, y, w - cw, h), (x, y + ch, cw, h - ch)])
        placa["libres"] += [r for r in nuevos if r[2] > kerf and r[3] > kerf]
    return placas


def optimizar(piezas, largo, ancho, kerf=4, margen=10, veta=False):
    """piezas: [{nombre, mueble, l, a}] una por unidad. Devuelve (placas, piezas que no entran)."""
    util_l, util_a = largo - 2 * margen, ancho - 2 * margen
    if util_l <= 0 or util_a <= 0:
        raise Error("El margen es más grande que la placa.")

    def entra(p):
        return (p["l"] <= util_l and p["a"] <= util_a) or (not veta and p["a"] <= util_l and p["l"] <= util_a)

    sirven, fuera = [p for p in piezas if entra(p)], [p for p in piezas if not entra(p)]
    if not sirven:
        return [], fuera
    intentos = (_armar(sorted(sirven, key=orden, reverse=True), util_l, util_a, kerf, veta, corto)
                for orden in ORDENES for corto in (True, False))
    # menos placas; a igualdad, la última lo más vacía posible (deja un retazo más grande)
    mejor = min(intentos, key=lambda r: (len(r), sum(p["w"] * p["h"] for p in r[-1]["piezas"])))
    for placa in mejor:
        del placa["libres"]
        for p in placa["piezas"]:
            p["x"] += margen
            p["y"] += margen
        placa["uso"] = round(100 * sum(p["w"] * p["h"] for p in placa["piezas"]) / (largo * ancho), 1)
    return mejor, fuera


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


def del_presupuesto(muebles, items, kerf, margen):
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
        placas, fuera = optimizar(piezas, m["largo"], m["ancho"], kerf, margen, bool(m["veta"]))
        presupuestado = sum(i["cantidad"] for i in items
                            if i["mueble_id"] and i["detalle"] == m["nombre"]) / 1000
        salida.append({"material": m["nombre"], "largo": m["largo"], "ancho": m["ancho"], "veta": bool(m["veta"]),
                       "placas": placas, "fuera": fuera, "presupuestado": presupuestado})
    return {"grupos": salida, "perdidos": sorted(perdidos), "kerf": kerf, "margen": margen}
