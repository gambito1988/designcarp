# CHANGELOG

## [Sin publicar] — rama `muebleia/fase-0-5`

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
