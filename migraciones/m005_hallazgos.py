"""Fase 4: reconocimiento incremental (§8): hallazgos con estado, páginas releídas y vínculos trazables.

- paginas.version_motor: con qué versión del motor se leyó la página. Una página leída con otra versión
  se vuelve a leer al procesar (auditoría #22). Las páginas procesadas antes quedan con '' (se releen).
- observaciones.vigente y vistas.vigente: al releer una página, lo leído antes NO se borra: queda con
  vigente=0, y la lectura nueva se agrega. Así se conserva la evidencia original (§6.2 paso 9).
- hallazgos: cada mueble candidato que aparece al procesar un documento, con su estado de §8.1
  (NEW, MATCHED_EXISTING, POSSIBLE_DUPLICATE, MODIFIED, CONFLICT, UNRESOLVED), sus atributos, los
  muebles con los que se comparó (puntaje, evidencias a favor y en contra, diferencias) y la decisión de
  una persona (§8.2 paso 20).
- hallazgos_vistas: las vistas que forman cada hallazgo.
- vistas_instancias.hallazgo_id: el hallazgo que creó el vínculo entre un mueble y una vista.
"""
NUMERO = 5
DESCRIPCION = "Reconocimiento incremental: hallazgos con estado, releer páginas y vínculos trazables"

ESTADOS = "'NEW','MATCHED_EXISTING','POSSIBLE_DUPLICATE','MODIFIED','CONFLICT','UNRESOLVED'"


def sentencias(con):
    return [
        "ALTER TABLE paginas ADD COLUMN version_motor TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE observaciones ADD COLUMN vigente INTEGER NOT NULL DEFAULT 1 CHECK(vigente IN (0, 1))",
        "ALTER TABLE vistas ADD COLUMN vigente INTEGER NOT NULL DEFAULT 1 CHECK(vigente IN (0, 1))",
        f"""CREATE TABLE hallazgos(
             id INTEGER PRIMARY KEY,
             proyecto_id INTEGER NOT NULL REFERENCES proyectos,
             documento_id INTEGER NOT NULL REFERENCES documentos,
             pagina_id INTEGER REFERENCES paginas,
             procesamiento_id INTEGER REFERENCES procesamientos,
             origen TEXT NOT NULL CHECK(origen IN ('vistas','geometria','texto')),
             estado TEXT NOT NULL CHECK(estado IN ({ESTADOS})),
             motivo TEXT NOT NULL DEFAULT '',
             atributos_json TEXT NOT NULL DEFAULT '{{}}',
             comparaciones_json TEXT NOT NULL DEFAULT '[]',
             conflictos_json TEXT NOT NULL DEFAULT '[]',
             observaciones_json TEXT NOT NULL DEFAULT '[]',
             instancia_id INTEGER REFERENCES muebles_instancias,
             instancia_existente_id INTEGER REFERENCES muebles_instancias,
             estado_revision TEXT NOT NULL DEFAULT 'pendiente' CHECK(estado_revision IN ('pendiente','resuelto')),
             decision TEXT CHECK(decision IN ('mismo','distinto','descartar')),
             decision_instancia_id INTEGER REFERENCES muebles_instancias,
             decision_motivo TEXT NOT NULL DEFAULT '',
             usuario TEXT,
             revisado TEXT,
             creado TEXT NOT NULL)""",
        "CREATE INDEX idx_hallazgos_proyecto ON hallazgos(proyecto_id, estado_revision)",
        """CREATE TRIGGER hallazgos_lectura_inmutable
           BEFORE UPDATE OF proyecto_id, documento_id, pagina_id, procesamiento_id, origen, estado, motivo,
                            atributos_json, comparaciones_json, conflictos_json, observaciones_json,
                            instancia_existente_id, creado ON hallazgos
           BEGIN SELECT RAISE(ABORT, 'Lo que propuso el reconocimiento no se modifica: se resuelve.'); END""",
        """CREATE TABLE hallazgos_vistas(
             hallazgo_id INTEGER NOT NULL REFERENCES hallazgos,
             vista_id INTEGER NOT NULL REFERENCES vistas,
             PRIMARY KEY(hallazgo_id, vista_id))""",
        "ALTER TABLE vistas_instancias ADD COLUMN hallazgo_id INTEGER REFERENCES hallazgos",
    ]
