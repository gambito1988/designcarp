"""PDF de la orden de fabricación, sin dependencias: un escritor mínimo de PDF 1.4 con las fuentes estándar
Helvetica y Helvetica-Bold (codificación WinAnsi: tildes, ñ, ×, ², –, — y …), tablas con texto en varias
líneas y el dibujo de cada placa.

Dibuja el documento de orden.documento() tal cual: los textos de las celdas ya vienen formateados, así el PDF
dice lo mismo que la pantalla.
"""
import zlib

ANCHO, ALTO = 842, 595  # A4 apaisada, en puntos
MARGEN = 32
TAM, INTERLINEA = 7.5, 9.2

# Anchos de Helvetica (milésimos de em) para ASCII 32–126; el resto se aproxima con el de la letra base.
_ANCHOS = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556,
           556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278,
           500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469,
           556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500,
           278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584]
_OTROS = {"á": 556, "é": 556, "í": 278, "ó": 556, "ú": 556, "ü": 556, "ñ": 556, "Á": 667, "É": 667, "Í": 278,
          "Ó": 778, "Ú": 722, "Ñ": 722, "×": 584, "²": 333, "°": 400, "º": 365, "ª": 370, "–": 556, "—": 1000,
          "…": 1000, "·": 278, "¿": 611, "¡": 333, "«": 556, "»": 556}


def ancho_texto(s, tam=TAM, negrita=False):
    total = sum(_ANCHOS[ord(c) - 32] if 32 <= ord(c) <= 126 else _OTROS.get(c, 556) for c in s)
    return total * tam / 1000 * (1.06 if negrita else 1)


def _cadena(s):
    b = s.encode("cp1252", "replace")
    return b"(" + b.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)") + b")"


def partir(s, ancho, tam=TAM, negrita=False):
    """Parte un texto en líneas que entran en el ancho (una palabra muy larga se corta por letras)."""
    lineas = []
    for parrafo in str(s).split("\n"):
        actual = ""
        for palabra in parrafo.split(" "):
            prueba = f"{actual} {palabra}" if actual else palabra
            if ancho_texto(prueba, tam, negrita) <= ancho:
                actual = prueba
                continue
            if actual:
                lineas.append(actual)
            actual = ""
            for c in palabra:
                if actual and ancho_texto(actual + c, tam, negrita) > ancho:
                    lineas.append(actual)
                    actual = ""
                actual += c
        lineas.append(actual)
    return lineas or [""]


class Lienzo:
    def __init__(self, titulo, pie):
        self.paginas, self.titulo, self.pie = [], titulo, pie
        self.nueva_pagina()

    def nueva_pagina(self):
        self.ops = []
        self.paginas.append(self.ops)
        self.y = MARGEN
        self.texto(MARGEN, self.y + 8, self.titulo, 9, True)
        self.linea(MARGEN, self.y + 12, ANCHO - MARGEN, self.y + 12)
        self.y += 22

    def lugar(self, alto):
        if self.y + alto > ALTO - MARGEN - 14:
            self.nueva_pagina()

    def texto(self, x, y, s, tam=TAM, negrita=False, gris=0.0):
        """x, y desde arriba a la izquierda; y es la línea de base."""
        self.ops.append(b"BT %s %.2f Tf %.2f g %.2f %.2f Td %s Tj ET" % (
            b"/F2" if negrita else b"/F1", tam, gris, x, ALTO - y, _cadena(s)))

    def linea(self, x1, y1, x2, y2, gris=0.6, grosor=0.4):
        self.ops.append(b"%.2f G %.2f w %.2f %.2f m %.2f %.2f l S" % (gris, grosor, x1, ALTO - y1, x2, ALTO - y2))

    def rect(self, x, y, w, h, relleno=None, borde=0.3, grosor=0.4, punteado=False):
        r = b"%.2f %.2f %.2f %.2f re" % (x, ALTO - y - h, w, h)
        estilo = b"[2 2] 0 d " if punteado else b""
        if relleno is not None:
            self.ops.append(estilo + b"%.2f g %.2f G %.2f w %s B [] 0 d" % (relleno, borde, grosor, r))
        else:
            self.ops.append(estilo + b"%.2f G %.2f w %s S [] 0 d" % (borde, grosor, r))

    def parrafo(self, s, tam=TAM, negrita=False, gris=0.0, ancho=ANCHO - 2 * MARGEN):
        for linea in partir(s, ancho, tam, negrita):
            self.lugar(tam * 1.25)
            self.y += tam * 1.25
            self.texto(MARGEN, self.y, linea, tam, negrita, gris)

    def titulo_seccion(self, s):
        self.lugar(40)
        self.y += 10
        self.parrafo(s, 10, True)
        self.y += 3

    def tabla(self, columnas, filas, anchos=None):
        disponible = ANCHO - 2 * MARGEN
        if anchos is None:
            anchos = _anchos(columnas, filas, disponible)
        x0 = [MARGEN + sum(anchos[:i]) for i in range(len(anchos))]

        def cabeza():
            lineas = [partir(c, w - 4, TAM, True) for c, w in zip(columnas, anchos)]
            alto = max(len(l) for l in lineas) * INTERLINEA + 3
            self.lugar(alto + INTERLINEA * 2)
            self.rect(MARGEN, self.y, disponible, alto, relleno=0.9, borde=0.9)
            for x, ls in zip(x0, lineas):
                for k, l in enumerate(ls):
                    self.texto(x + 2, self.y + (k + 1) * INTERLINEA - 1, l, TAM, True)
            self.y += alto

        cabeza()
        for fila in filas:
            lineas = [partir(c, w - 4) for c, w in zip(fila, anchos)]
            alto = max(len(l) for l in lineas) * INTERLINEA + 3
            if self.y + alto > ALTO - MARGEN - 14:
                self.nueva_pagina()
                cabeza()
            for x, ls in zip(x0, lineas):
                for k, l in enumerate(ls):
                    self.texto(x + 2, self.y + (k + 1) * INTERLINEA - 1, l)
            self.y += alto
            self.linea(MARGEN, self.y, MARGEN + disponible, self.y, 0.82)

    def placas(self, placas):
        """Dibujo de cada placa a escala, de a dos por fila, con el número de cada pieza (el de la tabla
        "Piezas por placa") y los sobrantes reutilizables en punteado."""
        hueco = 14
        columna = (ANCHO - 2 * MARGEN - hueco) / 2
        for i in range(0, len(placas), 2):
            fila = placas[i:i + 2]
            escalas = [min(columna / p["largo"], 210 / p["ancho"]) for p in fila]
            alto = max(p["ancho"] * e for p, e in zip(fila, escalas))
            self.lugar(alto + 30)
            self.y += 12
            for k, (p, escala) in enumerate(zip(fila, escalas)):
                self._placa(p, MARGEN + k * (columna + hueco), self.y, escala, columna)
            self.y += alto + 10

    def _placa(self, p, x0, y, escala, columna):
        titulo = (f"{p['material']} · placa {p['numero']} de {p['de']} · {_mm(p['largo'])} × {_mm(p['ancho'])} mm"
                  f"{' · veta horizontal' if p['veta'] else ''} · aprovechamiento {_mm(p['uso'])} %")
        self.texto(x0, y, partir(titulo, columna, 8, True)[0], 8, True)
        y0, w, h = y + 5, p["largo"] * escala, p["ancho"] * escala
        self.rect(x0, y0, w, h, relleno=1.0, borde=0.2, grosor=0.8)
        for s in p["sobrantes"]:
            if s["reutilizable"]:
                self.rect(x0 + s["x"] * escala, y0 + s["y"] * escala, s["w"] * escala, s["h"] * escala,
                          relleno=0.95, borde=0.5, punteado=True)
        for x in p["piezas"]:
            px, py, pw, ph = x0 + x["x"] * escala, y0 + x["y"] * escala, x["w"] * escala, x["h"] * escala
            self.rect(px, py, pw, ph, relleno=0.82, borde=0.25)
            etiqueta = str(x["n"])
            tam = max(5.0, min(9.0, ph * 0.6))
            if ancho_texto(etiqueta, tam, True) < pw - 2 and tam < ph:
                self.texto(px + (pw - ancho_texto(etiqueta, tam, True)) / 2, py + ph / 2 + tam * 0.35, etiqueta, tam,
                           True)

    def bytes(self):
        n = len(self.paginas)
        for i, ops in enumerate(self.paginas, 1):
            self.ops = ops
            self.linea(MARGEN, ALTO - MARGEN - 9, ANCHO - MARGEN, ALTO - MARGEN - 9)
            self.texto(MARGEN, ALTO - MARGEN, f"Página {i} de {n} · {self.pie}", 6.5, gris=0.3)
        objetos = [b"<< /Type /Catalog /Pages 2 0 R >>", None,
                   b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
                   b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"]
        hojas = []
        for ops in self.paginas:
            datos = zlib.compress(b"\n".join(ops))
            objetos.append(b"<< /Length %d /Filter /FlateDecode >>\nstream\n%s\nendstream" % (len(datos), datos))
            objetos.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Contents %d 0 R "
                           b"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> >>" % (ANCHO, ALTO, len(objetos)))
            hojas.append(len(objetos))
        objetos[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(b"%d 0 R" % k for k in hojas), len(hojas))
        salida, posiciones = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"), []
        for k, obj in enumerate(objetos, 1):
            posiciones.append(len(salida))
            salida += b"%d 0 obj\n%s\nendobj\n" % (k, obj)
        xref = len(salida)
        salida += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objetos) + 1)
        salida += b"".join(b"%010d 00000 n \n" % p for p in posiciones)
        salida += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objetos) + 1, xref)
        return bytes(salida)


def _mm(v):
    return f"{v:.1f}".rstrip("0").rstrip(".").replace(".", ",")


def _anchos(columnas, filas, disponible):
    """Ancho natural de cada columna; si no entran, se achican las más anchas (el texto pasa a varias líneas)."""
    natural = [max([ancho_texto(c, TAM, True)] + [ancho_texto(f[i]) for f in filas]) + 6
               for i, c in enumerate(columnas)]
    minimo = [min(n, max(28.0, max(ancho_texto(p, TAM, True) for p in c.split()) + 6)) for n, c in zip(natural, columnas)]
    anchos = natural[:]
    while sum(anchos) > disponible:
        exceso = sum(anchos) - disponible
        reducibles = [i for i, a in enumerate(anchos) if a > minimo[i] + 0.5]
        if not reducibles:
            break
        tope = max(anchos[i] for i in reducibles)
        mayores = [i for i in reducibles if anchos[i] >= tope - 0.5]
        segundo = max([anchos[i] for i in reducibles if i not in mayores] + [0])
        baja = min(exceso / len(mayores), tope - max(segundo, max(minimo[i] for i in mayores)))
        for i in mayores:
            anchos[i] = max(minimo[i], anchos[i] - max(baja, 0.5))
    if sum(anchos) < disponible:
        extra = (disponible - sum(anchos)) / len(anchos)
        anchos = [a + extra for a in anchos]
    return anchos


def documento_pdf(doc):
    """El PDF de un documento de orden.documento()."""
    corta = doc["huella"][:16]
    titulo = f"Orden de fabricación y plan de corte · {doc['cabecera'][0][1]} · revisión {doc['revision']}"
    pie = f"huella del documento {corta}" + (f" · {doc['aviso']}" if doc["aviso"] else "")
    L = Lienzo(titulo, pie)
    if doc["aviso"]:
        L.lugar(24)
        L.rect(MARGEN, L.y, ANCHO - 2 * MARGEN, 18, relleno=0.93, borde=0.3, grosor=0.8)
        L.texto(MARGEN + 6, L.y + 12, doc["aviso"], 9.5, True)
        L.y += 24
    L.tabla(["Dato", "Valor"], doc["cabecera"], [130, ANCHO - 2 * MARGEN - 130])
    L.parrafo(f"Huella del documento: {doc['huella']}", 7, gris=0.3)
    L.parrafo(doc["nota_corte"], 7, gris=0.3)
    for s in doc["secciones"]:
        L.titulo_seccion(s["titulo"])
        if s["textos"]:
            L.tabla([c["titulo"] for c in s["columnas"]], s["textos"])
        else:
            L.parrafo(s["vacio"] or "—", gris=0.3)
    if doc["placas"]:
        L.titulo_seccion("Dibujo de las placas")
        L.parrafo("Los números son los de \"Piezas por placa\". En punteado, los sobrantes reutilizables. "
                  "X hacia la derecha e Y hacia abajo desde la esquina superior izquierda.", 7, gris=0.3)
        L.placas(doc["placas"])
    return L.bytes()
