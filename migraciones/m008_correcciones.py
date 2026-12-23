"""Fase 7: correcciones manuales desde el editor 2D, con su procedencia (§7, §9, §12).

- correcciones: cada fila es una decisión de una persona sobre un campo del modelo de un mueble
  ('profundidad', 'zocalo', 'modulos.0.ancho', 'modulos.0.puertas.1.alto', 'modulos.0.cajones.0', ...):
    * correccion: el valor que vale ahora (valor_nuevo), con lo que decía el plano en ese momento
      (valor_plano, NULL si el plano no lo decía) y el valor vigente antes (valor_anterior);
    * confirmacion: la persona revisó que el valor del plano es correcto (revisión campo por campo);
    * retiro: deja sin efecto la corrección anterior de ese campo; vuelve a valer el plano.
  La vigente de cada campo es la última fila. Nada se modifica ni se borra: el valor anterior no se pierde.
  receta_version_id: la revisión de receta que se calculó con esa decisión (se completa una sola vez).
"""
NUMERO = 8
DESCRIPCION = "Correcciones manuales del editor 2D con procedencia"


def sentencias(con):
    return [
        """CREATE TABLE correcciones(
             id INTEGER PRIMARY KEY,
             instancia_id INTEGER NOT NULL REFERENCES muebles_instancias,
             campo TEXT NOT NULL,
             tipo TEXT NOT NULL CHECK(tipo IN ('correccion','confirmacion','retiro')),
             valor_plano REAL, valor_anterior REAL, valor_nuevo REAL,
             unidad TEXT NOT NULL DEFAULT 'mm',
             motivo TEXT NOT NULL DEFAULT '',
             usuario TEXT NOT NULL, creado TEXT NOT NULL,
             receta_version_id INTEGER REFERENCES recetas_versiones)""",
        "CREATE INDEX correcciones_instancia ON correcciones(instancia_id, campo, id)",
        """CREATE TRIGGER correcciones_inmutables
           BEFORE UPDATE OF id, instancia_id, campo, tipo, valor_plano, valor_anterior, valor_nuevo, unidad, motivo,
                            usuario, creado ON correcciones
           BEGIN SELECT RAISE(ABORT, 'Una corrección no se modifica: se carga otra.'); END""",
        """CREATE TRIGGER correcciones_revision_una_vez BEFORE UPDATE OF receta_version_id ON correcciones
           WHEN OLD.receta_version_id IS NOT NULL
           BEGIN SELECT RAISE(ABORT, 'La revisión de una corrección ya quedó registrada.'); END""",
        """CREATE TRIGGER correcciones_sin_borrado BEFORE DELETE ON correcciones
           BEGIN SELECT RAISE(ABORT, 'Una corrección no se borra: se retira con otra.'); END""",
    ]
