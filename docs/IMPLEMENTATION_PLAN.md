# IMPLEMENTATION_PLAN

**Reglas para todas las fases:**
- Cada fase se trabaja en una rama propia y se cierra con commits chicos.
- La fase siguiente no empieza si hay pruebas de regresión fallando o migraciones sin verificar.
- Al cerrar cada fase:
  - `python -m pytest` pasa completo (incluye los tres scripts originales);
  - `python scripts/verificar_migracion.py` sobre una copia de la base real no informa pérdida de datos.

| Fase | Alcance | Archivos principales | Criterio de cierre | Estado |
|---|---|---|---|---|
| 0 Auditoría | inspección, pruebas, mapa de módulos | `docs/AUDIT_REPORT.md`, `ARCHITECTURE.md`, este archivo | informe reproducible | ✅ |
| 0.5 Bases | migraciones numeradas con copia previa; pytest; pruebas aisladas de la carpeta real; dependencias con versión fija; `.gitignore` | `db.py`, `migraciones/`, `tests/`, `pytest.ini`, `scripts/verificar_migracion.py`, `requirements*.txt` | migrar una copia de la base real conserva todas las filas | ✅ |
| 1 Proyecto/documento | ambientes (`rooms`); JPG/PNG en Proyectos; límite de páginas; error legible al borrar un plano vinculado; `change_events`; error de versión visible en la ventana; marcar como hipótesis el ejemplo Rodríguez Peña | `incremental.py`, `planos.py`, `migraciones/m002_*`, `muebleia/domain` | pruebas de carga, versión y borrado; original inmutable | ✅ |
| 2 Pipeline PDF | clasificar páginas (vectorial / escaneada / mixta); texto con coordenadas PDF; cotas en mm, cm y m con unidad original; escala; OCR intercambiable; medida según §16 | `muebleia/pdf`, `muebleia/ocr`, `normalizador.py` | fixture vectorial y escaneado dan hallazgos trazables | ✅ |
| 3 Vistas | límites de cada vista (sin cambiar `geometria.py`); clasificar vistas; asociar vistas a un mueble con evidencias a favor y en contra; revisión humana | `muebleia/recognition`, `migraciones/m004_*` | varias vistas de un mueble quedan agrupadas, a revisar | ✅ |
| 4 Incremental | estados de §8.1; adjuntar a un mueble existente; comparar páginas por contenido y no por número; una transacción por proceso; criterio de ambiente del puntaje (auditoría #20); reprocesar páginas leídas con un motor anterior (#22); asociar vistas entre documentos distintos (se resuelve comparando cada candidato con los muebles del proyecto) | `incremental.py`, `muebleia/recognition/identidad.py`, `migraciones/m005_*` | los casos de documentos de §21 pasan | ✅ |
| 5 Reglas/catálogos | `ConstructionRuleSet` versionado; catálogos de herrajes y de cantos; valores fijos pasan a "sin confirmar" | `muebleia/rules`, `catalogo.py`, `desarme.py`, `migraciones/m006_*` | cambiar espesor o herraje recalcula y registra la versión de reglas | ✅ |
| 6 Recetas | revisiones DRAFT→RELEASED; bloqueos; aprobaciones; snapshot inmutable; presupuesto vinculado a una revisión | `muebleia/recipes`, `incremental.py`, `app.py`, `migraciones/m007_*` | no se libera una receta con BLOCKER | ✅ |
| 7 Editor 2D | capas de evidencia, árbol del proyecto, corrección con vista previa | `muebleia/editor`, `incremental.py`, `web/editor.js`, `migraciones/m008_*` | una corrección recalcula y conserva de dónde salió el dato | ✅ |
| 8 3D | prueba de concepto antes de elegir una dependencia (WebGL propio, ver `docs/POC_3D.md`) | `muebleia/modelo3d`, `incremental.py`, `web/modelo3d.js` | 2D, 3D y despiece coinciden | ✅ |
| 9 Cortes/exportación | métricas, sobrantes, JSON y PDF desde el snapshot | `cortes.py`, `exportar.py`, `muebleia/exports`, `web/orden.js` | pantalla, Excel, PDF y JSON coinciden | ✅ |
| 10 Asistente IA | acciones estructuradas con confirmación; proveedor que se puede desactivar | `muebleia/ai`, `asistente.py`, `web/asistente.js`, `migraciones/m009_*` | no cambia nada aprobado sin confirmación | ✅ |

## Riesgos

| Riesgo | Mitigación |
|---|---|
| Que una migración pierda datos históricos | copia previa automática, transacción por migración y `scripts/verificar_migracion.py` |
| `geometria.py` es frágil (solo planos de doble línea con una vista interior rotulada) | solo se le agregan funciones, sin cambiar las existentes; regresión con `test_recetas.py` |
| PyInstaller y binarios externos (OCR) | OCR opcional (D7); verificar el empaquetado en cada fase |
| Pocos fixtures reales anonimizados | pedírselos al usuario; mientras tanto, fixtures sintéticos (`fixtures/generar.py`) |
| Cambio de versión de pypdfium2 | versión fija. La huella todavía usa un render chico (auditoría #5): si cambia, las páginas se vuelven a leer y la identidad evita duplicar muebles |

## Decisiones pendientes del usuario

1. ~~OCR~~: **decidido** — Tesseract opcional, instalado aparte (implementado en la Fase 2).
2. ~~Valores fijos de `desarme.py`~~: **aplicada la propuesta** en la Fase 5 — se conservan como "sin confirmar" con bloqueo para fabricación. Se revierte con solo confirmarlos.
3. ¿Hay PDFs anonimizables (escaneados, con varias vistas, con cotas contradictorias) para usar como fixtures?
