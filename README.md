# DesignCarp

Presupuestos para carpintería. App local para Windows (Python, Flask y SQLite), un solo usuario.

## Cómo iniciarla

Doble clic en `iniciar.bat`. La primera vez crea el entorno e instala Flask (necesita internet).
Abre su propia ventana (no el navegador), sirviendo por dentro en http://127.0.0.1:5001

## Instalador para Windows

`build_instalador.bat` genera `dist_instalador\DesignCarp-Setup.exe`: un instalador que no requiere
tener Python instalado. Crea accesos directos (menú inicio y, si se elige, escritorio) y un
desinstalador; al desinstalar conserva la base de datos y las carpetas `copias/` y `planos/`.

Para compilarlo hace falta, en esta PC, Python (para PyInstaller, que empaqueta la app) e
[Inno Setup 6](https://jrsoftware.org/isinfo.php) (que compila `installer\DesignCarp.iss`; se puede
instalar con `winget install JRSoftware.InnoSetup`). Una vez generado, `DesignCarp-Setup.exe` se
puede copiar a cualquier PC con Windows sin instalar nada de eso ahí.

## Primeros pasos

1. Configuración: costo por hora, gastos fijos, margen y datos del local.
2. Materiales y Clientes.
3. Presupuestos: crear, agregar renglones y abrir "Vista del cliente" para imprimir o guardar PDF.

## Planos

En "Planos" se sube un PDF, se elige presupuesto y receta, y se tocan las cotas (en metros) para completar
las medidas en mm. **Materiales > Cargar precios de ejemplo** (`precios_ejemplo.py`): precios orientativos de internet o estimados.

Se pueden subir y analizar varios archivos a la vez (PDF, JPG o PNG; las imágenes no traen cotas).

En cada presupuesto: **Plano de cortes** (`cortes.py`, cortes guillotina con corte de sierra, margen y veta;
es una heurística, no la solución óptima) y **Exportar a Excel** (resumen interno, renglones, despiece y cortes).
El tipo de mueble se sugiere por el TEXTO del plano (`detector.py`): "Leído del plano" cuando está escrito y
"Suposición" cuando sale del ambiente. No reconoce dibujos ni verifica que las cotas sean correctas.
Los PDF quedan en `planos/` (no entran en la copia diaria de la base).

## Desarme desde el dibujo

En un plano abierto, **Desarmar en piezas** lee las líneas del PDF (`geometria.py`) y arma piezas, herrajes y
componentes con reglas explícitas (`desarme.py`). Solo funciona con PDF vectoriales que tengan una
"VISTA INTERIOR" rotulada y cuerpos dibujados con doble línea (probado con el plano de roperos).
La profundidad total incluye puerta, 2 mm de junta y fondo aplicado. Donde hay cajones o bandejas
detrás de puertas usa bisagras de gran apertura. Por defecto no lleva suplementos: exige bisagra de cero protrusión.
Flete e instalación se cargan como precio fijo, que se suma al final sin ganancia ni IVA agregados.
En cocina, baños y planta no lo intenta: usá recetas. Revisar siempre las medidas antes de cortar.

Los valores que no salen del plano (holguras, junta, descuentos, cantidad de bisagras, tornillos) son
**reglas constructivas**. Se ven y se editan en cada proyecto, o para todo el taller en Materiales. Cada una
muestra de dónde sale su valor. Las que nadie confirmó se usan para el borrador, pero **bloquean la
fabricación**. El espesor sale de la placa elegida, y las holguras y las bisagras, de la ficha del herraje
elegido. Cambiar una regla recalcula el despiece como versión nueva: la anterior queda guardada.

## Recetas

Medidas en mm. Variables: A ancho, H alto, P profundidad, E espesor de caja, Z zócalo,
L luz entre frentes, NP puertas, NE estantes, NC cajones.
E es un valor de la receta: si cambiás el material por otro espesor, cambiá también E.
El botón "Cargar biblioteca" agrega muebles frecuentes (`biblioteca.py`) con materiales sin precio
y horas en cero. Los descuentos son valores iniciales: revisarlos en el taller. BIS(alto) calcula bisagras.
Las placas se cobran por superficie usada más el desperdicio configurado (no por placa entera).
Estas recetas sirven para presupuestar: no son recetas de fabricación.

## Recetas de fabricación (Proyectos)

Cada despiece de un mueble de un proyecto es una revisión de su receta, con piezas codificadas, materiales,
cantos, herrajes, armado y controles. Estados: borrador → en revisión → validada → liberada para fabricación
(las anteriores quedan reemplazadas). Para validar no puede haber bloqueos y hay que tildar que se revisaron
las medidas exteriores contra el plano. Liberar pide una aprobación que queda registrada. Solo una receta
liberada se exporta como orden de fabricación. Una revisión se puede agregar a un presupuesto en borrador.

## Editor 2D (Proyectos)

"Abrir en el editor 2D" muestra el plano con las vistas y cotas leídas, el árbol del mueble y un esquema
de frente, planta y lateral. Elegí una pieza para ver de qué cotas salieron sus medidas.

Para corregir una medida, cambiá el número y apretá "Vista previa": muestra qué piezas cambian y si algo deja
de cerrar. "Aplicar" pide el motivo y crea una revisión nueva. Lo que decía el plano no se pierde, y "Volver
al plano" deshace la corrección. "Coincide con el plano" marca una medida como revisada.

## Vista 3D (editor)

La pestaña "3D" del editor muestra el mueble armado con las piezas del despiece. Arrastrá para girarlo, usá
la rueda para acercar y elegí desde dónde mirarlo. "Explotar" separa los componentes y los tildes ocultan
algunos (por ejemplo, las puertas para ver el interior). Hacé clic en una pieza para verla en el panel. Un
aviso confirma que 2D, 3D y despiece coinciden, o lista lo que no coincide.

## Orden de fabricación y plan de corte (Proyectos)

En cada revisión de receta, "Orden y plan de corte" muestra la orden completa:
- piezas, placas, cantos, herrajes y mecanizados;
- bloqueos y advertencias;
- el plan de corte con aprovechamiento, desperdicio, sobrantes reutilizables y cortes;
- el dibujo de cada placa, y el armado.

Se puede cambiar el corte de sierra, el margen y desde qué medida un retazo cuenta como sobrante. "Descargar
PDF", "Descargar Excel" y "Descargar JSON" bajan exactamente lo mismo que se ve: las cuatro salidas muestran
la misma huella. Todo sale de la receta guardada, así que cambiar el catálogo después no cambia una orden ya
emitida. Si la receta no está liberada, las cuatro salidas dicen "NO ES UNA ORDEN DE FABRICACIÓN".

El plano de cortes del presupuesto también muestra estas métricas y los sobrantes.

## Asistente (Proyectos)

El botón "Asistente" de un proyecto recibe pedidos escritos: "agregá dos estantes al M1", "cambiá el espesor a
25 mm", "calculá las placas", "¿por qué no puedo liberar?". Las consultas se responden enseguida. Los cambios
muestran antes qué valores, piezas y herrajes cambian, y **no se aplican hasta que los confirmes**. Si tocan una
receta liberada o un presupuesto aprobado, lo avisa y pide aceptarlo aparte: lo aprobado queda igual y se crea
una revisión nueva en borrador. Si falta un dato, pregunta. No valida, no libera y no borra. Todo queda registrado.

Funciona sin internet. De forma opcional se puede usar Claude para interpretar los pedidos: viene desactivado, la
pantalla muestra qué datos se envían y hay que aceptarlo. Requiere ejecutar la app desde el código, con
`pip install anthropic` y una credencial: `ant auth login` o `ANTHROPIC_API_KEY`
(ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart). El instalador no lo incluye.

## Incluido

Recetas de muebles con fórmulas y despiece, mano de obra por hora, ganancia e IVA por presupuesto,
clientes, materiales con fecha de precio, presupuestos con estados, cálculo de costo y precio,
presupuesto aprobado bloqueado (se duplica para cambiarlo), vista para imprimir y copia diaria de la base en `copias/`.

## Pendiente

Desarme de vistas sin interior (cocinas, baños), fondo embutido/ranurado y descuento de tapacanto en cortes.
(Para respaldo externo manual, **Configuración > Descargar copia de seguridad** baja una copia consistente de la base.)

La vista del cliente no es una factura. Confirmar con un contador los datos legales y el IVA.

## Lectura de planos y OCR (opcional)

En **Proyectos**, al procesar un plano el programa:
- clasifica cada página (vectorial, escaneada o mixta);
- encuentra las cotas en mm, cm o m, con su unidad original y de dónde salió;
- registra las escalas;
- con "Ver lo leído", muestra todo lo que encontró.

Toda medida queda **pendiente de revisión**.

También separa las **vistas** de cada hoja (frente, planta, lateral, corte, interior…). De cada una lee el
rótulo, el código del mueble y la escala, y le asigna sus cotas. Después propone qué vistas son del mismo
mueble, con las razones a favor y en contra. Vos confirmás o rechazás cada propuesta y podés corregir el tipo
o el código de una vista. Lo que leyó el programa se conserva, y cada decisión queda en el historial.

Cuando subís otro plano del mismo proyecto (una versión nueva, una hoja con una vista que faltaba o un
mueble más), el programa compara lo que encuentra con los muebles que ya tiene. Lo deja en la **bandeja de
revisión**:
- si es un mueble nuevo;
- si ya estaba (y le suma las vistas);
- si cambió de medidas;
- si podría estar repetido;
- si hay datos que se contradicen.

Nunca une ni borra un mueble solo. Un conflicto o un cambio de medidas sin revisar bloquea el despiece de ese
mueble hasta que decidas.

Para leer planos escaneados o fotos hace falta **Tesseract**, que se instala aparte y es gratuito:
`winget install UB-Mannheim.TesseractOCR`. Si no está instalado, la app funciona igual y avisa qué páginas
no pudo leer. Además del inglés que trae, conviene el castellano: copiar `spa.traineddata` (del repositorio
`tesseract-ocr/tessdata_fast`) en `C:\Program Files\Tesseract-OCR\tessdata` (pide permiso de administrador).
Tesseract corre en la PC: las imágenes no se envían a ningún servicio externo. Para desactivarlo,
en **Configuración > OCR para planos escaneados** se elige **Desactivado** (`ocr_motor` = `ninguno`).

## Interpretación visual opcional con Gemini

En la rama `feature/gemini-vision-planos`, **Proyectos** incluye un panel opcional para enviar un documento
del proyecto o un archivo puntual a Google Gemini con consentimiento explícito, compararlo contra la lectura
determinista local y revisar cada medida (confirmar, corregir o descartar) sin sobrescribir la propuesta
original. Requiere `.venv\Scripts\python -m pip install -r requirements-gemini.txt` y `GEMINI_API_KEY`
en el entorno (no se incluye en el instalador). Ver `docs/GEMINI_VISION.md`.

## Copias de seguridad y recuperación

- Cada vez que se abre, la app guarda `copias/designcarp-AAAA-MM-DD.db` (la última apertura del día).
- Antes de actualizar la estructura de la base (al instalar una versión nueva), guarda además una copia completa
  `copias/designcarp-AAAAMMDD-HHMMSS-antes-vN.db`, que no se pisa nunca.
- Para recuperar: cerrar la app, renombrar `designcarp.db` (por ejemplo a `designcarp-roto.db`), copiar la copia
  elegida como `designcarp.db` y volver a abrir. Si la copia es de una versión anterior, la app la actualiza sola
  (y antes guarda otra copia).
- `copias/` está en el mismo disco: conviene copiarla también a un pendrive o a la nube.
- La carpeta de datos (base, `planos/`, `copias/`) se puede cambiar con la variable de entorno `DESIGNCARP_DATOS`.

## Pruebas

```
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

Corre las pruebas de `tests/` y los scripts originales (`test_calculo.py`, `test_recetas.py`,
`test_incremental.py`, que también se pueden correr solos). Todas usan una carpeta temporal: no tocan la base ni
los planos del taller.

Para probar una actualización de la base sin riesgo: `.venv\Scripts\python scripts\verificar_migracion.py`
copia `designcarp.db` a una carpeta temporal, la actualiza y compara tabla por tabla.

Documentación técnica de MuebleIA en `docs/` (`AUDIT_REPORT.md`, `ARCHITECTURE.md`, `IMPLEMENTATION_PLAN.md`).

Ejemplo: `cargar_ejemplo_rodriguez.bat` carga el presupuesto de los dos roperos del plano Rodríguez Peña.
Sus medidas y horas son **hipótesis sin verificar** contra el plano original: sirve para ver cómo funciona,
no para fabricar ni cotizar.
