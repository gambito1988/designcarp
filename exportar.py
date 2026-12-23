"""Exporta a Excel: un presupuesto (resumen, renglones, despiece y cortes) y la orden de fabricación de una
revisión de receta (libro_orden, desde el mismo documento que la pantalla y el PDF)."""
from io import BytesIO

from db import Error


def _openpyxl():
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
    except ImportError:
        raise Error("Falta el componente de Excel. Cerrá el programa y abrilo con iniciar.bat con internet.")
    return Workbook, Font


def libro(p, cortes):
    Workbook, Font = _openpyxl()
    wb = Workbook()

    def hoja(ws, titulo, filas):
        ws.title = titulo
        for f in filas:
            ws.append(f)
            for c in ws[ws.max_row]:
                if isinstance(c.value, str):
                    c.data_type = "s"  # un nombre que empiece con "=" no se ejecuta como fórmula
        for c in ws[1]:
            c.font = Font(bold=True)
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = min(50, 3 + max(len(str(c.value or "")) for c in col))

    t = p["total"]
    resumen = [["Presupuesto", p["id"]], ["Cliente", p["cliente"]], ["Trabajo", p["descripcion"]],
               ["Fecha", p["fecha"]], ["Estado", p["estado"]]]
    for nombre, clave in (("Materiales", "materiales"), ("Insumos", "insumos"), ("Mano de obra", "mano"),
                          ("Gastos fijos", "fijos"), ("Otros", "otros"), ("Costo", "costo"),
                          ("Impuestos", "impuestos"), ("Ganancia", "ganancia"), ("Neto", "precio"),
                          ("IVA", "iva"), ("Flete e instalación", "aparte"), ("Total", "total")):
        resumen.append([nombre, t[clave] / 100])
    hoja(wb.active, "Resumen interno", resumen)
    for f in wb.active.iter_rows(min_row=6, min_col=2, max_col=2):
        f[0].number_format = "#,##0.00"
    hoja(wb.create_sheet(), "Renglones", [["Detalle", "Cantidad", "Unidad", "Precio", "Subtotal"]] + [
        [i["detalle"], i["cantidad"] / 1000, i["unidad"], i["precio"] / 100, i["subtotal"] / 100]
        for i in p["items"]])
    hoja(wb.create_sheet(), "Despiece", [["Mueble", "Pieza", "Cantidad", "Largo mm", "Ancho mm", "Material",
                                          "Tapacanto", "Lados largos", "Lados cortos"]] + [
        [m["nombre"], x["nombre"], x["cantidad"], x["largo"], x["ancho"], x["material"], x["canto"],
         x["canto_largos"], x["canto_anchos"]] for m in p["muebles"] for x in m["datos"]["piezas"]])
    hoja(wb.create_sheet(), "Cortes", [["Material", "Placa", "Mueble", "Pieza", "X mm", "Y mm", "Largo mm",
                                        "Ancho mm", "Girada"]] + [
        [g["material"], n, x["mueble"], x["nombre"], x["x"], x["y"], x["w"], x["h"], "sí" if x["girada"] else "no"]
        for g in cortes["grupos"] for n, placa in enumerate(g["placas"], 1)
        for x in sorted(placa["piezas"], key=lambda q: (q["y"], q["x"]))] + [
        [g["material"], "NO ENTRA", x["mueble"], x["nombre"], "", "", x["l"], x["a"], ""]
        for g in cortes["grupos"] for x in g["fuera"]])
    hoja(wb.create_sheet(), "Placas", [["Material", "Placas", "Aprovechamiento %", "Desperdicio %",
                                        "Sobrantes reutilizables", "m² de sobrantes", "Cortes", "Metros de corte",
                                        "Estrategia"]] + [
        [g["material"], g["metricas"]["placas"], g["metricas"]["aprovechamiento"], g["metricas"]["desperdicio"],
         g["metricas"]["sobrantes"], g["metricas"]["m2_sobrantes"], g["metricas"]["cortes"],
         g["metricas"]["metros_corte"], g["estrategia"]] for g in cortes["grupos"]])
    salida = BytesIO()
    wb.save(salida)
    salida.seek(0)
    return salida


HOJAS_ORDEN = {"piezas": "Piezas", "materiales": "Placas", "cantos": "Cantos", "herrajes": "Herrajes",
               "mecanizados": "Mecanizados", "advertencias": "Advertencias", "armado": "Armado",
               "controles": "Controles", "plan": "Plan de corte", "cortes": "Piezas por placa",
               "sobrantes": "Sobrantes"}
FORMATO_EXCEL = {"entero": "0", "mm": "General", "m2": "0.000", "m": "0.000", "pct": '0.0" %"'}


def libro_orden(doc):
    """Excel de la orden (§18): hoja "Orden" con la cabecera y la huella, y una hoja por tabla del documento.
    Las celdas guardan el valor (no el texto): el número que ve la pantalla, con su formato."""
    from muebleia.exports.orden import texto
    Workbook, Font = _openpyxl()
    wb = Workbook()
    ws = wb.active
    ws.title = "Orden"
    filas = ([["Orden de fabricación y plan de corte", ""]] + ([["Aviso", doc["aviso"]]] if doc["aviso"] else [])
             + doc["cabecera"] + [["Huella del documento", doc["huella"]], ["Nota", doc["nota_corte"]]])
    for f in filas:
        ws.append(f)
        for c in ws[ws.max_row]:
            c.data_type = "s"
    ws["A1"].font = Font(bold=True, size=13)
    for c in ws["A"]:
        c.font = Font(bold=True, size=c.font.size)
    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 110
    for s in doc["secciones"]:
        h = wb.create_sheet(HOJAS_ORDEN.get(s["clave"], s["clave"])[:31])
        h.append([c["titulo"] for c in s["columnas"]])
        for c in h[1]:
            c.font = Font(bold=True)
        for fila in s["filas"]:
            h.append([texto(v, c["tipo"]) if c["tipo"] in ("texto", "sino") and v is not None else v
                      for v, c in zip(fila, s["columnas"])])
            for celda, c in zip(h[h.max_row], s["columnas"]):
                if c["tipo"] in FORMATO_EXCEL and celda.value is not None:
                    celda.number_format = FORMATO_EXCEL[c["tipo"]]
                elif isinstance(celda.value, str):
                    celda.data_type = "s"  # un texto que empiece con "=" no se ejecuta como fórmula
        if not s["filas"] and s["vacio"]:
            h.append([s["vacio"]])
        h.freeze_panes = "A2"
        for col in h.columns:
            h.column_dimensions[col[0].column_letter].width = min(60, 3 + max(len(str(c.value or "")) for c in col))
    salida = BytesIO()
    wb.save(salida)
    salida.seek(0)
    return salida
