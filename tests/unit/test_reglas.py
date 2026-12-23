"""Reglas constructivas y fichas de herrajes (Fase 5, §10, §11): funciones puras y desarme con reglas."""
import pytest

import desarme
from muebleia.rules import catalogo as C
from muebleia.rules import reglas as R

LECTURA = {"modulos": [{"nombre": "Cuerpo 1", "ancho": 1040, "alto": 2350, "interior": 1000, "espesor": 18,
                        "estantes": 4, "barrales": 1, "divisiones": 0, "cajones": [200, 220], "bandejas": 1,
                        "puertas": [{"ancho": 520, "alto": 2350}] * 2, "avisos": []}],
           "zocalo": 50, "profundidad": 600, "ancho_total": 1040, "avisos": [], "marcas": []}
BISAGRA = {"id": 7, "tipo": "bisagra", "fabricante": "Marca", "modelo": "B-110", "estado": "confirmado",
           "parametros": {"tabla": [[1000, 2], [None, 4]], "luz": 2, "junta": 1.5, "cazoleta_diametro": 35,
                          "cazoleta_profundidad": 12, "distancia_borde": 4, "distancia_extremos": 100,
                          "reparto": "equidistante", "alto_max_puerta": 2200}}
CORREDERA = {"id": 8, "tipo": "corredera", "fabricante": "Marca", "modelo": "C-45", "estado": "sin_confirmar",
             "parametros": {"holgura": 25, "largos": [500, 450, 400], "margen_fondo": 30}}
PLACA = {"id": 3, "nombre": "MDF 25", "espesor": 250}


def capa(valores=None, confirmadas=(), selecciones=None):
    return {"valores": valores or {}, "confirmadas": list(confirmadas), "selecciones": selecciones or {}}


def test_sin_capas_todo_es_valor_habitual_sin_confirmar():
    v = R.resolver([])
    assert R.valores(v) == R.VALORES_TALLER
    assert {r["estado"] for r in v["reglas"].values()} == {"sin_confirmar"}
    assert R.VALORES_TALLER["holgura_corredera"] == desarme.HOLGURA and R.VALORES_TALLER["junta"] == desarme.JUNTA


def test_precedencia_taller_proyecto_placa_y_herraje():
    v = R.resolver([("regla del taller", capa({"espesor": 16, "luz": 4}, ["junta"])),
                    ("regla del proyecto", capa({"luz": 5}, selecciones={"placa_caja": 3, "bisagra": 7}))],
                   placas={3: PLACA}, herrajes={7: BISAGRA})
    r = v["reglas"]
    assert (r["espesor"]["valor"], r["espesor"]["origen"]) == (25, "placa MDF 25")  # §11: del material
    assert (r["luz"]["valor"], r["luz"]["origen"]) == (2, "ficha de bisagra Marca B-110")
    assert (r["junta"]["valor"], r["junta"]["estado"]) == (1.5, "confirmada")
    assert r["retiro"]["estado"] == "sin_confirmar"
    assert any("16 mm" in a and "placa MDF 25" in a for a in v["avisos"])  # lo cargado y no usado se avisa


def test_confirmar_un_valor_habitual_sin_cambiarlo():
    r = R.resolver([("regla del taller", capa(confirmadas=["retiro"]))])["reglas"]["retiro"]
    assert (r["valor"], r["estado"], r["origen"]) == (0, "confirmada", "regla del taller (valor habitual confirmado)")


def test_herraje_con_ficha_sin_verificar_no_confirma():
    v = R.resolver([("p", capa(selecciones={"corredera": 8}))], herrajes={8: CORREDERA})
    r = v["reglas"]["holgura_corredera"]
    assert (r["valor"], r["estado"]) == (25, "sin_confirmar") and "sin verificar" in r["origen"]


def test_seleccion_que_ya_no_existe_se_avisa():
    v = R.resolver([("p", capa(selecciones={"placa_caja": 99, "bisagra": 98}))])
    assert len(v["avisos"]) == 2 and v["reglas"]["espesor"]["valor"] == 18


def test_validar_valor():
    assert R.validar_valor("espesor", "15,5") == 15.5
    assert R.validar_valor("tornillos_caja", "10") == 10
    with pytest.raises(ValueError, match="entero"):
        R.validar_valor("tornillos_caja", "10.5")
    with pytest.raises(ValueError, match="opciones"):
        R.validar_valor("fondo_montaje", "embutido")
    with pytest.raises(ValueError, match="No existe"):
        R.validar_valor("inventada", 1)
    assert R.validar_valor("corredera_largos", ["400", 450, 400]) == [450, 400]


def test_tabla_de_bisagras():
    assert R.validar_tabla([["900", "2"], [None, 3]]) == [[900, 2], [None, 3]]
    with pytest.raises(ValueError):
        R.validar_tabla([[900, 2], [800, 3], [None, 4]])  # topes que no crecen
    with pytest.raises(ValueError):
        R.validar_tabla([[900, 2]])  # falta "más alto"
    tabla = R.VALORES_TALLER["bisagras_por_alto"]
    assert [R.por_alto(tabla, a) for a in (900, 901, 2400, 3000)] == [2, 3, 5, 6]


def test_validacion_marca_blocker_solo_lo_usado_sin_confirmar():
    v = R.resolver([("t", capa({"espesor": 18}))])
    salida = R.validar(v, ["espesor", "fondo", "holgura_corredera"])
    assert [x["clave"] for x in salida] == ["fondo", "holgura_corredera"]
    assert all(x["nivel"] == "BLOCKER" for x in salida) and "modelo de corredera" in salida[1]["texto"]


def test_cambios_entre_versiones():
    a = R.resolver([])
    b = R.resolver([("p", capa({"espesor": 25}))])
    antes, despues = R.cambios(a, b)
    assert antes == {"espesor": {"valor": 18, "estado": "sin_confirmar"}}
    assert despues["espesor"]["valor"] == 25 and R.cambios(b, b) == ({}, {})


def test_ficha_de_herraje():
    assert C.validar_parametros("corredera", {"holgura": "26", "largos": ["450"], "carga_kg": ""}) == \
        {"holgura": 26, "largos": [450]}
    with pytest.raises(ValueError, match="no tiene el dato"):
        C.validar_parametros("corredera", {"cazoleta_diametro": 35})
    with pytest.raises(ValueError):
        C.validar_parametros("bisagra", {"reparto": "a ojo"})
    with pytest.raises(ValueError):
        C.validar_parametros("tornillo", {})


def test_perforaciones_de_bisagra_salen_de_la_ficha():
    mec, motivo = C.perforaciones_bisagra(BISAGRA, 2000, 3)
    assert motivo == "" and [m["y"] for m in mec] == [100, 1000, 1900]
    assert {(m["x"], m["diametro"], m["profundidad"]) for m in mec} == {(21.5, 35, 12)}
    assert mec[0]["referencia"] == "ficha Marca B-110"
    sin_datos = {**BISAGRA, "parametros": {"cazoleta_diametro": 35}}
    mec, motivo = C.perforaciones_bisagra(sin_datos, 2000, 3)
    assert mec == [] and "no define" in motivo
    sin_reparto = {**BISAGRA, "parametros": {k: v for k, v in BISAGRA["parametros"].items() if k != "reparto"}}
    assert C.perforaciones_bisagra(sin_reparto, 2000, 2)[0]  # con dos no hace falta repartir
    assert C.perforaciones_bisagra(sin_reparto, 2000, 3)[0] == []


def test_puerta_fuera_del_rango_de_la_bisagra():
    assert C.fuera_de_rango(BISAGRA, [{"alto": 2350}, {"alto": 2000}]) == [
        "La puerta de 2350 mm supera el alto máximo de la bisagra Marca B-110 (2200 mm según su ficha)."]
    assert C.fuera_de_rango(None, [{"alto": 5000}]) == []


def test_desarme_explica_cada_pieza_y_las_reglas_usadas():
    d = desarme.desarmar(LECTURA)
    lateral = next(p for p in d["piezas"] if p["nombre"] == "Lateral")
    assert lateral["formula"]["ancho"] == "P − fondo − (E + junta) = 600 − 3 − (18 + 2) = 577"
    assert set(lateral["reglas"]) == {"fondo", "espesor", "junta"}
    assert {"holgura_corredera", "bisagras_por_alto", "zocalo_retiro"} <= set(d["reglas_usadas"])
    sin_cajones = {**LECTURA, "modulos": [{**LECTURA["modulos"][0], "cajones": [], "bandejas": 0}]}
    assert "holgura_corredera" not in desarme.desarmar(sin_cajones)["reglas_usadas"]


def test_desarme_con_reglas_y_herrajes_elegidos():
    v = R.resolver([("p", capa(selecciones={"bisagra": 7, "corredera": 8}))], herrajes={7: BISAGRA, 8: CORREDERA})
    x = R.valores(v)
    d = desarme.desarmar(LECTURA, x["espesor"], None, x["luz"], x["retiro"], x["fondo"], reglas=x,
                         herrajes=v["herrajes"])
    piezas = {p["nombre"]: p for p in d["piezas"]}
    assert piezas["Lateral"]["ancho"] == 577  # 600 − 3 − (18 + 1,5) = 577,5: se redondea hacia abajo
    assert piezas["Puerta"]["largo"] == 2348 and len(piezas["Puerta"]["mecanizados"]) == 4  # tabla de la ficha
    assert piezas["Fondo de cajón"]["ancho"] == 500  # el largo más grande de la ficha que entra en 577 − 30
    assert piezas["Contrafrente y trasera de cajón"]["largo"] == 1004 - 25 - 36
    h = {x["rol"]: x for x in d["herrajes"]}
    assert h["bisagra_ancha"]["nombre"] == "Bisagras Marca B-110" and h["bisagra_ancha"]["cantidad"] == 8
    assert h["corredera"]["nombre"] == "Correderas Marca C-45 500 mm (juego)"
    assert not any(a.startswith("Supuse") for a in d["avisos"])  # con reglas no se "supone": se valida


def test_profundidad_que_no_alcanza_para_ninguna_corredera_de_la_ficha():
    v = R.resolver([("p", capa(selecciones={"corredera": 8}))], herrajes={8: CORREDERA})
    x = R.valores(v)
    corta = {**LECTURA, "profundidad": 420}
    with pytest.raises(Exception, match="corredera de 400 mm"):
        desarme.desarmar(corta, reglas=x, herrajes=v["herrajes"])
