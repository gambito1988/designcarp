"""Modelo 3D derivado del modelo paramétrico (§12, Fase 8). Funciones puras.

Cada pieza de la receta se coloca como una caja (sólido) con sus medidas de corte exactas: largo, ancho y
espesor salen de la receta, no del dibujo. La posición sale de las mismas reglas con las que desarme.py calculó
las piezas (espesor, junta, fondo, luz, retiro, holgura de correderas...). Lo que el plano no indica (dónde va
cada estante, división o cajón) se ubica parejo y queda marcado como aproximado.

Ejes en mm: x de izquierda a derecha (mirando el frente), y de abajo hacia arriba (y = 0 es el piso del
local), z de adelante hacia atrás (z = 0 es la cara de adelante de las puertas o de la caja).

verificar() compara despiece, 3D y esquema 2D: cada pieza tiene tantos sólidos como su cantidad y con sus
medidas, cada módulo ocupa lo mismo en 3D que en el frente 2D, y la profundidad total es la del modelo.
"""
TOL = 0.6  # mm (las medidas de corte se redondean a mm)

EXPLOSION = {"Caja": (0, 0, 0), "Fondo": (0, 0, 1), "Zócalo": (0, -1, 0), "Interior": (0, 0, -0.4),
             "Puertas": (0, 0, -1.6), "Cajones y bandejas": (0, 0, -1.1), "Otros": (0, 0, -0.6)}


def _reglas(receta):
    return {k: v["valor"] for k, v in receta.get("reglas", {}).get("usadas", {}).items()}


def ensamblar(lectura, receta):
    """Sólidos de la receta ubicados en el espacio. Devuelve {"solidos", "medidas", "sin_ubicar"}."""
    from muebleia.editor.modelo import componente_de

    r = _reglas(receta)
    e = r.get("espesor", 18)
    fondo = r.get("fondo", 3)
    luz = r.get("luz", 0)
    junta = r.get("junta", 0)
    prof = (receta.get("dimensiones") or [{}])[0].get("profundidad") or lectura.get("profundidad") or 0
    zocalo = lectura.get("zocalo") or 0
    por_nombre = {}
    for p in receta["piezas"]:
        por_nombre.setdefault((p["modulo"], p["nombre"]), []).append(p)
    usados = {}  # (modulo, nombre) -> cuántos sólidos ya se pusieron de cada pieza de ese nombre
    solidos = []

    def poner(modulo, nombre, x, y, z, dx, dy, dz, aproximado=False):
        """Ubica la próxima unidad de la pieza (modulo, nombre). dx/dy/dz se pasan con las medidas de corte."""
        lista = por_nombre.get((modulo, nombre), [])
        k = usados.get((modulo, nombre), 0)
        acumulado = 0
        for p in lista:
            if k < acumulado + p["cantidad"]:
                usados[(modulo, nombre)] = k + 1
                solidos.append({"codigo": p["codigo"], "unidad": k - acumulado + 1, "nombre": nombre,
                                "modulo": modulo, "componente": componente_de(nombre),
                                "material": (p["material"] or {}).get("nombre"),
                                "x": x, "y": y, "z": z, "dx": dx, "dy": dy, "dz": dz,
                                "espesor_supuesto": p["espesor"] is None, "aproximado": aproximado,
                                "explosion": EXPLOSION[componente_de(nombre)]})
                return
            acumulado += p["cantidad"]

    def grosor(modulo, nombre, defecto):
        lista = por_nombre.get((modulo, nombre), [])
        return (lista[0]["espesor"] if lista and lista[0]["espesor"] else defecto)

    x0 = 0
    for m in lectura["modulos"]:
        n, W, H = m["nombre"], m["ancho"], m["alto"]
        wi = W - 2 * e
        con_puertas = bool(m["puertas"])
        y0 = zocalo
        zf = (e + junta) if con_puertas else 0  # cara de adelante de la caja
        lat = por_nombre.get((n, "Lateral"), [{}])[0]
        pc = lat.get("ancho", prof - fondo - zf)  # profundidad de la caja, la del despiece
        ef = grosor(n, "Fondo", fondo)
        for xx in (x0, x0 + W - e):
            poner(n, "Lateral", xx, y0, zf, e, H, pc)
        for yy in (y0, y0 + H - e):
            poner(n, "Techo y piso", x0 + e, yy, zf, wi, e, pc)
        poner(n, "Fondo", x0, y0, prof - ef, W, H, ef)
        de = r.get("descuento_estante", 0)
        for k in range(m["divisiones"]):
            xx = x0 + e + wi * (k + 1) / (m["divisiones"] + 1) - e / 2
            poner(n, "División vertical", xx, y0 + e, zf, e, H - 2 * e, pc - de, True)
        # cajones apilados desde abajo, detrás de las puertas si las hay (con el retiro)
        moviles = len(m["cajones"]) + m["bandejas"]
        quita = r.get("retiro", 0) if con_puertas and moviles else 0
        libre = wi - 2 * quita
        hc, da = r.get("holgura_corredera", 0), r.get("cajon_descuento_alto", 0)
        # largo de corredera: el largo del lateral de cajón o el ancho de la base de bandeja (como en desarme)
        corredera = next((p["largo"] for p in por_nombre.get((n, "Lateral de cajón"), [])), 0) or \
            next((p["ancho"] for p in por_nombre.get((n, "Bandeja extraíble: base"), [])), 0)
        yk = y0 + e
        xi = x0 + e + quita + hc / 2  # cara exterior del cajón
        for a in m["cajones"]:
            poner(n, "Frente de cajón", x0 + e + quita + luz, yk + luz / 2, zf, libre - 2 * luz, a - luz, e)
            ec = grosor(n, "Fondo de cajón", fondo)
            poner(n, "Fondo de cajón", xi, yk + luz / 2, zf + e, libre - hc, ec, corredera)
            for xx in (xi, xi + libre - hc - e):
                poner(n, "Lateral de cajón", xx, yk + luz / 2 + ec, zf + e, e, a - da, corredera)
            for zz in (zf + e, zf + e + corredera - e):
                poner(n, "Contrafrente y trasera de cajón", xi + e, yk + luz / 2 + ec, zz, libre - hc - 2 * e,
                      a - da, e)
            yk += a
        ba, bz = r.get("bandeja_alto", 0), r.get("bandeja_zona", 0)
        for _ in range(m["bandejas"]):
            poner(n, "Bandeja extraíble: base", xi, yk, zf + e, libre - hc, e, corredera, True)
            poner(n, "Bandeja extraíble: frente", xi, yk, zf, libre - hc, ba, e, True)
            yk += bz
        if quita:
            alto_zona = yk - (y0 + e)
            for xx in (x0 + e, x0 + W - e - e):
                poner(n, "Suplemento para correderas", xx, y0 + e, zf, e, alto_zona, corredera)
        # estantes parejos en lo que queda libre arriba de los cajones
        arriba, abajo = y0 + H - e, yk
        for k in range(m["estantes"]):
            yy = abajo + (arriba - abajo) * (k + 1) / (m["estantes"] + 1) - e / 2
            poner(n, "Estante", x0 + e + r.get("juego_estante", 0) / 2, yy, zf, wi - r.get("juego_estante", 0), e,
                  pc - de, True)
        xp = x0
        for p in m["puertas"]:
            ep = grosor(n, "Puerta", e)
            poner(n, "Puerta", xp + luz / 2, y0 + H - p["alto"] + luz / 2, 0, p["ancho"] - luz, p["alto"] - luz, ep)
            xp += p["ancho"]
        x0 += W
    total = x0
    if zocalo:
        zr = r.get("zocalo_retiro", 0)
        for zz in (zr, prof - e):
            poner("Zócalo", "Zócalo: frente y fondo", 0, 0, zz, total, zocalo, e)
        nt = sum(p["cantidad"] for p in por_nombre.get(("Zócalo", "Zócalo: travesaños"), []))
        for k in range(nt):
            xx = 0 if nt == 1 else k * (total - e) / (nt - 1)
            poner("Zócalo", "Zócalo: travesaños", xx, 0, zr + e, e, zocalo, prof - 2 * e - zr)
    # lo que no tiene lugar conocido en el modelo se muestra al costado, sin inventarle una posición
    sin_ubicar, xs = [], total + 200
    for (mod, nombre), lista in por_nombre.items():
        faltan = sum(p["cantidad"] for p in lista) - usados.get((mod, nombre), 0)
        for _ in range(faltan):
            p = next(p for p in lista)
            esp = p["espesor"] or e
            poner(mod, nombre, xs, 0, 0, p["ancho"], p["largo"], esp, True)
            solidos[-1]["sin_ubicar"] = True
            sin_ubicar.append(solidos[-1]["codigo"])
            xs += p["ancho"] + 50
    alto = max((s["y"] + s["dy"] for s in solidos), default=0)
    return {"solidos": solidos, "medidas": {"ancho": total, "alto": alto, "profundidad": prof},
            "sin_ubicar": sorted(set(sin_ubicar))}


def verificar(modelo, receta, esquema, lectura):
    """Diferencias entre despiece, 3D y 2D (lista vacía = coinciden)."""
    salida = []
    por_codigo = {}
    for s in modelo["solidos"]:
        por_codigo.setdefault(s["codigo"], []).append(s)
    for p in receta["piezas"]:
        lista = por_codigo.get(p["codigo"], [])
        if len(lista) != p["cantidad"]:
            salida.append(f"{p['codigo']} {p['nombre']}: el despiece dice {p['cantidad']} y el 3D tiene {len(lista)}.")
        for s in lista:
            corte = sorted([p["largo"], p["ancho"]])
            caras = sorted([s["dx"], s["dy"], s["dz"]])
            if not any(abs(a - corte[0]) < TOL and abs(b - corte[1]) < TOL
                       for a, b in ((caras[0], caras[1]), (caras[0], caras[2]), (caras[1], caras[2]))):
                salida.append(f"{p['codigo']} {p['nombre']}: en 3D mide {s['dx']:g} × {s['dy']:g} × {s['dz']:g} y "
                              f"en el despiece {p['largo']} × {p['ancho']}.")
    frente = [x for x in esquema["frente"]["elementos"] if x["tipo"] == "modulo"]
    for x in frente:
        caja = [s for s in modelo["solidos"] if s["modulo"] == x["modulo"] and s["nombre"] in ("Lateral", "Techo y piso")]
        if not caja:
            continue
        x0, x1 = min(s["x"] for s in caja), max(s["x"] + s["dx"] for s in caja)
        y0, y1 = min(s["y"] for s in caja), max(s["y"] + s["dy"] for s in caja)
        alto_2d = x["h"]
        if abs(x0 - x["x"]) > TOL or abs(x1 - (x["x"] + x["w"])) > TOL or abs((y1 - y0) - alto_2d) > TOL:
            salida.append(f"{x['modulo']}: en 3D ocupa {x1 - x0:g} × {y1 - y0:g} y en el frente 2D {x['w']:g} × {alto_2d:g}.")
        if abs(y0 - (lectura.get("zocalo") or 0)) > TOL:
            salida.append(f"{x['modulo']}: no apoya sobre el zócalo en 3D.")
    prof = modelo["medidas"]["profundidad"]
    ubicados = [s for s in modelo["solidos"] if not s.get("sin_ubicar")]
    if ubicados and prof:
        z1 = max(s["z"] + s["dz"] for s in ubicados)
        if abs(z1 - prof) > TOL:
            salida.append(f"La profundidad en 3D es {z1:g} mm y en el modelo {prof:g} mm.")
    return salida
