"""Fase 2: resultado de la lectura de cada página y medidas con procedencia (§6 y §16).

- paginas: tipo de contenido (vectorial/escaneada/mixta/vacia), tamaño visible en puntos,
  transformación puntos PDF <-> píxeles (cropbox y rotación), métricas de la clasificación,
  resultado del OCR y texto leído por OCR. Las páginas procesadas antes quedan con tipo '' (sin
  clasificar): no se reprocesan solas.
- evidencias.bbox_pdf: caja en puntos PDF [izquierda, abajo, derecha, arriba], además de la caja en
  % de página que ya existía.
- documentos.metadatos_json: metadatos del archivo original (PDF: versión, título, programa que lo
  generó...; imagen: tamaño en píxeles y resolución). Se agrega a los campos inmutables.
- medidas: una fila por medida, con value_mm, valor y unidad originales, de dónde salió la unidad,
  tipo de fuente, confianza y estado de revisión. Los valores no se modifican: solo cambia
  estado_revision; una corrección será una medida nueva (Fase 7).
"""
NUMERO = 3
DESCRIPCION = "Lectura de páginas PDF (tipo, transformación, OCR) y medidas con procedencia"

FUENTES = "'EXPLICIT','OCR','VECTOR_DERIVED','AI_INFERRED','CALCULATED','USER_CONFIRMED'"


def sentencias(con):
    return [
        "ALTER TABLE paginas ADD COLUMN tipo_contenido TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE paginas ADD COLUMN ancho_pt REAL",
        "ALTER TABLE paginas ADD COLUMN alto_pt REAL",
        "ALTER TABLE paginas ADD COLUMN transformacion_json TEXT NOT NULL DEFAULT '{}'",
        "ALTER TABLE paginas ADD COLUMN metricas_json TEXT NOT NULL DEFAULT '{}'",
        "ALTER TABLE paginas ADD COLUMN ocr_json TEXT NOT NULL DEFAULT '{}'",
        "ALTER TABLE paginas ADD COLUMN texto_ocr TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE evidencias ADD COLUMN bbox_pdf TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE documentos ADD COLUMN metadatos_json TEXT NOT NULL DEFAULT '{}'",
        "DROP TRIGGER documentos_inmutables",
        """CREATE TRIGGER documentos_inmutables
           BEFORE UPDATE OF proyecto_id, plano_id_legacy, nombre_original, hash_sha256, tamano_bytes,
                            version_documento, formato_original, subido, metadatos_json ON documentos
           BEGIN SELECT RAISE(ABORT, 'El contenido de un documento original no se modifica.'); END""",
        f"""CREATE TABLE medidas(
             id INTEGER PRIMARY KEY,
             observacion_id INTEGER NOT NULL REFERENCES observaciones ON DELETE CASCADE,
             evidencia_id INTEGER REFERENCES evidencias,
             nombre TEXT NOT NULL DEFAULT 'cota',
             valor_mm REAL,
             valor_original TEXT NOT NULL,
             unidad_original TEXT CHECK(unidad_original IN ('mm','cm','m')),
             unidad_origen TEXT NOT NULL CHECK(unidad_origen IN ('explicita','convencion','rotulo','dibujo')),
             tipo_fuente TEXT NOT NULL CHECK(tipo_fuente IN ({FUENTES})),
             confianza INTEGER NOT NULL CHECK(confianza BETWEEN 0 AND 100),
             estado_revision TEXT NOT NULL DEFAULT 'pendiente'
               CHECK(estado_revision IN ('pendiente','confirmada','rechazada','corregida')),
             creado TEXT NOT NULL)""",
        "CREATE INDEX idx_medidas_observacion ON medidas(observacion_id)",
        """CREATE TRIGGER medidas_inmutables
           BEFORE UPDATE OF observacion_id, evidencia_id, nombre, valor_mm, valor_original, unidad_original,
                            unidad_origen, tipo_fuente, confianza, creado ON medidas
           BEGIN SELECT RAISE(ABORT, 'Una medida no se modifica: se corrige con una medida nueva.'); END""",
    ]
