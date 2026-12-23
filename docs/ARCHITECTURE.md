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

### D6. Reglas constructivas como datos (Fase 5, propuesto)

Los valores fijos de `desarme.py` (holgura de 26 mm, junta de 2 mm, fondo de 3 mm, etc.) pasan a ser un
conjunto de reglas versionado, llamado "default de taller, sin confirmar".

**Comportamiento:**
- El despiece se sigue generando igual.
- Queda marcado como WARNING.
- No se puede liberar para fabricación hasta que alguien confirme las reglas o elija un herraje concreto.

**Motivo:** no perder una función que ya se usa y, a la vez, cumplir "no inventar holguras" (§10 y §11).

### D7. OCR intercambiable (Fase 2, propuesto)

Una interfaz de OCR con un motor nulo por defecto y Tesseract opcional, si está instalado en la PC.

**Motivo:** Tesseract es un programa externo y complica el instalador. Sin OCR, la app sigue funcionando
igual que hoy: los planos escaneados quedan con medidas "a cargar".

**Estado:** pendiente de confirmar.
