"""Pruebas de las reglas de calidad."""

import pandas as pd

from etl.validate import validar_ventas


def _venta(**cambios):
    base = {
        "origen": "POS", "id_transaccion": "POS-1", "linea": 1,
        "fecha": pd.Timestamp("2026-11-01"), "codigo_producto": "P-001",
        "cantidad": 1.0, "precio_unitario_original": 1000.0, "precio_unitario_cop": 1000.0,
    }
    return {**base, **cambios}


def test_venta_correcta_pasa():
    resultado = validar_ventas(pd.DataFrame([_venta()]), {"P-001"})
    assert len(resultado.validos) == 1
    assert resultado.rechazados.empty


def test_venta_con_varios_errores_registra_todos_los_motivos():
    mala = _venta(fecha=pd.NaT, cantidad=-2.0, codigo_producto="P-999")
    resultado = validar_ventas(pd.DataFrame([mala]), {"P-001"})

    motivo = resultado.rechazados.loc[0, "motivo"]
    assert "Fecha inválida" in motivo
    assert "Cantidad vacía, cero o negativa" in motivo
    assert "Producto no existe" in motivo


def test_rechaza_usd_sin_tasa_de_cambio():
    resultado = validar_ventas(pd.DataFrame([_venta(precio_unitario_cop=float("nan"))]), {"P-001"})
    assert "Sin tasa de cambio" in resultado.rechazados.loc[0, "motivo"]


def test_rechaza_linea_repetida_con_datos_distintos():
    ventas = pd.DataFrame([_venta(cantidad=1.0), _venta(cantidad=5.0)])
    resultado = validar_ventas(ventas, {"P-001"})
    assert len(resultado.validos) == 1
    assert len(resultado.rechazados) == 1


def test_resumen_de_motivos_cuenta_por_regla():
    ventas = pd.DataFrame([_venta(id_transaccion="A", cantidad=0.0),
                           _venta(id_transaccion="B", cantidad=0.0)])
    resumen = validar_ventas(ventas, {"P-001"}).resumen_motivos()
    assert resumen == {"Cantidad vacía, cero o negativa": 2}
