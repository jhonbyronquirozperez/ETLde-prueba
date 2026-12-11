"""
Genera los datos FUENTE (sistemas de origen) para el ejercicio de ETL.

Simula una cadena de tiendas colombiana ficticia ("TecnoAndes") con cuatro
sistemas que NO se hablan entre sí:

    1. POS de tiendas físicas  -> data/raw/ventas_tiendas.csv
    2. Tienda online (API)     -> data/raw/pedidos_online.json
    3. CRM de clientes         -> data/raw/clientes_crm.csv
    4. ERP (catálogo)          -> data/raw/productos_erp.csv
    5. Banco de la República   -> data/raw/tasas_cambio.csv  (TRM diaria)

Los datos se generan "sucios" A PROPÓSITO, con problemas que aparecen en la
vida real: formatos de fecha mezclados, montos como texto, ciudades escritas
de mil formas, duplicados, transacciones de prueba, fechas imposibles, etc.

Todo es determinista (semilla fija): si se ejecuta dos veces, produce
exactamente los mismos archivos. Los datos son 100 % ficticios.

Uso:
    python scripts/generar_datos_fuente.py
"""

from __future__ import annotations

import csv
import json
import random
from datetime import date, datetime, timedelta
from pathlib import Path

SEMILLA = 42
CARPETA_SALIDA = Path(__file__).resolve().parent.parent / "data" / "raw"

FECHA_INICIO = date(2026, 11, 1)
FECHA_FIN = date(2026, 11, 30)

# Ciudad "oficial" -> variantes sucias con las que aparece en los sistemas
CIUDADES: dict[str, list[str]] = {
    "Bogotá": ["Bogotá", "bogota", " BOGOTA ", "Bogotá D.C.", "Bogota DC"],
    "Medellín": ["Medellín", "medellin", "MEDELLIN", " Medellin"],
    "Cali": ["Cali", "cali ", "CALI", "Santiago de Cali"],
    "Barranquilla": ["Barranquilla", "barranquilla", "B/quilla"],
    "Bucaramanga": ["Bucaramanga", "bucaramanga", "B/manga"],
}

TIENDAS = {
    "T01": "Bogotá",
    "T02": "Bogotá",
    "T03": "Medellín",
    "T04": "Cali",
    "T05": "Barranquilla",
    "T06": "Bucaramanga",
}

PRODUCTOS = [
    # codigo, nombre, categoria, precio_lista_cop, costo_cop
    ("P-001", "Audífonos Bluetooth", "Audio", 189_900, 98_000),
    ("P-002", "Parlante portátil", "Audio", 249_900, 131_000),
    ("P-003", "Barra de sonido", "Audio", 899_900, 540_000),
    ("P-004", "Mouse inalámbrico", "Accesorios", 59_900, 24_000),
    ("P-005", "Teclado mecánico", "Accesorios", 329_900, 170_000),
    ("P-006", "Cargador USB-C 65W", "Accesorios", 119_900, 52_000),
    ("P-007", "Cable HDMI 2m", "Accesorios", 39_900, 11_000),
    ("P-008", "Base refrigerante portátil", "Accesorios", 89_900, 41_000),
    ("P-009", "Monitor 24 pulgadas", "Monitores", 749_900, 510_000),
    ("P-010", "Monitor 27 pulgadas 2K", "Monitores", 1_349_900, 920_000),
    ("P-011", "Portátil 14 pulgadas", "Computadores", 2_899_900, 2_150_000),
    ("P-012", "Portátil gamer 15 pulgadas", "Computadores", 5_499_900, 4_300_000),
    ("P-013", "Tablet 10 pulgadas", "Computadores", 1_199_900, 830_000),
    ("P-014", "Smartwatch", "Wearables", 699_900, 410_000),
    ("P-015", "Pulsera de actividad", "Wearables", 219_900, 115_000),
    ("P-016", "Cámara web Full HD", "Accesorios", 179_900, 88_000),
    ("P-017", "Disco SSD 1TB", "Almacenamiento", 389_900, 245_000),
    ("P-018", "Memoria USB 128GB", "Almacenamiento", 69_900, 28_000),
    ("P-019", "Router WiFi 6", "Redes", 459_900, 270_000),
    ("P-020", "Repetidor WiFi", "Redes", 149_900, 71_000),
]

NOMBRES = ["Ana", "Carlos", "Laura", "Andrés", "Valentina", "Juan", "Camila",
           "Santiago", "Daniela", "Felipe", "Mariana", "Sebastián", "Paula",
           "Mateo", "Natalia", "Diego", "Isabela", "Julián", "Sara", "Tomás"]
APELLIDOS = ["Gómez", "Rodríguez", "Martínez", "López", "García", "Hernández",
             "Pérez", "Sánchez", "Ramírez", "Torres", "Díaz", "Vargas",
             "Moreno", "Castro", "Rojas", "Ortiz", "Jiménez", "Muñoz"]
DOMINIOS = ["gmail.com", "hotmail.com", "outlook.com", "yahoo.com"]

N_CLIENTES = 150
N_LINEAS_TIENDA = 2_000
N_PEDIDOS_ONLINE = 350


def _quitar_tildes(texto: str) -> str:
    reemplazos = str.maketrans("áéíóúñÁÉÍÓÚÑ", "aeiounAEIOUN")
    return texto.translate(reemplazos)


def _formato_monto_sucio(rng: random.Random, valor: int) -> str:
    """El POS exporta montos a veces como número y a veces como texto con $ y puntos."""
    if rng.random() < 0.35:
        return "$" + f"{valor:,}".replace(",", ".")  # "$189.900"
    return str(valor)  # "189900"


def _formato_fecha_sucia(rng: random.Random, dia: date) -> str:
    """Dos versiones del POS conviven: una exporta dd/mm/yyyy y otra yyyy-mm-dd."""
    if rng.random() < 0.7:
        return dia.strftime("%d/%m/%Y")
    return dia.isoformat()


def generar_tasas_cambio(rng: random.Random) -> dict[date, float]:
    """TRM ficticia: pesos colombianos por 1 dólar, con variación diaria."""
    tasas: dict[date, float] = {}
    trm = 4_050.0
    dia = FECHA_INICIO - timedelta(days=1)  # incluye el 31/oct por el desfase UTC
    while dia <= FECHA_FIN:
        trm += rng.uniform(-25, 25)
        tasas[dia] = round(trm, 2)
        dia += timedelta(days=1)
    return tasas


def generar_clientes(rng: random.Random) -> list[dict]:
    clientes = []
    documentos_usados: set[str] = set()
    for _ in range(N_CLIENTES):
        nombre = rng.choice(NOMBRES)
        apellido = rng.choice(APELLIDOS)
        documento = str(rng.randint(10_000_000, 1_199_999_999))
        while documento in documentos_usados:
            documento = str(rng.randint(10_000_000, 1_199_999_999))
        documentos_usados.add(documento)

        usuario = _quitar_tildes(f"{nombre}.{apellido}").lower() + str(rng.randint(1, 99))
        email = f"{usuario}@{rng.choice(DOMINIOS)}"
        ciudad_oficial = rng.choice(list(CIUDADES))
        registro = FECHA_INICIO - timedelta(days=rng.randint(30, 900))

        clientes.append({
            "documento": documento,
            "nombre_completo": f"{nombre} {apellido}",
            "email": email,
            "ciudad": rng.choice(CIUDADES[ciudad_oficial]),
            "fecha_actualizacion": registro.isoformat(),
            "_ciudad_oficial": ciudad_oficial,  # interno, no se exporta
        })
    return clientes


def exportar_clientes_crm(rng: random.Random, clientes: list[dict]) -> None:
    filas = []
    for c in clientes:
        email = c["email"]
        # Problema: correos con mayúsculas y espacios
        if rng.random() < 0.25:
            email = "  " + email.title() + " "
        filas.append({**c, "email": email})

    # Problema: el mismo cliente aparece dos veces; la versión más reciente
    # tiene la ciudad actualizada (se mudó). La ETL debe quedarse con la última.
    for c in rng.sample(clientes, 12):
        nueva_ciudad = rng.choice([k for k in CIUDADES if k != c["_ciudad_oficial"]])
        filas.append({
            **c,
            "ciudad": rng.choice(CIUDADES[nueva_ciudad]),
            "fecha_actualizacion": (FECHA_INICIO - timedelta(days=rng.randint(1, 20))).isoformat(),
        })

    rng.shuffle(filas)
    columnas = ["documento", "nombre_completo", "email", "ciudad", "fecha_actualizacion"]
    with open(CARPETA_SALIDA / "clientes_crm.csv", "w", newline="", encoding="utf-8") as f:
        escritor = csv.DictWriter(f, fieldnames=columnas, extrasaction="ignore")
        escritor.writeheader()
        escritor.writerows(filas)


def exportar_productos_erp() -> None:
    with open(CARPETA_SALIDA / "productos_erp.csv", "w", newline="", encoding="utf-8") as f:
        escritor = csv.writer(f, delimiter=";")  # el ERP exporta con punto y coma
        escritor.writerow(["codigo", "descripcion", "categoria", "precio_lista", "costo_unitario"])
        for codigo, nombre, categoria, precio, costo in PRODUCTOS:
            escritor.writerow([codigo, nombre, categoria, precio, costo])


def exportar_tasas(tasas: dict[date, float]) -> None:
    with open(CARPETA_SALIDA / "tasas_cambio.csv", "w", newline="", encoding="utf-8") as f:
        escritor = csv.writer(f)
        escritor.writerow(["fecha", "trm"])
        for dia, trm in tasas.items():
            escritor.writerow([dia.isoformat(), trm])


def _dia_aleatorio(rng: random.Random) -> date:
    return FECHA_INICIO + timedelta(days=rng.randint(0, (FECHA_FIN - FECHA_INICIO).days))


def exportar_ventas_tiendas(rng: random.Random, clientes: list[dict]) -> None:
    filas: list[dict] = []
    id_transaccion = 500_000
    while len(filas) < N_LINEAS_TIENDA:
        id_transaccion += 1
        tienda = rng.choice(list(TIENDAS))
        dia = _dia_aleatorio(rng)
        hora = f"{rng.randint(9, 20):02d}:{rng.randint(0, 59):02d}"
        # ~30 % de las ventas en tienda son anónimas (el cliente no da la cédula)
        documento = rng.choice(clientes)["documento"] if rng.random() > 0.3 else ""

        for linea in range(1, rng.randint(1, 3) + 1):
            codigo, _, _, precio, _ = rng.choice(PRODUCTOS)
            descuento = rng.choice([0, 0, 0, 0.05, 0.10])
            precio_final = int(round(precio * (1 - descuento), -2))
            filas.append({
                "id_transaccion": f"POS-{id_transaccion}",
                "linea": linea,
                "fecha": _formato_fecha_sucia(rng, dia),
                "hora": hora,
                "codigo_tienda": tienda,
                "ciudad_tienda": rng.choice(CIUDADES[TIENDAS[tienda]]),
                "documento_cliente": documento,
                "codigo_producto": codigo,
                "cantidad": rng.choice([1, 1, 1, 1, 2, 2, 3]),
                "precio_unitario": _formato_monto_sucio(rng, precio_final),
            })

    # --- Problemas de calidad inyectados a propósito ---------------------
    # 1) Filas duplicadas exactas (el POS reenvió el lote)
    filas.extend(rng.sample(filas, 25))
    # 2) Transacciones de prueba de los cajeros
    for i in range(8):
        filas.append({**rng.choice(filas), "id_transaccion": f"POS-TEST-{i}",
                      "linea": 1, "codigo_producto": "TEST-000"})
    # 3) Cantidad cero o negativa (error de digitación)
    for fila in rng.sample(filas, 6):
        fila["cantidad"] = rng.choice([0, -1, -2])
    # 4) Producto que no existe en el catálogo del ERP
    for fila in rng.sample(filas, 5):
        fila["codigo_producto"] = "P-999"
    # 5) Fecha imposible
    for fila in rng.sample(filas, 3):
        fila["fecha"] = "31/11/2026"
    # 6) Precio vacío
    for fila in rng.sample(filas, 4):
        fila["precio_unitario"] = ""

    rng.shuffle(filas)
    with open(CARPETA_SALIDA / "ventas_tiendas.csv", "w", newline="", encoding="utf-8") as f:
        escritor = csv.DictWriter(f, fieldnames=list(filas[0].keys()))
        escritor.writeheader()
        escritor.writerows(filas)


def exportar_pedidos_online(rng: random.Random, clientes: list[dict],
                            tasas: dict[date, float]) -> None:
    pedidos = []
    for n in range(N_PEDIDOS_ONLINE):
        dia = _dia_aleatorio(rng)
        # La API entrega la hora en UTC. Un pedido a las 02:00 UTC del día 3
        # en Colombia (UTC-5) ocurrió el día 2 a las 21:00. ¡Ojo con esto!
        creado = datetime(dia.year, dia.month, dia.day,
                          rng.randint(0, 23), rng.randint(0, 59), rng.randint(0, 59))

        # Algunos compradores no están en el CRM (compraron como invitados)
        if rng.random() < 0.85:
            cliente = rng.choice(clientes)
            email = cliente["email"]
            ciudad = cliente["_ciudad_oficial"]
        else:
            email = f"invitado{rng.randint(1000, 9999)}@{rng.choice(DOMINIOS)}"
            ciudad = rng.choice(list(CIUDADES))
        if rng.random() < 0.3:
            email = email.upper()

        # ~15 % de los pedidos vienen de clientes en el exterior y se cobran en USD
        moneda = "USD" if rng.random() < 0.15 else "COP"
        trm = tasas[dia]

        items = []
        for _ in range(rng.randint(1, 3)):
            codigo, _, _, precio, _ = rng.choice(PRODUCTOS)
            precio_item = round(precio / trm, 2) if moneda == "USD" else precio
            items.append({"sku": codigo, "cantidad": rng.randint(1, 2),
                          "precio_unitario": precio_item})

        pedidos.append({
            "pedido_id": f"WEB-{10_001 + n}",
            "creado_en": creado.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "estado": "cancelado" if rng.random() < 0.07 else "pagado",
            "moneda": moneda,
            "cliente": {"email": email, "ciudad_envio": rng.choice(CIUDADES[ciudad])},
            "items": items,
        })

    respuesta_api = {"pagina": 1, "total_paginas": 1, "pedidos": pedidos}
    with open(CARPETA_SALIDA / "pedidos_online.json", "w", encoding="utf-8") as f:
        json.dump(respuesta_api, f, ensure_ascii=False, indent=2)


def main() -> None:
    CARPETA_SALIDA.mkdir(parents=True, exist_ok=True)
    rng = random.Random(SEMILLA)

    tasas = generar_tasas_cambio(rng)
    clientes = generar_clientes(rng)

    exportar_tasas(tasas)
    exportar_productos_erp()
    exportar_clientes_crm(rng, clientes)
    exportar_ventas_tiendas(rng, clientes)
    exportar_pedidos_online(rng, clientes, tasas)

    print(f"Datos fuente generados en: {CARPETA_SALIDA}")
    for archivo in sorted(CARPETA_SALIDA.iterdir()):
        print(f"  - {archivo.name}")


if __name__ == "__main__":
    main()
