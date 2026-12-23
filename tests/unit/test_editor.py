"""Fase 7: modelo editable (muebleia.editor.modelo): correcciones, procedencia, coherencia, árbol y esquema."""
import pytest

from muebleia.editor import modelo as M
from tests.unit.test_recetas import LECTURA, TODAS, armar


def corr(i, campo, nuevo, plano, tipo="correccion"):
    return {"id": i, "campo": campo, "tipo": tipo, "valor_plano": plano, "valor_anterior": plano,
            "valor_nuevo": nuevo, "motivo": "m", "usuario": "u", "creado": "c"}


def test_leer_escribir_y_describir():
    assert M.leer(LECTURA, "modulos.0.puertas.1.alto") == 2000
    assert M.descripcion(LECTURA, "modulos.0.cajones.0") == ("Cuerpo 1 · Cajón 1 · alto", "mm", False)
    assert M.descripcion(LECTURA, "profundidad")[2] is True
    with pytest.raises(ValueError):
        M.descripcion(LECTURA, "modulos.0.nombre")
    with pytest.raises(IndexError):
        M.leer(LECTURA, "modulos.4.ancho")


def test_validar():
    assert M.validar(LECTURA, "modulos.0.ancho", "1000,5") == 1000.5
    assert M.validar(LECTURA, "modulos.0.estantes", "3") == 3
    assert M.validar(LECTURA, "zocalo", "0") == 0
    for campo, valor in (("modulos.0.ancho", "0"), ("modulos.0.estantes", "2.5"), ("modulos.0.ancho", "x"),
                         ("modulos.0.ancho", "20000")):
        with pytest.raises(ValueError):
            M.validar(LECTURA, campo, valor)


def test_aplicar_no_toca_la_lectura_del_plano_y_cada_puerta_es_independiente():
    lectura, proc, conflictos = M.aplicar(LECTURA, [corr(1, "modulos.0.puertas.0.ancho", 500, 520)])
    assert [p["ancho"] for p in lectura["modulos"][0]["puertas"]] == [500, 520]
    assert [p["ancho"] for p in LECTURA["modulos"][0]["puertas"]] == [520, 520]
    assert proc["modulos.0.puertas.0.ancho"]["fuente"] == "MANUAL" and conflictos == []
    assert proc["modulos.0.puertas.1.ancho"]["fuente"] == "VECTOR_DERIVED"


def test_la_ultima_decision_de_cada_campo_es_la_que_vale():
    lectura, proc, _ = M.aplicar(LECTURA, [corr(1, "modulos.0.alto", 1900, 2000), corr(2, "modulos.0.alto", 1950, 2000)])
    assert lectura["modulos"][0]["alto"] == 1950
    lectura, proc, _ = M.aplicar(LECTURA, [corr(1, "modulos.0.alto", 1900, 2000),
                                           corr(2, "modulos.0.alto", 2000, 2000, "retiro")])
    assert lectura["modulos"][0]["alto"] == 2000 and proc["modulos.0.alto"]["fuente"] == "VECTOR_DERIVED"


def test_confirmacion_marca_revisado_y_conflicto_si_el_plano_cambio():
    _, proc, conflictos = M.aplicar(LECTURA, [corr(1, "profundidad", 600, 600, "confirmacion")])
    assert proc["profundidad"]["revisado"] and conflictos == []
    _, proc, conflictos = M.aplicar(LECTURA, [corr(1, "profundidad", 600, 650, "confirmacion")])
    assert not proc["profundidad"]["revisado"]
    assert "decía 650" in conflictos[0]["texto"] and "dice 600" in conflictos[0]["texto"]
    _, _, conflictos = M.aplicar(LECTURA, [corr(1, "modulos.0.cajones.3", 100, 100)])
    assert "ya no corresponde" in conflictos[0]["texto"]


def test_coherencia_solo_en_modulos_corregidos():
    lectura, _, _ = M.aplicar(LECTURA, [corr(1, "modulos.0.alto", 1800, 2000)])
    textos = [x["texto"] for x in M.coherencia(lectura, ["modulos.0.alto"])]
    assert len(textos) == 2 and all("más alta que el módulo" in t for t in textos)
    assert M.coherencia(lectura, []) == []


def test_esquema_y_arbol_desde_la_receta():
    r = armar(TODAS)
    e = M.esquema(LECTURA, r["piezas"])
    assert e["frente"]["ancho"] == 1040 and e["planta"]["alto"] == 600
    tipos = [x["tipo"] for x in e["frente"]["elementos"]]
    assert tipos.count("puerta") == 2 and tipos.count("estante") == 2 and tipos.count("cajon") == 1
    assert all(x["codigos"] for x in e["frente"]["elementos"] if x["tipo"] in ("puerta", "cajon", "lateral"))
    assert any(c["campo"] == "modulos.0.ancho" and c["valor"] == 1040 for c in e["cotas"])
    arbol = M.arbol_mueble(r)
    assert arbol[0]["codigo"] == "C1"
    todas = [p["codigo"] for c in arbol[0]["componentes"] for p in c["piezas"]]
    assert sorted(todas) == sorted(p["codigo"] for p in r["piezas"])
    assert M.componente_de("Frente de cajón") == "Cajones y bandejas"
    assert M.componente_de("Lateral de cajón") == "Cajones y bandejas" and M.componente_de("Fondo de cajón") != "Fondo"
    assert M.componente_de("Barral") == "Otros"
