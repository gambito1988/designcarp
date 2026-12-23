"""OCR intercambiable (docs/ARCHITECTURE.md, D7).

Dos motores:
- MotorNulo: no reconoce nada. Es el que se usa si Tesseract no está instalado o si el ajuste
  'ocr_motor' vale 'ninguno'. La app funciona igual; las páginas escaneadas quedan con
  sus medidas "a cargar a mano".
- MotorTesseract: llama al programa tesseract instalado en la PC (no a un servicio externo: la
  imagen nunca sale de la computadora). Se busca en este orden: la variable de entorno
  TESSERACT_CMD, el PATH y las carpetas de instalación habituales de Windows.

reconocer(imagen PIL) devuelve palabras: {texto, caja_px: (x0, y0, x1, y1) con origen arriba a
la izquierda, confianza: 0-100, linea: identificador de la línea}.
"""
import io
import os
import shutil
import subprocess
import sys
from pathlib import Path

PREFERIDOS = ("spa", "eng")  # planos en castellano; inglés para siglas y rótulos de programas CAD
TIEMPO_MAXIMO = 180  # segundos por página


class ErrorOCR(Exception):
    """El motor está instalado pero falló con esta página."""


class MotorNulo:
    nombre, version, idiomas = "ninguno", "", ()
    disponible = False
    motivo = "OCR desactivado"

    def reconocer(self, imagen):
        return []

    def estado(self):
        return {"motor": self.nombre, "disponible": False, "version": "", "idiomas": [], "motivo": self.motivo}


def _sin_consola():
    """En Windows, evita que aparezca una ventana negra cada vez que se llama a tesseract."""
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}


class MotorTesseract:
    nombre = "tesseract"

    def __init__(self, comando):
        """comando: lista con el ejecutable (y argumentos previos, para las pruebas)."""
        self.comando = list(comando)
        self.version, self.idiomas, self.motivo = "", (), ""
        try:
            salida = self._correr(["--version"], timeout=20)
            self.version = (salida.stdout or salida.stderr).decode("utf-8", "replace").splitlines()[0].strip()
            r = self._correr(["--list-langs"], timeout=20)
            texto = (r.stdout + b"\n" + r.stderr).decode("utf-8", "replace").splitlines()
            instalados = {x.strip() for x in texto if x.strip() and " " not in x.strip() and ":" not in x}
            self.idiomas = tuple(i for i in PREFERIDOS if i in instalados) or tuple(
                sorted(i for i in instalados if i != "osd"))[:1]
            if not self.idiomas:
                self.motivo = "Tesseract no tiene ningún idioma instalado."
        except (OSError, subprocess.SubprocessError, IndexError) as e:
            self.motivo = f"No se pudo ejecutar Tesseract: {e}"

    @property
    def disponible(self):
        return bool(self.version and self.idiomas)

    def _correr(self, argumentos, entrada=None, timeout=TIEMPO_MAXIMO):
        return subprocess.run(self.comando + argumentos, input=entrada, capture_output=True, timeout=timeout,
                              check=False, **_sin_consola())

    def estado(self):
        return {"motor": self.nombre, "disponible": self.disponible, "version": self.version,
                "idiomas": list(self.idiomas), "motivo": self.motivo}

    def reconocer(self, imagen):
        if not self.disponible:
            raise ErrorOCR(self.motivo or "Tesseract no está disponible.")
        png = io.BytesIO()
        imagen.save(png, "PNG")
        # --psm 11: texto disperso, sin suponer párrafos (lo habitual en un plano)
        argumentos = ["stdin", "stdout", "-l", "+".join(self.idiomas), "--psm", "11", "tsv"]
        try:
            r = self._correr(argumentos, png.getvalue())
        except subprocess.TimeoutExpired:
            raise ErrorOCR(f"Tesseract tardó más de {TIEMPO_MAXIMO} s con esta página.")
        except OSError as e:
            raise ErrorOCR(f"No se pudo ejecutar Tesseract: {e}")
        if r.returncode != 0:
            raise ErrorOCR("Tesseract falló: " + r.stderr.decode("utf-8", "replace").strip()[-300:])
        return leer_tsv(r.stdout.decode("utf-8", "replace"))


def leer_tsv(tsv):
    """Palabras del formato TSV de Tesseract (nivel 5 = palabra)."""
    palabras = []
    lineas = tsv.splitlines()
    if not lineas:
        return palabras
    cabeza = lineas[0].split("\t")
    for fila in lineas[1:]:
        campos = fila.split("\t")
        if len(campos) != len(cabeza):
            continue
        d = dict(zip(cabeza, campos))
        texto = d.get("text", "").strip()
        try:
            if d["level"] != "5" or not texto:
                continue
            x, y, w, h = (int(d[k]) for k in ("left", "top", "width", "height"))
            confianza = max(0, min(100, round(float(d["conf"]))))
        except (KeyError, ValueError):
            continue
        palabras.append({"texto": texto, "caja_px": (x, y, x + w, y + h), "confianza": confianza,
                         "linea": (d.get("page_num"), d.get("block_num"), d.get("par_num"), d.get("line_num"))})
    return palabras


def buscar_tesseract():
    candidatos = [os.environ.get("TESSERACT_CMD"), shutil.which("tesseract")]
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"),
                 os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")):
        if base:
            candidatos.append(os.path.join(base, "Tesseract-OCR", "tesseract.exe"))
    return next((c for c in candidatos if c and Path(c).is_file()), None)


_cache = {}


def motor(preferencia="auto"):
    """'ninguno' -> MotorNulo. 'auto' -> Tesseract si está instalado y funciona; si no, MotorNulo
    con el motivo. Se guarda en memoria para no consultar a Tesseract en cada página."""
    if preferencia == "ninguno":
        return MotorNulo()
    ruta = buscar_tesseract()
    if not ruta:
        nulo = MotorNulo()
        nulo.motivo = ("Tesseract no está instalado: las páginas escaneadas quedan para cargar a mano. "
                       "Se puede instalar con: winget install UB-Mannheim.TesseractOCR")
        return nulo
    if ruta not in _cache:
        _cache[ruta] = MotorTesseract([ruta])
    m = _cache[ruta]
    if not m.disponible:
        nulo = MotorNulo()
        nulo.motivo = m.motivo
        return nulo
    return m
