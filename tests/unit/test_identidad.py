"""Identidad de muebles (§8.1/§8.2): puntaje explicable y estado, sin base de datos."""
from muebleia.recognition import identidad as I


def mueble(id=1, codigos=("M1",), dims=None, documento_id=1, **extra):
    dims = dims if dims is not None else {"ancho": 1200, "alto": 2000}
    return {"id": id, "codigos": set(codigos), "tipos_vista": {"frente"}, "cadenas": {1},
            "dimensiones": {k: [{"mm": v, "documento_id": documento_id}] for k, v in dims.items()}, **extra}


def candidato(**extra):
    c = {"codigo": "M1", "dimensiones": {"ancho": 1200, "alto": 2000}, "tipos_vista": ["frente"],
         "cadena": 2, "documento_id": 2}
    c.update(extra)
    return c


def estado(c, *muebles, conflictos=()):
    comparaciones = [I.puntuar(c, m) for m in muebles]
    return I.decidir(c, comparaciones, conflictos, {m["id"]: m for m in muebles})


def test_ubicaciones_normaliza_lo_escrito_en_la_hoja():
    assert I.ubicaciones("PLACARD DORMITORIO 2 - esc 1:20") == {"DORMITORIO 2"}
    assert I.ubicaciones("Dorm. ppal / Baño 1") == {"DORMITORIO PRINCIPAL", "BANO 1"}
    assert I.ubicaciones("Dormitorio N° 3") == {"DORMITORIO 3"}
    assert I.ubicaciones("cocina integral") == set()  # sin número ni calificativo no distingue nada
    assert I.ubicaciones(None) == set()


def test_puntaje_suma_y_resta_con_evidencias_escritas():
    r = I.puntuar(candidato(), mueble())
    assert r["puntaje"] == 50 + 15 + 15 and r["codigo_igual"] and r["en_contra"] == []
    assert "mismo código «M1»" in r["a_favor"] and "ancho 1200 mm igual" in r["a_favor"]
    r = I.puntuar(candidato(codigo="M2"), mueble())
    assert r["puntaje"] == 0 and r["en_contra"][0].startswith("código distinto")


def test_dimension_cerca_del_limite_no_cuenta_ni_a_favor_ni_en_contra():
    r = I.puntuar(candidato(dimensiones={"ancho": 1230}), mueble())
    assert r["cambios"] == [] and r["puntaje"] == 50  # entre 10 y 50 mm: ni igual ni distinta


def test_dimension_distinta_queda_como_cambio():
    r = I.puntuar(candidato(dimensiones={"ancho": 1500}), mueble())
    assert r["cambios"] == [{"dimension": "ancho", "antes": 1200, "despues": 1500}]
    assert not r["contradice_mismo_documento"]
    r = I.puntuar(candidato(dimensiones={"ancho": 1500}, documento_id=1), mueble())
    assert r["contradice_mismo_documento"]


def test_lugar_distinto_resta_y_marca():
    r = I.puntuar(candidato(ubicacion="DORMITORIO 2"), mueble(ubicacion="DORMITORIO 1"))
    assert r["lugar_distinto"] and r["puntaje"] == 30
    r = I.puntuar(candidato(ambiente="cocina"), mueble(ambiente="dormitorio"))
    assert r["lugar_distinto"]
    r = I.puntuar(candidato(ambiente="Dormitorio"), mueble(ambiente="dormitorio"))
    assert not r["lugar_distinto"] and "mismo ambiente (Dormitorio)" in r["a_favor"]


def test_misma_cadena_suma():
    r = I.puntuar(candidato(cadena=1), mueble())
    assert r["puntaje"] == 100 and r["a_favor"][-1].startswith("viene del mismo plano")


def test_conflicto_interno():
    e, motivo, _ = estado(candidato(), mueble(), conflictos=["ancho 1200 y 1300 mm"])
    assert e == "CONFLICT" and "se contradicen" in motivo


def test_sin_datos_para_identificar():
    assert estado({"tipos_vista": ["frente"]}, mueble())[0] == "UNRESOLVED"


def test_sin_muebles_es_nuevo():
    assert estado(candidato())[0] == "NEW"


def test_mismo_codigo_con_dimension_cambiada_es_modificado():
    e, motivo, r = estado(candidato(dimensiones={"ancho": 1500}), mueble())
    assert e == "MODIFIED" and "ancho 1200 → 1500 mm" in motivo and r["instancia_id"] == 1


def test_mismo_codigo_que_contradice_el_mismo_documento_es_conflicto():
    e, _, _ = estado(candidato(dimensiones={"ancho": 1500}, documento_id=1), mueble())
    assert e == "CONFLICT"


def test_misma_cadena_es_el_mismo_mueble():
    assert estado(candidato(cadena=1), mueble())[0] == "MATCHED_EXISTING"


def test_vista_nueva_suma_al_mueble():
    e, motivo, _ = estado(candidato(tipos_vista=["lateral"]), mueble())
    assert e == "MATCHED_EXISTING" and motivo.endswith("lateral")


def test_la_misma_vista_en_otro_plano_se_pregunta():
    assert estado(candidato(), mueble())[0] == "POSSIBLE_DUPLICATE"


def test_dos_muebles_con_el_mismo_codigo_es_conflicto():
    assert estado(candidato(), mueble(1), mueble(2))[0] == "CONFLICT"


def test_mismo_codigo_en_otro_lugar_no_es_el_mismo():
    e, _, _ = estado(candidato(ubicacion="DORMITORIO 2", dimensiones={}), mueble(ubicacion="DORMITORIO 1"))
    assert e == "NEW"


def test_sin_codigo_se_decide_por_puntaje():
    sin_codigo = candidato(codigo=None, cadena=1, tipos_vista=["lateral"])
    e, motivo, _ = estado(sin_codigo, mueble(codigos=()))
    assert e == "POSSIBLE_DUPLICATE" and "puntaje 50" in motivo  # 15+15+20 no llega al umbral alto (70)


def test_puntaje_alto_sin_codigo_une_y_medio_pregunta():
    c = candidato(codigo=None, cadena=1, tipos_vista=["lateral"], ubicacion="COCINA 1",
                  dimensiones={"ancho": 1200, "alto": 2000, "prof": 600})
    m = mueble(codigos=(), dims={"ancho": 1200, "alto": 2000, "prof": 600}, ubicacion="COCINA 1")
    assert estado(c, m)[0] == "MATCHED_EXISTING"  # 45 + 20 + 20 = 85, sin evidencias en contra
    c = candidato(codigo=None, dimensiones={"ancho": 1200, "alto": 2000, "prof": 600})
    assert estado(c, mueble(codigos=(), dims={"ancho": 1200, "alto": 2000, "prof": 600}))[0] == "POSSIBLE_DUPLICATE"
    c = candidato(codigo=None, dimensiones={"ancho": 1200})
    assert estado(c, mueble(codigos=()))[0] == "NEW"  # 15 < 40


def test_pesos_configurables():
    pesos = dict(I.PESOS, umbral_bajo=10)
    c = candidato(codigo=None, dimensiones={"ancho": 1200})
    r = I.puntuar(c, mueble(codigos=()), pesos)
    assert I.decidir(c, [r], (), {}, pesos)[0] == "POSSIBLE_DUPLICATE"
