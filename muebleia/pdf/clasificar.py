"""Clasificación de una página: vectorial, escaneada, mixta o vacía (§6.2, paso 1).

Se cuenta lo que tiene la página (caracteres de texto digital, trazos vectoriales e imágenes, con
la superficie que cubren) y se decide con umbrales fijos y documentados:

- vacía:      sin texto, sin trazos y sin imágenes.
- escaneada:  sin texto ni trazos suficientes, solo imágenes (una foto o un escaneo).
- mixta:      texto o trazos, y además imágenes que cubren al menos el 15 % de la hoja
              (un escaneo con anotaciones, un PDF con fotos pegadas).
- vectorial:  texto o trazos, con imágenes que cubren menos del 15 % (por ejemplo, un logo).
"""
import pypdfium2.raw as raw

MIN_CARACTERES = 10
MIN_TRAZOS = 10
COBERTURA_MIXTA = 0.15
TIPOS = ("vectorial", "escaneada", "mixta", "vacia")


def metricas(pagina, texto_digital):
    """Cuenta caracteres, trazos e imágenes (incluso dentro de formularios XObject)."""
    x0, y0, x1, y1 = (float(v) for v in pagina.get_cropbox())
    area = max((x1 - x0) * (y1 - y0), 1.0)
    trazos = imagenes = 0
    regiones = []
    for obj in pagina.get_objects(max_depth=15):
        if obj.type == raw.FPDF_PAGEOBJ_PATH:
            trazos += 1
        elif obj.type == raw.FPDF_PAGEOBJ_IMAGE:
            imagenes += 1
            izq, aba, der, arr = obj.get_bounds()
            caja = (max(izq, x0), max(aba, y0), min(der, x1), min(arr, y1))  # recortada a la hoja
            if caja[2] > caja[0] and caja[3] > caja[1]:
                regiones.append(tuple(float(v) for v in caja))
    cubierto = sum((c[2] - c[0]) * (c[3] - c[1]) for c in regiones)
    return {"caracteres": sum(1 for c in texto_digital.texto if not c.isspace()), "trazos": trazos,
            "imagenes": imagenes, "cobertura_imagenes": round(min(cubierto / area, 1.0), 4),
            "regiones_imagen": regiones}


def clasificar(m):
    contenido = m["caracteres"] >= MIN_CARACTERES or m["trazos"] >= MIN_TRAZOS
    if not contenido:
        return "escaneada" if m["imagenes"] else "vacia"
    return "mixta" if m["cobertura_imagenes"] >= COBERTURA_MIXTA else "vectorial"
