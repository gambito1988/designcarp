"""Identidad de un mueble: ¿el candidato que trae un documento es un mueble que ya está en el proyecto?
(§8.1 estados y §8.2 algoritmo). Funciones puras: reciben diccionarios y devuelven diccionarios.

Atributos de un candidato:
    codigo, dimensiones {"ancho"|"alto"|"prof": mm}, ambiente (categoría que lee el detector: "dormitorio"),
    ubicacion (lugar escrito en la hoja: "DORMITORIO 2"), tipo_mueble (pista del texto), tipos_vista,
    cadena (cadena de versiones del documento), documento_id.
Atributos de un mueble existente: los mismos, pero codigos, tipos_vista, cadenas y documentos son
conjuntos, y cada dimensión es una lista de valores {"mm", "documento_id"} (puede tener varias vistas).

Puntaje (0-100, configurable, cada término queda escrito como evidencia a favor o en contra):
- mismo código +50; código distinto -60.
- misma ubicación escrita +20; ubicación distinta -50: dos muebles iguales en lugares distintos son
  dos instancias (§8.2 paso 16).
- mismo ambiente +15; ambiente distinto -50. Es una categoría ("dormitorio"): no distingue dos dormitorios.
- mismo tipo de mueble según el texto +10: una pista, nunca alcanza sola (§7).
- cada dimensión igual (±10 mm) +15; distinta (más de 50 mm) -30, y queda como diferencia.
- versión del mismo plano (o el mismo documento) +20.

Estado (en este orden; en caso de duda, se pregunta):
1. CONFLICT: las vistas del propio candidato se contradicen, o el candidato coincide en identidad con
   más de un mueble, o contradice una cota del MISMO documento (no puede ser un cambio de diseño).
2. UNRESOLVED: no hay con qué identificarlo (ni código, ni medidas, ni tipo de mueble).
3. Identidad fuerte (mismo código y sin ubicación ni ambiente distintos) con un mueble:
   MODIFIED si alguna dimensión cambió; MATCHED_EXISTING si viene de una versión del mismo plano o aporta
   vistas que el mueble no tenía; si no, POSSIBLE_DUPLICATE (la misma vista ya está en otro archivo).
4. Sin identidad fuerte: puntaje >= UMBRAL_ALTO sin evidencias en contra, como en 3 (sin MODIFIED);
   puntaje >= UMBRAL_BAJO: POSSIBLE_DUPLICATE; menos: NEW.
"""
import re

from muebleia.pdf.cotas import normalizar

ESTADOS = ("NEW", "MATCHED_EXISTING", "POSSIBLE_DUPLICATE", "MODIFIED", "CONFLICT", "UNRESOLVED")
PESOS = {"codigo_igual": 50, "codigo_distinto": -60, "ubicacion_igual": 20, "ubicacion_distinta": -50,
         "ambiente_igual": 15, "ambiente_distinto": -50, "tipo_igual": 10, "dimension_igual": 15,
         "dimension_distinta": -30, "misma_cadena": 20, "umbral_alto": 70, "umbral_bajo": 40}
TOLERANCIA_IGUAL, TOLERANCIA_DISTINTA = 10, 50  # mm
NOMBRES = {"ancho": "ancho", "alto": "alto", "prof": "profundidad"}

UBICACION = re.compile(
    r"\b(dormitorio|dorm|habitacion|hab|cocina|bano|toilette|living|comedor|estudio|lavadero|vestidor|"
    r"escritorio|quincho|galeria|garage|deposito)\b\.?[ \t]*(?:n[o°º]\.?[ \t]*)?"
    r"(\d{1,2}|principal|ppal|secundario|de servicio|suite)\b")
ABREVIATURAS = {"dorm": "dormitorio", "hab": "habitacion", "ppal": "principal"}


def ubicaciones(texto):
    """Lugares escritos en una hoja ("DORMITORIO 2", "Dorm. ppal"), normalizados: {"DORMITORIO 2", ...}."""
    salida = set()
    for m in UBICACION.finditer(normalizar(texto or "")):
        lugar = ABREVIATURAS.get(m[1], m[1])
        numero = ABREVIATURAS.get(m[2], m[2])
        salida.add(f"{lugar} {numero}".upper())
    return salida


def _igual(a, b):
    return a is not None and b is not None and a.strip().lower() == b.strip().lower()


def puntuar(c, m, pesos=PESOS):
    """Compara un candidato c con un mueble m. Devuelve puntaje, evidencias, diferencias y señales."""
    puntaje, a_favor, en_contra, cambios = 0, [], [], []
    senales = {"codigo_igual": False, "lugar_distinto": False, "contradice_mismo_documento": False}
    if c.get("codigo") and m.get("codigos"):
        if c["codigo"] in m["codigos"]:
            puntaje += pesos["codigo_igual"]
            senales["codigo_igual"] = True
            a_favor.append(f"mismo código «{c['codigo']}»")
        else:
            puntaje += pesos["codigo_distinto"]
            en_contra.append(f"código distinto: «{c['codigo']}» y «{', '.join(sorted(m['codigos']))}»")
    if c.get("ubicacion") and m.get("ubicacion"):
        if _igual(c["ubicacion"], m["ubicacion"]):
            puntaje += pesos["ubicacion_igual"]
            a_favor.append(f"misma ubicación ({c['ubicacion']})")
        else:
            puntaje += pesos["ubicacion_distinta"]
            senales["lugar_distinto"] = True
            en_contra.append(f"ubicación distinta: {c['ubicacion']} y {m['ubicacion']} (dos muebles iguales en "
                             "lugares distintos son dos muebles)")
    if c.get("ambiente") and m.get("ambiente"):
        if _igual(c["ambiente"], m["ambiente"]):
            puntaje += pesos["ambiente_igual"]
            a_favor.append(f"mismo ambiente ({c['ambiente']})")
        else:
            puntaje += pesos["ambiente_distinto"]
            senales["lugar_distinto"] = True
            en_contra.append(f"ambiente distinto: {c['ambiente']} y {m['ambiente']}")
    if c.get("tipo_mueble") and _igual(c["tipo_mueble"], m.get("tipo_mueble")):
        puntaje += pesos["tipo_igual"]
        a_favor.append(f"el texto nombra el mismo tipo de mueble ({c['tipo_mueble']}; es solo una pista)")
    for clave, valor in (c.get("dimensiones") or {}).items():
        existentes = (m.get("dimensiones") or {}).get(clave) or []
        if not existentes:
            continue
        nombre = NOMBRES.get(clave, clave)
        if any(abs(valor - e["mm"]) <= TOLERANCIA_IGUAL for e in existentes):
            puntaje += pesos["dimension_igual"]
            a_favor.append(f"{nombre} {valor:g} mm igual")
        elif all(abs(valor - e["mm"]) > TOLERANCIA_DISTINTA for e in existentes):
            antes = existentes[-1]["mm"]
            puntaje += pesos["dimension_distinta"]
            cambios.append({"dimension": clave, "antes": antes, "despues": valor})
            en_contra.append(f"{nombre} distinto: antes {antes:g} mm, ahora {valor:g} mm")
            if any(e.get("documento_id") == c.get("documento_id") for e in existentes):
                senales["contradice_mismo_documento"] = True
    if c.get("cadena") is not None and c["cadena"] in (m.get("cadenas") or ()):
        puntaje += pesos["misma_cadena"]
        a_favor.append("viene del mismo plano o de una versión nueva de él")
    return {"instancia_id": m["id"], "puntaje": max(0, min(100, puntaje)), "a_favor": a_favor,
            "en_contra": en_contra, "cambios": cambios, **senales}


def decidir(c, comparaciones, conflictos=(), mueble_de=None, pesos=PESOS):
    """Estado de §8.1 y motivo, a partir de las comparaciones con cada mueble del proyecto.

    comparaciones: salida de puntuar() para cada mueble. mueble_de: id -> atributos del mueble (para saber
    qué vistas aporta el candidato). Devuelve (estado, motivo, comparación elegida o None)."""
    if conflictos:
        return "CONFLICT", "las vistas de este mueble se contradicen: " + "; ".join(conflictos), None
    if not (c.get("codigo") or c.get("dimensiones") or c.get("tipo_mueble")):
        return "UNRESOLVED", "no hay código, medidas ni tipo de mueble para identificarlo", None
    mueble_de = mueble_de or {}
    ordenadas = sorted(comparaciones, key=lambda r: -r["puntaje"])

    def aporta(r):
        m = mueble_de.get(r["instancia_id"], {})
        nuevas = set(c.get("tipos_vista") or ()) - set(m.get("tipos_vista") or ())
        return bool(nuevas), nuevas

    def unir(r, fuerte):
        misma_cadena = c.get("cadena") is not None and c["cadena"] in (mueble_de.get(r["instancia_id"], {})
                                                                         .get("cadenas") or ())
        if r["contradice_mismo_documento"]:
            return "CONFLICT", "contradice una cota del mismo plano: " + "; ".join(r["en_contra"]), r
        if fuerte and r["cambios"]:
            return "MODIFIED", "es el mismo mueble con cambios: " + "; ".join(
                f"{NOMBRES.get(x['dimension'], x['dimension'])} {x['antes']:g} → {x['despues']:g} mm"
                for x in r["cambios"]), r
        nuevas, cuales = aporta(r)
        if misma_cadena:
            return "MATCHED_EXISTING", "mismo mueble en una versión del mismo plano", r
        if nuevas:
            return "MATCHED_EXISTING", "agrega vistas que el mueble no tenía: " + ", ".join(sorted(cuales)), r
        return "POSSIBLE_DUPLICATE", "las mismas vistas ya están en otro plano: ¿es el mismo mueble o uno igual?", r

    fuertes = [r for r in ordenadas if r["codigo_igual"] and not r["lugar_distinto"]]
    if len(fuertes) > 1:
        return "CONFLICT", "coincide con más de un mueble con el mismo código", fuertes[0]
    if fuertes:
        return unir(fuertes[0], True)
    if not ordenadas:
        return "NEW", "no hay muebles en el proyecto con los que compararlo", None
    mejor = ordenadas[0]
    if mejor["puntaje"] >= pesos["umbral_alto"] and not mejor["en_contra"]:
        altos = [r for r in ordenadas if r["puntaje"] >= pesos["umbral_alto"] and not r["en_contra"]]
        if len(altos) > 1:
            return "CONFLICT", "se parece mucho a más de un mueble", mejor
        return unir(mejor, False)
    if mejor["puntaje"] >= pesos["umbral_bajo"]:
        return "POSSIBLE_DUPLICATE", f"se parece a un mueble existente (puntaje {mejor['puntaje']})", mejor
    return "NEW", "no se parece lo suficiente a ningún mueble del proyecto", None
