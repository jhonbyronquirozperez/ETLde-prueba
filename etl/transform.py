"""
T de ETL: TRANSFORMACIÓN.

Aquí vive la lógica de negocio. Cada función:
  * recibe un DataFrame y devuelve uno NUEVO (no modifica el original),
  * hace UNA cosa con un nombre que la describe,
  * no lee archivos ni escribe en bases de datos (eso es E y L).

Gracias a eso cada función se puede probar por separado (ver tests/).

Flujo de las ventas:

    POS (CSV)  ─┐
                ├─> esquema común "staging" ─> asignar cliente ─> convertir a COP
    Web (JSON) ─┘
                                                     │
                                (validate.py) ───────┘──> válidas / rechazadas
                                                     │
                                    calcular métricas (monto, costo, margen)
"""

from __future__ import annotations

import logging
import re
import unicodedata

import numpy as np
import pandas as pd

from etl.config import MONEDA_BASE, ZONA_HORARIA_NEGOCIO

logger = logging.getLogger(__name__)

# Columnas que deben tener las ventas de TODOS los canales después de
# transformarlas. Unificar el esquema es lo que permite mezclarlas.
COLUMNAS_STAGING = [
    "origen", "id_transaccion", "linea", "fecha", "hora", "canal", "ciudad",
    "documento_cliente", "email_cliente", "codigo_producto", "cantidad",
    "moneda_original", "precio_unitario_original",
]

# Clave normalizada (sin tildes, minúsculas, sin signos) -> nombre oficial
ALIAS_CIUDADES = {
    "bogota": "Bogotá",
    "bogota dc": "Bogotá",
    "medellin": "Medellín",
    "cali": "Cali",
    "santiago de cali": "Cali",
    "barranquilla": "Barranquilla",
    "bquilla": "Barranquilla",
    "bucaramanga": "Bucaramanga",
    "bmanga": "Bucaramanga",
}

NOMBRES_MES = {1: "Enero", 2: "Febrero", 3: "Marzo", 4: "Abril", 5: "Mayo", 6: "Junio",
               7: "Julio", 8: "Agosto", 9: "Septiembre", 10: "Octubre",
               11: "Noviembre", 12: "Diciembre"}
NOMBRES_DIA = {0: "Lunes", 1: "Martes", 2: "Miércoles", 3: "Jueves",
               4: "Viernes", 5: "Sábado", 6: "Domingo"}


# ---------------------------------------------------------------------------
# Funciones de limpieza reutilizables (trabajan sobre una columna / Series)
# ---------------------------------------------------------------------------

def _clave_texto(texto: str) -> str:
    """'  Bogotá D.C. ' -> 'bogota dc'  (sin tildes, minúsculas, sin signos)."""
    sin_tildes = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    solo_letras = re.sub(r"[^a-z0-9 ]", "", sin_tildes.lower())
    return re.sub(r"\s+", " ", solo_letras).strip()


def normalizar_ciudad(serie: pd.Series) -> pd.Series:
    """Convierte las mil formas de escribir una ciudad en su nombre oficial."""
    claves = serie.fillna("").astype(str).map(_clave_texto)
    oficiales = claves.map(ALIAS_CIUDADES)

    sin_mapear = sorted(set(serie[oficiales.isna() & (claves != "")]))
    if sin_mapear:
        logger.warning("Ciudades sin equivalencia en ALIAS_CIUDADES: %s", sin_mapear)

    # Si no hay equivalencia, se conserva el texto original limpio
    return oficiales.fillna(serie.astype(str).str.strip().str.title()).replace("", pd.NA)


def _columna_vacia(indice: pd.Index) -> pd.Series:
    """Columna de texto sin valores (p. ej. el POS no conoce el correo del cliente)."""
    return pd.Series(pd.NA, index=indice, dtype="string")


def normalizar_email(serie: pd.Series) -> pd.Series:
    """'  Ana.Gomez@Gmail.Com ' -> 'ana.gomez@gmail.com'. Vacío -> NA."""
    return serie.astype("string").str.strip().str.lower().replace("", pd.NA)


def vacio_a_nulo(serie: pd.Series) -> pd.Series:
    """Quita espacios y convierte el texto vacío en un nulo explícito."""
    return serie.astype("string").str.strip().replace("", pd.NA)


def parsear_monto_cop(serie: pd.Series) -> pd.Series:
    """
    Convierte montos en formato colombiano a número.

        "189900"     -> 189900.0
        "$189.900"   -> 189900.0   (punto = separador de miles)
        "1.234,50"   -> 1234.5     (coma = decimales)
        ""           -> NaN
    """
    limpio = (
        serie.astype("string")
        .str.replace("$", "", regex=False)
        .str.replace(" ", "", regex=False)
        .str.replace(".", "", regex=False)
        .str.replace(",", ".", regex=False)
    )
    return pd.to_numeric(limpio, errors="coerce").astype("float64")


def parsear_fecha(serie: pd.Series) -> pd.Series:
    """
    Acepta 'dd/mm/aaaa' y 'aaaa-mm-dd'. Las fechas imposibles
    (p. ej. 31/11/2026) quedan como NaT para que la validación las rechace.
    """
    formato_latino = pd.to_datetime(serie, format="%d/%m/%Y", errors="coerce")
    formato_iso = pd.to_datetime(serie, format="%Y-%m-%d", errors="coerce")
    return formato_latino.fillna(formato_iso)


# ---------------------------------------------------------------------------
# Dimensiones de referencia
# ---------------------------------------------------------------------------

def transformar_productos(crudo: pd.DataFrame) -> pd.DataFrame:
    """Catálogo del ERP -> columnas limpias y numéricas."""
    productos = pd.DataFrame({
        "codigo": vacio_a_nulo(crudo["codigo"]).str.upper(),
        "nombre": vacio_a_nulo(crudo["descripcion"]),
        "categoria": vacio_a_nulo(crudo["categoria"]),
        "precio_lista": parsear_monto_cop(crudo["precio_lista"]),
        "costo_unitario": parsear_monto_cop(crudo["costo_unitario"]),
    })
    productos = productos.dropna(subset=["codigo"]).drop_duplicates("codigo", keep="last")
    logger.info("Productos transformados: %d", len(productos))
    return productos.reset_index(drop=True)


def transformar_clientes(crudo: pd.DataFrame) -> pd.DataFrame:
    """
    CRM -> un registro por cliente.

    Si un documento aparece varias veces, se conserva la versión con la
    fecha de actualización más reciente (el cliente pudo haberse mudado).
    """
    clientes = pd.DataFrame({
        "documento": vacio_a_nulo(crudo["documento"]),
        "nombre": vacio_a_nulo(crudo["nombre_completo"]),
        "email": normalizar_email(crudo["email"]),
        "ciudad": normalizar_ciudad(crudo["ciudad"]),
        "fecha_actualizacion": pd.to_datetime(crudo["fecha_actualizacion"], errors="coerce"),
    }).dropna(subset=["documento"])

    antes = len(clientes)
    clientes = (
        clientes.sort_values("fecha_actualizacion", ascending=False)
        .drop_duplicates("documento", keep="first")
        .sort_values("documento")
        .reset_index(drop=True)
    )
    logger.info("Clientes transformados: %d (se descartaron %d versiones antiguas)",
                len(clientes), antes - len(clientes))
    return clientes


def transformar_tasas(crudo: pd.DataFrame) -> pd.DataFrame:
    """TRM diaria: fecha -> pesos por dólar."""
    tasas = pd.DataFrame({
        "fecha": pd.to_datetime(crudo["fecha"], format="%Y-%m-%d", errors="coerce"),
        "trm_usd": pd.to_numeric(crudo["trm"], errors="coerce"),
    }).dropna()
    return tasas.drop_duplicates("fecha", keep="last").reset_index(drop=True)


# ---------------------------------------------------------------------------
# Ventas: cada canal se lleva al esquema común (staging)
# ---------------------------------------------------------------------------

def transformar_ventas_tiendas(crudo: pd.DataFrame) -> pd.DataFrame:
    """Ventas del POS de tiendas físicas -> esquema staging."""
    sin_duplicados = crudo.drop_duplicates()
    logger.info("POS: %d filas duplicadas exactas eliminadas", len(crudo) - len(sin_duplicados))

    es_prueba = (
        sin_duplicados["codigo_producto"].str.upper().str.startswith("TEST")
        | sin_duplicados["id_transaccion"].str.upper().str.contains("TEST")
    )
    ventas = sin_duplicados[~es_prueba]
    logger.info("POS: %d transacciones de prueba excluidas", int(es_prueba.sum()))

    staging = pd.DataFrame({
        "origen": "POS",
        "id_transaccion": vacio_a_nulo(ventas["id_transaccion"]),
        "linea": pd.to_numeric(ventas["linea"], errors="coerce"),
        "fecha": parsear_fecha(ventas["fecha"]),
        "hora": vacio_a_nulo(ventas["hora"]),
        "canal": "Tienda física",
        "ciudad": normalizar_ciudad(ventas["ciudad_tienda"]),
        "documento_cliente": vacio_a_nulo(ventas["documento_cliente"]),
        "email_cliente": _columna_vacia(ventas.index),
        "codigo_producto": vacio_a_nulo(ventas["codigo_producto"]).str.upper(),
        "cantidad": pd.to_numeric(ventas["cantidad"], errors="coerce"),
        "moneda_original": MONEDA_BASE,
        "precio_unitario_original": parsear_monto_cop(ventas["precio_unitario"]),
    })
    return staging[COLUMNAS_STAGING].reset_index(drop=True)


def transformar_pedidos_online(pedidos: list[dict]) -> pd.DataFrame:
    """
    Pedidos de la API (JSON anidado) -> esquema staging.

    Tres transformaciones importantes:
      1. Solo cuentan los pedidos pagados (los cancelados no son ventas).
      2. Se "aplana" el JSON: un pedido con 3 ítems produce 3 filas.
      3. La hora viene en UTC y se convierte a hora de Colombia. Esto puede
         cambiar el DÍA de la venta: 02:00 UTC del 3/nov = 21:00 del 2/nov.
    """
    pagados = [p for p in pedidos if p.get("estado") == "pagado"]
    logger.info("Web: %d pedidos cancelados excluidos", len(pedidos) - len(pagados))

    if not pagados:
        return pd.DataFrame(columns=COLUMNAS_STAGING)

    lineas = pd.json_normalize(
        pagados,
        record_path="items",
        meta=["pedido_id", "creado_en", "moneda", ["cliente", "email"], ["cliente", "ciudad_envio"]],
    )
    momento_local = (
        pd.to_datetime(lineas["creado_en"], utc=True, errors="coerce")
        .dt.tz_convert(ZONA_HORARIA_NEGOCIO)
        .dt.tz_localize(None)
    )

    staging = pd.DataFrame({
        "origen": "WEB",
        "id_transaccion": lineas["pedido_id"],
        "linea": lineas.groupby("pedido_id").cumcount() + 1,
        "fecha": momento_local.dt.normalize(),
        "hora": momento_local.dt.strftime("%H:%M"),
        "canal": "Online",
        "ciudad": normalizar_ciudad(lineas["cliente.ciudad_envio"]),
        "documento_cliente": _columna_vacia(lineas.index),
        "email_cliente": normalizar_email(lineas["cliente.email"]),
        "codigo_producto": vacio_a_nulo(lineas["sku"]).str.upper(),
        "cantidad": pd.to_numeric(lineas["cantidad"], errors="coerce"),
        "moneda_original": lineas["moneda"].str.upper(),
        "precio_unitario_original": pd.to_numeric(lineas["precio_unitario"], errors="coerce"),
    })
    return staging[COLUMNAS_STAGING].reset_index(drop=True)


def unificar_ventas(*fuentes: pd.DataFrame) -> pd.DataFrame:
    """Apila las ventas de todos los canales (ya tienen el mismo esquema)."""
    return pd.concat([f[COLUMNAS_STAGING] for f in fuentes], ignore_index=True)


# ---------------------------------------------------------------------------
# Integración y enriquecimiento
# ---------------------------------------------------------------------------

def asignar_documento_por_email(ventas: pd.DataFrame, clientes: pd.DataFrame) -> pd.DataFrame:
    """
    Integración entre sistemas: la web identifica al cliente por correo y
    el POS por cédula. Usamos el CRM (que tiene ambos) para traducir el
    correo a documento y así reconocer a la misma persona en los dos canales.
    """
    mapa_email = (
        clientes.dropna(subset=["email"])
        .drop_duplicates("email")
        .set_index("email")["documento"]
    )
    resultado = ventas.copy()
    resultado["documento_cliente"] = resultado["documento_cliente"].fillna(
        resultado["email_cliente"].map(mapa_email)
    )
    sin_cliente = resultado["documento_cliente"].isna().sum()
    logger.info("Ventas sin cliente identificado (anónimas o invitados): %d", sin_cliente)
    return resultado


def convertir_a_cop(ventas: pd.DataFrame, tasas: pd.DataFrame) -> pd.DataFrame:
    """
    Lleva todos los precios a pesos usando la TRM del día LOCAL de la venta.
    Si falta la tasa, el precio en COP queda nulo y la validación lo rechaza.
    """
    resultado = ventas.merge(tasas, on="fecha", how="left")
    resultado["trm_aplicada"] = np.select(
        [resultado["moneda_original"] == MONEDA_BASE, resultado["moneda_original"] == "USD"],
        [1.0, resultado["trm_usd"]],
        default=np.nan,  # moneda no soportada
    )
    resultado["precio_unitario_cop"] = (
        resultado["precio_unitario_original"] * resultado["trm_aplicada"]
    ).round(0)
    return resultado.drop(columns="trm_usd")


def calcular_metricas(ventas: pd.DataFrame, productos: pd.DataFrame) -> pd.DataFrame:
    """Agrega costo y calcula monto, costo total y margen de cada línea."""
    resultado = ventas.merge(
        productos[["codigo", "costo_unitario"]],
        left_on="codigo_producto", right_on="codigo", how="left",
    ).drop(columns="codigo")

    resultado["cantidad"] = resultado["cantidad"].astype("int64")
    resultado["linea"] = resultado["linea"].astype("int64")
    resultado["monto_cop"] = resultado["cantidad"] * resultado["precio_unitario_cop"]
    resultado["costo_cop"] = resultado["cantidad"] * resultado["costo_unitario"]
    resultado["margen_cop"] = resultado["monto_cop"] - resultado["costo_cop"]
    return resultado.drop(columns="costo_unitario")


def construir_dim_fecha(fechas: pd.Series) -> pd.DataFrame:
    """
    Calendario completo entre la primera y la última fecha con ventas.
    Incluye los días SIN ventas: así un reporte puede mostrar "0" ese día.
    """
    if fechas.dropna().empty:
        return pd.DataFrame()
    dias = pd.date_range(fechas.min(), fechas.max(), freq="D")
    return pd.DataFrame({
        "fecha_key": dias.strftime("%Y%m%d").astype(int),
        "fecha": dias.strftime("%Y-%m-%d"),
        "anio": dias.year,
        "trimestre": dias.quarter,
        "mes": dias.month,
        "nombre_mes": dias.month.map(NOMBRES_MES),
        "dia_mes": dias.day,
        "dia_semana": dias.dayofweek + 1,  # 1 = lunes
        "nombre_dia": dias.dayofweek.map(NOMBRES_DIA),
        "es_fin_de_semana": (dias.dayofweek >= 5).astype(int),
    })
