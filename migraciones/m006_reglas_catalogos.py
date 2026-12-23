"""Fase 5: reglas constructivas versionadas y catálogos de placas, cantos y herrajes (§10, §11).

- materiales: datos de catálogo (categoría placa/canto/herraje/otro, código, fabricante, material, acabado,
  disponibilidad; espesor y ancho del canto; compatibilidad). Se marca la categoría solo donde no hay duda:
  unidad 'placa' -> placa; nombre que empieza con 'Tapacanto' -> canto. El resto queda sin categoría.
- herrajes_modelos: modelo de herraje con su ficha técnica (parámetros en JSON). Lo cargado no se modifica
  (trigger): para corregirlo se carga una versión nueva que reemplaza a la anterior. Solo pueden cambiar
  estado (sin_confirmar -> confirmado), activo y el material de precio vinculado.
- reglas_constructivas: ConstructionRuleSet versionado, del taller (proyecto_id NULL) o de un proyecto.
  Cada guardado es una versión nueva; ninguna se modifica ni se borra (triggers).
- Los perfiles constructivos que ya existían pasan a ser versiones de reglas del proyecto, con sus cuatro
  valores como confirmados (los cargó una persona). La tabla perfiles_constructivos se conserva.
- recetas_versiones.reglas_id: con qué versión de reglas se calculó cada despiece.
- recetas.familia: familia paramétrica (§10) de las recetas de la biblioteca, por su nombre exacto.
"""
import json

NUMERO = 6
DESCRIPCION = "Reglas constructivas versionadas y catálogos de placas, cantos y herrajes"

# Nombres exactos de biblioteca.py al momento de esta migración -> familia (§10). Los demás quedan sin familia.
FAMILIAS = {
    "Cocina: bajo mesada con puertas": "bajo_mesada", "Cocina: bajo bacha": "bajo_mesada",
    "Cocina: cajonera bajo mesada": "bajo_mesada", "Cocina: bajo mesada para horno": "bajo_mesada",
    "Cocina: alacena": "alacena", "Cocina: alacena rebatible": "alacena", "Cocina: alacena abierta": "alacena",
    "Cocina: alacena con puertas de vidrio": "alacena", "Cocina: alacena porta microondas": "alacena",
    "Cocina: despensero": "guardado", "Placard: cuerpo para colgar": "placard",
    "Placard: cuerpo con estantes y cajones": "placard", "Placard: baulera superior": "placard",
    "Placard: bandeja extraíble": "placard", "Placard: cajones interiores con suplementos": "placard",
    "Placard: frente de puertas corredizas": "placard", "Placard: vestidor abierto": "vestidor",
    "Baño: vanitory colgante con cajones": "vanitory", "Dormitorio: cómoda": "guardado",
    "Living: biblioteca": "biblioteca", "Living: mueble de TV": "guardado", "Escritorio simple": "escritorio",
    "Cajonera: interior de placard de 5 cajones": "guardado", "Cajonera: de escritorio con ruedas": "escritorio",
    "Comedor: banco con guardado (tramo)": "guardado",
}


def _literal(v):
    """Valor como literal SQL (el ejecutor corre texto en un único script, sin parámetros)."""
    if v is None:
        return "NULL"
    if isinstance(v, (int, float)):
        return repr(v)
    return "'" + str(v).replace("'", "''") + "'"


def sentencias(con):
    salida = [
        "ALTER TABLE materiales ADD COLUMN categoria TEXT NOT NULL DEFAULT '' "
        "CHECK(categoria IN ('', 'placa', 'canto', 'herraje', 'otro'))",
        "ALTER TABLE materiales ADD COLUMN codigo TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE materiales ADD COLUMN fabricante TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE materiales ADD COLUMN material TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE materiales ADD COLUMN acabado TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE materiales ADD COLUMN disponible INTEGER NOT NULL DEFAULT 1 CHECK(disponible IN (0, 1))",
        "ALTER TABLE materiales ADD COLUMN canto_espesor INTEGER NOT NULL DEFAULT 0",  # décimas de mm
        "ALTER TABLE materiales ADD COLUMN canto_ancho INTEGER NOT NULL DEFAULT 0",  # mm
        "ALTER TABLE materiales ADD COLUMN compatibilidad TEXT NOT NULL DEFAULT ''",
        "UPDATE materiales SET categoria='placa' WHERE unidad='placa'",
        "UPDATE materiales SET categoria='canto' WHERE categoria='' AND nombre LIKE 'Tapacanto%'",
        """CREATE TABLE herrajes_modelos(
             id INTEGER PRIMARY KEY,
             tipo TEXT NOT NULL CHECK(tipo IN ('bisagra','corredera','otro')),
             fabricante TEXT NOT NULL DEFAULT '', modelo TEXT NOT NULL,
             material_id INTEGER REFERENCES materiales ON DELETE SET NULL,
             ficha TEXT NOT NULL DEFAULT '', parametros_json TEXT NOT NULL DEFAULT '{}',
             accesorios TEXT NOT NULL DEFAULT '',
             estado TEXT NOT NULL DEFAULT 'sin_confirmar' CHECK(estado IN ('sin_confirmar','confirmado')),
             origen TEXT NOT NULL DEFAULT 'usuario' CHECK(origen IN ('usuario','importado')),
             activo INTEGER NOT NULL DEFAULT 1 CHECK(activo IN (0, 1)),
             reemplaza_id INTEGER REFERENCES herrajes_modelos,
             creado TEXT NOT NULL)""",
        """CREATE TRIGGER herrajes_ficha_inmutable
           BEFORE UPDATE OF tipo, fabricante, modelo, ficha, parametros_json, accesorios, origen, reemplaza_id,
                            creado ON herrajes_modelos
           BEGIN SELECT RAISE(ABORT, 'La ficha de un herraje no se modifica: cargá una versión nueva.'); END""",
        """CREATE TRIGGER herrajes_sin_borrado BEFORE DELETE ON herrajes_modelos
           BEGIN SELECT RAISE(ABORT, 'Un modelo de herraje no se borra: se desactiva.'); END""",
        """CREATE TABLE reglas_constructivas(
             id INTEGER PRIMARY KEY,
             proyecto_id INTEGER REFERENCES proyectos,
             version INTEGER NOT NULL,
             nombre TEXT NOT NULL DEFAULT '',
             valores_json TEXT NOT NULL DEFAULT '{}',
             confirmadas_json TEXT NOT NULL DEFAULT '[]',
             selecciones_json TEXT NOT NULL DEFAULT '{}',
             motivo TEXT NOT NULL DEFAULT '',
             usuario TEXT NOT NULL DEFAULT 'local',
             creado TEXT NOT NULL)""",
        "CREATE UNIQUE INDEX idx_reglas_version ON reglas_constructivas(COALESCE(proyecto_id, 0), version)",
        """CREATE TRIGGER reglas_sin_cambios BEFORE UPDATE ON reglas_constructivas
           BEGIN SELECT RAISE(ABORT, 'Una versión de reglas no se modifica: se guarda una nueva.'); END""",
        """CREATE TRIGGER reglas_sin_borrado BEFORE DELETE ON reglas_constructivas
           BEGIN SELECT RAISE(ABORT, 'Una versión de reglas no se borra.'); END""",
        "ALTER TABLE recetas_versiones ADD COLUMN reglas_id INTEGER REFERENCES reglas_constructivas",
        "ALTER TABLE recetas ADD COLUMN familia TEXT NOT NULL DEFAULT ''",
    ]
    for nombre, familia in FAMILIAS.items():
        salida.append(f"UPDATE recetas SET familia={_literal(familia)} WHERE nombre={_literal(nombre)}")
    versiones = {}
    cursor = con.execute("SELECT id, proyecto_id, nombre, espesor, luz, retiro, fondo, creado "
                         "FROM perfiles_constructivos ORDER BY id")
    columnas = [d[0] for d in cursor.description]
    for fila in cursor.fetchall():
        p = dict(zip(columnas, fila))
        versiones[p["proyecto_id"]] = versiones.get(p["proyecto_id"], 0) + 1
        valores = {"espesor": p["espesor"], "luz": p["luz"], "retiro": p["retiro"], "fondo": p["fondo"] / 10}
        datos = (p["proyecto_id"], versiones[p["proyecto_id"]], p["nombre"], json.dumps(valores),
                 f"migrado del perfil constructivo {p['id']}", p["creado"])
        salida.append("INSERT INTO reglas_constructivas(proyecto_id, version, nombre, valores_json, motivo, creado) "
                      "VALUES (" + ", ".join(map(_literal, datos)) + ")")
    return salida
