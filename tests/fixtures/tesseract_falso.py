"""Imita la interfaz de línea de comandos de Tesseract para probar muebleia.ocr sin instalarlo.

  --version             -> "tesseract 5.9.9-falso"
  --list-langs          -> eng, spa, osd
  stdin stdout ... tsv  -> lee el PNG de la entrada y devuelve en TSV las palabras de la variable
                           TESSERACT_FALSO_PALABRAS (JSON: [{texto, x0, y0, x1, y1, conf, linea}], con
                           x/y como FRACCIÓN del ancho/alto de la imagen: no depende de la resolución).
  TESSERACT_FALSO_FALLA=1 -> termina con error, como un Tesseract roto.
"""
import io
import json
import os
import sys

from PIL import Image

args = sys.argv[1:]
if "--version" in args:
    print("tesseract 5.9.9-falso\n leptonica-1.0")
    sys.exit(0)
if "--list-langs" in args:
    print('List of available languages in "/falso/tessdata/" (3):\neng\nosd\nspa')
    sys.exit(0)
if os.environ.get("TESSERACT_FALSO_FALLA"):
    sys.stderr.write("Error: falla simulada\n")
    sys.exit(1)
imagen = Image.open(io.BytesIO(sys.stdin.buffer.read()))
W, H = imagen.size
filas = ["level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext",
         "1\t1\t0\t0\t0\t0\t0\t0\t%d\t%d\t-1\t" % (W, H)]
for i, p in enumerate(json.loads(os.environ.get("TESSERACT_FALSO_PALABRAS", "[]")), 1):
    x0, y0, x1, y1 = round(p["x0"] * W), round(p["y0"] * H), round(p["x1"] * W), round(p["y1"] * H)
    filas.append(f"5\t1\t1\t1\t{p.get('linea', 1)}\t{i}\t{x0}\t{y0}\t{x1 - x0}\t{y1 - y0}\t{p['conf']}\t{p['texto']}")
sys.stdout.write("\n".join(filas) + "\n")
