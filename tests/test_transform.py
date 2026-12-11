"""Pruebas unitarias de las transformaciones: cada regla de limpieza, por separado."""

import pandas as pd
import pytest

from etl import transform


@pytest.mark.parametrize("entrada, esperado", [
    ("Bogotá", "Bogotá"),
    (" BOGOTA ", "Bogotá"),
    ("Bogotá D.C.", "Bogotá"),
    ("medellin", "Medellín"),
    ("Santiago de Cali", "Cali"),
    ("B/quilla", "Barranquilla"),
    ("B/manga", "Bucaramanga"),
])
def test_normalizar_ciudad_unifica_variantes(entrada, esperado):
    assert transform.normalizar_ciudad(pd.Series([entrada])).iloc[0] == esperado


def test_normalizar_ciudad_conserva_ciudad_desconocida_limpia():
    assert transform.normalizar_ciudad(pd.Series(["  pasto "])).iloc[0] == "Pasto"


@pytest.mark.parametrize("entrada, esperado", [
    ("189900", 189_900),
    ("$189.900", 189_900),
    ("$ 1.349.900", 1_349_900),
    ("1.234,50", 1_234.5),
])
def test_parsear_monto_cop(entrada, esperado):
    assert transform.parsear_monto_cop(pd.Series([entrada])).iloc[0] == esperado


@pytest.mark.parametrize("entrada", ["", "abc"])
def test_parsear_monto_cop_invalido_queda_nulo(entrada):
    assert pd.isna(transform.parsear_monto_cop(pd.Series([entrada])).iloc[0])


def test_parsear_fecha_acepta_dos_formatos_sin_confundir_dia_y_mes():
    fechas = transform.parsear_fecha(pd.Series(["08/11/2026", "2026-11-08"]))
    assert (fechas == pd.Timestamp("2026-11-08")).all()  # 8 de noviembre, no 11 de agosto


def test_parsear_fecha_imposible_queda_nula():
    assert pd.isna(transform.parsear_fecha(pd.Series(["31/11/2026"])).iloc[0])


def test_normalizar_email():
    resultado = transform.normalizar_email(pd.Series(["  Ana.Gomez@Gmail.COM ", ""]))
    assert resultado.iloc[0] == "ana.gomez@gmail.com"
    assert pd.isna(resultado.iloc[1])


def test_transformar_clientes_conserva_version_mas_reciente():
    crudo = pd.DataFrame({
        "documento": ["123", "123"],
        "nombre_completo": ["Ana Gómez", "Ana Gómez"],
        "email": ["ana@x.com", "ana@x.com"],
        "ciudad": ["medellin", "cali"],
        "fecha_actualizacion": ["2025-01-01", "2026-10-01"],
    })
    clientes = transform.transformar_clientes(crudo)
    assert len(clientes) == 1
    assert clientes.loc[0, "ciudad"] == "Cali"


def _pedido(pedido_id, creado_en, estado="pagado", moneda="COP", n_items=1):
    return {
        "pedido_id": pedido_id, "creado_en": creado_en, "estado": estado, "moneda": moneda,
        "cliente": {"email": "X@Y.COM", "ciudad_envio": "bogota"},
        "items": [{"sku": "p-001", "cantidad": 1, "precio_unitario": 100} for _ in range(n_items)],
    }


def test_pedidos_online_convierte_utc_a_hora_colombia_y_cambia_el_dia():
    ventas = transform.transformar_pedidos_online([_pedido("WEB-1", "2026-11-03T02:00:00Z")])
    assert ventas.loc[0, "fecha"] == pd.Timestamp("2026-11-02")
    assert ventas.loc[0, "hora"] == "21:00"


def test_pedidos_online_aplana_items_y_numera_lineas():
    ventas = transform.transformar_pedidos_online([_pedido("WEB-1", "2026-11-03T15:00:00Z", n_items=3)])
    assert list(ventas["linea"]) == [1, 2, 3]
    assert (ventas["codigo_producto"] == "P-001").all()
    assert (ventas["email_cliente"] == "x@y.com").all()


def test_pedidos_online_excluye_cancelados():
    ventas = transform.transformar_pedidos_online([
        _pedido("WEB-1", "2026-11-03T15:00:00Z"),
        _pedido("WEB-2", "2026-11-03T15:00:00Z", estado="cancelado"),
    ])
    assert set(ventas["id_transaccion"]) == {"WEB-1"}


def test_convertir_a_cop():
    ventas = pd.DataFrame({
        "fecha": pd.to_datetime(["2026-11-01", "2026-11-01", "2026-11-02"]),
        "moneda_original": ["COP", "USD", "USD"],
        "precio_unitario_original": [10_000.0, 10.0, 10.0],
    })
    tasas = pd.DataFrame({"fecha": pd.to_datetime(["2026-11-01"]), "trm_usd": [4_000.0]})

    resultado = transform.convertir_a_cop(ventas, tasas)

    assert resultado.loc[0, "precio_unitario_cop"] == 10_000   # COP no cambia
    assert resultado.loc[1, "precio_unitario_cop"] == 40_000   # 10 USD * 4000
    assert pd.isna(resultado.loc[2, "precio_unitario_cop"])  # sin TRM ese día


def test_dim_fecha_incluye_dias_sin_ventas():
    dim = transform.construir_dim_fecha(pd.Series(pd.to_datetime(["2026-11-01", "2026-11-05"])))
    assert len(dim) == 5
    assert dim.loc[0, "fecha_key"] == 20261101
    assert dim.loc[0, "nombre_dia"] == "Domingo"
    assert dim.loc[0, "es_fin_de_semana"] == 1
