"""Texto con la caja de cada carácter, venga del PDF (texto digital) o del OCR.

Las cajas están en puntos PDF: (izquierda, abajo, derecha, arriba). Un carácter agregado por el
programa (espacio de separación, salto de línea) tiene caja None.
"""
from dataclasses import dataclass, field

DIGITAL, DE_OCR = "digital", "ocr"


@dataclass
class TextoConCajas:
    texto: str
    cajas: list
    origen: str = DIGITAL
    confianzas: list = field(default=None)  # 0-100 por carácter (solo OCR)

    def caja_de(self, inicio, fin):
        cajas = [c for c in self.cajas[inicio:fin] if c]
        if not cajas:
            return None
        return (min(c[0] for c in cajas), min(c[1] for c in cajas), max(c[2] for c in cajas), max(c[3] for c in cajas))

    def confianza_de(self, inicio, fin):
        """La MÍNIMA de los caracteres del tramo: una medida es tan confiable como su parte más dudosa
        (un "mm" bien leído no tiene que tapar un "600" dudoso)."""
        if not self.confianzas:
            return 100
        valores = [c for c, k in zip(self.confianzas[inicio:fin], self.cajas[inicio:fin]) if k and c is not None]
        return min(valores) if valores else 0


def extraer_digital(pagina):
    """Texto digital de una página pypdfium2.

    PDFium a veces pega dos textos separados ("0,330,35"): se inserta un espacio cuando el hueco
    entre dos letras supera 0,8 veces su tamaño (mismo criterio que planos.cotas())."""
    tp = pagina.get_textpage()
    try:
        letras, cajas, previa = [], [], None
        for i in range(tp.count_chars()):
            letra = (tp.get_text_range(i, 1) or " ")[:1]
            caja = tp.get_charbox(i) if letra.strip() else None
            if caja and previa:
                hueco = max(caja[0] - previa[2], previa[0] - caja[2], caja[1] - previa[3], previa[1] - caja[3])
                lado = max(c[k + 2] - c[k] for c in (caja, previa) for k in (0, 1))
                if hueco > 0.8 * lado:
                    letras.append(" ")
                    cajas.append(None)
            letras.append(letra)
            cajas.append(tuple(float(v) for v in caja) if caja else None)
            previa = caja
        return TextoConCajas("".join(letras), cajas, DIGITAL)
    finally:
        tp.close()


def de_palabras(palabras):
    """Arma un TextoConCajas desde palabras de OCR: [{texto, caja_pt, confianza, linea}].
    Las palabras de una misma línea se unen con espacios y las líneas con saltos."""
    letras, cajas, confianzas, linea_previa = [], [], [], object()
    for p in palabras:
        if letras:
            sep = " " if p["linea"] == linea_previa else "\n"
            letras.append(sep)
            cajas.append(None)
            confianzas.append(None)
        for letra in p["texto"]:
            letras.append(letra)
            cajas.append(tuple(p["caja_pt"]))
            confianzas.append(p["confianza"])
        linea_previa = p["linea"]
    return TextoConCajas("".join(letras), cajas, DE_OCR, confianzas)
