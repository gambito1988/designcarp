"""Exporta un presupuesto a Excel: resumen, renglones, despiece y cortes."""
from io import BytesIO

from db import Error


def libro(p, cortes):
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
    except ImportError:
        raise Error("Falta el componente de Excel. Cerrá el programa y abrilo con iniciar.bat con internet.")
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
    salida = BytesIO()
    wb.save(salida)
    salida.seek(0)
    return salida
