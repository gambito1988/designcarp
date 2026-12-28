"""Persistencia de interpretaciones de Gemini Vision y decisiones humanas de revisión.

- gemini_interpretaciones: propuesta cruda devuelta por Google Gemini para un archivo puntual
  o un documento existente de un proyecto. Inmutable (no se modifica ni se borra).
- gemini_revisiones: decisiones humanas (confirmar, corregir o descartar) por campo propuesto.
  Solo se agregan filas: la propuesta original de IA nunca se sobrescribe y la vigente de cada
  campo es la última fila.
"""
NUMERO = 10
DESCRIPCION = "Interpretaciones persistidas de Gemini Vision y revisión humana por campo"


def sentencias(con):
    return [
        """CREATE TABLE gemini_interpretaciones(
             id INTEGER PRIMARY KEY,
             proyecto_id INTEGER NOT NULL REFERENCES proyectos,
             documento_id INTEGER REFERENCES documentos,
             nombre_archivo TEXT NOT NULL,
             hash_sha256 TEXT NOT NULL,
             proveedor TEXT NOT NULL DEFAULT 'gemini',
             modelo TEXT NOT NULL,
             interpretacion_json TEXT NOT NULL,
             medidas_pendientes_json TEXT NOT NULL,
             comparacion_json TEXT NOT NULL DEFAULT '{}',
             usuario TEXT NOT NULL,
             creado TEXT NOT NULL)""",
        "CREATE INDEX idx_gemini_interp_proyecto ON gemini_interpretaciones(proyecto_id, id)",
        "CREATE INDEX idx_gemini_interp_documento ON gemini_interpretaciones(documento_id)",
        """CREATE TRIGGER gemini_interp_inmutable
           BEFORE UPDATE ON gemini_interpretaciones
           BEGIN SELECT RAISE(ABORT, 'Una interpretación de Gemini no se modifica.'); END""",
        """CREATE TRIGGER gemini_interp_sin_borrado
           BEFORE DELETE ON gemini_interpretaciones
           BEGIN SELECT RAISE(ABORT, 'Una interpretación de Gemini no se borra.'); END""",
        """CREATE TABLE gemini_revisiones(
             id INTEGER PRIMARY KEY,
             interpretacion_id INTEGER NOT NULL REFERENCES gemini_interpretaciones,
             campo TEXT NOT NULL,
             valor_ia_mm REAL,
             decision TEXT NOT NULL CHECK(decision IN ('confirmar','corregir','descartar')),
             valor_confirmado_mm REAL,
             motivo TEXT NOT NULL DEFAULT '',
             usuario TEXT NOT NULL,
             creado TEXT NOT NULL)""",
        "CREATE INDEX idx_gemini_rev_interp ON gemini_revisiones(interpretacion_id, campo, id)",
        """CREATE TRIGGER gemini_rev_inmutable
           BEFORE UPDATE ON gemini_revisiones
           BEGIN SELECT RAISE(ABORT, 'Una revisión humana no se modifica: se registra otra.'); END""",
        """CREATE TRIGGER gemini_rev_sin_borrado
           BEFORE DELETE ON gemini_revisiones
           BEGIN SELECT RAISE(ABORT, 'Una revisión humana no se borra.'); END""",
    ]
