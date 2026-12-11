"""Pruebas de punta a punta: la ETL completa contra una base de datos temporal."""

import sqlite3

import pytest

from etl.config import Config
from etl.pipeline import ejecutar_pipeline


@pytest.fixture(scope="session", autouse=True)
def datos_fuente():
    """Genera los datos fuente si todavía no existen."""
    config = Config()
    if not config.ruta("ventas_tiendas").exists():
        from scripts.generar_datos_fuente import main as generar
        generar()


@pytest.fixture
def config_temporal(tmp_path):
    return Config(ruta_warehouse=tmp_path / "warehouse.db")


def _consultar(config, sql):
    with sqlite3.connect(config.ruta_warehouse) as conexion:
        return conexion.execute(sql).fetchall()


def test_la_etl_carga_y_los_numeros_cuadran(config_temporal):
    resumen = ejecutar_pipeline(config_temporal)

    assert resumen.lineas_cargadas > 0
    assert resumen.lineas_rechazadas > 0  # los datos traen errores a propósito
    assert (resumen.lineas_excluidas + resumen.lineas_rechazadas + resumen.lineas_cargadas
            == resumen.lineas_extraidas)
    [(filas_hechos,)] = _consultar(config_temporal, "SELECT COUNT(*) FROM fact_ventas")
    assert filas_hechos == resumen.lineas_cargadas


def test_la_etl_es_idempotente(config_temporal):
    """Ejecutar dos veces NO debe duplicar las ventas."""
    ejecutar_pipeline(config_temporal)
    ejecutar_pipeline(config_temporal)

    [(filas_hechos,)] = _consultar(config_temporal, "SELECT COUNT(*) FROM fact_ventas")
    [(distintas,)] = _consultar(
        config_temporal,
        "SELECT COUNT(*) FROM (SELECT DISTINCT origen, id_transaccion, linea FROM fact_ventas)",
    )
    assert filas_hechos == distintas
    assert _consultar(config_temporal, "SELECT estado FROM etl_ejecuciones") == [
        ("EXITOSA",), ("EXITOSA",)
    ]


def test_no_hay_ventas_huerfanas(config_temporal):
    """Integridad referencial: toda venta apunta a dimensiones existentes."""
    ejecutar_pipeline(config_temporal)
    [(huerfanas,)] = _consultar(config_temporal, """
        SELECT COUNT(*) FROM fact_ventas f
        LEFT JOIN dim_producto p ON p.producto_key = f.producto_key
        LEFT JOIN dim_cliente  c ON c.cliente_key  = f.cliente_key
        LEFT JOIN dim_fecha    d ON d.fecha_key    = f.fecha_key
        WHERE p.producto_key IS NULL OR c.cliente_key IS NULL OR d.fecha_key IS NULL
    """)
    assert huerfanas == 0


def test_si_falta_una_fuente_la_ejecucion_queda_fallida(tmp_path):
    config = Config(carpeta_origen=tmp_path / "vacia", ruta_warehouse=tmp_path / "w.db")
    with pytest.raises(FileNotFoundError):
        ejecutar_pipeline(config)
    assert _consultar(config, "SELECT estado FROM etl_ejecuciones") == [("FALLIDA",)]
    assert _consultar(config, "SELECT COUNT(*) FROM fact_ventas") == [(0,)]
