"""Desarma lo leído del plano en piezas, herrajes y componentes, con reglas de construcción explícitas.

Del dibujo salen: cuerpos, medidas exteriores, estantes, barrales, cajones, bandejas, puertas y zócalo.
El resto (fondo, cajas de cajón, descuentos, herrajes, tornillos) son REGLAS: se pueden corregir en pantalla.
"""
import math

from flask import Blueprint, jsonify, request

import biblioteca
import geometria
from db import Error, db, fila, filas, insertar, numero, texto
from muebles import borrador, guardar_mueble
from planos import CANDADO, CARPETA, cotas, pagina_de
from recetas import bisagras

rutas = Blueprint("desarme", __name__, url_prefix="/api")

ROLES = ("caja", "frente", "fondo", "canto", "canto2", "bisagra", "bisagra_ancha", "corredera", "tirador", "soporte", "barral",
         "tornillo", "tornillo_fondo")
HOLGURA = 26  # correderas telescópicas estándar: 13 mm por lado
JUNTA = 2  # separación entre la puerta cerrada y el cuerpo


def desarmar(lectura, e=18, prof=None, luz=3, retiro=0, fondo=3):
    """e: espesor de placa; prof: total, con puerta y fondo; luz: separación entre frentes;
    retiro: por lado en cajones detrás de puertas; fondo: espesor del fondo, aplicado por detrás."""
    prof = prof or lectura["profundidad"]
    if not prof:
        raise Error("El plano no indica la profundidad: cargala.")
    piezas, herrajes, avisos = [], [], list(lectura["avisos"])

    def pieza(mod, nombre, cantidad, largo, ancho, rol="caja", cantos=(1, 0), canto="canto", origen="regla"):
        if cantidad:
            if largo <= 0 or ancho <= 0:
                raise Error(f"{mod} · {nombre}: la medida dio {largo} x {ancho} mm. Revisá profundidad y retiro.")
            piezas.append({"modulo": mod, "nombre": nombre, "cantidad": cantidad, "largo": round(largo),
                           "ancho": round(ancho), "rol": rol, "canto": canto if any(cantos) else "",
                           "cantos_l": cantos[0], "cantos_a": cantos[1], "origen": origen})

    def herraje(mod, nombre, rol, cantidad, motivo, origen="regla"):
        if cantidad:
            herrajes.append({"modulo": mod, "nombre": nombre, "rol": rol, "cantidad": cantidad,
                             "motivo": motivo, "origen": origen})

    modulos = lectura["modulos"]
    for m in modulos:
        n, W, H = m["nombre"], m["ancho"], m["alto"]
        wi = W - 2 * e
        con_puertas = bool(m["puertas"])
        pc = math.floor(prof - fondo - (e + JUNTA if con_puertas else 0))
        moviles = len(m["cajones"]) + m["bandejas"]
        corredera = 0
        if moviles:
            corredera = next((x for x in range(550, 200, -50) if x <= pc - 50), 0)
            if not corredera:
                raise Error(f"{n}: la profundidad no alcanza para una corredera de 250 mm.")
        pieza(n, "Lateral", 2, H, pc)
        pieza(n, "Techo y piso", 2, wi, pc)
        pieza(n, "Fondo", 1, H, W, "fondo", (0, 0))
        pieza(n, "División vertical", m["divisiones"], H - 2 * e, pc - 20)
        pieza(n, "Estante", m["estantes"], wi - 1, pc - 20)
        for p in m["puertas"]:
            pieza(n, "Puerta", 1, p["alto"] - luz, p["ancho"] - luz, "frente", (2, 2), "canto2", "plano")
        quita = retiro if con_puertas and moviles else 0
        libre = wi - 2 * quita
        for alto in m["cajones"]:
            pieza(n, "Frente de cajón", 1, libre - 2 * luz, alto - luz, "frente", (2, 2), "canto2", "plano")
            pieza(n, "Lateral de cajón", 2, corredera, alto - 60)
            pieza(n, "Contrafrente y trasera de cajón", 2, libre - HOLGURA - 2 * e, alto - 60)
            pieza(n, "Fondo de cajón", 1, libre - HOLGURA, corredera, "fondo", (0, 0))
        pieza(n, "Bandeja extraíble: base", m["bandejas"], libre - HOLGURA, corredera, cantos=(1, 0))
        pieza(n, "Bandeja extraíble: frente", m["bandejas"], libre - HOLGURA, 80, "frente", (2, 2), "canto2")
        if quita:
            alto_zona = sum(m["cajones"]) + 100 * m["bandejas"]
            pieza(n, "Suplemento para correderas", 2, alto_zona, corredera)

        por_puerta = [bisagras(p["alto"]) for p in m["puertas"]]
        herraje(n, "Bisagras cazoleta 35 mm" + (" de gran apertura sin invasión" if moviles else ""),
                "bisagra_ancha" if con_puertas and moviles else "bisagra", sum(por_puerta),
                " + ".join(map(str, por_puerta)) + " según el alto de cada puerta")
        herraje(n, "Tiradores", "tirador", len(m["puertas"]) + len(m["cajones"]), "1 por puerta y por cajón")
        herraje(n, f"Correderas telescópicas estándar {corredera} mm (juego)", "corredera", moviles, "1 juego por cajón o bandeja")
        herraje(n, "Soportes de estante", "soporte", 4 * m["estantes"], "4 por estante")
        herraje(n, "Barral con soportes", "barral", m["barrales"], "dibujado en el plano", "plano")
        herraje(n, "Tornillos de armado", "tornillo", 12 + 8 * len(m["cajones"]) + 4 * m["bandejas"]
                + 4 * m["divisiones"], "8 de caja + 4 de fijación, 8 por cajón, 4 por bandeja o división")
        herraje(n, "Tornillos de fondo", "tornillo_fondo", math.ceil(2 * (W + H) / 150), "1 cada 150 mm")

        if m["estantes"] and wi > 900:
            avisos.append(f"{n}: estantes de {wi} mm en {e} mm se van a pandear con peso. Sumá una división, "
                          "un refuerzo o usá 25 mm.")
        if any(p["alto"] > 2000 for p in m["puertas"]):
            avisos.append(f"{n}: puertas de más de 2 m en melamina tienden a torcerse. Evaluá tensores o dividirlas.")
        if con_puertas and moviles:
            if not retiro:
                avisos.append(f"{n}: cajones o bandejas sin suplementos: la bisagra tiene que ser de cero protrusión. "
                              "Confirmá en su ficha el modelo y a qué distancia del frente van las correderas.")
            else:
                avisos.append(f"{n}: retiro de {retiro} mm por lado con suplementos de {e} mm"
                              + (f": quedan {retiro - e} mm sin cubrir. Pendiente de definir, no cortar." if retiro != e else "."))
        avisos += [f"{n}: {a}" for a in m["avisos"]]
    if lectura["zocalo"]:
        total = lectura["ancho_total"]
        pieza("Zócalo", "Zócalo: frente y fondo", 2, total, lectura["zocalo"], cantos=(1, 0), origen="plano")
        pieza("Zócalo", "Zócalo: travesaños", 3, prof - 2 * e - 60, lectura["zocalo"], cantos=(0, 0))
        herraje("Zócalo", "Tornillos de armado", "tornillo", 12, "4 por travesaño")
    dibujado = {m["espesor"] for m in modulos}
    if dibujado - {e}:
        avisos.insert(0, f"El plano dibuja tableros de {', '.join(map(str, sorted(dibujado)))} mm y el despiece usa "
                         f"{e} mm. Confirmá con quién diseñó qué placa va.")
    avisos.append(f"Supuse fondo de {fondo:g} mm aplicado por detrás y {JUNTA} mm entre puerta y cuerpo, "
                  "para respetar la profundidad total.")
    return {"piezas": piezas, "herrajes": herrajes, "avisos": avisos, "profundidad": prof}


def sugeridos():
    por_nombre = {m["nombre"]: m["id"] for m in filas("SELECT id, nombre FROM materiales")}
    return {r: por_nombre.get(biblioteca.MATERIALES[r][0]) for r in ROLES}


@rutas.get("/planos/<int:pid>/pagina/<int:n>/desarme")
def ver(pid, n):
    def opcion(nombre, defecto, cero=False):
        v = request.args.get(nombre, "").strip()
        return numero(v, 0, cero) if v else defecto
    e, prof, luz, retiro = opcion("espesor", 18), opcion("prof", None), opcion("luz", 3, True), opcion("retiro", 0, True)
    fondo = numero(request.args.get("fondo", "").strip() or "3", 1) / 10
    marcadas = pagina_de(pid, n, cotas)  # valida plano y página
    ruta = CARPETA / fila("SELECT archivo FROM planos WHERE id=?", pid)["archivo"]
    try:
        with CANDADO:
            lectura = geometria.leer(ruta, n, marcadas)
    except Error:
        raise
    except Exception:  # PDF con una estructura que pdfplumber no puede interpretar
        raise Error("No pude interpretar el dibujo de esta página.")
    return jsonify({"lectura": lectura, **desarmar(lectura, e, prof, luz, retiro, fondo), "espesor": e, "luz": luz,
                    "retiro": retiro, "materiales": sugeridos(),
                    "roles": {r: biblioteca.MATERIALES[r][0] for r in ROLES}})


@rutas.post("/desarme/materiales")
def crear_materiales():
    """Crea, sin precio, los materiales que el desarme necesita y todavía no existen."""
    nuevos = 0
    for rol, mid in sugeridos().items():
        if not mid:
            nombre, unidad, espesor, largo, ancho = biblioteca.MATERIALES[rol]
            insertar("materiales", nombre=nombre, unidad=unidad, precio=0, actualizado="2026-01-01",
                     espesor=espesor, largo=largo, ancho=ancho)
            nuevos += 1
    db().commit()
    return jsonify({"nuevos": nuevos})


@rutas.post("/presupuestos/<int:pid>/desde-plano")
def presupuestar(pid):
    p, f = borrador(pid), request.get_json(silent=True) or {}
    materiales = {m["id"]: m for m in filas("SELECT * FROM materiales")}
    elegidos = f.get("materiales") or {}

    def material(rol):
        try:
            return materiales[int(elegidos[rol])]["id"]
        except (KeyError, ValueError, TypeError):
            raise Error(f"Elegí el material para: {biblioteca.MATERIALES.get(rol, [rol])[0]}.")
    lineas = []
    try:
        for x in f.get("piezas", [])[:500]:
            cantidad = numero(x.get("cantidad") or "0", 0, True)
            if not cantidad:
                continue
            cl, ca = int(x.get("cantos_l", 0)), int(x.get("cantos_a", 0))
            if cl not in (0, 1, 2) or ca not in (0, 1, 2):
                raise Error("Los lados con tapacanto van de 0 a 2.")
            lineas.append({"tipo": "pieza", "nombre": f"{texto(x.get('modulo'), 'cuerpo')} · {texto(x.get('nombre'), 'pieza')}",
                           "material_id": material(x.get("rol")), "cantidad": str(cantidad),
                           "largo": str(numero(x.get("largo"), 0)), "ancho": str(numero(x.get("ancho"), 0)),
                           "canto_id": material(x.get("canto")) if cl or ca else None,
                           "canto_largos": cl, "canto_anchos": ca})
        for x in f.get("herrajes", [])[:500]:
            cantidad = numero(x.get("cantidad") or "0", 0, True)
            if cantidad:
                lineas.append({"tipo": "herraje", "nombre": texto(x.get("nombre"), "herraje"),
                               "material_id": material(x.get("rol")), "cantidad": str(cantidad),
                               "largo": "", "ancho": "", "canto_id": None, "canto_largos": 0, "canto_anchos": 0})
    except (AttributeError, TypeError, ValueError):
        raise Error("La lista de piezas no es válida.")
    if not lineas:
        raise Error("No quedó ninguna pieza para presupuestar.")
    d = f.get("medidas") or {}
    medidas = {c: numero(d.get(c) or "0", 0, True) for c in ("ancho", "alto", "prof")}
    mid = guardar_mueble(p, lineas, materiales, {}, texto(f.get("nombre"), "nombre del mueble"), 1,
                         numero(f.get("horas") or "0", 3, True), None,
                         {"medidas": medidas, "cambios": {}, "origen": "plano"})
    db().commit()
    return jsonify({"id": mid})
