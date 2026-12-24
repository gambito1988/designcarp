# CHANGELOG

## [Sin publicar] — rama `muebleia/fase-10`

### Fase 10 — Asistente
- **Asistente** en cada proyecto: pedidos en castellano que se convierten en acciones de un catálogo cerrado.
  - Las consultas se responden enseguida; los cambios muestran su vista previa y esperan confirmación.
  - Lo liberado o aprobado no se modifica: avisa, pide aceptarlo y crea una revisión nueva en borrador.
  - Una propuesta vence si el mueble, las reglas o lo aprobado cambiaron desde que se calculó.
  - No puede borrar, validar ni liberar.
- **Intérprete local** por defecto, sin internet. **Claude** es opcional, viene desactivado y hay que aceptar qué
  se envía. El instalador no incluye su paquete.
- **Migración 9:** `asistente_acciones`, registro que no se modifica ni se borra.
- **Corregido:** una cantidad corregida en el editor volvía de la base como decimal (4.0) y ahora queda entera.
- **API nueva:** `/api/asistente/configuracion`, `/api/asistente/proyectos/<id>`, `.../pedir` y
  `/api/asistente/acciones/<id>/confirmar|descartar`.
- **Capturas** en `docs/capturas/fase10-propuesta.png` y `fase10-consulta.png`.
- **Pruebas:** 64 nuevas.

## Fase 9 — rama `muebleia/fase-9`

### Fase 9 — Orden de fabricación, plan de corte y exportaciones
- **Optimizador de cortes** (`cortes.py`, se conserva el algoritmo: las distribuciones son idénticas a las de
  antes). Le suma:
  - si cada pieza se puede girar (veta por pieza);
  - métricas: placas, aprovechamiento, desperdicio, sobrantes reutilizables, cantidad y metros de corte, y la
    estrategia elegida;
  - controles del plan: ninguna pieza fuera de la placa útil, ninguna superpuesta ni a menos de un corte de
    sierra, ninguna girada con veta, todas contadas una vez.

  El tiempo de corte no se estima: faltan datos de la máquina. No es un programa CNC.
- **Orden de fabricación de una revisión** (Proyectos › "Orden y plan de corte"):
  - piezas, placas, cantos, herrajes, mecanizados, bloqueos y advertencias, armado y controles;
  - plan de corte con el dibujo de cada placa y los sobrantes.

  Sale solo de la receta guardada.
- **PDF, Excel y JSON** desde el mismo documento que la pantalla, con la misma huella (sha256). El PDF se
  genera sin dependencias nuevas. Si la receta no está liberada, las cuatro salidas lo dicen.
- **Plano de cortes del presupuesto:** métricas, sobrantes en punteado, sobrante mínimo configurable y hoja
  "Placas" en el Excel.
- **API nueva:** `GET /api/incremental/recetas/<id>/orden` y `.../orden.pdf|xlsx|json`, con `kerf`, `margen` y
  `sobrante`.
- **Sin migración nueva.**
- **Capturas** en `docs/capturas/fase9-orden.png`, `fase9-placas.png` y `fase9-presupuesto.png`.
- **Pruebas:** 15 nuevas. El script viejo `test_recetas.py` ahora espera la hoja "Placas".

## Fase 8 — rama `muebleia/fase-8`

### Fase 8 — Vista 3D
- **Vista 3D** en el editor (pestaña "3D"): el mueble armado con las piezas del despiece.
  - Se gira arrastrando, se acerca con la rueda y hay cámaras de frente, de costado y desde arriba.
  - "Explotar" separa los componentes, que también se pueden ocultar.
  - Colores por material; las piezas en posición aproximada se ven más claras.
  - Un clic en una pieza la elige, como en el 2D.
- **Coherencia 2D/3D/despiece:** cada vez se comprueban la cantidad y las medidas de cada pieza, la caja de
  cada módulo contra el esquema de frente, el zócalo y la profundidad. Si algo no coincide, se lista.
- **La vista previa de una corrección** muestra también el 3D resultante.
- **Prueba de concepto** en `docs/POC_3D.md`: WebGL propio, sin dependencias nuevas (1000 piezas entre 7 y
  23 ms por cuadro con WebGL por software).
- **Sin migración nueva.**
- **Capturas** en `docs/capturas/fase8-3d.png` y `docs/capturas/fase8-explotado.png`.
- **Pruebas:** 12 nuevas.

## Fase 7 — rama `muebleia/fase-7`

### Fase 7 — Editor 2D
- **Editor 2D** (Proyectos › "Abrir en el editor 2D"):
  - árbol del mueble (módulo › componente › pieza);
  - plano original con capas de vistas, cotas y selección;
  - esquema del modelo en frente, planta y lateral, con cotas;
  - medidas con su procedencia.

  Elegir una pieza resalta su lugar en el esquema y las cotas del plano de donde salieron sus medidas.
- **Correcciones con vista previa:** se cambian medidas (exteriores, de puertas y de cajones) y cantidades
  (estantes, barrales, divisiones, bandejas). La vista previa muestra las piezas afectadas y lo que quedaría
  bloqueado, sin guardar nada. Aplicar pide motivo y crea una revisión nueva de la receta. Lo que decía el
  plano queda guardado.
- **Revisión campo por campo:** "Coincide con el plano" marca una medida como revisada. Revisar las medidas
  exteriores cumple los campos críticos de la validación. "Volver al plano" retira una corrección.
- **Bloqueos:** una corrección que el plano nuevo contradice es un conflicto; un módulo corregido que deja de
  cerrar (puertas que no suman el ancho, cajones más altos que el módulo) bloquea.
- **Árbol del proyecto:** ambiente › mueble › módulo › componente › pieza, con el estado de cada receta.
- **Si el plano no indica la profundidad,** se carga en el editor y se genera el despiece.
- **Migración 008:** tabla `correcciones` (solo se agregan filas).
- **API nueva:**
  - `GET /api/incremental/instancias/<id>/editor`;
  - `POST .../correcciones/vista-previa`, `.../correcciones`, `.../correcciones/retirar` y `.../confirmar-campos`;
  - `GET /api/incremental/proyectos/<id>/arbol`.
- **Capturas** en `docs/capturas/fase7-editor.png` y `docs/capturas/fase7-corregido.png`.
- **Pruebas:** 16 nuevas.

## Fase 6 — rama `muebleia/fase-6`

### Fase 6 — Recetas, validación y aprobación
- **`muebleia/recipes/receta.py`:** receta completa de cada revisión (§11):
  - piezas con código único, material, espesor con su origen, veta, cantos y mecanizados;
  - placas en m², cantos en metros, herrajes con modelo, armado con dependencias y controles;
  - conflictos, advertencias y preguntas.

  Se guarda como snapshot inmutable con su hash. No inventa materiales: lo que falta es BLOCKER.
- **`muebleia/recipes/estados.py`:** estados de §9 (borrador, en revisión, validada, liberada, reemplazada) y
  qué hace falta para pasar de uno a otro.
- **Validar y aprobar (§16):**
  - no se valida con BLOCKER ni sin que una persona revise las medidas exteriores;
  - aprobar deja registro en `aprobaciones` (quién, cuándo, hash, notas) y libera;
  - liberar una revisión nueva reemplaza a las anteriores;
  - una liberada no se modifica (trigger).
- **Exportar:** JSON versionado; solo una liberada es orden de fabricación.
- **Presupuesto (§18):** una revisión se agrega a un presupuesto en borrador y queda vinculada
  (`muebles.receta_version_id`). Un presupuesto aprobado ya no cambia de estado (auditoría #13) y se
  duplica con "Duplicar presupuesto".
- **Recetas de la biblioteca:** quedan para presupuestar, con un aviso: sus descuentos no están confirmados y
  no son recetas de fabricación.
- **Migración 007:** `receta_json`, `hash_receta` y estados en `recetas_versiones`, tabla `aprobaciones`,
  `muebles.receta_version_id`, `presupuestos.duplicado_de`.
- **Regla nueva `union_caja`** (tornillos, sin confirmar), para el paso de armado de la caja.
- **API nueva:**
  - `GET /api/incremental/recetas/<id>`;
  - `POST /api/incremental/recetas/<id>/validar`, `.../liberar`, `.../presupuestar`;
  - `GET /api/incremental/recetas/<id>/exportar`;
  - `POST /api/presupuestos/<id>/duplicar`.
- **Interfaz:** revisiones con su estado, vista de la receta, Validar, Aprobar y liberar, Exportar JSON,
  Agregar al presupuesto. Capturas en `docs/capturas/fase6-receta.png` y `docs/capturas/fase6-presupuesto.png`.
- **Pruebas:** 20 nuevas.

## Fase 5 — rama `muebleia/fase-5`

### Fase 5 — Reglas constructivas y catálogos
- **`muebleia/rules/reglas.py`:** los 25 valores fijos de `desarme.py` son reglas con valor, unidad, estado
  y origen. Se resuelven por capas: valor habitual del taller (sin confirmar), reglas del taller, reglas del
  proyecto, y la placa o el herraje elegidos.
- **`muebleia/rules/catalogo.py`:** fichas de bisagras y correderas. La cantidad de bisagras, la luz, la
  junta, la holgura y los largos de corredera salen de la ficha. Las cazoletas se perforan solo si la ficha lo
  define.
- **`desarme.py`:** acepta reglas y herrajes. Cada pieza dice su fórmula y las reglas que usó. Sin reglas da
  los mismos números de siempre (verificado en 192 combinaciones).
- **Versiones:** guardar reglas crea una versión nueva que no se modifica ni se borra, y recalcula los
  despieces que dependen de ella (§21: cambio de espesor, material o herraje). Cada versión de despiece guarda
  con qué reglas se calculó y qué cambió.
- **Bloqueos:** toda regla sin confirmar que usa un despiece es un BLOCKER: se puede usar el borrador, pero no
  liberarlo para fabricación.
- **Migración 006:** datos de catálogo en `materiales`, tablas `herrajes_modelos` y `reglas_constructivas`,
  `recetas_versiones.reglas_id` y `recetas.familia`. Los perfiles constructivos pasan a ser reglas.
- **API nueva:**
  - `GET/POST /api/incremental/proyectos/<id>/reglas` y `GET/POST /api/incremental/reglas` (taller);
  - `POST /api/incremental/instancias/<id>/recalcular`;
  - `/api/catalogo` con herrajes, exportar e importar.
- **Interfaz:**
  - reglas del proyecto y del taller, con el estado y el origen de cada valor;
  - catálogo de herrajes en Materiales;
  - el despiece muestra fórmulas, perforaciones, herrajes, cambios y bloqueos.
  - Capturas en `docs/capturas/fase5-despiece.png` y `docs/capturas/fase5-catalogo.png`.
- **Pruebas:** 28 nuevas.

## Fase 4 — rama `muebleia/fase-4`

### Fase 4 — Reconocimiento incremental
- **`muebleia/recognition/identidad.py`:** decide si lo que trae un plano es un mueble que ya está en el
  proyecto, con los estados de §8.1:
  - NEW, MATCHED_EXISTING, POSSIBLE_DUPLICATE, MODIFIED, CONFLICT y UNRESOLVED;
  - puntaje explicable y configurable;
  - dos muebles iguales en habitaciones distintas son dos muebles.
- **Migración 005:** tablas `hallazgos` y `hallazgos_vistas`; `paginas.version_motor`; `vigente` en
  observaciones y vistas.
- **Procesamiento** (motor 1.3.0):
  - una sola transacción: si algo falla, no queda nada a medias;
  - las páginas se comparan por contenido: reordenarlas no cambia nada;
  - las páginas leídas con un motor anterior se vuelven a leer sin borrar lo anterior (auditoría #22);
  - el criterio "mismo ambiente" del puntaje de coincidencias ahora suma (auditoría #20).
- **Bloqueos:** un conflicto o un cambio de medidas sin revisar impide generar el despiece de ese mueble.
- **API nueva:** `GET /api/incremental/proyectos/<id>/hallazgos` y
  `POST /api/incremental/hallazgos/<id>/resolver`.
- **Interfaz:** bandeja de revisión en cada proyecto. Muestra por qué el programa relacionó cada hallazgo
  (a favor y en contra) y las medidas que cambiaron. Botones: mismo mueble, otro mueble o no es un mueble.
  Cada mueble muestra sus bloqueos. Captura en `docs/capturas/fase4-bandeja.png`.
- **Pruebas:** 33 nuevas, entre ellas los casos de documentos de §21.

## Fase 3 — rama `muebleia/fase-3`

### Fase 3 — Vistas y asociación de vistas del mismo mueble
- **`muebleia/recognition/vistas.py`:** separa las vistas de cada hoja.
  - Límites: agrupa los trazos del dibujo y descarta el marco.
  - Tipos: planta, frente, lateral, corte, interior, detalle, planilla u otra, según su rótulo.
  - Del rótulo toma el código del mueble ("M1", "MUEBLE 2"), la referencia ("CORTE A-A") y la escala.
  - Asigna a cada vista sus cotas. Las dimensiones de la vista se leen según su tipo (ancho y alto en un
    frente; ancho y profundidad en una planta).
  - Avisa cuando dos rótulos caen sobre un mismo dibujo y cuando un rótulo no tiene dibujo.
- **`muebleia/recognition/asociar.py`:** propone qué vistas son del mismo mueble.
  - El puntaje es explicable, con evidencias a favor y en contra.
  - Criterios: código, dimensiones compatibles y alineación en proyección.
  - Nunca asocia sola.
- **`muebleia/pdf/objetos.py`:** las cajas de lo que está dentro de un form XObject se llevan a la página.
  Corrige también la ubicación de las imágenes para el OCR de la Fase 2.
- **Migración 004:** columnas nuevas en `vistas` (lo leído es inmutable) y tablas `asociaciones_vistas` y
  `vistas_instancias`.
- **Procesamiento** (motor 1.2.0):
  - guarda una fila por vista real;
  - cada cota apunta a su vista, y cada cuerpo de `geometria.py`, a la vista interior;
  - los muebles quedan vinculados a su vista de origen;
  - las versiones nuevas heredan vistas y asociaciones ya revisadas.
- **API nueva:** `POST /api/incremental/vistas/<id>/revision` y
  `POST /api/incremental/asociaciones/<id>/resolver`. La lectura de un documento incluye vistas,
  asociaciones y grupos.
- **Interfaz:** en "Ver lo leído" se pueden corregir o confirmar las vistas y decidir si dos vistas son del
  mismo mueble. Cada mueble muestra sus vistas. Captura en `docs/capturas/fase3-vistas.png`.
- **Pruebas:** 32 nuevas. Los fixtures de OCR pasaron a `tests/conftest.py`.

## Fase 2 — rama `muebleia/fase-2`

### Fase 2 — Lectura de PDF y OCR
- **`muebleia/pdf`** (los pasos de la §6.2):
  - clasifica cada página como vectorial, escaneada, mixta o vacía;
  - extrae el texto digital con coordenadas PDF;
  - convierte entre puntos PDF y píxeles en las 4 rotaciones (verificado contra pdfium);
  - detecta cotas en mm, cm y m, conservando el valor y la unidad originales;
  - detecta escalas y unidades declaradas en la hoja;
  - informa conflictos: dos unidades declaradas (BLOCKER) y números ambiguos sin valor.
- **`muebleia/ocr`:** OCR intercambiable.
  - Tesseract es opcional: se usa si está instalado en la PC; si no, un motor nulo y la página queda con aviso.
  - Solo se aplica dentro de las zonas de imagen, sin duplicar el texto digital.
  - La confianza de una cota es la mínima de sus palabras, y las palabras con confianza baja generan aviso.
  - Ajuste nuevo: `ocr_motor` (`auto` o `ninguno`).
- **`muebleia/domain/medida.py`:** medida según la §16, con valor en mm, valor y unidad originales, origen de
  la unidad, tipo de fuente, confianza y estado de revisión.
- **Migración 003:**
  - lectura de cada página en `paginas`;
  - `evidencias.bbox_pdf`;
  - `documentos.metadatos_json` (metadatos del PDF o de la imagen; inmutable);
  - tabla `medidas`, cuyos valores no se pueden modificar.
- **Procesamiento** (`incremental.py`, motor 1.1.0):
  - guarda la lectura de cada página y una medida por cada cota;
  - guarda también medidas VECTOR_DERIVED de lo que lee `geometria.py`;
  - el texto leído por OCR también alimenta al detector de muebles;
  - las páginas iguales heredan la lectura y las medidas, con su estado de revisión;
  - una falla inesperada al leer una página queda como error de esa página, sin cortar el proceso.
- **API nueva:** `GET /api/incremental/ocr` y `GET /api/incremental/documentos/<id>/lectura`.
- **Interfaz:** estado del OCR y panel "Ver lo leído" por plano (captura en `docs/capturas/fase2-lectura.png`).
- **Pruebas:** 41 nuevas, con PDFs sintéticos (`tests/pdf_sintetico.py`) y un Tesseract simulado
  (`tests/fixtures/tesseract_falso.py`).

## Fase 1 — rama `muebleia/fase-1`

### Fase 1 — Proyectos y documentos
- **Migración 002:**
  - tabla `ambientes` y columna `muebles_instancias.ambiente_id`;
  - columna `documentos.formato_original`;
  - tabla `eventos_cambio`;
  - triggers: los documentos no se borran ni se modifica su contenido, y el historial no se modifica ni se borra.
- **Proyectos aceptan JPG y PNG**, además de PDF. La imagen se guarda tal cual llegó, junto con un PDF derivado
  que es el que se procesa. El hash es el de la imagen original, así que subir dos veces la misma foto se
  detecta como repetida.
- **Validación compartida** (`planos.preparar`) entre la sección Planos y la sección Proyectos. Límite de
  `MAX_PAGINAS` = 200 páginas por archivo; se rechazan los PDF sin páginas.
- **Borrar un plano que es documento de un proyecto** da un mensaje legible (antes era un error 500).
- **Solo se puede reemplazar la última versión** de un documento.
- **Ambientes:** API para crear y listar ambientes y para asignar o quitar el ambiente de un mueble. El ambiente
  que menciona el texto del plano se muestra como sugerencia y nunca se asigna solo.
- **Historial de cambios** (`muebleia/eventos.py`): cada alta, cambio de estado y decisión humana queda
  registrada con su antes y después, en la misma transacción que el cambio. Se consulta con
  `GET /api/incremental/proyectos/<id>/eventos`.
- **Interfaz de Proyectos:** subir imágenes, ambientes, selector de ambiente por mueble e historial
  (captura en `docs/capturas/fase1-proyectos.png`).
- **Arranque:** si la base no se puede abrir o migrar, la ventana muestra el motivo en lugar de cerrarse sin aviso.
- **Ejemplo Rodríguez Peña:** sus medidas y horas quedan marcadas como hipótesis sin verificar.
- **Documentación:** nuevo `docs/DATA_MODEL.md`.
- **Pruebas:** `tests/conftest.py` (carpeta de datos temporal para todo el proceso de pytest),
  `tests/integration/test_fase1_proyectos.py` y prueba de migración por etapas.

## Fases 0 y 0.5 — rama `muebleia/fase-0-5`

### Fase 0 — Auditoría
- `docs/AUDIT_REPORT.md`, `docs/ARCHITECTURE.md` y `docs/IMPLEMENTATION_PLAN.md` (auditoría de `main` en 098dfdb).

### Fase 0.5 — Bases
- **Migraciones numeradas** (`migraciones/`, `db.migrar`):
  - la versión del esquema se guarda en `PRAGMA user_version`;
  - cada migración corre en una sola transacción y queda anotada en la tabla `migraciones_aplicadas`;
  - antes de migrar una base con datos se guarda una copia completa con fecha y hora en `copias/`;
  - una base de una versión más nueva del programa se rechaza sin tocarla.
- **Migración 001:** línea base. Reproduce exactamente lo que hacía `db.iniciar()` (`schema.sql` más las
  columnas que antes se agregaban con ALTER). Funciona sobre bases vacías, sobre bases de la primera versión
  y sobre bases actuales. `schema.sql` queda congelado.
- **`DESIGNCARP_DATOS`:** permite cambiar la carpeta de la base, `planos/` y `copias/`.
- **Pruebas:**
  - pytest (`pytest.ini`, `tests/`, `requirements-dev.txt`);
  - los tres scripts de prueba originales corren en una carpeta temporal (antes `test_incremental.py`
    escribía en la carpeta real `planos/`);
  - una regresión verifica que ninguna prueba modifique la carpeta real.
- `scripts/verificar_migracion.py`: migra una copia de una base real y la compara tabla por tabla.
- `requirements.txt` con versiones fijas (las probadas).
- `.gitignore`: se agregan `_prueba_instalado/` y `.pytest_cache/`.

### Decisiones técnicas
- Ver `docs/ARCHITECTURE.md`, decisiones D1 a D7.
