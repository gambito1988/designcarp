"""Migraciones numeradas de la base SQLite.

Cada migración es un módulo m<NNN>_<nombre>.py con:

    NUMERO = N            # entero consecutivo, empieza en 1
    DESCRIPCION = "..."   # una línea, se guarda en el registro
    def sentencias(con):  # devuelve la lista de sentencias SQL a ejecutar
        ...

sentencias() puede consultar la base (por ejemplo PRAGMA table_info) para decidir qué hace
falta, pero NO debe escribir: todo lo que escribe va en la lista que devuelve, y el ejecutor
(db.migrar) la corre entera dentro de una única transacción junto con el cambio de
PRAGMA user_version. Si algo falla, no queda nada a medias.

El registro es explícito (no se buscan archivos en disco) para que PyInstaller las incluya
en el instalador sin configuración extra.
"""
from . import m001_base, m002_ambientes_eventos, m003_lectura_pdf, m004_vistas, m005_hallazgos, m006_reglas_catalogos, \
    m007_revisiones_receta, m008_correcciones, m009_asistente, m010_gemini_vision

MIGRACIONES = [m001_base, m002_ambientes_eventos, m003_lectura_pdf, m004_vistas, m005_hallazgos, m006_reglas_catalogos,
               m007_revisiones_receta, m008_correcciones, m009_asistente, m010_gemini_vision]


def ultima():
    return MIGRACIONES[-1].NUMERO if MIGRACIONES else 0


def verificar(lista=None):
    """Numeración consecutiva desde 1: evita saltear o repetir una migración por error."""
    for esperado, m in enumerate(lista if lista is not None else MIGRACIONES, 1):
        if m.NUMERO != esperado:
            raise RuntimeError(f"Migración {m.__name__}: tiene NUMERO={m.NUMERO} y debería ser {esperado}.")
