"""Precios de EJEMPLO para Argentina, en pesos, consultados en internet el 04/12/2026.

No son una cotización: mezclan comercios, algunas publicaciones pueden ser viejas y los marcados
como 'Estimado' no tienen fuente. Reemplazalos por los de tus proveedores.
"""
from datetime import date

import biblioteca
from db import db, filas

CONSULTA = "2026-12-04"
VALOR_HORA = 15000_00  # estimado: básico de convenio (aprox. $8.000) más cargas

# clave de biblioteca -> (centavos, origen)
PRECIOS = {
    "caja": (108222_00, "Multiplacas: blanco 18 mm"),
    "frente": (142415_00, "DAC Maderas: color 18 mm"),
    "fondo": (37500_00, "Mercado Libre: fibroplus 260 x 183"),
    "canto": (508_00, "Hiperplaca: PVC 22 x 0,4"),
    "canto2": (2860_00, "Hiperplaca: PVC 22 x 2"),
    "bisagra": (1375_00, "DAC Maderas: cierre suave"),
    "bisagra_ancha": (2447_00, "Mercado Herrajes: Bronzen 165"),
    "corredera": (5283_00, "Multiplacas: telescópica 450"),
    "tirador": (2259_00, "San Francisco: aluminio 160"),
    "soporte": (330_00, "Herrajes San Martín"),
    "pata": (3785_00, "All Sur Herrajes: 100 mm"),
    "colgador": (1728_00, "Herracenter (discontinuado)"),
    "piston": (1200_00, "Herrajes D'Aversa"),
    "barral": (9000_00, "Estimado"),
    "granito": (172000_00, "Piscinas Agui: gris mara"),
    "zocalo_mesada": (20000_00, "Estimado"),
    "postformada": (115000_00, "Roomix: promedio del rango"),
    "bacha": (60000_00, "Roomix: promedio del rango"),
    "calado": (25000_00, "Estimado"),
    "led": (11500_00, "Roomix: promedio del rango"),
    "fuente": (7725_00, "LedShop: 12 V, con IVA"),
    "vidrio": (46145_00, "Mercado Libre: gris fumé 4 mm"),
    "tapizado": (45000_00, "Estimado"),
    "riel": (29782_00, "CAB: riel superior e inferior"),
    "rueda": (5815_00, "Hiperplaca: sin freno"),
    "tornillo": (80_00, "estimado, sin fuente"),
    "tornillo_fondo": (20_00, "estimado, sin fuente"),
}


def cargar():
    """Completa solo los materiales de la biblioteca que no tienen precio, y el valor hora si está en cero."""
    por_nombre = {biblioteca.MATERIALES[k][0]: (k, v) for k, v in PRECIOS.items()}
    puestos = 0
    for m in filas("SELECT * FROM materiales WHERE precio=0"):
        if m["nombre"] not in por_nombre:
            continue
        clave, (precio, origen) = por_nombre[m["nombre"]]
        if m["unidad"] != biblioteca.MATERIALES[clave][1]:
            continue
        largo = m["largo"]
        if clave == "fondo" and (m["largo"], m["ancho"]) == (2750, 1830):
            largo = 2600  # la medida a la que se vende el precio consultado
        db().execute("UPDATE materiales SET precio=?, origen=?, actualizado=?, largo=? WHERE id=?",
                     (precio, origen, CONSULTA, largo, m["id"]))
        puestos += 1
    hora = db().execute("UPDATE config SET valor=? WHERE clave='valor_hora' AND valor='0'",
                        (str(VALOR_HORA),)).rowcount
    return puestos, bool(hora)
