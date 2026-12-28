"""DesignCarp: presupuestos para carpintería. Ejecutar: python app.py"""
import io
import json
import os
import sqlite3
import tempfile
import threading
from datetime import date
from urllib.parse import urlsplit

import webview
from flask import Flask, abort, g, jsonify, request, send_file

from calculo import calcular, dividir
import cortes
import exportar
import muebles
import precios_ejemplo
import planos
import desarme
import incremental
import asistente
import catalogo
import gemini_panel
from db import RECURSOS, Error, actualizar, config, db, fila, filas, iniciar, insertar, numero, texto

app = Flask(__name__, static_folder=str(RECURSOS / "web"), static_url_path="")

ESTADOS = ("borrador", "enviado", "aprobado", "rechazado", "vencido")
TIPOS = ("material", "mano", "otro", "fijo")
PUERTO = 5001


@app.before_request
def solo_local():
    """Sin contraseña: se bloquean pedidos que vengan de otras páginas web."""
    if request.host.split(":")[0] not in ("127.0.0.1", "localhost"):
        abort(403)
    origen = request.headers.get("Origin")
    if request.method != "GET":
        if origen and urlsplit(origen).netloc != request.host:
            abort(403)
        if not request.is_json:
            abort(415)


@app.teardown_appcontext
def cerrar(_):
    if "db" in g:
        g.db.close()


@app.errorhandler(Error)
def mostrar_error(e):
    if "db" in g:
        g.db.rollback()
    return jsonify({"error": str(e)}), 400


def cuerpo():
    return request.get_json(silent=True) or {}


def guardar(datos):
    db().commit()
    return jsonify(datos)


def editable(pid):
    p = fila("SELECT * FROM presupuestos WHERE id=?", pid)
    if p["estado"] != "borrador":
        raise Error("Solo se puede modificar un presupuesto en borrador.")
    return p


def detalle(pid):
    p = fila("SELECT p.*, c.nombre AS cliente, c.domicilio, c.telefono FROM presupuestos p "
             "JOIN clientes c ON c.id=p.cliente_id WHERE p.id=?", pid)
    items = filas("SELECT * FROM items WHERE presupuesto_id=? ORDER BY id", pid)
    lista = filas("SELECT * FROM muebles WHERE presupuesto_id=? ORDER BY id", pid)
    for m in lista:
        m["datos"] = json.loads(m["datos"])
    for i in items:
        i["subtotal"] = dividir(i["cantidad"] * i["precio"], 1000)
    return {**p, "items": items, "muebles": lista, "total": calcular(p, items)}


@app.get("/")
def inicio():
    return app.send_static_file("index.html")


@app.get("/api/datos")
def datos():
    ids = filas("SELECT id FROM presupuestos ORDER BY id DESC")
    return jsonify({
        "config": config(),
        "clientes": filas("SELECT * FROM clientes ORDER BY nombre"),
        "materiales": filas("SELECT * FROM materiales ORDER BY nombre"),
        "presupuestos": [detalle(r["id"]) for r in ids],
        "recetas": muebles.todas(),
        "planos": filas("SELECT * FROM planos ORDER BY id DESC"),
    })


def datos_cliente(f):
    return {
        "nombre": texto(f.get("nombre"), "nombre"),
        "telefono": str(f.get("telefono") or "").strip(),
        "domicilio": str(f.get("domicilio") or "").strip(),
    }


@app.post("/api/clientes")
def cliente():
    return guardar({"id": insertar("clientes", **datos_cliente(cuerpo()))})


@app.post("/api/clientes/<int:cid>")
def editar_cliente(cid):
    fila("SELECT id FROM clientes WHERE id=?", cid)
    actualizar("clientes", cid, **datos_cliente(cuerpo()))
    return guardar({"id": cid})


@app.delete("/api/clientes/<int:cid>")
def borrar_cliente(cid):
    fila("SELECT id FROM clientes WHERE id=?", cid)
    if filas("SELECT id FROM presupuestos WHERE cliente_id=?", cid):
        raise Error("Ese cliente tiene presupuestos asociados y no se puede borrar.")
    db().execute("DELETE FROM clientes WHERE id=?", (cid,))
    return guardar({})


def datos_material(f):
    return {"origen": "",  # al editar a mano deja de ser un precio de ejemplo
            "nombre": texto(f.get("nombre"), "nombre"), "unidad": texto(f.get("unidad"), "unidad"),
            "precio": numero(f.get("precio"), cero=True), "actualizado": date.today().isoformat(),
            "espesor": numero(f.get("espesor") or "0", 1, cero=True),
            "veta": 1 if str(f.get("veta")) == "1" else 0,
            "largo": numero(f.get("largo") or "0", 0, cero=True),
            "ancho": numero(f.get("ancho") or "0", 0, cero=True),
            # catálogo (Fase 5, §10)
            "categoria": categoria_material(f.get("categoria")),
            "codigo": str(f.get("codigo") or "").strip()[:60],
            "fabricante": str(f.get("fabricante") or "").strip()[:100],
            "material": str(f.get("material") or "").strip()[:100],
            "acabado": str(f.get("acabado") or "").strip()[:100],
            "disponible": 0 if str(f.get("disponible", "1")) == "0" else 1,
            "canto_espesor": numero(f.get("canto_espesor") or "0", 1, cero=True),
            "canto_ancho": numero(f.get("canto_ancho") or "0", 0, cero=True),
            "compatibilidad": str(f.get("compatibilidad") or "").strip()[:200]}


CATALOGO_MATERIAL = ("categoria", "codigo", "fabricante", "material", "acabado", "disponible", "canto_espesor",
                     "canto_ancho", "compatibilidad")


def categoria_material(valor):
    valor = str(valor or "").strip()
    if valor not in ("", "placa", "canto", "herraje", "otro"):
        raise Error("La categoría tiene que ser placa, canto, herraje u otro.")
    return valor


@app.post("/api/materiales")
def material():
    return guardar({"id": insertar("materiales", **datos_material(cuerpo()))})


@app.post("/api/materiales/<int:mid>")
def editar_material(mid):
    fila("SELECT id FROM materiales WHERE id=?", mid)
    f = cuerpo()
    datos = datos_material(f)
    for k in CATALOGO_MATERIAL:  # lo que no llega en el pedido se conserva
        if k not in f:
            datos.pop(k)
    actualizar("materiales", mid, **datos)
    return guardar({"id": mid})


@app.post("/api/materiales/<int:mid>/precio")
def precio_material(mid):
    fila("SELECT id FROM materiales WHERE id=?", mid)
    actualizar("materiales", mid, precio=numero(cuerpo().get("precio"), cero=True),
               actualizado=date.today().isoformat(), origen="")
    return guardar({"id": mid})


@app.delete("/api/materiales/<int:mid>")
def borrar_material(mid):
    if filas("SELECT id FROM receta_lineas WHERE material_id=? OR canto_id=?", mid, mid):
        raise Error("Ese material se usa en una receta. Cambialo ahí antes de borrarlo.")
    if catalogo.en_uso(mid) or filas("SELECT id FROM herrajes_modelos WHERE material_id=? AND activo=1", mid):
        raise Error("Ese material lo eligen las reglas constructivas o un herraje del catálogo. Cambialo ahí antes "
                    "de borrarlo.")
    db().execute("DELETE FROM materiales WHERE id=?", (mid,))
    return guardar({})


@app.post("/api/precios-ejemplo")
def cargar_precios_ejemplo():
    puestos, hora = precios_ejemplo.cargar()
    if not puestos and not hora:
        raise Error("No hay nada que completar. Si faltan materiales, primero cargá la biblioteca en Recetas.")
    return guardar({"puestos": puestos, "hora": hora})


def porcentajes(f):
    """Valida ganancia, impuestos, IVA y desperdicio."""
    if f["modo"] not in ("venta", "costo"):
        raise Error("Elegí cómo se aplica la ganancia.")
    if int(f["impuestos"]) + (int(f["margen"]) if f["modo"] == "venta" else 0) >= 10000:
        raise Error("Los porcentajes sobre la venta tienen que sumar menos de 100 %.")


@app.post("/api/presupuestos/<int:pid>/ajustes")
def ajustes(pid):
    editable(pid)
    f = cuerpo()
    d = {k: numero(f.get(k), cero=True) for k in ("margen", "impuestos", "iva", "insumos", "valor_hora")}
    d["modo"] = f.get("modo")
    porcentajes(d)
    actualizar("presupuestos", pid, **d)
    db().execute("UPDATE items SET precio=? WHERE presupuesto_id=? AND tipo='mano'", (d["valor_hora"], pid))
    return guardar({})


@app.get("/api/config/backup")
def descargar_backup():
    """Genera y descarga una copia consistente de la base SQLite (para guardarla fuera del disco)."""
    temporal = None
    try:
        with tempfile.NamedTemporaryFile(prefix="designcarp-backup-", suffix=".db", delete=False) as tmp:
            temporal = tmp.name
        destino = sqlite3.connect(temporal)
        try:
            db().backup(destino)
        finally:
            destino.close()
        with open(temporal, "rb") as fh:
            datos_db = io.BytesIO(fh.read())
        nombre = f"designcarp-backup-{date.today().isoformat()}.db"
        return send_file(datos_db, as_attachment=True, download_name=nombre, mimetype="application/x-sqlite3")
    finally:
        if temporal and os.path.exists(temporal):
            os.remove(temporal)


@app.post("/api/config")
def guardar_config():
    f = {**config(), **cuerpo()}
    for clave in ("insumos", "margen", "impuestos", "iva", "desperdicio", "valor_hora", "gastos_mes"):
        if clave in cuerpo():
            f[clave] = str(numero(f[clave], cero=True))
    porcentajes(f)
    for clave in ("horas_mes", "validez"):
        if not str(f[clave]).isdigit() or int(f[clave]) == 0:
            raise Error("Horas por mes y validez tienen que ser números enteros mayores que cero.")
    if f.get("ocr_motor") not in ("auto", "ninguno"):
        raise Error("El motor de OCR tiene que ser 'auto' o 'ninguno'.")
    for clave in ("incremental_puntaje_minimo", "incremental_peso_fingerprint", "incremental_peso_ambiente",
                  "incremental_peso_tipo", "incremental_peso_dimension_cerca", "incremental_peso_dimension_lejos"):
        val = str(f.get(clave, "")).strip()
        if not val.isdigit() or not 0 <= int(val) <= 200:
            raise Error(f"El ajuste '{clave}' tiene que ser un número entero entre 0 y 200.")
    for clave, v in f.items():
        db().execute("UPDATE config SET valor=? WHERE clave=?", (str(v).strip(), clave))
    return guardar({})


@app.post("/api/presupuestos")
def presupuesto():
    f, c = cuerpo(), config()
    cid = fila("SELECT id FROM clientes WHERE id=?", f.get("cliente_id"))["id"]
    nuevo = insertar(
        "presupuestos", cliente_id=cid, fecha=date.today().isoformat(),
        descripcion=texto(f.get("descripcion"), "descripción del trabajo"),
        plazo=f.get("plazo", "").strip(), garantia=c["garantia"], validez=int(c["validez"]),
        insumos=int(c["insumos"]), valor_hora=int(c["valor_hora"]),
        fijo_hora=dividir(int(c["gastos_mes"]), int(c["horas_mes"])),
        margen=int(c["margen"]), impuestos=int(c["impuestos"]), iva=int(c["iva"]), modo=c["modo"],
        desperdicio=int(c["desperdicio"]))
    return guardar({"id": nuevo})


@app.post("/api/presupuestos/<int:pid>")
def editar_presupuesto(pid):
    p = editable(pid)
    f = cuerpo()
    cid = fila("SELECT id FROM clientes WHERE id=?", f.get("cliente_id", p["cliente_id"]))["id"]
    validez_txt = str(f.get("validez", p["validez"])).strip()
    if not validez_txt.isdigit() or int(validez_txt) == 0:
        raise Error("La validez tiene que ser un número entero mayor que cero.")
    actualizar(
        "presupuestos", pid,
        cliente_id=cid,
        descripcion=texto(f.get("descripcion", p["descripcion"]), "descripción del trabajo"),
        plazo=str(f.get("plazo", p["plazo"]) or "").strip(),
        validez=int(validez_txt),
        garantia=str(f.get("garantia", p["garantia"]) or "").strip(),
    )
    return guardar({"id": pid})


@app.delete("/api/presupuestos/<int:pid>")
def borrar_presupuesto(pid):
    editable(pid)
    db().execute("DELETE FROM presupuestos WHERE id=?", (pid,))
    return guardar({})


@app.post("/api/presupuestos/<int:pid>/items")
def item(pid):
    p, f = editable(pid), cuerpo()
    tipo = f.get("tipo")
    if tipo not in TIPOS:
        raise Error("Tipo de renglón no válido.")
    if tipo == "material":
        m = fila("SELECT * FROM materiales WHERE id=?", f.get("material_id"))
        det, unidad, precio = m["nombre"], m["unidad"], m["precio"]
    elif tipo == "mano":
        if not p["valor_hora"]:
            raise Error("Este presupuesto no tiene valor hora. Cargalo en Configuración y creá uno nuevo.")
        det, unidad, precio = texto(f.get("detalle"), "tarea"), "hora", p["valor_hora"]
    else:
        det, unidad, precio = texto(f.get("detalle"), "detalle"), "", numero(f.get("precio"))
    cantidad = numero(f.get("cantidad", "1"), 3)
    nuevo = insertar("items", presupuesto_id=pid, tipo=tipo, detalle=det, unidad=unidad,
                     cantidad=cantidad, precio=precio)
    return guardar({"id": nuevo})


@app.post("/api/items/<int:iid>/precio")
def precio_item(iid):
    editable(fila("SELECT presupuesto_id FROM items WHERE id=?", iid)["presupuesto_id"])
    actualizar("items", iid, precio=numero(cuerpo().get("precio"), cero=True))
    return guardar({"id": iid})


@app.post("/api/presupuestos/<int:pid>/actualizar-precios")
def actualizar_precios(pid):
    """Copia al presupuesto los precios actuales de Materiales. Un material sin precio no pisa nada."""
    editable(pid)
    actuales = {m["nombre"]: m["precio"] for m in filas("SELECT nombre, precio FROM materiales WHERE precio>0")}
    cambiados = 0
    for i in filas("SELECT * FROM items WHERE presupuesto_id=? AND tipo='material'", pid):
        precio = actuales.get(i["detalle"].removeprefix(cortes.AJUSTE))
        if precio and precio != i["precio"]:
            actualizar("items", i["id"], precio=precio)
            cambiados += 1
    return guardar({"cambiados": cambiados})


@app.delete("/api/items/<int:iid>")
def quitar(iid):
    editable(fila("SELECT presupuesto_id FROM items WHERE id=?", iid)["presupuesto_id"])
    db().execute("DELETE FROM items WHERE id=?", (iid,))
    return guardar({})


@app.post("/api/presupuestos/<int:pid>/estado")
def estado(pid):
    p = fila("SELECT id, estado FROM presupuestos WHERE id=?", pid)
    nuevo = cuerpo().get("estado")
    if nuevo not in ESTADOS:
        raise Error("Estado no válido.")
    if p["estado"] == "aprobado" and nuevo != "aprobado":
        # auditoría #13: lo aprobado por el cliente no se reabre; para cambiarlo se trabaja sobre una copia
        raise Error("Un presupuesto aprobado no cambia de estado: duplicalo para hacer otra versión.")
    db().execute("UPDATE presupuestos SET estado=? WHERE id=?", (nuevo, pid))
    return guardar({})


@app.post("/api/presupuestos/<int:pid>/duplicar")
def duplicar(pid):
    """Copia en borrador, con fecha de hoy, de un presupuesto con sus renglones y muebles (auditoría #13).
    Conserva los valores congelados del original (márgenes, valor hora); duplicado_de apunta al original."""
    p = fila("SELECT * FROM presupuestos WHERE id=?", pid)
    campos = {k: v for k, v in p.items() if k not in ("id", "estado", "fecha", "duplicado_de")}
    nuevo = insertar("presupuestos", **campos, estado="borrador", fecha=date.today().isoformat(), duplicado_de=pid)
    muebles = {}
    for m in filas("SELECT * FROM muebles WHERE presupuesto_id=? ORDER BY id", pid):
        muebles[m["id"]] = insertar("muebles", **{k: v for k, v in m.items() if k not in ("id", "presupuesto_id")},
                                    presupuesto_id=nuevo)
    for i in filas("SELECT * FROM items WHERE presupuesto_id=? ORDER BY id", pid):
        insertar("items", **{k: v for k, v in i.items() if k not in ("id", "presupuesto_id", "mueble_id")},
                 presupuesto_id=nuevo, mueble_id=muebles.get(i["mueble_id"]))
    return guardar({"id": nuevo})


def plano_de_cortes(p):
    return cortes.del_presupuesto(p["muebles"], p["items"], *cortes.parametros(request.args))


@app.get("/api/presupuestos/<int:pid>/cortes")
def ver_cortes(pid):
    return jsonify(plano_de_cortes(detalle(pid)))


@app.post("/api/presupuestos/<int:pid>/placas-enteras")
def placas_enteras(pid):
    editable(pid)
    if cuerpo().get("quitar"):
        cortes.quitar_ajuste(pid)
        return guardar({})
    p = detalle(pid)
    return guardar({"agregados": cortes.cobrar_enteras(
        pid, cortes.del_presupuesto(p["muebles"], p["items"], *cortes.parametros(cuerpo())), p["items"])})


@app.get("/api/presupuestos/<int:pid>/excel")
def excel(pid):
    p = detalle(pid)
    return send_file(exportar.libro(p, plano_de_cortes(p)), as_attachment=True,
                     download_name=f"presupuesto-{pid}.xlsx")


app.register_blueprint(muebles.rutas)
app.register_blueprint(planos.rutas)
app.register_blueprint(desarme.rutas)
app.register_blueprint(incremental.rutas)
app.register_blueprint(catalogo.rutas)
app.register_blueprint(asistente.rutas)
app.register_blueprint(gemini_panel.rutas)
app.config["MAX_CONTENT_LENGTH"] = 30 * 1024 * 1024


def pantalla_de_error(mensaje):
    """Página que se muestra en la ventana cuando la base no se puede abrir (por ejemplo, porque es
    de una versión más nueva del programa). Sin esto la ventana nunca aparecía y no se veía el motivo."""
    from html import escape
    return ("<!doctype html><meta charset='utf-8'><title>DesignCarp</title>"
            "<body style='font-family:system-ui;max-width:42rem;margin:3rem auto;line-height:1.5'>"
            "<h1>DesignCarp no pudo abrir la base de datos</h1>"
            f"<p>{escape(mensaje)}</p>"
            "<p>No se modificó nada. Las copias de seguridad están en la carpeta <code>copias</code>.</p></body>")


if __name__ == "__main__":
    try:
        iniciar()
    except Exception as e:  # cualquier falla al abrir o migrar la base se muestra, nunca se oculta
        webview.create_window("DesignCarp", html=pantalla_de_error(str(e)), width=800, height=400)
        webview.start()
        raise SystemExit(1)
    threading.Thread(
        target=lambda: app.run(host="127.0.0.1", port=PUERTO, use_reloader=False, threaded=True),
        daemon=True,
    ).start()
    webview.create_window("DesignCarp", f"http://127.0.0.1:{PUERTO}", width=1280, height=800, min_size=(900, 600))
    webview.start()
