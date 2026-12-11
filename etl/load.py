"""
L de ETL: CARGA.

Decisiones importantes de esta etapa:

* UPSERT (INSERT ... ON CONFLICT DO UPDATE): si la fila ya existe por su
  clave natural se actualiza, si no se inserta. Esto hace la carga
  IDEMPOTENTE: ejecutar la ETL dos veces no duplica datos.

* Orden: primero dimensiones, después hechos. Una venta necesita que su
  producto, cliente y fecha ya existan para poder apuntar a ellos.

* Claves sustitutas: el warehouse usa sus propios IDs (producto_key,
  cliente_key) en lugar de los códigos de cada sistema. Por eso, antes de
  cargar los hechos, se "traducen" los códigos naturales a esas claves.

* Transacción: toda la carga se hace dentro de una transacción (ver
  pipeline.py). Si algo falla a la mitad, no queda nada cargado a medias.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from etl.config import CLIENTE_NO_IDENTIFICADO

logger = logging.getLogger(__name__)

COLUMNAS_HECHOS = [
    "origen", "id_transaccion", "linea", "fecha_key", "cliente_key", "producto_key",
    "canal", "ciudad", "hora", "cantidad", "moneda_original", "precio_unitario_original",
    "trm_aplicada", "precio_unitario_cop", "monto_cop", "costo_cop", "margen_cop",
    "ejecucion_id",
]


# ---------------------------------------------------------------------------
# Conexión, esquema y auditoría
# ---------------------------------------------------------------------------

def conectar(ruta_db: Path) -> sqlite3.Connection:
    ruta_db.parent.mkdir(parents=True, exist_ok=True)
    conexion = sqlite3.connect(ruta_db)
    conexion.execute("PRAGMA foreign_keys = ON")
    return conexion


def crear_esquema(conexion: sqlite3.Connection, ruta_sql: Path) -> None:
    conexion.executescript(ruta_sql.read_text(encoding="utf-8"))


def _ahora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def iniciar_ejecucion(conexion: sqlite3.Connection) -> int:
    """Registra el inicio de la ejecución y devuelve su ID."""
    with conexion:
        cursor = conexion.execute(
            "INSERT INTO etl_ejecuciones (inicio, estado) VALUES (?, 'EN_CURSO')", (_ahora(),)
        )
    return int(cursor.lastrowid)


def finalizar_ejecucion(conexion: sqlite3.Connection, ejecucion_id: int, estado: str,
                        metricas: dict[str, int] | None = None, mensaje: str | None = None) -> None:
    metricas = metricas or {}
    with conexion:
        conexion.execute(
            """
            UPDATE etl_ejecuciones
               SET fin = ?, estado = ?, lineas_extraidas = ?, lineas_excluidas = ?,
                   lineas_rechazadas = ?, lineas_cargadas = ?, mensaje = ?
             WHERE ejecucion_id = ?
            """,
            (_ahora(), estado, metricas.get("extraidas"), metricas.get("excluidas"),
             metricas.get("rechazadas"), metricas.get("cargadas"), mensaje, ejecucion_id),
        )


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

def _a_python(valor: Any) -> Any:
    """sqlite3 no entiende tipos de numpy/pandas: se convierten a tipos de Python."""
    if valor is None or (not isinstance(valor, (list, dict, str)) and pd.isna(valor)):
        return None
    if isinstance(valor, pd.Timestamp):
        return valor.strftime("%Y-%m-%d")
    if hasattr(valor, "item"):  # numpy.int64, numpy.float64, ...
        return valor.item()
    return valor


def _filas(df: pd.DataFrame) -> Iterator[tuple]:
    for fila in df.itertuples(index=False, name=None):
        yield tuple(_a_python(v) for v in fila)


def upsert(conexion: sqlite3.Connection, tabla: str, df: pd.DataFrame,
           clave_natural: list[str]) -> int:
    """
    Inserta o actualiza filas según su clave natural.

    Nota: ``tabla`` y las columnas vienen de nuestro propio código, nunca del
    usuario. Armar SQL con f-strings a partir de datos externos abre la
    puerta a inyección SQL; los VALORES siempre van como parámetros (?).
    """
    if df.empty:
        return 0
    columnas = list(df.columns)
    actualizar = [c for c in columnas if c not in clave_natural]
    sql = (
        f"INSERT INTO {tabla} ({', '.join(columnas)}) "
        f"VALUES ({', '.join('?' for _ in columnas)}) "
        f"ON CONFLICT ({', '.join(clave_natural)}) DO UPDATE SET "
        + ", ".join(f"{c} = excluded.{c}" for c in actualizar)
    )
    conexion.executemany(sql, _filas(df))
    logger.info("Carga en %-14s %d filas (insertadas o actualizadas)", tabla, len(df))
    return len(df)


def _mapa_claves(conexion: sqlite3.Connection, tabla: str,
                 columna_natural: str, columna_clave: str) -> dict[str, int]:
    filas = conexion.execute(f"SELECT {columna_natural}, {columna_clave} FROM {tabla}")
    return dict(filas.fetchall())


# ---------------------------------------------------------------------------
# Carga de dimensiones y hechos
# ---------------------------------------------------------------------------

def cargar_dimensiones(conexion: sqlite3.Connection, dim_fecha: pd.DataFrame,
                       productos: pd.DataFrame, clientes: pd.DataFrame) -> None:
    upsert(conexion, "dim_fecha", dim_fecha, ["fecha_key"])
    upsert(conexion, "dim_producto", productos, ["codigo"])
    upsert(
        conexion, "dim_cliente",
        clientes.rename(columns={"fecha_actualizacion": "actualizado_crm"}),
        ["documento"],
    )


def asignar_claves_sustitutas(conexion: sqlite3.Connection, ventas: pd.DataFrame) -> pd.DataFrame:
    """Traduce código de producto, documento y fecha a las claves del warehouse."""
    claves_producto = _mapa_claves(conexion, "dim_producto", "codigo", "producto_key")
    claves_cliente = _mapa_claves(conexion, "dim_cliente", "documento", "cliente_key")

    resultado = ventas.copy()
    resultado["producto_key"] = resultado["codigo_producto"].map(claves_producto)
    resultado["cliente_key"] = (
        resultado["documento_cliente"].map(claves_cliente)
        .fillna(CLIENTE_NO_IDENTIFICADO).astype("int64")
    )
    resultado["fecha_key"] = resultado["fecha"].dt.strftime("%Y%m%d").astype("int64")

    if resultado["producto_key"].isna().any():
        # No debería pasar: la validación ya rechazó productos inexistentes.
        raise ValueError("Hay ventas con productos sin clave en dim_producto")
    resultado["producto_key"] = resultado["producto_key"].astype("int64")
    return resultado


def cargar_hechos(conexion: sqlite3.Connection, ventas: pd.DataFrame, ejecucion_id: int) -> int:
    hechos = ventas.assign(ejecucion_id=ejecucion_id)[COLUMNAS_HECHOS]
    return upsert(conexion, "fact_ventas", hechos, ["origen", "id_transaccion", "linea"])


def cargar_cuarentena(conexion: sqlite3.Connection, rechazados: pd.DataFrame,
                      ejecucion_id: int) -> int:
    if rechazados.empty:
        return 0
    columnas_registro = [c for c in rechazados.columns if c != "motivo"]
    filas = [
        (
            ejecucion_id,
            _a_python(fila["origen"]),
            _a_python(fila["id_transaccion"]),
            _a_python(fila["linea"]),
            fila["motivo"],
            json.dumps({c: _a_python(fila[c]) for c in columnas_registro},
                       ensure_ascii=False, default=str),
        )
        for _, fila in rechazados.iterrows()
    ]
    conexion.executemany(
        """
        INSERT INTO cuarentena_ventas
            (ejecucion_id, origen, id_transaccion, linea, motivo, registro_json)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        filas,
    )
    logger.info("Carga en cuarentena_ventas: %d filas", len(filas))
    return len(filas)
