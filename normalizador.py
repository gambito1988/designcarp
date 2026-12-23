"""Convierte lo que devuelven detector.py, planos.cotas() y geometria.leer() en una lista
plana de observaciones normalizadas, todas con la misma forma:

    {"tipo", "valor", "pagina", "bounding_box", "metodo", "confianza", "evidencia"}

bounding_box es None o [x, y, w, h] en % de página (igual que ya devuelven cotas()/marcas).
confianza es un entero 0-100. evidencia.clase es "leída" (medido en el plano), "inferida"
(palabra clave encontrada con detector.seguro=True, sin medir) o "suposición" (habitual en
ese ambiente, detector.seguro=False) — ver evidencia.detalle para la razón puntual.

Desde la Fase 2 una observación puede traer además "bbox_pdf" (caja en puntos PDF) y "medidas":
lista de medidas con procedencia (muebleia.domain.medida.nueva), que se guardan en la tabla 'medidas'.
Desde la Fase 3 una cota trae "vista": el índice de su vista en analisis["vistas"] (o None).

Funciones puras: no tocan la base de datos ni el sistema de archivos.
"""
from muebleia.domain import medida as M

CONFIANZA_ALTA = 90  # medido, o palabra clave inequívoca (detector.seguro=True)
CONFIANZA_BAJA = 30  # suposición de lo habitual en el ambiente (detector.seguro=False)
CONFIANZA_DIBUJO = 80  # medida tomada del dibujo vectorial: depende de la escala calculada con cotas


def de_detector(resultado, pagina_n):
    """resultado: salida de detector.analizar(texto_de_la_pagina)."""
    salida = []
    if resultado.get("ambiente") and not resultado.get("general"):
        salida.append({"tipo": "ambiente", "valor": resultado["ambiente"], "pagina": pagina_n,
                        "bounding_box": None, "metodo": "texto_detector", "confianza": CONFIANZA_ALTA,
                        "evidencia": {"clase": "inferida",
                                      "detalle": f"título o palabras clave del plano: «{resultado.get('titulo') or resultado['ambiente']}»"}})
    for m in resultado.get("muebles", []):
        seguro = bool(m.get("seguro"))
        salida.append({"tipo": "mueble_detectado",
                        "valor": {"tipo": m["tipo"], "recetas": m["recetas"]}, "pagina": pagina_n,
                        "bounding_box": None, "metodo": "texto_detector",
                        "confianza": CONFIANZA_ALTA if seguro else CONFIANZA_BAJA,
                        "evidencia": {"clase": "inferida" if seguro else "suposición", "detalle": m["motivo"]}})
    return salida


def de_cotas(cotas_lista, pagina_n):
    """cotas_lista: salida de planos.cotas(pagina) — cotas escritas en el plano, ya en mm."""
    salida = []
    for c in cotas_lista:
        salida.append({"tipo": "dimension", "valor": {"mm": c["mm"], "texto_original": c["texto"]},
                        "pagina": pagina_n, "bounding_box": [c["x"], c["y"], c["w"], c["h"]],
                        "metodo": "texto_pdf", "confianza": CONFIANZA_ALTA,
                        "evidencia": {"clase": "leída", "detalle": f"cota escrita «{c['texto']}» en el plano"}})
    return salida


def de_geometria(lectura, pagina_n):
    """lectura: salida de geometria.leer() — None si esa página no tiene vista interior reconocible."""
    if not lectura:
        return []
    salida = []
    marcas_cuerpo = {m["texto"]: m for m in lectura.get("marcas", []) if m["tipo"] == "cuerpo"}
    for m in lectura.get("modulos", []):
        marca = marcas_cuerpo.get(m["nombre"])
        caja = [marca["x"], marca["y"], marca["w"], marca["h"]] if marca else None
        valor = {k: m[k] for k in ("nombre", "ancho", "alto", "interior", "espesor", "estantes", "barrales",
                                   "divisiones", "bandejas") if k in m}
        valor["cajones"] = len(m.get("cajones", []))
        valor["puertas"] = len(m.get("puertas", []))
        salida.append({"tipo": "cuerpo_geometria", "valor": valor, "pagina": pagina_n, "bounding_box": caja,
                        "metodo": "geometria", "confianza": CONFIANZA_ALTA,
                        "evidencia": {"clase": "leída", "detalle": "cuerpo reconocido por doble línea (vectorial)"},
                        "medidas": [M.nueva(n, float(m[n]), m[n], "mm", M.UNIDAD_DIBUJO, M.VECTOR_DERIVED,
                                            CONFIANZA_DIBUJO) for n in ("ancho", "alto") if m.get(n)]})
    if lectura.get("profundidad"):
        salida.append({"tipo": "dimension", "valor": {"mm": lectura["profundidad"], "nombre": "profundidad"},
                        "pagina": pagina_n, "bounding_box": None, "metodo": "geometria",
                        "confianza": CONFIANZA_ALTA,
                        "evidencia": {"clase": "leída", "detalle": "cota de profundidad en la vista de planta"},
                        "medidas": [M.nueva("profundidad", float(lectura["profundidad"]), lectura["profundidad"], "mm",
                                            M.UNIDAD_DIBUJO, M.VECTOR_DERIVED, CONFIANZA_DIBUJO)]})
    return salida


def normalizar_pagina(resultado_detector, cotas_lista, lectura_geom, pagina_n):
    """Junta las tres fuentes de una misma página en una sola lista de observaciones."""
    return (de_detector(resultado_detector, pagina_n) + de_cotas(cotas_lista, pagina_n)
            + de_geometria(lectura_geom, pagina_n))


def de_analisis(analisis, pagina_n):
    """analisis: salida de muebleia.pdf.pagina.analizar_pagina(). Cotas (texto digital u OCR),
    escalas, unidades declaradas y avisos de la lectura."""
    salida = []

    def metodo(d):
        return "ocr" if d["tipo_fuente"] == M.OCR else "texto_pdf"

    def caja_pdf(d):
        return [round(v, 2) for v in d["caja_pt"]] if d.get("caja_pt") else None

    for c in analisis["cotas"]:
        ambigua = c["subtipo"] == "ambigua"
        unidad_txt = {M.UNIDAD_EXPLICITA: "unidad escrita", M.UNIDAD_CONVENCION: "sin unidad: metros por convención",
                      M.UNIDAD_ROTULO: "unidad declarada en la hoja"}[c["unidad_origen"]]
        detalle = (f"«{c['texto']}»: no se sabe si está en metros o en la unidad declarada en la hoja"
                   if ambigua else f"cota «{c['texto']}» ({unidad_txt})" + (" leída por OCR" if metodo(c) == "ocr" else ""))
        salida.append({"tipo": "dimension", "pagina": pagina_n, "bounding_box": c["caja"], "bbox_pdf": caja_pdf(c),
                       "vista": c.get("vista"),
                       "valor": {"mm": c["valor_mm"], "texto_original": c["texto"], "valor_original": c["valor_original"],
                                 "unidad": c["unidad"], "unidad_origen": c["unidad_origen"], "subtipo": c["subtipo"]},
                       "metodo": metodo(c), "confianza": c["confianza"],
                       "evidencia": {"clase": "ambigua" if ambigua else "leída", "detalle": detalle},
                       "medidas": [M.nueva(c["subtipo"], c["valor_mm"], c["valor_original"], c["unidad"],
                                           c["unidad_origen"], c["tipo_fuente"], c["confianza"])]})
    for e in analisis["escalas"]:
        salida.append({"tipo": "escala", "pagina": pagina_n, "bounding_box": e["caja"], "bbox_pdf": caja_pdf(e),
                       "valor": {"denominador": e["denominador"], "texto_original": e["texto"]},
                       "metodo": metodo(e), "confianza": e["confianza"],
                       "evidencia": {"clase": "leída", "detalle": f"escala «{e['texto']}» (se registra; no se usa para medir)"}})
    for u in analisis["unidades_declaradas"]:
        salida.append({"tipo": "unidad_declarada", "pagina": pagina_n, "bounding_box": u["caja"], "bbox_pdf": caja_pdf(u),
                       "valor": {"unidad": u["unidad"], "texto_original": u["texto"]},
                       "metodo": metodo(u), "confianza": CONFIANZA_ALTA,
                       "evidencia": {"clase": "leída", "detalle": f"la hoja dice «{u['texto']}»"}})
    for a in analisis["avisos"]:
        salida.append({"tipo": "aviso", "pagina": pagina_n, "bounding_box": None, "valor": a,
                       "metodo": "lectura_pdf", "confianza": 100,
                       "evidencia": {"clase": "aviso", "detalle": a["texto"]}})
    return salida


def normalizar_analisis(resultado_detector, analisis, lectura_geom, pagina_n):
    """Fase 2: como normalizar_pagina(), pero las cotas salen de la lectura completa de la página
    (texto digital + OCR, con unidad) en vez de planos.cotas() (solo metros con dos decimales)."""
    return (de_detector(resultado_detector, pagina_n) + de_analisis(analisis, pagina_n)
            + de_geometria(lectura_geom, pagina_n))
