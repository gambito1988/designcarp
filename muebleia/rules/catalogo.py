"""Catálogo de herrajes con ficha técnica (§10) y los mecanizados que salen de ella (§11).

Un modelo de herraje guarda lo que dice la ficha del fabricante. Ningún dato se completa solo: si la ficha
no trae un parámetro, la regla correspondiente sigue con el valor del taller (sin confirmar) y no se
genera el mecanizado.

Parámetros reconocidos (todos opcionales, en mm salvo que se indique):
- bisagra: tabla ([[tope, cantidad], ..., [None, cantidad]]), luz, junta, cazoleta_diametro,
  cazoleta_profundidad, distancia_borde (del canto de la puerta al borde de la cazoleta), distancia_extremos
  (del extremo de la puerta al centro de la primera cazoleta), reparto ("equidistante"), alto_max_puerta,
  peso_max_kg (kg).
- corredera: holgura (total, los dos lados), largos (lista), margen_fondo, carga_kg (kg).
"""
from . import reglas

TIPOS = ("bisagra", "corredera", "otro")
NUMEROS = {
    "bisagra": ("luz", "junta", "cazoleta_diametro", "cazoleta_profundidad", "distancia_borde", "distancia_extremos",
                "alto_max_puerta", "peso_max_kg"),
    "corredera": ("holgura", "margen_fondo", "carga_kg"),
    "otro": (),
}
NOMBRES = {"luz": "luz entre frentes", "junta": "junta con el cuerpo", "cazoleta_diametro": "diámetro de cazoleta",
           "cazoleta_profundidad": "profundidad de cazoleta", "distancia_borde": "distancia al canto",
           "distancia_extremos": "distancia a los extremos", "alto_max_puerta": "alto máximo de puerta",
           "peso_max_kg": "peso máximo (kg)", "holgura": "holgura total", "margen_fondo": "margen al fondo",
           "carga_kg": "carga (kg)", "tabla": "bisagras por alto", "largos": "largos", "reparto": "reparto"}


def validar_parametros(tipo, parametros):
    """Los parámetros de la ficha, limpios (sin vacíos), o ValueError con un mensaje legible."""
    if tipo not in TIPOS:
        raise ValueError("El tipo de herraje tiene que ser bisagra, corredera u otro.")
    limpio = {}
    for clave, valor in (parametros or {}).items():
        if valor in (None, "", []):
            continue
        if clave in NUMEROS[tipo]:
            try:
                n = float(str(valor).replace(",", "."))
            except ValueError:
                raise ValueError(f"{NOMBRES[clave]}: tiene que ser un número.")
            if n < 0 or n > 5000:
                raise ValueError(f"{NOMBRES[clave]}: fuera de rango.")
            limpio[clave] = int(n) if n == int(n) else n
        elif tipo == "bisagra" and clave == "tabla":
            limpio[clave] = reglas.validar_tabla(valor, "Bisagras por alto")
        elif tipo == "bisagra" and clave == "reparto":
            if valor != "equidistante":
                raise ValueError("Reparto de bisagras: la única opción es 'equidistante'.")
            limpio[clave] = valor
        elif tipo == "corredera" and clave == "largos":
            limpio[clave] = reglas.validar_largos(valor, "Largos de corredera")
        else:
            raise ValueError(f"La ficha de {tipo} no tiene el dato '{clave}'.")
    return limpio


def fuera_de_rango(modelo, puertas):
    """Puertas que superan el alto máximo de la ficha de la bisagra: textos de BLOCKER."""
    tope = (modelo or {}).get("parametros", {}).get("alto_max_puerta")
    if not tope:
        return []
    return [f"La puerta de {p['alto']:g} mm supera el alto máximo de la bisagra {modelo['fabricante']} "
            f"{modelo['modelo']} ({tope:g} mm según su ficha)." for p in puertas if p["alto"] > tope]


def perforaciones_bisagra(modelo, alto_puerta, cantidad):
    """Cazoletas de una puerta según la ficha: (lista de mecanizados, motivo si no se pueden generar).

    Coordenadas en mm sobre la cara interior de la puerta: x desde el canto de las bisagras (de qué lado van
    las bisagras se define en el editor; acá queda como referencia), y desde el canto inferior."""
    p = (modelo or {}).get("parametros") or {}
    faltan = [NOMBRES[k] for k in ("cazoleta_diametro", "cazoleta_profundidad", "distancia_borde",
                                    "distancia_extremos") if k not in p]
    if faltan:
        return [], "la ficha de la bisagra no define " + ", ".join(faltan) + ": no se generan sus perforaciones"
    if cantidad > 2 and p.get("reparto") != "equidistante":
        return [], "la ficha de la bisagra no dice cómo repartir las bisagras intermedias: no se generan"
    d, k, extremo = p["cazoleta_diametro"], p["distancia_borde"], p["distancia_extremos"]
    if 2 * extremo >= alto_puerta:
        return [], f"la puerta de {alto_puerta:g} mm es más baja que lo que pide la ficha entre extremos"
    if cantidad == 1:
        ys = [alto_puerta / 2]
    else:
        paso = (alto_puerta - 2 * extremo) / (cantidad - 1)
        ys = [extremo + i * paso for i in range(cantidad)]
    referencia = f"ficha {modelo['fabricante']} {modelo['modelo']}".strip()
    return [{"tipo": "cazoleta", "diametro": d, "profundidad": p["cazoleta_profundidad"], "cara": "interior",
             "x": round(k + d / 2, 1), "y": round(y, 1), "desde": "canto de las bisagras e inferior",
             "referencia": referencia} for y in ys], ""
