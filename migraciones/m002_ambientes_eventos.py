"""Fase 1: ambientes, formato original de cada documento y registro de cambios.

- ambientes: espacios físicos de una obra (cocina, dormitorio principal...). El nombre es único
  dentro del proyecto sin distinguir mayúsculas. Un mueble puede quedar asignado a uno.
- documentos.formato_original: 'pdf', 'png' o 'jpg'. Las imágenes se guardan tal cual llegaron,
  junto con un PDF de una página derivado de ellas, que es el que se procesa.
- eventos_cambio: historial de altas, cambios de estado y decisiones humanas de cada proyecto.
  Solo se agregan filas: los triggers impiden modificarlas o borrarlas.
- Triggers de inmutabilidad: un documento no se borra, y su contenido (hash, tamaño, nombre,
  archivo) no se modifica. Solo pueden cambiar su estado y su cadena de versiones.

Los documentos que ya existían eran todos PDF (la sección Proyectos solo aceptaba PDF), por eso
el valor por defecto es 'pdf'.
"""
NUMERO = 2
DESCRIPCION = "Ambientes, formato original de documentos y registro de cambios"


def sentencias(con):
    return [
        """CREATE TABLE ambientes(
             id INTEGER PRIMARY KEY, proyecto_id INTEGER NOT NULL REFERENCES proyectos,
             nombre TEXT NOT NULL, codigo_ubicacion TEXT NOT NULL DEFAULT '', creado TEXT NOT NULL,
             UNIQUE(proyecto_id, nombre COLLATE NOCASE))""",
        "ALTER TABLE muebles_instancias ADD COLUMN ambiente_id INTEGER REFERENCES ambientes",
        "ALTER TABLE documentos ADD COLUMN formato_original TEXT NOT NULL DEFAULT 'pdf'",
        """CREATE TABLE eventos_cambio(
             id INTEGER PRIMARY KEY, proyecto_id INTEGER REFERENCES proyectos,
             entidad TEXT NOT NULL, entidad_id INTEGER, tipo TEXT NOT NULL,
             antes_json TEXT NOT NULL DEFAULT '{}', despues_json TEXT NOT NULL DEFAULT '{}',
             usuario TEXT NOT NULL DEFAULT 'local', creado TEXT NOT NULL)""",
        "CREATE INDEX idx_eventos_proyecto ON eventos_cambio(proyecto_id, id)",
        """CREATE TRIGGER eventos_sin_cambios BEFORE UPDATE ON eventos_cambio
           BEGIN SELECT RAISE(ABORT, 'El historial de cambios no se modifica.'); END""",
        """CREATE TRIGGER eventos_sin_borrado BEFORE DELETE ON eventos_cambio
           BEGIN SELECT RAISE(ABORT, 'El historial de cambios no se borra.'); END""",
        """CREATE TRIGGER documentos_sin_borrado BEFORE DELETE ON documentos
           BEGIN SELECT RAISE(ABORT, 'Los documentos originales no se borran.'); END""",
        """CREATE TRIGGER documentos_inmutables
           BEFORE UPDATE OF proyecto_id, plano_id_legacy, nombre_original, hash_sha256, tamano_bytes,
                            version_documento, formato_original, subido ON documentos
           BEGIN SELECT RAISE(ABORT, 'El contenido de un documento original no se modifica.'); END""",
    ]
