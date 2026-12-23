"""Objetos de una página con su caja en coordenadas de PÁGINA (puntos PDF, página sin rotar).

pdfium informa la caja de un objeto que está dentro de un form XObject en coordenadas del form, no
de la página. Los planos exportados desde CAD suelen agrupar todo el dibujo en forms, así que sin
esta corrección las cajas quedan corridas y escaladas. Acá se recorre la página en profundidad y se
acumula la matriz de cada form para llevar cada caja a la página.
"""
import pypdfium2.raw as raw

PROFUNDIDAD_MAXIMA = 15


def _componer(m, n):
    """Matriz m seguida de n (convención PDF: punto fila × matriz)."""
    a, b, c, d, e, f = m
    A, B, C, D, E, F = n
    return (a * A + b * C, a * B + b * D, c * A + d * C, c * B + d * D, e * A + f * C + E, e * B + f * D + F)


def _transformar(caja, m):
    a, b, c, d, e, f = m
    xs, ys = [], []
    for x in (caja[0], caja[2]):
        for y in (caja[1], caja[3]):
            xs.append(a * x + c * y + e)
            ys.append(b * x + d * y + f)
    return min(xs), min(ys), max(xs), max(ys)


def recorrer(pagina):
    """[(tipo, caja)] de todos los objetos, con caja (izquierda, abajo, derecha, arriba) en la página.
    Los forms no se devuelven: se devuelve lo que tienen adentro."""
    salida = []
    pila = []  # (nivel del form, matriz acumulada hasta su contenido)
    for obj in pagina.get_objects(max_depth=PROFUNDIDAD_MAXIMA):
        while pila and pila[-1][0] >= obj.level:
            pila.pop()
        acumulada = pila[-1][1] if pila else None
        if obj.type == raw.FPDF_PAGEOBJ_FORM:
            m = obj.get_matrix()
            propia = (m.a, m.b, m.c, m.d, m.e, m.f)
            pila.append((obj.level, _componer(propia, acumulada) if acumulada else propia))
            continue
        try:
            caja = tuple(float(v) for v in obj.get_bounds())
        except Exception:  # objeto sin caja (por ejemplo, un texto vacío)
            continue
        salida.append((obj.type, _transformar(caja, acumulada) if acumulada else caja))
    return salida
