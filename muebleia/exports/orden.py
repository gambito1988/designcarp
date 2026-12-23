"""Documento de orden de fabricación y plan de corte de una revisión de receta (§17, §18).

documento() recibe lo que exporta incremental.exportar_receta (el snapshot guardado, con su estado y su
aprobación) y el plan de corte de cortes.de_receta, y arma todo lo que se muestra: cabecera, tablas y placas.
Pantalla, Excel, PDF y JSON se dibujan desde este mismo diccionario:
- cada tabla trae sus valores (para Excel y JSON) y el texto de cada celda (para pantalla y PDF), formateado
  una sola vez acá con texto();
- la huella del documento (sha256 de su contenido) aparece en las cuatro salidas: si coincide, dicen lo mismo.

Función pura y determinista: no lee la base ni la hora.
"""
import hashlib
import json

FORMATO, VERSION_FORMATO = "muebleia-orden", 1
ESTADOS = {"borrador": "Borrador", "en_revision": "En revisión", "validada": "Validada",
           "liberada": "Liberada para fabricación", "reemplazada": "Reemplazada"}
AVISO_NO_LIBERADA = "NO ES UNA ORDEN DE FABRICACIÓN: la receta no está liberada."
NO_CNC = "Plan para escuadradora o seccionadora: no es un programa CNC."


def _numero(v, decimales):
    texto = f"{v:.{decimales}f}".rstrip("0").rstrip(".") if decimales else str(round(v))
    return texto.replace(".", ",")


def texto(valor, tipo):
    """El texto de una celda. Es la única regla de formato de pantalla y PDF (el Excel guarda el valor)."""
    if valor is None or valor == "":
        return "—"
    if tipo == "entero":
        return str(int(valor))
    if tipo == "mm":
        return _numero(valor, 1)
    if tipo == "m2":
        return _numero(valor, 3)
    if tipo == "m":
        return _numero(valor, 3)
    if tipo == "pct":
        return _numero(valor, 1) + " %"
    if tipo == "sino":
        return "sí" if valor else "no"
    return str(valor)


def _seccion(clave, titulo, columnas, filas, vacio=""):
    return {"clave": clave, "titulo": titulo, "columnas": [{"titulo": t, "tipo": k} for t, k in columnas],
            "filas": filas, "textos": [[texto(v, k) for v, (_, k) in zip(f, columnas)] for f in filas],
            "vacio": vacio}


def _veta(v):
    if v.startswith("sin veta"):
        return "se puede girar"
    if v.startswith("con veta"):
        return "a lo largo (sin confirmar)" if "sin confirmar" in v else "a lo largo"
    return v


def _material(m):
    return m["nombre"] if m else None


def _cabecera(exp, parametros):
    r, ident = exp["receta"], exp["receta"]["identificacion"]
    estado = f"{ESTADOS.get(exp['estado'], exp['estado'])} ({exp['estado_spec']})"
    ap = exp.get("aprobacion")
    aprobacion = (f"{ap['usuario']}, {ap['aprobado'].replace('T', ' ')}" + (f" ({ap['notas']})" if ap.get("notas") else "")
                  if ap else "—")
    origen = "; ".join(f"{d['documento']} v{d['version']} p.{d['pagina']}" for d in r["origen"]["documentos"]) or "—"
    medidas = "; ".join(f"{d['modulo']}: {texto(d['ancho'], 'mm')} × {texto(d['alto'], 'mm')} × "
                        f"{texto(d['profundidad'], 'mm')} mm" + ("" if d.get("revisado") else " (sin revisar)")
                        for d in r["dimensiones"])
    reglas = r.get("reglas") or {}
    filas = [
        ("Mueble", " · ".join(x for x in (ident.get("codigo"), ident.get("nombre")) if x) or f"I{ident['instancia_id']}"),
        ("Proyecto", ident.get("proyecto") or "—"),
        ("Ambiente", " · ".join(x for x in (ident.get("ambiente"), ident.get("ubicacion")) if x) or "—"),
        ("Revisión", str(exp["revision"])),
        ("Fecha de la revisión", (exp.get("creado") or "—")[:19].replace("T", " ")),
        ("Estado", estado),
        ("Orden de fabricación", "sí" if exp["orden_de_fabricacion"] else "NO: la receta no está liberada"),
        ("Aprobación", aprobacion),
        ("Origen", f"{origen} ({r['origen'].get('metodo', '')})" if origen != "—" else "—"),
        ("Medidas exteriores", medidas or "—"),
        ("Reglas", " · ".join(f"{k} v{reglas[c]}" for k, c in (("taller", "version_taller"), ("proyecto", "version_proyecto"))
                              if reglas.get(c)) or "—"),
        ("Huella de la receta", exp["hash"]),
        ("Plan de corte", f"corte de sierra {texto(parametros['kerf'], 'mm')} mm · margen {texto(parametros['margen'], 'mm')}"
                          f" mm · sobrante reutilizable con los dos lados de {texto(parametros['sobrante_min'], 'mm')}"
                          " mm o más"),
    ]
    return [list(f) for f in filas]


def documento(exp, plan):
    """exp: salida de exportar_receta (con "creado"). plan: salida de cortes.de_receta sobre la misma receta."""
    r, parametros = exp["receta"], plan["parametros"]
    piezas = _seccion("piezas", "Piezas", [
        ("Código", "texto"), ("Módulo", "texto"), ("Pieza", "texto"), ("Cant.", "entero"), ("Largo mm", "mm"),
        ("Ancho mm", "mm"), ("Espesor mm", "mm"), ("Material", "texto"), ("Veta", "texto"), ("Canto", "texto"),
        ("Lados largo", "entero"), ("Lados ancho", "entero"), ("Canto m", "m"), ("Mecanizados", "entero")],
        [[p["codigo"], p["modulo"], p["nombre"], p["cantidad"], p["largo"], p["ancho"], p["espesor"],
          _material(p["material"]), _veta(p["veta"]), _material(p["cantos"]["material"]), p["cantos"]["lados_largo"],
          p["cantos"]["lados_ancho"], p["cantos"]["metros"], len(p["mecanizados"])] for p in r["piezas"]],
        "Sin piezas.")

    grupos = {g["material"]["id"]: g for g in plan["grupos"]}
    materiales = _seccion("materiales", "Placas", [
        ("Placa", "texto"), ("Código", "texto"), ("Espesor mm", "mm"), ("Placa mm", "texto"), ("Veta", "sino"),
        ("Piezas", "entero"), ("m² de piezas", "m2"), ("Placas a cortar", "entero"), ("Aprovechamiento", "pct"),
        ("Sobrantes", "entero")],
        [[m["material"]["nombre"], m["material"].get("codigo") or None, m["material"].get("espesor_mm"),
          f"{texto(m['material']['largo'], 'mm')} × {texto(m['material']['ancho'], 'mm')}"
          if m["material"].get("largo") and m["material"].get("ancho") else None,
          m["material"].get("veta"), m["piezas"], m["m2"],
          grupos[m["material"]["id"]]["metricas"]["placas"] if m["material"]["id"] in grupos else None,
          grupos[m["material"]["id"]]["metricas"]["aprovechamiento"] if m["material"]["id"] in grupos else None,
          grupos[m["material"]["id"]]["metricas"]["sobrantes"] if m["material"]["id"] in grupos else None]
         for m in r["materiales"]], "Ninguna pieza tiene placa elegida.")
    cantos = _seccion("cantos", "Cantos", [("Canto", "texto"), ("Código", "texto"), ("Metros", "m")],
                      [[c["material"]["nombre"], c["material"].get("codigo") or None, c["metros"]] for c in r["cantos"]],
                      "Sin cantos.")
    herrajes = _seccion("herrajes", "Herrajes", [
        ("Módulo", "texto"), ("Herraje", "texto"), ("Cant.", "entero"), ("Modelo", "texto"), ("Material", "texto"),
        ("Por qué", "texto")],
        [[h["modulo"], h["nombre"], h["cantidad"],
          f"{h['modelo']['fabricante']} {h['modelo']['modelo']}".strip() if h.get("modelo") else "sin modelo",
          _material(h.get("material")), h.get("motivo") or None] for h in r["herrajes"]], "Sin herrajes.")
    mecanizados = _seccion("mecanizados", "Mecanizados", [
        ("Código", "texto"), ("Pieza", "texto"), ("Tipo", "texto"), ("Cara", "texto"), ("Diámetro mm", "mm"),
        ("Profundidad mm", "mm"), ("X mm", "mm"), ("Y mm", "mm"), ("Desde", "texto"), ("Referencia", "texto")],
        [[p["codigo"], p["nombre"], m.get("tipo"), m.get("cara"), m.get("diametro"), m.get("profundidad"),
          m.get("x"), m.get("y"), m.get("desde"), m.get("referencia")] for p in r["piezas"] for m in p["mecanizados"]],
        "Sin mecanizados: se generan cuando la ficha del herraje los define.")

    avisos = ([[c["nivel"], c.get("origen") or "", c["texto"]] for c in r["conflictos"]]
              + [[c["nivel"], c.get("origen") or "", c["texto"]] for c in r["advertencias"]]
              + [[c["nivel"], "pregunta", c["texto"]] for c in r["preguntas"]]
              + [["BLOCKER", "plan de corte", f"{x['codigo']} ({x['nombre']}): {x['motivo']}: no entra en el plan."]
                 for x in plan["sin_plan"]]
              + [["BLOCKER", "plan de corte", f"{x['codigo']} ({x['nombre']}, {texto(x['l'], 'mm')} × "
                                              f"{texto(x['a'], 'mm')} mm) no entra en la placa {g['material']['nombre']}."]
                 for g in plan["grupos"] for x in g["fuera"]]
              + [["BLOCKER", "plan de corte", e] for g in plan["grupos"] for e in g["errores"]])
    advertencias = _seccion("advertencias", "Bloqueos, advertencias y preguntas",
                            [("Nivel", "texto"), ("Origen", "texto"), ("Texto", "texto")], avisos,
                            "Sin bloqueos ni advertencias.")
    armado = _seccion("armado", "Armado", [("Paso", "entero"), ("Qué hacer", "texto"), ("Piezas", "texto")],
                      [[a["numero"], a["texto"], ", ".join(a["piezas"]) or None] for a in r["armado"]])
    controles = _seccion("controles", "Controles", [("Control", "texto")], [[c] for c in r["controles"]])

    resumen = _seccion("plan", "Plan de corte por placa", [
        ("Placa", "texto"), ("Placas", "entero"), ("Piezas", "entero"), ("Aprovechamiento", "pct"),
        ("Desperdicio", "pct"), ("Sobrantes", "entero"), ("m² de sobrantes", "m2"), ("Cortes", "entero"),
        ("Metros de corte", "m"), ("Estrategia", "texto")],
        [[g["material"]["nombre"], g["metricas"]["placas"], g["metricas"]["piezas"], g["metricas"]["aprovechamiento"],
          g["metricas"]["desperdicio"], g["metricas"]["sobrantes"], g["metricas"]["m2_sobrantes"],
          g["metricas"]["cortes"], g["metricas"]["metros_corte"], g["estrategia"]] for g in plan["grupos"]],
        "No hay piezas con placa para cortar.")
    cortes = _seccion("cortes", "Piezas por placa", [
        ("Placa", "texto"), ("N.º de placa", "entero"), ("N.º", "entero"), ("Código", "texto"), ("Pieza", "texto"),
        ("X mm", "mm"), ("Y mm", "mm"), ("Horizontal mm", "mm"), ("Vertical mm", "mm"), ("Girada", "sino")],
        [[g["material"]["nombre"], n, i, p["codigo"], p["nombre"] + (f" ({p['unidad']})" if p["unidad"] > 1 else ""),
          p["x"], p["y"], p["w"], p["h"], p["girada"]]
         for g in plan["grupos"] for n, placa in enumerate(g["placas"], 1)
         for i, p in enumerate(placa["piezas"], 1)])
    sobrantes = _seccion("sobrantes", "Sobrantes reutilizables", [
        ("Placa", "texto"), ("N.º de placa", "entero"), ("X mm", "mm"), ("Y mm", "mm"), ("Horizontal mm", "mm"),
        ("Vertical mm", "mm")],
        [[g["material"]["nombre"], n, s["x"], s["y"], s["w"], s["h"]]
         for g in plan["grupos"] for n, placa in enumerate(g["placas"], 1) for s in placa["sobrantes"]
         if s["reutilizable"]], "Ningún retazo llega a la medida de sobrante reutilizable.")

    placas = [{"material": g["material"]["nombre"], "largo": g["material"]["largo"], "ancho": g["material"]["ancho"],
               "veta": g["material"]["veta"], "numero": n, "de": len(g["placas"]), "uso": placa["uso"],
               "piezas": [{"n": i, "codigo": p["codigo"], "nombre": p["nombre"], "x": p["x"], "y": p["y"], "w": p["w"],
                           "h": p["h"], "girada": p["girada"]} for i, p in enumerate(placa["piezas"], 1)],
               "sobrantes": [{k: s[k] for k in ("x", "y", "w", "h", "reutilizable")} for s in placa["sobrantes"]]}
              for g in plan["grupos"] for n, placa in enumerate(g["placas"], 1)]

    doc = {"formato": FORMATO, "version_formato": VERSION_FORMATO,
           "receta_version_id": exp.get("receta_version_id"), "revision": exp["revision"], "estado": exp["estado"],
           "orden_de_fabricacion": exp["orden_de_fabricacion"],
           "aviso": "" if exp["orden_de_fabricacion"] else AVISO_NO_LIBERADA, "nota_corte": NO_CNC,
           "hash_receta": exp["hash"], "parametros": parametros,
           "cabecera": _cabecera(exp, parametros),
           "secciones": [piezas, materiales, cantos, herrajes, mecanizados, advertencias, armado, controles,
                         resumen, cortes, sobrantes],
           "placas": placas}
    doc["huella"] = huella(doc)
    return doc


def huella(doc):
    """sha256 del contenido del documento (sin la huella): igual en pantalla, Excel, PDF y JSON."""
    contenido = {k: v for k, v in doc.items() if k != "huella"}
    return hashlib.sha256(json.dumps(contenido, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def nombre_archivo(doc, extension):
    codigo = "".join(c if c.isalnum() or c in "-_" else "_" for c in doc["cabecera"][0][1].split(" · ")[0])
    return f"orden-{codigo}-rev{doc['revision']}-{doc['estado']}.{extension}"
