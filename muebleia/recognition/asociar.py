"""Asociación de vistas del mismo mueble (§7): puntaje explicable con evidencias a favor y en contra.

Nunca asocia sola: propone. Una persona confirma, rechaza o corrige (§7, "Permitir que un usuario
confirme, rechace o corrija la asociación"). El nombre de un ambiente o del tipo de mueble no se usa:
es una pista, no una prueba.

Criterios (puntos; el puntaje queda entre 0 y 100):
- mismo código de mueble en los dos rótulos ("M1" y "M1"): +60. Códigos distintos: -60.
- una dimensión que las dos vistas muestran (el ancho en el frente y en la planta, el alto en el frente
  y en el lateral...): igual (±10 mm) +25; distinta (más de 50 mm) -40; parecida (10-50 mm) -10.
- en la misma hoja, alineadas como en una proyección: frente sobre planta con el mismo ancho dibujado,
  frente al lado del lateral con el mismo alto dibujado, frente e interior del mismo tamaño: +30
  (+20 si una de las dos no tiene rótulo).
- dos vistas del mismo tipo (dos frentes): -20, porque suelen ser muebles distintos.
Se propone la asociación si el puntaje llega a UMBRAL.
"""
UMBRAL = 40
CODIGO_IGUAL, CODIGO_DISTINTO = 60, -60
DIMENSION_IGUAL, DIMENSION_DISTINTA, DIMENSION_PARECIDA = 25, -40, -10
TOLERANCIA_IGUAL, TOLERANCIA_DISTINTA = 10, 50  # mm
ALINEADAS, ALINEADAS_SIN_ROTULO = 30, 20
MISMO_TIPO = -20
TOLERANCIA_ALINEACION = 0.02  # fracción de la hoja

EXCLUIDAS = {"planilla"}  # una planilla no es una vista de un mueble
CON_EJES = {"frente", "interior", "planta", "lateral"}
NOMBRES = {"ancho": "ancho", "alto": "alto", "prof": "profundidad"}


def _alineacion(a, b):
    """Texto de la evidencia si las dos vistas están alineadas como en una proyección, o None."""
    if a["pagina"] != b["pagina"] or not a.get("caja_dibujo") or not b.get("caja_dibujo"):
        return None
    ancho, alto = a["tamano_hoja"]
    tx, ty = TOLERANCIA_ALINEACION * ancho, TOLERANCIA_ALINEACION * alto
    (ax0, ay0, ax1, ay1), (bx0, by0, bx1, by1) = a["caja_dibujo"], b["caja_dibujo"]
    mismo_ancho = abs(ax0 - bx0) <= tx and abs(ax1 - bx1) <= tx
    mismo_alto = abs(ay0 - by0) <= ty and abs(ay1 - by1) <= ty
    apiladas = ay1 <= by0 or by1 <= ay0
    lado_a_lado = ax1 <= bx0 or bx1 <= ax0
    tipos = {a["tipo"], b["tipo"]}
    frontal = tipos & {"frente", "interior"}
    if tipos == {"frente", "interior"}:
        if abs((ax1 - ax0) - (bx1 - bx0)) <= tx and abs((ay1 - ay0) - (by1 - by0)) <= ty:
            return "frente e interior dibujados del mismo tamaño"
        return None
    if (frontal and "planta" in tipos or "desconocida" in tipos) and mismo_ancho and apiladas:
        return "una sobre la otra con el mismo ancho dibujado (proyección)"
    if (frontal and "lateral" in tipos or "desconocida" in tipos) and mismo_alto and lado_a_lado:
        return "una al lado de la otra con el mismo alto dibujado (proyección)"
    return None


def evaluar(a, b):
    """a, b: vistas con tipo, codigo, dimensiones, pagina, caja_dibujo (en la hoja visible) y tamano_hoja.
    Devuelve {"puntaje", "a_favor", "en_contra"} o None si alguna no es una vista de mueble."""
    if a["tipo"] in EXCLUIDAS or b["tipo"] in EXCLUIDAS:
        return None
    puntaje, a_favor, en_contra = 0, [], []
    if a.get("codigo") and b.get("codigo"):
        if a["codigo"] == b["codigo"]:
            puntaje += CODIGO_IGUAL
            a_favor.append(f"mismo código de mueble «{a['codigo']}»")
        else:
            puntaje += CODIGO_DISTINTO
            en_contra.append(f"códigos distintos: «{a['codigo']}» y «{b['codigo']}»")
    da, db_ = a.get("dimensiones") or {}, b.get("dimensiones") or {}
    for clave in ("ancho", "alto", "prof"):
        if clave in da and clave in db_:
            x, y = da[clave]["mm"], db_[clave]["mm"]
            delta = abs(x - y)
            nombre = NOMBRES[clave]
            if delta <= TOLERANCIA_IGUAL:
                puntaje += DIMENSION_IGUAL
                a_favor.append(f"{nombre} {x:g} mm en las dos («{da[clave]['texto']}» y «{db_[clave]['texto']}»)")
            elif delta > TOLERANCIA_DISTINTA:
                puntaje += DIMENSION_DISTINTA
                en_contra.append(f"{nombre} distinto: {x:g} mm y {y:g} mm")
            else:
                puntaje += DIMENSION_PARECIDA
                en_contra.append(f"{nombre} parecido pero no igual: {x:g} mm y {y:g} mm")
    alineadas = _alineacion(a, b)
    if alineadas:
        sin_rotulo = "desconocida" in (a["tipo"], b["tipo"])
        puntaje += ALINEADAS_SIN_ROTULO if sin_rotulo else ALINEADAS
        a_favor.append(alineadas + (" (una no tiene rótulo)" if sin_rotulo else ""))
    if a["tipo"] == b["tipo"] and a["tipo"] in CON_EJES:
        puntaje += MISMO_TIPO
        en_contra.append(f"las dos son vistas del mismo tipo ({a['tipo']}): suelen ser muebles distintos")
    return {"puntaje": max(0, min(100, puntaje)), "a_favor": a_favor, "en_contra": en_contra}


def grupos(ids, asociaciones):
    """Vistas que quedan juntas por asociaciones pendientes o confirmadas (las rechazadas u obsoletas
    no unen). asociaciones: [(vista_a, vista_b, estado)]. Devuelve listas ordenadas de 2 o más ids."""
    padre = {i: i for i in ids}

    def raiz(i):
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i

    for a, b, estado in asociaciones:
        if estado in ("pendiente", "confirmada") and a in padre and b in padre:
            padre[raiz(a)] = raiz(b)
    juntas = {}
    for i in ids:
        juntas.setdefault(raiz(i), []).append(i)
    return sorted(sorted(g) for g in juntas.values() if len(g) > 1)
