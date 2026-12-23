"""Análisis de una página (Especificación Maestra §6.2).

analizar_pagina(pagina, motor_ocr) hace, para una página pypdfium2:
 1. clasificarla (vectorial / escaneada / mixta / vacía);
 2. extraer el texto digital con la caja de cada carácter;
 4. guardar la transformación entre puntos PDF y píxeles (Transformacion);
 5. si hay zonas de imagen, aplicar OCR SOLO dentro de ellas, descartando las palabras que se
    superponen con texto digital (así no se cuenta dos veces la misma cota);
 6. detectar cotas, escalas y unidades declaradas;
 8. normalizar cada cota a mm conservando el valor y la unidad originales;
10. informar conflictos (dos unidades declaradas) y avisos (página escaneada sin OCR).
 7. (Fase 3) separar y clasificar las vistas de la hoja (muebleia.recognition.vistas): cada cota queda
    con el índice de su vista en "vista" (None si no cae en ninguna).
Los pasos 3 y 9 (geometría de las piezas y consolidación entre vistas) quedan a cargo de geometria.py
y de muebleia.recognition.asociar.

No toca la base de datos: devuelve un diccionario serializable.
"""
from muebleia.ocr import ErrorOCR
from muebleia.pdf import clasificar, cotas
from muebleia.pdf.objetos import recorrer
from muebleia.pdf.texto import DE_OCR, DIGITAL, de_palabras, extraer_digital
from muebleia.pdf.transformacion import Transformacion
from muebleia.recognition import vistas as reconocer_vistas

DPI_OCR = 300
MAXIMO_PIXELES_LADO = 6000
CONFIANZA_OCR_BAJA = 60


def _centro_dentro(caja, regiones):
    cx, cy = (caja[0] + caja[2]) / 2, (caja[1] + caja[3]) / 2
    return any(r[0] <= cx <= r[2] and r[1] <= cy <= r[3] for r in regiones)


def _se_superpone(caja, otras):
    return any(caja[0] < o[2] and o[0] < caja[2] and caja[1] < o[3] and o[1] < caja[3] for o in otras)


def _ocr(pagina, t, motor, m, digital):
    if not m["regiones_imagen"]:
        return None, {"estado": "no_necesario", "motor": ""}
    if not motor.disponible:
        return None, {"estado": "no_disponible", "motor": motor.nombre, "motivo": motor.motivo}
    ancho, alto = t.tamano_visible
    escala = min(DPI_OCR / 72, MAXIMO_PIXELES_LADO / max(ancho, alto, 1))
    mapa = pagina.render(scale=escala)
    try:
        imagen = mapa.to_pil()
    finally:
        mapa.close()
    base = {"motor": motor.nombre, "version": getattr(motor, "version", ""), "dpi": round(escala * 72)}
    try:
        palabras = motor.reconocer(imagen)
    except ErrorOCR as e:
        return None, {**base, "estado": "error", "motivo": str(e)}
    cajas_digitales = [c for c in digital.cajas if c]
    utiles = []
    for p in palabras:
        caja = t.caja_px_a_pt(p["caja_px"], escala)
        if _centro_dentro(caja, m["regiones_imagen"]) and not _se_superpone(caja, cajas_digitales):
            utiles.append({**p, "caja_pt": caja})
    confianzas = [p["confianza"] for p in utiles]
    resumen = {**base, "estado": "aplicado", "palabras": len(utiles), "descartadas": len(palabras) - len(utiles),
               "confianza_media": round(sum(confianzas) / len(confianzas)) if confianzas else None,
               "palabras_confianza_baja": sum(1 for c in confianzas if c < CONFIANZA_OCR_BAJA)}
    return (de_palabras(utiles) if utiles else None), resumen


def analizar_pagina(pagina, motor):
    t = Transformacion.de_pagina(pagina)
    digital = extraer_digital(pagina)
    objetos = recorrer(pagina)
    m = clasificar.metricas(pagina, digital, objetos)
    tipo = clasificar.clasificar(m)
    ocr, estado_ocr = _ocr(pagina, t, motor, m, digital)
    fuentes = [digital] + ([ocr] if ocr else [])

    avisos = []
    declaradas = cotas.unidades_declaradas(fuentes)
    unidad = None
    if len(declaradas) == 1:
        unidad = next(iter(declaradas))
    elif len(declaradas) > 1:
        avisos.append({"tipo": "conflicto_unidades", "nivel": "BLOCKER",
                       "texto": "La hoja declara más de una unidad (" + ", ".join(sorted(declaradas)) + "): "
                                "no se aplica ninguna a los números sin unidad."})
    if estado_ocr["estado"] == "no_disponible" and tipo in ("escaneada", "mixta"):
        avisos.append({"tipo": "sin_ocr", "nivel": "WARNING",
                       "texto": "Página con imágenes y sin OCR: lo que esté escrito en ellas no se leyó. "
                                + estado_ocr.get("motivo", "")})
    if estado_ocr["estado"] == "error":
        avisos.append({"tipo": "error_ocr", "nivel": "WARNING", "texto": estado_ocr["motivo"]})
    if estado_ocr.get("palabras_confianza_baja"):
        avisos.append({"tipo": "ocr_confianza_baja", "nivel": "WARNING",
                       "texto": f"{estado_ocr['palabras_confianza_baja']} palabras leídas por OCR con confianza "
                                f"menor a {CONFIANZA_OCR_BAJA}: revisarlas."})

    def con_porcentaje(d):
        return {**d, "caja": t.caja_pt_a_porcentaje(d["caja_pt"]) if d.get("caja_pt") else None}

    halladas, escalas = [], []
    for fuente in fuentes:
        origen = "OCR" if fuente.origen == DE_OCR else "EXPLICIT"
        halladas += [con_porcentaje({**c, "tipo_fuente": origen}) for c in cotas.detectar(fuente, unidad)]
        escalas += [con_porcentaje({**e, "tipo_fuente": origen}) for e in cotas.escalas(fuente)]
    unidades = [con_porcentaje({"unidad": u, "texto": f.texto[a:b], "caja_pt": f.caja_de(a, b),
                                "tipo_fuente": "OCR" if f.origen == DE_OCR else "EXPLICIT"})
                for u, lugares in declaradas.items() for f, a, b in lugares]
    if len({e["denominador"] for e in escalas}) > 1:
        avisos.append({"tipo": "varias_escalas", "nivel": "INFO",
                       "texto": "La hoja tiene varias escalas (" + ", ".join(f"1:{d}" for d in
                                sorted({e['denominador'] for e in escalas})) + "): cada vista puede tener la suya."})
    vistas, avisos_vistas = reconocer_vistas.detectar(t, reconocer_vistas.trazos(objetos), fuentes, halladas, escalas,
                                                    m["regiones_imagen"])
    avisos += avisos_vistas
    for c in halladas:
        c["vista"] = None
    for n, v in enumerate(vistas):
        for i in v["cotas"]:
            halladas[i]["vista"] = n
    return {
        "tipo_contenido": tipo,
        "metricas": m,
        "transformacion": t.a_dict(),
        "tamano_pt": list(t.tamano_visible),
        "texto_ocr": ocr.texto if ocr else "",
        "ocr": estado_ocr,
        "cotas": halladas,
        "escalas": escalas,
        "unidades_declaradas": unidades,
        "unidad_aplicada": unidad,
        "avisos": avisos,
        "vistas": vistas,
        "origen_texto": [DIGITAL] + ([DE_OCR] if ocr else []),
    }
