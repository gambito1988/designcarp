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
| 3 | `m003_lectura_pdf` | Agrega la lectura de cada página en `paginas` (tipo, tamaño, transformación, métricas, OCR, texto leído por OCR), `evidencias.bbox_pdf`, `documentos.metadatos_json` (inmutable) y la tabla `medidas` (§16), cuyos valores no se pueden modificar. |
| 4 | `m004_vistas` | Agrega a `vistas` lo leído de cada vista (tipo, rótulo, código, referencia, caja en puntos PDF, límites, escala, unidad), con lo leído inmutable, y crea `asociaciones_vistas` y `vistas_instancias`. |
| 5 | `m005_hallazgos` | Agrega `paginas.version_motor`, `observaciones.vigente` y `vistas.vigente` (lo leído con un motor anterior queda guardado, no vigente), `vistas_instancias.hallazgo_id`, y crea `hallazgos` (con lo encontrado inmutable) y `hallazgos_vistas`. |
| 6 | `m006_reglas_catalogos` | Agrega a `materiales` los datos de catálogo, crea `herrajes_modelos` y `reglas_constructivas` (versiones inmutables), pasa los perfiles constructivos a reglas, agrega `recetas_versiones.reglas_id` y `recetas.familia`. |
| 7 | `m007_revisiones_receta` | Agrega a `recetas_versiones` la receta completa (`receta_json`, `hash_receta`), el motivo y la fecha del último cambio de estado; pasa los estados viejos a `borrador`; triggers de estado válido, de lo calculado inmutable, sin borrado y de liberada → solo reemplazada. Crea `aprobaciones` (solo se agregan filas). Agrega `muebles.receta_version_id` y `presupuestos.duplicado_de`. |
| 8 | `m008_correcciones` | Crea `correcciones` (decisiones de una persona sobre un campo del modelo de un mueble: corrección, confirmación o retiro), sin modificaciones ni borrado; `receta_version_id` se completa una sola vez. |
| 9 | `m009_asistente` | Crea `asistente_acciones` (lo que propone y hace el asistente), con lo propuesto inmutable, transiciones de estado controladas y sin borrado. |

La Fase 9 (orden de fabricación y plan de corte) tampoco cambia el esquema: el documento se arma desde `recetas_versiones.receta_json` cada vez que se pide.

La Fase 8 (vista 3D) no cambia el esquema: el modelo 3D se calcula desde la receta y la lectura cada vez.

## Tablas

### Presupuestos (DesignCarp original)

| Tabla | Para qué | Relaciones |
|---|---|---|
| `config` | ajustes clave → valor | — |
| `clientes` | clientes del taller | — |
| `materiales` | placas, cantos, herrajes y otros, con precio, medida de placa y veta. Desde la Fase 5, datos de catálogo: `categoria` (placa, canto, herraje, otro), código, fabricante, material, acabado, `disponible`, `canto_espesor` (décimas de mm), `canto_ancho`, `compatibilidad` | — |
| `presupuestos` | trabajo cotizado, con una copia de la configuración del momento | → `clientes` |
| `items` | renglones del presupuesto | → `presupuestos` (cascade), → `muebles` |
| `recetas`, `receta_lineas` | plantillas paramétricas con fórmulas; `recetas.familia` (§10: placard, alacena, bajo_mesada, vanitory, biblioteca, escritorio, vestidor, guardado) | → `materiales` |
| `muebles` | mueble **dentro de un presupuesto** (guarda su propio despiece) | → `presupuestos`, → `muebles_instancias` |
| `planos` | archivo subido (PDF; las imágenes se guardan junto a un PDF derivado) | — |

### MuebleIA

| Tabla | Entidad de la especificación (§5) | Notas |
|---|---|---|
| `proyectos` | Project | estado `activo` o `archivado`; los proyectos no se borran |
| `ambientes` | Room | nombre único por proyecto, sin distinguir mayúsculas; `codigo_ubicacion` es opcional |
| `documentos` | Document | `UNIQUE(proyecto_id, hash_sha256)`; el hash es del archivo original. Las versiones se enlazan con `cadena_id` y `reemplaza_documento_id`. **No se borran ni se modifica su contenido** (triggers). Solo pueden cambiar `estado` y `cadena_id`. |
| `paginas` | Page | `UNIQUE(documento_id, numero)` y hash de contenido. `version_motor`: con qué versión del programa se leyó (si es anterior a la actual, se vuelve a leer). **Tipo de contenido:** `vectorial`, `escaneada`, `mixta`, `vacia`, o `''` si se leyó con un motor anterior. **Tamaño visible:** `ancho_pt` y `alto_pt`. **Transformación** (`transformacion_json`): cropbox y rotación, para convertir entre puntos PDF y píxeles. **Métricas** (`metricas_json`): caracteres, trazos, imágenes, cobertura y zonas de imagen. **OCR** (`ocr_json`): estado, motor, versión, dpi, palabras y confianza; el texto leído queda en `texto_ocr`. |
| `vistas` | View | Una por cada vista que se separó en la hoja. **Lo leído** (no se modifica, trigger): `tipo_detectado`, `rotulo`, `codigo_detectado`, `referencia` (corte "A-A", detalle "3"), `bounding_box` (%), `bbox_pdf`, `limites` (`dibujo`, `rotulo` = solo el rótulo, `pagina` = toda la hoja), `escala_denominador` y `escala_origen` (`rotulo`, `vista` u `hoja`), `unidad`, `confianza`. En `datos_json` van las cotas mayores en horizontal y en vertical, la caja en la hoja visible y si dos rótulos comparten un dibujo. **Lo vigente:** `tipo` y `codigo`, que una persona puede corregir, y `estado_revision` (pendiente, confirmada o corregida). Tipos: planta, frente, lateral, seccion, interior, detalle, planilla, otra, desconocida. Una página sin vistas separadas tiene una vista `desconocida` de la hoja entera. Las vistas anteriores a la Fase 3 tienen `tipo_detectado` vacío. |
| `asociaciones_vistas` | (asociación de vistas, §7) | Propuesta de que dos vistas son del mismo mueble: `puntaje` (0-100), `a_favor_json` y `en_contra_json` (evidencias en texto), `estado_revision` (pendiente, confirmada, rechazada u obsoleta), `motivo`, `usuario`, `revisado`. `UNIQUE(vista_a_id, vista_b_id)` con `vista_a_id < vista_b_id`. |
| `vistas_instancias` | furniture_view_links (§14) | Muchos a muchos entre muebles y vistas. `relacion`: `origen` (de donde salió el mueble) o `asociada` (sumada al confirmar una asociación, con su `asociacion_id`). `estado_revision`: pendiente, confirmada o rechazada. Desde la Fase 4, `hallazgo_id` dice qué hallazgo creó el vínculo. |
| `hallazgos` | (§8.1, bandeja de revisión) | Un mueble candidato encontrado al procesar una página y lo que se decidió sobre él. **Lo encontrado** (no se modifica, trigger): `origen` (`vistas`, `geometria` o `texto`), `estado` (NEW, MATCHED_EXISTING, POSSIBLE_DUPLICATE, MODIFIED, CONFLICT, UNRESOLVED), `motivo`, `atributos_json` (código, dimensiones, ubicación escrita, ambiente, tipo de mueble, tipos de vista), `comparaciones_json` (las 3 más parecidas: puntaje, a favor, en contra, cambios de medidas), `conflictos_json`, `observaciones_json`, `instancia_existente_id` (el mueble con el que coincide). **La revisión:** `instancia_id`, `estado_revision` (pendiente o resuelto), `decision` (mismo, distinto o descartar), `decision_instancia_id`, `decision_motivo`, `usuario`, `revisado`. Un CONFLICT o MODIFIED pendiente bloquea el despiece de su mueble (BLOCKER). |
| `hallazgos_vistas` | — | Las vistas que forman cada hallazgo (`PRIMARY KEY (hallazgo_id, vista_id)`). |
| `observaciones` | Detection / Observation | tipo, valor en JSON, posición, confianza, origen; `vigente` (0 = leída con un motor anterior, se conserva como historia); → instancia y → vista (desde la Fase 3, cada cota apunta a la vista que la contiene, y cada cuerpo de `geometria.py`, a la vista interior) |
| `evidencias` | Evidence | documento, página, método y valor original de cada observación. La caja se guarda en % de página (`bounding_box`) y en puntos PDF (`bbox_pdf`: izquierda, abajo, derecha, arriba). |
| `medidas` | medida de §16 | Una fila por medida. **Valor:** `valor_mm` (vacío si es ambigua), `valor_original`, `unidad_original` (`mm`, `cm` o `m`). **Origen de la unidad** (`unidad_origen`): `explicita`, `convencion`, `rotulo` o `dibujo`. **Fuente** (`tipo_fuente`): EXPLICIT, OCR, VECTOR_DERIVED, AI_INFERRED, CALCULATED o USER_CONFIRMED. También `confianza` y `estado_revision` (pendiente, confirmada, rechazada o corregida). Enlaza con su observación y su evidencia. **Solo puede cambiar `estado_revision`.** |
| `muebles_instancias` | FurnitureInstance | `fingerprint` (medidas redondeadas a 50 mm), estado, → `ambientes` |
| `posibles_coincidencias` | (asociación pendiente) | puntaje con sus razones; las resuelve una persona |
| `procesamientos` | processing_runs | versión del motor, resumen y errores. Un procesamiento que falla deshace todo lo que hizo y queda como `fallido`. |
| `correcciones` | Corrección (§9: "una corrección genera un nuevo registro") | `campo` (ruta en la lectura: `profundidad`, `modulos.0.ancho`, `modulos.0.puertas.1.alto`, `modulos.0.cajones.0`…), `tipo` (`correccion`, `confirmacion`, `retiro`), `valor_plano`, `valor_anterior`, `valor_nuevo`, `unidad`, `motivo`, `usuario`, `creado`, `receta_version_id`. La vigente de cada campo es la última fila. |
| `aprobaciones` | Approval | Quién aprobó (`usuario`), cuándo (`aprobado`), qué revisión (`receta_version_id`) con el `hash_receta` exacto, y `notas`. Sin UPDATE ni DELETE. |
| `recetas_versiones` | RecipeRevision | `UNIQUE(instancia_id, version)`. Estados (Fase 6): `borrador`, `en_revision`, `validada`, `liberada`, `reemplazada` (= DRAFT, NEEDS_REVIEW, VALIDATED, RELEASED_FOR_PRODUCTION, SUPERSEDED). `receta_json` es el snapshot de la receta completa (ver ARCHITECTURE D11) y `hash_receta` su SHA-256; solo cambian `estado`, `estado_motivo` y `estado_cambiado`. Desde la Fase 5: `reglas_id` (versión de reglas usada); `parametros_json` guarda las reglas usadas con valor, estado y origen, los ajustes del mueble y lo elegido; `despiece_json` guarda la lectura, la validación (BLOCKER/WARNING), las reglas usadas y los cambios respecto de la versión anterior. |
| `perfiles_constructivos` | (reemplazada) | Se conserva. La migración 006 copió cada fila como versión de `reglas_constructivas`; ya no se escribe. |
| `reglas_constructivas` | ConstructionRuleSet | Una versión por guardado, del taller (`proyecto_id` NULL) o de un proyecto. `valores_json` (lo cargado), `confirmadas_json` (valores habituales confirmados sin cambiarlos), `selecciones_json` (placa de caja, de frentes y de fondo, cantos, bisagra, corredera), `motivo`. **No se modifica ni se borra** (triggers). |
| `herrajes_modelos` | catálogo de herrajes (§10) | tipo (bisagra, corredera, otro), fabricante, modelo, material de precio, ficha, `parametros_json` (datos de la ficha), accesorios, `estado` (sin_confirmar o confirmado), `origen` (usuario o importado), `activo`, `reemplaza_id`. La ficha no se modifica: se carga una versión nueva. |
| `asistente_acciones` | acciones del asistente (§13) | Una fila por acción: pedido, intérprete (`local` o `claude:modelo`), acción y parámetros validados, vista previa, `base_json` (estado sobre el que se calculó), resultado y quién decidió. `estado`: `consultada`, o `propuesta` → `confirmada` → `ejecutada`/`fallida`, o `propuesta` → `descartada`. Lo propuesto no se modifica y nada se borra (triggers). |
| `eventos_cambio` | change_events | entidad, tipo, antes y después en JSON, usuario, fecha. **Solo se agregan filas** (triggers). |
| `migraciones_aplicadas` | — | número, descripción, fecha y copia previa de cada migración |

### Tipos de observación (`observaciones.tipo`)

| Tipo | Qué guarda (`valor_json`) |
|---|---|
| `ambiente` | ambiente que menciona el texto del plano (detector) |
| `mueble_detectado` | tipo de mueble y recetas sugeridas (detector) |
| `dimension` | `mm`, `texto_original`, `valor_original`, `unidad`, `unidad_origen` y `subtipo` (`cota`, `nivel` o `ambigua`); desde la Fase 2 con su fila en `medidas` |
| `cuerpo_geometria` | cuerpo leído del dibujo vectorial (`geometria.py`), con medidas VECTOR_DERIVED de ancho y alto |
| `escala` | `denominador` y `texto_original` (se registra, no se usa para medir) |
| `unidad_declarada` | unidad que declara la hoja ("cotas en cm") |
| `aviso` | `tipo` (`sin_ocr`, `error_ocr`, `ocr_confianza_baja`, `conflicto_unidades`, `varias_escalas`, `vistas_superpuestas`, `vista_sin_limites`, `rotulo_sin_dibujo`), `nivel` (BLOCKER, WARNING o INFO) y `texto` |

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
| `perfil_guardado` | al guardar el perfil constructivo (desde la Fase 5 guarda reglas del proyecto) |
| `reglas_guardadas` | al guardar una versión de reglas (del proyecto, o del taller con `proyecto_id` vacío): reglas antes y después |
| `despiece_recalculado` | al recalcular un despiece por un cambio de reglas, placa o herraje: versiones y cantidad de cambios |
| `herraje_cargado`, `herraje_corregido`, `herraje_confirmado`, `herraje_desactivado`, `catalogo_importado` | cambios del catálogo (sin proyecto) |
| `vista_corregida`, `vista_confirmada` | al corregir el tipo o el código de una vista, o al confirmar lo leído |
| `asociacion_confirmada`, `asociacion_rechazada` | al decidir si dos vistas son del mismo mueble (incluye el motivo y los vínculos nuevos) |
| `hallazgo_resuelto` | al revisar un hallazgo de la bandeja: estado y motivo antes; decisión, mueble, puntaje y factores después |
| `receta_validada`, `receta_en_revision` | al validar una revisión: estado antes y después, bloqueos, si se revisaron las medidas, hash |
| `receta_liberada` | al aprobar y liberar: aprobación, hash y notas |
| `receta_presupuestada` | al agregar una revisión a un presupuesto: presupuesto, mueble, revisión y estado |
| `correccion_aplicada` | al corregir medidas en el editor: valores antes; valores nuevos, del plano, motivo, revisión y correcciones |
| `campos_confirmados` | al revisar campo por campo que el valor del plano es correcto |
| `correccion_retirada` | al retirar una corrección: el campo vuelve a valer lo del plano |
| `asistente_ejecuto`, `asistente_fallo` | al confirmar una acción del asistente: acción, parámetros, pedido e intérprete, o el error (y no queda nada a medias) |
| `asistente_configurado` | al elegir el intérprete (sin proyecto): proveedor antes y después, y modelo |
| `instancia_modificada` | al aceptar que un mueble cambió de medidas en una versión nueva: medidas antes y después |

Un cambio que no cambia nada (asignar el mismo ambiente, poner el mismo estado) no registra evento.

## Estado (ver IMPLEMENTATION_PLAN.md)

Las Fases 0 a 10 ya están implementadas (esquema v9). La rama `feature/gemini-vision-planos` agrega la migración 10 (`gemini_interpretaciones` y `gemini_revisiones`, inmutables; ver `docs/GEMINI_VISION.md`).
