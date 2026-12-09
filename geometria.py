"""Lee la geometría de un plano vectorial: vistas, escala, cuerpos, estantes, cajones, puertas y zócalo.

Funciona con vistas de frente donde cada cuerpo está dibujado con doble línea (exterior e interior
del tablero). Lo que no está dibujado (fondo, herrajes, uniones) no sale de acá: lo agregan las
reglas de desarme.py. Coordenadas en puntos PDF, origen arriba a la izquierda.
"""
from collections import namedtuple
from statistics import median

import pdfplumber

from db import Error

Caja = namedtuple("Caja", "x y w h relleno")


def dentro(a, b, t=0.8):
    """¿La caja a está dentro de b?"""
    return a.x >= b.x - t and a.y >= b.y - t and a.x + a.w <= b.x + b.w + t and a.y + a.h <= b.y + b.h + t


def rectangulos(pagina):
    """Rectángulos alineados a los ejes, sin repetidos. relleno=True si además están pintados.

    Los programas de dibujo suelen pintar cada tablero con dos triángulos y trazar aparte el contorno,
    por eso se agrupa todo lo que comparte la misma caja y tiene sus puntos en las esquinas.
    """
    salida, pintados, paredes = {}, set(), set()
    for s in pagina.rects + pagina.curves:
        w, h = s["x1"] - s["x0"], s["bottom"] - s["top"]
        if w < 1 or h < 1:
            continue
        if not all(min(abs(x - s["x0"]), abs(x - s["x1"])) < 0.2 and min(abs(y - s["top"]), abs(y - s["bottom"])) < 0.2
                   for x, y in s.get("pts") or []):
            continue
        clave = tuple(round(v * 2) for v in (s["x0"], s["top"], w, h))
        if s.get("fill"):
            c = s.get("non_stroking_color") or ()
            if c and max(c) - min(c) < 0.02 and 0.3 < c[0] < 0.8:
                paredes.add(clave)  # las paredes se dibujan en gris
            pintados.add(clave)
        salida[clave] = (s["x0"], s["top"], w, h)
    return [Caja(*v, k in pintados) for k, v in salida.items() if k not in paredes]


def titulos(palabras):
    """Ubica los rótulos VISTA EXTERIOR / VISTA INTERIOR / PLANTA."""
    hallados = []
    for p in palabras:
        t = p["text"].upper()
        vecina = any(q["text"].upper() == "VISTA" and abs(q["top"] - p["top"]) < 3 and 0 <= p["x0"] - q["x1"] < 15
                     for q in palabras)
        if t in ("EXTERIOR", "INTERIOR") and vecina:
            hallados.append((p["top"], t.lower()))
        elif t == "PLANTA" and p["bottom"] - p["top"] > 8:
            hallados.append((p["top"], "planta"))
    return sorted(hallados)


def zona(hallados, nombre, alto_pagina):
    for i, (y, n) in enumerate(hallados):
        if n == nombre:
            return y, hallados[i + 1][0] if i + 1 < len(hallados) else alto_pagina
    return None


def escalas(pagina, cotas):
    """Puntos por metro en horizontal y vertical, comparando cada cota con su línea de cota."""
    resultado = {}
    for eje in ("x", "y"):
        votos = []
        for i, c in enumerate(cotas):
            if (c["h"] > c["w"]) != (eje == "y"):
                continue
            for ln in pagina.lines:
                w, h = ln["x1"] - ln["x0"], ln["bottom"] - ln["top"]
                if eje == "x" and h < 0.3 and ln["x0"] < c["cx"] < ln["x1"] and -3 < ln["top"] - c["cy"] < 10:
                    medio, largo = (ln["x0"] + ln["x1"]) / 2, w
                    if abs(medio - c["cx"]) < 0.15 * w + 2:
                        votos.append((largo / c["mm"] * 1000, i, c["mm"]))
                if eje == "y" and w < 0.3 and ln["top"] < c["cy"] < ln["bottom"] and abs(ln["x0"] - c["cx"]) < 10:
                    medio, largo = (ln["top"] + ln["bottom"]) / 2, h
                    if abs(medio - c["cy"]) < 0.15 * h + 2:
                        votos.append((largo / c["mm"] * 1000, i, c["mm"]))
        mejor = None
        for r, _, _ in votos:
            grupo = {i: (s, mm) for s, i, mm in votos if abs(s - r) < 0.012 * r}
            peso = (len(grupo), sum(mm for _, mm in grupo.values()))
            if not mejor or peso > mejor[0]:
                mejor = (peso, sum(s * mm for s, mm in grupo.values()) / peso[1])
        if mejor and mejor[0][0] >= 2:
            resultado[eje] = (mejor[1], mejor[0][0])
    if not resultado:
        raise Error("No pude calcular la escala: no encontré cotas que coincidan con sus líneas.")
    x = resultado.get("x") or resultado["y"]
    y = resultado.get("y") or resultado["x"]
    return x[0] / 1000, y[0] / 1000, x[1] + y[1]  # puntos por mm


def redondear(mm):
    """Lleva a múltiplo de 5 si la diferencia entra en el error de dibujo."""
    cinco = 5 * round(mm / 5)
    return cinco if abs(cinco - mm) <= 3 else round(mm)


def cuerpos(cajas, sx, sy):
    """Un cuerpo es un rectángulo con otro adentro a la misma distancia de los 4 lados (el tablero)."""
    hallados = []
    grandes = [c for c in cajas if c.w / sx > 250 and c.h / sy > 250]
    for ext in grandes:
        for int_ in grandes:
            bordes = (int_.x - ext.x, int_.y - ext.y, ext.x + ext.w - int_.x - int_.w, ext.y + ext.h - int_.y - int_.h)
            t = median(bordes)
            if 12 <= t / sx <= 45 and max(bordes) - min(bordes) < 0.6:
                if not any(abs(e.x - ext.x) < 1 and abs(e.y - ext.y) < 1 for e, _, _ in hallados):
                    hallados.append((ext, int_, t))
    return sorted(hallados, key=lambda c: (round(c[0].x / 5), c[0].y))


def contenido(ext, int_, t, cajas, curvas, palabras, sx, sy):
    adentro = [c for c in cajas if dentro(c, int_) and (c.w, c.h) != (int_.w, int_.h)]
    texto = [p for p in palabras if int_.x < (p["x0"] + p["x1"]) / 2 < int_.x + int_.w
             and int_.y < (p["top"] + p["bottom"]) / 2 < int_.y + int_.h]

    def que_contiene(p):
        cx, cy = (p["x0"] + p["x1"]) / 2, (p["top"] + p["bottom"]) / 2
        con = [c for c in adentro if c.w > 0.8 * int_.w and c.x < cx < c.x + c.w and c.y < cy < c.y + c.h
               and c.h / sy > 60]
        return min(con, key=lambda c: c.h) if con else None

    cajones, bandejas = [], []
    for p in texto:
        t_ = p["text"].upper()
        if t_.startswith(("CAJON", "CAJÓN")):
            c = que_contiene(p)
            cajones.append({"caja": c, "alto": redondear(c.h / sy) if c else None})
        elif t_.startswith("BANDEJA"):
            bandejas.append(p)
    frentes = [c["caja"] for c in cajones if c["caja"]]
    estantes, barrales, divisiones = [], [], []
    for c in adentro:
        if c.w > 0.9 * int_.w and abs(c.h - t) < 0.6:
            if any(f.y - 0.5 <= c.y and c.y + c.h <= f.y + f.h + 0.5 for f in frentes):
                continue  # borde del frente de un cajón
            if bandejas and c.y + c.h > int_.y + int_.h - 1:
                continue  # base de la bandeja
            if not c.relleno:
                barrales.append(c)
            else:
                estantes.append(c)
        elif c.h > 0.9 * int_.h and abs(c.w - t * sx / sy) < 0.8:
            divisiones.append(c)
    # prendas colgadas: dibujos largos y angostos
    colgado = sum(1 for k in curvas if dentro(k, int_, 2) and k.h / sy > 700 and k.w / sx < 200)
    avisos = []
    if colgado >= 3 and not barrales:
        avisos.append("Se ven prendas colgadas pero no encontré el barral: revisalo.")
    if any(c["caja"] is None for c in cajones):
        avisos.append("Hay un rótulo CAJON sin frente dibujado: cargá su alto.")
    return {"estantes": sorted(estantes, key=lambda c: c.y), "barrales": barrales, "divisiones": divisiones,
            "cajones": sorted(cajones, key=lambda c: c["caja"].y if c["caja"] else 0),
            "bandejas": len(bandejas), "avisos": avisos}


def puertas(cajas, modulos, sx, sy, rango):
    """Puertas de la vista exterior, asignadas a los cuerpos según su posición relativa."""
    hojas = [c for c in cajas if rango[0] < c.y < rango[1] and 180 < c.w / sx < 950 and c.h / sy > 250]
    hojas = [c for c in hojas if not any(o != c and dentro(o, c) and o.w / sx > 180 and o.h / sy > 250 for o in hojas)]
    if not hojas or not modulos:
        return [[] for _ in modulos], hojas

    def marco(lista):
        x0, y0 = min(c.x for c in lista), min(c.y for c in lista)
        return x0, y0, max(c.x + c.w for c in lista) - x0, max(c.y + c.h for c in lista) - y0
    a, b = marco(hojas), marco(modulos)
    asignadas = [[] for _ in modulos]
    for h in hojas:
        u, v = (h.x + h.w / 2 - a[0]) / a[2], (h.y + h.h / 2 - a[1]) / a[3]
        px, py = b[0] + u * b[2], b[1] + v * b[3]
        for i, m in enumerate(modulos):
            if m.x <= px <= m.x + m.w and m.y <= py <= m.y + m.h:
                asignadas[i].append(h)
                break
    return asignadas, hojas


def leer(ruta, numero, cotas_pct):
    """cotas_pct: salida de planos.cotas() (posiciones en % de la página)."""
    with pdfplumber.open(ruta) as doc:
        pagina = doc.pages[numero - 1]
        W, H = pagina.width, pagina.height
        cotas = [{"mm": c["mm"], "w": c["w"] * W / 100, "h": c["h"] * H / 100,
                  "cx": (c["x"] + c["w"] / 2) * W / 100, "cy": (c["y"] + c["h"] / 2) * H / 100} for c in cotas_pct]
        if len(pagina.lines) + len(pagina.rects) + len(pagina.curves) < 20:
            raise Error("Esta página no tiene dibujo vectorial (parece escaneada o es una imagen).")
        palabras = pagina.extract_words()
        rotulos = titulos(palabras)
        interior = zona(rotulos, "interior", H)
        if not interior:
            raise Error("No encontré una 'VISTA INTERIOR' en esta página. El desarme automático solo lee "
                        "vistas interiores rotuladas; para este plano usá una receta.")
        sx, sy, apoyo = escalas(pagina, cotas)
        cajas = rectangulos(pagina)
        en_interior = [c for c in cajas if interior[0] < c.y < interior[1]]
        hallados = cuerpos(en_interior, sx, sy)
        if not hallados:
            raise Error("Hay vista interior, pero no reconocí cuerpos dibujados con doble línea.")
        curvas = [Caja(k["x0"], k["top"], k["x1"] - k["x0"], k["bottom"] - k["top"], False) for k in pagina.curves]
        exts = [h[0] for h in hallados]
        exterior = zona(rotulos, "exterior", H)
        asignadas, hojas = puertas(cajas, exts, sx, sy, exterior) if exterior else ([[] for _ in exts], [])
        ancho_total = max(c.x + c.w for c in exts) - min(c.x for c in exts)
        base = max(c.y + c.h for c in exts)
        zocalo = next((redondear(c.h / sy) for c in en_interior if abs(c.y - base) < 4 and c.w > 0.97 * ancho_total
                       and 30 <= c.h / sy <= 160), 0)

        def pct(c):
            return {"x": round(100 * c.x / W, 3), "y": round(100 * c.y / H, 3),
                    "w": round(100 * c.w / W, 3), "h": round(100 * c.h / H, 3)}
        modulos, marcas = [], []
        for i, (ext, int_, t) in enumerate(hallados):
            k = contenido(ext, int_, t, en_interior, curvas, palabras, sx, sy)
            nombre = f"Cuerpo {i + 1}"
            modulos.append({
                "nombre": nombre, "ancho": redondear(ext.w / sx), "alto": redondear(ext.h / sy),
                "interior": redondear(int_.w / sx), "espesor": round((t / sx)),
                "estantes": len(k["estantes"]), "barrales": len(k["barrales"]), "divisiones": len(k["divisiones"]),
                "cajones": [c["alto"] or 200 for c in k["cajones"]], "bandejas": k["bandejas"],
                "puertas": [{"ancho": redondear(p.w / sx), "alto": redondear(p.h / sy)} for p in asignadas[i]],
                "avisos": k["avisos"]})
            marcas.append({"tipo": "cuerpo", "texto": nombre, **pct(ext)})
            marcas += [{"tipo": "estante", "texto": "Estante", **pct(c)} for c in k["estantes"]]
            marcas += [{"tipo": "barral", "texto": "Barral", **pct(c)} for c in k["barrales"]]
            marcas += [{"tipo": "cajon", "texto": "Cajón", **pct(c["caja"])} for c in k["cajones"] if c["caja"]]
            marcas += [{"tipo": "puerta", "texto": "Puerta", **pct(p)} for p in asignadas[i]]
        # profundidad: cota escrita en la vista de planta
        prof = None
        planta = zona(rotulos, "planta", H)
        if planta:
            candidatas = [c["mm"] for c in cotas if planta[0] < c["cy"] < planta[1] and c["h"] > c["w"]
                          and 200 <= c["mm"] <= 900]
            prof = max(candidatas) if candidatas else None
        sueltas = len(hojas) - sum(len(a) for a in asignadas)
        return {"modulos": modulos, "marcas": marcas, "zocalo": zocalo, "profundidad": prof,
                "ancho_total": redondear(ancho_total / sx), "apoyo": apoyo,
                "avisos": [f"{sueltas} puertas no pude asignarlas a un cuerpo."] if sueltas else []}
