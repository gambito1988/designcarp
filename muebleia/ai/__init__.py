"""Asistente (Fase 10, §13): interpreta pedidos en lenguaje natural y los convierte en acciones estructuradas.

La IA interpreta y propone; las medidas, despieces, reglas y costos los calculan las funciones deterministas de
siempre. Ninguna acción que cambie datos se ejecuta sin que una persona la confirme.

- acciones.py: catálogo de acciones con su esquema y validación (lo único que el asistente puede proponer).
- local.py: intérprete local, determinista y sin internet (el proveedor por defecto).
- claude.py: adaptador opcional para Claude (Anthropic), desactivado salvo que la persona lo active.
"""
