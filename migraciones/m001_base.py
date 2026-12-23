"""Línea base: el esquema tal como lo dejaba db.iniciar() hasta el commit 098dfdb.

Es idempotente a propósito: las bases que ya existen tienen user_version=0 aunque estén
completas (antes no se numeraba el esquema), así que esta migración tiene que poder correr
sobre una base vacía, sobre una base de la primera versión de DesignCarp y sobre una base
actual, dejando las tres iguales y sin tocar los datos.

No es reversible: para volver atrás se restaura la copia que db.migrar() guarda antes.
"""
from db import RECURSOS

NUMERO = 1
DESCRIPCION = "Esquema base (schema.sql) y columnas agregadas por versiones anteriores"

# columnas que versiones anteriores agregaban con ALTER TABLE (antes en db.COLUMNAS)
COLUMNAS = {
    "materiales": {"espesor": "INTEGER NOT NULL DEFAULT 0", "largo": "INTEGER NOT NULL DEFAULT 0",
                   "ancho": "INTEGER NOT NULL DEFAULT 0", "veta": "INTEGER NOT NULL DEFAULT 0",
                   "origen": "TEXT NOT NULL DEFAULT ''"},
    "presupuestos": {"iva": "INTEGER NOT NULL DEFAULT 0", "modo": "TEXT NOT NULL DEFAULT 'venta'",
                     "desperdicio": "INTEGER NOT NULL DEFAULT 1500"},
    "items": {"mueble_id": "INTEGER REFERENCES muebles ON DELETE CASCADE"},
    "muebles": {"instancia_id": "INTEGER REFERENCES muebles_instancias"},
}


def sentencias(con):
    salida = [(RECURSOS / "schema.sql").read_text(encoding="utf-8")]
    for tabla, nuevas in COLUMNAS.items():
        # En una base vacía la tabla todavía no existe: la crea schema.sql SIN estas columnas,
        # así que hay que agregarlas todas. Por eso schema.sql queda congelado como línea base:
        # cualquier cambio de esquema futuro va en una migración nueva, no ahí.
        existentes = {r[1] for r in con.execute(f"PRAGMA table_info({tabla})")}
        salida += [f"ALTER TABLE {tabla} ADD COLUMN {nombre} {tipo}"
                   for nombre, tipo in nuevas.items() if nombre not in existentes]
    return salida
