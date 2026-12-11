# ETL de ventas en Python: de datos sucios a un data warehouse

Proyecto didáctico que construye una **ETL completa** (Extract, Transform, Load) para
una cadena de tiendas ficticia, **TecnoAndes**, que vende tecnología en cinco ciudades
de Colombia por dos canales: tiendas físicas y tienda online.

El objetivo es entender **qué hace una ETL y por qué se construye así**, con código
que sigue buenas prácticas reales: funciones pequeñas y probadas, validación de
calidad, cuarentena de errores, carga idempotente, auditoría y logging.

---

## 1. ¿Qué es una ETL?

Una ETL es el proceso que **mueve datos desde los sistemas donde se generan hasta el
lugar donde se analizan** (un data warehouse) y en el camino los **limpia, integra y
organiza**.

| Etapa | Pregunta que responde | En este proyecto |
|---|---|---|
| **E**xtract | ¿De dónde saco los datos? | Lee 5 fuentes: CSV del POS, JSON de la API web, CRM, ERP y TRM |
| **T**ransform | ¿Cómo los dejo limpios, coherentes y útiles? | Normaliza fechas, montos, ciudades y correos; une canales; convierte USD a COP; calcula márgenes |
| **L**oad | ¿Dónde y cómo los guardo para analizarlos? | Carga un modelo estrella en SQLite, sin duplicar aunque se ejecute varias veces |

¿Por qué hace falta? Porque **cada sistema guarda los datos a su manera**. En este
ejemplo:

- El POS escribe la fecha como `08/11/2026` o como `2026-11-08`, según la versión.
- La ciudad aparece como `Bogotá`, `bogota`, ` BOGOTA `, `Bogotá D.C.` o `Bogota DC`.
- El precio viene como `189900` o como `$189.900` (texto).
- La web guarda la hora en **UTC**: un pedido de las `02:00 UTC del 3/nov` en realidad
  ocurrió **el 2 de noviembre a las 9 p. m.** en Colombia.
- La web identifica al cliente por **correo** y el POS por **cédula**.
- Algunos pedidos online se cobran en **dólares**.

Sin una ETL, la pregunta "¿cuánto vendimos en Bogotá en noviembre?" tiene cinco
respuestas distintas. Con la ETL tiene una sola.

---

## 2. Arquitectura

```
 SISTEMAS FUENTE                  ETL (Python)                       DATA WAREHOUSE (SQLite)
 ───────────────                  ────────────                       ───────────────────────
 POS tiendas   (CSV)  ─┐
 Tienda web    (JSON) ─┤   extract.py   leer todo como texto
 CRM clientes  (CSV)  ─┼─►     │                                          dim_fecha
 ERP productos (CSV)  ─┤   transform.py limpiar, unificar, convertir         │
 TRM diaria    (CSV)  ─┘       │                                 dim_cliente─fact_ventas─dim_producto
                           validate.py  reglas de calidad ──────►
                               │              │                           cuarentena_ventas
                           load.py  ◄─────────┘ (rechazados)              etl_ejecuciones
                               │
                           pipeline.py  orquesta, audita y verifica el cuadre
```

### Flujo de una ejecución

1. **Registrar** el inicio de la ejecución (`etl_ejecuciones`, estado `EN_CURSO`).
2. **Extraer** las 5 fuentes **como texto, sin interpretar nada**.
3. **Transformar**:
   - Catálogo de productos y TRM, a números.
   - Clientes: deduplicar y conservar la versión más reciente (si alguien se mudó).
   - Ventas POS: quitar duplicados exactos y transacciones de prueba; parsear fechas y montos.
   - Ventas web: excluir cancelados, **aplanar el JSON** (1 pedido con 3 ítems = 3 filas) y convertir UTC a hora de Colombia.
   - **Unificar** ambos canales en un mismo esquema ("staging").
   - **Integrar**: traducir el correo de la web a cédula usando el CRM.
   - **Convertir** USD a COP con la TRM del día **local** de la venta.
4. **Validar** cada línea con reglas de calidad. Las que fallan van a **cuarentena** con su motivo.
5. **Cargar** en una sola transacción: primero dimensiones, luego hechos.
6. **Cuadrar**: extraídas = excluidas + rechazadas + cargadas. Si no cuadra, la ejecución falla.
7. **Registrar** el fin (`EXITOSA` o `FALLIDA`) con las métricas.

---

## 3. Cómo ejecutarlo

Requisitos: **Python 3.10 o superior**.

```bash
# 1. (Recomendado) crear un entorno virtual
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

# 2. Instalar dependencias
pip install -r requirements.txt

# 3. Generar los datos fuente (ya vienen incluidos; esto los regenera idénticos)
python scripts/generar_datos_fuente.py

# 4. Ejecutar la ETL
python main.py

# 5. Ver resultados con consultas analíticas
python scripts/consultar.py

# 6. Correr las pruebas automatizadas
pytest -v
```

Salida esperada de `python main.py` (los datos son deterministas, así que los números
siempre son los mismos):

```
============================================================
 RESUMEN DE LA EJECUCIÓN #1
============================================================
 Líneas extraídas ............   2739
   Excluidas (dup/prueba/canc)     76
   Rechazadas -> cuarentena ..     18
   Cargadas al warehouse .....   2645
 ...
 Motivos de rechazo:
   - Cantidad vacía, cero o negativa: 6
   - Producto no existe en el catálogo del ERP: 5
   - Precio unitario vacío, cero o negativo: 4
   - Fecha inválida o vacía: 3
============================================================
```

Las 76 excluidas son 25 filas duplicadas del POS, 8 transacciones de prueba y 43 líneas
de 23 pedidos web cancelados.

Si se ejecuta `python main.py` otra vez, el warehouse **sigue teniendo 2645 ventas**
(no 5290). Eso es la **idempotencia**.

Para explorar la base de datos con una interfaz gráfica, abre
`data/warehouse/ventas.db` con [DB Browser for SQLite](https://sqlitebrowser.org/) o
DBeaver. La vista `v_ventas` tiene todo unido en una sola tabla, lista para Excel o
Power BI.

---

## 4. Estructura del proyecto

```
etl_ventas/
├── main.py                      # Punto de entrada (argumentos y logging)
├── etl/
│   ├── config.py                # Rutas y parámetros (nada "quemado" en el código)
│   ├── extract.py               # E: leer fuentes
│   ├── transform.py             # T: limpieza, integración, conversión, métricas
│   ├── validate.py              # Reglas de calidad -> válidos / rechazados
│   ├── load.py                  # L: upsert, claves sustitutas, cuarentena, auditoría
│   ├── pipeline.py              # Orquestación + cuadre
│   └── sql/esquema.sql          # Modelo estrella del warehouse
├── scripts/
│   ├── generar_datos_fuente.py  # Crea los datos sucios de los sistemas fuente
│   └── consultar.py             # Ejecuta consultas SQL y muestra resultados
├── consultas/
│   └── consultas_ejemplo.sql    # Preguntas de negocio resueltas con SQL
├── tests/                       # Pruebas con pytest (unitarias y de punta a punta)
├── data/
│   ├── raw/                     # Archivos fuente (entrada)
│   └── warehouse/ventas.db      # Data warehouse (salida, se crea al ejecutar)
└── logs/etl.log                 # Bitácora de ejecuciones (se crea al ejecutar)
```

---

## 5. Las fuentes y sus problemas de calidad

| Fuente | Formato | Problemas incluidos a propósito | Cómo los resuelve la ETL |
|---|---|---|---|
| `ventas_tiendas.csv` (POS) | CSV | Fechas en 2 formatos, montos como texto con `$` y puntos, ciudades mal escritas, 25 filas duplicadas, transacciones `TEST`, cantidades ≤ 0, producto `P-999` inexistente, fecha `31/11/2026`, precios vacíos | `parsear_fecha`, `parsear_monto_cop`, `normalizar_ciudad`, `drop_duplicates`, exclusión de pruebas, reglas de validación |
| `pedidos_online.json` (API web) | JSON anidado | Hora en UTC, ítems anidados, pedidos cancelados, precios en USD, correos en mayúsculas, compradores invitados | `json_normalize`, `tz_convert`, filtro por estado, `convertir_a_cop`, `normalizar_email` |
| `clientes_crm.csv` (CRM) | CSV | Correos con espacios y mayúsculas, clientes repetidos con ciudad distinta | Deduplicar por documento quedándose con la fecha más reciente |
| `productos_erp.csv` (ERP) | CSV con `;` | Separador distinto | `sep=";"` |
| `tasas_cambio.csv` (TRM) | CSV | Incluye el 31 de octubre por el desfase de zona horaria | Unión por fecha local |

---

## 6. El data warehouse: modelo estrella

```
                       dim_fecha
                  (fecha_key AAAAMMDD)
                           │
   dim_cliente ───── fact_ventas ───── dim_producto
 (cliente_key)    1 fila = 1 línea     (producto_key)
                     de venta
```

- **Tabla de hechos** `fact_ventas`: las medidas (cantidad, monto, costo, margen) y las
  claves hacia las dimensiones. Su **grano** es una línea de venta.
- **Dimensiones**: el contexto para analizar ("por fecha", "por cliente", "por producto").
- `dim_fecha` incluye todos los días del rango, **aunque no haya ventas**, para que los
  reportes puedan mostrar ceros.
- `cliente_key = -1` es el **miembro desconocido**: las ventas anónimas apuntan ahí en
  lugar de quedar con `NULL`.
- `etl_ejecuciones` y `cuarentena_ventas` son tablas de **operación y auditoría**.

---

## 7. Decisiones de diseño (y por qué)

**Extraer todo como texto.** Si pandas adivina tipos al leer, `"$189.900"` se vuelve
`NaN` y `"08/11/2026"` puede interpretarse como 11 de agosto, sin ningún aviso. La
conversión se hace en la transformación, de forma explícita y con pruebas.

**Funciones puras y pequeñas.** Cada transformación recibe un DataFrame y devuelve uno
nuevo, sin leer archivos ni tocar la base de datos. Por eso se pueden probar en
aislamiento (ver `tests/test_transform.py`).

**Reglas de validación como datos.** En `validate.py` las reglas son una lista. Agregar
una regla es agregar un elemento, y cada registro rechazado guarda **todos** sus
motivos.

**Cuarentena en lugar de borrar.** Un registro malo no se ignora en silencio: queda
guardado con su motivo para que alguien lo corrija en el sistema origen.

**Idempotencia con UPSERT.** `INSERT ... ON CONFLICT DO UPDATE` sobre la clave natural
`(origen, id_transaccion, linea)`. Si la ETL falla y se reejecuta, o se ejecuta dos
veces por error, no se duplican ventas.

**Claves sustitutas.** El warehouse usa sus propios IDs (`producto_key`, `cliente_key`)
y no depende de los códigos de cada sistema. Si mañana cambia el ERP, el warehouse no
se rompe.

**Una sola transacción para la carga.** O se carga todo, o nada. Nunca quedan
dimensiones cargadas sin sus hechos.

**Cuadre obligatorio.** Cada línea extraída debe terminar en exactamente un lugar:
excluida, rechazada o cargada. Si se "pierde" una fila, la ejecución falla.

**Auditoría.** Cada ejecución queda registrada con su estado y métricas, y el log
detallado queda en `logs/etl.log`.

---

## 8. Pruebas

```bash
pytest -v
```

- `test_transform.py`: cada regla de limpieza por separado (fechas, montos, ciudades, UTC, TRM, etc.).
- `test_validate.py`: las reglas de calidad y el registro de múltiples motivos.
- `test_pipeline.py`: la ETL completa contra una base temporal; verifica el cuadre, la
  idempotencia, la integridad referencial y que un fallo quede registrado como `FALLIDA`.

---

## 9. Cómo se vería esto en una empresa

| En este proyecto | En producción |
|---|---|
| Archivos en `data/raw` | Bases de datos, APIs, buckets S3 o Azure Data Lake |
| `extract.py` lee un JSON guardado | Peticiones HTTP con paginación y reintentos, o Fivetran/Airbyte |
| pandas en un computador | pandas/Polars en un contenedor, o Spark para grandes volúmenes |
| SQLite | Snowflake, BigQuery, Redshift, PostgreSQL o un lakehouse |
| `python main.py` a mano | Airflow, Dagster o Azure Data Factory, programado cada noche |
| `logs/etl.log` | Monitoreo centralizado con alertas por Slack o correo |

Las ideas (extraer sin interpretar, transformar con funciones probadas, validar,
cargar de forma idempotente, auditar y cuadrar) **son exactamente las mismas**.

---

Los ejercicios para estudiantes están en [`EJERCICIOS.md`](EJERCICIOS.md).

*Todos los datos son ficticios y se generan con `scripts/generar_datos_fuente.py`.*
