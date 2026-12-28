"""Prueba la migración sobre una COPIA de una base real, sin tocar el original.

Uso:  python scripts/verificar_migracion.py [ruta\\designcarp.db]

Copia la base a una carpeta temporal, la migra y compara tabla por tabla: cantidad de filas y
contenido de las columnas que ya existían. Sale con código 0 si no se perdió nada.
"""
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import db  # noqa: E402


def leer(ruta):
    con = sqlite3.connect(f"file:{ruta}?mode=ro", uri=True)
    try:
        tablas = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        datos = {}
        for t in tablas:
            cols = [r[1] for r in con.execute(f"PRAGMA table_info({t})")]
            datos[t] = (cols, con.execute(f"SELECT {', '.join(cols)} FROM {t} ORDER BY rowid").fetchall())
        return datos, con.execute("PRAGMA user_version").fetchone()[0]
    finally:
        con.close()


def main():
    original = Path(sys.argv[1] if len(sys.argv) > 1 else db.BASE / "designcarp.db").resolve()
    if not original.is_file():
        sys.exit(f"No existe {original}")
    carpeta = Path(tempfile.mkdtemp(prefix="verificar-migracion-"))
    copia = carpeta / "designcarp.db"
    fuente = sqlite3.connect(f"file:{original}?mode=ro", uri=True)
    destino = sqlite3.connect(copia)
    fuente.backup(destino)  # copia consistente aunque la app esté abierta
    fuente.close()
    destino.close()

    antes, version_antes = leer(copia)
    r = db.migrar(copia)
    despues, version_despues = leer(copia)

    problemas = []
    print(f"Original: {original}\nCopia migrada: {copia}\nEsquema: {version_antes} -> {version_despues}")
    print(f"Copia previa a la migración: {r['copia']}\n")
    print(f"{'tabla':28} {'antes':>7} {'después':>8}")
    for tabla in sorted(set(antes) | set(despues)):
        cols_a, filas_a = antes.get(tabla, ([], []))
        cols_d, filas_d = despues.get(tabla, ([], []))
        marca = ""
        if tabla not in despues:
            problemas.append(f"{tabla}: la tabla desapareció")
            marca = "  <- FALTA"
        elif tabla in antes:
            faltan = [c for c in cols_a if c not in cols_d]
            if faltan:
                problemas.append(f"{tabla}: faltan columnas {faltan}")
            indices = [cols_d.index(c) for c in cols_a if c in cols_d]
            proyectadas = [tuple(f[i] for i in indices) for f in filas_d]
            if tabla == "migraciones_aplicadas" and version_despues > version_antes:
                if proyectadas[:len(filas_a)] != filas_a or len(proyectadas) < len(filas_a):
                    problemas.append(f"{tabla}: cambiaron los datos")
                    marca = "  <- DISTINTO"
                else:
                    marca = f"  (+{len(proyectadas) - len(filas_a)} nuevas)"
            elif len(filas_a) != len(filas_d) or proyectadas != filas_a:
                problemas.append(f"{tabla}: cambiaron los datos")
                marca = "  <- DISTINTO"
        else:
            marca = "  (nueva)"
        print(f"{tabla:28} {len(filas_a):>7} {len(filas_d):>8}{marca}")
    con = sqlite3.connect(copia)
    integridad = con.execute("PRAGMA integrity_check").fetchone()[0]
    claves = con.execute("PRAGMA foreign_key_check").fetchall()
    con.close()
    print(f"\nintegrity_check: {integridad}   foreign_key_check: {len(claves)} problemas")
    if integridad != "ok" or claves:
        problemas.append("la base migrada no pasa los controles de integridad")
    shutil.rmtree(carpeta / "copias", ignore_errors=True)
    if problemas:
        print("\nPROBLEMAS:\n- " + "\n- ".join(problemas))
        sys.exit(1)
    print("\nSin pérdida de datos.")


if __name__ == "__main__":
    main()
