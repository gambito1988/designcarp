"""Pruebas del adaptador Gemini: no hacen llamadas de red ni requieren la clave API."""
import json
from types import SimpleNamespace as N

import pytest

from db import Error
from muebleia.ai import gemini_vision as gemini


def respuesta_valida():
    return {
        "tipo_mueble": "placard",
        "unidad_medida": "mm",
        "dimensiones_generales": {"ancho_mm": 1800, "alto_mm": 2200, "profundidad_mm": 600},
        "vistas": [{"tipo": "frente", "pagina": 1, "codigo_mueble": "M1", "evidencia": "Rótulo VISTA FRONTAL"}],
        "componentes": [{
            "nombre": "lateral izquierdo", "tipo": "panel", "cantidad": 1,
            "ancho_mm": 600, "alto_mm": 2200, "profundidad_mm": None,
            "espesor_mm": None, "evidencia": "Contorno lateral en vista interior",
        }],
        "advertencias": ["No se identifica el espesor."],
        "preguntas": ["¿Qué espesor de placa se utilizará?"],
    }


class ClienteFalso:
    def __init__(self, texto):
        self.texto = texto
        self.llamadas = []

        def generar(**kwargs):
            self.llamadas.append(kwargs)
            return N(text=self.texto)

        self.models = N(generate_content=generar)


def test_exige_consentimiento_antes_de_leer_o_enviar(tmp_path):
    archivo = tmp_path / "plano.png"
    archivo.write_bytes(b"imagen")
    cliente = ClienteFalso("{}")
    with pytest.raises(Error, match="confirmá explícitamente"):
        gemini.interpretar_plano(archivo, cliente=cliente, crear_parte=lambda *_: None)
    assert cliente.llamadas == []


def test_interpreta_y_marca_todas_las_medidas_pendientes(tmp_path):
    archivo = tmp_path / "plano.pdf"
    archivo.write_bytes(b"%PDF-falso-para-prueba")
    datos = respuesta_valida()
    cliente = ClienteFalso(json.dumps(datos))
    resultado = gemini.interpretar_plano(
        archivo, consentimiento_explicito=True, cliente=cliente,
        crear_parte=lambda contenido, mime: (contenido, mime),
    )
    assert resultado["proveedor"] == "gemini"
    assert resultado["estado_revision"] == "pendiente"
    assert resultado["puede_generar_despiece"] is False
    assert all(x["origen"] == "AI_INFERRED" and x["estado_revision"] == "pendiente"
               for x in resultado["medidas_pendientes"])
    assert cliente.llamadas[0]["config"]["response_mime_type"] == "application/json"
    assert cliente.llamadas[0]["contents"][1][1] == "application/pdf"


@pytest.mark.parametrize("valor", [0, -1, 100001, float("inf"), True, "1800"])
def test_rechaza_medidas_invalidas(valor):
    datos = respuesta_valida()
    datos["dimensiones_generales"]["ancho_mm"] = valor
    with pytest.raises(Error):
        gemini.validar_interpretacion(datos)


def test_rechaza_respuesta_incompleta():
    with pytest.raises(Error, match="incompleta"):
        gemini.validar_interpretacion({"tipo_mueble": "placard"})


def test_rechaza_formato_no_admitido_antes_de_llamar_a_gemini(tmp_path):
    archivo = tmp_path / "plano.dwg"
    archivo.write_bytes(b"contenido")
    cliente = ClienteFalso("{}")
    with pytest.raises(Error, match="Formato no admitido"):
        gemini.interpretar_plano(archivo, consentimiento_explicito=True, cliente=cliente)
    assert cliente.llamadas == []
