# MuebleIA — arquitectura incremental (Fases 0-6)

Este documento describe lo que está implementado (`incremental.py`, `normalizador.py`,
las tablas nuevas de `schema.sql`, y la sección "Proyectos" de `web/`) y lo único que
queda abierto para un incremento futuro (OCR). Ningún módulo existente (`recetas.py`,
`muebles.py`, `calculo.py`, `cortes.py`, `exportar.py`, `biblioteca.py`, `detector.py`,
`geometria.py`, `planos.py`, `desarme.py`) fue modificado ni reescrito — `incremental.py`
los llama tal cual, y el resto de `web/` (app.js, desarme.js, estilos.css) no cambió su
comportamiento, solo se les agregó una entrada de menú y una guarda defensiva en el
manejador de envío de formularios (ver «Frontend» más abajo).

## Por qué esta base

Antes de este cambio, cada "mueble" en DesignCarp era una fila aislada dentro de un
presupuesto: sin noción de "proyecto/obra", sin versionado de los planos subidos, y sin
ninguna forma de notar que un plano ya se había subido antes o que dos muebles de dos
planos distintos eran, en realidad, el mismo. MuebleIA agrega esa capa (proyectos →
documentos → páginas → observaciones con evidencia y confianza → instancias de mueble)
sin tocar nada de lo que ya funciona.

## Fase 0 — Qué se encontró en el código real

- **Migraciones** (`db.py`): `schema.sql` se aplica con `executescript`; las columnas
  nuevas en tablas existentes van en el dict `COLUMNAS`, comprobado contra
  `PRAGMA table_info` antes de cada `ALTER TABLE`. Se siguió exactamente ese patrón:
  10 tablas nuevas en `schema.sql` (todas `CREATE TABLE IF NOT EXISTS`) y una sola
  entrada nueva en `COLUMNAS` (`muebles.instancia_id`).
- **`muebles`** ya es la "instancia" de hoy, pero atada a un `presupuesto_id`, sin
  versionado ni deduplicación — cada alta es un `insertar` sin chequeo.
- **`planos`**: una fila por archivo subido, sin hash de ningún tipo.
- **Reconocimiento**: dos caminos desconectados — `detector.py` (texto/regex, sin
  bounding box) y `geometria.py` (vectorial con pdfplumber, el único que da bounding
  box real, usado solo desde `desarme.py`). `planos.cotas()` extrae medidas del texto
  del PDF con el formato argentino (`0,60`, `2,35`).
- Se verificó (migración probada contra una copia de la base real, nunca la real en
  uso) que la migración no pierde datos y es segura de correr dos veces.

## Decisiones de diseño tomadas

1. **`muebles_instancias` vs. `muebles`**: son tablas separadas. `muebles.instancia_id`
   es una columna nueva, nullable — ningún `insertar("muebles", ...)` existente cambia.
2. **`documentos` vs. `planos`**: no se duplica el almacenamiento. `registrar_documento()`
   guarda el archivo con la misma convención que `planos.subir()` (UUID en la carpeta
   `planos/`) e inserta una fila en la tabla `planos` ya existente; `documentos.
   plano_id_legacy` apunta a ella. Así `/api/planos/<id>/imagen/<n>` y `desarme.ver()`
   siguen funcionando sin que `planos.py` se toque.
3. **Versionado**: explícito, nunca adivinado. Un documento nuevo es `version_documento=1`
   de una cadena propia; si se sube con `reemplaza_documento_id=<id>`, pasa a ser la
   siguiente versión de esa cadena y el documento anterior queda `estado='superado'`.
   Adivinar el linaje por nombre de archivo violaría el principio de no decidir
   automáticamente lo que debe confirmar una persona.
4. **Deduplicación de muebles — la parte más delicada**: **el nombre nunca es
   criterio de deduplicación.** Cada observación de un mueble (ya sea detectado por
   texto o reconocido por geometría) crea **siempre** una instancia nueva en
   `muebles_instancias`, incluso si su `fingerprint` (hash determinista de proyecto +
   tipo + ambiente + medidas redondeadas a 50 mm) coincide exacto con una instancia ya
   existente. La coincidencia — exacta o parcial — se calcula aparte
   (`generar_candidatos`) y queda en `posibles_coincidencias` con `estado_revision=
   'pendiente'`. **Nada se fusiona solo.** El puntaje (0-100, siempre explicado en
   `razones_json`): fingerprint exacto +50, mismo ambiente +15, mismo tipo +15, por
   cada medida con diferencia ≤20 mm +7, por cada medida con diferencia >100 mm −10
   (piso 0). Se crea una fila en `posibles_coincidencias` solo si el puntaje llega a
   40 (`incremental.PUNTAJE_MINIMO`). Determinista, sin IA, documentado en código.

## Decisiones de diseño — Fases 4-6

5. **Vistas (Fase 4)**: `geometria.py` no expone los límites de cada zona INTERIOR/
   EXTERIOR/PLANTA fuera de sí mismo, y no se lo modifica para no arriesgar su
   comportamiento ya probado. Por eso cada página procesada genera **una** fila en
   `vistas` que cubre toda la página: `tipo='interior'` y `confianza=90` si
   `geometria.leer()` reconoció algo, `tipo='desconocida'` y `confianza=30` si no. Las
   observaciones de tipo `cuerpo_geometria` quedan ligadas a esa vista (`vista_id`); las
   de texto (`ambiente`, `mueble_detectado`, `dimension` por cotas) no, porque no
   dependen de una zona dibujada. Es una simplificación deliberada, no una vinculación
   geométrica fina — queda anotada por si en un incremento futuro hace falta más detalle.
6. **Puntaje con pesos y umbral configurables (Fase 4)**: lo que antes eran constantes
   en `incremental.py` ahora son claves en la tabla `config`
   (`incremental_puntaje_minimo`, `incremental_peso_fingerprint`,
   `incremental_peso_ambiente`, `incremental_peso_tipo`, `incremental_peso_dimension_cerca`,
   `incremental_peso_dimension_lejos`), leídas en cada llamada a `generar_candidatos()`.
   Se pueden ajustar sin tocar código ni reiniciar nada (mismo mecanismo que el resto de
   la configuración de la app). Deliberadamente no se agregó una pantalla para editarlos:
   son un ajuste fino, no algo que una persona de 50+ necesite ver a diario.
7. **Despiece en borrador (Fase 5)**: `confirmar_instancia()` no reinterpreta a mano lo
   que ya se leyó del plano — vuelve a llamar a `geometria.leer()` y `desarme.desarmar()`
   tal cual existen, sobre la misma página de origen (ubicada siguiendo
   `observaciones.instancia_id` → `pagina_id` → `documentos.plano_id_legacy`). Solo
   funciona para instancias que vienen de un `cuerpo_geometria` (hay medidas leídas); una
   instancia detectada solo por texto no tiene de dónde sacar un despiece, y adivinarlo
   violaría el principio de no inventar lo que no está en el plano — ahí el error es
   explícito y dirige a usar una receta a mano. Cada confirmación agrega una fila nueva
   en `recetas_versiones` (`version` siguiente): **nunca pisa una versión anterior**, el
   historial de despieces de cada instancia queda completo.
8. **Perfil constructivo (Fase 6)**: tabla nueva `perfiles_constructivos` (espesor, luz,
   retiro, fondo) por proyecto; `perfil_de(proyecto_id)` devuelve el más reciente o, si
   no hay ninguno, los valores por defecto que ya usaba `desarme.ver()`. Es el único
   parámetro de fabricación expuesto en la pantalla de revisión — las reglas de
   `desarme.desarmar()` en sí (holguras, fórmulas de piezas) no se tocan ni se vuelven
   configurables en este incremento, siguen siendo las de siempre.
9. **Coincidencias y descartes — solo por acción humana explícita**: `/coincidencias/
   <id>/resolver` con `{"decision":"fusionar"}` es la ÚNICA forma en que dos instancias
   dejan de ser independientes, y es una decisión de la persona, no del programa. La
   instancia disuelta no se borra: pasa a `estado='fusionada'` (trazabilidad completa),
   sus observaciones se reasignan a la que queda, y cualquier otra coincidencia
   pendiente que la involucraba se resuelve automáticamente (ya no tiene sentido
   revisarla) — eso no es una fusión automática de identidad, es la consecuencia directa
   de la decisión que la persona ya tomó. `{"decision":"rechazar"}` solo descarta la
   propuesta; ninguna instancia cambia. `/instancias/<id>/descartar` marca un falso
   positivo del detector de texto (`estado='descartada'`), también por acción explícita.

## Frontend — pantalla de revisión (sección «Proyectos»)

Sección nueva en `web/` (`proyectos.js`, sumado a `index.html` y a la lista `SECCIONES`
de `app.js`) que cubre el flujo completo: crear un proyecto, subir un plano (con la
opción de marcarlo como nueva versión de uno ya subido), procesarlo, ver cada mueble
detectado con su estado, revisar sus posibles coincidencias (Fusionar / No es el mismo),
confirmar una instancia para generar su despiece, descartar falsos positivos, y guardar
un perfil constructivo por proyecto. Reutiliza los mismos helpers y clases de
`app.js`/`estilos.css` (`campo`, `tabla`, `boton`, `.etiqueta`, `.aviso`, `.panel`) —
no se agregó CSS nuevo. Para que sus propios formularios (que usan `data-incrruta`, no
`data-ruta`) no disparen también el manejador genérico de envío de `app.js`, éste
recibió una guarda de una línea (`if (!ruta) return;`) antes de intentar `api(undefined,
...)` — no cambia ningún formulario existente, todos ya traían `data-ruta`.

## Qué quedó implementado (Fases 1-3)

- **Fase 1** — `schema.sql`: `proyectos`, `documentos`, `paginas`, `vistas`,
  `muebles_instancias`, `procesamientos`, `observaciones`, `evidencias`,
  `recetas_versiones`, `posibles_coincidencias`, `perfiles_constructivos`. `db.py`: una
  columna nueva (`muebles.instancia_id`) y seis claves nuevas en `CONFIG_INICIAL`
  (los pesos y el umbral de `generar_candidatos()`, ver decisión 6 más abajo).
- **Fase 2** — `incremental.py` (blueprint `/api/incremental`): registrar proyectos y
  documentos (con deduplicación por hash SHA-256 del archivo y versionado explícito),
  extraer páginas (huella por página = texto, cotas y un render reducido de lo visible,
  para detectar también cambios solo gráficos), clasificarlas
  (`nueva`/`igual`/`modificada`/`eliminada`),
  procesarlas (reutilizando `planos.texto_de/cotas/pagina_de` y, cuando hay dibujo
  vectorial reconocible, `geometria.leer` — envuelto en `try/except` porque la mayoría
  de las páginas no cumplen su mínimo), fingerprint determinista y generación de
  candidatos de coincidencia.
- **Fase 3** — `normalizador.py` (funciones puras, sin rutas): convierte la salida de
  `detector.analizar`, `planos.cotas` y `geometria.leer` en observaciones con la forma
  `{"tipo","valor","pagina","bounding_box","metodo","confianza","evidencia"}`.
  `evidencia.clase` es `"leída"` (medido: cotas/geometría), `"inferida"` (palabra clave
  inequívoca, `detector.seguro=True`) o `"suposición"` (habitual en el ambiente,
  `detector.seguro=False`), con confianza 90 o 30 (sobre 100) respectivamente.

Una página clasificada `igual` no se analiza otra vez: copia sus observaciones para que
la versión nueva mantenga la relación con las mismas instancias, mientras las evidencias
siguen apuntando a la página fuente original. Así se evita duplicar reconocimiento y no
se pierde trazabilidad entre versiones.

Pruebas: `test_incremental.py` (mismo patrón que `test_recetas.py`) cubre, además de los
cuatro casos de Fase 1-3 (subir el mismo archivo dos veces, procesar el mismo documento
dos veces, una nueva versión con una página igual y otra modificada, y dos instancias
con el mismo fingerprint que quedan `pendiente` sin fusionarse), los de Fase 4-6: que
cada página genere su fila en `vistas`; fusionar una coincidencia (la disuelta queda
`fusionada`, no se borra) y rechazar otra (ninguna instancia cambia); descartar una
instancia; guardar y leer un perfil constructivo por proyecto; `confirmar_instancia()`
sin geometría (error claro) y con geometría (genera la versión 1 del despiece, confirmar
de nuevo genera la versión 2 sin pisar la 1); y que cambiar el puntaje mínimo en
`config` cambie el resultado de `generar_candidatos()` sin tocar código. Fixtures
sintéticos en `fixtures/` (sin PDFs privados ni reales), generados con `pypdfium2` —
ver `fixtures/generar.py`.

## Nota de actualización

Este documento describe el diseño incremental original. El OCR opcional (Tesseract local) y las Fases 2 a 10
se implementaron posteriormente: ver `docs/ARCHITECTURE.md` y `docs/IMPLEMENTATION_PLAN.md`.

## Qué quedó sin implementar (en la primera versión)

Una sola cosa, deliberadamente: **OCR como extensión desacoplada**. Hoy ninguna página
pasa por OCR — `detector.py` y `planos.cotas()` solo leen texto que el PDF ya tiene
embebido; un plano escaneado (imagen sin texto) no genera `mueble_detectado` ni
`dimension` por cota, aunque si tiene dibujo vectorial reconocible sí puede dar
`cuerpo_geometria` (igual que ya pasa hoy con `desarme.ver()`, sin este incremento). El
pedido original lo planteaba como una pieza opcional y separada del resto, así que se
deja afuera a propósito: agregar reconocimiento óptico de caracteres es una decisión de
producto en sí misma (qué motor, qué costo, qué tan confiable para medidas en mm) que
merece su propia propuesta, no colarse adentro de este incremento.

Todo lo demás del pedido original — vinculación de vistas, integración con despiece,
perfil constructivo, y la pantalla de revisión humana — ya está implementado y se
describe arriba.
