"""Fase 6: receta completa (muebleia.recipes.receta) y estados de revisión (muebleia.recipes.estados)."""
import copy

import desarme
from muebleia.recipes import estados as E
from muebleia.recipes import receta as R
from muebleia.rules import reglas as reglas

LECTURA = {"modulos": [{"nombre": "Cuerpo 1", "ancho": 1040, "alto": 2000, "interior": 1000, "espesor": 18,
                        "estantes": 2, "barrales": 0, "divisiones": 0, "cajones": [200], "bandejas": 0,
                        "puertas": [{"ancho": 520, "alto": 2000}] * 2, "avisos": []}],
           "zocalo": 0, "profundidad": 600, "ancho_total": 1040, "avisos": [], "marcas": []}
IDENT = {"instancia_id": 7, "nombre": "Placard", "codigo": "M1", "proyecto": "Obra", "ambiente": None,
         "ubicacion": None, "revision": 1}
ORIGEN = {"metodo": "geometría", "documentos": [{"documento": "p.pdf", "version": 1, "hash": "abc", "pagina": 1}]}
MATERIALES = {1: {"id": 1, "nombre": "Melamina 18", "codigo": "", "espesor": 180, "largo": 2750, "ancho": 1830,
                  "veta": 0, "precio": 100, "disponible": 1},
              2: {"id": 2, "nombre": "Fibro 3", "codigo": "", "espesor": 30, "largo": 2750, "ancho": 1830,
                  "veta": 0, "precio": 100, "disponible": 1},
              3: {"id": 3, "nombre": "Canto", "codigo": "", "espesor": 4, "largo": None, "ancho": None,
                  "veta": 0, "precio": 10, "disponible": 1}}
TODAS = {"placa_caja": 1, "placa_frente": 1, "placa_fondo": 2, "canto": 3, "canto_frente": 3}


def armar(selecciones=None, materiales=None, lectura=LECTURA, ident=IDENT):
    vig = reglas.resolver([("taller", {"selecciones": selecciones or {}})], materiales or MATERIALES)
    v = reglas.valores(vig)
    d = desarme.desarmar(lectura, v["espesor"], None, v["luz"], v["retiro"], v["fondo"], reglas=v,
                         herrajes=vig["herrajes"])
    val = reglas.validar(vig, d["reglas_usadas"])
    return R.armar(ident, ORIGEN, lectura, d, vig, materiales or MATERIALES, val)


def test_codigos_unicos_por_mueble_modulo_y_numero():
    r = armar(TODAS)
    codigos = [p["codigo"] for p in r["piezas"]]
    assert codigos[0] == "M1-C1-01" and len(codigos) == len(set(codigos))
    assert r["jerarquia"] == [{"modulo": "Cuerpo 1", "codigo": "C1", "piezas": codigos}]
    sin_codigo = armar(TODAS, ident={**IDENT, "codigo": None})
    assert sin_codigo["piezas"][0]["codigo"] == "I7-C1-01"


def test_sin_placa_elegida_no_inventa_material_y_bloquea():
    r = armar({})
    assert all(p["material"] is None for p in r["piezas"])
    claves = {c["clave"] for c in r["conflictos"] if c["origen"] == "materiales"}
    assert claves == {"placa_caja", "placa_frente", "placa_fondo", "canto", "canto_frente"}
    frente = next(p for p in r["piezas"] if p["nombre"] == "Puerta")
    assert frente["espesor"] is None and "sin definir" in frente["espesor_origen"]


def test_espesor_sale_de_la_placa_y_queda_su_origen():
    r = armar(TODAS)
    lateral = next(p for p in r["piezas"] if p["nombre"] == "Lateral")
    assert lateral["espesor"] == 18 and lateral["espesor_origen"] == "placa Melamina 18"
    assert not [c for c in r["conflictos"] if c["origen"] == "materiales"]


def test_pieza_que_no_entra_en_la_placa_es_bloqueo_salvo_que_se_pueda_girar():
    chica = copy.deepcopy(MATERIALES)
    chica[1].update(largo=1830, ancho=2750)  # sin veta: girada entra igual
    assert not [c for c in armar(TODAS, chica)["conflictos"] if c["clave"] == "placa"]
    chica[1].update(veta=1)
    assert [c for c in armar(TODAS, chica)["conflictos"] if c["clave"] == "placa"]
    chica[1].update(largo=1500, ancho=1500, veta=0)
    textos = [c["texto"] for c in armar(TODAS, chica)["conflictos"] if c["clave"] == "placa"]
    assert textos and "no entra en la placa Melamina 18" in textos[0]


def test_placa_con_veta_pregunta_la_direccion():
    veteada = copy.deepcopy(MATERIALES)
    veteada[1]["veta"] = 1
    r = armar(TODAS, veteada)
    assert any("veta" in p["texto"] for p in r["preguntas"])
    assert all("veta" not in p["texto"] for p in armar(TODAS)["preguntas"])


def test_metros_de_canto_y_metros_cuadrados():
    r = armar(TODAS)
    for p in r["piezas"]:
        esperado = (p["cantos"]["lados_largo"] * p["largo"] + p["cantos"]["lados_ancho"] * p["ancho"]) * p["cantidad"]
        assert p["cantos"]["metros"] == round(esperado / 1000, 3)
    total = sum(p["cantos"]["metros"] for p in r["piezas"])
    assert abs(sum(c["metros"] for c in r["cantos"]) - total) < 0.01
    m2 = sum(p["largo"] * p["ancho"] * p["cantidad"] for p in r["piezas"] if p["material"]["id"] == 1) / 1e6
    assert abs(next(m for m in r["materiales"] if m["material"]["id"] == 1)["m2"] - m2) < 0.001


def test_armado_respeta_dependencias():
    pasos = armar(TODAS)["armado"]
    orden = [p["id"] for p in pasos]
    assert orden[0] == "cortar" and orden.index("caja") < orden.index("fondo") < orden.index("puertas")
    for p in pasos:
        assert all(orden.index(d) < orden.index(p["id"]) for d in p["despues_de"])
    assert "tornillos" in next(p for p in pasos if p["id"] == "caja")["texto"]


def test_hash_determinista():
    a, b = armar(TODAS), armar(TODAS)
    assert R.hash_de(a) == R.hash_de(b) and len(R.hash_de(a)) == 64
    assert R.hash_de(a) != R.hash_de(armar({**TODAS, "placa_fondo": 1}))


def test_problemas_incluyen_bandeja_campos_criticos_y_catalogo():
    r = armar(TODAS)
    sin_precio = copy.deepcopy(MATERIALES)
    sin_precio[2]["precio"] = 0
    lista = E.problemas(r, [{"texto": "Cambió el ancho"}], False, sin_precio)
    bloqueos = [x["origen"] for x in lista if x["nivel"] == "BLOCKER"]
    assert "bandeja de revisión" in bloqueos and "campos críticos" in bloqueos
    assert any("sin costo" in x["texto"] for x in lista if x["nivel"] == "WARNING")
    revisada = E.problemas(r, [], True, MATERIALES)
    assert "campos críticos" not in [x["origen"] for x in revisada]


def test_transiciones():
    assert E.puede_validar("borrador", True) == "" and E.puede_validar("en_revision", True) == ""
    assert E.puede_validar("borrador", False) and E.puede_validar("liberada", True)
    assert E.puede_liberar("validada", True) == ""
    assert E.puede_liberar("borrador", True) and E.puede_liberar("validada", False)
    assert set(E.ESTADOS.values()) == {"DRAFT", "NEEDS_REVIEW", "VALIDATED", "RELEASED_FOR_PRODUCTION", "SUPERSEDED"}
