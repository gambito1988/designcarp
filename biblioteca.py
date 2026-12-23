"""Biblioteca de recetas de muebles frecuentes. Medidas y descuentos iniciales: revisarlos en el taller."""
from db import filas, insertar
from migraciones.m006_reglas_catalogos import FAMILIAS  # familia paramétrica de cada receta (§10)

# clave -> (nombre, unidad, espesor en décimas de mm, largo, ancho)
MATERIALES = {
    "caja": ("Melamina 18 mm - caja", "placa", 180, 2750, 1830),
    "frente": ("Melamina 18 mm - frentes", "placa", 180, 2750, 1830),
    "fondo": ("Fondo 3 mm", "placa", 30, 2750, 1830),
    "canto": ("Tapacanto 0,45 mm", "metro", 0, 0, 0),
    "canto2": ("Tapacanto PVC 2 mm", "metro", 0, 0, 0),
    "bisagra": ("Bisagra cazoleta 35 mm", "unidad", 0, 0, 0),
    "bisagra_ancha": ("Bisagra cazoleta 35 mm gran apertura", "unidad", 0, 0, 0),
    "corredera": ("Corredera telescópica", "juego", 0, 0, 0),
    "tirador": ("Tirador", "unidad", 0, 0, 0),
    "soporte": ("Soporte de estante", "unidad", 0, 0, 0),
    "pata": ("Pata regulable", "unidad", 0, 0, 0),
    "colgador": ("Colgador de alacena", "unidad", 0, 0, 0),
    "piston": ("Pistón para puerta rebatible", "unidad", 0, 0, 0),
    "barral": ("Barral con soportes", "unidad", 0, 0, 0),
    "granito": ("Mesada de granito", "m²", 0, 0, 0),
    "zocalo_mesada": ("Zócalo de mesada", "metro", 0, 0, 0),
    "postformada": ("Mesada postformada", "metro", 0, 0, 0),
    "bacha": ("Bacha", "unidad", 0, 0, 0),
    "calado": ("Calado de mesada", "unidad", 0, 0, 0),
    "led": ("Tira LED con perfil", "metro", 0, 0, 0),
    "fuente": ("Fuente para LED", "unidad", 0, 0, 0),
    "vidrio": ("Vidrio fumé", "m²", 0, 0, 0),
    "tapizado": ("Tapizado con relleno", "m²", 0, 0, 0),
    "riel": ("Kit de riel para puertas corredizas", "juego", 0, 0, 0),
    "rueda": ("Rueda", "unidad", 0, 0, 0),
    "tornillo": ("Tornillo de armado / confirmat", "unidad", 0, 0, 0),
    "tornillo_fondo": ("Tornillo para fondo", "unidad", 0, 0, 0),
}


def p(nombre, cantidad, largo, ancho, mat="caja", cantos=(1, 0), canto="canto"):
    return ("pieza", nombre, mat, cantidad, largo, ancho, canto if any(cantos) else None, *cantos)


def h(nombre, mat, cantidad):
    return ("herraje", nombre, mat, cantidad, "", "", None, 0, 0)


def frente(nombre, cantidad, largo, ancho):
    return p(nombre, cantidad, largo, ancho, "frente", (2, 2), "canto2")


def fondo(largo="H-Z", ancho="A"):
    return p("Fondo", "1", largo, ancho, "fondo", (0, 0))


def cajones(alto_caja):
    # 26 mm = 13 mm por lado para correderas telescópicas
    return [p("Lateral de cajón", "2*NC", "P-80", alto_caja),
            p("Contrafrente y trasera de cajón", "2*NC", "A-4*E-26", alto_caja),
            p("Fondo de cajón", "NC", "A-2*E-26", "P-80", "fondo", (0, 0)),
            h("Correderas", "corredera", "NC")]


LATERALES = p("Lateral", "2", "H-Z", "P")
ESTANTES = [p("Estante regulable", "NE", "A-2*E-1", "P-20"), h("Soportes de estante", "soporte", "4*NE")]
TECHO_PISO = p("Techo y piso", "2", "A-2*E", "P")
ZOCALO = p("Zócalo", "1", "A", "Z")
PATAS = h("Patas", "pata", "4")


def puertas(alto="H-Z", nombre="Puerta"):
    return [frente(nombre, "NP", f"{alto}-L", "A/NP-L"),
            h(f"Bisagras ({nombre.lower()})", "bisagra", f"NP*BIS({alto}-L)"),
            h(f"Tiradores ({nombre.lower()})", "tirador", "NP")]


BASE_COCINA = [LATERALES, p("Piso", "1", "A-2*E", "P"), p("Amarre superior", "2", "A-2*E", "100"), ZOCALO, PATAS]
FRENTES_CAJON = [frente("Frente de cajón", "NC", "A-L", "(H-Z)/NC-L"), h("Tiradores", "tirador", "NC")]

# nombre: (ancho, alto, prof, zócalo, puertas, estantes, cajones, líneas)
RECETAS = {
    "Cocina: bajo mesada con puertas": (800, 860, 580, 100, 2, 1, 0,
                                        BASE_COCINA + ESTANTES + [fondo()] + puertas()),
    "Cocina: bajo bacha": (800, 860, 580, 100, 2, 0, 0, BASE_COCINA + puertas()),
    "Cocina: cajonera bajo mesada": (600, 860, 580, 100, 0, 0, 3,
                                     BASE_COCINA + [fondo()] + FRENTES_CAJON + cajones("(H-Z)/NC-80")),
    "Cocina: alacena": (800, 700, 320, 0, 2, 1, 0,
                        [LATERALES, TECHO_PISO, fondo(), *ESTANTES, h("Colgadores", "colgador", "2"), *puertas()]),
    "Cocina: alacena rebatible": (1000, 460, 350, 0, 1, 0, 0, [
        LATERALES, TECHO_PISO, fondo(), frente("Puerta rebatible", "NP", "A-L", "H/NP-L"),
        h("Bisagras", "bisagra", "NP*BIS(A)"), h("Pistones", "piston", "2*NP"),
        h("Colgadores", "colgador", "2"), h("Tiradores", "tirador", "NP")]),
    "Cocina: despensero": (600, 2300, 580, 100, 1, 5, 0,
                           [LATERALES, TECHO_PISO, ZOCALO, PATAS, fondo(), *ESTANTES, *puertas()]),
    "Placard: cuerpo para colgar": (1040, 2400, 600, 50, 2, 2, 0,
                                    [LATERALES, TECHO_PISO, ZOCALO, fondo(), *ESTANTES,
                                     h("Barral", "barral", "1"), *puertas()]),
    "Placard: cuerpo con estantes y cajones": (1040, 2400, 600, 50, 2, 4, 3,
                                               [LATERALES, TECHO_PISO, ZOCALO, fondo(), *ESTANTES, *puertas(),
                                                frente("Frente de cajón interior", "NC", "A-2*E-26", "200"),
                                                h("Tiradores de cajón", "tirador", "NC"), *cajones("150")]),
    "Placard: baulera superior": (1040, 600, 600, 0, 2, 0, 0, [LATERALES, TECHO_PISO, fondo(), *puertas()]),
    "Baño: vanitory colgante con cajones": (640, 540, 480, 0, 0, 0, 3,
                                            [LATERALES, p("Piso", "1", "A-2*E", "P"),
                                             p("Amarre", "2", "A-2*E", "100"), *FRENTES_CAJON,
                                             *cajones("(H-Z)/NC-80")]),
    "Dormitorio: cómoda": (800, 900, 450, 60, 0, 0, 4,
                           [LATERALES, TECHO_PISO, ZOCALO, fondo(), *FRENTES_CAJON, *cajones("(H-Z)/NC-80")]),
    "Living: biblioteca": (900, 2000, 300, 60, 0, 5, 0, [LATERALES, TECHO_PISO, ZOCALO, fondo(), *ESTANTES]),
    "Living: mueble de TV": (1600, 450, 400, 60, 3, 0, 0,
                             [LATERALES, TECHO_PISO, p("División", "NP-1", "H-Z-2*E", "P-20"), ZOCALO,
                              fondo(), *puertas()]),
    "Escritorio simple": (1100, 750, 600, 0, 0, 0, 0,
                          [p("Tapa", "1", "A", "P", cantos=(2, 2), canto="canto2"),
                           p("Lateral", "2", "H-E", "P-50"), p("Faldón", "1", "A-2*E", "300")]),
}


def sup(nombre, mat, cantidad, largo, ancho):
    return ("superficie", nombre, mat, cantidad, largo, ancho, None, 0, 0)


CAJA_ABIERTA = [LATERALES, TECHO_PISO, fondo()]

RECETAS.update({
    "Cocina: alacena abierta": (600, 700, 320, 0, 0, 2, 0, CAJA_ABIERTA + ESTANTES + [h("Colgadores", "colgador", "2")]),
    "Cocina: alacena con puertas de vidrio": (800, 700, 320, 0, 2, 2, 0, CAJA_ABIERTA + ESTANTES + [
        sup("Puerta de vidrio", "vidrio", "NP", "H-L", "A/NP-L"), h("Bisagras para vidrio", "bisagra", "NP*BIS(H)"),
        h("Colgadores", "colgador", "2"), h("Tiradores", "tirador", "NP")]),
    "Cocina: alacena porta microondas": (600, 700, 380, 0, 1, 0, 0, CAJA_ABIERTA + [
        p("Estante fijo", "1", "A-2*E", "P-20"), frente("Puerta", "NP", "H-380-L", "A/NP-L"),
        h("Bisagras", "bisagra", "NP*BIS(H-380)"), h("Colgadores", "colgador", "2"), h("Tiradores", "tirador", "NP")]),
    "Cocina: bajo mesada para horno": (600, 860, 580, 100, 0, 0, 1, BASE_COCINA + [
        p("Estante de horno", "1", "A-2*E", "P"), frente("Frente de cajón", "NC", "A-L", "H-Z-600-L"),
        *cajones("80"), h("Tiradores", "tirador", "NC")]),
    "Cocina: isla (paneles de 36 mm)": (1710, 860, 750, 0, 0, 0, 0, [p("Panel doble", "6", "H", "P")]),
    "Mesada: granito": (2000, 20, 600, 0, 0, 0, 0, [
        sup("Mesada", "granito", "1", "A", "P"), sup("Zócalo de pared", "zocalo_mesada", "1", "A", "50")]),
    "Mesada: postformada": (2000, 30, 600, 0, 0, 0, 0, [sup("Mesada", "postformada", "1", "A", "P")]),
    "Accesorio: bacha con calado": (600, 200, 400, 0, 0, 0, 0, [h("Bacha", "bacha", "1"), h("Calado", "calado", "1")]),
    "Accesorio: calado para anafe": (600, 20, 520, 0, 0, 0, 0, [h("Calado", "calado", "1")]),
    "Accesorio: LED embutido": (1000, 10, 20, 0, 0, 0, 0, [
        sup("Tira LED", "led", "1", "A", "P"), h("Fuente", "fuente", "1")]),
    "Placard: bandeja extraíble": (1000, 100, 550, 0, 0, 0, 1, [
        p("Base de bandeja", "NC", "A-2*E-26", "P-50"), p("Lateral de bandeja", "2*NC", "P-50", "80"),
        p("Frente y trasera de bandeja", "2*NC", "A-4*E-26", "80"), h("Correderas", "corredera", "NC")]),
    "Placard: cajones interiores con suplementos": (1040, 700, 600, 0, 0, 0, 3, CAJA_ABIERTA + [
        p("Suplemento de corredera", "4", "H-2*E", "80", cantos=(1, 0)),
        frente("Frente de cajón interior", "NC", "A-4*E-L", "H/NC-30"),
        p("Lateral de cajón", "2*NC", "P-80", "H/NC-80"),
        p("Contrafrente y trasera de cajón", "2*NC", "A-6*E-26", "H/NC-80"),
        p("Fondo de cajón", "NC", "A-4*E-26", "P-80", "fondo", (0, 0)),
        h("Correderas", "corredera", "NC"), h("Tiradores", "tirador", "NC")]),
    "Placard: frente de puertas corredizas": (1800, 2400, 600, 50, 2, 0, 0, [
        frente("Puerta corrediza", "NP", "H-Z-45", "A/NP+25"), h("Riel", "riel", "1"), h("Tiradores", "tirador", "NP")]),
    "Placard: vestidor abierto": (900, 2400, 550, 50, 0, 5, 0,
                                  CAJA_ABIERTA + [ZOCALO, *ESTANTES, h("Barral", "barral", "1")]),
    "Cajonera: interior de placard de 5 cajones": (600, 1000, 500, 0, 0, 0, 5,
                                                   CAJA_ABIERTA + FRENTES_CAJON + cajones("(H-Z)/NC-80")),
    "Cajonera: de escritorio con ruedas": (400, 600, 500, 0, 0, 0, 3,
                                           CAJA_ABIERTA + FRENTES_CAJON + cajones("(H-Z)/NC-80")
                                           + [h("Ruedas", "rueda", "4")]),
    "Comedor: banco con guardado (tramo)": (1895, 460, 600, 50, 0, 1, 0, [
        p("Tapa doble", "2", "A", "P"), p("Lateral y división", "2+NE", "H-Z-40", "P-40"),
        p("Piso", "1", "A", "P-40"), frente("Frente", "1", "A", "H-Z-40"), p("Trasera", "1", "A", "H-Z-40"),
        p("Zócalo", "1", "A-50", "Z"), p("Respaldo", "1", "A", "440"),
        sup("Almohadón de asiento", "tapizado", "1", "A", "P-40")]),
    "Comedor: mesa": (2000, 750, 1200, 0, 0, 0, 0, [
        p("Tapa doble", "2", "A", "P", cantos=(2, 2), canto="canto2"),
        p("Pata (panel de 100 mm armado)", "4", "H-2*E", "900"), p("Travesaño doble", "2", "1400", "100")]),
})


def cargar():
    """Agrega las recetas que falten. No pisa las existentes ni los precios cargados."""
    ids = {m["nombre"]: m["id"] for m in filas("SELECT id, nombre FROM materiales")}
    for nombre, unidad, espesor, largo, ancho in MATERIALES.values():
        if nombre not in ids:
            ids[nombre] = insertar("materiales", nombre=nombre, unidad=unidad, precio=0, actualizado="2026-01-01",
                                   espesor=espesor, largo=largo, ancho=ancho)
    existentes = {r["nombre"] for r in filas("SELECT nombre FROM recetas")}
    nuevas = 0
    for nombre, (a, alto, prof, z, np, ne, nc, lineas) in RECETAS.items():
        if nombre in existentes:
            continue
        rid = insertar("recetas", nombre=nombre, ancho=a, alto=alto, prof=prof, espesor=180, zocalo=z, luz=30,
                       puertas=np, estantes=ne, cajones=nc, horas=0, familia=FAMILIAS.get(nombre, ""))
        for tipo, det, mat, cant, largo, ancho, canto, cl, ca in lineas:
            insertar("receta_lineas", receta_id=rid, tipo=tipo, nombre=det, material_id=ids[MATERIALES[mat][0]],
                     cantidad=cant, largo=largo, ancho=ancho,
                     canto_id=ids[MATERIALES[canto][0]] if canto else None, canto_largos=cl, canto_anchos=ca)
        nuevas += 1
    return nuevas
