"""Registro de cambios de un proyecto (tabla eventos_cambio, migración 002).

Cada alta, cambio de estado o decisión humana deja una fila con el antes y el después. Solo se
agregan filas: los triggers de la base impiden modificarlas o borrarlas.

registrar() no hace commit: el evento queda en la misma transacción que el cambio que describe,
así que se guardan los dos o ninguno.
"""
import json
from datetime import datetime

from db import filas, insertar

USUARIO = "local"  # la app es de un solo usuario; queda el campo para cuando haya varios


def registrar(proyecto_id, entidad, entidad_id, tipo, antes=None, despues=None):
    return insertar("eventos_cambio", proyecto_id=proyecto_id, entidad=entidad, entidad_id=entidad_id, tipo=tipo,
                    antes_json=json.dumps(antes or {}, ensure_ascii=False),
                    despues_json=json.dumps(despues or {}, ensure_ascii=False),
                    usuario=USUARIO, creado=datetime.now().isoformat(timespec="seconds"))


def del_proyecto(proyecto_id, limite=500):
    """Los más recientes primero."""
    salida = filas("SELECT * FROM eventos_cambio WHERE proyecto_id=? ORDER BY id DESC LIMIT ?", proyecto_id, limite)
    for e in salida:
        e["antes"], e["despues"] = json.loads(e.pop("antes_json")), json.loads(e.pop("despues_json"))
    return salida
