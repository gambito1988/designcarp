"""PDFs sintéticos para las pruebas: texto digital, trazos vectoriales e imágenes, en posiciones
conocidas (puntos PDF, origen abajo a la izquierda). Ningún plano real."""
import ctypes
import io

import pypdfium2 as pdfium
import pypdfium2.raw as raw
from PIL import Image

A4 = (595, 842)


def _texto(doc, pagina, s, x, y, girado=False, tam=14):
    """girado=True: texto vertical (girado 90°, se lee de abajo hacia arriba), como una cota de alto."""
    obj = raw.FPDFPageObj_NewTextObj(doc.raw, b"Helvetica", ctypes.c_float(tam))
    ancha = (s + "\x00").encode("utf-16-le")
    buf = ctypes.create_string_buffer(ancha, len(ancha))
    raw.FPDFText_SetText(obj, ctypes.cast(buf, ctypes.POINTER(ctypes.c_ushort)))
    if girado:
        raw.FPDFPageObj_Transform(obj, 0, 1, -1, 0, x, y)
    else:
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
    textos: [(texto, x, y[, girado])], rectangulos: [(x, y, w, h)], imagenes: [(x, y, w, h)], rotacion."""
    doc = pdfium.PdfDocument.new()
    for p in paginas:
        pagina = doc.new_page(*tamano)
        for x, y, w, h in p.get("imagenes", []):
            _imagen(doc, pagina, x, y, w, h)
        for r in p.get("rectangulos", []):
            _rectangulo(pagina, *r)
        for t in p.get("textos", []):
            _texto(doc, pagina, *t)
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


def caja_fraccion(x0, y0, x1, y1, tamano=A4):
    """Caja en puntos PDF (página sin rotar) -> fracciones de la imagen, como las pide el OCR falso."""
    w, h = tamano
    return {"x0": x0 / w, "x1": x1 / w, "y0": (h - y1) / h, "y1": (h - y0) / h}


def linea_h(x, y, largo):
    return (x, y, largo, 0.5)


def linea_v(x, y, largo):
    return (x, y, 0.5, largo)


def frente(x, y, codigo="M1", ancho="1200 mm", alto="2000 mm", rotulo="VISTA FRONTAL", w=180, h=200, extra=""):
    """Un frente dibujado con doble línea y un estante, con su cota de ancho arriba, la de alto a la
    izquierda (texto vertical) y el rótulo debajo. (x, y): esquina inferior izquierda del mueble."""
    return {"rectangulos": [(x, y, w, h), (x + 5, y + 5, w - 10, h - 10), (x + 5, y + h / 2, w - 10, 3),
                            linea_h(x, y + h + 6, w), linea_v(x - 10, y, h)],
            "textos": [(ancho, x + w / 2 - 20, y + h + 10), (alto, x - 12, y + 60, True),
                       (f"{rotulo} {codigo}{extra}".strip(), x, y - 25)]}


def planta(x, y, codigo="M1", ancho="1200 mm", prof="600 mm", rotulo="PLANTA", w=180, h=120):
    """Una planta con su cota de ancho debajo y la de profundidad a la izquierda; rótulo debajo."""
    return {"rectangulos": [(x, y, w, h), (x + 5, y + 5, w - 10, h - 10), linea_h(x, y - 5, w), linea_v(x - 10, y, h)],
            "textos": [(ancho, x + w / 2 - 20, y - 17), (prof, x - 12, y + 30, True),
                       (f"{rotulo} {codigo}".strip(), x, y - 45)]}


def lateral(x, y, codigo="M1", prof="600 mm", alto="2000 mm", rotulo="VISTA LATERAL", w=120, h=200):
    """Un lateral con su cota de profundidad arriba y la de alto a la derecha; rótulo debajo."""
    return {"rectangulos": [(x, y, w, h), (x + 5, y + 5, w - 10, h - 10), linea_h(x, y + h + 6, w),
                            linea_v(x + w + 15, y, h)],
            "textos": [(prof, x + w / 2 - 15, y + h + 10), (alto, x + w + 30, y + 60, True),
                       (f"{rotulo} {codigo}".strip(), x, y - 25)]}


def hoja(*partes, marco=True, **extra):
    """Junta varias vistas en una página; con marco alrededor de la hoja, como un plano real."""
    pagina = {"rectangulos": [(20, 20, 555, 802)] if marco else [], "textos": [], **extra}
    for p in partes:
        pagina["rectangulos"] = pagina["rectangulos"] + p.get("rectangulos", [])
        pagina["textos"] = pagina["textos"] + p.get("textos", [])
    return pagina


def tres_vistas(codigo="M1", escala=" ESC 1:20"):
    """Frente (con la escala en su rótulo), planta debajo y lateral a la derecha del mismo mueble."""
    return hoja(frente(100, 450, codigo, extra=escala), planta(100, 250, codigo), lateral(330, 450, codigo))
