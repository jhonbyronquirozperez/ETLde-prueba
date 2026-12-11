"""
Punto de entrada de la ETL.

Uso:
    python main.py
    python main.py --origen data/raw --destino data/warehouse/ventas.db
    python main.py --nivel-log DEBUG
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from etl.config import RAIZ_PROYECTO, Config
from etl.pipeline import ResumenEjecucion, ejecutar_pipeline


def configurar_logging(nivel: str) -> None:
    carpeta_logs = RAIZ_PROYECTO / "logs"
    carpeta_logs.mkdir(exist_ok=True)
    logging.basicConfig(
        level=nivel,
        format="%(asctime)s | %(levelname)-7s | %(name)-13s | %(message)s",
        datefmt="%H:%M:%S",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(carpeta_logs / "etl.log", encoding="utf-8"),
        ],
    )


def leer_argumentos() -> argparse.Namespace:
    por_defecto = Config()
    parser = argparse.ArgumentParser(description="ETL de ventas de TecnoAndes")
    parser.add_argument("--origen", type=Path, default=por_defecto.carpeta_origen,
                        help="Carpeta con los archivos fuente")
    parser.add_argument("--destino", type=Path, default=por_defecto.ruta_warehouse,
                        help="Archivo SQLite del data warehouse")
    parser.add_argument("--nivel-log", default="INFO",
                        choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    return parser.parse_args()


def imprimir_resumen(resumen: ResumenEjecucion) -> None:
    print()
    print("=" * 60)
    print(f" RESUMEN DE LA EJECUCIÓN #{resumen.ejecucion_id}")
    print("=" * 60)
    print(f" Líneas extraídas ............ {resumen.lineas_extraidas:>6}")
    print(f"   Excluidas (dup/prueba/canc) {resumen.lineas_excluidas:>6}")
    print(f"   Rechazadas -> cuarentena .. {resumen.lineas_rechazadas:>6}")
    print(f"   Cargadas al warehouse ..... {resumen.lineas_cargadas:>6}")
    print(f" Duración .................... {resumen.duracion_segundos:>6} s")
    if resumen.rechazos_por_motivo:
        print("\n Motivos de rechazo:")
        for motivo, cantidad in resumen.rechazos_por_motivo.items():
            print(f"   - {motivo}: {cantidad}")
    print("=" * 60)


def main() -> int:
    args = leer_argumentos()
    configurar_logging(args.nivel_log)
    config = Config(carpeta_origen=args.origen, ruta_warehouse=args.destino)
    try:
        resumen = ejecutar_pipeline(config)
    except Exception as error:  # el detalle ya quedó en el log
        print(f"\nLa ETL falló: {error}", file=sys.stderr)
        return 1
    imprimir_resumen(resumen)
    return 0


if __name__ == "__main__":
    sys.exit(main())
