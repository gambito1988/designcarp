# DATA_MODEL

Modelo de datos de SQLite (`designcarp.db`). La versión del esquema se guarda en `PRAGMA user_version`,
y cada migración aplicada queda anotada en la tabla `migraciones_aplicadas` (ver ARCHITECTURE.md, decisión D3).

**Unidades:**
- importes en centavos
- cantidades en milésimos
- porcentajes en centésimos (30 % = 3000)
- medidas de receta en mm; espesor y luz en décimas de mm
- `confianza`: de 0 a 100
- `bounding_box`: JSON `[x, y, w, h]` en % de la página

## Migraciones

| N.º | Módulo | Qué hace |
|---|---|---|
| 1 | `m001_base` | Línea base: `schema.sql` (congelado) más las columnas que versiones anteriores agregaban con ALTER. Es idempotente: sirve para bases vacías, de la primera versión o actuales. |
| 2 | `m002_ambientes_eventos` | Agrega `ambientes`, `muebles_instancias.ambiente_id`, `documentos.formato_original`, `eventos_cambio` y los triggers de inmutabilidad. |

## Tablas

### Presupuestos (DesignCarp original)

| Tabla | Para qué | Relaciones |
|---|---|---|
| `config` | ajustes clave → valor | — |
| `clientes` | clientes del taller | — |
| `materiales` | placas, cantos, herrajes y otros, con precio, medida de placa y veta | — |
| `presupuestos` | trabajo cotizado, con una copia de la configuración del momento | → `clientes` |
| `items` | renglones del presupuesto | → `presupuestos` (cascade), → `muebles` |
| `recetas`, `receta_lineas` | plantillas paramétricas con fórmulas | → `materiales` |
| `muebles` | mueble **dentro de un presupuesto** (guarda su propio despiece) | → `presupuestos`, → `muebles_instancias` |
| `planos` | archivo subido (PDF; las imágenes se guardan junto a un PDF derivado) | — |

### MuebleIA

| Tabla | Entidad de la especificación (§5) | Notas |
|---|---|---|
| `proyectos` | Project | estado `activo` o `archivado`; los proyectos no se borran |
| `ambientes` | Room | nombre único por proyecto, sin distinguir mayúsculas; `codigo_ubicacion` es opcional |
| `documentos` | Document | `UNIQUE(proyecto_id, hash_sha256)`; el hash es del archivo original. Las versiones se enlazan con `cadena_id` y `reemplaza_documento_id`. **No se borran ni se modifica su contenido** (triggers). Solo pueden cambiar `estado` y `cadena_id`. |
| `paginas` | Page | `UNIQUE(documento_id, numero)`, más un hash de contenido |
| `vistas` | View | por ahora, una por página (Fase 3: una por cada vista real) |
| `observaciones` | Detection / Observation | tipo, valor en JSON, posición, confianza, origen; → instancia |
| `evidencias` | Evidence | documento, página, método y valor original de cada observación |
| `muebles_instancias` | FurnitureInstance | `fingerprint` (medidas redondeadas a 50 mm), estado, → `ambientes` |
| `posibles_coincidencias` | (asociación pendiente) | puntaje con sus razones; las resuelve una persona |
| `procesamientos` | processing_runs | versión del motor, resumen y errores |
| `recetas_versiones` | RecipeRevision (preliminar) | `UNIQUE(instancia_id, version)`; por ahora solo el estado `borrador` (Fase 6) |
| `perfiles_constructivos` | ConstructionRuleSet (preliminar) | uno nuevo por cada vez que se guarda; vale el último (Fase 5) |
| `eventos_cambio` | change_events | entidad, tipo, antes y después en JSON, usuario, fecha. **Solo se agregan filas** (triggers). |
| `migraciones_aplicadas` | — | número, descripción, fecha y copia previa de cada migración |

### Tipos de evento (`eventos_cambio.tipo`)

| Tipo | Cuándo se registra |
|---|---|
| `proyecto_creado`, `proyecto_estado` | al crear un proyecto o cambiar su estado |
| `documento_subido` | al subir un plano nuevo |
| `documento_nueva_version`, `documento_superado` | al subir una versión nueva de un plano (dos eventos) |
| `ambiente_creado` | al agregar un ambiente |
| `instancia_ambiente` | al asignar o quitar el ambiente de un mueble |
| `instancia_fusionada`, `coincidencia_rechazada` | al decidir si dos muebles son el mismo (incluye puntaje y razones) |
| `instancia_descartada` | al descartar un mueble |
| `despiece_generado` | al generar un despiece (incluye el perfil usado) |
| `perfil_guardado` | al guardar el perfil constructivo |

Un cambio que no cambia nada (asignar el mismo ambiente, poner el mismo estado) no registra evento.

## Pendiente (ver IMPLEMENTATION_PLAN.md)

- Fase 2: guardar la unidad original y el tipo de fuente de cada medida (§16).
- Fases 4 y 6: componentes, piezas, aprobaciones y estados de receta.
- Fase 5: catálogo de herrajes y reglas constructivas versionadas.
