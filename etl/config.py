"""
Configuración de la ETL.

Centralizar rutas y parámetros aquí evita "números mágicos" regados por el
código y permite cambiar el comportamiento sin tocar la lógica.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

RAIZ_PROYECTO = Path(__file__).resolve().parent.parent

ZONA_HORARIA_NEGOCIO = "America/Bogota"
MONEDA_BASE = "COP"

# Clave sustituta reservada para ventas sin cliente identificado
CLIENTE_NO_IDENTIFICADO = -1


@dataclass(frozen=True)
class Config:
    """Parámetros de una ejecución de la ETL."""

    carpeta_origen: Path = RAIZ_PROYECTO / "data" / "raw"
    ruta_warehouse: Path = RAIZ_PROYECTO / "data" / "warehouse" / "ventas.db"
    ruta_esquema_sql: Path = RAIZ_PROYECTO / "etl" / "sql" / "esquema.sql"

    archivos: dict[str, str] = field(default_factory=lambda: {
        "ventas_tiendas": "ventas_tiendas.csv",
        "pedidos_online": "pedidos_online.json",
        "clientes": "clientes_crm.csv",
        "productos": "productos_erp.csv",
        "tasas_cambio": "tasas_cambio.csv",
    })

    def ruta(self, nombre_fuente: str) -> Path:
        """Ruta completa del archivo de una fuente, p. ej. ``config.ruta("clientes")``."""
        return self.carpeta_origen / self.archivos[nombre_fuente]
