# Gemini Vision para interpretación de planos

## Estado de esta entrega

Esta rama incorpora el adaptador opcional `muebleia/ai/gemini_vision.py`, su contrato JSON, el módulo
`gemini_panel.py` (`/api/gemini/configuracion`, `GET /api/gemini/proyectos/<id>`, `POST /api/gemini/interpretar`,
`POST /api/gemini/interpretaciones/<id>/revisar` y `POST /api/gemini/interpretaciones/<id>/aplicar-editor`),
la migración 10 (`gemini_interpretaciones` y `gemini_revisiones`, ambas inmutables), la comparación automática
contra la lectura determinista (`medidas` y `vistas`), el panel de revisión en Proyectos (`web/gemini.js`,
aislado por proyecto) y pruebas sin red.

Las medidas confirmadas o corregidas por una persona se pueden enviar al editor 2D como correcciones manuales
(reutilizando `incremental.aplicar_correcciones()`), generando una revisión nueva de la receta sin sobrescribir
la propuesta original de IA ni liberar órdenes automáticamente.

## Instalación

En un entorno de desarrollo:

\`\`\`powershell
.venv\Scripts\python -m pip install -r requirements-gemini.txt
\`\`\`

Configurar la clave API en Windows desde PowerShell:

\`\`\`powershell
setx GEMINI_API_KEY "TU_CLAVE"
\`\`\`

Cerrar y volver a abrir la terminal después de ejecutar setx. No escribir la clave en el repositorio,
archivos de configuración versionados, capturas ni reportes. La clave se lee desde el entorno.

Modelo predeterminado: gemini-3.8-flash. Se puede cambiar mediante GEMINI_MODEL.

## Uso desde Python

\`\`\`python
from muebleia.ai.gemini_vision import interpretar_plano

resultado = interpretar_plano(
    ruta_al_plano,
    consentimiento_explicito=True,
)
\`\`\`

El parámetro de consentimiento debe proceder de una acción afirmativa de la persona en la interfaz. No se debe
activar automáticamente al subir un archivo. El PDF o imagen se envía a Google; antes de habilitar el botón,
la interfaz debe informar qué archivo se enviará y solicitar confirmación.

## Límites y seguridad

- Admite PDF, PNG, JPG y WEBP de hasta 15 MB en esta primera versión.
- La llamada externa se ejecuta únicamente con consentimiento_explicito=True.
- No se envían nombres de clientes, presupuestos, precios, base de datos ni contexto de otros proyectos.
- El adaptador envía el contenido del archivo seleccionado y una instrucción técnica fija.
- Las medidas se devuelven como propuestas AI_INFERRED y quedan pendientes.
- Las medidas nulas, contradictorias o fuera de rango no se convierten en valores de fabricación.
- La respuesta nunca puede generar por sí sola un despiece, validar una receta ni liberar una orden.
- Si falta la clave, el SDK o internet, DesignCarp local debe seguir funcionando normalmente.

## Próximos pasos

1. Crear una pantalla que muestre archivo, proveedor y aviso de envío externo.
2. Solicitar consentimiento por cada archivo o lote seleccionado.
3. Mostrar vistas, componentes, cotas, evidencia, advertencias y preguntas en una bandeja editable.
4. Comparar las cotas de Gemini con la lectura determinista existente (muebleia/pdf, OCR y geometría).
5. Guardar las correcciones como decisiones humanas con procedencia, sin sobrescribir la lectura original.
6. Solo después de la revisión, pasar datos compatibles al flujo existente de editor y recetas.

## Pruebas

\`\`\`powershell
.venv\Scripts\python -m pytest tests/unit/test_gemini_vision.py
\`\`\`

Las pruebas usan un cliente simulado y no requieren una clave API ni conexión a Google.
