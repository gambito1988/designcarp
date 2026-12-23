"""Planos en PDF: guarda el archivo, dibuja cada página y ubica las cotas escritas en metros."""
import base64
import binascii
import io
import re
import threading
import uuid
from datetime import date

import pypdfium2 as pdfium
from flask import Blueprint, jsonify, request, send_file
from PIL import Image, ImageOps

from db import DATOS, Error, db, fila, filas, insertar
from detector import analizar

rutas = Blueprint("planos", __name__, url_prefix="/api/planos")
CARPETA = DATOS / "planos"
CANDADO = threading.Lock()  # PDFium no admite usarse desde dos hilos a la vez
# 0,52 · 2,08 · +2.80 (no toma fechas como 30.09.2026)
COTA = re.compile(r"(?<![\d.,])\+?(\d{1,2}[.,]\d{2})(?![\d]|[.,]\d)")
ESCALA = 2.5
MAX_PAGINAS = 200  # un juego de planos de obra rara vez llega a 100; más que esto es un error o un abuso


def pagina_de(pid, n, usar):
    plano = fila("SELECT * FROM planos WHERE id=?", pid)
    if not 1 <= n <= plano["paginas"]:
        raise Error("Esa página no existe.")
    ruta = CARPETA / plano["archivo"]
    if not ruta.exists():
        raise Error("Falta el archivo del plano en la carpeta 'planos'.")
    with CANDADO:
        doc = pdfium.PdfDocument(ruta)
        try:
            return usar(doc[n - 1])
        finally:
            doc.close()


def dibujar(pagina):
    ancho, alto = pagina.get_size()
    escala = min(ESCALA, 4000 / max(ancho, alto))
    return pagina.render(scale=escala)


def cotas(pagina):
    mapa = dibujar(pagina)
    convertir = mapa.get_posconv(pagina)
    textos = pagina.get_textpage()
    total = textos.count_chars()
    # PDFium puede pegar dos cotas separadas ("0,330,35"): se corta cuando las letras quedan lejos
    letras, indices, previa = "", [], None
    for i in range(total):
        letra = (textos.get_text_range(i, 1) or " ")[:1]
        caja = textos.get_charbox(i) if letra.strip() else None
        if caja and previa:
            hueco = max(caja[0] - previa[2], previa[0] - caja[2], caja[1] - previa[3], previa[1] - caja[3])
            lado = max(c[k + 2] - c[k] for c in (caja, previa) for k in (0, 1))
            if hueco > 0.8 * lado:
                letras += " "
                indices.append(None)
        letras += letra
        indices.append(i)
        previa = caja
    halladas = []
    for m in COTA.finditer(letras):
        cajas = [textos.get_charbox(indices[k]) for k in range(*m.span()) if indices[k] is not None]
        izq, abajo = min(c[0] for c in cajas), min(c[1] for c in cajas)
        der, arriba = max(c[2] for c in cajas), max(c[3] for c in cajas)
        puntos = [convertir.to_bitmap(x, y) for x in (izq, der) for y in (abajo, arriba)]
        xs, ys = [q[0] for q in puntos], [q[1] for q in puntos]
        mm = round(float(m[1].replace(",", ".")) * 1000)
        if mm and der > izq:
            halladas.append({"texto": m[0], "mm": mm,
                             "x": round(100 * min(xs) / mapa.width, 3), "y": round(100 * min(ys) / mapa.height, 3),
                             "w": round(100 * (max(xs) - min(xs)) / mapa.width, 3),
                             "h": round(100 * (max(ys) - min(ys)) / mapa.height, 3)})
    return halladas


def imagen_a_pdf(contenido):
    """La foto o el escaneo queda como PDF de una página (sin texto: las medidas se cargan a mano)."""
    try:
        foto = Image.open(io.BytesIO(contenido))
        if foto.width * foto.height > 50_000_000:
            raise Error("La imagen es demasiado grande (más de 50 megapíxeles).")
        salida = io.BytesIO()
        ImageOps.exif_transpose(foto).convert("RGB").save(salida, "PDF", resolution=150)
    except (OSError, ValueError, Image.DecompressionBombError):
        raise Error("La imagen está dañada.")
    return salida.getvalue()


def preparar(contenido):
    """Valida un archivo subido y lo deja listo para guardar.

    Devuelve (pdf, original, formato, paginas, metadatos): pdf es lo que se procesa; original son
    los bytes de la imagen tal como llegó (None si ya era un PDF); formato es 'pdf', 'png' o 'jpg';
    metadatos describe el archivo original (§6.1).
    El tipo se decide por los primeros bytes del archivo, nunca por el nombre."""
    original, formato, metadatos = None, "pdf", {}
    if contenido.startswith((b"\xff\xd8\xff", b"\x89PNG")):
        formato = "png" if contenido.startswith(b"\x89PNG") else "jpg"
        metadatos = metadatos_imagen(contenido)
        original, contenido = contenido, imagen_a_pdf(contenido)
    if not contenido.startswith(b"%PDF"):
        raise Error("Tiene que ser un PDF, JPG o PNG.")
    with CANDADO:
        try:
            doc = pdfium.PdfDocument(contenido)
            try:
                paginas = len(doc)
                if formato == "pdf":
                    metadatos = {"version_pdf": doc.get_version(),
                                 "info": {k: str(v)[:300] for k, v in doc.get_metadata_dict(skip_empty=True).items()}}
            finally:
                doc.close()
        except pdfium.PdfiumError:
            raise Error("El PDF está dañado o tiene contraseña.")
    if not paginas:
        raise Error("El PDF no tiene páginas.")
    if paginas > MAX_PAGINAS:
        raise Error(f"El PDF tiene {paginas} páginas; el máximo es {MAX_PAGINAS}. Dividilo en partes.")
    return contenido, original, formato, paginas, metadatos


def metadatos_imagen(contenido):
    try:
        foto = Image.open(io.BytesIO(contenido))
        dpi = foto.info.get("dpi")
        return {"ancho_px": foto.width, "alto_px": foto.height, "modo": foto.mode,
                "dpi": [round(float(v), 1) for v in dpi] if dpi else None}
    except (OSError, ValueError, Image.DecompressionBombError):
        raise Error("La imagen está dañada.")


def guardar_archivos(pdf, original, formato):
    """Escribe el PDF (y la imagen original, con el mismo nombre) en la carpeta de planos.
    Devuelve el nombre del PDF. Nunca se usa el nombre recibido como ruta."""
    CARPETA.mkdir(exist_ok=True)
    archivo = f"{uuid.uuid4().hex}.pdf"
    (CARPETA / archivo).write_bytes(pdf)
    if original:  # el documento original se conserva sin tocar
        (CARPETA / archivo).with_suffix("." + formato).write_bytes(original)
    return archivo


def borrar_archivos(archivo):
    for extension in (".pdf", ".jpg", ".png"):
        (CARPETA / archivo).with_suffix(extension).unlink(missing_ok=True)


@rutas.post("")
def subir():
    f = request.get_json(silent=True) or {}
    try:
        contenido = base64.b64decode(f.get("contenido", ""), validate=True)
    except (binascii.Error, ValueError, TypeError):
        raise Error("No se pudo leer el archivo.")
    if len(contenido) > 20 * 1024 * 1024:
        raise Error("El archivo supera los 20 MB.")
    pdf, original, formato, paginas, _ = preparar(contenido)
    archivo = guardar_archivos(pdf, original, formato)
    nuevo = insertar("planos", nombre=str(f.get("nombre") or "plano.pdf")[:150], archivo=archivo,
                     paginas=paginas, subido=date.today().isoformat())
    db().commit()
    return jsonify({"id": nuevo})


def texto_de(pagina):
    return pagina.get_textpage().get_text_range()


@rutas.get("/analisis")
def analisis():
    """Analiza varios planos juntos: ?ids=1,2,3"""
    ids = [int(x) for x in request.args.get("ids", "").split(",") if x.isdigit()][:30]
    if not ids:
        raise Error("Elegí al menos un plano.")
    salida = []
    for plano in filas("SELECT * FROM planos ORDER BY id"):
        if plano["id"] not in ids:
            continue
        for n in range(1, plano["paginas"] + 1):
            try:
                datos = pagina_de(plano["id"], n, lambda p: {**analizar(texto_de(p)), "cotas": len(cotas(p))})
            except Error as e:  # un plano con problemas no frena a los demás
                datos = {"error": str(e)}
            salida.append({"plano": plano["id"], "nombre": plano["nombre"], "pagina": n, **datos})
    return jsonify(salida)


@rutas.get("/<int:pid>/pagina/<int:n>")
def pagina(pid, n):
    return jsonify({"imagen": f"/api/planos/{pid}/imagen/{n}", **pagina_de(pid, n, lambda p: {"cotas": cotas(p), "analisis": analizar(texto_de(p))})})


@rutas.get("/<int:pid>/imagen/<int:n>")
def imagen(pid, n):
    def png(p):
        salida = io.BytesIO()
        dibujar(p).to_pil().save(salida, "PNG")
        salida.seek(0)
        return salida
    return send_file(pagina_de(pid, n, png), mimetype="image/png", max_age=0)


@rutas.delete("/<int:pid>")
def borrar(pid):
    plano = fila("SELECT * FROM planos WHERE id=?", pid)
    vinculado = filas("""SELECT d.version_documento, p.nombre AS proyecto FROM documentos d
                         JOIN proyectos p ON p.id=d.proyecto_id WHERE d.plano_id_legacy=?""", pid)
    if vinculado:
        v = vinculado[0]
        raise Error(f"Este plano es la versión {v['version_documento']} de un documento del proyecto "
                    f"«{v['proyecto']}». Los documentos de un proyecto no se borran: se conservan como historial.")
    db().execute("DELETE FROM planos WHERE id=?", (pid,))
    db().commit()
    borrar_archivos(plano["archivo"])
    return jsonify({})
