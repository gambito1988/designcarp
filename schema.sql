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
