"""Intérprete local del asistente: reglas en castellano, deterministas y sin internet (el proveedor por defecto).

Convierte un pedido en acciones del catálogo (acciones.py) usando el contexto del proyecto para resolver nombres
(«el placard», «M1», «la cocina», «módulo 2»). Cuando falta un dato que no se puede deducir sin inventarlo —qué
mueble, qué espesor, qué medida— no propone nada y pregunta.

interpretar(pedido, contexto) -> {"acciones": [{"accion", "parametros"}], "texto": str}. Función pura.
"""
import re
import unicodedata

PALABRAS = {"un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7,
            "ocho": 8, "nueve": 9, "diez": 10, "ningun": 0, "ninguna": 0, "cero": 0}
COMPONENTE = {"estante": "estantes", "barral": "barrales", "division": "divisiones", "bandeja": "bandejas"}
NUMERO = r"\b(\d+(?:[.,]\d+)?|" + "|".join(PALABRAS) + r")\b"
EJEMPLOS = ("analizá todos los planos", "¿qué muebles hay en la cocina?", "compará este PDF con el anterior",
            "agregá dos estantes al M1", "cambiá el espesor a 25 mm", "generá la receta del M1",
            "calculá las placas", "¿por qué no puedo liberar el M1?", "¿cómo está el proyecto?")


def normalizar(texto):
    t = unicodedata.normalize("NFKD", str(texto).lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"[¿?¡!\"'()]", " ", t)).strip()


def _numero(t, metros=False):
    """El número escrito a la argentina: «18,5» y «18.5» son decimales; «1.040» es mil cuarenta (salvo en metros)."""
    t = t.strip()
    if t in PALABRAS:
        return PALABRAS[t]
    if re.fullmatch(r"[1-9]\d{0,2}\.\d{3}", t) and not metros:
        t = t.replace(".", "")
    v = float(t.replace(",", "."))
    return int(v) if v == int(v) else v


def _valor(frase):
    """(texto del número, unidad) del valor pedido: en «de 18 a 25 mm» es el 25. None si no hay ninguno."""
    limpia = re.sub(r"\b(?:[im]\d+|(?:modulo|cuerpo|mueble) \d+)\b", " ", frase)
    numero = r"(\d+(?:[.,]\d+)?)\s*(mm|milimetros|cm|centimetros|metros?|m)?\b"
    m = re.search(r"\b(?:a|en) " + numero, limpia) or re.search(numero, limpia)
    return (m.group(1), m.group(2)) if m else None


def _milimetros(valor):
    texto, unidad = valor
    metros = unidad in ("m", "metro", "metros")
    mm = _numero(texto, metros) * (1000 if metros else 10 if unidad in ("cm", "centimetros") else 1)
    return int(mm) if mm == int(mm) else round(mm, 1)


def _mueble(frase, contexto):
    """(mueble, pregunta): el mueble nombrado en la frase, o el único que hay; si no, una pregunta."""
    muebles = contexto.get("muebles", [])
    palabras = set(re.findall(r"[a-z0-9]+", frase))
    por_codigo = [m for m in muebles if m.get("codigo") and normalizar(m["codigo"]) in palabras]
    if len(por_codigo) == 1:
        return por_codigo[0], None
    m = re.search(r"\bmueble (\d+)\b", frase)
    if m:
        por_id = [x for x in muebles if x["id"] == int(m.group(1))]
        if por_id:
            return por_id[0], None
    # nombró un código que no existe («M9»): no se elige otro mueble en su lugar
    ajeno = re.search(r"\b([im])(\d+)\b", frase)
    if ajeno and not por_codigo and muebles:
        por_id = [x for x in muebles if ajeno.group(1) == "i" and x["id"] == int(ajeno.group(2)) and not x.get("codigo")]
        if por_id:
            return por_id[0], None
        opciones = ", ".join(f"{x.get('codigo') or 'I' + str(x['id'])} {x['nombre']}" for x in muebles)
        return None, f"No hay ningún mueble {ajeno.group(0).upper()} en el proyecto. Los que hay: {opciones}."
    por_nombre = [x for x in muebles if normalizar(x["nombre"]) and normalizar(x["nombre"]) in frase]
    if len(por_nombre) == 1:
        return por_nombre[0], None
    if len(muebles) == 1:
        return muebles[0], None
    if not muebles:
        return None, "Este proyecto todavía no tiene muebles reconocidos: primero analizá los planos."
    opciones = ", ".join(f"{x.get('codigo') or ''} {x['nombre']}".strip() for x in (por_nombre or muebles))
    return None, f"¿De qué mueble? {opciones}."


def _modulo(frase, mueble):
    m = re.search(r"\b(?:modulo|cuerpo) " + NUMERO + r"\b", frase)
    if m:
        return _numero(m.group(1)), None
    if len(mueble.get("modulos", [])) == 1:
        return 1, None
    nombres = ", ".join(f"{x['numero']} ({x['nombre']})" for x in mueble.get("modulos", []))
    return None, f"¿De qué módulo de {mueble.get('codigo') or mueble['nombre']}? {nombres}."


def _documento(frase, contexto):
    documentos = contexto.get("documentos", [])
    m = re.search(r"\b(?:documento|plano|pdf) (\d+)\b", frase)
    if m and any(d["id"] == int(m.group(1)) for d in documentos):
        return int(m.group(1)), None
    nombrados = [d for d in documentos if d.get("nombre") and normalizar(d["nombre"]).rsplit(".", 1)[0] in frase]
    if len(nombrados) == 1:
        return nombrados[0]["id"], None
    if documentos:  # «este PDF», «el último plano»: el último que se subió
        return max(documentos, key=lambda d: d["id"])["id"], None
    return None, "El proyecto no tiene planos cargados."


def _frase(f, contexto):
    """(accion, parametros) o (None, texto)."""
    if re.search(r"\banaliz", f) and re.search(r"\b(planos?|pdfs?|documentos?|todo)\b", f):
        return "analizar_planos", {}
    if re.search(r"\bcompar", f):
        doc, pregunta = _documento(f, contexto)
        return ("comparar_documento", {"documento_id": doc}) if doc else (None, pregunta)
    if re.search(r"\bque muebles\b|\bmuebles (?:de|del|en|hay)\b", f):
        ambientes = contexto.get("ambientes", [])
        nombrados = [a for a in ambientes if normalizar(a["nombre"]) in f]
        if len(nombrados) == 1:
            return "muebles_de_ambiente", {"ambiente_id": nombrados[0]["id"]}
        if not ambientes:
            return None, "El proyecto no tiene ambientes cargados todavía."
        return None, "¿Qué ambiente? " + ", ".join(a["nombre"] for a in ambientes) + "."
    if re.search(r"\bespesor\b", f):
        valor = _valor(f)
        if not valor:
            return None, "¿Qué espesor querés, en milímetros? No lo supongo."
        return "cambiar_espesor", {"espesor_mm": _milimetros(valor)}
    componente = re.search(r"(?:" + NUMERO + r"\s*)?\b(estante|barral|division|bandeja)(?:s|es)?\b", f)
    if componente and re.search(r"\b(agreg|sum|anad|pon|deja|sac|quit|elimin|cambi|que tenga)", f):
        if componente.group(1) is None:
            return None, f"¿Cuántos {COMPONENTE[componente.group(2)]}?"
        operacion = ("sumar" if re.search(r"\b(agreg|sum|anad)|\bmas\b", f) else
                     "restar" if re.search(r"\b(sac|quit|elimin)", f) else "fijar")
        mueble, pregunta = _mueble(f, contexto)
        if not mueble:
            return None, pregunta
        modulo, pregunta = _modulo(f, mueble)
        if not modulo:
            return None, pregunta
        return "cambiar_cantidad", {"instancia_id": mueble["id"], "modulo": modulo,
                                    "componente": COMPONENTE[componente.group(2)], "operacion": operacion,
                                    "cantidad": _numero(componente.group(1))}
    medida = re.search(r"\b(ancho|alto|profundidad|zocalo)\b", f)
    if medida and re.search(r"\b(corregi|cambi|pone|es de|mide|tiene que ser|deja)", f):
        valor = _valor(f[medida.end():])
        if not valor:
            return None, f"¿Cuánto tiene que medir el {medida.group(1)}, en milímetros?"
        mm = _milimetros(valor)
        mueble, pregunta = _mueble(f, contexto)
        if not mueble:
            return None, pregunta
        p = {"instancia_id": mueble["id"], "campo": medida.group(1), "valor_mm": mm}
        if medida.group(1) in ("ancho", "alto"):
            modulo, pregunta = _modulo(f, mueble)
            if not modulo:
                return None, pregunta
            p["modulo"] = modulo
        return "corregir_medida", p
    if re.search(r"\b(gener|recalcul|arm)\w*\b.*\b(receta|despiece)", f):
        mueble, pregunta = _mueble(f, contexto)
        return ("generar_receta", {"instancia_id": mueble["id"]}) if mueble else (None, pregunta)
    if re.search(r"\b(placas?|plan de corte|cortes?)\b", f) and re.search(r"\b(calcul|cuant|optimiz|plan)", f):
        mueble, pregunta = _mueble(f, contexto)
        return ("calcular_placas", {"instancia_id": mueble["id"]}) if mueble else (None, pregunta)
    if re.search(r"\b(explic|por que|bloque|liberar|valid)", f):
        mueble, pregunta = _mueble(f, contexto)
        return ("explicar_receta", {"instancia_id": mueble["id"]}) if mueble else (None, pregunta)
    if re.search(r"\b(resumen|como (?:esta|va|viene)|estado del proyecto|que falta|pendiente)", f):
        return "resumen_proyecto", {}
    return None, None


def interpretar(pedido, contexto):
    acciones, textos = [], []
    for frase in re.split(r"\.(?!\d)|[;\n]+|\s+y (?:despues|luego|tambien)\s+", normalizar(pedido)):
        if not frase.strip():
            continue
        accion, x = _frase(frase, contexto)
        if accion:
            acciones.append({"accion": accion, "parametros": x})
        elif x:
            textos.append(x)
    if not acciones and not textos:
        textos.append("No entendí el pedido. Probá, por ejemplo: " + "; ".join(EJEMPLOS) + ".")
    return {"acciones": acciones, "texto": " ".join(textos)}
