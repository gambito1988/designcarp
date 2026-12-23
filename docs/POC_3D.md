# Prueba de concepto 3D (Fase 8)

La §12 pide evaluar librerías y tecnologías antes de elegir una dependencia definitiva para la vista 3D. Este
documento registra la comparación y la decisión.

## Qué hace falta dibujar

Todas las piezas son placas rectangulares alineadas a los ejes: laterales, techo y piso, fondo, estantes,
divisiones, puertas, frentes y cajones. Lo que necesita la vista:

- profundidad correcta entre piezas;
- iluminación simple;
- aristas visibles;
- girar y acercar;
- elegir una pieza con el mouse;
- ocultar componentes y explotar.

No hacen falta curvas, texturas ni sombras proyectadas.

La geometría se calcula en el servidor (`muebleia/modelo3d/ensamble.py`), que manda una lista de sólidos:
cajas con el código de pieza, sus medidas de corte y su posición. El motor de dibujo solo pinta esa lista.
Por eso cambiar de motor es reemplazar `web/modelo3d.js` sin tocar el cálculo ni las pruebas de coherencia.

## Opciones

| Opción | Tamaño | Licencia | Sin internet | Profundidad correcta | Elegir pieza | Esfuerzo | Riesgo |
|---|---|---|---|---|---|---|---|
| **WebGL propio** | 0 KB extra (unas 300 líneas) | propia | sí | sí (buffer de profundidad) | sí (color por pieza) | bajo para cajas | crece si hacen falta curvas o texturas |
| Three.js | ~670 KB minificado | MIT | hay que incluirlo en el instalador | sí | sí (raycaster) | bajo | una dependencia más que actualizar; API que cambia entre versiones |
| Babylon.js | varios MB | Apache 2.0 | hay que incluirlo | sí | sí | bajo | demasiado grande para esta necesidad |
| CSS 3D (transform) | 0 KB | — | sí | **no**: las piezas que se cruzan se dibujan mal | sí | medio | errores visibles en uniones |
| Canvas 2D con orden por profundidad | 0 KB | — | sí | **no** siempre: el orden por pieza falla en cajas encastradas | manual | medio | errores visibles |

## Mediciones

Las mediciones se hicieron con el WebGL propio, en Edge sin ventana y con WebGL por software (SwiftShader),
que es el caso más lento:

- **1000 piezas:** entre 7 y 23 ms por cuadro. Un placard tiene unas 15 a 40 piezas.
- **Elegir una pieza con el mouse:** funciona (prueba automática en `scratchpad`, capturas en
  `docs/capturas/fase8-*.png`).
- **pywebview en Windows:** usa Edge WebView2, que tiene WebGL. Si una PC no lo permite, la vista avisa y
  quedan las vistas 2D.

## Decisión

Se usa **WebGL propio, sin dependencias**. Cubre todo lo que pide la §12 para piezas de placa, no agrega
nada al instalador y no depende de una librería externa.

Conviene pasar a Three.js, con aprobación previa, si más adelante hacen falta:

- veta como textura;
- cantos con color propio;
- formas no rectas;
- exportar a glTF.

El cambio queda acotado a `web/modelo3d.js`.
