# Flujo de revisión manual — sección «Proyectos»

Esta es la guía de uso de la pantalla de revisión humana que agrega MuebleIA
(`web/proyectos.js`). Complementa `docs/arquitectura_incremental.md` (que explica las
decisiones de diseño) describiendo el paso a paso tal como lo ve quien carpintea, no
quien programa.

## 1. Crear un proyecto

Un proyecto agrupa todos los planos de una misma obra o cliente (por ejemplo, "Casa
Pérez — cocina y placares"). Se crea con un nombre, desde la sección **Proyectos**. La
lista de proyectos muestra, de un vistazo, cuántos planos tiene cada uno, cuántos
muebles detectó y cuántos quedaron **pendientes de revisar** (en rojo si hay alguno).

## 2. Subir un plano

Dentro de un proyecto, "Subir un plano" acepta un PDF. Si ese mismo archivo ya se había
subido a ese proyecto, el programa lo avisa («Este plano ya estaba subido») y no lo
duplica — se da cuenta por el contenido del archivo, no por el nombre.

Si el plano es una **revisión** de uno que ya estaba (el arquitecto mandó una versión
corregida), elegilo en "¿Es una versión nueva de un plano ya subido?" antes de
seleccionar el archivo. Así queda la versión anterior marcada como superada, pero sigue
guardada — nada se borra ni se pierde.

## 3. Procesar

Después de subir un plano, aparece con estado "activo" y un botón **Procesar /
reprocesar**. Al apretarlo, el programa:

- Lee el texto de cada página buscando palabras que indiquen qué mueble es (igual que ya
  hace la sección Planos de siempre).
- Busca cotas escritas en el plano (medidas en metros, con coma).
- Si la página tiene un dibujo vectorial con una vista interior reconocible, lee los
  cuerpos, estantes, cajones y puertas dibujados (igual que "Desarmar en piezas").
- Junta todo eso en una lista de "muebles detectados".

Procesar de nuevo el mismo plano (sin subir una versión nueva) no duplica nada: ya
reconoció esas páginas, así que no vuelve a leerlas. Si subís una versión nueva, al
procesarla solo relee las páginas que cambiaron — las que quedaron igual no se
reanalizan.

## 4. Revisar los muebles detectados

Cada mueble detectado aparece con su nombre, su estado (`borrador`, `confirmada`,
`descartada` o `fusionada`) y, si corresponde, dos cosas para decidir:

### "¿Es el mismo mueble que...?"

Cuando dos muebles del mismo proyecto se parecen bastante (mismo tipo, mismo ambiente,
medidas cercanas), el programa **no decide solo** — propone la coincidencia y explica
por qué (el puntaje y las razones, por ejemplo «mismo ambiente (Dormitorio), ancho
similar (±10 mm)»). Ahí la persona elige:

- **"Es el mismo: fusionar"** — los dos registros pasan a ser uno solo. El que se
  disuelve no se borra (queda marcado `fusionada`, por si hace falta rastrearlo
  después), y cualquier otra coincidencia pendiente que lo involucraba se cierra sola
  porque ya no tiene sentido revisarla.
- **"No es el mismo"** — se descarta la propuesta. Ningún mueble cambia.

**El programa nunca fusiona dos muebles por su cuenta**, ni siquiera cuando coinciden
exacto en todo: siempre queda esta pregunta para que la responda una persona.

### "Descartar (no es un mueble real)"

Si el detector de texto se equivocó (por ejemplo, confundió una nota del plano con un
mueble), descartalo acá. Queda marcado `descartada` y no vuelve a proponerse como
coincidencia de nada.

### "Confirmar y generar despiece"

Solo aparece en los muebles que el programa reconoció por el dibujo (no en los que solo
detectó por texto — ahí no hay medidas leídas para despiezar, y el programa no va a
inventarlas). Al confirmar, genera un despiece en borrador —las mismas piezas y
herrajes que calcularía "Desarmar en piezas"— usando el perfil constructivo del
proyecto (ver más abajo). Podés confirmar de nuevo más adelante (por ejemplo, después de
cambiar el perfil constructivo): se agrega una versión nueva del despiece, **nunca se
pisa la anterior** — todo el historial queda a la vista en "Ver despiece generado".

## 5. Perfil constructivo

En "Perfil constructivo de este proyecto" se cargan los valores que usan los despieces
automáticos de ese proyecto: espesor de placa, luz entre frentes, retiro de cajones
detrás de puertas con correderas, y espesor del fondo. Si no se guarda ninguno, se usan
los valores habituales de la carpintería (los mismos que ya traía "Desarmar en piezas"
por defecto).

## Lo que esta pantalla no hace (todavía)

- No lee planos escaneados sin texto (sin OCR): si el PDF es una foto o un escaneo sin
  texto embebido, no va a detectar muebles por palabras ni cotas — aunque si tiene
  dibujo vectorial reconocible, sí puede leer los cuerpos igual que siempre.
- No reaprovecha las observaciones de una página marcada "igual" entre dos versiones de
  un plano: queda sin reanalizar, pero tampoco arrastra lo que se había encontrado antes
  en esa misma página en la versión anterior.
- No ofrece editar a mano los pesos del puntaje de coincidencia: son ajustables (tabla
  `config`, ver `docs/arquitectura_incremental.md`), pero no desde esta pantalla —a
  propósito, para no complicarla con un ajuste que casi nadie necesita tocar.
