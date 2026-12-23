# AUDIT_REPORT — Fase 0

Auditoría del repositorio DesignCarp contra la *Especificación Maestra de MuebleIA v1.0*.

| Dato | Valor |
|---|---|
| Fecha | 2026-12-23 |
| Ruta | `c:\svcode\DesignCarp` |
| Rama auditada | `main` |
| Commit auditado | `098dfdbebcaf9bfd71f4662c95f4b257a8772e21` |
| Working tree | limpio salvo `_prueba_instalado/` sin versionar (un .exe de prueba, su `_internal`, una copia de la base y un log) |

Clasificación de cada hallazgo: **C** = confirmado (con una prueba ejecutada o leyendo el código directamente),
**P** = probable, **Pd** = pendiente de verificar.

## 1. Estructura y entorno

- 37 archivos versionados, unas 4.600 líneas. Todos los módulos Python están en la raíz, sin paquetes.
- Python 3.14.1 en `.venv`. Dependencias directas: Flask, pypdfium2, Pillow, openpyxl, pdfplumber, pywebview.
  Hasta 098dfdb no tenían versión fija (`>=`).
- **Cómo se ejecuta:** `iniciar.bat` crea el `.venv`, instala `requirements.txt` y corre `app.py`. Flask queda en
  un hilo en `127.0.0.1:5001` y se abre una ventana pywebview (Edge WebView2).
- **Instalador:** `build_instalador.bat` usa PyInstaller (`--onedir`) e Inno Setup (`installer/DesignCarp.iss`).
- **Frontend:** JS sin framework ni paso de compilación (`web/app.js`, `desarme.js`, `proyectos.js`).
- **OCR:** no hay. No están instalados ni `pytesseract` ni el binario `tesseract`.
- **Archivos ignorados:** `.venv/`, `__pycache__/`, `*.db`, `copias/`, `planos/`, `build/`, `dist/`,
  `dist_instalador/`, `*.spec`.

## 2. Base de datos real (`designcarp.db`, abierta solo en lectura)

- `integrity_check` = ok y `foreign_key_check` sin errores. `user_version` = 0 (el esquema no tenía número de versión).
- **Datos históricos:** 1 cliente, 1 presupuesto, 16 renglones, 2 muebles de presupuesto, 34 recetas,
  234 líneas de receta, 29 materiales, 21 claves de configuración y 2 planos.
- Las tablas de MuebleIA (proyectos, documentos, páginas, observaciones, instancias, etc.) existen pero
  **están vacías**.
- `planos/` contiene 2 PDF reales de un cliente. No se versionan y no se usan como fixtures sin anonimizar.

## 3. Pruebas (resultado real en 098dfdb)

| Script | Resultado |
|---|---|
| `test_calculo.py` | pasa |
| `test_recetas.py` | pasa |
| `test_incremental.py` | pasa |

- Son scripts con `assert` que se ejecutan al importarse. No había pytest ni medición de cobertura.
- **C** `test_incremental.py` escribía PDFs en la carpeta real `planos/` y después los borraba.
  **Corregido en la Fase 0.5.**

## 4. Funciones actuales (mapa de módulos)

| Módulo | Responsabilidad | Destino en la arquitectura objetivo |
|---|---|---|
| `app.py` | Flask, seguridad local, clientes, materiales, presupuestos, configuración, cortes, Excel | `app/`, `costing`, `exports` |
| `db.py` | conexión, helpers, migraciones (numeradas desde la Fase 0.5), copias de seguridad | `infrastructure/database` |
| `calculo.py` | costo y precio en enteros | `costing` (se conserva) |
| `recetas.py` | evaluador de fórmulas seguro (AST, sin `eval`) y despiece | `recipes` (se conserva) |
| `muebles.py` | ABM de recetas, mueble dentro de un presupuesto | `recipes`, `projects` |
| `biblioteca.py` | 34 recetas iniciales con descuentos fijos | `catalog` |
| `planos.py` | subida de PDF/JPG/PNG, render, cotas por regex | `infrastructure/pdf`, `storage` |
| `detector.py` | tipo de mueble y ambiente a partir del **texto** | `recognition` (solo como pista) |
| `geometria.py` | lectura vectorial de vistas interiores dibujadas con doble línea | `recognition` |
| `desarme.py` | reglas de despiece desde la geometría | `construction_rules`, `recipes` |
| `cortes.py` | optimizador guillotina heurístico (kerf, margen, veta) | `optimization` (se conserva) |
| `exportar.py` | Excel (protege contra fórmulas inyectadas) | `exports` |
| `incremental.py` | proyectos, documentos, páginas, observaciones, instancias, candidatos, versiones de despiece | `projects`, `documents`, `incremental` |
| `normalizador.py` | une texto, cotas y geometría en observaciones | `recognition` |

**Rutas HTTP:**
- `/api/datos`, clientes, materiales, presupuestos (ítems, ajustes, estado, cortes, Excel)
- `/api/recetas…`, `/api/lineas…`, `/api/muebles…`, `/api/biblioteca`, `/api/ejemplo` (`muebles.py`)
- `/api/planos…` (`planos.py`)
- `/api/planos/<id>/pagina/<n>/desarme`, `/api/presupuestos/<id>/desde-plano` (`desarme.py`)
- `/api/incremental/…`: proyectos, documentos, procesar, instancias, coincidencias, perfil (`incremental.py`)

## 5. Lo que ya cumple la especificación

- **C** SHA-256 por documento con `UNIQUE(proyecto_id, hash_sha256)`.
- **C** Versiones de documento (`cadena_id`, `reemplaza_documento_id`): la versión anterior queda "superada" y no se borra.
- **C** Hash por página. Una página igual hereda sus observaciones y no se vuelve a analizar.
- **C** Los muebles nunca se fusionan solos. El puntaje se explica con razones y los pesos se configuran en `config`.
- **C** Cada observación tiene su evidencia (método, posición, confianza).
- **C** Las versiones de despiece no se pisan entre sí.
- **C** Seguridad local:
  - bloqueo por host y Origin, y JSON obligatorio en los POST
  - nombres de archivo con UUID
  - tipo de archivo validado por sus primeros bytes y límite de 20 MB
  - fórmulas evaluadas sin `eval`
  - Excel sin fórmulas inyectadas

## 6. Diferencias con la especificación

| # | Hallazgo | Nivel | Requisito | Estado |
|---|---|---|---|---|
| 1 | El backup diario se hacía **después** de migrar y se sobrescribía en el mismo día | C | §14 | **Resuelto en 0.5** (copia previa con fecha y hora) |
| 2 | Migraciones con `ALTER` sueltos, sin número de versión | C | §14 | **Resuelto en 0.5** |
| 3 | `procesar_documento` hace varios commits a mitad del proceso; si hay un error inesperado, el procesamiento queda "en_curso" | C | §8.3 | **Resuelto en Fase 4** (una transacción; si falla, se deshace y queda `fallido`) |
| 4 | Las páginas se comparan por número: si se reordenan, se tratan como modificadas | C (código) | §21 | **Resuelto en Fase 4** (se emparejan por contenido) |
| 5 | La huella de página depende del render de pypdfium2 | P | §8.3 | versión fijada en 0.5. **Sigue abierto:** la huella incluye un render chico para notar cambios de dibujo; al actualizar pypdfium2 las páginas pueden verse como modificadas (no se pierde nada: se vuelven a leer y se comparan por identidad) |
| 6 | No existen los estados NEW, MATCHED_EXISTING, MODIFIED, CONFLICT ni UNRESOLVED | C | §8.1 | **Resuelto en Fase 4** (tabla `hallazgos` y bandeja de revisión) |
| 7 | Las medidas no tienen `original_unit`, `source_type` ni `review_status` | C | §16 | **Resuelto en Fase 2** (tabla `medidas`) |
| 8 | Solo se reconocen cotas en metros con dos decimales; no se detecta la escala | C | §6.2 | **Resuelto en Fase 2** (mm/cm/m con unidad original; la escala se registra, no se usa para medir) |
| 9 | No hay OCR ni clasificación de vistas; las posiciones están en % de la página | C | §6.2, §7 | OCR y coordenadas PDF: **resuelto en Fase 2**. Vistas: **resuelto en Fase 3** |
| 10 | Valores constructivos fijos en `desarme.py` y `biblioteca.py` (holgura de 26 mm, junta de 2 mm, fondo de 3 mm, espesor de 18 mm, tabla de bisagras, estante a P−20, tornillos) | C | §10, §11 | `desarme.py`: **resuelto en Fase 5** (reglas versionadas, sin confirmar hasta que alguien las confirme). `biblioteca.py`: **decidido en Fase 6** — quedan como recetas para presupuestar, con aviso; no son recetas de fabricación |
| 11 | No existen ambientes, componentes, piezas, catálogo de herrajes, `change_events` ni `approvals` | C | §5, §14 | Ambientes y `change_events`: Fase 1. Catálogo de herrajes: **Fase 5**. Piezas con código, jerarquía y `aprobaciones`: **resuelto en Fase 6** |
| 12 | El único estado de receta es "borrador" | C | §9, §16 | **Resuelto en Fase 6** (5 estados, validación y aprobación) |
| 13 | Un presupuesto aprobado puede volver a borrador y editarse | C | §9 | **Resuelto en Fase 6** (bloqueado; se duplica) |
| 14 | Borrar un plano vinculado a un documento da error 500 (falla de clave foránea; los datos quedan protegidos) | C (probado) | robustez | **Resuelto en Fase 1** |
| 15 | La sección Proyectos solo acepta PDF | C (probado) | §6.1 | **Resuelto en Fase 1** |
| 16 | No hay límite de páginas por archivo | C | §19 | **Resuelto en Fase 1** |
| 17 | `ejemplo_rodriguez.py` presenta medidas del plano Rodríguez Peña como datos, aunque son hipótesis sin aprobar | C | §22 | **Resuelto en Fase 1** |
| 18 | El nombre `muebles` (mueble dentro de un presupuesto) choca con `muebles_instancias` | C | claridad | se documenta; no se renombra |
| 19 | (Surge con la Fase 0.5) Si la app se abre con una base de una versión más nueva, se niega a abrirla pero el mensaje no se ve en la ventana | C | robustez | **Resuelto en Fase 1** |
| 20 | El criterio "mismo ambiente" del puntaje de coincidencias nunca suma: la observación de ambiente se guarda sin instancia y `_atributos()` solo lee observaciones con instancia | C (probado) | §8.2 | **Resuelto en Fase 4** (el ambiente se toma de las páginas del mueble) |
| 21 | Se podía subir una versión nueva de un documento ya superado, lo que dejaba dos "últimas versiones" en la misma cadena | C (código) | §9 | **Resuelto en Fase 1** |
| 22 | Las páginas procesadas con una versión anterior del motor no se vuelven a leer al actualizarlo (quedan sin clasificar y sin medidas con procedencia) | C (código) | §8.2 | **Resuelto en Fase 4** (se vuelven a leer; lo anterior queda no vigente) |
| 23 | Lo que está dentro de un form XObject (habitual en PDFs de CAD) se ubicaba con las coordenadas del form y no las de la página: zonas de imagen corridas para el OCR (Fase 2) | C (código) | §6.2 | **Resuelto en Fase 3** (`muebleia/pdf/objetos.py`) |

## 7. Compatibilidad: lo que no se puede perder

- Cálculo de presupuesto en enteros, recetas con fórmulas seguras y biblioteca de recetas.
- Desarme desde el plano, optimizador de cortes, exportación a Excel y detección por texto.
- Flujo incremental con revisión humana, ventana propia, instalador y copias de seguridad.
- Todos los datos de la base histórica (ver §2).
