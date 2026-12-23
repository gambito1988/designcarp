"""Catálogos (§10) y conjuntos de reglas constructivas versionados (§11): lo que se guarda en la base.

- Placas y cantos son filas de 'materiales' con categoría (el mismo precio que usan los presupuestos).
- Herrajes: 'herrajes_modelos', con su ficha técnica. Una ficha no se modifica: corregirla carga una versión
  nueva que reemplaza a la anterior, y las reglas que elegían la anterior pasan a usar la nueva.
- Reglas: 'reglas_constructivas', una versión nueva por cada guardado, del taller o de un proyecto.
  Las reglas vigentes de un proyecto salen de muebleia.rules.reglas.resolver().

Las rutas de reglas por proyecto están en incremental.py, porque guardar reglas recalcula los despieces.
"""
import json
from datetime import date, datetime

from flask import Blueprint, jsonify, request

from db import Error, db, fila, filas, insertar, numero, texto
from muebleia import eventos
from muebleia.rules import catalogo as fichas
from muebleia.rules import reglas as R

rutas = Blueprint("catalogo", __name__, url_prefix="/api/catalogo")
FORMATO = "muebleia-catalogo"
VERSION_FORMATO = 1


def cuerpo():
    return request.get_json(silent=True) or {}


# --- herrajes ---

def _herraje(f):
    h = dict(f)
    h["parametros"] = json.loads(h.pop("parametros_json"))
    return h


def herrajes(activos=True):
    consulta = "SELECT * FROM herrajes_modelos" + (" WHERE activo=1" if activos else "") + " ORDER BY tipo, fabricante, modelo"
    return [_herraje(f) for f in filas(consulta)]


def vigente(herraje_id):
    """El modelo vigente para un id elegido: si se cargó una versión nueva, esa; si se desactivó, None."""
    actual = filas("SELECT * FROM herrajes_modelos WHERE id=?", herraje_id)
    vistos = set()
    while actual and actual[0]["id"] not in vistos:
        vistos.add(actual[0]["id"])
        nueva = filas("SELECT * FROM herrajes_modelos WHERE reemplaza_id=? ORDER BY id DESC LIMIT 1", actual[0]["id"])
        if not nueva:
            break
        actual = nueva
    return _herraje(actual[0]) if actual and actual[0]["activo"] else None


def _datos_herraje(f, origen="usuario"):
    tipo = f.get("tipo")
    try:
        parametros = fichas.validar_parametros(tipo, f.get("parametros") or {})
    except ValueError as e:
        raise Error(str(e))
    material_id = f.get("material_id") or None
    if material_id:
        material_id = fila("SELECT id FROM materiales WHERE id=?", material_id)["id"]
    return {"tipo": tipo, "fabricante": str(f.get("fabricante") or "").strip()[:100],
            "modelo": texto(f.get("modelo"), "modelo"), "material_id": material_id,
            "ficha": str(f.get("ficha") or "").strip()[:500], "accesorios": str(f.get("accesorios") or "").strip()[:300],
            "parametros_json": json.dumps(parametros, ensure_ascii=False),
            "estado": "confirmado" if str(f.get("verificado")) in ("1", "true", "True") and origen == "usuario"
            else "sin_confirmar", "origen": origen, "creado": datetime.now().isoformat(timespec="seconds")}


@rutas.post("/herrajes")
def crear_herraje():
    hid = insertar("herrajes_modelos", **_datos_herraje(cuerpo()))
    eventos.registrar(None, "herraje", hid, "herraje_cargado", {}, {"modelo": fila(
        "SELECT fabricante, modelo, estado FROM herrajes_modelos WHERE id=?", hid)})
    db().commit()
    return jsonify({"id": hid})


@rutas.post("/herrajes/<int:herraje_id>")
def nueva_version_herraje(herraje_id):
    """Corrige una ficha: carga una versión nueva y desactiva la anterior (que queda guardada)."""
    anterior = fila("SELECT * FROM herrajes_modelos WHERE id=?", herraje_id)
    if not anterior["activo"]:
        raise Error("Esa versión del herraje ya no está activa.")
    datos = _datos_herraje({"tipo": anterior["tipo"], **cuerpo()})
    if datos["tipo"] != anterior["tipo"]:
        raise Error("Una versión nueva no puede cambiar el tipo de herraje.")
    hid = insertar("herrajes_modelos", **datos, reemplaza_id=herraje_id)
    db().execute("UPDATE herrajes_modelos SET activo=0 WHERE id=?", (herraje_id,))
    eventos.registrar(None, "herraje", hid, "herraje_corregido",
                      {"id": herraje_id, "parametros": json.loads(anterior["parametros_json"])},
                      {"id": hid, "parametros": json.loads(datos["parametros_json"])})
    db().commit()
    return jsonify({"id": hid})


@rutas.post("/herrajes/<int:herraje_id>/confirmar")
def confirmar_herraje(herraje_id):
    h = fila("SELECT * FROM herrajes_modelos WHERE id=?", herraje_id)
    if h["estado"] == "confirmado":
        raise Error("Ese herraje ya está confirmado.")
    db().execute("UPDATE herrajes_modelos SET estado='confirmado' WHERE id=?", (herraje_id,))
    eventos.registrar(None, "herraje", herraje_id, "herraje_confirmado", {"estado": h["estado"]},
                      {"estado": "confirmado"})
    db().commit()
    return jsonify({"id": herraje_id})


@rutas.post("/herrajes/<int:herraje_id>/desactivar")
def desactivar_herraje(herraje_id):
    h = fila("SELECT * FROM herrajes_modelos WHERE id=?", herraje_id)
    if not h["activo"]:
        raise Error("Ese herraje ya está desactivado.")
    db().execute("UPDATE herrajes_modelos SET activo=0 WHERE id=?", (herraje_id,))
    eventos.registrar(None, "herraje", herraje_id, "herraje_desactivado", {"activo": 1}, {"activo": 0})
    db().commit()
    return jsonify({"id": herraje_id})


# --- reglas ---

def _conjunto(f):
    if not f:
        return R.vacio()
    return {"id": f["id"], "version": f["version"], "valores": json.loads(f["valores_json"]),
            "confirmadas": json.loads(f["confirmadas_json"]), "selecciones": json.loads(f["selecciones_json"])}


def ultimo(proyecto_id=None):
    if proyecto_id is None:
        f = filas("SELECT * FROM reglas_constructivas WHERE proyecto_id IS NULL ORDER BY version DESC LIMIT 1")
    else:
        f = filas("SELECT * FROM reglas_constructivas WHERE proyecto_id=? ORDER BY version DESC LIMIT 1", proyecto_id)
    return _conjunto(f[0] if f else None)


def vigentes(proyecto_id=None):
    """Reglas vigentes para un proyecto (o las del taller, sin proyecto), con los ids de las versiones usadas."""
    taller = ultimo(None)
    capas = [("regla del taller", taller)]
    propio = ultimo(proyecto_id) if proyecto_id is not None else R.vacio()
    if proyecto_id is not None:
        capas.append(("regla del proyecto", propio))
    placas = {m["id"]: m for m in filas("SELECT * FROM materiales")}
    elegidos = {}
    for _, c in capas:
        for s, i in (c.get("selecciones") or {}).items():
            if s in ("bisagra", "corredera") and i:
                elegidos[int(i)] = vigente(int(i))
    modelos = {i: h for i, h in elegidos.items() if h}
    capas_resueltas = []
    for nombre, c in capas:  # una selección de un herraje reemplazado apunta a su versión vigente
        sel = dict(c.get("selecciones") or {})
        for s in ("bisagra", "corredera"):
            if sel.get(s):
                h = elegidos.get(int(sel[s]))
                sel[s] = h["id"] if h else int(sel[s])
                if h:
                    modelos[h["id"]] = h
        capas_resueltas.append((nombre, {**c, "selecciones": sel}))
    v = R.resolver(capas_resueltas, placas, modelos)
    v["version_taller"], v["reglas_taller_id"] = taller.get("version"), taller.get("id")
    v["version_proyecto"], v["reglas_proyecto_id"] = propio.get("version"), propio.get("id")
    return v


def guardar(proyecto_id, f, nombre="", motivo=""):
    """Versión nueva del conjunto (del taller si proyecto_id es None) a partir del último.

    f: {"valores": {clave: valor}, "quitar": [clave], "confirmar": [clave], "selecciones": {nombre: id|None}}.
    Devuelve el id de la versión nueva. No hace commit."""
    previo = ultimo(proyecto_id)
    valores, confirmadas = dict(previo["valores"]), set(previo["confirmadas"])
    selecciones = dict(previo["selecciones"])
    try:
        for clave, valor in (f.get("valores") or {}).items():
            valores[clave] = R.validar_valor(clave, valor)
    except ValueError as e:
        raise Error(str(e))
    for clave in f.get("quitar") or ():
        valores.pop(clave, None)
        confirmadas.discard(clave)
    for clave in f.get("confirmar") or ():
        if clave not in R.DEFINICIONES:
            raise Error(f"No existe la regla '{clave}'.")
        confirmadas.add(clave)
    for s, i in (f.get("selecciones") or {}).items():
        if s not in R.SELECCIONES:
            raise Error(f"No se puede elegir '{s}'.")
        if not i:
            selecciones.pop(s, None)
            continue
        i = int(i)
        if s in ("bisagra", "corredera"):
            h = fila("SELECT * FROM herrajes_modelos WHERE id=?", i)
            if h["tipo"] != s or not h["activo"]:
                raise Error(f"Ese herraje no es una {s} activa del catálogo.")
        else:
            m = fila("SELECT * FROM materiales WHERE id=?", i)
            esperada = "placa" if s.startswith("placa") else "canto"
            if m["categoria"] != esperada:
                raise Error(f"«{m['nombre']}» no está cargado como {esperada} en el catálogo.")
            if esperada == "placa" and not m["espesor"]:
                raise Error(f"La placa «{m['nombre']}» no tiene espesor cargado: completalo en Materiales.")
        selecciones[s] = i
    version = (previo.get("version") or 0) + 1
    return insertar("reglas_constructivas", proyecto_id=proyecto_id, version=version, nombre=str(nombre)[:100],
                    valores_json=json.dumps(valores, ensure_ascii=False),
                    confirmadas_json=json.dumps(sorted(confirmadas)),
                    selecciones_json=json.dumps(selecciones), motivo=str(motivo or "")[:300],
                    creado=datetime.now().isoformat(timespec="seconds"))


def versiones(proyecto_id=None):
    if proyecto_id is None:
        f = filas("SELECT id, version, nombre, motivo, usuario, creado FROM reglas_constructivas "
                  "WHERE proyecto_id IS NULL ORDER BY version DESC")
    else:
        f = filas("SELECT id, version, nombre, motivo, usuario, creado FROM reglas_constructivas "
                  "WHERE proyecto_id=? ORDER BY version DESC", proyecto_id)
    return f


def opciones():
    placas = filas("SELECT id, nombre, espesor, codigo, fabricante, disponible FROM materiales "
                   "WHERE categoria='placa' ORDER BY nombre")
    cantos = filas("SELECT id, nombre, canto_espesor, canto_ancho, disponible FROM materiales "
                   "WHERE categoria='canto' ORDER BY nombre")
    activos = herrajes()
    return {"placas": placas, "cantos": cantos, "bisagras": [h for h in activos if h["tipo"] == "bisagra"],
            "correderas": [h for h in activos if h["tipo"] == "corredera"]}


def vista(proyecto_id=None):
    """Lo que muestra la pantalla de reglas: cada regla con su valor, estado y origen, y las opciones."""
    v = vigentes(proyecto_id)
    return {"reglas": list(v["reglas"].values()), "grupos": R.GRUPOS, "selecciones": v["selecciones"],
            "elegidos": v["elegidos"], "avisos": v["avisos"], "version_taller": v["version_taller"],
            "version_proyecto": v["version_proyecto"], "opciones": opciones(), "versiones": versiones(proyecto_id),
            "sin_confirmar": sum(r["estado"] != "confirmada" for r in v["reglas"].values())}


def en_uso(material_id):
    """¿Lo eligen las reglas vigentes de algún proyecto o del taller? (no se puede borrar)."""
    for p in [None] + [x["id"] for x in filas("SELECT id FROM proyectos")]:
        if material_id in ultimo(p)["selecciones"].values():
            return True
    return False


# --- catálogo completo: ver, exportar e importar en JSON (formato abierto, §10) ---

COLUMNAS_PLACA = ("codigo", "nombre", "fabricante", "material", "espesor", "largo", "ancho", "acabado", "veta",
                  "precio", "disponible", "unidad")
COLUMNAS_CANTO = ("codigo", "nombre", "fabricante", "material", "canto_espesor", "canto_ancho", "precio",
                  "compatibilidad", "disponible", "unidad")


@rutas.get("")
def ver_catalogo():
    return jsonify({**opciones(), "herrajes": herrajes(activos=False)})


@rutas.get("/exportar")
def exportar():
    placas = filas("SELECT * FROM materiales WHERE categoria='placa' ORDER BY nombre")
    cantos = filas("SELECT * FROM materiales WHERE categoria='canto' ORDER BY nombre")
    return jsonify({
        "formato": FORMATO, "version": VERSION_FORMATO, "exportado": date.today().isoformat(),
        "unidades": {"espesor": "décimas de mm", "canto_espesor": "décimas de mm", "largo": "mm", "ancho": "mm",
                     "canto_ancho": "mm", "precio": "centavos"},
        "placas": [{k: p[k] for k in COLUMNAS_PLACA} for p in placas],
        "cantos": [{k: c[k] for k in COLUMNAS_CANTO} for c in cantos],
        "herrajes": [{"tipo": h["tipo"], "fabricante": h["fabricante"], "modelo": h["modelo"], "ficha": h["ficha"],
                      "accesorios": h["accesorios"], "parametros": h["parametros"], "estado": h["estado"]}
                     for h in herrajes()]})


@rutas.post("/importar")
def importar():
    """Agrega lo que no está (por código, o por nombre si no tiene código). No pisa nada de lo cargado. Los
    herrajes importados quedan sin confirmar: alguien tiene que verificar la ficha."""
    f = cuerpo()
    if f.get("formato") != FORMATO or f.get("version") != VERSION_FORMATO:
        raise Error(f"El archivo no es un catálogo de MuebleIA (formato {FORMATO}, versión {VERSION_FORMATO}).")
    existentes = filas("SELECT codigo, nombre FROM materiales")
    codigos = {m["codigo"] for m in existentes if m["codigo"]}
    nombres = {m["nombre"].lower() for m in existentes}
    nuevos = {"placas": 0, "cantos": 0, "herrajes": 0, "repetidos": 0}
    hoy = date.today().isoformat()
    try:
        for categoria, lista, columnas in (("placa", f.get("placas") or [], COLUMNAS_PLACA),
                                           ("canto", f.get("cantos") or [], COLUMNAS_CANTO)):
            for x in lista[:2000]:
                nombre = texto(x.get("nombre"), "nombre")
                codigo = str(x.get("codigo") or "").strip()[:60]
                if (codigo and codigo in codigos) or (not codigo and nombre.lower() in nombres):
                    nuevos["repetidos"] += 1
                    continue
                datos = {k: x.get(k) for k in columnas if k not in ("nombre", "codigo")}
                for k in ("espesor", "largo", "ancho", "veta", "precio", "canto_espesor", "canto_ancho"):
                    if k in datos:
                        datos[k] = int(numero(str(datos[k] or 0), 0, True))
                datos["disponible"] = 0 if datos.get("disponible") in (0, "0", False) else 1
                for k in ("fabricante", "material", "acabado", "compatibilidad"):
                    if k in datos:
                        datos[k] = str(datos[k] or "").strip()[:200]
                datos["unidad"] = str(datos.get("unidad") or ("placa" if categoria == "placa" else "metro"))[:20]
                insertar("materiales", nombre=nombre, codigo=codigo, categoria=categoria, origen="importado",
                         actualizado=hoy, **datos)
                codigos.add(codigo)
                nombres.add(nombre.lower())
                nuevos["placas" if categoria == "placa" else "cantos"] += 1
        actuales = {(h["tipo"], h["fabricante"].lower(), h["modelo"].lower()) for h in herrajes()}
        for x in (f.get("herrajes") or [])[:2000]:
            datos = _datos_herraje(x, origen="importado")
            if (datos["tipo"], datos["fabricante"].lower(), datos["modelo"].lower()) in actuales:
                nuevos["repetidos"] += 1
                continue
            insertar("herrajes_modelos", **datos)
            actuales.add((datos["tipo"], datos["fabricante"].lower(), datos["modelo"].lower()))
            nuevos["herrajes"] += 1
    except (AttributeError, TypeError) as e:
        raise Error(f"El catálogo no es válido: {e}")
    eventos.registrar(None, "catalogo", None, "catalogo_importado", {}, nuevos)
    db().commit()
    return jsonify(nuevos)
