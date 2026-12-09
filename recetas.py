"""Recetas de muebles: fórmulas de medidas y despiece. Medidas en milímetros."""
import ast
import operator

from calculo import dividir
from db import Error

OPERADORES = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
VARIABLES = ("A", "H", "P", "E", "Z", "L", "NP", "NE", "NC")


def bisagras(alto):
    """Bisagras de 35 mm por puerta según su alto (tabla de Arauco; más de 2400 mm: 6)."""
    return next((n for tope, n in ((900, 2), (1600, 3), (2000, 4), (2400, 5)) if alto <= tope), 6)


def evaluar(formula, v):
    """Calcula '(A-2*E)/NP'. Solo admite números, variables, + - * / y paréntesis."""
    def nodo(n):
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            return n.value
        if isinstance(n, ast.Name) and n.id.upper() in v:
            return v[n.id.upper()]
        if isinstance(n, ast.BinOp) and type(n.op) in OPERADORES:
            return OPERADORES[type(n.op)](nodo(n.left), nodo(n.right))
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id.upper() == "BIS"
                and len(n.args) == 1 and not n.keywords):
            return bisagras(nodo(n.args[0]))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -nodo(n.operand)
        raise ValueError
    t = str(formula).strip().replace(",", ".")
    try:
        if not t or len(t) > 100:
            raise ValueError
        return nodo(ast.parse(t, mode="eval").body)
    except ZeroDivisionError:
        raise Error(f"La fórmula '{formula}' divide por cero (revisá puertas, estantes o cajones).")
    except (ValueError, SyntaxError, RecursionError, OverflowError):
        raise Error(f"Fórmula no válida: '{formula}'. Variables: {', '.join(VARIABLES)}.")


def despiezar(medidas, lineas, materiales, unidades, desperdicio):
    """Devuelve (piezas, consumos). consumos: {material_id: cantidad en milésimos}."""
    piezas, area, metros, sueltos, medidos = [], {}, {}, {}, {}
    for ln in lineas:
        m = materiales[ln["material_id"]]
        v = medidas
        cant = evaluar(ln["cantidad"], v)
        if cant < 0 or abs(cant - round(cant)) > 1e-6:
            raise Error(f"{ln['nombre']}: la cantidad tiene que ser un número entero (dio {cant:g}).")
        cant = round(cant) * unidades
        if not cant:
            continue
        if ln["tipo"] == "herraje":
            sueltos[m["id"]] = sueltos.get(m["id"], 0) + cant * 1000
            continue
        largo, ancho = round(evaluar(ln["largo"], v), 1), round(evaluar(ln["ancho"], v), 1)
        if largo <= 0 or ancho <= 0:
            raise Error(f"{ln['nombre']}: la medida dio {largo:g} x {ancho:g} mm. Revisá la fórmula.")
        if ln["tipo"] == "superficie":  # mesadas, vidrios, LED: se cobra por m² o por metro
            if m["unidad"] == "m²":
                medida = cant * largo * ancho / 1000
            elif m["unidad"] == "metro":
                medida = cant * largo
            else:
                raise Error(f"{ln['nombre']}: el material '{m['nombre']}' tiene que cargarse por m² o por metro.")
            medidos[m["id"]] = medidos.get(m["id"], 0) + medida
            piezas.append({"nombre": ln["nombre"], "cantidad": cant, "largo": largo, "ancho": ancho,
                           "material": m["nombre"], "canto": "", "canto_largos": 0, "canto_anchos": 0})
            continue
        if not m["largo"] or not m["ancho"]:
            raise Error(f"El material '{m['nombre']}' no tiene medida de placa. Cargala en Materiales.")
        entra = largo <= m["largo"] and ancho <= m["ancho"]
        if not entra and not (ancho <= m["largo"] and largo <= m["ancho"]):
            raise Error(f"{ln['nombre']} ({largo:g} x {ancho:g}) no entra en la placa '{m['nombre']}'.")
        area[m["id"]] = area.get(m["id"], 0) + cant * largo * ancho
        canto = None
        if ln["canto_id"] and (ln["canto_largos"] or ln["canto_anchos"]):
            canto = materiales[ln["canto_id"]]
            mm = cant * (ln["canto_largos"] * largo + ln["canto_anchos"] * ancho)
            metros[canto["id"]] = metros.get(canto["id"], 0) + mm
        piezas.append({"material_id": m["id"], "nombre": ln["nombre"], "cantidad": cant, "largo": largo, "ancho": ancho,
                       "material": m["nombre"], "canto": canto["nombre"] if canto else "",
                       "canto_largos": ln["canto_largos"] if canto else 0,
                       "canto_anchos": ln["canto_anchos"] if canto else 0})
    consumos = dict(sueltos)
    for mid, a in area.items():
        placa = materiales[mid]["largo"] * materiales[mid]["ancho"]
        consumos[mid] = consumos.get(mid, 0) + max(1, round(a * (10000 + desperdicio) / 10000 / placa * 1000))
    for mid, medida in medidos.items():
        consumos[mid] = consumos.get(mid, 0) + max(1, round(medida))
    for mid, mm in metros.items():
        consumos[mid] = consumos.get(mid, 0) + max(1, dividir(round(mm), 1))
    return piezas, consumos
