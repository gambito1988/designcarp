# CHANGELOG

## [Sin publicar] — rama `muebleia/fase-1`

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
