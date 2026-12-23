"""PDFs sintéticos para las pruebas: texto digital, trazos vectoriales e imágenes, en posiciones
conocidas (puntos PDF, origen abajo a la izquierda). Ningún plano real."""
import ctypes
import io

import pypdfium2 as pdfium
import pypdfium2.raw as raw
from PIL import Image

A4 = (595, 842)


def _texto(doc, pagina, s, x, y, tam=14):
    obj = raw.FPDFPageObj_NewTextObj(doc.raw, b"Helvetica", ctypes.c_float(tam))
    ancha = (s + "\x00").encode("utf-16-le")
    buf = ctypes.create_string_buffer(ancha, len(ancha))
    raw.FPDFText_SetText(obj, ctypes.cast(buf, ctypes.POINTER(ctypes.c_ushort)))
    raw.FPDFPageObj_Transform(obj, 1, 0, 0, 1, x, y)
    raw.FPDFPage_InsertObject(pagina.raw, obj)


def _rectangulo(pagina, x, y, w, h):
    obj = raw.FPDFPageObj_CreateNewRect(x, y, w, h)
    raw.FPDFPath_SetDrawMode(obj, 0, True)
    raw.FPDFPage_InsertObject(pagina.raw, obj)


def _imagen(doc, pagina, x, y, w, h, color=(225, 215, 200)):
    img = pdfium.PdfImage.new(doc)
    bitmap = pdfium.PdfBitmap.from_pil(Image.new("RGB", (int(w), int(h)), color))
    img.set_bitmap(bitmap)
    img.set_matrix(pdfium.PdfMatrix().scale(w, h).translate(x, y))
    pagina.insert_obj(img)


def construir(paginas, tamano=A4):
    """paginas: lista de dicts con claves opcionales
    textos: [(texto, x, y)], rectangulos: [(x, y, w, h)], imagenes: [(x, y, w, h)], rotacion."""
    doc = pdfium.PdfDocument.new()
    for p in paginas:
        pagina = doc.new_page(*tamano)
        for x, y, w, h in p.get("imagenes", []):
            _imagen(doc, pagina, x, y, w, h)
        for r in p.get("rectangulos", []):
            _rectangulo(pagina, *r)
        for s, x, y in p.get("textos", []):
            _texto(doc, pagina, s, x, y)
        if p.get("rotacion"):
            pagina.set_rotation(p["rotacion"])
        pagina.gen_content()
    salida = io.BytesIO()
    doc.save(salida)
    doc.close()
    return salida.getvalue()


def dibujo(n=12):
    """n rectángulos: suficientes trazos para que la página cuente como vectorial."""
    return [(40 + 30 * i, 60, 25, 40) for i in range(n)]


def foto(formato="PNG", tamano=(400, 300)):
    salida = io.BytesIO()
    Image.new("RGB", tamano, (230, 220, 200)).save(salida, formato)
    return salida.getvalue()
