"""Genera los PDF sintéticos de prueba de incremental.py, sin depender de ningún plano real.

Cada página es un rectángulo en blanco con unas pocas líneas de texto (mismo mecanismo que usa
test_recetas.py para probar planos.py, pero con texto real para que detector.py y planos.cotas()
tengan algo para reconocer). No llevan dibujo vectorial: por eso geometria.leer() no encuentra
nada en estas páginas — procesar_documento() ya maneja eso devolviendo lectura_geom=None.

Ejecutar una vez (ya generados y versionados en este directorio): python fixtures/generar.py
"""
import ctypes
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as raw

CARPETA = Path(__file__).parent


def _texto(doc, page, s, x, y, size=14):
    obj = raw.FPDFPageObj_NewTextObj(doc.raw, b"Helvetica", ctypes.c_float(size))
    ancha = (s + "\x00").encode("utf-16-le")
    buf = ctypes.create_string_buffer(ancha, len(ancha))
    raw.FPDFText_SetText(obj, ctypes.cast(buf, ctypes.POINTER(ctypes.c_ushort)))
    raw.FPDFPageObj_Transform(obj, 1, 0, 0, 1, x, y)
    raw.FPDFPage_InsertObject(page.raw, obj)


def construir(paginas):
    """paginas: lista de páginas, cada una una lista de líneas de texto."""
    doc = pdfium.PdfDocument.new()
    for lineas in paginas:
        page = doc.new_page(595, 842)
        for i, linea in enumerate(lineas):
            _texto(doc, page, linea, 50, 780 - i * 30)
        page.gen_content()
    salida = doc.save
    import io
    buffer = io.BytesIO()
    doc.save(buffer)
    doc.close()
    return buffer.getvalue()


# v1: dos páginas (dormitorio con placard, cocina con alacena)
V1 = [
    ["PLANO DE ROPEROS. DORM. PPAL.", "CAJON", "0,60"],
    ["Detalle - Cocina", "ALACENA", "1,20"],
]
# v2 reemplaza a v1: página 1 sin cambios, página 2 modificada (se agrega vidrio fumé)
V2 = [
    ["PLANO DE ROPEROS. DORM. PPAL.", "CAJON", "0,60"],
    ["Detalle - Cocina", "ALACENA", "1,20", "vidrio fume"],
]

if __name__ == "__main__":
    (CARPETA / "placard_v1.pdf").write_bytes(construir(V1))
    (CARPETA / "placard_v2.pdf").write_bytes(construir(V2))
    print("Generados placard_v1.pdf y placard_v2.pdf")
