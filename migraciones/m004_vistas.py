"""Fase 3: vistas reales de cada hoja y asociación de vistas del mismo mueble (§7 y §14).

- vistas: además del tipo y la caja que ya tenía, guarda lo que se leyó (tipo_detectado, rótulo,
  código_detectado, referencia de corte o detalle, caja en puntos PDF, de dónde salen los límites,
  escala y unidad) y lo vigente (tipo y código, que una persona puede corregir). Lo leído no se
  modifica: una corrección cambia tipo/codigo, deja estado_revision='corregida' y queda en
  eventos_cambio. Las vistas creadas antes de esta fase quedan con tipo_detectado '' (una por página).
- asociaciones_vistas: propuesta de que dos vistas son del mismo mueble, con puntaje y evidencias a
  favor y en contra. Una persona la confirma o la rechaza; 'obsoleta' es una propuesta que dejó de
  alcanzar el puntaje después de una corrección.
- vistas_instancias: relación muchos a muchos entre muebles y vistas (furniture_view_links de §14).
  'origen' es la vista de donde salió el mueble; 'asociada', una vista sumada por una asociación
  confirmada.
"""
NUMERO = 4
DESCRIPCION = "Vistas por hoja (tipo, rótulo, código, escala) y asociación de vistas del mismo mueble"


def sentencias(con):
    return [
        "ALTER TABLE vistas ADD COLUMN tipo_detectado TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE vistas ADD COLUMN rotulo TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE vistas ADD COLUMN codigo TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE vistas ADD COLUMN codigo_detectado TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE vistas ADD COLUMN referencia TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE vistas ADD COLUMN bbox_pdf TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE vistas ADD COLUMN limites TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE vistas ADD COLUMN escala_denominador INTEGER",
        "ALTER TABLE vistas ADD COLUMN escala_origen TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE vistas ADD COLUMN unidad TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE vistas ADD COLUMN datos_json TEXT NOT NULL DEFAULT '{}'",
        """ALTER TABLE vistas ADD COLUMN estado_revision TEXT NOT NULL DEFAULT 'pendiente'
           CHECK(estado_revision IN ('pendiente','confirmada','corregida'))""",
        """CREATE TRIGGER vistas_lectura_inmutable
           BEFORE UPDATE OF pagina_id, tipo_detectado, rotulo, codigo_detectado, referencia, bounding_box, bbox_pdf,
                            limites, escala_denominador, escala_origen, unidad, datos_json, confianza, creado ON vistas
           BEGIN SELECT RAISE(ABORT, 'Lo leído de una vista no se modifica: se corrige el tipo o el código.'); END""",
        """CREATE TABLE asociaciones_vistas(
             id INTEGER PRIMARY KEY,
             vista_a_id INTEGER NOT NULL REFERENCES vistas ON DELETE CASCADE,
             vista_b_id INTEGER NOT NULL REFERENCES vistas ON DELETE CASCADE,
             puntaje INTEGER NOT NULL CHECK(puntaje BETWEEN 0 AND 100),
             a_favor_json TEXT NOT NULL DEFAULT '[]',
             en_contra_json TEXT NOT NULL DEFAULT '[]',
             estado_revision TEXT NOT NULL DEFAULT 'pendiente'
               CHECK(estado_revision IN ('pendiente','confirmada','rechazada','obsoleta')),
             motivo TEXT NOT NULL DEFAULT '',
             usuario TEXT,
             revisado TEXT,
             procesamiento_id INTEGER REFERENCES procesamientos,
             creado TEXT NOT NULL,
             CHECK(vista_a_id < vista_b_id),
             UNIQUE(vista_a_id, vista_b_id))""",
        "CREATE INDEX idx_asociaciones_vista_b ON asociaciones_vistas(vista_b_id)",
        """CREATE TABLE vistas_instancias(
             id INTEGER PRIMARY KEY,
             instancia_id INTEGER NOT NULL REFERENCES muebles_instancias,
             vista_id INTEGER NOT NULL REFERENCES vistas ON DELETE CASCADE,
             relacion TEXT NOT NULL CHECK(relacion IN ('origen','asociada')),
             asociacion_id INTEGER REFERENCES asociaciones_vistas,
             estado_revision TEXT NOT NULL DEFAULT 'pendiente'
               CHECK(estado_revision IN ('pendiente','confirmada','rechazada')),
             creado TEXT NOT NULL,
             UNIQUE(instancia_id, vista_id))""",
        "CREATE INDEX idx_vistas_instancias_vista ON vistas_instancias(vista_id)",
    ]
