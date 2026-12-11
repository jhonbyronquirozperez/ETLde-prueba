# Ejercicios: ETL de ventas TecnoAndes

Los ejercicios van de menor a mayor dificultad. Cada nivel se apoya en el anterior.

**Reglas generales para todas las entregas**

1. Antes de cambiar nada, ejecuta `python main.py` y `pytest -v` y verifica que todo funcione.
2. Cada cambio de lógica debe venir con **al menos una prueba nueva** en `tests/`.
3. Al terminar, `pytest -v` debe pasar completo y `python main.py` debe terminar sin errores.
4. Si cambias el esquema (`etl/sql/esquema.sql`), borra `data/warehouse/ventas.db` antes
   de volver a ejecutar (el esquema usa `CREATE TABLE IF NOT EXISTS` y no modifica
   tablas existentes).
5. Documenta en el README qué cambiaste y por qué.

---

## Nivel 1: Entender y explorar

### 1.1 Preguntas de negocio con SQL
Ejecuta la ETL y responde con consultas SQL sobre `data/warehouse/ventas.db`
(puedes agregarlas a un archivo nuevo en `consultas/` y correrlas con
`python scripts/consultar.py consultas/mi_archivo.sql`):

a. ¿Qué ciudad tiene el **mayor margen porcentual**?
b. ¿Qué **día de la semana** vende más en promedio?
c. ¿Qué porcentaje de las ventas online (en COP) se cobró originalmente en **dólares**?
d. ¿Cuántas líneas de venta son de **clientes no identificados** y cuánto suman?
e. ¿Cuál es el **ticket promedio** (monto por transacción, no por línea) en cada canal?

> Pista: para la (e), agrupa primero por `origen, id_transaccion` y luego promedia.

### 1.2 Trazabilidad de un error
Elige **tres** registros de `cuarentena_ventas`. Para cada uno:
- Encuéntralo en el archivo fuente original (`data/raw/...`).
- Explica qué regla incumplió y qué tendría que corregirse en el sistema origen.

### 1.3 Preguntas conceptuales
Responde con tus palabras, en máximo un párrafo cada una:
- ¿Por qué hay ventas con fecha **31 de octubre** si todos los datos fuente son de noviembre?
- ¿Por qué `extract.py` lee todas las columnas como texto?
- ¿Qué pasaría si `load.py` usara `INSERT` normal en lugar de `ON CONFLICT DO UPDATE`?
  Compruébalo: cámbialo, ejecuta la ETL dos veces y explica el resultado. Luego revierte el cambio.
- ¿Para qué sirve el cliente con `cliente_key = -1`? ¿Qué pasaría en los reportes sin él?
- ¿Qué protege el "cuadre" que se verifica al final de `pipeline.py`?

---

## Nivel 2: Modificar la transformación y la validación

### 2.1 Nueva ciudad
TecnoAndes abre una tienda en **Cartagena** (código `T07`). En los sistemas aparece como
`Cartagena`, `cartagena`, `CTG` y `Cartagena de Indias`.

- Modifica `scripts/generar_datos_fuente.py` para incluir la nueva tienda y regenera los datos.
- Haz que la ETL normalice todas las variantes a `Cartagena`.
- Agrega los casos a la prueba parametrizada `test_normalizar_ciudad_unifica_variantes`.

> Pista: el cambio en la ETL es de una línea por variante en `ALIAS_CIUDADES`.

### 2.2 Nueva regla de calidad: precio sospechoso
Un precio de venta menor al **50 %** del precio de lista, o mayor al **120 %**,
probablemente es un error de digitación.

- Agrega la regla en `validate.py` con el motivo `"Precio fuera del rango permitido"`.
- Para eso necesitarás el `precio_lista` de cada producto durante la validación.
  Decide cómo hacérselo llegar y justifica tu decisión.
- Agrega pruebas: un precio válido, uno muy bajo y uno muy alto.
- ¿Cuántos registros nuevos van a cuarentena con los datos actuales? ¿Por qué?

### 2.3 Nueva columna derivada: franja horaria
El área comercial quiere analizar ventas por franja: `Mañana` (6:00 a 11:59),
`Tarde` (12:00 a 17:59) y `Noche` (18:00 a 5:59).

- Crea una función `calcular_franja_horaria(hora: pd.Series) -> pd.Series` en `transform.py`.
- Agrega la columna `franja_horaria` a `fact_ventas` y a la vista `v_ventas`.
- Prueba los bordes: `05:59`, `06:00`, `11:59`, `12:00`, `17:59`, `18:00`.
- Responde con SQL: ¿qué franja vende más en el canal online? ¿Y en tiendas?

### 2.4 Segmentación de clientes
Agrega a `dim_cliente` la columna `segmento`, calculada según lo comprado en todo el
periodo: `Oro` (más de 20 millones), `Plata` (entre 5 y 20 millones), `Bronce` (menos de 5 millones).

- ¿En qué etapa calculas el segmento y por qué? (Ojo: necesitas las ventas ya validadas.)
- ¿Qué segmento le corresponde al cliente `-1`?

---

## Nivel 3: Agregar una fuente nueva

### 3.1 Devoluciones
El POS ahora exporta un archivo `devoluciones.csv` con estas columnas:

```
id_devolucion, id_transaccion, linea, fecha_devolucion, cantidad_devuelta, motivo
```

1. Modifica el generador para crear unas 60 devoluciones de ventas existentes. Incluye
   errores a propósito: devoluciones de ventas que no existen, cantidades devueltas
   mayores a las vendidas y fechas de devolución anteriores a la venta.
2. Extráelas en `extract.py` (agrégalas a `DatosCrudos` y a `Config.archivos`).
3. Transfórmalas y valídalas con sus propias reglas.
4. Crea la tabla de hechos `fact_devoluciones`, con claves hacia `dim_fecha` y `dim_producto`.
5. Haz que la carga sea idempotente.
6. Escribe una consulta de **ventas netas** (ventas − devoluciones) por producto.
7. Actualiza el cuadre en `pipeline.py` para que también controle las devoluciones.

---

## Nivel 4: Retos avanzados

### 4.1 Historia de clientes (SCD tipo 2)
Hoy, si un cliente se muda de Medellín a Cali, `dim_cliente` sobrescribe la ciudad
(SCD tipo 1), y **todas** sus compras antiguas parecen hechas por alguien de Cali.

Implementa SCD tipo 2:
- Agrega a `dim_cliente` las columnas `valido_desde`, `valido_hasta` y `es_actual`.
- Si llega un cliente con la ciudad cambiada, cierra la versión vieja y crea una nueva.
- La clave natural ya no es única en la tabla: ajusta el esquema y el upsert.
- Cada venta debe apuntar a la versión del cliente **vigente en la fecha de la venta**.
- Demuestra con una consulta que un cliente que se mudó tiene ventas asociadas a sus dos ciudades.

### 4.2 Carga incremental
Hoy la ETL procesa todos los archivos completos en cada ejecución.

- Agrega un argumento `--desde AAAA-MM-DD` para procesar solo ventas a partir de esa fecha.
- Alternativa: guarda una **marca de agua** (*watermark*) con la última fecha procesada
  en una tabla de control y úsala automáticamente en la siguiente ejecución.
- ¿Qué problema introduce la conversión UTC → Colombia en el borde de la ventana? ¿Cómo lo resuelves?

### 4.3 Cambiar el destino
Cambia SQLite por **DuckDB** o **PostgreSQL**.
- Idealmente, solo debería cambiar `load.py` y `config.py`. ¿Lo lograste? Si no, ¿qué
  partes del diseño te obligaron a tocar otros archivos?

### 4.4 Una fuente real
Reemplaza `tasas_cambio.csv` por la TRM oficial publicada en datos abiertos
(**datos.gov.co**), consultándola desde Python con `requests`.
- Maneja errores de red con reintentos.
- Guarda una copia de la respuesta cruda antes de transformarla. ¿Por qué es buena idea?

### 4.5 Orquestación
Programa la ETL para que corra todos los días a las 2:00 a. m.:
- Versión básica: `cron` (Linux/Mac) o el Programador de tareas (Windows).
- Versión avanzada: un DAG de **Apache Airflow** con tareas separadas para extraer,
  transformar, validar y cargar.

---

## Proyecto final sugerido

Diseña y construye **tu propia ETL** con datos públicos reales (por ejemplo, de
datos.gov.co), aplicando la misma estructura de este proyecto:

- Al menos **dos fuentes** con formatos distintos que haya que **integrar**.
- Al menos **cinco reglas de calidad** y una tabla de cuarentena.
- Un **modelo estrella** con al menos una tabla de hechos y tres dimensiones.
- Carga **idempotente**, registro de ejecuciones y **cuadre**.
- Pruebas automatizadas.
- Cinco preguntas de negocio respondidas con SQL.

### Rúbrica sugerida

| Criterio | Peso | Qué se evalúa |
|---|---|---|
| Funcionamiento | 30 % | La ETL corre de punta a punta, es idempotente y cuadra |
| Calidad de datos | 20 % | Problemas identificados, reglas claras, cuarentena útil |
| Calidad del código | 20 % | Funciones pequeñas con nombres claros, separación E/T/L, sin valores "quemados" |
| Pruebas | 15 % | Cubren las transformaciones y las reglas importantes, y pasan |
| Modelo y análisis | 15 % | Modelo estrella bien justificado y preguntas de negocio con valor |
