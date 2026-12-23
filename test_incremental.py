"""Prueba del módulo incremental con una base temporal. Ejecutar: python test_incremental.py"""
import base64
import json
import os
import tempfile
from pathlib import Path

# base, planos/ y copias/ en una carpeta temporal: nunca se toca la carpeta real del taller
os.environ["DESIGNCARP_DATOS"] = tempfile.mkdtemp()
import db
db.RUTA = db.DATOS / "prueba.db"
from app import app
import incremental
import planos

db.iniciar()
c = app.test_client()
H = {"base_url": "http://127.0.0.1:5001"}
FIXTURES = Path(__file__).parent / "fixtures"


def pedir(ruta, cuerpo=None, ok=200):
    r = c.post("/api/incremental/" + ruta, json=cuerpo or {}, **H)
    assert r.status_code == ok, (ruta, r.get_json())
    return r.get_json()


def obtener(ruta, ok=200):
    r = c.get("/api/incremental/" + ruta, **H)
    assert r.status_code == ok, (ruta, r.get_json())
    return r.get_json()


def consultar(sql, *args):
    with app.app_context():
        return db.filas(sql, *args)


def una(sql, *args):
    with app.app_context():
        return db.fila(sql, *args)


v1 = base64.b64encode((FIXTURES / "placard_v1.pdf").read_bytes()).decode()
v2 = base64.b64encode((FIXTURES / "placard_v2.pdf").read_bytes()).decode()

pid = pedir("proyectos", {"nombre": "Casa Pérez"})["id"]
assert pedir("proyectos", {}, 400)
assert consultar("SELECT id FROM proyectos") == [{"id": pid}]
archivos = []

# 1) Subir el mismo archivo dos veces en el mismo proyecto no duplica documentos ni planos.
d1 = pedir(f"proyectos/{pid}/documentos", {"nombre": "placard.pdf", "contenido": v1})
assert d1["duplicado"] is False
archivos.append(d1["plano_id"])
repetido = pedir(f"proyectos/{pid}/documentos", {"nombre": "placard-otra-vez.pdf", "contenido": v1})
assert repetido["duplicado"] is True and repetido["id"] == d1["id"]
assert len(consultar("SELECT id FROM planos")) == 1
assert len(consultar("SELECT id FROM documentos WHERE proyecto_id=?", pid)) == 1

# Una referencia de versión inválida se rechaza antes de crear archivos o filas legacy.
planos_antes = consultar("SELECT id FROM planos")
pedir(f"proyectos/{pid}/documentos", {"nombre": "invalido.pdf", "contenido": v2,
                                       "reemplaza_documento_id": 999999}, 400)
assert consultar("SELECT id FROM planos") == planos_antes

# 2) Procesar el mismo documento dos veces no duplica páginas ni observaciones, pero sí
#    agrega una fila en 'procesamientos' por corrida.
r1 = pedir(f"documentos/{d1['id']}/procesar")
assert r1["resumen"]["paginas_nuevas"] == 2 and r1["resumen"]["observaciones"] > 0 and not r1["errores"]
paginas_1 = consultar("SELECT id FROM paginas WHERE documento_id=? ORDER BY id", d1["id"])
obs_1 = consultar("SELECT id FROM observaciones ORDER BY id")
r2 = pedir(f"documentos/{d1['id']}/procesar")
assert r2["resumen"]["paginas_sin_cambios"] == 2 and r2["resumen"]["observaciones"] == 0
assert consultar("SELECT id FROM paginas WHERE documento_id=? ORDER BY id", d1["id"]) == paginas_1
assert consultar("SELECT id FROM observaciones ORDER BY id") == obs_1
assert len(consultar("SELECT id FROM procesamientos WHERE documento_id=?", d1["id"])) == 2

# 3) Una nueva versión con una página igual y otra modificada: clasifica bien y solo
#    reprocesa la modificada.
d2 = pedir(f"proyectos/{pid}/documentos",
           {"nombre": "placard-v2.pdf", "contenido": v2, "reemplaza_documento_id": d1["id"]})
assert d2["duplicado"] is False
archivos.append(d2["plano_id"])
with app.app_context():
    incremental.extraer_paginas(d2["id"])
    clasificacion = incremental.clasificar_paginas(d2["id"])
assert clasificacion == {1: "igual", 2: "modificada"}
r3 = pedir(f"documentos/{d2['id']}/procesar")
assert r3["resumen"]["paginas_sin_cambios"] == 1 and r3["resumen"]["paginas_modificadas"] == 1
pag2 = consultar("SELECT id, numero, estado_procesamiento FROM paginas WHERE documento_id=? ORDER BY numero", d2["id"])
assert [p["estado_procesamiento"] for p in pag2] == ["procesada", "procesada"]
# Igual: no se vuelve a detectar, pero se heredan las evidencias y sus instancias de la página fuente.
obs_igual = consultar("SELECT id, instancia_id FROM observaciones WHERE pagina_id=?", pag2[0]["id"])
assert obs_igual and r3["resumen"]["observaciones_heredadas"] == len(obs_igual)
assert consultar("""SELECT e.documento_id FROM evidencias e WHERE e.observacion_id=?""", obs_igual[0]["id"])[0]["documento_id"] == d1["id"]
assert consultar("SELECT id FROM observaciones WHERE pagina_id=?", pag2[1]["id"]) != []  # modificada: sí
assert una("SELECT estado FROM documentos WHERE id=?", d1["id"])["estado"] == "superado"

# La huella incluye lo que se ve en la página: un cambio gráfico no queda oculto aunque
# texto y cotas coincidan.
class MapaFalso:
    width, height, stride = 2, 1, 2
    def __init__(self, contenido): self.buffer, self.cerrado = contenido, False
    def close(self): self.cerrado = True
class PaginaFalsa:
    def __init__(self, contenido): self.contenido = contenido
    def render(self, scale): return MapaFalso(self.contenido)
assert incremental.huella_pagina(PaginaFalsa(b"AA"), "mismo texto", []) != \
       incremental.huella_pagina(PaginaFalsa(b"BB"), "mismo texto", [])

# 3b) Fase 4: cada página procesada genera una fila en 'vistas'. Estos PDF sintéticos no tienen
#     dibujo vectorial, así que geometria.leer no reconoce nada y queda 'desconocida'.
vistas_d1 = consultar("SELECT v.* FROM vistas v JOIN paginas p ON p.id=v.pagina_id WHERE p.documento_id=?", d1["id"])
assert len(vistas_d1) == 2 and all(v["tipo"] == "desconocida" and v["confianza"] == 30 for v in vistas_d1)
assert all(o["vista_id"] is None for o in consultar("SELECT vista_id FROM observaciones"))

# 4) Dos instancias con el mismo fingerprint, en el mismo proyecto: quedan como una
#    POSIBLE coincidencia pendiente de revisión — nunca se fusionan solas. En un proyecto
#    aparte, para no mezclarse con las instancias que ya generó el procesamiento de arriba.
pid2 = pedir("proyectos", {"nombre": "Casa García"})["id"]
with app.app_context():
    i1 = incremental._instancia_de(pid2, "Placard / ropero", "Dormitorio", nombre="Placard A")
    i2 = incremental._instancia_de(pid2, "Placard / ropero", "Dormitorio", nombre="Placard B")
    db.db().commit()
    assert i1 != i2
    candidatos = incremental.generar_candidatos(i2)
    assert candidatos
    fc = db.fila("SELECT * FROM posibles_coincidencias WHERE id=?", candidatos[0])
    assert fc["estado_revision"] == "pendiente" and fc["puntaje"] >= 50, fc
    assert fc["instancia_nueva_id"] == i2 and fc["instancia_existente_id"] == i1
    # no se repite si se vuelve a pedir
    assert incremental.generar_candidatos(i2) == []
assert consultar("SELECT id FROM muebles_instancias WHERE id IN (?,?)", i1, i2) != []
assert len(consultar("SELECT id FROM muebles_instancias WHERE id IN (?,?)", i1, i2)) == 2  # ninguna se borró

# 5) Resolver una coincidencia: fusionar (decisión humana explícita) marca la instancia
#    disuelta como 'fusionada' (no se borra, queda trazable), nunca al revés.
pedir(f"coincidencias/{fc['id']}/resolver", {"decision": "fusionar"})
assert una("SELECT estado FROM muebles_instancias WHERE id=?", i2)["estado"] == "fusionada"
assert una("SELECT estado_revision FROM posibles_coincidencias WHERE id=?", fc["id"])["estado_revision"] == "fusionada"
pedir(f"coincidencias/{fc['id']}/resolver", {"decision": "fusionar"}, 400)  # ya revisada

# 6) Rechazar una coincidencia: la instancia sigue como estaba, solo se descarta la propuesta.
with app.app_context():
    i3 = incremental._instancia_de(pid2, "Placard / ropero", "Dormitorio", nombre="Placard C")
    db.db().commit()
    cand2 = incremental.generar_candidatos(i3)
assert cand2
pedir(f"coincidencias/{cand2[0]}/resolver", {"decision": "rechazar"})
assert una("SELECT estado_revision FROM posibles_coincidencias WHERE id=?", cand2[0])["estado_revision"] == "rechazada"
assert una("SELECT estado FROM muebles_instancias WHERE id=?", i3)["estado"] == "borrador"  # no cambia sola

# 7) Descartar una instancia (falso positivo del detector de texto).
pedir(f"instancias/{i3}/descartar")
assert una("SELECT estado FROM muebles_instancias WHERE id=?", i3)["estado"] == "descartada"

# 8) Perfil constructivo (Fase 6): sin uno propio, toma el default de desarme.py; se puede
#    guardar uno por proyecto y queda vigente para confirmar_instancia().
perfil = obtener(f"proyectos/{pid2}/perfil")
assert perfil == {"espesor": 18, "luz": 3, "retiro": 0, "fondo": 3.0}
pedir(f"proyectos/{pid2}/perfil", {"nombre": "Perfil fino", "espesor": "16", "luz": "2", "retiro": "0", "fondo": "5"})
assert obtener(f"proyectos/{pid2}/perfil") == {"espesor": 16, "luz": 2, "retiro": 0, "fondo": 5.0}

# 9) confirmar_instancia sin geometría: error claro, nunca se inventa una medida que no se leyó.
with app.app_context():
    i_texto = incremental._instancia_de(pid2, "Alacena", "Cocina", nombre="Alacena sin geometría")
    db.db().commit()
assert "geometría" in pedir(f"instancias/{i_texto}/confirmar", {}, 400)["error"]

# 10) confirmar_instancia con geometría: genera un despiece en borrador reutilizando
#     desarme.desarmar tal cual (geometria.leer se sustituye por una lectura de ejemplo, la
#     misma que ya usa test_recetas.py, para no depender de un plano vectorial real) y
#     preserva el historial: confirmar dos veces agrega la versión 2, nunca pisa la 1.
LECTURA_EJEMPLO = {"modulos": [{"nombre": "Cuerpo 1", "ancho": 1040, "alto": 2350, "interior": 1000, "espesor": 20,
                                "estantes": 4, "barrales": 1, "divisiones": 0, "cajones": [200, 220], "bandejas": 1,
                                "puertas": [{"ancho": 520, "alto": 2350}] * 2, "avisos": []}],
                   "zocalo": 50, "profundidad": 600, "ancho_total": 1040, "avisos": [], "marcas": []}
with app.app_context():
    d3 = incremental.registrar_documento(pid2, (FIXTURES / "placard_v1.pdf").read_bytes(), "geom.pdf")
    db.db().commit()
    archivos.append(d3["plano_id"])
    incremental.extraer_paginas(d3["id"])
    pagina1 = db.fila("SELECT id FROM paginas WHERE documento_id=? AND numero=1", d3["id"])
    i_geom = incremental._instancia_de(pid2, "Cuerpo 1", "Dormitorio", 1040, 2350, nombre="Cuerpo 1")
    db.insertar("observaciones", pagina_id=pagina1["id"], vista_id=None, instancia_id=i_geom, tipo="cuerpo_geometria",
               valor_json="{}", bounding_box="", confianza=90, origen="geometria", procesamiento_id=None,
               creado="2026-01-01")
    db.db().commit()
    original_leer = incremental.geometria.leer
    incremental.geometria.leer = lambda *a, **k: LECTURA_EJEMPLO
    try:
        v1 = incremental.confirmar_instancia(i_geom, {"espesor": 16, "fondo": 5})
        assert v1["version"] == 1
        v2 = incremental.confirmar_instancia(i_geom)  # se confirma otra vez: no pisa la anterior
        assert v2["version"] == 2
    finally:
        incremental.geometria.leer = original_leer
assert una("SELECT estado FROM muebles_instancias WHERE id=?", i_geom)["estado"] == "confirmada"
versiones = consultar("SELECT version, estado FROM recetas_versiones WHERE instancia_id=? ORDER BY version", i_geom)
assert [v["version"] for v in versiones] == [1, 2] and all(v["estado"] == "borrador" for v in versiones)
v1_fila = una("SELECT * FROM recetas_versiones WHERE instancia_id=? AND version=1", i_geom)
despiece1, parametros1 = json.loads(v1_fila["despiece_json"]), json.loads(v1_fila["parametros_json"])
assert despiece1["piezas"] and despiece1["profundidad"] == 600
assert parametros1["espesor"] == 16 and parametros1["fondo"] == 5

# 11) Los pesos y el puntaje mínimo de generar_candidatos() salen de 'config': cambiarlos ahí
#     cambia el resultado sin tocar código.
with app.app_context():
    i4 = incremental._instancia_de(pid2, "Placard / ropero", "Dormitorio", nombre="Placard D")
    i5 = incremental._instancia_de(pid2, "Placard / ropero", "Dormitorio", nombre="Placard E")
    db.db().commit()
    db.db().execute("UPDATE config SET valor=? WHERE clave=?", ("200", "incremental_puntaje_minimo"))
    db.db().commit()
    assert incremental.generar_candidatos(i5) == []  # con el mínimo en 200 ni el fingerprint exacto alcanza
    db.db().execute("UPDATE config SET valor=? WHERE clave=?", ("40", "incremental_puntaje_minimo"))
    db.db().commit()
    assert incremental.generar_candidatos(i5)  # vuelto al default, sí se genera

# limpieza: estos PDF sintéticos no son parte de la carpeta real de planos de la app
for plano_id in archivos:
    f = consultar("SELECT archivo FROM planos WHERE id=?", plano_id)
    if f:
        (planos.CARPETA / f[0]["archivo"]).unlink(missing_ok=True)

print("Proyectos, documentos, páginas, observaciones, instancias y candidatos incrementales: correcto")
