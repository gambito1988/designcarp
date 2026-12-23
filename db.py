"""Base de datos local y conversión de números."""
import os
import re
import sqlite3
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from flask import g

BASE = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent
RECURSOS = Path(getattr(sys, "_MEIPASS", "")) if getattr(sys, "frozen", False) else BASE
# Carpeta de datos del taller (base, planos/ y copias/). Por defecto, junto al programa como
# siempre; DESIGNCARP_DATOS permite usar otra (las pruebas usan una carpeta temporal).
DATOS = Path(os.environ["DESIGNCARP_DATOS"]) if os.environ.get("DESIGNCARP_DATOS") else BASE
RUTA = DATOS / "designcarp.db"

CONFIG_INICIAL = {
    "local": "", "domicilio": "", "telefono": "", "cuit": "",
    "insumos": "500", "valor_hora": "0", "gastos_mes": "0", "horas_mes": "160",
    "margen": "3000", "modo": "venta", "impuestos": "0", "iva": "0", "desperdicio": "1500", "validez": "7", "garantia": "",
    # MuebleIA: puntaje mínimo y pesos de generar_candidatos() (ver incremental.py), ajustables sin tocar código
    "incremental_puntaje_minimo": "40", "incremental_peso_fingerprint": "50", "incremental_peso_ambiente": "15",
    "incremental_peso_tipo": "15", "incremental_peso_dimension_cerca": "7", "incremental_peso_dimension_lejos": "10",
    # OCR (muebleia/ocr): 'auto' usa Tesseract si está instalado en la PC; 'ninguno' lo desactiva
    "ocr_motor": "auto",
}


class Error(Exception):
    """Dato mal cargado: el mensaje se muestra al usuario."""


def db():
    if "db" not in g:
        g.db = sqlite3.connect(RUTA)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def filas(sql, *args):
    return [dict(r) for r in db().execute(sql, args)]


def fila(sql, *args):
    r = db().execute(sql, args).fetchone()
    if r is None:
        raise Error("No se encontró el registro.")
    return dict(r)


def insertar(tabla, **datos):
    marcas = ",".join("?" * len(datos))
    sql = f"INSERT INTO {tabla}({','.join(datos)}) VALUES({marcas})"
    return db().execute(sql, list(datos.values())).lastrowid


def actualizar(tabla, id_, **datos):
    sql = f"UPDATE {tabla} SET {','.join(k + '=?' for k in datos)} WHERE id=?"
    db().execute(sql, [*datos.values(), id_])


def config():
    return {r["clave"]: r["valor"] for r in filas("SELECT * FROM config")}


def copia_previa(con, ruta, version):
    """Copia completa de la base antes de migrarla: copias/designcarp-AAAAMMDD-HHMMSS-antes-vN.db"""
    carpeta = ruta.parent / "copias"
    carpeta.mkdir(exist_ok=True)
    base = f"designcarp-{datetime.now():%Y%m%d-%H%M%S}-antes-v{version}"
    destino, n = carpeta / f"{base}.db", 1
    while destino.exists():  # dos migraciones en el mismo segundo no se pisan
        n += 1
        destino = carpeta / f"{base}-{n}.db"
    copia = sqlite3.connect(destino)
    try:
        con.backup(copia)
    finally:
        copia.close()
    return destino


def _literal(texto):
    return "'" + str(texto).replace("'", "''") + "'"


def migrar(ruta=None, lista=None):
    """Aplica las migraciones pendientes (ver migraciones/__init__.py).

    1. Lee PRAGMA user_version (0 en bases anteriores a este sistema).
    2. Si hay pendientes y la base ya tenía datos, guarda una copia completa ANTES de tocarla.
    3. Cada migración corre en UNA transacción junto con el nuevo user_version y su registro
       en 'migraciones_aplicadas': si falla, se deshace entera y se informa el error.
    Devuelve {"antes", "despues", "copia"}. Repetirla sin pendientes no hace nada.
    """
    import migraciones
    lista = migraciones.MIGRACIONES if lista is None else lista
    migraciones.verificar(lista)
    ruta = Path(ruta or RUTA)
    ultima = lista[-1].NUMERO if lista else 0
    tenia_datos = ruta.exists() and ruta.stat().st_size > 0
    con = sqlite3.connect(ruta, isolation_level=None)  # las transacciones se manejan a mano
    try:
        antes = actual = con.execute("PRAGMA user_version").fetchone()[0]
        if antes > ultima:
            raise RuntimeError(f"La base es de una versión más nueva del programa (esquema {antes}; este "
                               f"programa conoce hasta {ultima}). Actualizá DesignCarp antes de abrirla.")
        pendientes = [m for m in lista if m.NUMERO > antes]
        copia = copia_previa(con, ruta, antes) if pendientes and tenia_datos else None
        for m in pendientes:
            cuerpo = [s.strip().rstrip(";") for s in m.sentencias(con) if s.strip()]
            cuerpo += [
                "CREATE TABLE IF NOT EXISTS migraciones_aplicadas(numero INTEGER PRIMARY KEY, "
                "descripcion TEXT NOT NULL, aplicada TEXT NOT NULL, copia TEXT NOT NULL DEFAULT '')",
                f"INSERT INTO migraciones_aplicadas VALUES({m.NUMERO}, {_literal(m.DESCRIPCION)}, "
                f"{_literal(datetime.now().isoformat(timespec='seconds'))}, {_literal(copia.name if copia else '')})",
                f"PRAGMA user_version = {m.NUMERO}",
            ]
            try:
                # executescript confirma cualquier transacción abierta antes de empezar: por eso
                # BEGIN y COMMIT van dentro del mismo script y no en llamadas separadas.
                con.executescript("BEGIN IMMEDIATE;\n" + ";\n".join(cuerpo) + ";\nCOMMIT;")
            except Exception as e:
                if con.in_transaction:
                    con.execute("ROLLBACK")
                raise RuntimeError(f"Falló la migración {m.NUMERO} ({m.DESCRIPCION}): {e}. La base quedó "
                                   f"como estaba (esquema {actual})"
                                   + (f"; además hay una copia en {copia}." if copia else ".")) from e
            actual = m.NUMERO
        return {"antes": antes, "despues": actual, "copia": copia}
    finally:
        con.close()


def iniciar():
    """Migra la base si hace falta, completa la configuración y guarda la copia diaria en 'copias'."""
    migrar()
    con = sqlite3.connect(RUTA)
    try:
        con.executemany("INSERT OR IGNORE INTO config VALUES(?,?)", CONFIG_INICIAL.items())
        con.commit()
        carpeta = RUTA.parent / "copias"
        carpeta.mkdir(exist_ok=True)
        copia = sqlite3.connect(carpeta / f"designcarp-{date.today()}.db")
        con.backup(copia)
        copia.close()
    finally:
        con.close()


def numero(texto, decimales=2, cero=False):
    """Convierte '5.000,50' en entero (500050). Rechaza formatos dudosos."""
    t = str(texto or "").strip().replace("$", "").replace(" ", "")
    parte = rf"(,\d{{1,{decimales}}})?" if decimales else ""
    if not re.fullmatch(rf"(\d{{1,3}}(\.\d{{3}})+|\d+){parte}", t):
        raise Error(f"Número no válido: '{texto}'. Usá coma para decimales, por ejemplo 5000,50.")
    n = int(Decimal(t.replace(".", "").replace(",", ".")) * 10 ** decimales)
    if n == 0 and not cero:
        raise Error("El número tiene que ser mayor que cero.")
    return n


def texto(valor, nombre):
    v = str(valor or "").strip()
    if not v:
        raise Error(f"Falta completar: {nombre}.")
    return v
