"""
Orquestación: une Extract -> Transform -> Validate -> Load en orden,
registra la ejecución y verifica que los números cuadren.

En una empresa, este papel lo cumple un orquestador como Apache Airflow;
aquí es una función de Python para que se entienda la idea.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

from etl import extract, load, transform
from etl.config import Config
from etl.validate import validar_ventas

logger = logging.getLogger(__name__)


@dataclass
class ResumenEjecucion:
    ejecucion_id: int
    lineas_extraidas: int
    lineas_excluidas: int
    lineas_rechazadas: int
    lineas_cargadas: int
    duracion_segundos: float
    rechazos_por_motivo: dict[str, int] = field(default_factory=dict)


def _contar_lineas_extraidas(crudos: extract.DatosCrudos) -> int:
    lineas_web = sum(len(p.get("items", [])) for p in crudos.pedidos_online)
    return len(crudos.ventas_tiendas) + lineas_web


def ejecutar_pipeline(config: Config) -> ResumenEjecucion:
    inicio = time.perf_counter()
    conexion = load.conectar(config.ruta_warehouse)
    try:
        load.crear_esquema(conexion, config.ruta_esquema_sql)
        ejecucion_id = load.iniciar_ejecucion(conexion)
        logger.info("=== Inicio de la ejecución %d ===", ejecucion_id)

        try:
            # ---------------- EXTRACT ----------------
            logger.info("--- EXTRACT ---")
            crudos = extract.extraer(config)
            lineas_extraidas = _contar_lineas_extraidas(crudos)

            # ---------------- TRANSFORM --------------
            logger.info("--- TRANSFORM ---")
            productos = transform.transformar_productos(crudos.productos)
            clientes = transform.transformar_clientes(crudos.clientes)
            tasas = transform.transformar_tasas(crudos.tasas_cambio)

            ventas = transform.unificar_ventas(
                transform.transformar_ventas_tiendas(crudos.ventas_tiendas),
                transform.transformar_pedidos_online(crudos.pedidos_online),
            )
            lineas_excluidas = lineas_extraidas - len(ventas)
            ventas = transform.asignar_documento_por_email(ventas, clientes)
            ventas = transform.convertir_a_cop(ventas, tasas)

            # ---------------- VALIDATE ---------------
            logger.info("--- VALIDATE ---")
            resultado = validar_ventas(ventas, set(productos["codigo"]))
            hechos = transform.calcular_metricas(resultado.validos, productos)
            dim_fecha = transform.construir_dim_fecha(hechos["fecha"])

            # ---------------- LOAD -------------------
            logger.info("--- LOAD ---")
            with conexion:  # una sola transacción: todo o nada
                load.cargar_dimensiones(conexion, dim_fecha, productos, clientes)
                hechos = load.asignar_claves_sustitutas(conexion, hechos)
                lineas_cargadas = load.cargar_hechos(conexion, hechos, ejecucion_id)
                load.cargar_cuarentena(conexion, resultado.rechazados, ejecucion_id)

            # ---------------- CUADRE -----------------
            # Toda línea extraída debe terminar en exactamente un destino.
            lineas_rechazadas = len(resultado.rechazados)
            total = lineas_excluidas + lineas_rechazadas + lineas_cargadas
            if total != lineas_extraidas:
                raise RuntimeError(
                    f"Los números no cuadran: extraídas={lineas_extraidas}, "
                    f"excluidas+rechazadas+cargadas={total}"
                )

            metricas = {"extraidas": lineas_extraidas, "excluidas": lineas_excluidas,
                        "rechazadas": lineas_rechazadas, "cargadas": lineas_cargadas}
            load.finalizar_ejecucion(conexion, ejecucion_id, "EXITOSA", metricas)

        except Exception as error:
            logger.exception("La ejecución %d falló", ejecucion_id)
            load.finalizar_ejecucion(conexion, ejecucion_id, "FALLIDA", mensaje=str(error))
            raise
    finally:
        conexion.close()

    resumen = ResumenEjecucion(
        ejecucion_id=ejecucion_id,
        lineas_extraidas=lineas_extraidas,
        lineas_excluidas=lineas_excluidas,
        lineas_rechazadas=lineas_rechazadas,
        lineas_cargadas=lineas_cargadas,
        duracion_segundos=round(time.perf_counter() - inicio, 2),
        rechazos_por_motivo=resultado.resumen_motivos(),
    )
    logger.info("=== Ejecución %d terminada en %.2f s ===",
                ejecucion_id, resumen.duracion_segundos)
    return resumen
