"""Fase 6: revisiones de receta con estados, snapshot inmutable y aprobaciones (§9, §11, §16, §18).

- recetas_versiones es la revisión de receta (RecipeRevision). Su estado sigue §9, con nombres en castellano
  como el resto de la base: borrador (DRAFT), en_revision (NEEDS_REVIEW), validada (VALIDATED),
  liberada (RELEASED_FOR_PRODUCTION) y reemplazada (SUPERSEDED). Las filas que ya existían eran 'borrador'.
- receta_json: la receta completa calculada al crear la revisión (identificación, origen, dimensiones,
  piezas con código, materiales, cantos, mecanizados, herrajes, armado, controles, conflictos y preguntas),
  con su hash. Las revisiones anteriores a esta fase quedan con '{}' y se ven como antes.
- Lo calculado de una revisión no se modifica (trigger): solo cambian su estado y el motivo del cambio de
  estado. Una revisión no se borra.
- aprobaciones (approvals): quién aprobó, cuándo, qué revisión exacta (con el hash de su receta) y notas.
  Solo se agregan filas.
- muebles.receta_version_id: el presupuesto queda vinculado a la revisión que se presupuestó (§18).
- presupuestos.duplicado_de: un presupuesto aprobado no vuelve a borrador; se duplica (auditoría #13).
"""
NUMERO = 7
DESCRIPCION = "Revisiones de receta con estados, snapshot inmutable y aprobaciones"

ESTADOS = "'borrador','en_revision','validada','liberada','reemplazada'"


def sentencias(con):
    return [
        "ALTER TABLE recetas_versiones ADD COLUMN receta_json TEXT NOT NULL DEFAULT '{}'",
        "ALTER TABLE recetas_versiones ADD COLUMN hash_receta TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE recetas_versiones ADD COLUMN estado_motivo TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE recetas_versiones ADD COLUMN estado_cambiado TEXT",
        "UPDATE recetas_versiones SET estado='borrador' WHERE estado NOT IN (" + ESTADOS + ")",
        f"""CREATE TRIGGER recetas_versiones_estado_valido BEFORE UPDATE OF estado ON recetas_versiones
            WHEN NEW.estado NOT IN ({ESTADOS})
            BEGIN SELECT RAISE(ABORT, 'Estado de receta no válido.'); END""",
        f"""CREATE TRIGGER recetas_versiones_estado_valido_alta BEFORE INSERT ON recetas_versiones
            WHEN NEW.estado NOT IN ({ESTADOS})
            BEGIN SELECT RAISE(ABORT, 'Estado de receta no válido.'); END""",
        """CREATE TRIGGER recetas_versiones_inmutables
           BEFORE UPDATE OF instancia_id, version, parametros_json, despiece_json, motivo, creado, reglas_id,
                            receta_json, hash_receta ON recetas_versiones
           BEGIN SELECT RAISE(ABORT, 'Una revisión de receta no se modifica: se calcula una nueva.'); END""",
        """CREATE TRIGGER recetas_versiones_sin_borrado BEFORE DELETE ON recetas_versiones
           BEGIN SELECT RAISE(ABORT, 'Una revisión de receta no se borra.'); END""",
        """CREATE TRIGGER recetas_liberadas_no_vuelven BEFORE UPDATE OF estado ON recetas_versiones
           WHEN OLD.estado IN ('liberada','reemplazada') AND NEW.estado NOT IN ('reemplazada')
           BEGIN SELECT RAISE(ABORT, 'Una receta liberada o reemplazada no vuelve atrás: se crea otra revisión.'); END""",
        """CREATE TABLE aprobaciones(
             id INTEGER PRIMARY KEY,
             receta_version_id INTEGER NOT NULL REFERENCES recetas_versiones,
             usuario TEXT NOT NULL, aprobado TEXT NOT NULL,
             hash_receta TEXT NOT NULL, notas TEXT NOT NULL DEFAULT '')""",
        """CREATE TRIGGER aprobaciones_sin_cambios BEFORE UPDATE ON aprobaciones
           BEGIN SELECT RAISE(ABORT, 'Una aprobación no se modifica.'); END""",
        """CREATE TRIGGER aprobaciones_sin_borrado BEFORE DELETE ON aprobaciones
           BEGIN SELECT RAISE(ABORT, 'Una aprobación no se borra.'); END""",
        "ALTER TABLE muebles ADD COLUMN receta_version_id INTEGER REFERENCES recetas_versiones",
        "ALTER TABLE presupuestos ADD COLUMN duplicado_de INTEGER REFERENCES presupuestos",
    ]
