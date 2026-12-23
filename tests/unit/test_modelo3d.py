"""Fase 8: modelo 3D derivado del modelo paramétrico. Criterio de cierre: 2D, 3D y despiece coinciden."""
import copy
import itertools

import pytest

from muebleia.editor import modelo as M
from muebleia.modelo3d import ensamble as E
from tests.unit.test_recetas import LECTURA, TODAS, armar


def variante(**cambios):
    l = copy.deepcopy(LECTURA)
    m = l["modulos"][0]
    for k, v in cambios.items():
        (l if k in ("zocalo", "profundidad") else m)[k] = v
    return l


def dos_modulos():
    l = copy.deepcopy(LECTURA)
    segundo = {**copy.deepcopy(l["modulos"][0]), "nombre": "Cuerpo 2", "ancho": 600, "puertas": [],
               "cajones": [180, 180, 240], "estantes": 0, "barrales": 0}
    l["modulos"].append(segundo)
    l["ancho_total"] = 1640
    l["zocalo"] = 90
    return l


CASOS = {"placard": LECTURA, "zocalo_division_bandeja": variante(zocalo=80, divisiones=1, bandejas=1),
         "sin_puertas": variante(puertas=[], cajones=[200, 200]), "dos_modulos": dos_modulos(),
         "solo_estantes": variante(puertas=[], cajones=[], estantes=4)}


@pytest.mark.parametrize("caso", CASOS)
def test_2d_3d_y_despiece_coinciden(caso):
    lectura = CASOS[caso]
    receta = armar(TODAS, lectura=lectura)
    modelo = E.ensamblar(lectura, receta)
    assert E.verificar(modelo, receta, M.esquema(lectura, receta["piezas"]), lectura) == []
    assert len(modelo["solidos"]) == sum(p["cantidad"] for p in receta["piezas"])
    assert modelo["sin_ubicar"] == []
    assert modelo["medidas"]["ancho"] == sum(m["ancho"] for m in lectura["modulos"])
    assert modelo["medidas"]["alto"] == max(m["alto"] for m in lectura["modulos"]) + (lectura["zocalo"] or 0)


def _se_cruzan(a, b):
    return all(min(a[p] + a[d], b[p] + b[d]) - max(a[p], b[p]) > 0.6 for p, d in (("x", "dx"), ("y", "dy"), ("z", "dz")))


@pytest.mark.parametrize("caso", ["placard", "sin_puertas", "dos_modulos"])
def test_las_piezas_de_posicion_conocida_no_se_cruzan(caso):
    lectura = CASOS[caso]
    solidos = [s for s in E.ensamblar(lectura, armar(TODAS, lectura=lectura))["solidos"] if not s["aproximado"]]
    cruces = [(a["codigo"], a["nombre"], b["codigo"], b["nombre"]) for a, b in itertools.combinations(solidos, 2)
              if _se_cruzan(a, b)]
    assert cruces == []


def test_ubicacion_de_la_caja_las_puertas_y_el_fondo():
    receta = armar(TODAS)
    s = E.ensamblar(LECTURA, receta)["solidos"]
    laterales = [x for x in s if x["nombre"] == "Lateral"]
    assert [x["x"] for x in laterales] == [0, 1040 - 18] and all(x["dy"] == 2000 for x in laterales)
    puertas = [x for x in s if x["nombre"] == "Puerta"]
    assert [x["z"] for x in puertas] == [0, 0] and puertas[0]["codigo"] != puertas[1]["codigo"]
    fondo = next(x for x in s if x["nombre"] == "Fondo")
    assert fondo["z"] + fondo["dz"] == 600 and fondo["dz"] == 3  # espesor de la placa del fondo
    assert laterales[0]["z"] > puertas[0]["z"] + puertas[0]["dz"]  # la caja va detrás de puertas y junta
    assert all(x["explosion"] == E.EXPLOSION[x["componente"]] for x in s)


def test_pieza_sin_lugar_conocido_se_muestra_al_costado():
    receta = armar(TODAS)
    receta["piezas"].append({**receta["piezas"][0], "codigo": "M1-C1-99", "nombre": "Repisa especial", "cantidad": 1})
    modelo = E.ensamblar(LECTURA, receta)
    assert modelo["sin_ubicar"] == ["M1-C1-99"]
    s = next(x for x in modelo["solidos"] if x["codigo"] == "M1-C1-99")
    assert s["x"] > 1040 and s["aproximado"]


def test_verificar_detecta_diferencias():
    receta = armar(TODAS)
    modelo = E.ensamblar(LECTURA, receta)
    esquema = M.esquema(LECTURA, receta["piezas"])
    otro = copy.deepcopy(modelo)
    otro["solidos"] = [x for x in otro["solidos"] if x["nombre"] != "Estante"][:]
    assert any("el 3D tiene 0" in t for t in E.verificar(otro, receta, esquema, LECTURA))
    otro = copy.deepcopy(modelo)
    next(x for x in otro["solidos"] if x["nombre"] == "Lateral")["dy"] = 1990
    assert any("en 3D mide" in t for t in E.verificar(otro, receta, esquema, LECTURA))
    otro = copy.deepcopy(modelo)
    next(x for x in otro["solidos"] if x["nombre"] == "Lateral")["x"] -= 5
    assert any("frente 2D" in t for t in E.verificar(otro, receta, esquema, LECTURA))
    otro = copy.deepcopy(modelo)
    next(x for x in otro["solidos"] if x["nombre"] == "Fondo")["z"] += 10
    assert any("profundidad en 3D" in t for t in E.verificar(otro, receta, esquema, LECTURA))
