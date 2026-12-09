"""Rutas de recetas y de muebles dentro de un presupuesto."""
import json

from flask import Blueprint, jsonify, request

import biblioteca
import cortes
from db import Error, actualizar, db, fila, filas, insertar, numero, texto
from recetas import VARIABLES, despiezar, evaluar

rutas = Blueprint("muebles", __name__, url_prefix="/api")

# campo -> (variable de fórmula, decimales, admite cero)
MEDIDAS = {"ancho": ("A", 0, False), "alto": ("H", 0, False), "prof": ("P", 0, False),
           "espesor": ("E", 1, False), "zocalo": ("Z", 0, True), "luz": ("L", 1, True),
           "puertas": ("NP", 0, True), "estantes": ("NE", 0, True), "cajones": ("NC", 0, True)}


def cuerpo():
    return request.get_json(silent=True) or {}


def guardar(datos):
    db().commit()
    return jsonify(datos)


def todas():
    recetas = filas("SELECT * FROM recetas ORDER BY nombre")
    for r in recetas:
        r["lineas"] = filas("SELECT * FROM receta_lineas WHERE receta_id=? ORDER BY id", r["id"])
    return recetas


def medidas(f):
    return {c: numero(f.get(c) or ("0" if cero else ""), d, cero) for c, (_, d, cero) in MEDIDAS.items()}


def variables(m):
    return {v: m[c] / 10 ** d for c, (v, d, _) in MEDIDAS.items()}


def datos_receta(f):
    return {"nombre": texto(f.get("nombre"), "nombre"), "horas": numero(f.get("horas") or "0", 3, True),
            **medidas(f)}


@rutas.post("/recetas")
def crear():
    return guardar({"id": insertar("recetas", **datos_receta(cuerpo()))})


@rutas.post("/recetas/<int:rid>")
def modificar(rid):
    fila("SELECT id FROM recetas WHERE id=?", rid)
    actualizar("recetas", rid, **datos_receta(cuerpo()))
    return guardar({"id": rid})


@rutas.post("/recetas/<int:rid>/duplicar")
def duplicar(rid):
    r = fila("SELECT * FROM recetas WHERE id=?", rid)
    del r["id"]
    r["nombre"] += " (copia)"
    nuevo = insertar("recetas", **r)
    for ln in filas("SELECT * FROM receta_lineas WHERE receta_id=? ORDER BY id", rid):
        del ln["id"]
        insertar("receta_lineas", **{**ln, "receta_id": nuevo})
    return guardar({"id": nuevo})


@rutas.delete("/recetas/<int:rid>")
def borrar(rid):
    db().execute("DELETE FROM recetas WHERE id=?", (rid,))
    return guardar({})


def datos_linea(f, receta):
    tipo = f.get("tipo")
    if tipo not in ("pieza", "herraje", "superficie"):
        raise Error("Tipo de línea no válido.")
    d = {"tipo": tipo, "nombre": texto(f.get("nombre"), "nombre"),
         "material_id": fila("SELECT id FROM materiales WHERE id=?", f.get("material_id"))["id"],
         "cantidad": texto(f.get("cantidad"), "cantidad"), "largo": "", "ancho": "",
         "canto_id": None, "canto_largos": 0, "canto_anchos": 0}
    v = variables(receta)
    evaluar(d["cantidad"], v)
    if tipo != "herraje":
        for c in ("largo", "ancho"):
            d[c] = texto(f.get(c), c)
            evaluar(d[c], v)
    if tipo == "pieza":
        if f.get("canto_id"):
            d["canto_id"] = fila("SELECT id FROM materiales WHERE id=?", f["canto_id"])["id"]
        for c in ("canto_largos", "canto_anchos"):
            if str(f.get(c, "0")) not in ("0", "1", "2"):
                raise Error("Los lados con tapacanto van de 0 a 2.")
            d[c] = int(f.get(c, 0))
        if (d["canto_largos"] or d["canto_anchos"]) and not d["canto_id"]:
            raise Error("Elegí el tapacanto.")
    return d


@rutas.post("/recetas/<int:rid>/lineas")
def agregar_linea(rid):
    r = fila("SELECT * FROM recetas WHERE id=?", rid)
    return guardar({"id": insertar("receta_lineas", receta_id=rid, **datos_linea(cuerpo(), r))})


@rutas.post("/lineas/<int:lid>")
def modificar_linea(lid):
    ln = fila("SELECT receta_id FROM receta_lineas WHERE id=?", lid)
    r = fila("SELECT * FROM recetas WHERE id=?", ln["receta_id"])
    actualizar("receta_lineas", lid, **datos_linea(cuerpo(), r))
    return guardar({"id": lid})


@rutas.delete("/lineas/<int:lid>")
def borrar_linea(lid):
    db().execute("DELETE FROM receta_lineas WHERE id=?", (lid,))
    return guardar({})


def borrador(pid):
    p = fila("SELECT * FROM presupuestos WHERE id=?", pid)
    if p["estado"] != "borrador":
        raise Error("Solo se puede modificar un presupuesto en borrador.")
    return p


@rutas.post("/presupuestos/<int:pid>/muebles")
def agregar_mueble(pid):
    p, f = borrador(pid), cuerpo()
    r = fila("SELECT * FROM recetas WHERE id=?", f.get("receta_id"))
    lineas = filas("SELECT * FROM receta_lineas WHERE receta_id=? ORDER BY id", r["id"])
    if not lineas:
        raise Error("La receta no tiene piezas ni herrajes.")
    # reemplazo de materiales solo para este mueble: campos 'cambio_<id original>'
    cambios = {int(k[7:]): int(v) for k, v in f.items() if k.startswith("cambio_") and v}
    for ln in lineas:
        for c in ("material_id", "canto_id"):
            ln[c] = cambios.get(ln[c], ln[c])
    materiales = {m["id"]: m for m in filas("SELECT * FROM materiales")}
    exigir_precios(lineas, materiales)
    m = medidas(f)
    unidades = numero(f.get("unidades") or "1", 0)
    horas = numero(f.get("horas") or "0", 3, True)
    mid = guardar_mueble(p, lineas, materiales, variables(m), texto(f.get("nombre"), "nombre del mueble"), unidades,
                         horas, r["id"], {"medidas": m, "cambios": cambios}, f.get("reemplaza"))
    return guardar({"id": mid})


def exigir_precios(lineas, materiales):
    usados = {ln[c] for ln in lineas for c in ("material_id", "canto_id") if ln[c]}
    if not usados <= materiales.keys():
        raise Error("Hay un material que no existe.")
    sin_precio = [materiales[i]["nombre"] for i in usados if not materiales[i]["precio"]]
    if sin_precio:
        raise Error("Falta el precio de: " + ", ".join(sorted(sin_precio)) + ".")


def guardar_mueble(p, lineas, materiales, v, nombre, unidades, horas, receta_id, datos, reemplaza=None):
    """Despieza, guarda el mueble y agrega sus renglones al presupuesto."""
    exigir_precios(lineas, materiales)
    if horas and not p["valor_hora"]:
        raise Error("Falta el valor hora: cargalo en 'Ganancia, IVA y valor hora'.")
    pid = p["id"]
    piezas, consumos = despiezar(v, lineas, materiales, unidades, p["desperdicio"])
    cortes.quitar_ajuste(pid)
    if reemplaza:
        db().execute("DELETE FROM muebles WHERE id=? AND presupuesto_id=?", (reemplaza, pid))
    mid = insertar("muebles", presupuesto_id=pid, nombre=nombre, unidades=unidades, receta_id=receta_id,
                   datos=json.dumps({**datos, "horas": horas, "piezas": piezas}))
    for material_id, cantidad in consumos.items():
        mat = materiales[material_id]
        insertar("items", presupuesto_id=pid, mueble_id=mid, tipo="material", detalle=mat["nombre"],
                 unidad=mat["unidad"], cantidad=cantidad, precio=mat["precio"])
    if horas:
        insertar("items", presupuesto_id=pid, mueble_id=mid, tipo="mano", detalle=f"Mano de obra: {nombre}",
                 unidad="hora", cantidad=horas * unidades, precio=p["valor_hora"])
    return mid


@rutas.delete("/muebles/<int:mid>")
def quitar_mueble(mid):
    pid = fila("SELECT presupuesto_id FROM muebles WHERE id=?", mid)["presupuesto_id"]
    borrador(pid)
    cortes.quitar_ajuste(pid)
    db().execute("DELETE FROM muebles WHERE id=?", (mid,))
    return guardar({})


@rutas.post("/biblioteca")
def cargar_biblioteca():
    nuevas = biblioteca.cargar()
    if not nuevas:
        raise Error("La biblioteca ya está cargada.")
    return guardar({"nuevas": nuevas})


@rutas.post("/ejemplo")
def ejemplo():
    """Crea una receta de placard para editar. Los materiales quedan sin precio."""
    if filas("SELECT id FROM recetas WHERE nombre='Ejemplo: placard'"):
        raise Error("El ejemplo ya está cargado.")

    def mat(nombre, unidad, espesor=0, largo=0, ancho=0):
        return insertar("materiales", nombre=nombre, unidad=unidad, precio=0, actualizado="2026-01-01",
                        espesor=espesor, largo=largo, ancho=ancho)

    placa = mat("Melamina 18 mm (ejemplo)", "placa", 180, 2750, 1830)
    fondo = mat("Fondo 3 mm (ejemplo)", "placa", 30, 2750, 1830)
    canto = mat("Tapacanto PVC (ejemplo)", "metro")
    bisagra = mat("Bisagra (ejemplo)", "unidad")
    corredera = mat("Corredera (ejemplo)", "juego")
    rid = insertar("recetas", nombre="Ejemplo: placard", ancho=1000, alto=2350, prof=600, espesor=180,
                   zocalo=50, luz=30, puertas=2, estantes=3, cajones=3, horas=10000)
    piezas = [("Lateral", "2", "H", "P", 1, 0), ("Techo y piso", "2", "A-2*E", "P", 1, 0),
              ("Estante", "NE", "A-2*E", "P-20", 1, 0), ("Puerta", "NP", "H-Z-L", "A/NP-L", 2, 2),
              ("Frente de cajón", "NC", "A-2*E-L", "200", 2, 2),
              ("Lateral de cajón", "2*NC", "500", "150", 1, 0),
              ("Contrafrente y trasera de cajón", "2*NC", "A-4*E-26", "150", 1, 0)]
    for nombre, cant, largo, ancho, cl, ca in piezas:
        insertar("receta_lineas", receta_id=rid, tipo="pieza", nombre=nombre, material_id=placa, cantidad=cant,
                 largo=largo, ancho=ancho, canto_id=canto, canto_largos=cl, canto_anchos=ca)
    for nombre, mid, cant, largo, ancho in [("Fondo", fondo, "1", "H-Z", "A"),
                                            ("Fondo de cajón", fondo, "NC", "A-4*E-26", "500")]:
        insertar("receta_lineas", receta_id=rid, tipo="pieza", nombre=nombre, material_id=mid, cantidad=cant,
                 largo=largo, ancho=ancho)
    for nombre, mid, cant in [("Bisagras", bisagra, "4*NP"), ("Correderas", corredera, "NC")]:
        insertar("receta_lineas", receta_id=rid, tipo="herraje", nombre=nombre, material_id=mid, cantidad=cant)
    return guardar({"id": rid})
