"""Carga en tu base el presupuesto de ejemplo de los dos roperos del plano Rodríguez Peña.

HIPÓTESIS, NO DATOS APROBADOS: las medidas se tomaron a mano de una lectura preliminar del plano
'Detalle roperos' (30/09/2026) y nunca se verificaron contra el PDF original; las HORAS son
supuestas. Sirve para ver cómo funciona un presupuesto, no para fabricar ni cotizar
(Especificación Maestra §22: volver a extraerlas del plano y revisarlas antes de usarlas).
"""
import sys

from app import app
from db import iniciar

OBRA = "Ejemplo Rodríguez Peña: 2 roperos"
H = {"base_url": "http://127.0.0.1:5001"}
# receta, nombre, unidades (para los dos roperos), horas por unidad, medidas
MODULOS = [
    ("Rodríguez Peña: cuerpo con estantes y cajones", "Ropero: columna estantes y cajones", 2, "12",
     {"alto": "2400", "zocalo": "50", "puertas": "2", "estantes": "4", "cajones": "3"}),
    ("Placard: cuerpo para colgar", "Ropero: columna para colgar", 2, "8",
     {"alto": "2400", "zocalo": "50", "puertas": "2", "estantes": "2", "cajones": "0"}),
    ("Placard: baulera superior", "Ropero: baulera", 4, "3",
     {"alto": "600", "zocalo": "0", "puertas": "2", "estantes": "0", "cajones": "0"}),
    ("Placard: bandeja extraíble", "Ropero: bandeja extraíble", 4, "1,5",
     {"alto": "120", "prof": "550", "zocalo": "0", "puertas": "0", "estantes": "0", "cajones": "1"}),
]


def main():
    iniciar()
    c = app.test_client()

    def datos():
        return c.get("/api/datos", **H).json

    def enviar(ruta, cuerpo, tolerar=False):
        r = c.post("/api/" + ruta, json=cuerpo, **H)
        if r.status_code != 200 and not tolerar:
            sys.exit(f"No se pudo cargar: {r.json.get('error')}")
        return r.json

    if any(p["descripcion"] == OBRA for p in datos()["presupuestos"]):
        sys.exit("El ejemplo ya está cargado: borralo o abrilo en Presupuestos.")
    enviar("biblioteca", {}, True)
    enviar("precios-ejemplo", {}, True)

    # copia de la receta con los frentes de cajón del plano: 220, 220 y 200 mm
    nombre = MODULOS[0][0]
    if not any(r["nombre"] == nombre for r in datos()["recetas"]):
        base = next(r for r in datos()["recetas"] if r["nombre"] == "Placard: cuerpo con estantes y cajones")
        nueva = enviar(f"recetas/{base['id']}/duplicar", {})["id"]
        receta = next(r for r in datos()["recetas"] if r["id"] == nueva)
        cab = {k: str(receta[k]) for k in ("ancho", "alto", "prof", "zocalo", "puertas", "estantes", "cajones")}
        cab.update(nombre=nombre, espesor="18", luz="3", horas="0")
        enviar(f"recetas/{nueva}", cab)
        frente = next(x for x in receta["lineas"] if x["nombre"] == "Frente de cajón interior")
        linea = {k: frente[k] for k in ("tipo", "material_id", "largo", "canto_id", "canto_largos", "canto_anchos")}
        enviar(f"lineas/{frente['id']}", {**linea, "nombre": "Frente de cajón interior 220", "cantidad": "2", "ancho": "220"})
        enviar(f"recetas/{nueva}/lineas", {**linea, "nombre": "Frente de cajón interior 200", "cantidad": "1", "ancho": "200"})

    clientes = [x for x in datos()["clientes"] if x["nombre"] == "Rodríguez Peña (ejemplo)"]
    cliente = clientes[0]["id"] if clientes else enviar("clientes", {"nombre": "Rodríguez Peña (ejemplo)"})["id"]
    pid = enviar("presupuestos", {"cliente_id": cliente, "descripcion": OBRA})["id"]
    for receta, titulo, unidades, horas, cambios in MODULOS:
        r = next((r for r in datos()["recetas"] if r["nombre"] == receta), None)
        if r is None:
            sys.exit(f"Falta la receta '{receta}'.")
        medidas = {"ancho": "1040", "prof": "600", "espesor": "18", "luz": "3", **cambios}
        enviar(f"presupuestos/{pid}/muebles", {"receta_id": r["id"], "nombre": titulo, "unidades": str(unidades),
                                               "horas": horas, **medidas})
    enviar(f"presupuestos/{pid}/placas-enteras", {})
    print(f"Listo: presupuesto N.º {pid} cargado.")
    print("ATENCIÓN: medidas y horas son hipótesis sin verificar contra el plano. No usar para fabricar.")
    return c, pid


if __name__ == "__main__":
    main()
