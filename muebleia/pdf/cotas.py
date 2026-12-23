"""Cotas, escalas y unidades declaradas en el texto de una página.

Reglas (explícitas, sin IA, sin inventar):
1. Número con unidad escrita ("600 mm", "60 cm", "2,40 m"): unidad explícita.
2. Número con dos decimales y sin unidad ("2,40", "+2,80"): metros, por la convención de los
   planos de obra (el mismo criterio que ya usaba planos.cotas()). Si la hoja declara otra unidad
   ("cotas en m"), se usa la declarada. Si declara cm o mm, "2,40" es AMBIGUO (¿2,40 m o 2,4 cm?):
   se registra sin valor en mm, para que lo decida una persona.
3. Entero sin unidad ("600"): solo se toma si la hoja declara la unidad. Si no la declara, NO se
   toma, porque "600" puede ser mm, cm, un código o un número de lámina.
Si la hoja declara dos unidades distintas, no se aplica ninguna y se informa el conflicto.
La escala ("ESC 1:50") se registra pero NO se usa para medir: medir en el dibujo exige
calibrarla con cotas (§6.2).
"""
import re
import unicodedata

from muebleia.domain import medida as M

EXPLICITA = re.compile(r"(?<![\w.,/:])(\d{1,5}(?:[.,]\d{1,3})?)\s?(mm|cm|mts|mt|metros|metro|m)(?![\w²])")
CONVENCION = re.compile(r"(?<![\d.,])(\+)?(\d{1,2}[.,]\d{2})(?![\d]|[.,]\d)")
ENTERO = re.compile(r"(?<![\d.,\w/:\-])(\d{2,5})(?![\d.,\w/:\-])")
ESCALA = re.compile(r"\besc(?:ala)?\.?\s*:?\s*1\s*[:/]\s*(\d{1,4})\b")
DECLARACION = re.compile(r"\b(?:cotas|medidas|dimensiones)\s+(?:expresadas\s+|indicadas\s+|estan\s+)?en\s+"
                         r"(mm|cm|m|milimetros|centimetros|metros)\b")
CONFIANZA = {M.UNIDAD_EXPLICITA: 90, M.UNIDAD_CONVENCION: 75, M.UNIDAD_ROTULO: 60}
CONFIANZA_AMBIGUA = 30


def normalizar(texto):
    """Minúsculas y sin tildes, carácter por carácter: conserva la posición de cada letra."""
    return "".join((unicodedata.normalize("NFKD", c)[:1] or c).lower() for c in texto)


def unidades_declaradas(textos):
    """{unidad: [(TextoConCajas, inicio, fin), ...]} de todas las fuentes de la página."""
    salida = {}
    for t in textos:
        for m in DECLARACION.finditer(normalizar(t.texto)):
            salida.setdefault(M.unidad_canonica(m[1]), []).append((t, m.start(), m.end()))
    return salida


def escalas(t):
    return [{"denominador": int(m[1]), "texto": t.texto[m.start():m.end()], "caja_pt": t.caja_de(m.start(), m.end()),
             "confianza": t.confianza_de(m.start(), m.end())}
            for m in ESCALA.finditer(normalizar(t.texto)) if int(m[1]) > 0]


def detectar(t, unidad_declarada=None):
    """Cotas de un TextoConCajas. unidad_declarada: 'mm', 'cm', 'm' o None."""
    norm = normalizar(t.texto)
    ocupado, salida = [], []

    def libre(a, b):
        return all(b <= x or a >= y for x, y in ocupado)

    def agregar(inicio, fin, valor, unidad, origen, subtipo="cota"):
        ambigua = subtipo == "ambigua"
        mm = None if ambigua else M.a_mm(valor, unidad)
        caja = t.caja_de(inicio, fin)
        if (mm is None and not ambigua) or caja is None or not libre(inicio, fin):
            return
        ocupado.append((inicio, fin))
        confianza = min(CONFIANZA_AMBIGUA if ambigua else CONFIANZA[origen], t.confianza_de(inicio, fin))
        salida.append({"texto": t.texto[inicio:fin], "valor_original": valor,
                       "unidad": None if ambigua else M.unidad_canonica(unidad), "unidad_origen": origen, "valor_mm": mm,
                       "subtipo": subtipo, "caja_pt": caja, "confianza": confianza})

    for m in EXPLICITA.finditer(norm):
        agregar(m.start(), m.end(), t.texto[m.start(1):m.end(1)], m[2], M.UNIDAD_EXPLICITA)
    for m in CONVENCION.finditer(norm):
        valor = t.texto[m.start(2):m.end(2)]
        if unidad_declarada in (None, "m"):
            origen = M.UNIDAD_ROTULO if unidad_declarada else M.UNIDAD_CONVENCION
            agregar(m.start(), m.end(), valor, "m", origen, "nivel" if m[1] else "cota")
        else:
            agregar(m.start(), m.end(), valor, unidad_declarada, M.UNIDAD_ROTULO, "ambigua")
    if unidad_declarada:
        for m in ENTERO.finditer(norm):
            agregar(m.start(), m.end(), m[1], unidad_declarada, M.UNIDAD_ROTULO)
    return sorted(salida, key=lambda c: (-c["caja_pt"][3], c["caja_pt"][0]))  # de arriba abajo, izq. a der.
