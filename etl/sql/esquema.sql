-- =====================================================================
-- Data warehouse de ventas de TecnoAndes: modelo ESTRELLA
--
--                     dim_fecha
--                         │
--     dim_cliente ── fact_ventas ── dim_producto
--
-- Todas las sentencias usan IF NOT EXISTS: el script se puede ejecutar
-- muchas veces sin error (idempotente).
-- =====================================================================

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------
-- Control de ejecuciones de la ETL (auditoría)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS etl_ejecuciones (
    ejecucion_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    inicio            TEXT    NOT NULL,
    fin               TEXT,
    estado            TEXT    NOT NULL CHECK (estado IN ('EN_CURSO', 'EXITOSA', 'FALLIDA')),
    lineas_extraidas  INTEGER,
    lineas_excluidas  INTEGER,   -- duplicadas, de prueba, pedidos cancelados
    lineas_rechazadas INTEGER,   -- fallaron validación -> cuarentena
    lineas_cargadas   INTEGER,
    mensaje           TEXT
);

-- ---------------------------------------------------------------------
-- Dimensiones
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dim_fecha (
    fecha_key        INTEGER PRIMARY KEY,          -- AAAAMMDD, p. ej. 20261115
    fecha            TEXT    NOT NULL UNIQUE,      -- '2026-11-15'
    anio             INTEGER NOT NULL,
    trimestre        INTEGER NOT NULL,
    mes              INTEGER NOT NULL,
    nombre_mes       TEXT    NOT NULL,
    dia_mes          INTEGER NOT NULL,
    dia_semana       INTEGER NOT NULL,             -- 1 = lunes ... 7 = domingo
    nombre_dia       TEXT    NOT NULL,
    es_fin_de_semana INTEGER NOT NULL CHECK (es_fin_de_semana IN (0, 1))
);

CREATE TABLE IF NOT EXISTS dim_producto (
    producto_key   INTEGER PRIMARY KEY AUTOINCREMENT,  -- clave sustituta (interna)
    codigo         TEXT    NOT NULL UNIQUE,            -- clave natural (del ERP)
    nombre         TEXT    NOT NULL,
    categoria      TEXT,
    precio_lista   REAL,
    costo_unitario REAL    NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_cliente (
    cliente_key    INTEGER PRIMARY KEY AUTOINCREMENT,  -- clave sustituta (interna)
    documento      TEXT    NOT NULL UNIQUE,            -- clave natural (del CRM)
    nombre         TEXT,
    email          TEXT,
    ciudad         TEXT,
    actualizado_crm TEXT
);

-- "Miembro desconocido": las ventas sin cliente apuntan aquí en vez de
-- quedar con NULL. Así los JOIN no pierden filas y los reportes cuadran.
INSERT OR IGNORE INTO dim_cliente (cliente_key, documento, nombre)
VALUES (-1, 'N/A', 'Cliente no identificado');

-- ---------------------------------------------------------------------
-- Tabla de hechos: una fila por LÍNEA de venta (el "grano")
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS fact_ventas (
    venta_key                INTEGER PRIMARY KEY AUTOINCREMENT,
    origen                   TEXT    NOT NULL,     -- 'POS' o 'WEB'
    id_transaccion           TEXT    NOT NULL,
    linea                    INTEGER NOT NULL,
    fecha_key                INTEGER NOT NULL REFERENCES dim_fecha (fecha_key),
    cliente_key              INTEGER NOT NULL REFERENCES dim_cliente (cliente_key),
    producto_key             INTEGER NOT NULL REFERENCES dim_producto (producto_key),
    canal                    TEXT    NOT NULL,
    ciudad                   TEXT,
    hora                     TEXT,
    cantidad                 INTEGER NOT NULL CHECK (cantidad > 0),
    moneda_original          TEXT    NOT NULL,
    precio_unitario_original REAL    NOT NULL,
    trm_aplicada             REAL    NOT NULL,
    precio_unitario_cop      REAL    NOT NULL,
    monto_cop                REAL    NOT NULL,
    costo_cop                REAL    NOT NULL,
    margen_cop               REAL    NOT NULL,
    ejecucion_id             INTEGER NOT NULL REFERENCES etl_ejecuciones (ejecucion_id),
    -- La clave natural impide duplicar una venta si la ETL corre dos veces
    UNIQUE (origen, id_transaccion, linea)
);

CREATE INDEX IF NOT EXISTS ix_fact_ventas_fecha    ON fact_ventas (fecha_key);
CREATE INDEX IF NOT EXISTS ix_fact_ventas_producto ON fact_ventas (producto_key);
CREATE INDEX IF NOT EXISTS ix_fact_ventas_cliente  ON fact_ventas (cliente_key);

-- ---------------------------------------------------------------------
-- Cuarentena: registros que no pasaron la validación, con el motivo
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS cuarentena_ventas (
    cuarentena_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    ejecucion_id   INTEGER NOT NULL REFERENCES etl_ejecuciones (ejecucion_id),
    origen         TEXT,
    id_transaccion TEXT,
    linea          INTEGER,
    motivo         TEXT    NOT NULL,
    registro_json  TEXT    NOT NULL   -- la fila completa, para poder revisarla
);

-- La cuarentena es un HISTORIAL: cada ejecución deja sus rechazos.
-- Esta vista muestra solo los de la última ejecución exitosa.
CREATE VIEW IF NOT EXISTS v_cuarentena_actual AS
SELECT *
FROM cuarentena_ventas
WHERE ejecucion_id = (SELECT MAX(ejecucion_id) FROM etl_ejecuciones WHERE estado = 'EXITOSA');

-- ---------------------------------------------------------------------
-- Vista "plana" lista para Excel / Power BI / clase
-- ---------------------------------------------------------------------
CREATE VIEW IF NOT EXISTS v_ventas AS
SELECT
    f.origen,
    f.id_transaccion,
    f.linea,
    d.fecha,
    d.anio,
    d.mes,
    d.nombre_mes,
    d.nombre_dia,
    d.es_fin_de_semana,
    f.hora,
    f.canal,
    f.ciudad,
    c.documento   AS documento_cliente,
    c.nombre      AS cliente,
    c.ciudad      AS ciudad_cliente,
    p.codigo      AS codigo_producto,
    p.nombre      AS producto,
    p.categoria,
    f.cantidad,
    f.moneda_original,
    f.precio_unitario_original,
    f.trm_aplicada,
    f.precio_unitario_cop,
    f.monto_cop,
    f.costo_cop,
    f.margen_cop
FROM fact_ventas f
JOIN dim_fecha    d ON d.fecha_key    = f.fecha_key
JOIN dim_cliente  c ON c.cliente_key  = f.cliente_key
JOIN dim_producto p ON p.producto_key = f.producto_key;
