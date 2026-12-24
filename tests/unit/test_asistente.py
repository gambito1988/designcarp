"""Fase 10: catálogo de acciones, intérprete local y adaptador de Claude (con un cliente simulado: sin red)."""
from types import SimpleNamespace as N

import pytest

from db import Error
from muebleia.ai import acciones, claude, local

M1 = {"id": 7, "codigo": "M1", "nombre": "Placard", "modulos": [{"numero": 1, "nombre": "Cuerpo 1"}]}
M2 = {"id": 8, "codigo": "M2", "nombre": "Alacena", "modulos": [{"numero": 1, "nombre": "A"}, {"numero": 2, "nombre": "B"}]}
CTX = {"ambientes": [{"id": 3, "nombre": "Cocina"}, {"id": 4, "nombre": "Dormitorio"}], "muebles": [M1, M2],
       "documentos": [{"id": 11, "nombre": "planta.pdf"}, {"id": 12, "nombre": "detalle.pdf"}]}
UNO = {**CTX, "muebles": [M1]}


def cantidad(iid, modulo, componente, operacion, n):
    return ("cambiar_cantidad", {"instancia_id": iid, "modulo": modulo, "componente": componente,
                                 "operacion": operacion, "cantidad": n})


@pytest.mark.parametrize("pedido, esperado", [
    ("Analizá todos los planos", ("analizar_planos", {})),
    ("¿Qué muebles hay en la cocina?", ("muebles_de_ambiente", {"ambiente_id": 3})),
    ("Compará este PDF con el anterior", ("comparar_documento", {"documento_id": 12})),
    ("compará planta con lo anterior", ("comparar_documento", {"documento_id": 11})),
    ("Agregá dos estantes al M1", cantidad(7, 1, "estantes", "sumar", 2)),
    ("Agregá dos estantes al placard", cantidad(7, 1, "estantes", "sumar", 2)),
    ("poné dos estantes más en el M1", cantidad(7, 1, "estantes", "sumar", 2)),
    ("sacá un barral del módulo 2 de la alacena", cantidad(8, 2, "barrales", "restar", 1)),
    ("dejá el M1 con 3 divisiones", cantidad(7, 1, "divisiones", "fijar", 3)),
    ("Cambiá el espesor a 25 mm", ("cambiar_espesor", {"espesor_mm": 25})),
    ("Cambiá el espesor de 18 a 25", ("cambiar_espesor", {"espesor_mm": 25})),
    ("Cambiá el espesor a 18.5 mm.", ("cambiar_espesor", {"espesor_mm": 18.5})),
    ("Cambiá el espesor a 1,8 cm", ("cambiar_espesor", {"espesor_mm": 18})),
    ("Corregí el ancho del M1 a 1.040 mm", ("corregir_medida", {"instancia_id": 7, "campo": "ancho", "valor_mm": 1040, "modulo": 1})),
    ("corregí el alto del M1 a 1.040 m", ("corregir_medida", {"instancia_id": 7, "campo": "alto", "valor_mm": 1040, "modulo": 1})),
    ("cambiá la profundidad del M2 de 600 a 58,5 cm", ("corregir_medida", {"instancia_id": 8, "campo": "profundidad", "valor_mm": 585})),
    ("generá la receta del M2", ("generar_receta", {"instancia_id": 8})),
    ("calculá las placas del M1", ("calcular_placas", {"instancia_id": 7})),
    ("¿por qué no puedo liberar el M1?", ("explicar_receta", {"instancia_id": 7})),
    ("¿Cómo está el proyecto?", ("resumen_proyecto", {})),
])
def test_interprete_local(pedido, esperado):
    r = local.interpretar(pedido, CTX)
    assert [(a["accion"], a["parametros"]) for a in r["acciones"]] == [esperado], r
    acciones.validar(*esperado)  # lo que propone siempre cumple el catálogo


@pytest.mark.parametrize("pedido, pregunta", [
    ("agregá dos estantes", "¿De qué mueble?"),
    ("agregá dos estantes al M2", "¿De qué módulo"),
    ("agregá estantes al M1", "¿Cuántos estantes?"),
    ("cambiá el espesor", "No lo supongo"),
    ("corregí el ancho del M1", "¿Cuánto tiene que medir"),
    ("¿qué muebles hay en el baño?", "¿Qué ambiente?"),
    ("borrá todo", "No entendí"),
])
def test_si_falta_un_dato_pregunta_y_no_propone(pedido, pregunta):
    r = local.interpretar(pedido, CTX)
    assert r["acciones"] == [] and pregunta in r["texto"]


def test_un_codigo_que_no_existe_no_cae_en_el_unico_mueble():
    r = local.interpretar("agregá dos estantes al M9", UNO)
    assert r["acciones"] == [] and "No hay ningún mueble M9" in r["texto"] and "M1 Placard" in r["texto"]
    assert local.interpretar("agregá dos estantes", UNO)["acciones"]  # sin nombrarlo, hay uno solo


def test_varios_pedidos_en_uno():
    r = local.interpretar("Agregá un estante al M1. Calculá las placas del M1", CTX)
    assert [a["accion"] for a in r["acciones"]] == ["cambiar_cantidad", "calcular_placas"]


@pytest.mark.parametrize("accion, parametros, motivo", [
    ("borrar_mueble", {}, "no existe"),
    ("liberar_receta", {"instancia_id": 1}, "no existe"),
    ("resumen_proyecto", {"sql": "x"}, "no lleva"),
    ("generar_receta", {}, "le falta"),
    ("generar_receta", {"instancia_id": "7"}, "número entero"),
    ("generar_receta", {"instancia_id": True}, "número entero"),
    ("cambiar_espesor", {"espesor_mm": 500}, "fuera de rango"),
    ("cambiar_espesor", {"espesor_mm": float("nan")}, "número"),
    ("cambiar_espesor", {"espesor_mm": float("inf")}, "número"),
    ("corregir_medida", {"instancia_id": 1, "campo": "ancho", "valor_mm": 10}, "de qué módulo"),
    ("corregir_medida", {"instancia_id": 1, "campo": "precio", "valor_mm": 10}, "tiene que ser"),
])
def test_validar_rechaza(accion, parametros, motivo):
    with pytest.raises(Error, match=motivo):
        acciones.validar(accion, parametros)


def test_el_catalogo_no_permite_borrar_validar_ni_liberar():
    assert not [a for a in acciones.ACCIONES if any(x in a for x in ("borrar", "eliminar", "validar", "liberar", "aprobar"))]
    for h in acciones.herramientas():
        e = h["input_schema"]
        assert h["strict"] and e["additionalProperties"] is False and set(e["required"]) == set(e["properties"])


class ClienteFalso:
    def __init__(self, stop, *bloques):
        self.respuesta, self.pedido = N(stop_reason=stop, content=list(bloques)), None
        self.beta = N(messages=N(create=self.create))

    def create(self, **k):
        self.pedido = k
        return self.respuesta


def usar(nombre, **entrada):
    return N(type="tool_use", name=nombre, input=entrada)


def test_claude_solo_devuelve_propuestas():
    c = ClienteFalso("tool_use", N(type="thinking", thinking=""), N(type="text", text="Va."),
                     usar("corregir_medida", instancia_id=7, campo="zocalo", modulo=None, valor_mm=80))
    r = claude.interpretar("zócalo 80", CTX, cliente=c)
    assert r == {"texto": "Va.", "acciones": [
        {"accion": "corregir_medida", "parametros": {"instancia_id": 7, "campo": "zocalo", "valor_mm": 80}}]}
    assert c.pedido["tool_choice"] == {"type": "auto"} and "zócalo 80" in c.pedido["messages"][0]["content"]


@pytest.mark.parametrize("stop", ["max_tokens", "schema_enforcement_failed", "end_turn"])
def test_claude_respuesta_incompleta_no_propone_nada(stop):
    with pytest.raises(Error):
        claude.interpretar("x", CTX, cliente=ClienteFalso(stop, usar("analizar_planos")))


def test_claude_rechazo_y_falla():
    assert claude.interpretar("x", CTX, cliente=ClienteFalso("refusal", usar("analizar_planos")))["acciones"] == []

    class Roto(ClienteFalso):
        def create(self, **k):
            raise RuntimeError("sin red")
    with pytest.raises(Error, match="sin red"):
        claude.interpretar("x", CTX, cliente=Roto("x"))
