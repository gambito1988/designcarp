"""Base de datos local y conversión de números."""
import re
import sqlite3
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

from flask import g

BASE = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent
RECURSOS = Path(getattr(sys, "_MEIPASS", "")) if getattr(sys, "frozen", False) else BASE
RUTA = BASE / "designcarp.db"

CONFIG_INICIAL = {
    "local": "", "domicilio": "", "telefono": "", "cuit": "",
    "insumos": "500", "valor_hora": "0", "gastos_mes": "0", "horas_mes": "160",
    "margen": "3000", "modo": "venta", "impuestos": "0", "iva": "0", "desperdicio": "1500", "validez": "7", "garantia": "",
    # MuebleIA: puntaje mínimo y pesos de generar_candidatos() (ver incremental.py), ajustables sin tocar código
    "incremental_puntaje_minimo": "40", "incremental_peso_fingerprint": "50", "incremental_peso_ambiente": "15",
    "incremental_peso_tipo": "15", "incremental_peso_dimension_cerca": "7", "incremental_peso_dimension_lejos": "10",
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


COLUMNAS = {
    "materiales": {"espesor": "INTEGER NOT NULL DEFAULT 0", "largo": "INTEGER NOT NULL DEFAULT 0",
                   "ancho": "INTEGER NOT NULL DEFAULT 0", "veta": "INTEGER NOT NULL DEFAULT 0",
                   "origen": "TEXT NOT NULL DEFAULT ''"},
    "presupuestos": {"iva": "INTEGER NOT NULL DEFAULT 0", "modo": "TEXT NOT NULL DEFAULT 'venta'",
                     "desperdicio": "INTEGER NOT NULL DEFAULT 1500"},
    "items": {"mueble_id": "INTEGER REFERENCES muebles ON DELETE CASCADE"},
    "muebles": {"instancia_id": "INTEGER REFERENCES muebles_instancias"},
}


def iniciar():
    """Crea las tablas y guarda una copia diaria en la carpeta 'copias'."""
    con = sqlite3.connect(RUTA)
    con.executescript((RECURSOS / "schema.sql").read_text(encoding="utf-8"))
    for tabla, nuevas in COLUMNAS.items():  # actualiza bases creadas con la versión anterior
        existentes = {r[1] for r in con.execute(f"PRAGMA table_info({tabla})")}
        for nombre, tipo in nuevas.items():
            if nombre not in existentes:
                con.execute(f"ALTER TABLE {tabla} ADD COLUMN {nombre} {tipo}")
    con.executemany("INSERT OR IGNORE INTO config VALUES(?,?)", CONFIG_INICIAL.items())
    con.commit()
    carpeta = RUTA.parent / "copias"
    carpeta.mkdir(exist_ok=True)
    copia = sqlite3.connect(carpeta / f"designcarp-{date.today()}.db")
    con.backup(copia)
    copia.close()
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
