"""Sugiere tipos de mueble a partir del TEXTO de cada hoja. No reconoce formas ni dibujos."""
import re
import unicodedata

PLACARD = ["Placard: cuerpo para colgar", "Placard: cuerpo con estantes y cajones", "Placard: baulera superior"]
AMBIENTES = {"cocina": "Cocina", "lavadero": "Lavadero", "bano": "Baño", "comedor": "Comedor",
             "living": "Living", "dorm": "Dormitorio", "escritorio": "Escritorio"}

# (patrón, tipo, recetas): el plano lo dice con palabras
ETIQUETAS = [
    (r"roper|placard|vestidor", "Placard / ropero", PLACARD),
    (r"\bisla\b", "Isla de cocina", ["Cocina: isla (paneles de 36 mm)", "Cocina: cajonera bajo mesada",
                                     "Mesada: granito"]),
    (r"bandeja\s+extraible", "Bandeja extraíble", ["Placard: bandeja extraíble"]),
    (r"alacena", "Alacena", ["Cocina: alacena"]),
    (r"vanitory", "Vanitory", ["Baño: vanitory colgante con cajones"]),
    (r"mesada", "Mesada", ["Mesada: granito", "Mesada: postformada"]),
    (r"biblioteca", "Biblioteca", ["Living: biblioteca"]),
    (r"\bbanco\b", "Banco", ["Comedor: banco con guardado (tramo)"]),
    (r"led\s+embutido", "LED embutido", ["Accesorio: LED embutido"]),
    (r"vidrio\s+fume", "Frente de vidrio fumé", ["Cocina: alacena con puertas de vidrio"]),
]

# muebles habituales de cada ambiente: son una suposición, no algo leído del plano
HABITUALES = {
    "Cocina": [("Bajo mesada", ["Cocina: bajo mesada con puertas", "Cocina: bajo bacha"]),
               ("Alacena", ["Cocina: alacena", "Cocina: alacena rebatible"]),
               ("Mesada", ["Mesada: granito", "Accesorio: bacha con calado"])],
    "Lavadero": [("Bajo mesada", ["Cocina: bajo mesada con puertas"]),
                 ("Mueble alto o despensero", ["Cocina: despensero", "Cocina: alacena"])],
    "Baño": [("Vanitory", ["Baño: vanitory colgante con cajones"]),
             ("Mesada con bacha", ["Mesada: granito", "Accesorio: bacha con calado"])],
    "Comedor": [("Banco", ["Comedor: banco con guardado (tramo)"]), ("Mesa", ["Comedor: mesa"]),
                ("Mueble bajo / TV", ["Living: mueble de TV"])],
    "Living": [("Biblioteca", ["Living: biblioteca"]), ("Mueble de TV", ["Living: mueble de TV"])],
    "Escritorio": [("Escritorio", ["Escritorio simple", "Cajonera: de escritorio con ruedas"])],
    "Dormitorio": [("Placard", PLACARD), ("Cómoda", ["Dormitorio: cómoda"])],
}

# los PDF a veces pegan todo en un renglón: el título se busca por su forma
TITULO = re.compile(r"plano de roperos\.?[ \t]*dorm\.?[ \t]*(?:ppal|sec)\.?|plano de detalle[ \t]*-[ \t]*(?:lavadero|comedor|cocina|living|escritorio)"
                    r"|detalle[ \t]+ba[ñn]o[ \t]+(?:principal|secundario|servicio)|detalle[ \t]*-[ \t]*cocina", re.IGNORECASE)

CAJONERA = {"Cocina": ["Cocina: cajonera bajo mesada"], "Baño": ["Baño: vanitory colgante con cajones"],
            "Dormitorio": ["Placard: cuerpo con estantes y cajones", "Dormitorio: cómoda"]}
ARTEFACTOS = ["lavavajillas", "lavarropas", "secarropas", "heladera", "horno", "anafe", "tender"]


def normalizar(texto):
    sin = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode() if texto else ""
    return sin.lower()


def analizar(texto):
    lineas = [x.strip() for x in texto.splitlines() if x.strip()]
    plano = [normalizar(x.replace("Ñ", "N").replace("ñ", "n")) for x in lineas]
    # el rótulo y las notas legales no describen muebles
    utiles = [(o, n) for o, n in zip(lineas, plano) if not re.match(r"(obra|nota|escala|fecha|no apto)", n)]
    todo = "\n".join(n for _, n in utiles)
    hallado = TITULO.search(texto)
    titulo = " ".join(hallado.group(0).split()) if hallado else ""
    presentes = [v for k, v in AMBIENTES.items() if re.search(rf"\b{k}", todo)]
    general = "replanteo" in todo or len(presentes) >= 4
    if general:
        return {"titulo": titulo or "Planta general", "general": True, "ambiente": ", ".join(presentes),
                "muebles": [], "artefactos": []}
    base = normalizar(titulo.replace("ñ", "n").replace("Ñ", "N"))
    ambiente = next((v for k, v in AMBIENTES.items() if k in base), presentes[0] if presentes else "")
    if "roper" in base:
        ambiente = "Dormitorio"
    muebles, vistos = [], set()

    def sumar(tipo, recetas, motivo, seguro):
        if tipo not in vistos:
            vistos.add(tipo)
            muebles.append({"tipo": tipo, "recetas": recetas, "motivo": motivo, "seguro": seguro})

    for patron, tipo, recetas in ETIQUETAS:
        halladas = re.findall(patron, todo)
        if halladas:
            sumar(tipo, recetas, f"dice «{halladas[0]}»", True)
    cajones = len(re.findall(r"\bcajon", todo))
    if cajones:
        sumar("Cajones / cajonera", CAJONERA.get(ambiente, ["Cajonera: interior de placard de 5 cajones"]),
              f"«cajón» aparece {cajones} veces (puede repetirse entre vistas)", True)
    if "estante regulable" in todo:
        recetas = ["Placard: vestidor abierto", "Living: biblioteca", "Cocina: alacena abierta"]
        sumar("Mueble con estantes regulables", recetas, "dice «estante regulable»", True)
    if not (ambiente == "Dormitorio" and "Placard / ropero" in vistos):
        for tipo, recetas in HABITUALES.get(ambiente, []):
            sumar(tipo, recetas, f"habitual en {ambiente.lower()}: confirmalo mirando el plano", False)
    return {"titulo": titulo, "general": False, "ambiente": ambiente, "muebles": muebles,
            "artefactos": [a for a in ARTEFACTOS if a in todo]}
