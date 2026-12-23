"""Prueba completa con una base temporal. Ejecutar: python test_recetas.py"""
import os
import tempfile
from pathlib import Path

# base, planos/ y copias/ en una carpeta temporal: nunca se toca la carpeta real del taller
os.environ["DESIGNCARP_DATOS"] = tempfile.mkdtemp()
import db
db.RUTA = db.DATOS / "prueba.db"
from app import app
from recetas import evaluar

assert evaluar("(a-2*E)/NP", {"A": 1000, "E": 18, "NP": 2}) == 482
for mala in ("__import__('os')", "A**9", "B+1", ""):
    try:
        evaluar(mala, {"A": 1})
        raise AssertionError(mala)
    except db.Error:
        pass

db.iniciar()
c = app.test_client()
H = {"base_url": "http://127.0.0.1:5001"}


def pedir(ruta, cuerpo=None, ok=200):
    r = c.post("/api/" + ruta, json=cuerpo or {}, **H)
    assert r.status_code == ok, (ruta, r.get_json())
    return r.get_json()


def datos():
    return c.get("/api/datos", **H).get_json()


rid = pedir("ejemplo")["id"]
pedir("clientes", {"nombre": "Prueba"})
pedir("config", {"valor_hora": "10000", "margen": "30", "modo": "costo", "iva": "21"})
pid = pedir("presupuestos", {"cliente_id": 1, "descripcion": "Placard"})["id"]
r = datos()["recetas"][0]
medidas = {"ancho": "1000", "alto": "2350", "prof": "600", "espesor": "18", "zocalo": "50", "luz": "3",
           "puertas": "2", "estantes": "3", "cajones": "3"}
alta = {"receta_id": rid, "nombre": "Placard", "unidades": "1", "horas": "10", **medidas}
assert "precio" in pedir(f"presupuestos/{pid}/muebles", alta, 400)["error"]
for m in datos()["materiales"]:
    pedir(f"materiales/{m['id']}", {**m, "precio": "1000", "espesor": str(m["espesor"] // 10)})
mid = pedir(f"presupuestos/{pid}/muebles", alta)["id"]
p = datos()["presupuestos"][0]
puerta = next(x for x in p["muebles"][0]["datos"]["piezas"] if x["nombre"] == "Puerta")
assert (puerta["cantidad"], puerta["largo"], puerta["ancho"]) == (2, 2297, 497), puerta
assert next(i for i in p["items"] if i["detalle"].startswith("Bisagra"))["cantidad"] == 8000
t = p["total"]
assert t["precio"] == (t["costo"] * 13000 + 5000) // 10000
assert t["total"] == t["precio"] + t["iva"] and t["iva"] == (t["precio"] * 2100 + 5000) // 10000
n = len(p["items"])
pedir(f"presupuestos/{pid}/muebles", {**alta, "ancho": "1200", "reemplaza": mid})
p = datos()["presupuestos"][0]
assert len(p["muebles"]) == 1 and len(p["items"]) == n
pedir(f"presupuestos/{pid}/ajustes", {"modo": "venta", "margen": "40", "iva": "0", "impuestos": "0",
                                      "insumos": "5", "valor_hora": "20000"})
p = datos()["presupuestos"][0]
assert next(i for i in p["items"] if i["tipo"] == "mano")["precio"] == 2000000
assert c.delete(f"/api/muebles/{p['muebles'][0]['id']}", json={}, **H).status_code == 200
assert datos()["presupuestos"][0]["items"] == []
pedir(f"recetas/{rid}/duplicar")
assert len(datos()["recetas"]) == 2
import biblioteca
assert pedir("biblioteca")["nuevas"] == len(biblioteca.RECETAS)
pedir("biblioteca", ok=400)
for m in datos()["materiales"]:
    pedir(f"materiales/{m['id']}", {**m, "precio": "100", "espesor": str(m["espesor"] // 10)})
pid = pedir("presupuestos", {"cliente_id": 1, "descripcion": "Biblioteca"})["id"]
for r in datos()["recetas"]:
    if r["nombre"] in biblioteca.RECETAS:
        envio = {k: str(r[k]) for k in ("ancho", "alto", "prof", "zocalo", "puertas", "estantes", "cajones")}
        pedir(f"presupuestos/{pid}/muebles", {**envio, "espesor": "18", "luz": "3", "receta_id": r["id"],
                                              "nombre": r["nombre"]})
        v = {"A": r["ancho"], "H": r["alto"], "P": r["prof"], "E": 18, "Z": r["zocalo"], "L": 3,
             "NP": r["puertas"], "NE": r["estantes"], "NC": r["cajones"]}
        for ln in r["lineas"]:  # las fórmulas también tienen que poder editarse desde la pantalla
            pedir(f"lineas/{ln['id']}", {k: x for k, x in ln.items() if x is not None})
p = next(x for x in datos()["presupuestos"] if x["id"] == pid)
assert len(p["muebles"]) == len(biblioteca.RECETAS)
col = next(m for m in p["muebles"] if m["nombre"] == "Placard: cuerpo para colgar")
puerta = next(x for x in col["datos"]["piezas"] if x["nombre"] == "Puerta")
assert (puerta["largo"], puerta["ancho"]) == (2347, 517), puerta
from recetas import bisagras
assert [bisagras(x) for x in (900, 901, 2347, 2500)] == [2, 3, 5, 6]
for m in p["muebles"]:
    print(m["nombre"], "|", "; ".join(f"{x['cantidad']} {x['nombre']} {x['largo']:g}x{x['ancho']:g}" for x in m["datos"]["piezas"]))
mesada = next(m for m in p["muebles"] if m["nombre"] == "Mesada: granito")
renglon = {i["detalle"]: i["cantidad"] for i in p["items"] if i["mueble_id"] == mesada["id"]}
assert renglon == {"Mesada de granito": 1200, "Zócalo de mesada": 2000}, renglon
import base64, planos
planos.CARPETA = db.RUTA.parent / "planos"
pedir("planos", {"nombre": "x.pdf", "contenido": base64.b64encode(b"hola").decode()}, 400)
import pypdfium2
doc = pypdfium2.PdfDocument.new()
doc.new_page(200, 200)
ruta = db.RUTA.parent / "vacio.pdf"
doc.save(ruta)
doc.close()
nid = pedir("planos", {"nombre": "vacio.pdf", "contenido": base64.b64encode(ruta.read_bytes()).decode()})["id"]
assert c.get(f"/api/planos/{nid}/pagina/1", **H).get_json()["cotas"] == []
assert c.get(f"/api/planos/{nid}/imagen/1", **H).data[:4] == b"\x89PNG"
assert c.get(f"/api/planos/{nid}/pagina/9", **H).status_code == 400
assert c.delete(f"/api/planos/{nid}", json={}, **H).status_code == 200
from detector import analizar
a = analizar("PLANO DE ROPEROS. DORM. PPAL.\nCAJON\nBANDEJA EXTRAIBLE")
assert {m["tipo"] for m in a["muebles"]} == {"Placard / ropero", "Bandeja extraíble", "Cajones / cajonera"}
a = analizar("Detalle Baño Principal\nled embutido\nOBRA : placard")
assert a["ambiente"] == "Baño" and not any(m["tipo"] == "Placard / ropero" for m in a["muebles"])
assert next(m for m in a["muebles"] if m["tipo"] == "Vanitory")["seguro"] is False
assert analizar("REPLANTEO\nCOCINA\nCOMEDOR")["muebles"] == []
assert analizar("")["muebles"] == []
assert c.get("/api/planos/analisis", **H).status_code == 400
import io, random
from cortes import optimizar
for veta in (False, True):
    random.seed(1)
    piezas = [{"nombre": str(i), "mueble": "m", "l": random.randint(80, 1800), "a": random.randint(80, 900)} for i in range(150)]
    placas, fuera = optimizar(piezas, 2750, 1830, 4, 10, veta)
    puestas = [x for p in placas for x in p["piezas"]]
    assert len(puestas) + len(fuera) == 150 and not fuera
    for p in placas:
        for i, x in enumerate(p["piezas"]):
            assert x["x"] >= 10 and x["y"] >= 10 and x["x"] + x["w"] <= 2740 and x["y"] + x["h"] <= 1820
            assert not (veta and x["girada"])
            for y in p["piezas"][i + 1:]:  # separadas al menos por el corte de sierra
                assert (x["x"] + x["w"] + 4 <= y["x"] or y["x"] + y["w"] + 4 <= x["x"]
                        or x["y"] + x["h"] + 4 <= y["y"] or y["y"] + y["h"] + 4 <= x["y"])
assert len(optimizar([{"nombre": "p", "mueble": "m", "l": 1000, "a": 500}] * 2, 2004, 500, 4, 0)[0]) == 1
assert len(optimizar([{"nombre": "p", "mueble": "m", "l": 1000, "a": 500}] * 2, 2003, 500, 4, 0)[0]) == 2
assert optimizar([{"nombre": "p", "mueble": "m", "l": 500, "a": 2000}], 2750, 1830, veta=True)[1]
from PIL import Image
foto = io.BytesIO(); Image.new("RGB", (600, 400), "white").save(foto, "PNG")
r = c.post("/api/planos", json={"nombre": "foto.png", "contenido": base64.b64encode(foto.getvalue()).decode()}, **H)
assert r.status_code == 200, r.json
pid_f = r.json["id"]
assert c.get(f"/api/planos/{pid_f}/pagina/1", **H).json["cotas"] == []
assert len(list(planos.CARPETA.glob("*.png"))) == 1
assert c.delete(f"/api/planos/{pid_f}", json={}, **H).status_code == 200
assert not list(planos.CARPETA.glob("*.png"))
lista = [p for p in c.get("/api/datos", **H).json["presupuestos"] if p["muebles"]]
assert lista
for p in lista:
    r = c.get(f"/api/presupuestos/{p['id']}/cortes", **H)
    assert r.status_code == 200 and r.json["grupos"] and not r.json["perdidos"], r.json
    r = c.get(f"/api/presupuestos/{p['id']}/excel", **H)
    assert r.status_code == 200 and r.data[:2] == b"PK"
    from openpyxl import load_workbook
    assert load_workbook(io.BytesIO(r.data)).sheetnames == ["Resumen interno", "Renglones", "Despiece", "Cortes", "Placas"]
assert c.get(f"/api/presupuestos/{lista[0]['id']}/cortes?kerf=99", **H).status_code == 400
import precios_ejemplo, biblioteca as bib
assert set(precios_ejemplo.PRECIOS) == set(bib.MATERIALES)
c.post("/api/biblioteca", json={}, **H)
ms = c.get("/api/datos", **H).json["materiales"]
propio = next(m for m in ms if m["nombre"] == "Tirador")
datos_m = {"nombre": "Tirador", "unidad": "unidad", "precio": "123"}
assert c.post(f"/api/materiales/{propio['id']}", json=datos_m, **H).status_code == 200
for m in ms:  # deja el resto sin precio
    if m["id"] != propio["id"] and m["nombre"] in [x[0] for x in bib.MATERIALES.values()]:
        c.post(f"/api/materiales/{m['id']}", json={"nombre": m["nombre"], "unidad": m["unidad"], "precio": "0",
               "largo": str(m["largo"]), "ancho": str(m["ancho"])}, **H)
r = c.post("/api/precios-ejemplo", json={}, **H)
assert r.status_code == 200 and r.json["puestos"] == len(bib.MATERIALES) - 1, r.json
d = c.get("/api/datos", **H).json
assert next(m for m in d["materiales"] if m["nombre"] == "Tirador")["precio"] == 12300
assert next(m for m in d["materiales"] if m["nombre"] == "Fondo 3 mm")["largo"] == 2600
assert c.post("/api/precios-ejemplo", json={}, **H).status_code == 400
# todas las recetas entran en las placas con los precios de ejemplo (fondo de 2600)
assert c.post("/api/clientes", json={"nombre": "e"}, **H).status_code == 200
cli = c.get("/api/datos", **H).json["clientes"][0]["id"]
pp = c.post("/api/presupuestos", json={"cliente_id": cli, "descripcion": "ej"}, **H).json["id"]
fallan = []
for rc in c.get("/api/datos", **H).json["recetas"]:
    if rc["nombre"] not in bib.RECETAS:
        continue
    env = {"receta_id": rc["id"], "nombre": rc["nombre"]}
    for k, dd in (("ancho",0),("alto",0),("prof",0),("espesor",1),("zocalo",0),("luz",1),("puertas",0),("estantes",0),("cajones",0)):
        env[k] = str(rc[k] / 10 ** dd if dd else rc[k]).replace(".", ",")
    x = c.post(f"/api/presupuestos/{pp}/muebles", json=env, **H)
    if x.status_code != 200:
        fallan.append((rc["nombre"], x.json["error"]))
assert not fallan, fallan
total = next(p for p in c.get("/api/datos", **H).json["presupuestos"] if p["id"] == pp)["total"]["total"]
assert total > 0
u = f"/api/presupuestos/{pp}"
ver = lambda: next(p for p in c.get("/api/datos", **H).json["presupuestos"] if p["id"] == pp)
antes = ver()["total"]["materiales"]
assert c.post(u + "/placas-enteras", json={}, **H).status_code == 200
con = ver()["total"]["materiales"]
assert con > antes
c.post(u + "/placas-enteras", json={}, **H)
assert ver()["total"]["materiales"] == con  # no se cobra dos veces
for g in c.get(u + "/cortes", **H).json["grupos"]:
    extra = sum(i["cantidad"] for i in ver()["items"] if i["detalle"] == "Placa entera: " + g["material"]) / 1000
    assert round(g["presupuestado"] + extra, 3) >= len(g["placas"])
assert c.delete(f"/api/muebles/{ver()['muebles'][0]['id']}", json={}, **H).status_code == 200
assert not any(i["detalle"].startswith("Placa entera") for i in ver()["items"])
m0 = next(m for m in c.get("/api/datos", **H).json["materiales"] if m["nombre"] == "Melamina 18 mm - caja")
assert c.post(f"/api/materiales/{m0['id']}/precio", json={"precio": "200.000,50"}, **H).status_code == 200
assert c.post(f"/api/materiales/{m0['id']}/precio", json={"precio": "abc"}, **H).status_code == 400
assert c.post(u + "/actualizar-precios", json={}, **H).json["cambiados"] > 0
assert all(i["precio"] == 20000050 for i in ver()["items"] if i["detalle"] == m0["nombre"])
it = ver()["items"][0]
assert c.post(f"/api/items/{it['id']}/precio", json={"precio": "7"}, **H).status_code == 200
assert next(i for i in ver()["items"] if i["id"] == it["id"])["precio"] == 700
# desarme: reglas sobre una lectura de ejemplo
from desarme import desarmar
lectura = {"modulos": [{"nombre": "Cuerpo 1", "ancho": 1040, "alto": 2350, "interior": 1000, "espesor": 20,
                        "estantes": 4, "barrales": 1, "divisiones": 0, "cajones": [200, 220], "bandejas": 1,
                        "puertas": [{"ancho": 520, "alto": 2350}] * 2, "avisos": []}],
           "zocalo": 50, "profundidad": 600, "ancho_total": 1040, "avisos": [], "marcas": []}
d = desarmar(lectura)
assert not any(x["nombre"].startswith("Suplemento") for x in d["piezas"])
por = {x["rol"]: x["cantidad"] for x in d["herrajes"] if x["modulo"] == "Cuerpo 1"}
assert (por["bisagra_ancha"], por["corredera"], por["soporte"], por["tirador"], por["barral"]) == (10, 3, 16, 4, 1), por
puerta = next(x for x in d["piezas"] if x["nombre"] == "Puerta")
assert (puerta["largo"], puerta["ancho"]) == (2347, 517)
assert next(x for x in d["piezas"] if x["nombre"] == "Lateral")["ancho"] == 577
assert 577 + 3 + 2 + 18 == 600 and next(x for x in d["piezas"] if x["nombre"] == "Lateral de cajón")["largo"] == 500
assert next(x for x in desarmar(lectura, fondo=5.5)["piezas"] if x["nombre"] == "Lateral")["ancho"] == 574
pedir("desarme/materiales")
assert pedir("desarme/materiales")["nuevos"] == 0
por_nombre = {m["nombre"]: m for m in datos()["materiales"]}
import biblioteca
from desarme import ROLES
mats = {r: por_nombre[biblioteca.MATERIALES[r][0]]["id"] for r in ROLES}
for m in datos()["materiales"]:
    if not m["precio"]:
        pedir(f"materiales/{m['id']}/precio", {"precio": "100"})
envio = {"nombre": "Desde plano", "horas": "2", "materiales": mats, "piezas": d["piezas"], "herrajes": d["herrajes"],
         "medidas": {"ancho": 1040, "alto": 2400, "prof": 600}}
pn = pedir("presupuestos", {"cliente_id": 1, "descripcion": "Desde plano"})["id"]
pedir(f"presupuestos/{pn}/items", {"tipo": "fijo", "detalle": "Flete", "precio": "50000"})
assert next(p for p in datos()["presupuestos"] if p["id"] == pn)["total"]["total"] == 5000000
pedir(f"presupuestos/{pn}/desde-plano", envio)
q = next(p for p in datos()["presupuestos"] if p["id"] == pn)
assert q["muebles"][0]["datos"]["origen"] == "plano" and q["total"]["total"] > 0
assert c.get(f"/api/presupuestos/{pn}/cortes", **H).json["grupos"]
assert c.get(f"/api/presupuestos/{pn}/excel", **H).status_code == 200
pedir(f"presupuestos/{pn}/desde-plano", {**envio, "materiales": {}}, 400)
print("Recetas, presupuesto, planos, detección, cortes, Excel, precios y placas enteras y desarme: correcto")
