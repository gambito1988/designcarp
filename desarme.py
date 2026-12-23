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
from muebleia.rules.catalogo import perforaciones_bisagra
from muebleia.rules.reglas import VALORES_TALLER, por_alto

rutas = Blueprint("desarme", __name__, url_prefix="/api")

ROLES = ("caja", "frente", "fondo", "canto", "canto2", "bisagra", "bisagra_ancha", "corredera", "tirador", "soporte", "barral",
         "tornillo", "tornillo_fondo")
# Valores habituales del taller, SIN CONFIRMAR (Fase 5): ahora son reglas de muebleia.rules.reglas.
HOLGURA = VALORES_TALLER["holgura_corredera"]  # correderas telescópicas estándar: 13 mm por lado
JUNTA = VALORES_TALLER["junta"]  # separación entre la puerta cerrada y el cuerpo


def desarmar(lectura, e=18, prof=None, luz=3, retiro=0, fondo=3, reglas=None, herrajes=None):
    """e: espesor de placa; prof: total, con puerta y fondo; luz: separación entre frentes;
    retiro: por lado en cajones detrás de puertas; fondo: espesor del fondo, aplicado por detrás.

    reglas: {clave: valor} de muebleia.rules.reglas (sin reglas: los valores habituales, como siempre).
    herrajes: {"bisagra": modelo, "corredera": modelo} elegidos, con su ficha (nombres y mecanizados).
    Cada pieza dice con qué fórmula salió y qué reglas usó; el resultado dice todas las reglas usadas."""
    prof = prof or lectura["profundidad"]
    if not prof:
        raise Error("El plano no indica la profundidad: cargala.")
    # los cuatro valores de siempre llegan como argumentos (pantalla de Planos o perfil): mandan sobre las reglas
    r = {**VALORES_TALLER, **(reglas or {}), "espesor": e, "luz": luz, "retiro": retiro, "fondo": fondo}
    herrajes = herrajes or {}
    usadas = {"espesor", "fondo", "fondo_montaje", "union_caja"}
    piezas, lista_herrajes, avisos = [], [], list(lectura["avisos"])

    def R(clave):
        usadas.add(clave)
        return r[clave]

    def pieza(mod, nombre, cantidad, largo, ancho, rol="caja", cantos=(1, 0), canto="canto", origen="regla",
              formula=("", ""), claves=()):
        if cantidad:
            if largo <= 0 or ancho <= 0:
                raise Error(f"{mod} · {nombre}: la medida dio {largo} x {ancho} mm. Revisá profundidad y retiro.")
            piezas.append({"modulo": mod, "nombre": nombre, "cantidad": cantidad, "largo": round(largo),
                           "ancho": round(ancho), "rol": rol, "canto": canto if any(cantos) else "",
                           "cantos_l": cantos[0], "cantos_a": cantos[1], "origen": origen,
                           "formula": {"largo": formula[0], "ancho": formula[1]}, "reglas": list(claves)})
            return piezas[-1]

    def herraje(mod, nombre, rol, cantidad, motivo, origen="regla"):
        if cantidad:
            lista_herrajes.append({"modulo": mod, "nombre": nombre, "rol": rol, "cantidad": cantidad,
                                   "motivo": motivo, "origen": origen})

    bisagra, corredera_modelo = herrajes.get("bisagra"), herrajes.get("corredera")
    modulos = lectura["modulos"]
    for m in modulos:
        n, W, H = m["nombre"], m["ancho"], m["alto"]
        wi = W - 2 * e
        con_puertas = bool(m["puertas"])
        junta = R("junta") if con_puertas else 0
        pc = math.floor(prof - fondo - (e + junta if con_puertas else 0))
        f_pc = (f"P − fondo − (E + junta) = {prof:g} − {fondo:g} − ({e:g} + {junta:g})" if con_puertas
                else f"P − fondo = {prof:g} − {fondo:g}") + f" = {pc}"
        c_pc = ("fondo", "espesor", "junta") if con_puertas else ("fondo",)
        moviles = len(m["cajones"]) + m["bandejas"]
        corredera = 0
        if moviles:
            margen, largos = R("corredera_margen"), R("corredera_largos")
            corredera = next((x for x in sorted(largos, reverse=True) if x <= pc - margen), 0)
            if not corredera:
                raise Error(f"{n}: la profundidad no alcanza para una corredera de {min(largos)} mm.")
        pieza(n, "Lateral", 2, H, pc, formula=(f"H = {H:g}", f_pc), claves=c_pc)
        pieza(n, "Techo y piso", 2, wi, pc, formula=(f"A − 2·E = {W:g} − 2·{e:g} = {wi:g}", f_pc),
              claves=("espesor",) + c_pc)
        pieza(n, "Fondo", 1, H, W, "fondo", (0, 0), formula=(f"H = {H:g}", f"A = {W:g}"), claves=("fondo_montaje",))
        if m["divisiones"] or m["estantes"]:
            de = R("descuento_estante")
            pieza(n, "División vertical", m["divisiones"], H - 2 * e, pc - de,
                  formula=(f"H − 2·E = {H:g} − 2·{e:g} = {H - 2 * e:g}", f"{pc} − {de:g} = {pc - de:g}"),
                  claves=("espesor", "descuento_estante") + c_pc)
            if m["estantes"]:
                je = R("juego_estante")
                pieza(n, "Estante", m["estantes"], wi - je, pc - de,
                      formula=(f"A − 2·E − juego = {wi:g} − {je:g} = {wi - je:g}", f"{pc} − {de:g} = {pc - de:g}"),
                      claves=("espesor", "juego_estante", "descuento_estante") + c_pc)
        for p in m["puertas"]:
            L = R("luz")
            puerta = pieza(n, "Puerta", 1, p["alto"] - L, p["ancho"] - L, "frente", (2, 2), "canto2", "plano",
                           formula=(f"alto dibujado − luz = {p['alto']:g} − {L:g}",
                                    f"ancho dibujado − luz = {p['ancho']:g} − {L:g}"), claves=("luz",))
            if bisagra:
                cuantas = por_alto(R("bisagras_por_alto"), p["alto"])
                mec, motivo = perforaciones_bisagra(bisagra, puerta["largo"], cuantas)
                if mec:
                    puerta["mecanizados"] = mec
                elif motivo:
                    avisos.append(f"{n}: {motivo}.")
        quita = R("retiro") if con_puertas and moviles else 0
        libre = wi - 2 * quita
        if moviles:
            hc, da = R("holgura_corredera"), R("cajon_descuento_alto")
        for alto in m["cajones"]:
            L = R("luz")
            pieza(n, "Frente de cajón", 1, libre - 2 * L, alto - L, "frente", (2, 2), "canto2", "plano",
                  formula=(f"ancho libre − 2·luz = {libre:g} − 2·{L:g}", f"alto dibujado − luz = {alto:g} − {L:g}"),
                  claves=("luz", "espesor") + (("retiro",) if quita else ()))
            pieza(n, "Lateral de cajón", 2, corredera, alto - da,
                  formula=(f"largo de corredera = {corredera}", f"alto − {da:g} = {alto - da:g}"),
                  claves=("corredera_largos", "corredera_margen", "cajon_descuento_alto") + c_pc)
            pieza(n, "Contrafrente y trasera de cajón", 2, libre - hc - 2 * e, alto - da,
                  formula=(f"ancho libre − holgura − 2·E = {libre:g} − {hc:g} − 2·{e:g}", f"alto − {da:g}"),
                  claves=("holgura_corredera", "espesor", "cajon_descuento_alto"))
            pieza(n, "Fondo de cajón", 1, libre - hc, corredera, "fondo", (0, 0),
                  formula=(f"ancho libre − holgura = {libre:g} − {hc:g}", f"largo de corredera = {corredera}"),
                  claves=("holgura_corredera", "corredera_largos"))
        if m["bandejas"]:
            ba = R("bandeja_alto")
            pieza(n, "Bandeja extraíble: base", m["bandejas"], libre - hc, corredera, cantos=(1, 0),
                  formula=(f"ancho libre − holgura = {libre:g} − {hc:g}", f"largo de corredera = {corredera}"),
                  claves=("holgura_corredera", "corredera_largos"))
            pieza(n, "Bandeja extraíble: frente", m["bandejas"], libre - hc, ba, "frente", (2, 2), "canto2",
                  formula=(f"ancho libre − holgura = {libre:g} − {hc:g}", f"alto de bandeja = {ba:g}"),
                  claves=("holgura_corredera", "bandeja_alto"))
        if quita:
            alto_zona = sum(m["cajones"]) + R("bandeja_zona") * m["bandejas"]
            pieza(n, "Suplemento para correderas", 2, alto_zona, corredera,
                  formula=(f"altos de cajones + {r['bandeja_zona']:g} por bandeja = {alto_zona:g}",
                           f"largo de corredera = {corredera}"), claves=("retiro", "bandeja_zona"))

        tabla = R("bisagras_por_alto") if m["puertas"] else None
        por_puerta = [por_alto(tabla, p["alto"]) for p in m["puertas"]]
        if bisagra:
            nombre_bisagra = f"Bisagras {bisagra['fabricante']} {bisagra['modelo']}".strip()
        else:
            nombre_bisagra = "Bisagras cazoleta 35 mm" + (" de gran apertura sin invasión" if moviles else "")
        herraje(n, nombre_bisagra, "bisagra_ancha" if con_puertas and moviles else "bisagra", sum(por_puerta),
                " + ".join(map(str, por_puerta)) + " según el alto de cada puerta")
        herraje(n, "Tiradores", "tirador", len(m["puertas"]) + len(m["cajones"]), "1 por puerta y por cajón")
        if moviles:
            nombre_corredera = (f"Correderas {corredera_modelo['fabricante']} {corredera_modelo['modelo']}".strip()
                                if corredera_modelo else "Correderas telescópicas estándar")
            herraje(n, f"{nombre_corredera} {corredera} mm (juego)", "corredera", moviles, "1 juego por cajón o bandeja")
        if m["estantes"]:
            herraje(n, "Soportes de estante", "soporte", R("soportes_por_estante") * m["estantes"],
                    f"{r['soportes_por_estante']} por estante")
        herraje(n, "Barral con soportes", "barral", m["barrales"], "dibujado en el plano", "plano")
        tc, tk, tb = R("tornillos_caja"), r["tornillos_por_cajon"], r["tornillos_por_bandeja"]
        if m["cajones"]:
            usadas.add("tornillos_por_cajon")
        if m["bandejas"] or m["divisiones"]:
            usadas.add("tornillos_por_bandeja")
        herraje(n, "Tornillos de armado", "tornillo", tc + tk * len(m["cajones"]) + tb * m["bandejas"]
                + tb * m["divisiones"], f"{tc} de caja, {tk} por cajón, {tb} por bandeja o división")
        paso = R("tornillos_fondo_paso")
        herraje(n, "Tornillos de fondo", "tornillo_fondo", math.ceil(2 * (W + H) / paso), f"1 cada {paso:g} mm")

        if m["estantes"] and wi > R("pandeo_estante"):
            avisos.append(f"{n}: estantes de {wi} mm en {e} mm se van a pandear con peso. Sumá una división, "
                          "un refuerzo o usá 25 mm.")
        if m["puertas"] and any(p["alto"] > R("puerta_alta") for p in m["puertas"]):
            avisos.append(f"{n}: puertas de más de {r['puerta_alta'] / 1000:g} m en melamina tienden a torcerse. "
                          "Evaluá tensores o dividirlas.")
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
        nt, zr = R("zocalo_travesanos"), R("zocalo_retiro")
        pieza("Zócalo", "Zócalo: frente y fondo", 2, total, lectura["zocalo"], cantos=(1, 0), origen="plano",
              formula=(f"ancho total = {total:g}", f"alto de zócalo = {lectura['zocalo']:g}"))
        pieza("Zócalo", "Zócalo: travesaños", nt, prof - 2 * e - zr, lectura["zocalo"], cantos=(0, 0),
              formula=(f"P − 2·E − {zr:g} = {prof:g} − 2·{e:g} − {zr:g}", f"alto de zócalo = {lectura['zocalo']:g}"),
              claves=("zocalo_travesanos", "zocalo_retiro", "espesor"))
        herraje("Zócalo", "Tornillos de armado", "tornillo", R("tornillos_zocalo"), f"{nt} travesaños")
    dibujado = {m["espesor"] for m in modulos}
    if dibujado - {e}:
        avisos.insert(0, f"El plano dibuja tableros de {', '.join(map(str, sorted(dibujado)))} mm y el despiece usa "
                         f"{e} mm. Confirmá con quién diseñó qué placa va.")
    if reglas is None:  # sin reglas del proyecto: se avisa lo supuesto, como siempre
        avisos.append(f"Supuse fondo de {fondo:g} mm aplicado por detrás y {JUNTA} mm entre puerta y cuerpo, "
                      "para respetar la profundidad total.")
    if any(mm["puertas"] for mm in modulos):
        usadas.add("luz")
    return {"piezas": piezas, "herrajes": lista_herrajes, "avisos": avisos, "profundidad": prof,
            "reglas_usadas": sorted(usadas)}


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
