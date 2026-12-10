-- Importes en centavos; cantidades en milésimos; porcentajes en centésimos (30 % = 3000).
CREATE TABLE IF NOT EXISTS config(clave TEXT PRIMARY KEY, valor TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS clientes(
  id INTEGER PRIMARY KEY, nombre TEXT NOT NULL, telefono TEXT NOT NULL DEFAULT '', domicilio TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS materiales(
  id INTEGER PRIMARY KEY, nombre TEXT NOT NULL, unidad TEXT NOT NULL, precio INTEGER NOT NULL, actualizado TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS presupuestos(
  id INTEGER PRIMARY KEY, cliente_id INTEGER NOT NULL REFERENCES clientes, fecha TEXT NOT NULL,
  descripcion TEXT NOT NULL, estado TEXT NOT NULL DEFAULT 'borrador',
  validez INTEGER NOT NULL, plazo TEXT NOT NULL DEFAULT '', garantia TEXT NOT NULL DEFAULT '',
  -- copia de la configuración al crear: cambiarla no altera presupuestos anteriores
  insumos INTEGER NOT NULL, valor_hora INTEGER NOT NULL, fijo_hora INTEGER NOT NULL,
  margen INTEGER NOT NULL, impuestos INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS items(
  id INTEGER PRIMARY KEY, presupuesto_id INTEGER NOT NULL REFERENCES presupuestos ON DELETE CASCADE,
  tipo TEXT NOT NULL, detalle TEXT NOT NULL, unidad TEXT NOT NULL DEFAULT '',
  cantidad INTEGER NOT NULL, precio INTEGER NOT NULL);
-- Recetas: medidas en mm; espesor y luz en décimas de mm; horas en milésimos.
CREATE TABLE IF NOT EXISTS recetas(
  id INTEGER PRIMARY KEY, nombre TEXT NOT NULL, ancho INTEGER NOT NULL, alto INTEGER NOT NULL, prof INTEGER NOT NULL,
  espesor INTEGER NOT NULL, zocalo INTEGER NOT NULL, luz INTEGER NOT NULL,
  puertas INTEGER NOT NULL, estantes INTEGER NOT NULL, cajones INTEGER NOT NULL, horas INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS receta_lineas(
  id INTEGER PRIMARY KEY, receta_id INTEGER NOT NULL REFERENCES recetas ON DELETE CASCADE,
  tipo TEXT NOT NULL, nombre TEXT NOT NULL, material_id INTEGER NOT NULL REFERENCES materiales,
  cantidad TEXT NOT NULL, largo TEXT NOT NULL DEFAULT '', ancho TEXT NOT NULL DEFAULT '',
  canto_id INTEGER REFERENCES materiales, canto_largos INTEGER NOT NULL DEFAULT 0, canto_anchos INTEGER NOT NULL DEFAULT 0);
-- Mueble agregado a un presupuesto: guarda su propio despiece, aunque la receta cambie después.
CREATE TABLE IF NOT EXISTS muebles(
  id INTEGER PRIMARY KEY, presupuesto_id INTEGER NOT NULL REFERENCES presupuestos ON DELETE CASCADE,
  nombre TEXT NOT NULL, unidades INTEGER NOT NULL, receta_id INTEGER, datos TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS planos(
  id INTEGER PRIMARY KEY, nombre TEXT NOT NULL, archivo TEXT NOT NULL, paginas INTEGER NOT NULL, subido TEXT NOT NULL);

-- MuebleIA: base de proyectos, documentos y reconocimiento incremental (Fase 1).
-- bounding_box se guarda como texto JSON "[x,y,w,h]" (x/y/w/h en % de página, igual
-- que ya devuelven planos.cotas()/geometria.leer()). confianza: 0-100 (centésimos).
CREATE TABLE IF NOT EXISTS proyectos(
  id INTEGER PRIMARY KEY, nombre TEXT NOT NULL, cliente_id INTEGER REFERENCES clientes,
  estado TEXT NOT NULL DEFAULT 'activo', creado TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS documentos(
  id INTEGER PRIMARY KEY, proyecto_id INTEGER NOT NULL REFERENCES proyectos,
  plano_id_legacy INTEGER REFERENCES planos, nombre_original TEXT NOT NULL,
  hash_sha256 TEXT NOT NULL, tamano_bytes INTEGER NOT NULL,
  version_documento INTEGER NOT NULL DEFAULT 1, cadena_id INTEGER NOT NULL,
  reemplaza_documento_id INTEGER REFERENCES documentos,
  estado TEXT NOT NULL DEFAULT 'activo', subido TEXT NOT NULL,
  UNIQUE(proyecto_id, hash_sha256));
CREATE TABLE IF NOT EXISTS paginas(
  id INTEGER PRIMARY KEY, documento_id INTEGER NOT NULL REFERENCES documentos ON DELETE CASCADE,
  numero INTEGER NOT NULL, hash_contenido TEXT NOT NULL, texto_extraido TEXT NOT NULL DEFAULT '',
  estado_procesamiento TEXT NOT NULL DEFAULT 'pendiente', procesado TEXT,
  UNIQUE(documento_id, numero));
CREATE TABLE IF NOT EXISTS vistas(
  id INTEGER PRIMARY KEY, pagina_id INTEGER NOT NULL REFERENCES paginas ON DELETE CASCADE,
  tipo TEXT NOT NULL DEFAULT 'desconocida', bounding_box TEXT NOT NULL,
  confianza INTEGER NOT NULL, creado TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS muebles_instancias(
  id INTEGER PRIMARY KEY, proyecto_id INTEGER NOT NULL REFERENCES proyectos,
  nombre TEXT NOT NULL DEFAULT '', fingerprint TEXT NOT NULL,
  estado TEXT NOT NULL DEFAULT 'borrador', creado TEXT NOT NULL, actualizado TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_instancias_fingerprint ON muebles_instancias(proyecto_id, fingerprint);
CREATE TABLE IF NOT EXISTS procesamientos(
  id INTEGER PRIMARY KEY, documento_id INTEGER NOT NULL REFERENCES documentos ON DELETE CASCADE,
  version_motor TEXT NOT NULL, iniciado TEXT NOT NULL, finalizado TEXT,
  resumen_json TEXT NOT NULL DEFAULT '{}', errores_json TEXT NOT NULL DEFAULT '[]',
  estado TEXT NOT NULL DEFAULT 'en_curso');
CREATE TABLE IF NOT EXISTS observaciones(
  id INTEGER PRIMARY KEY, pagina_id INTEGER NOT NULL REFERENCES paginas ON DELETE CASCADE,
  vista_id INTEGER REFERENCES vistas, instancia_id INTEGER REFERENCES muebles_instancias,
  tipo TEXT NOT NULL, valor_json TEXT NOT NULL, bounding_box TEXT NOT NULL DEFAULT '',
  confianza INTEGER NOT NULL, origen TEXT NOT NULL,
  procesamiento_id INTEGER REFERENCES procesamientos, creado TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS evidencias(
  id INTEGER PRIMARY KEY, observacion_id INTEGER NOT NULL REFERENCES observaciones ON DELETE CASCADE,
  documento_id INTEGER NOT NULL REFERENCES documentos, pagina_id INTEGER REFERENCES paginas,
  metodo TEXT NOT NULL, bounding_box TEXT NOT NULL DEFAULT '', valor_original TEXT NOT NULL DEFAULT '',
  confianza INTEGER NOT NULL, creado TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS recetas_versiones(
  id INTEGER PRIMARY KEY, instancia_id INTEGER NOT NULL REFERENCES muebles_instancias ON DELETE CASCADE,
  version INTEGER NOT NULL, parametros_json TEXT NOT NULL, despiece_json TEXT NOT NULL,
  estado TEXT NOT NULL DEFAULT 'borrador', motivo TEXT NOT NULL DEFAULT '', creado TEXT NOT NULL,
  UNIQUE(instancia_id, version));
CREATE TABLE IF NOT EXISTS posibles_coincidencias(
  id INTEGER PRIMARY KEY, instancia_nueva_id INTEGER NOT NULL REFERENCES muebles_instancias,
  instancia_existente_id INTEGER NOT NULL REFERENCES muebles_instancias,
  puntaje INTEGER NOT NULL, razones_json TEXT NOT NULL,
  estado_revision TEXT NOT NULL DEFAULT 'pendiente', creado TEXT NOT NULL, revisado TEXT,
  CHECK(instancia_nueva_id <> instancia_existente_id));
-- Fase 6: reglas de fabricación configurables por proyecto (si no hay fila, se usan los valores por
-- defecto de desarme.py). espesor/luz/retiro en mm enteros; fondo en décimas de mm, igual que ya lo
-- pide desarme.ver() (por eso se divide /10 antes de llamar a desarme.desarmar).
CREATE TABLE IF NOT EXISTS perfiles_constructivos(
  id INTEGER PRIMARY KEY, proyecto_id INTEGER NOT NULL REFERENCES proyectos,
  nombre TEXT NOT NULL DEFAULT 'Perfil del proyecto', espesor INTEGER NOT NULL DEFAULT 18,
  luz INTEGER NOT NULL DEFAULT 3, retiro INTEGER NOT NULL DEFAULT 0, fondo INTEGER NOT NULL DEFAULT 30,
  creado TEXT NOT NULL);
