-- =====================================================================
-- Consultas analíticas (OLAP) sobre el warehouse que dejó la ETL.
-- Ejecútalas con:  python scripts/consultar.py
-- o ábrelas en DB Browser for SQLite / DBeaver.
-- =====================================================================

-- 1. Ventas y margen por canal
SELECT canal,
       COUNT(*)                         AS lineas,
       ROUND(SUM(monto_cop))            AS ventas_cop,
       ROUND(SUM(margen_cop))           AS margen_cop,
       ROUND(100.0 * SUM(margen_cop) / SUM(monto_cop), 1) AS margen_pct
FROM fact_ventas
GROUP BY canal
ORDER BY ventas_cop DESC;

-- 2. Top 5 productos por margen (roll-up por producto)
SELECT p.nombre, p.categoria,
       SUM(f.cantidad)          AS unidades,
       ROUND(SUM(f.margen_cop)) AS margen_cop
FROM fact_ventas f
JOIN dim_producto p ON p.producto_key = f.producto_key
GROUP BY p.nombre, p.categoria
ORDER BY margen_cop DESC
LIMIT 5;

-- 3. Ventas por ciudad y categoría (dice: dos dimensiones a la vez)
SELECT f.ciudad, p.categoria, ROUND(SUM(f.monto_cop)) AS ventas_cop
FROM fact_ventas f
JOIN dim_producto p ON p.producto_key = f.producto_key
GROUP BY f.ciudad, p.categoria
ORDER BY f.ciudad, ventas_cop DESC;

-- 4. ¿Se vende más entre semana o en fin de semana? (promedio diario)
SELECT CASE d.es_fin_de_semana WHEN 1 THEN 'Fin de semana' ELSE 'Entre semana' END AS tipo_dia,
       COUNT(DISTINCT d.fecha_key)                                  AS dias,
       ROUND(SUM(f.monto_cop) / COUNT(DISTINCT d.fecha_key))        AS venta_promedio_diaria
FROM fact_ventas f
JOIN dim_fecha d ON d.fecha_key = f.fecha_key
GROUP BY tipo_dia;

-- 5. Clientes que compraron en LOS DOS canales (gracias a la integración por correo)
SELECT c.nombre, c.ciudad,
       COUNT(DISTINCT f.canal)  AS canales,
       ROUND(SUM(f.monto_cop))  AS total_cop
FROM fact_ventas f
JOIN dim_cliente c ON c.cliente_key = f.cliente_key
WHERE f.cliente_key <> -1
GROUP BY c.cliente_key
HAVING COUNT(DISTINCT f.canal) = 2
ORDER BY total_cop DESC
LIMIT 10;

-- 6. Calidad de datos: rechazos de la última ejecución por motivo
SELECT motivo, COUNT(*) AS registros
FROM v_cuarentena_actual
GROUP BY motivo
ORDER BY registros DESC;

-- 7. Historial de ejecuciones de la ETL
SELECT ejecucion_id, inicio, estado, lineas_extraidas, lineas_excluidas,
       lineas_rechazadas, lineas_cargadas
FROM etl_ejecuciones
ORDER BY ejecucion_id DESC;
