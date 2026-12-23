"""Migraciones numeradas: base vacía, base de la primera versión con datos, base actual sin
número de versión, idempotencia, copia previa, transacción ante fallas y bases más nuevas."""
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

import db
import migraciones
from migraciones import m001_base

FIXTURES = Path(__file__).parent.parent / "fixtures"


def conectar(ruta):
    return sqlite3.connect(ruta)


def version(ruta):
    with conectar(ruta) as con:
        return con.execute("PRAGMA user_version").fetchone()[0]


def columnas(ruta):
    """{tabla: {columna, ...}} sin las tablas internas de SQLite."""
    with conectar(ruta) as con:
        tablas = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        return {t: {r[1] for r in con.execute(f"PRAGMA table_info({t})")} for t in tablas}


def volcado(ruta, tablas):
    with conectar(ruta) as con:
        return {t: con.execute(f"SELECT * FROM {t} ORDER BY id").fetchall() for t in tablas}


def base_legada(ruta):
    """Base creada con el schema.sql del primer commit (b7d2887), con datos de un taller."""
    with conectar(ruta) as con:
        con.executescript((FIXTURES / "schema_inicial_b7d2887.sql").read_text(encoding="utf-8"))
        con.executescript("""
            INSERT INTO config VALUES('margen', '3000');
            INSERT INTO clientes VALUES(1, 'Cliente de prueba', '011 5555-0000', 'Calle 123');
            INSERT INTO materiales VALUES(1, 'Melamina 18 mm', 'placa', 7000000, '2026-12-01');
            INSERT INTO presupuestos VALUES(1, 1, '2026-12-01', 'Placard', 'aprobado', 7, '', '',
                                            500, 800000, 375000, 3000, 0);
            INSERT INTO items VALUES(1, 1, 'material', 'Melamina 18 mm', 'placa', 3000, 7000000);
            INSERT INTO recetas VALUES(1, 'Placard', 1000, 2350, 600, 180, 50, 30, 2, 3, 0, 10000);
            INSERT INTO receta_lineas VALUES(1, 1, 'pieza', 'Lateral', 1, '2', 'H', 'P', NULL, 0, 0);
            INSERT INTO muebles VALUES(1, 1, 'Placard', 1, 1, '{"piezas": []}');
            INSERT INTO planos VALUES(1, 'plano.pdf', 'abc.pdf', 1, '2026-12-01');
        """)


HISTORICAS = ("clientes", "materiales", "presupuestos", "items", "recetas", "receta_lineas", "muebles", "planos")


def test_base_vacia_queda_en_la_ultima_version_sin_copia(tmp_path):
    ruta = tmp_path / "nueva.db"
    r = db.migrar(ruta)
    assert r == {"antes": 0, "despues": migraciones.ultima(), "copia": None}
    assert version(ruta) == migraciones.ultima()
    cols = columnas(ruta)
    for tabla, nuevas in m001_base.COLUMNAS.items():
        assert set(nuevas) <= cols[tabla], tabla
    for tabla in ("proyectos", "documentos", "paginas", "observaciones", "muebles_instancias", "migraciones_aplicadas"):
        assert tabla in cols
    assert not (tmp_path / "copias").exists()  # no había nada que respaldar


def test_repetir_la_migracion_no_hace_nada(tmp_path):
    ruta = tmp_path / "d.db"
    db.migrar(ruta)
    assert db.migrar(ruta) == {"antes": migraciones.ultima(), "despues": migraciones.ultima(), "copia": None}
    with conectar(ruta) as con:
        assert con.execute("SELECT COUNT(*) FROM migraciones_aplicadas").fetchone()[0] == migraciones.ultima()


def test_base_de_la_primera_version_conserva_sus_datos_y_deja_copia_previa(tmp_path):
    ruta = tmp_path / "designcarp.db"
    base_legada(ruta)
    antes = volcado(ruta, HISTORICAS)
    columnas_antes = columnas(ruta)

    r = db.migrar(ruta)

    assert r["antes"] == 0 and r["despues"] == migraciones.ultima()
    # la copia es de ANTES de migrar: mismo esquema y datos que la base original
    assert r["copia"].parent == tmp_path / "copias" and r["copia"].name.endswith("-antes-v0.db")
    assert version(r["copia"]) == 0
    assert columnas(r["copia"]) == columnas_antes
    assert volcado(r["copia"], HISTORICAS) == antes
    # la base migrada conserva cada fila (las columnas nuevas se agregan al final con su default)
    despues = volcado(ruta, HISTORICAS)
    for tabla in HISTORICAS:
        assert [fila[:len(antes[tabla][0])] for fila in despues[tabla]] == antes[tabla], tabla
    with conectar(ruta) as con:
        assert con.execute("SELECT espesor, largo, ancho, veta, origen FROM materiales").fetchone() == (0, 0, 0, 0, "")
        assert con.execute("SELECT iva, modo, desperdicio FROM presupuestos").fetchone() == (0, "venta", 1500)
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
        assert con.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        registro = con.execute("SELECT numero, copia FROM migraciones_aplicadas ORDER BY numero").fetchall()
        assert registro == [(m.NUMERO, r["copia"].name) for m in migraciones.MIGRACIONES]


def test_base_legada_y_base_nueva_terminan_con_el_mismo_esquema(tmp_path):
    legada, nueva = tmp_path / "legada.db", tmp_path / "nueva.db"
    base_legada(legada)
    db.migrar(legada)
    db.migrar(nueva)
    assert columnas(legada) == columnas(nueva)


def test_base_actual_sin_numero_de_version(tmp_path):
    """Como la dejaba db.iniciar() hasta 098dfdb: schema.sql + ALTER de columnas, user_version 0."""
    ruta = tmp_path / "actual.db"
    with conectar(ruta) as con:
        con.executescript((db.RECURSOS / "schema.sql").read_text(encoding="utf-8"))
        for tabla, nuevas in m001_base.COLUMNAS.items():
            for nombre, tipo in nuevas.items():
                con.execute(f"ALTER TABLE {tabla} ADD COLUMN {nombre} {tipo}")
        con.execute("INSERT INTO proyectos(nombre, creado) VALUES('Obra', '2026-12-09')")
    r = db.migrar(ruta)
    assert r["despues"] == migraciones.ultima() and r["copia"] is not None
    nueva = tmp_path / "nueva.db"
    db.migrar(nueva)
    assert columnas(ruta) == columnas(nueva)
    with conectar(ruta) as con:
        assert con.execute("SELECT nombre FROM proyectos").fetchall() == [("Obra",)]


def test_una_migracion_que_falla_no_deja_nada_a_medias(tmp_path):
    ruta = tmp_path / "f.db"
    db.migrar(ruta)
    n = migraciones.ultima()
    falsa = SimpleNamespace(__name__="m_falsa", NUMERO=n + 1, DESCRIPCION="falla a propósito",
                            sentencias=lambda con: ["CREATE TABLE tabla_nueva(x INTEGER)",
                                                    "INSERT INTO tabla_que_no_existe VALUES(1)"])
    with pytest.raises(RuntimeError, match=f"Falló la migración {n + 1}"):
        db.migrar(ruta, [*migraciones.MIGRACIONES, falsa])
    assert version(ruta) == n
    cols = columnas(ruta)
    assert "tabla_nueva" not in cols
    with conectar(ruta) as con:
        assert con.execute("SELECT MAX(numero) FROM migraciones_aplicadas").fetchone() == (n,)
    assert len(list((tmp_path / "copias").glob(f"*-antes-v{n}.db"))) == 1  # la copia previa sí quedó


def test_base_de_una_version_mas_nueva_no_se_toca(tmp_path):
    ruta = tmp_path / "futura.db"
    with conectar(ruta) as con:
        con.execute("PRAGMA user_version = 99")
    with pytest.raises(RuntimeError, match="versión más nueva"):
        db.migrar(ruta)
    assert version(ruta) == 99 and not (tmp_path / "copias").exists()


def test_numeracion_de_migraciones_consecutiva():
    migraciones.verificar()
    salteada = SimpleNamespace(__name__="m003_salteada", NUMERO=3)
    with pytest.raises(RuntimeError, match="debería ser 2"):
        migraciones.verificar([m001_base, salteada])


def test_iniciar_migra_completa_config_y_guarda_copia_diaria(tmp_path, monkeypatch):
    ruta = tmp_path / "designcarp.db"
    base_legada(ruta)
    monkeypatch.setattr(db, "RUTA", ruta)
    db.iniciar()
    assert version(ruta) == migraciones.ultima()
    with conectar(ruta) as con:
        config = dict(con.execute("SELECT clave, valor FROM config"))
    assert config["margen"] == "3000"  # el valor que ya tenía el taller no se pisa
    assert set(db.CONFIG_INICIAL) <= set(config)
    copias = sorted(p.name for p in (tmp_path / "copias").iterdir())
    assert any(n.endswith("-antes-v0.db") for n in copias)
    assert any(len(n) == len("designcarp-2026-12-23.db") for n in copias)
    db.iniciar()  # segunda apertura: ninguna copia previa nueva
    assert len([n for n in (tmp_path / "copias").iterdir() if "-antes-" in n.name]) == 1


def test_migracion_por_etapas_igual_que_de_una_vez(tmp_path):
    """Una base que quedó en una versión intermedia (por ejemplo, abierta con la Fase 0.5) llega al
    mismo esquema que una migrada de una sola vez, conserva sus datos y deja su copia previa."""
    por_etapas, directa = tmp_path / "etapas" / "d.db", tmp_path / "directa" / "d.db"
    for ruta in (por_etapas, directa):
        ruta.parent.mkdir()
        base_legada(ruta)
    antes = volcado(por_etapas, HISTORICAS)
    for n in range(1, migraciones.ultima() + 1):
        r = db.migrar(por_etapas, migraciones.MIGRACIONES[:n])
        assert (r["antes"], r["despues"]) == (n - 1, n) and r["copia"].name.endswith(f"-antes-v{n - 1}.db")
    db.migrar(directa)
    assert columnas(por_etapas) == columnas(directa)
    despues = volcado(por_etapas, HISTORICAS)
    for tabla in HISTORICAS:
        assert [f[:len(antes[tabla][0])] for f in despues[tabla]] == antes[tabla], tabla
