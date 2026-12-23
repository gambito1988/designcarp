"""Vistas de una página: límites, tipo, rótulo, código, escala y cotas (§6.2 paso 7 y §7).

Reglas fijas, sin IA y sin inventar:

1. Límites. Los trazos vectoriales se agrupan por cercanía: dos trazos separados por menos de
   2 × SEPARACION puntos son del mismo dibujo, y dos dibujos cuyas cajas se pisan se unen.
   Se descartan el marco de la hoja y las líneas que la cruzan casi entera (LARGO_MARCO).
2. Rótulo. Se buscan rótulos en el texto (digital u OCR): "VISTA FRONTAL", "VISTA INTERIOR",
   "PLANTA", "CORTE A-A"... Los rótulos sueltos que también son nombres de piezas ("frente",
   "lateral") NO cuentan: "frente de cajón" no es una vista. En la misma línea, después del rótulo,
   se buscan el código del mueble ("M1", "MUEBLE 2") y la escala ("ESC 1:20").
3. Cada rótulo se asigna al dibujo más cercano, debajo o encima de él, a menos de
   DISTANCIA_ROTULO puntos. Si dos rótulos caen sobre un mismo dibujo, los dos comparten los límites
   y se avisa para revisarlos.
4. Un rótulo sin dibujo vectorial cerca da una vista con límites desconocidos SOLO si la hoja tiene
   imágenes (el dibujo puede estar escaneado). En una hoja vectorial, un rótulo sin dibujo es un título
   ("Detalle - Cocina"): no es una vista y queda como aviso informativo.
   Un dibujo sin rótulo da una vista "desconocida", solo si tiene cotas o es grande.
5. Las cotas y escalas se asignan a la vista cuyo dibujo las contiene (con un margen).
6. Las dimensiones de una vista son la cota mayor de cada dirección (horizontal o vertical), y su
   significado depende del tipo: en un frente la horizontal es el ancho y la vertical el alto; en
   una planta, ancho y profundidad; en un lateral, profundidad y alto. Es una pista para asociar
   vistas, no una medida del mueble.

No convierte rectángulos en piezas: primero delimita y clasifica la vista (§7).
Funciones puras: reciben cajas y textos y devuelven diccionarios serializables.
"""
import re

import pypdfium2.raw as raw

from muebleia.pdf.cotas import ESCALA, normalizar
from muebleia.pdf.texto import DE_OCR

TIPOS = ("planta", "frente", "lateral", "seccion", "interior", "detalle", "planilla", "otra", "desconocida")

SEPARACION = 8.0        # pt
LARGO_MARCO = 0.9       # un trazo de más del 90 % del ancho o alto de la hoja es el marco
DISTANCIA_ROTULO = 60.0  # pt
MARGEN_COTAS = 12.0     # pt alrededor del dibujo donde todavía se toman sus cotas
AREA_MINIMA = 0.03      # un dibujo sin rótulo ni cotas cuenta como vista solo si cubre el 3 % de la hoja
TAMANO_CELDA = 50.0     # pt, grilla para agrupar sin comparar todos contra todos

_ESP = r"[ \t]+"
ROTULOS = [  # (tipo, patrón sobre texto normalizado, confianza): el primero que coincide gana
    ("planilla", rf"\bplanilla\b|\blista{_ESP}de{_ESP}(?:corte|piezas|materiales)\b|\bdespiece\b|\bcomputo\b", 90),
    ("interior", rf"\bvista{_ESP}interior\b", 90),
    ("lateral", rf"\bvista{_ESP}lateral\b|\belevacion{_ESP}lateral\b", 90),
    ("frente", rf"\bvista{_ESP}(?:frontal|exterior|de{_ESP}frente|anterior)\b|\belevacion\b|\balzado\b", 90),
    ("planta", rf"\bvista{_ESP}(?:superior|en{_ESP}planta)\b|\bplanta\b", 75),
    ("seccion", rf"\bcorte{_ESP}([a-z0-9]{{1,2}})[ \t]*-[ \t]*([a-z0-9]{{1,2}})\b"
                rf"|\bcorte{_ESP}(?:transversal|longitudinal)\b|\bseccion\b", 85),
    ("detalle", rf"(?<!plano de )\bdetalle\b", 80),
    ("otra", rf"\bvista{_ESP}[a-z]+", 50),
]
ROTULOS = [(t, re.compile(p), c) for t, p, c in ROTULOS]
CODIGO = re.compile(r"\b(mueble|modulo|mod|placard|ropero|alacena|bajo|vanitory|rack|biblioteca)\.?[ \t]*"
                    r"(?:n[o°º]\.?[ \t]*)?(\d{1,3})\b|\b([a-z]{1,3})[ \t]?-?[ \t]?(\d{1,3})\b")
# "M1" es el código más común: la "m" no se excluye (una unidad va después del número, no antes)
NO_SON_CODIGO = {"esc", "n", "no", "nro", "de", "en", "la", "el", "h", "a", "x", "y", "e"}
REFERENCIA_DETALLE = re.compile(r"detalle[ \t]*(?:n[o°º]\.?[ \t]*)?([a-z0-9]{1,3})\b")
EJES = {"frente": ("ancho", "alto"), "interior": ("ancho", "alto"), "planta": ("ancho", "prof"),
        "lateral": ("prof", "alto")}


def trazos(objetos):
    """Cajas (en la página) de los trazos vectoriales, desde objetos.recorrer()."""
    return [caja for tipo, caja in objetos if tipo == raw.FPDF_PAGEOBJ_PATH]


def _visible(t, caja):
    """(izq, abajo, der, arriba) en puntos PDF -> (x0, y0, x1, y1) en puntos de la hoja como se ve
    (origen arriba a la izquierda, con la rotación aplicada)."""
    puntos = [t.pt_a_px(x, y) for x in (caja[0], caja[2]) for y in (caja[1], caja[3])]
    xs, ys = [p[0] for p in puntos], [p[1] for p in puntos]
    return min(xs), min(ys), max(xs), max(ys)


def _union(a, b):
    return min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])


def _cerca(a, b, distancia):
    return a[0] <= b[2] + distancia and b[0] <= a[2] + distancia and a[1] <= b[3] + distancia and b[1] <= a[3] + distancia


def _area(c):
    return max(c[2] - c[0], 0) * max(c[3] - c[1], 0)


def agrupar(cajas, separacion=SEPARACION):
    """Grupos de cajas cercanas: [(caja que los envuelve, cantidad de trazos)]."""
    padre = list(range(len(cajas)))

    def raiz(i):
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i

    grilla = {}
    for i, (x0, y0, x1, y1) in enumerate(cajas):
        for gx in range(int((x0 - separacion) // TAMANO_CELDA), int((x1 + separacion) // TAMANO_CELDA) + 1):
            for gy in range(int((y0 - separacion) // TAMANO_CELDA), int((y1 + separacion) // TAMANO_CELDA) + 1):
                grilla.setdefault((gx, gy), []).append(i)
    for lista in grilla.values():
        for n, i in enumerate(lista):
            for j in lista[n + 1:]:
                ri, rj = raiz(i), raiz(j)
                if ri != rj and _cerca(cajas[i], cajas[j], 2 * separacion):
                    padre[ri] = rj
    grupos = {}
    for i, caja in enumerate(cajas):
        r = raiz(i)
        envolvente, cantidad = grupos.get(r, (caja, 0))
        grupos[r] = (_union(envolvente, caja), cantidad + 1)
    salida = list(grupos.values())
    unido = True
    while unido:  # dibujos cuyas cajas se pisan (uno dentro de otro, una L) son uno solo
        unido = False
        for i in range(len(salida)):
            for j in range(i + 1, len(salida)):
                if _cerca(salida[i][0], salida[j][0], 0):
                    salida[i] = (_union(salida[i][0], salida[j][0]), salida[i][1] + salida[j][1])
                    del salida[j]
                    unido = True
                    break
            if unido:
                break
    return salida


def _segmentos(linea_norm, inicio_linea):
    """Rótulos de una línea: [(tipo, confianza, match, inicio, fin)]; varios rótulos en la misma línea
    (dos vistas una al lado de la otra) se cortan donde empieza el siguiente."""
    hallados, ocupado = [], []
    for tipo, patron, confianza in ROTULOS:
        for m in patron.finditer(linea_norm):
            if all(m.end() <= a or m.start() >= b for a, b in ocupado):
                ocupado.append((m.start(), m.end()))
                hallados.append((m.start(), tipo, confianza, m))
    hallados.sort(key=lambda h: h[0])
    salida = []
    for n, (inicio, tipo, confianza, m) in enumerate(hallados):
        fin = hallados[n + 1][0] if n + 1 < len(hallados) else len(linea_norm)
        salida.append((tipo, confianza, m, inicio_linea + inicio, inicio_linea + fin))
    return salida


def _recortar(fuente, inicio, fin, fin_rotulo):
    """El segmento termina donde aparece un hueco grande entre letras (otro texto de la misma línea)."""
    previa = None
    for i in range(inicio, fin):
        caja = fuente.cajas[i]
        if not caja:
            continue
        if previa and i > fin_rotulo:
            alto = max(caja[3] - caja[1], caja[2] - caja[0], 1)
            if max(caja[0] - previa[2], previa[0] - caja[2], caja[1] - previa[3], previa[1] - caja[3]) > 3 * alto:
                return i
        previa = caja
    return fin


def rotulos(fuentes, t):
    """Rótulos de vista en todas las fuentes de texto de la página."""
    salida = []
    for fuente in fuentes:
        norm = normalizar(fuente.texto)
        for linea in re.finditer(r"[^\r\n]+", norm):
            for tipo, confianza, m, inicio, fin in _segmentos(linea.group(), linea.start()):
                fin = _recortar(fuente, inicio, fin, linea.start() + m.end())
                texto = fuente.texto[inicio:fin].strip()
                caja = fuente.caja_de(inicio, fin)
                if not caja or not texto:
                    continue
                resto = norm[linea.start() + m.end():fin]
                codigo = None
                for c in CODIGO.finditer(resto):
                    if c[1]:
                        codigo = f"{c[1].upper()} {int(c[2])}"
                    elif c[3] not in NO_SON_CODIGO:
                        codigo = f"{c[3].upper()}{int(c[4])}"
                    if codigo:
                        break
                referencia = None
                if tipo == "seccion" and m.lastindex and m[1]:
                    referencia = f"{m[1].upper()}-{m[2].upper()}"
                elif tipo == "detalle":
                    r = REFERENCIA_DETALLE.search(norm, inicio, fin)
                    referencia = r[1].upper() if r else None
                escala = ESCALA.search(norm, inicio, fin)
                salida.append({
                    "tipo": tipo, "confianza": min(confianza, fuente.confianza_de(inicio, fin)), "rotulo": texto,
                    "codigo": codigo, "referencia": referencia, "escala": int(escala[1]) if escala else None,
                    "caja_pt": caja, "caja_vis": _visible(t, caja),
                    "tipo_fuente": "OCR" if fuente.origen == DE_OCR else "EXPLICIT"})
    return salida


def _distancia_rotulo(r, d):
    """Distancia de un rótulo a un dibujo, o None si no está debajo, encima ni adentro de él."""
    x0, y0, x1, y1 = d
    rc = r["caja_vis"]
    centro = (rc[0] + rc[2]) / 2
    margen = 0.1 * (x1 - x0)
    if not (x0 - margen <= centro <= x1 + margen):
        return None
    if rc[1] >= y1:            # debajo (lo habitual)
        distancia = rc[1] - y1
    elif rc[3] <= y0:          # encima: se prefiere el de abajo
        distancia = 1.5 * (y0 - rc[3])
    else:                      # adentro o a la misma altura
        distancia = 0.0
    return distancia if distancia <= DISTANCIA_ROTULO else None


def _contiene(caja, punto_caja, margen):
    cx, cy = (punto_caja[0] + punto_caja[2]) / 2, (punto_caja[1] + punto_caja[3]) / 2
    return caja[0] - margen <= cx <= caja[2] + margen and caja[1] - margen <= cy <= caja[3] + margen


def _ejes(cotas_vista, t):
    """La cota mayor en horizontal ("h") y en vertical ("v") de la hoja como se ve."""
    mayores = {}
    for c in cotas_vista:
        if c.get("valor_mm") is None or c.get("subtipo") != "cota":
            continue
        v = _visible(t, c["caja_pt"])
        eje = "h" if (v[2] - v[0]) >= (v[3] - v[1]) else "v"  # el texto de una cota sigue a su línea
        if eje not in mayores or c["valor_mm"] > mayores[eje]["mm"]:
            mayores[eje] = {"mm": c["valor_mm"], "texto": c["texto"]}
    return mayores


def dimensiones_de(tipo, ejes):
    """Qué es cada eje según el tipo de vista: {"ancho"|"alto"|"prof": {"mm", "texto"}}."""
    nombres = EJES.get(tipo)
    if not nombres:
        return {}
    return {nombres[0 if e == "h" else 1]: d for e, d in ejes.items()}


def detectar(t, cajas_trazos, fuentes, cotas=(), escalas=(), regiones_imagen=()):
    """Vistas de la página.

    t: Transformacion; cajas_trazos: cajas en la página de los trazos (trazos()); fuentes: textos de la
    página (TextoConCajas digital y de OCR); cotas y escalas: las de analizar_pagina(), con caja_pt;
    regiones_imagen: cajas de las imágenes de la hoja (de clasificar.metricas).
    Devuelve (vistas, avisos). Cada vista trae 'cotas': los índices de sus cotas en la lista recibida."""
    ancho, alto = t.tamano_visible
    visibles = [_visible(t, c) for c in cajas_trazos]
    visibles = [c for c in visibles if c[2] - c[0] < LARGO_MARCO * ancho and c[3] - c[1] < LARGO_MARCO * alto]
    dibujos = [caja for caja, _ in agrupar(visibles)]
    hallados = rotulos(fuentes, t)

    # cada rótulo va al dibujo más cercano; primero a dibujos todavía sin rótulo
    pares = sorted((dist, i, j) for i, r in enumerate(hallados) for j, d in enumerate(dibujos)
                   if (dist := _distancia_rotulo(r, d)) is not None)
    asignado, rotulados = {}, {}
    for compartir in (False, True):
        for dist, i, j in pares:
            if i in asignado or (j in rotulados and not compartir):
                continue
            asignado[i] = j
            rotulados.setdefault(j, []).append(i)

    vistas, avisos, sueltos = [], [], []
    for i, r in enumerate(hallados):
        j = asignado.get(i)
        compartido = j is not None and len(rotulados[j]) > 1
        if j is None and not regiones_imagen:
            sueltos.append(r["rotulo"])
            continue
        if j is None:
            limites, confianza, dibujo, caja = "rotulo", min(r["confianza"], 40), None, r["caja_vis"]
        else:
            limites, dibujo = "dibujo", dibujos[j]
            confianza = min(r["confianza"], 50 if compartido else 90)
            caja = _union(dibujo, r["caja_vis"])
        vistas.append({**{k: r[k] for k in ("tipo", "rotulo", "codigo", "referencia", "tipo_fuente")},
                       "escala_rotulo": r["escala"], "confianza": confianza, "limites": limites,
                       "caja_vis": caja, "caja_dibujo": dibujo, "compartida": compartido})
    for j, d in enumerate(dibujos):
        if j not in rotulados:
            vistas.append({"tipo": "desconocida", "rotulo": "", "codigo": None, "referencia": None, "tipo_fuente": "",
                           "escala_rotulo": None, "confianza": 30, "limites": "dibujo", "caja_vis": d,
                           "caja_dibujo": d, "compartida": False})

    # cotas: a la vista cuyo dibujo las contiene (la más chica si hay varias)
    con_dibujo = [v for v in vistas if v["caja_dibujo"]]
    for v in vistas:
        v["cotas"] = []
    for n, c in enumerate(cotas):
        if not c.get("caja_pt"):
            continue
        cv = _visible(t, c["caja_pt"])
        candidatas = [v for v in con_dibujo if _contiene(v["caja_dibujo"], cv, MARGEN_COTAS)]
        if candidatas:
            min(candidatas, key=lambda v: _area(v["caja_dibujo"]))["cotas"].append(n)

    # un dibujo sin rótulo, sin cotas y chico no es una vista (una leyenda, un logo, el rótulo de la hoja)
    vistas = [v for v in vistas if v["tipo"] != "desconocida" or v["cotas"]
              or _area(v["caja_dibujo"]) >= AREA_MINIMA * ancho * alto]

    # la escala de la hoja es la que no está en un rótulo de vista ni adentro de un dibujo (el rótulo
    # general de la lámina); si hay más de una distinta, ninguna vale para toda la hoja
    ocupadas = [r["caja_vis"] for r in hallados] + [v["caja_dibujo"] for v in vistas if v["caja_dibujo"]]
    denominadores_hoja = {e["denominador"] for e in escalas if e.get("caja_pt")
                          and not any(_contiene(c, _visible(t, e["caja_pt"]), 0) for c in ocupadas)}
    for v in vistas:
        if v["escala_rotulo"]:
            v["escala"] = {"denominador": v["escala_rotulo"], "origen": "rotulo"}
        else:
            propias = {e["denominador"] for e in escalas if e.get("caja_pt") and v["caja_dibujo"]
                       and _contiene(v["caja_dibujo"], _visible(t, e["caja_pt"]), MARGEN_COTAS)}
            if len(propias) == 1:
                v["escala"] = {"denominador": propias.pop(), "origen": "vista"}
            elif len(denominadores_hoja) == 1:
                v["escala"] = {"denominador": next(iter(denominadores_hoja)), "origen": "hoja"}
            else:
                v["escala"] = None
        del v["escala_rotulo"]
        v["ejes"] = _ejes([cotas[n] for n in v["cotas"]], t)
        v["dimensiones"] = dimensiones_de(v["tipo"], v["ejes"])
        v["caja_pt"] = t.caja_px_a_pt(v["caja_vis"])
        v["caja"] = t.caja_pt_a_porcentaje(v["caja_pt"])
        v["tamano_hoja"] = [ancho, alto]

    compartidos = {}
    for v in vistas:
        if v["compartida"]:
            compartidos.setdefault(v["caja_dibujo"], []).append(v["rotulo"])
    for nombres in compartidos.values():
        avisos.append({"tipo": "vistas_superpuestas", "nivel": "WARNING",
                       "texto": "Los rótulos " + ", ".join(f"«{n}»" for n in nombres) + " quedan sobre un mismo "
                                "dibujo: no se pudo separar cada vista; revisá sus límites."})
    sin_limites = [v["rotulo"] for v in vistas if v["limites"] == "rotulo"]
    if sin_limites:
        avisos.append({"tipo": "vista_sin_limites", "nivel": "INFO",
                       "texto": "No se encontró el dibujo de " + ", ".join(f"«{n}»" for n in sin_limites)
                                + ": la vista queda registrada solo por su rótulo."})
    if sueltos:
        avisos.append({"tipo": "rotulo_sin_dibujo", "nivel": "INFO",
                       "texto": "Se leyó " + ", ".join(f"«{n}»" for n in sueltos) + " pero no hay un dibujo cerca: "
                                "no se registró como vista."})
    vistas.sort(key=lambda v: (round(v["caja_vis"][1] / 20), v["caja_vis"][0]))
    return vistas, avisos
