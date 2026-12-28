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


def test_detecta_tipo_archivo_por_magic_bytes():
    assert gemini.detectar_tipo_archivo(b"%PDF-1.4\n...") == "application/pdf"
    assert gemini.detectar_tipo_archivo(b"\x89PNG\r\n\x1a\n...") == "image/png"
    assert gemini.detectar_tipo_archivo(b"\xff\xd8\xff\xe0...") == "image/jpeg"
    assert gemini.detectar_tipo_archivo(b"RIFF\x12\x34\x56\x78WEBP...") == "image/webp"
    assert gemini.detectar_tipo_archivo(b"MZexecutable") is None
    assert gemini.detectar_tipo_archivo(b"texto plano") is None


def test_rechaza_extension_falsa_o_contenido_invalido(tmp_path):
    archivo = tmp_path / "plano.pdf"
    archivo.write_bytes(b"no-es-un-pdf")
    cliente = ClienteFalso("{}")
    with pytest.raises(Error, match="contenido del archivo"):
        gemini.interpretar_plano(archivo, consentimiento_explicito=True, cliente=cliente)
    assert cliente.llamadas == []

    disfrazado = tmp_path / "plano.png"
    disfrazado.write_bytes(b"%PDF-1.4\n...")
    with pytest.raises(Error, match="extensión del archivo no coincide"):
        gemini.interpretar_plano(disfrazado, consentimiento_explicito=True, cliente=cliente)
    assert cliente.llamadas == []


def test_rechaza_vista_con_pagina_invalida():
    datos = respuesta_valida()
    datos["vistas"][0]["pagina"] = 0
    with pytest.raises(Error, match="número de página válido"):
        gemini.validar_interpretacion(datos)


def test_estado_no_expone_la_clave(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "secreto-super-privado")
    monkeypatch.setattr(gemini, "_sdk_instalado", lambda: False)
    est = gemini.estado()
    assert est["configurado"] is False
    assert est["clave_configurada"] is True
    assert est["sdk_instalado"] is False
    assert "secreto-super-privado" not in json.dumps(est)
    assert "requirements-gemini.txt" in est["motivo"]


def test_mensaje_error_api_traduce_errores_sin_exponer_clave():
    assert "GEMINI_API_KEY" in gemini._mensaje_error_api(RuntimeError("401 invalid api_key=XYZ"))
    assert "cuota" in gemini._mensaje_error_api(RuntimeError("429 RESOURCE_EXHAUSTED"))
    assert "no está disponible" in gemini._mensaje_error_api(RuntimeError("404 model not found"))
    assert "XYZ" not in gemini._mensaje_error_api(RuntimeError("401 invalid api_key=XYZ"))
