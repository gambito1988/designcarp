"""Estados de una revisión de receta (§9) y qué hace falta para pasar de uno a otro (§16).

En la base los estados van en castellano, como el resto de la aplicación:
borrador = DRAFT, en_revision = NEEDS_REVIEW, validada = VALIDATED, liberada = RELEASED_FOR_PRODUCTION,
reemplazada = SUPERSEDED.

- Validar: solo la revisión vigente (la última) de un mueble, en borrador o en revisión. Pasa a validada si
  no tiene ningún BLOCKER y una persona revisó los campos críticos (las medidas exteriores); si no, queda en
  revisión con la lista de lo que falta.
- Liberar para fabricación: solo una revisión validada y vigente, con aprobación explícita (quién, cuándo,
  qué revisión exacta y notas). Las liberadas anteriores del mismo mueble pasan a reemplazadas.
- Cualquier cambio posterior crea otra revisión: una liberada no vuelve atrás.
"""
ESTADOS = {"borrador": "DRAFT", "en_revision": "NEEDS_REVIEW", "validada": "VALIDATED",
           "liberada": "RELEASED_FOR_PRODUCTION", "reemplazada": "SUPERSEDED"}
NOMBRES = {"borrador": "Borrador", "en_revision": "En revisión", "validada": "Validada",
           "liberada": "Liberada para fabricación", "reemplazada": "Reemplazada"}


def problemas(receta, bloqueos_mueble, campos_revisados, materiales_actuales=None):
    """Lo que impide validar (BLOCKER) o pide atención (WARNING), con la receta y el estado actual del mueble.

    bloqueos_mueble: hallazgos sin resolver (conflictos, cambios de medidas) de incremental.bloqueos_de().
    materiales_actuales: {id: fila} del catálogo, para avisar precios y disponibilidad (no cambian la receta)."""
    salida = [{"nivel": c["nivel"], "texto": c["texto"], "origen": c.get("origen", "")} for c in receta["conflictos"]]
    salida += [{"nivel": "BLOCKER", "texto": b["texto"], "origen": "bandeja de revisión"} for b in bloqueos_mueble]
    # las medidas exteriores se revisan de una vez (tilde) o campo por campo en el editor 2D (Fase 7)
    if not campos_revisados and not all(d.get("revisado") for d in receta["dimensiones"]):
        salida.append({"nivel": "BLOCKER", "origen": "campos críticos",
                       "texto": "Falta que una persona revise las medidas exteriores contra el plano: "
                                + "; ".join(f"{d['modulo']} {d['ancho']:g} × {d['alto']:g} × {d['profundidad']:g} mm"
                                            for d in receta["dimensiones"]) + "."})
    salida += [{"nivel": a["nivel"], "texto": a["texto"], "origen": a.get("origen", "")}
               for a in receta["advertencias"] + receta["preguntas"]]
    vistos = set()
    for m in [x["material"] for x in receta["piezas"]] + [x["cantos"]["material"] for x in receta["piezas"]] + \
            [h["material"] for h in receta["herrajes"]]:
        if not m or m["id"] in vistos:
            continue
        vistos.add(m["id"])
        actual = (materiales_actuales or {}).get(m["id"])
        if actual is None and materiales_actuales is not None:
            salida.append({"nivel": "WARNING", "origen": "catálogo", "texto": f"{m['nombre']} ya no está en el catálogo."})
        elif actual is not None:
            if not actual["precio"]:
                salida.append({"nivel": "WARNING", "origen": "catálogo", "texto": f"{m['nombre']}: sin costo cargado."})
            if not actual.get("disponible", 1):
                salida.append({"nivel": "WARNING", "origen": "catálogo", "texto": f"{m['nombre']}: marcado como no disponible."})
    return salida


def puede_validar(estado, es_vigente):
    if not es_vigente:
        return "Solo se puede validar la revisión vigente (la última) del mueble."
    if estado not in ("borrador", "en_revision"):
        return f"Una receta {NOMBRES[estado].lower()} no se vuelve a validar."
    return ""


def puede_liberar(estado, es_vigente):
    if not es_vigente:
        return "Solo se puede liberar la revisión vigente (la última) del mueble."
    if estado != "validada":
        return "Solo se puede liberar para fabricación una receta validada."
    return ""
