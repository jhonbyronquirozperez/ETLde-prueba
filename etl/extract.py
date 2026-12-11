"""
E de ETL: EXTRACCIÓN.

Principio clave: en la extracción NO se interpreta ni se corrige nada.
Se leen los datos tal como vienen (todo como texto) para que la
transformación decida, de forma explícita y probada, cómo limpiarlos.
Si pandas "adivinara" tipos aquí, podría convertir "$189.900" en NaN o
"08/11/2026" en el 11 de agosto sin que nadie se entere.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from etl.config import Config

logger = logging.getLogger(__name__)


@dataclass
class DatosCrudos:
    """Todo lo extraído de los sistemas de origen, sin modificar."""

    ventas_tiendas: pd.DataFrame
    pedidos_online: list[dict]
    clientes: pd.DataFrame
    productos: pd.DataFrame
    tasas_cambio: pd.DataFrame


def _verificar_archivo(ruta: Path) -> None:
    if not ruta.exists():
        raise FileNotFoundError(
            f"No se encontró la fuente '{ruta}'. "
            "¿Ejecutaste antes 'python scripts/generar_datos_fuente.py'?"
        )


def leer_csv_como_texto(ruta: Path, separador: str = ",") -> pd.DataFrame:
    """Lee un CSV dejando TODAS las columnas como texto y sin convertir vacíos a NaN."""
    _verificar_archivo(ruta)
    df = pd.read_csv(ruta, sep=separador, dtype=str, keep_default_na=False, encoding="utf-8")
    logger.info("Extraídas %d filas de %s", len(df), ruta.name)
    return df


def leer_pedidos_api(ruta: Path) -> list[dict]:
    """
    Lee la respuesta de la API de la tienda online.

    En un sistema real aquí se haría una petición HTTP (con ``requests``),
    se recorrerían todas las páginas y se manejarían reintentos. Para el
    ejercicio, la respuesta de la API está guardada en un archivo JSON.
    """
    _verificar_archivo(ruta)
    with open(ruta, encoding="utf-8") as f:
        respuesta = json.load(f)

    pedidos = respuesta.get("pedidos")
    if pedidos is None:
        raise ValueError(f"La respuesta de la API en {ruta.name} no tiene la clave 'pedidos'")

    logger.info("Extraídos %d pedidos de %s", len(pedidos), ruta.name)
    return pedidos


def extraer(config: Config) -> DatosCrudos:
    """Extrae todas las fuentes definidas en la configuración."""
    return DatosCrudos(
        ventas_tiendas=leer_csv_como_texto(config.ruta("ventas_tiendas")),
        pedidos_online=leer_pedidos_api(config.ruta("pedidos_online")),
        clientes=leer_csv_como_texto(config.ruta("clientes")),
        productos=leer_csv_como_texto(config.ruta("productos"), separador=";"),
        tasas_cambio=leer_csv_como_texto(config.ruta("tasas_cambio")),
    )
