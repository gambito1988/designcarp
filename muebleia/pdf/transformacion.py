"""Transformación entre coordenadas PDF (puntos, origen abajo a la izquierda, página sin rotar) y
píxeles de un render (origen arriba a la izquierda, ya rotado como se ve).

PDFium renderiza el cropbox aplicando /Rotate. Para un render a escala s, con cropbox (cx0, cy0,
cx1, cy1) de ancho w y alto h y punto (x, y) relativo al cropbox (u = x - cx0, v = y - cy0):

    rotación   0: px = s*u,       py = s*(h - v)
    rotación  90: px = s*v,       py = s*u
    rotación 180: px = s*(w - u), py = s*v
    rotación 270: px = s*(h - v), py = s*(w - u)

Verificado contra pdfium (get_posconv) en tests/unit/test_pdf_lectura.py.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Transformacion:
    cropbox: tuple  # (x0, y0, x1, y1) en puntos PDF
    rotacion: int   # 0, 90, 180 o 270

    @classmethod
    def de_pagina(cls, pagina):
        return cls(tuple(float(v) for v in pagina.get_cropbox()), int(pagina.get_rotation()) % 360)

    @classmethod
    def de_dict(cls, d):
        return cls(tuple(d["cropbox"]), int(d["rotacion"]))

    def a_dict(self):
        return {"cropbox": list(self.cropbox), "rotacion": self.rotacion}

    @property
    def _wh(self):
        x0, y0, x1, y1 = self.cropbox
        return x1 - x0, y1 - y0

    @property
    def tamano_visible(self):
        """(ancho, alto) en puntos tal como se ve la página (con la rotación aplicada)."""
        w, h = self._wh
        return (h, w) if self.rotacion in (90, 270) else (w, h)

    def pt_a_px(self, x, y, escala=1.0):
        w, h = self._wh
        u, v = x - self.cropbox[0], y - self.cropbox[1]
        px, py = {0: (u, h - v), 90: (v, u), 180: (w - u, v), 270: (h - v, w - u)}[self.rotacion]
        return px * escala, py * escala

    def px_a_pt(self, px, py, escala=1.0):
        w, h = self._wh
        a, b = px / escala, py / escala
        u, v = {0: (a, h - b), 90: (b, a), 180: (w - a, b), 270: (w - b, h - a)}[self.rotacion]
        return u + self.cropbox[0], v + self.cropbox[1]

    def caja_px_a_pt(self, caja, escala=1.0):
        """(x0, y0, x1, y1) en píxeles -> (izquierda, abajo, derecha, arriba) en puntos PDF."""
        puntos = [self.px_a_pt(x, y, escala) for x in (caja[0], caja[2]) for y in (caja[1], caja[3])]
        xs, ys = [p[0] for p in puntos], [p[1] for p in puntos]
        return min(xs), min(ys), max(xs), max(ys)

    def caja_pt_a_porcentaje(self, caja):
        """(izquierda, abajo, derecha, arriba) en puntos -> [x, y, w, h] en % de la página visible,
        el mismo formato que ya usan planos.cotas() y la interfaz."""
        puntos = [self.pt_a_px(x, y) for x in (caja[0], caja[2]) for y in (caja[1], caja[3])]
        xs, ys = [p[0] for p in puntos], [p[1] for p in puntos]
        ancho, alto = self.tamano_visible
        return [round(100 * min(xs) / ancho, 3), round(100 * min(ys) / alto, 3),
                round(100 * (max(xs) - min(xs)) / ancho, 3), round(100 * (max(ys) - min(ys)) / alto, 3)]
