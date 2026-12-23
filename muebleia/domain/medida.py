"""Medida con procedencia (Especificación Maestra §16).

Cada medida guarda su valor normalizado a mm SIN perder cómo estaba escrita: valor y unidad
originales, de dónde salió la unidad, qué tipo de fuente la produjo, con qué confianza y si una
persona ya la revisó. Una confianza alta NO es una medida revisada: toda medida nace 'pendiente'.
"""
import re
from decimal import Decimal, InvalidOperation

# Tipo de fuente (§16)
EXPLICIT = "EXPLICIT"              # escrita en el plano como texto digital
OCR = "OCR"                        # leída por OCR de una imagen
VECTOR_DERIVED = "VECTOR_DERIVED"  # deducida del dibujo vectorial (escala calculada con cotas)
AI_INFERRED = "AI_INFERRED"        # propuesta por un modelo de IA
CALCULATED = "CALCULATED"          # calculada por una regla a partir de otras medidas
USER_CONFIRMED = "USER_CONFIRMED"  # cargada o confirmada por una persona
TIPOS_FUENTE = (EXPLICIT, OCR, VECTOR_DERIVED, AI_INFERRED, CALCULATED, USER_CONFIRMED)

# De dónde salió la unidad
UNIDAD_EXPLICITA = "explicita"     # "600 mm", "60 cm", "2,40 m"
UNIDAD_CONVENCION = "convencion"   # "2,40" sin unidad: metros, la convención de los planos de obra
UNIDAD_ROTULO = "rotulo"           # número sin unidad en una hoja que dice "cotas en cm"
UNIDAD_DIBUJO = "dibujo"           # medida tomada del dibujo, ya en mm
ORIGENES_UNIDAD = (UNIDAD_EXPLICITA, UNIDAD_CONVENCION, UNIDAD_ROTULO, UNIDAD_DIBUJO)

ESTADOS_REVISION = ("pendiente", "confirmada", "rechazada", "corregida")

FACTOR_MM = {"mm": Decimal(1), "cm": Decimal(10), "m": Decimal(1000)}
SINONIMOS = {"mm": "mm", "milimetros": "mm", "milimetro": "mm", "cm": "cm", "centimetros": "cm", "centimetro": "cm",
             "m": "m", "mt": "m", "mts": "m", "metro": "m", "metros": "m"}
MAXIMO_MM = Decimal(100_000)  # 100 m: más que eso no es una medida de mueble ni de ambiente


def unidad_canonica(texto):
    return SINONIMOS.get(str(texto or "").strip().lower().rstrip("."))


def numero(texto, unidad):
    """'2,40' -> 2.40 · '1.200' en mm -> 1200 (separador de miles) · '12,5' -> 12.5. None si no es un número."""
    t = str(texto).strip()
    if unidad == "mm" and re.fullmatch(r"\d{1,3}(\.\d{3})+", t):
        t = t.replace(".", "")
    try:
        return Decimal(t.replace(",", "."))
    except InvalidOperation:
        return None


def a_mm(texto, unidad):
    """Valor en mm redondeado a 0,1 mm, o None si no es una medida plausible."""
    u = unidad_canonica(unidad)
    n = numero(texto, u) if u else None
    if n is None:
        return None
    mm = (n * FACTOR_MM[u]).quantize(Decimal("0.1"))
    if not 0 < mm <= MAXIMO_MM:
        return None
    return float(mm)


def nueva(nombre, valor_mm, valor_original, unidad_original, unidad_origen, tipo_fuente, confianza):
    """Diccionario validado listo para guardar en la tabla 'medidas'."""
    if tipo_fuente not in TIPOS_FUENTE:
        raise ValueError(f"tipo de fuente desconocido: {tipo_fuente}")
    if unidad_origen not in ORIGENES_UNIDAD:
        raise ValueError(f"origen de unidad desconocido: {unidad_origen}")
    if unidad_original is not None and unidad_original not in FACTOR_MM:
        raise ValueError(f"unidad desconocida: {unidad_original}")
    return {"nombre": nombre, "valor_mm": valor_mm, "valor_original": str(valor_original),
            "unidad_original": unidad_original, "unidad_origen": unidad_origen, "tipo_fuente": tipo_fuente,
            "confianza": max(0, min(100, int(confianza))), "estado_revision": "pendiente"}
