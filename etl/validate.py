"""
Validación de calidad de datos.

Las reglas se declaran como DATOS (una lista), no como una cadena de "if".
Así agregar una regla nueva es agregar un elemento a la lista, y cada
registro rechazado queda con TODOS los motivos por los que falló.

Los registros inválidos no se botan: van a una tabla de CUARENTENA para
que alguien los revise y, si se corrigen en el origen, entren en la
siguiente ejecución.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

import pandas as pd

logger = logging.getLogger(__name__)

SEPARADOR_MOTIVOS = " | "


@dataclass(frozen=True)
class Regla:
    """Una regla de calidad: un motivo legible y una función que marca filas inválidas."""

    motivo: str
    es_invalida: Callable[[pd.DataFrame], pd.Series]


@dataclass
class ResultadoValidacion:
    validos: pd.DataFrame
    rechazados: pd.DataFrame  # mismas columnas + "motivo"

    def resumen_motivos(self) -> dict[str, int]:
        """Cuántas filas falló cada regla (una fila puede fallar varias)."""
        if self.rechazados.empty:
            return {}
        return (
            self.rechazados["motivo"].str.split(SEPARADOR_MOTIVOS, regex=False).explode()
            .value_counts().to_dict()
        )


def reglas_de_ventas(codigos_productos: set[str]) -> list[Regla]:
    """Reglas que debe cumplir cada línea de venta para entrar al warehouse."""
    return [
        Regla("Fecha inválida o vacía",
              lambda df: df["fecha"].isna()),
        Regla("Identificador de transacción o línea vacío",
              lambda df: df["id_transaccion"].isna() | df["linea"].isna()),
        Regla("Cantidad vacía, cero o negativa",
              lambda df: df["cantidad"].isna() | (df["cantidad"] <= 0)),
        Regla("Cantidad no entera",
              lambda df: df["cantidad"].notna() & (df["cantidad"] % 1 != 0)),
        Regla("Precio unitario vacío, cero o negativo",
              lambda df: df["precio_unitario_original"].isna()
              | (df["precio_unitario_original"] <= 0)),
        Regla("Producto no existe en el catálogo del ERP",
              lambda df: ~df["codigo_producto"].isin(codigos_productos)),
        Regla("Sin tasa de cambio para convertir a COP",
              lambda df: df["precio_unitario_original"].notna()
              & df["precio_unitario_cop"].isna()),
        Regla("Línea de venta repetida con datos distintos",
              lambda df: df.duplicated(["origen", "id_transaccion", "linea"], keep="first")),
    ]


def aplicar_reglas(df: pd.DataFrame, reglas: list[Regla]) -> ResultadoValidacion:
    """Evalúa todas las reglas y separa filas válidas de rechazadas."""
    # Una columna booleana por regla: True = la fila incumple esa regla.
    # Si una regla no se puede evaluar (nulo), se asume incumplida.
    marcas = pd.DataFrame(
        {regla.motivo: regla.es_invalida(df).fillna(True).astype(bool) for regla in reglas},
        index=df.index,
    )
    rechazada = marcas.any(axis=1)

    motivos = pd.Series(
        [SEPARADOR_MOTIVOS.join(marcas.columns[fila]) for fila in marcas[rechazada].to_numpy()],
        index=marcas.index[rechazada], dtype="string",
    )
    rechazados = df[rechazada].assign(motivo=motivos)
    validos = df[~rechazada]

    resultado = ResultadoValidacion(validos.reset_index(drop=True),
                                    rechazados.reset_index(drop=True))
    logger.info("Validación: %d válidas, %d rechazadas", len(validos), len(rechazados))
    for motivo, cantidad in resultado.resumen_motivos().items():
        logger.warning("  Rechazo: %-45s %d", motivo, cantidad)
    return resultado


def validar_ventas(ventas: pd.DataFrame, codigos_productos: set[str]) -> ResultadoValidacion:
    return aplicar_reglas(ventas, reglas_de_ventas(codigos_productos))
