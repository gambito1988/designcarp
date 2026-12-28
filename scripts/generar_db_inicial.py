"""Genera una base SQLite inicial para el instalador con las recetas de la biblioteca SIN precios.

Uso:  python scripts/generar_db_inicial.py [ruta_salida]
Por defecto genera build/seed/designcarp.db. Nunca toca la base real del taller.
"""
import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SALIDA = Path(sys.argv[1]) if len(sys.argv) > 1 else RAIZ / "build" / "seed" / "designcarp.db"


def main():
    carpeta_tmp = Path(tempfile.mkdtemp(prefix="designcarp-seed-"))
    try:
        os.environ["DESIGNCARP_DATOS"] = str(carpeta_tmp)
        sys.path.insert(0, str(RAIZ))

        import biblioteca
        import db
        from flask import Flask

        db.RUTA = carpeta_tmp / "designcarp.db"
        db.iniciar()

        app = Flask(__name__)

        @app.teardown_appcontext
        def _cerrar(_):
            from flask import g
            if "db" in g:
                g.db.close()

        with app.app_context():
            nuevas = biblioteca.cargar()
            db.db().commit()

        # Verificar que no haya ningún precio, cliente ni dato privado en la base del instalador.
        con = sqlite3.connect(db.RUTA)
        try:
            con_precio = con.execute("SELECT COUNT(*) FROM materiales WHERE precio != 0").fetchone()[0]
            if con_precio:
                raise RuntimeError(f"Error: {con_precio} materiales tienen precio distinto de 0.")
            recetas = con.execute("SELECT COUNT(*) FROM recetas").fetchone()[0]
            lineas = con.execute("SELECT COUNT(*) FROM receta_lineas").fetchone()[0]
            materiales = con.execute("SELECT COUNT(*) FROM materiales").fetchone()[0]
            clientes = con.execute("SELECT COUNT(*) FROM clientes").fetchone()[0]
            presupuestos = con.execute("SELECT COUNT(*) FROM presupuestos").fetchone()[0]
            version = con.execute("PRAGMA user_version").fetchone()[0]
            integridad = con.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            con.close()

        if integridad != "ok" or clientes or presupuestos:
            raise RuntimeError("La base inicial no pasó los controles de limpieza o integridad.")

        SALIDA.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(db.RUTA, SALIDA)
        print(f"Base inicial generada: {SALIDA}")
        print(f"Esquema: v{version} | Recetas: {recetas} (+{nuevas}) | Líneas: {lineas} | Materiales (precio=0): {materiales}")
        print(f"Clientes: {clientes} | Presupuestos: {presupuestos} | integrity_check: {integridad}")
    finally:
        shutil.rmtree(carpeta_tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
