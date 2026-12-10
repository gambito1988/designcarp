"""Convierte lo que devuelven detector.py, planos.cotas() y geometria.leer() en una lista
plana de observaciones normalizadas, todas con la misma forma:

    {"tipo", "valor", "pagina", "bounding_box", "metodo", "confianza", "evidencia"}

bounding_box es None o [x, y, w, h] en % de página (igual que ya devuelven cotas()/marcas).
confianza es un entero 0-100. evidencia.clase es "leída" (medido en el plano), "inferida"
(palabra clave encontrada con detector.seguro=True, sin medir) o "suposición" (habitual en
ese ambiente, detector.seguro=False) — ver evidencia.detalle para la razón puntual.

Funciones puras: no tocan la base de datos ni el sistema de archivos.
"""
CONFIANZA_ALTA = 90  # medido, o palabra clave inequívoca (detector.seguro=True)
CONFIANZA_BAJA = 30  # suposición de lo habitual en el ambiente (detector.seguro=False)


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
                        "evidencia": {"clase": "leída", "detalle": "cuerpo reconocido por doble línea (vectorial)"}})
    if lectura.get("profundidad"):
        salida.append({"tipo": "dimension", "valor": {"mm": lectura["profundidad"], "nombre": "profundidad"},
                        "pagina": pagina_n, "bounding_box": None, "metodo": "geometria",
                        "confianza": CONFIANZA_ALTA,
                        "evidencia": {"clase": "leída", "detalle": "cota de profundidad en la vista de planta"}})
    return salida


def normalizar_pagina(resultado_detector, cotas_lista, lectura_geom, pagina_n):
    """Junta las tres fuentes de una misma página en una sola lista de observaciones."""
    return (de_detector(resultado_detector, pagina_n) + de_cotas(cotas_lista, pagina_n)
            + de_geometria(lectura_geom, pagina_n))
