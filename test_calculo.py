"""Prueba del cálculo con valores ficticios. Ejecutar: python test_calculo.py"""
from calculo import calcular

p = {"insumos": 500, "fijo_hora": 375000, "margen": 3000, "impuestos": 0}
items = [
    {"tipo": "material", "cantidad": 3000, "precio": 7000000},
    {"tipo": "material", "cantidad": 40000, "precio": 60000},
    {"tipo": "material", "cantidad": 1000, "precio": 6000000},
    {"tipo": "mano", "cantidad": 24000, "precio": 800000},
]
r = calcular(p, items)
assert r["costo"] == 59070000, r
assert r["precio"] == 84385714, r
f = calcular(p, items + [{"tipo": "fijo", "cantidad": 1000, "precio": 5000000}])
assert f["total"] == r["total"] + 5000000 and f["precio"] == r["precio"] and f["aparte"] == 5000000
print("Cálculo correcto")
