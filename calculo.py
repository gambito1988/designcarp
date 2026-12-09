"""Cálculo del presupuesto. Todo en enteros: centavos, milésimos y centésimos de %."""
from db import Error


def dividir(a, b):
    """División entera redondeando al más cercano."""
    return (2 * a + b) // (2 * b)


def calcular(p, items):
    sub = {"material": 0, "mano": 0, "otro": 0, "fijo": 0}
    horas = 0
    for i in items:
        sub[i["tipo"]] += dividir(i["cantidad"] * i["precio"], 1000)
        if i["tipo"] == "mano":
            horas += i["cantidad"]
    insumos = dividir(sub["material"] * p["insumos"], 10000)
    fijos = dividir(horas * p["fijo_hora"], 1000)
    costo = sub["material"] + insumos + sub["mano"] + fijos + sub["otro"]
    sobre_costo = p.get("modo") == "costo"
    resto = 10000 - p["impuestos"] - (0 if sobre_costo else p["margen"])
    if resto <= 0:
        raise Error("Los porcentajes sobre la venta tienen que sumar menos de 100 %.")
    base = dividir(costo * (10000 + p["margen"]), 10000) if sobre_costo else costo
    precio = dividir(base * 10000, resto)
    iva = dividir(precio * p.get("iva", 0), 10000)
    impuestos = dividir(precio * p["impuestos"], 10000)
    return {"materiales": sub["material"], "insumos": insumos, "mano": sub["mano"], "fijos": fijos,
            "otros": sub["otro"], "costo": costo, "precio": precio, "impuestos": impuestos,
            "ganancia": precio - costo - impuestos, "iva": iva,
            "aparte": sub["fijo"], "total": precio + iva + sub["fijo"]}  # flete e instalación: importe final
