"""Fase 10: registro auditable de lo que propone y hace el asistente (§13, §19).

- asistente_acciones: cada fila es una acción estructurada que salió de un pedido en lenguaje natural:
    * pedido: el texto que escribió la persona; proveedor: quién lo interpretó ('local' o 'claude', con modelo);
    * accion y parametros_json: la acción validada contra el catálogo (muebleia.ai.acciones);
    * tipo: 'consulta' (no cambia nada; se ejecuta enseguida) o 'cambio' (queda propuesta hasta que una
      persona la confirma);
    * vista_previa_json: el impacto calculado con las funciones deterministas, antes de confirmar;
    * base_json: el estado sobre el que se calculó la vista previa (revisión, reglas): si cambió al confirmar,
      la propuesta se rechaza;
    * estado: propuesta -> confirmada -> ejecutada | fallida, o propuesta -> descartada; las consultas
      quedan 'consultada'.
  Lo pedido, la acción, sus parámetros y la vista previa no se modifican; las filas no se borran.
"""
NUMERO = 9
DESCRIPCION = "Registro de acciones del asistente"


def sentencias(con):
    return [
        """CREATE TABLE asistente_acciones(
             id INTEGER PRIMARY KEY,
             proyecto_id INTEGER NOT NULL REFERENCES proyectos,
             pedido TEXT NOT NULL,
             proveedor TEXT NOT NULL,
             accion TEXT NOT NULL,
             tipo TEXT NOT NULL CHECK(tipo IN ('consulta','cambio')),
             parametros_json TEXT NOT NULL DEFAULT '{}',
             descripcion TEXT NOT NULL DEFAULT '',
             vista_previa_json TEXT NOT NULL DEFAULT '{}',
             base_json TEXT NOT NULL DEFAULT '{}',
             estado TEXT NOT NULL CHECK(estado IN ('consultada','propuesta','confirmada','ejecutada','fallida',
                                                   'descartada')),
             resultado_json TEXT NOT NULL DEFAULT '{}',
             usuario TEXT NOT NULL, creado TEXT NOT NULL,
             decidido_por TEXT, decidido TEXT)""",
        "CREATE INDEX asistente_proyecto ON asistente_acciones(proyecto_id, id)",
        """CREATE TRIGGER asistente_inmutable
           BEFORE UPDATE OF id, proyecto_id, pedido, proveedor, accion, tipo, parametros_json, descripcion,
                            vista_previa_json, base_json, usuario, creado ON asistente_acciones
           BEGIN SELECT RAISE(ABORT, 'Lo que propuso el asistente no se modifica.'); END""",
        """CREATE TRIGGER asistente_transiciones BEFORE UPDATE OF estado ON asistente_acciones
           WHEN NOT ((OLD.estado = 'propuesta' AND NEW.estado IN ('confirmada','descartada'))
                  OR (OLD.estado = 'confirmada' AND NEW.estado IN ('ejecutada','fallida')))
           BEGIN SELECT RAISE(ABORT, 'Esa acción del asistente ya fue decidida.'); END""",
        """CREATE TRIGGER asistente_sin_borrado BEFORE DELETE ON asistente_acciones
           BEGIN SELECT RAISE(ABORT, 'El registro del asistente no se borra.'); END""",
    ]
