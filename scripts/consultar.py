"""
Ejecuta las consultas de un archivo .sql sobre el warehouse y muestra los resultados.

Uso:
    python scripts/consultar.py
    python scripts/consultar.py consultas/mis_consultas.sql
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parent.parent
RUTA_DB = RAIZ / "data" / "warehouse" / "ventas.db"
ARCHIVO_POR_DEFECTO = RAIZ / "consultas" / "consultas_ejemplo.sql"


def separar_consultas(texto_sql: str) -> list[tuple[str, str]]:
    """Devuelve (título, consulta). El título es el último comentario antes de la consulta."""
    consultas = []
    for bloque in texto_sql.split(";"):
        lineas = [l for l in bloque.strip().splitlines() if l.strip()]
        comentarios = [l.strip("- ").strip() for l in lineas if l.strip().startswith("--")]
        codigo = "\n".join(l for l in lineas if not l.strip().startswith("--"))
        if codigo.strip():
            consultas.append((comentarios[-1] if comentarios else "Consulta", codigo))
    return consultas


def main() -> None:
    archivo = Path(sys.argv[1]) if len(sys.argv) > 1 else ARCHIVO_POR_DEFECTO
    if not RUTA_DB.exists():
        sys.exit("No existe el warehouse. Ejecuta primero:  python main.py")

    pd.set_option("display.width", 140)
    # Montos grandes sin decimales; porcentajes y valores pequeños con uno
    pd.set_option("display.float_format",
                  lambda x: f"{x:,.0f}" if abs(x) >= 1_000 else f"{x:,.1f}")

    with sqlite3.connect(RUTA_DB) as conexion:
        for titulo, consulta in separar_consultas(archivo.read_text(encoding="utf-8")):
            print(f"\n### {titulo}")
            print(pd.read_sql_query(consulta, conexion).to_string(index=False))


if __name__ == "__main__":
    main()
