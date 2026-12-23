"""La receta completa de una revisión (§11): lo que se fabrica, con de dónde salió cada dato.

armar() recibe el despiece de desarme.desarmar(), las reglas vigentes (muebleia.rules.reglas) y el catálogo,
y devuelve un diccionario JSON con identificación, origen, dimensiones, jerarquía, piezas, materiales, cantos,
mecanizados, herrajes, armado, controles, conflictos (BLOCKER), advertencias (WARNING) y preguntas pendientes.
Función pura y determinista: la misma entrada da la misma receta y el mismo hash.

No completa nada que no esté definido: una pieza sin placa elegida queda sin material (y es un BLOCKER),
la veta de una placa con veta queda como pregunta, y un herraje sin modelo queda sin modelo.
"""
import hashlib
import json

FORMATO, VERSION_FORMATO = "muebleia-receta", 1
PLACA_DE_ROL = {"caja": "placa_caja", "frente": "placa_frente", "fondo": "placa_fondo"}
CANTO_DE = {"canto": "canto", "canto2": "canto_frente"}
NOMBRE_SELECCION = {"placa_caja": "la placa de la caja", "placa_frente": "la placa de los frentes",
                    "placa_fondo": "la placa del fondo", "canto": "el canto de la caja",
                    "canto_frente": "el canto de los frentes"}
MODELO_DE_ROL = {"bisagra": "bisagra", "bisagra_ancha": "bisagra", "corredera": "corredera"}


def _material(m):
    if not m:
        return None
    return {"id": m["id"], "nombre": m["nombre"], "codigo": m.get("codigo") or "", "espesor_mm": m["espesor"] / 10
            if m.get("espesor") else None, "largo": m.get("largo") or None, "ancho": m.get("ancho") or None,
            "veta": bool(m.get("veta"))}


def _codigo_modulo(nombre, usados):
    base = "Z" if nombre.lower().startswith("zócalo") else "".join(
        p[0] for p in nombre.split() if p[:1].isalpha()).upper() + "".join(c for c in nombre if c.isdigit())
    base = base or "M"
    codigo, n = base, 2
    while codigo in usados.values() and usados.get(nombre) != codigo:
        codigo, n = f"{base}{n}", n + 1
    usados.setdefault(nombre, codigo)
    return usados[nombre]


def armar(identificacion, origen, lectura, despiece, vigentes, materiales, validacion, procedencia=None):
    """identificacion: {instancia_id, nombre, codigo, proyecto, ambiente, revision}; origen: {documentos: [...],
    metodo}; lectura: la de geometria.leer(); despiece: el de desarme.desarmar(); vigentes: las reglas vigentes
    (con "selecciones" y "herrajes"); materiales: {id: fila de materiales}; validacion: la de las reglas;
    procedencia: {campo: {...}} de muebleia.editor.modelo.aplicar (Fase 7), o None si no hay correcciones."""
    procedencia = procedencia or {}
    manuales = {c: p["correccion"]["id"] for c, p in procedencia.items() if p["fuente"] == "MANUAL"}

    def correcciones_de(indice):
        return sorted(i for c, i in manuales.items()
                      if c.startswith(f"modulos.{indice}.") or c in ("profundidad", "zocalo"))
    sel = vigentes["selecciones"]
    conflictos = [dict(v, origen="reglas") for v in validacion if v["nivel"] == "BLOCKER"]
    advertencias = [dict(v, origen="reglas") for v in validacion if v["nivel"] != "BLOCKER"]
    advertencias += [{"nivel": "WARNING", "clave": "", "texto": a, "origen": "despiece"} for a in despiece["avisos"]]
    preguntas = []

    def elegido(seleccion):
        return _material(materiales.get(sel.get(seleccion))) if sel.get(seleccion) else None

    faltan = set()
    mueble = identificacion.get("codigo") or f"I{identificacion['instancia_id']}"
    modulos, piezas, numero = {}, [], {}
    indices = {m["nombre"]: i for i, m in enumerate(lectura["modulos"])}
    for p in despiece["piezas"]:
        mod = _codigo_modulo(p["modulo"], modulos)
        numero[mod] = numero.get(mod, 0) + 1
        seleccion = PLACA_DE_ROL.get(p["rol"], "placa_caja")
        material = elegido(seleccion)
        if not material:
            faltan.add(seleccion)
        if material and material["espesor_mm"]:
            espesor, fuente_espesor = material["espesor_mm"], f"placa {material['nombre']}"
        elif p["rol"] == "fondo":
            espesor, fuente_espesor = vigentes["reglas"]["fondo"]["valor"], "regla: espesor del fondo"
        elif p["rol"] == "caja":
            espesor, fuente_espesor = vigentes["reglas"]["espesor"]["valor"], "regla: espesor de la caja"
        else:
            espesor, fuente_espesor = None, "sin definir: elegí la placa de los frentes"
        lados = p["cantos_l"] + p["cantos_a"]
        canto = elegido(CANTO_DE.get(p["canto"], "canto")) if lados else None
        if lados and not canto:
            faltan.add(CANTO_DE.get(p["canto"], "canto"))
        veta = "sin veta: se puede girar" if material and not material["veta"] else (
            "con veta: sigue el largo de la pieza (sin confirmar)" if material else "sin definir")
        piezas.append({
            "codigo": f"{mueble}-{mod}-{numero[mod]:02d}", "modulo": p["modulo"], "nombre": p["nombre"],
            "cantidad": p["cantidad"], "largo": p["largo"], "ancho": p["ancho"], "espesor": espesor,
            "espesor_origen": fuente_espesor, "rol": p["rol"], "material": material, "veta": veta,
            "cantos": {"lados_largo": p["cantos_l"], "lados_ancho": p["cantos_a"], "material": canto,
                       "metros": round((p["cantos_l"] * p["largo"] + p["cantos_a"] * p["ancho"]) * p["cantidad"]
                                       / 1000, 3)},
            "mecanizados": p.get("mecanizados", []), "formula": p.get("formula", {}), "reglas": p.get("reglas", []),
            "evidencia": {"metodo": "VECTOR_DERIVED" if p["origen"] == "plano" else "CALCULATED",
                          "documentos": [d["documento"] for d in origen["documentos"]],
                          "correcciones": correcciones_de(indices.get(p["modulo"]))}})
    for s in sorted(faltan, key=list(NOMBRE_SELECCION).index):
        conflictos.append({"nivel": "BLOCKER", "clave": s, "origen": "materiales",
                           "texto": f"Falta elegir {NOMBRE_SELECCION[s]} en las reglas constructivas: "
                                    "hay piezas sin material."})
    for x in piezas:
        m = x["material"]
        if m and m["largo"] and m["ancho"]:
            entra = (x["largo"] <= m["largo"] and x["ancho"] <= m["ancho"]) or (
                not m["veta"] and x["largo"] <= m["ancho"] and x["ancho"] <= m["largo"])
            if not entra:
                conflictos.append({"nivel": "BLOCKER", "clave": "placa", "origen": "piezas",
                                   "texto": f"La pieza {x['codigo']} ({x['nombre']}, {x['largo']} × {x['ancho']} mm) "
                                            f"no entra en la placa {m['nombre']} ({m['largo']} × {m['ancho']} mm)."})
        if m and m["veta"]:
            preguntas.append({"nivel": "WARNING", "texto": f"{x['codigo']} ({x['nombre']}): confirmá la dirección de "
                                                            "la veta (se supone a lo largo)."})
    puertas = [x for x in piezas if x["nombre"] == "Puerta" and x["mecanizados"]]
    if puertas:
        preguntas.append({"nivel": "WARNING", "texto": "Las perforaciones de bisagra se miden desde el canto de las "
                          "bisagras: indicá de qué lado abre cada puerta (" + ", ".join(x["codigo"] for x in puertas)
                          + ")."})

    herrajes = []
    for h in despiece["herrajes"]:
        modelo = vigentes["herrajes"].get(MODELO_DE_ROL.get(h["rol"], ""))
        herrajes.append({**h, "modelo": {"id": modelo["id"], "fabricante": modelo["fabricante"],
                                          "modelo": modelo["modelo"], "ficha": modelo.get("ficha", "")}
                         if modelo else None,
                         "material": _material(materiales.get(modelo["material_id"]))
                         if modelo and modelo.get("material_id") else None})
    sin_modelo = sorted({h["nombre"] for h in herrajes if not h["modelo"] and h["rol"] not in ("tornillo", "tornillo_fondo")})
    if sin_modelo:
        preguntas.append({"nivel": "WARNING", "texto": "Herrajes sin modelo elegido: " + ", ".join(sin_modelo) + "."})

    placas, cantos = {}, {}
    for x in piezas:
        if x["material"]:
            k = x["material"]["id"]
            placas.setdefault(k, {"material": x["material"], "piezas": 0, "m2": 0.0})
            placas[k]["piezas"] += x["cantidad"]
            placas[k]["m2"] = round(placas[k]["m2"] + x["largo"] * x["ancho"] * x["cantidad"] / 1e6, 4)
        if x["cantos"]["material"] and x["cantos"]["metros"]:
            k = x["cantos"]["material"]["id"]
            cantos.setdefault(k, {"material": x["cantos"]["material"], "metros": 0.0})
            cantos[k]["metros"] = round(cantos[k]["metros"] + x["cantos"]["metros"], 3)

    def medida(campo, valor):
        p = procedencia.get(campo, {})
        return {"valor": valor, "fuente": p.get("fuente", "VECTOR_DERIVED"), "revisado": p.get("revisado", False),
                "valor_plano": p.get("valor_plano", valor),
                "correccion": (p.get("correccion") or {}).get("id")}

    dimensiones = []
    for i, m in enumerate(lectura["modulos"]):
        campos = {"ancho": medida(f"modulos.{i}.ancho", m["ancho"]), "alto": medida(f"modulos.{i}.alto", m["alto"]),
                  "profundidad": medida("profundidad", despiece["profundidad"])}
        dimensiones.append({"modulo": m["nombre"], "ancho": m["ancho"], "alto": m["alto"],
                            "profundidad": despiece["profundidad"], "campos": campos,
                            "fuente": "MANUAL" if any(c["fuente"] == "MANUAL" for c in campos.values())
                            else "VECTOR_DERIVED",
                            "revisado": all(c["revisado"] for c in campos.values())})
    receta = {
        "formato": FORMATO, "version_formato": VERSION_FORMATO,
        "identificacion": identificacion, "origen": origen, "dimensiones": dimensiones,
        "jerarquia": [{"modulo": nombre, "codigo": codigo, "piezas": [x["codigo"] for x in piezas
                                                                        if x["modulo"] == nombre]}
                      for nombre, codigo in modulos.items()],
        "piezas": piezas, "materiales": list(placas.values()), "cantos": list(cantos.values()),
        "herrajes": herrajes, "armado": armado(piezas, herrajes, vigentes),
        "controles": controles(dimensiones, vigentes, piezas),
        "conflictos": conflictos, "advertencias": advertencias, "preguntas": preguntas,
        "correcciones": [{"campo": c, **{k: p["correccion"][k] for k in ("id", "tipo", "valor_plano", "valor_nuevo",
                                                                          "motivo", "usuario", "creado")}}
                         for c, p in procedencia.items() if p.get("correccion")],
        "reglas": {"version_taller": vigentes.get("version_taller"),
                   "version_proyecto": vigentes.get("version_proyecto"),
                   "usadas": {k: {c: vigentes["reglas"][k][c] for c in ("valor", "unidad", "estado", "origen")}
                              for k in despiece["reglas_usadas"]},
                   "elegidos": vigentes["elegidos"]},
    }
    return receta


def armado(piezas, herrajes, vigentes):
    """Pasos ordenados por dependencias (§11). Solo aparecen los que este mueble necesita."""
    def codigos(*nombres):
        return [x["codigo"] for x in piezas if any(x["nombre"].startswith(n) for n in nombres)]

    def cuantos(*roles):
        return sum(h["cantidad"] for h in herrajes if h["rol"] in roles)
    union = vigentes["reglas"].get("union_caja", {}).get("valor", "tornillos")
    pasos = [("cortar", "Cortar todas las piezas a medida", [x["codigo"] for x in piezas], [])]
    if any(x["cantos"]["metros"] for x in piezas):
        pasos.append(("cantos", "Pegar los tapacantos en los lados indicados de cada pieza",
                      [x["codigo"] for x in piezas if x["cantos"]["metros"]], ["cortar"]))
    if any(x["mecanizados"] for x in piezas):
        pasos.append(("mecanizar", "Perforar según la ficha del herraje (cazoletas de bisagra)",
                      [x["codigo"] for x in piezas if x["mecanizados"]], ["cantos" if len(pasos) > 1 else "cortar"]))
    previo = pasos[-1][0]
    pasos.append(("caja", f"Armar la caja: laterales con techo y piso (unión: {union})"
                  + (", y las divisiones" if codigos("División") else ""),
                  codigos("Lateral", "Techo y piso", "División"), [previo]))
    pasos.append(("fondo", f"Escuadrar y colocar el fondo ({vigentes['reglas']['fondo_montaje']['valor']}) con "
                           f"{cuantos('tornillo_fondo')} tornillos", codigos("Fondo"), ["caja"]))
    if codigos("Zócalo"):
        pasos.append(("zocalo", "Armar el zócalo y fijarlo a la caja", codigos("Zócalo"), ["fondo"]))
    if codigos("Estante") or cuantos("barral"):
        pasos.append(("interior", "Colocar soportes, estantes y barral", codigos("Estante"), ["fondo"]))
    if codigos("Lateral de cajón", "Bandeja", "Suplemento"):
        pasos.append(("cajones", "Armar cajones y bandejas, colocar correderas y frentes",
                      codigos("Suplemento", "Lateral de cajón", "Contrafrente", "Fondo de cajón", "Frente de cajón",
                              "Bandeja"), ["fondo"]))
    if codigos("Puerta"):
        pasos.append(("puertas", f"Colgar las puertas ({cuantos('bisagra', 'bisagra_ancha')} bisagras) y regularlas",
                      codigos("Puerta"), ["fondo"] + (["mecanizar"] if any(p[0] == "mecanizar" for p in pasos) else [])))
    if cuantos("tirador"):
        pasos.append(("tiradores", f"Colocar {cuantos('tirador')} tiradores", [],
                      [p[0] for p in pasos if p[0] in ("puertas", "cajones")] or ["fondo"]))
    return [{"numero": i, "id": i_d, "texto": t, "piezas": ps, "despues_de": dep}
            for i, (i_d, t, ps, dep) in enumerate(pasos, 1)]


def controles(dimensiones, vigentes, piezas):
    salida = [f"{d['modulo']}: medidas exteriores {d['ancho']:g} × {d['alto']:g} × {d['profundidad']:g} mm "
              "(ancho × alto × profundidad), como en el plano" for d in dimensiones]
    salida.append("Diagonales de la caja iguales (escuadra) antes de fijar el fondo")
    if any(x["nombre"] == "Puerta" or x["nombre"].startswith("Frente") for x in piezas):
        salida.append(f"Luz entre frentes de {vigentes['reglas']['luz']['valor']:g} mm, parejas en todo el contorno")
    if any(x["mecanizados"] for x in piezas):
        salida.append("Primera perforación de cada puerta probada antes de perforar el resto")
    return salida


def hash_de(receta):
    return hashlib.sha256(json.dumps(receta, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
