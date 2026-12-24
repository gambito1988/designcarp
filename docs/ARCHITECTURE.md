# ARCHITECTURE

## Arquitectura actual (en 098dfdb)

Es una aplicación local de un solo usuario:
- **Ventana:** pywebview carga `http://127.0.0.1:5001`.
- **Servidor:** Flask, con cinco blueprints (`app`, `muebles`, `planos`, `desarme`, `incremental`).
- **Datos:** SQLite, a través de los helpers de `db.py`.
- **Planos:** los PDF se guardan en `planos/` con nombre UUID y se procesan con pypdfium2 (render, texto, cotas)
  y pdfplumber (vectores, en `geometria.py`).
- **Frontend:** JS sin framework.

Dependencias entre módulos (simplificadas):

```
app ─┬─ calculo, cortes, exportar, precios_ejemplo
     ├─ muebles ── recetas, biblioteca, cortes
     ├─ planos ─── detector
     ├─ desarme ── geometria, biblioteca, muebles, planos, recetas
     └─ incremental ── desarme, geometria, normalizador, detector, planos
todos ── db
```

## Decisiones

### D1. Seguir con Flask + pywebview + SQLite

**Decisión:** no se migra a PySide6.

**Motivo:** ya funciona como aplicación de escritorio, tiene instalador y no requiere permisos de
administrador. PySide6 obligaría a rehacer toda la interfaz sin aportar nada que la especificación necesite
ahora. Si más adelante se necesita, se evalúa como una migración separada (§4 de la especificación).

### D2. El código existente no se mueve; lo nuevo va en un paquete

**Decisión:** los módulos de la raíz se quedan donde están y las rutas `/api/...` no cambian. El código nuevo
de dominio va en un paquete propio (`muebleia/`), que se crea en la Fase 1 cuando haga falta:

```
muebleia/
  domain/        entidades y estados (Medida, Evidencia, estados de hallazgo y de receta)
  pdf/           texto con coordenadas, cotas con unidad, escala, clasificación de página
  ocr/           interfaz de OCR intercambiable (motor nulo por defecto; Tesseract opcional)
  recognition/   vistas, candidatos, asociación entre vistas
  rules/         ConstructionRuleSet versionado
  recipes/       revisiones, snapshot, estados
  validation/    BLOCKER / WARNING / INFO
```

Los módulos actuales se adaptan de a poco para usar ese paquete, siempre con pruebas de regresión.

**Motivo:** son 4.600 líneas que funcionan y tienen pruebas. Moverlas todas juntas es riesgoso y no aporta nada
(§4: "No mover todo en la primera fase").

### D3. Migraciones numeradas (implementado en la Fase 0.5)

**Cómo funciona:**
- Cada migración vive en `migraciones/mNNN_nombre.py` y se registra explícitamente en
  `migraciones/__init__.py`. Así PyInstaller las incluye sin configuración extra (verificado).
- La versión del esquema se guarda en `PRAGMA user_version`. Cada migración aplicada queda anotada en la
  tabla `migraciones_aplicadas`.
- Antes de migrar una base que ya tiene datos, se guarda una copia completa en
  `copias/designcarp-AAAAMMDD-HHMMSS-antes-vN.db`.
- Cada migración corre en **una sola** transacción, que incluye el cambio de `user_version`. Si algo falla,
  la base queda exactamente como estaba.
- Si la base tiene una versión de esquema más nueva que la que conoce el programa, no se toca.
- `schema.sql` queda **congelado** como línea base (migración 001). Cualquier cambio de esquema futuro va en
  una migración nueva.
- Las tablas y columnas históricas no se borran (§14).

**Reversibilidad:** se vuelve atrás restaurando la copia previa (ver el README). Escribir migraciones "down"
en SQLite (que no permite quitar columnas de forma segura en todas las versiones) agrega riesgo sin un
beneficio real.

### D4. Carpeta de datos configurable

`DESIGNCARP_DATOS` define dónde están la base, `planos/` y `copias/`. Si no está definida, se usa la carpeta
del programa, como siempre. Las pruebas la usan para no tocar nunca los datos reales del taller.

### D5. Pruebas

- **pytest**, configurado para buscar solo en `tests/`:
  - `tests/unit/`: pruebas nuevas
  - `tests/integration/test_scripts_legados.py`: corre los tres scripts originales, cada uno en su propio
    proceso, y verifica que no modifiquen la carpeta real
- Los scripts originales siguen funcionando solos (`python test_recetas.py`).

### D6. Reglas constructivas como datos (implementado en la Fase 5)

Los valores fijos de `desarme.py` (holgura de 26 mm, junta de 2 mm, fondo de 3 mm, tabla de bisagras,
descuentos, tornillos…) son ahora 25 reglas definidas en `muebleia/rules/reglas.py`. Cada una tiene valor,
unidad, texto, estado (`confirmada` o `sin_confirmar`) y origen.

**Precedencia**, de menor a mayor:
1. valor habitual del taller, sin confirmar;
2. reglas del taller (`reglas_constructivas` sin proyecto);
3. reglas del proyecto;
4. la placa o el herraje elegidos, si su ficha trae ese dato (§11: el espesor sale del material; holguras,
   luz, junta y bisagras por alto, de la ficha).

**Versiones:** cada guardado crea una versión nueva, que no se modifica ni se borra (triggers). Guardar
recalcula los despieces que dependen de esas reglas. Si algo cambió, agrega una versión de despiece con las
diferencias y con la versión de reglas usada (`recetas_versiones.reglas_id` y un resumen en
`parametros_json`). Un mueble con un conflicto o un cambio sin revisar no se recalcula.

**Comportamiento:**
- Sin reglas cargadas, el despiece sale con los mismos números que antes (verificado en 192 combinaciones
  contra la versión anterior de `desarme.py`).
- Cada regla sin confirmar que el despiece usó es un **BLOCKER** de §16. El borrador se puede usar, pero no
  se puede liberar para fabricación (eso se exige en la Fase 6). Antes se había propuesto WARNING: la §16
  define BLOCKER como "impide validar o liberar", que es exactamente esto.
- Cada pieza dice con qué fórmula salió (con los números) y qué reglas usó.
- Las perforaciones de bisagra solo se generan si la ficha define diámetro, profundidad, distancia al canto
  y a los extremos (y el reparto, si hay más de dos). De qué lado van las bisagras se define en el editor
  (Fase 7).

**Herrajes:** `herrajes_modelos` guarda la ficha. Corregirla carga una versión nueva y las reglas que elegían
la anterior pasan a la nueva. Lo importado queda "sin verificar" hasta que alguien lo confirma.

**Catálogos:** placas y cantos son filas de `materiales` con categoría (el mismo precio que usan los
presupuestos). Se exportan e importan en JSON; importar solo agrega.

**Motivo:** no perder una función que ya se usa y, a la vez, cumplir "no inventar holguras" (§10 y §11).

**Pendiente:**
- Las recetas de `biblioteca.py` (presupuestos) siguen con descuentos escritos en sus fórmulas (26, P−20,
  P−80). Decisión de la Fase 6: quedan como recetas **para presupuestar**, con un aviso en la sección
  Recetas. La receta de fabricación sale de un mueble de un proyecto (D11), con el motor de reglas.
- El montaje del fondo solo admite "aplicado": `desarme.py` no sabe armar un fondo embutido.

### D7. OCR intercambiable (implementado en la Fase 2; decidido por el usuario)

`muebleia/ocr` define dos motores:
- **MotorNulo:** no reconoce nada. Se usa si Tesseract no está instalado o si el ajuste `ocr_motor` vale `ninguno`.
- **MotorTesseract:** llama al programa `tesseract` de la PC. Se busca en `TESSERACT_CMD`, en el PATH y en las
  carpetas habituales de Windows.

**Cómo se llama a Tesseract:** la imagen se pasa por la entrada estándar (sin archivos temporales) y el
resultado se lee en formato TSV, con `--psm 11` (texto disperso), en español e inglés si están instalados.

**Motivo:** Tesseract es un programa externo y complica el instalador. Sin OCR, la app sigue funcionando
igual: las páginas escaneadas quedan con un aviso de "no se leyó".

**Privacidad (§19):** la imagen nunca sale de la PC.

### D8. Lectura de página (Fase 2)

`muebleia/pdf` separa cada paso de la lectura en funciones puras que se pueden probar sueltas:

| Módulo | Qué hace |
|---|---|
| `transformacion` | conversión exacta entre puntos PDF y píxeles en las 4 rotaciones, verificada contra pdfium |
| `texto` | texto digital o de OCR, con la caja de cada carácter |
| `clasificar` | tipo de página, con umbrales documentados |
| `cotas` | cotas, escalas y unidades declaradas |
| `pagina` | orquesta los pasos anteriores |

**Reglas para las medidas:**
- Un entero sin unidad no se toma, salvo que la hoja declare la unidad.
- Un "2,40" en una hoja con "cotas en cm" queda **ambiguo**, sin valor en mm.
- La escala se registra pero no se usa para medir. Medir en el dibujo exige calibrar con cotas, y eso hoy
  solo lo hace `geometria.py`. La calibración general queda para el editor 2D (Fase 7).
- Una cota leída por OCR toma la confianza **mínima** de sus palabras.
- El OCR solo se aplica dentro de las zonas de imagen, y se descartan las palabras que se superponen con
  texto digital.

`planos.cotas()` (pantalla Planos y `geometria.leer`) no cambia.

### D9. Vistas y asociación entre vistas (Fase 3)

`muebleia/recognition` hace los pasos 7 y 9 de la §6.2 y la §7 con reglas fijas, sin IA.

**`vistas.detectar`**
- Agrupa los trazos por cercanía para encontrar los límites de cada dibujo. Descarta el marco de la hoja.
- Busca rótulos de vista: "VISTA FRONTAL", "PLANTA", "CORTE A-A"… Un "frente" o un "lateral" sueltos no
  cuentan, porque también son nombres de piezas.
- En la misma línea del rótulo toma el código del mueble y la escala.
- Asigna cada rótulo a su dibujo, y cada cota a la vista que la contiene.
- En una hoja vectorial, un rótulo sin dibujo no es una vista.

**`asociar.evaluar`**
- Calcula un puntaje explicable con la lista de evidencias a favor y en contra.
- Criterios: código, dimensiones compatibles según el tipo de vista y alineación en proyección.
- El nombre del ambiente o del mueble no cuenta (§7).
- Solo propone: confirma o rechaza una persona.

**Cómo se guarda (`incremental.py`)**
- Las vistas leídas se guardan y no se modifican.
- Las correcciones cambian `tipo` o `codigo` y quedan en el historial.
- Las asociaciones pendientes se recalculan al corregir una vista.

**Versiones de un plano:** las hojas iguales de una versión nueva heredan sus vistas y asociaciones con las
revisiones hechas.

**Coordenadas:** todo se calcula en la hoja tal como se ve (rotación aplicada). La caja se guarda en % y en
puntos PDF.

**Forms XObject:** `muebleia/pdf/objetos.py` lleva a la página las cajas de lo que está dentro de un form,
acumulando sus matrices. pdfium las da en coordenadas del form; se verificó con forms anidados.

**Límites de esta fase:**
- Las asociaciones se buscan dentro de un mismo documento. Entre documentos distintos lo resuelve la
  identidad de la Fase 4 (D10).
- Las dimensiones de una vista son la cota mayor en cada dirección: es una pista para asociar, no una
  medida del mueble.

### D10. Reconocimiento incremental e identidad de muebles (Fase 4)

**Procesar un documento** es una sola transacción (§8.3). Si algo falla, se deshace todo y el
procesamiento queda `fallido`; se puede volver a intentar.

**Páginas:** se emparejan con las de la versión anterior por la huella de contenido, no por el número. Una
hoja que cambió de lugar es "igual" y hereda lo revisado. Cada página guarda con qué versión del motor se
leyó. Si es anterior a `VERSION_MOTOR`, se vuelve a leer: lo leído antes queda con `vigente=0`, no se borra.

**Candidatos:** cada página se lee sin crear muebles. Después se arman los candidatos:
- cada cuerpo de `geometria.py`;
- cada grupo de vistas asociadas, o cada vista suelta con código;
- el texto, solo en páginas sin otro candidato.

**Identidad (`muebleia/recognition/identidad.py`, funciones puras):** cada candidato se compara con cada
mueble del proyecto. El puntaje es explicable, con cada factor escrito como evidencia a favor o en contra:
- código;
- ubicación escrita en la hoja ("DORMITORIO 2");
- ambiente;
- tipo de mueble según el texto (solo una pista);
- dimensiones;
- si viene del mismo plano o de una versión de él.

Los pesos y umbrales se pueden cambiar en la tabla `config` con claves `identidad_<clave>`.

**Estado:** sale en un orden fijo; ante la duda, se pregunta:
1. CONFLICT si el candidato se contradice, coincide con dos muebles o contradice una cota del mismo plano.
2. UNRESOLVED si no hay con qué identificarlo.
3. Con el mismo código y sin lugar distinto:
   - MODIFIED si cambió alguna dimensión;
   - MATCHED_EXISTING si viene de una versión del mismo plano o agrega vistas;
   - si no, POSSIBLE_DUPLICATE.
4. Sin código, por puntaje: alto y sin nada en contra se une; medio es POSSIBLE_DUPLICATE; bajo es NEW.

Dos muebles iguales en lugares distintos son dos muebles.

**Qué hace cada estado:**
- Solo NEW crea un mueble.
- MATCHED_EXISTING suma las vistas y los datos al mueble existente.
- Los demás no tocan ningún mueble hasta que una persona decide en la bandeja de revisión.
- Un CONFLICT o un MODIFIED pendiente bloquea el despiece (BLOCKER).

**Decisiones:** `mismo`, `distinto` o `descartar` quedan en el historial con el puntaje y los factores. Al
aceptar un MODIFIED se registra `instancia_modificada` con las medidas antes y después.

**Límites:**
- El ambiente que da el detector es una categoría ("dormitorio"): no distingue dos dormitorios. Lo que
  distingue es la ubicación escrita en la hoja.
- La huella de página todavía usa un render (auditoría #5).

### D11. Revisiones de receta, validación y aprobación (Fase 6)
**Qué es una revisión:** cada fila de `recetas_versiones` es una revisión de la receta de un mueble
(RecipeRevision). Al crearla se calcula la **receta completa** (`muebleia/recipes/receta.py`, función pura) y
se guarda como snapshot en `receta_json` con su hash SHA-256:
- identificación (mueble, código, proyecto, ambiente, revisión) y origen (documento, versión, página, hash);
- medidas exteriores (VECTOR_DERIVED, sin revisar) y jerarquía mueble → módulo → pieza;
- piezas con código único `{mueble}-{módulo}-{nn}`, material, espesor con su origen, veta, cantos (lados,
  material, metros), mecanizados, fórmula, reglas y evidencia;
- placas (m²), cantos (metros), herrajes con modelo y material, pasos de armado con dependencias, controles;
- conflictos (BLOCKER), advertencias y preguntas (WARNING).

No completa nada que falte: sin placa elegida la pieza queda sin material (BLOCKER); una placa con veta
pregunta la dirección; una pieza que no entra en la placa (ni girada, si no tiene veta) es BLOCKER.

**Estados (§9)**, en castellano en la base:

| Base | Especificación |
|---|---|
| `borrador` | DRAFT |
| `en_revision` | NEEDS_REVIEW |
| `validada` | VALIDATED |
| `liberada` | RELEASED_FOR_PRODUCTION |
| `reemplazada` | SUPERSEDED |

**Transiciones** (`muebleia/recipes/estados.py`):
- **Validar:** solo la revisión vigente (la última), en borrador o en revisión. Pasa a validada si no hay
  ningún BLOCKER (conflictos de la receta, hallazgos sin resolver en la bandeja, reglas sin confirmar) y una
  persona tildó que revisó las medidas exteriores contra el plano; si no, queda en revisión con la lista.
- **Aprobar y liberar:** solo una validada y vigente. Se vuelve a comprobar que no haya BLOCKER (por ejemplo,
  un plano nuevo que la contradiga). Queda una fila en `aprobaciones` con quién, cuándo, el hash exacto y
  las notas. Las revisiones anteriores del mismo mueble pasan a reemplazadas.
- **Cambios:** recalcular crea otra revisión en borrador (si el hash no cambió, no crea nada). La liberada
  sigue vigente para fabricar hasta que se libere la nueva.

**Inmutabilidad (triggers de m007):** lo calculado de una revisión no se modifica; solo cambian el estado y
su motivo. Una liberada o reemplazada solo puede pasar a reemplazada. Ninguna revisión se borra. Las
aprobaciones solo se agregan.

**Exportar (§18):** JSON `muebleia-receta` v1 con el snapshot, el estado y la aprobación. Solo una liberada
lleva `orden_de_fabricacion: true`; las demás llevan el aviso "NO ES UNA ORDEN DE FABRICACIÓN". El Excel y
el PDF de fabricación quedan para la Fase 9.

**Presupuesto:** una revisión se agrega a un presupuesto en borrador con sus placas y cantos. Los herrajes
usan el material vinculado a su modelo, o el que se elija en ese momento. `muebles.receta_version_id` la
vincula. Un presupuesto aprobado no cambia de estado; se duplica (`presupuestos.duplicado_de`).

**Límites:**
- La revisión de "campos críticos" cubre las medidas exteriores. Desde la Fase 7 también se cumple revisando
  campo por campo en el editor 2D (D12).
- Hay un solo usuario (`local`): la aprobación registra ese usuario.

### D12. Editor 2D y correcciones con procedencia (Fase 7)
**Modelo editable** (`muebleia/editor/modelo.py`, funciones puras): la lectura del plano (`geometria.leer`)
no se toca. Las correcciones se aplican encima, sobre una copia, y cada campo dice:
- su valor;
- lo que dice el plano;
- su fuente: VECTOR_DERIVED o MANUAL;
- si alguien lo revisó;
- qué corrección lo cambió.

Campos que se pueden corregir:
- profundidad y zócalo;
- ancho y alto de cada módulo;
- ancho y alto de cada puerta;
- alto de cada cajón;
- cantidad de estantes, barrales, divisiones y bandejas.

Agregar o quitar puertas y cajones necesita sus medidas: hace falta una lectura
nueva del plano (el asistente tampoco lo hace, ver D15).

**Correcciones (m008):** `correcciones` solo agrega filas: `correccion`, `confirmacion` ("coincide con el
plano") o `retiro` (vuelve a valer el plano). La vigente de cada campo es la última. Cada fila guarda:
- el valor del plano en ese momento, el anterior y el nuevo;
- el motivo, que es obligatorio al corregir;
- el usuario;
- la revisión de receta que se calculó con ella.

**Recalcular:** confirmar, recalcular y corregir parten siempre de la lectura del plano más las correcciones
vigentes. Cada revisión guarda en `despiece_json` la `lectura` (corregida), la `lectura_plano` y la
`procedencia`.

La receta (D11) lleva por medida exterior su fuente, si está revisada, el valor del plano y la corrección.
También lista las correcciones aplicadas, y cada pieza dice qué correcciones usó. Revisar las tres medidas
exteriores campo por campo cumple los "campos críticos" de §16 sin el tilde global.

**Bloqueos nuevos (BLOCKER):**
- **Conflicto:** la corrección o confirmación se hizo cuando el plano decía otra cosa (llegó una versión
  nueva). Decide una persona: corrige de nuevo, confirma o retira.
- **Coherencia:** solo en módulos corregidos. Se detecta cuando las puertas ya no suman el ancho del módulo,
  una puerta queda más alta que el módulo o los cajones suman más que su alto. Lo leído sin tocar se revisa
  en la bandeja.

**Vista previa:** calcula con las correcciones pedidas sin escribir nada y muestra:
- valores antes y después, y lo que dice el plano;
- piezas afectadas;
- bloqueos nuevos;
- el esquema resultante.

Aplicar exige motivo y crea una revisión nueva en una transacción. Si algo falla, no queda nada a medias.

**Interfaz (`web/editor.js`):**
- **Árbol** ambiente › mueble › módulo › componente › pieza. Hay uno del proyecto y uno del mueble.
- **Lienzo:** el render de la página del plano con capas de vistas, cotas y selección. Cada cota dice qué
  medidas del modelo tienen su mismo valor en el plano.
- **Esquema 2D** de frente, planta y lateral, con cotas. Es derivado del modelo: estantes, divisiones y
  cajones van en posición aproximada, marcada así, porque el plano no la indica.
- **Selección:** elegir una pieza la resalta en el esquema y resalta en el plano las cotas de las que
  salieron sus medidas.

**Límites:**
- Las cotas se relacionan con los campos por valor (±1 mm) dentro de las vistas del mueble, no por geometría.
- No hay edición arrastrando sobre el dibujo: se corrigen números.

### D13. Vista 3D derivada de la receta (Fase 8)
**Motor:** WebGL propio, sin dependencias nuevas. La comparación con Three.js, Babylon.js, CSS 3D y Canvas 2D
está en `docs/POC_3D.md`.

**Ensamblado** (`muebleia/modelo3d/ensamble.py`, funciones puras): `ensamblar(lectura, receta)` ubica cada
pieza de la receta como una caja alineada a los ejes, con sus medidas de corte exactas. Ejes:
- x de izquierda a derecha;
- y hacia arriba, con 0 en el piso;
- z de adelante hacia atrás, con 0 en la cara del frente.

Las posiciones salen de las reglas que usó la receta (espesor, fondo, luz, junta, retiro, holguras). No se
inventa ningún valor nuevo. Cada sólido lleva código, módulo, componente, material y si está en posición
aproximada. Una pieza que no se sabe ubicar se muestra al costado y se avisa (`sin_ubicar`).

**Coherencia** (`verificar`): se comprueba en cada carga y en cada vista previa:
- hay tantos sólidos por código como la cantidad del despiece;
- cada sólido tiene las medidas de corte de su pieza;
- la caja de cada módulo coincide con el rectángulo del esquema 2D de frente;
- el módulo apoya sobre el zócalo;
- la profundidad total es la del modelo.

Si algo no coincide, la vista lo lista. Las pruebas recorren varios muebles de ejemplo y controlan además
que las piezas no aproximadas no se superpongan.

**Interfaz** (`web/modelo3d.js`, pestaña "3D" del esquema del editor):
- girar arrastrando y acercar con la rueda;
- cámaras: en perspectiva, de frente, de costado y desde arriba;
- explotar por componente;
- ocultar componentes;
- colores por material;
- elegir una pieza con el mouse: se usa el mismo panel de selección del 2D.

En la vista previa de una corrección se ve el 3D resultante antes de aplicar.

**Límites:**
- Estantes, divisiones, bandejas y cajones van en posición aproximada (más claros), porque el plano no la
  indica.
- No hay texturas, veta ni cantos dibujados.
- El 3D no se edita: las correcciones se hacen en números.
- Exportar a Excel o PDF queda para la Fase 9.

### D14. Orden de fabricación, plan de corte y exportaciones (Fase 9)
**Optimizador** (`cortes.py`): se conserva la heurística guillotina existente (§17). Se comprobó con 300 casos
al azar que la distribución es idéntica a la anterior. Agrega:
- "gira" por pieza: con veta no se gira, y el largo de la pieza va a lo largo de la placa;
- los cortes de cada placa (sentido y largo);
- los retazos que quedan: son reutilizables si sus dos lados llegan al sobrante mínimo, un parámetro de
  pantalla de 100 mm por defecto;
- `metricas()` y `validar()`.

`validar()` comprueba que ninguna pieza quede fuera de la placa útil, que ninguna se superponga ni quede a menos
de un kerf de otra, que ninguna esté girada si no se podía girar, y que cada pieza esté contada una vez. El
tiempo de corte no se estima porque faltan datos de la máquina. Defectos, disponibilidad y prioridad de placas
no están modelados.

**Plan desde el snapshot** (`cortes.de_receta`): usa solo la receta guardada (placa, medida, veta y cantidad de
cada pieza). Cada unidad lleva su código. Cambiar el catálogo después no cambia una orden ya emitida. Una pieza
sin placa o sin medida de placa no se planifica: queda como BLOCKER del plan.

**Documento único** (`muebleia/exports/orden.py`, función pura): arma, a partir de `exportar_receta` más el
plan:
- la cabecera: mueble, revisión, fecha, estado, aprobación, origen, medidas, reglas, huella de la receta y
  parámetros;
- once tablas: piezas, placas, cantos, herrajes, mecanizados, advertencias, armado, controles, plan,
  piezas por placa y sobrantes;
- las placas a dibujar.

Cada celda guarda su valor y su texto, formateado una sola vez con `texto()`. La huella es el sha256 del
contenido.

Las salidas son cuatro vistas del mismo documento:
- **Pantalla** (`web/orden.js`): dibuja los textos.
- **Excel** (`exportar.libro_orden`): guarda los valores con formato numérico.
- **PDF** (`muebleia/exports/pdf.py`): escritor propio de PDF 1.4 con Helvetica WinAnsi, sin dependencias.
- **JSON:** la exportación de la receta más el documento.

Las cuatro muestran la huella. Las pruebas releen el Excel (openpyxl) y el PDF (pdfplumber) y los comparan con
el documento. Una receta no liberada lleva el aviso "NO ES UNA ORDEN DE FABRICACIÓN" en las cuatro.

**Límites:**
- La heurística no garantiza el óptimo.
- Las medidas no descuentan el espesor del tapacanto (como antes).
- El presupuesto sigue con su vista para imprimir. El PDF propio es el de la orden de fabricación.

### D15. Asistente con acciones confirmadas (Fase 10)
**Principio:** el intérprete propone y el programa calcula. Un pedido en castellano se convierte en acciones de
un catálogo cerrado (`muebleia/ai/acciones.py`). No hay acciones para borrar, validar, aprobar ni liberar.
- **Consultas** (resumen, muebles de un ambiente, qué cambió con un plano, explicar la receta, calcular placas):
  se responden enseguida y no escriben nada fuera del registro.
- **Cambios** (analizar planos, cambiar una cantidad, corregir una medida, cambiar el espesor, generar la receta):
  quedan propuestos hasta que una persona los confirma.

**Recorrido de un cambio** (`asistente.py`):
1. Se valida el esquema (sin campos de más, tipos y rangos) y el alcance: cada id tiene que ser del proyecto.
2. La vista previa sale del mismo código que la ejecución: la del editor (D12), o la operación real dentro de
   una transacción que se deshace.
3. Se guarda la base: última revisión, correcciones, reglas y lo aprobado. Si algo de eso cambió al confirmar,
   la propuesta vence. Así, si una receta se libera después de proponer, hay que pedirlo de nuevo y ver el aviso.
4. Si toca una receta liberada o un presupuesto aprobado, hace falta además una aceptación explícita. Lo aprobado
   no se modifica en ningún caso: el cambio crea una revisión en borrador.
5. Si falla, se deshace todo y queda registrada como `fallida`.

**Intérpretes:**
- **Local** (`local.py`, por defecto): reglas en castellano, sin internet. Si falta un dato o el mueble nombrado
  no existe, pregunta en vez de suponer.
- **Claude** (`claude.py`, opcional): desactivado hasta que alguien acepta qué se envía. La pantalla muestra el
  resumen exacto. No salen los PDF, los clientes, los precios, ni los nombres del proyecto o de los archivos; sí
  los nombres de ambientes y muebles. Es un solo pedido con herramientas estrictas, sin bucle: no ejecuta nada.
  La credencial la toma el SDK del entorno y no se guarda.

**Límites:**
- El paquete `anthropic` no está en `requirements.txt` ni en el instalador: ahí solo funciona el intérprete local.
- El adaptador de Claude se probó con un cliente simulado, no contra el servicio real.
- El intérprete local entiende un conjunto acotado de frases.
- Agregar o quitar puertas y cajones no es una acción: necesita sus medidas.
