-- =============================================================================
-- Vistas de análisis — reconstruyen las hojas del libro de Excel original
-- =============================================================================

-- Detalle completo desnormalizado (hoja "Detalle Prov. (lectura)").
CREATE VIEW v_detalle AS
SELECT
    l.linea_id,
    p.producto_id,
    p.nombre            AS producto,
    m.nombre            AS metodo,
    pr.nombre           AS proveedor,
    f.nombre            AS fuente,
    l.descripcion_original,
    oc.numero           AS no_oc,
    oc.fecha,
    l.cantidad,
    u.nombre            AS unidad,
    l.precio_unitario,
    l.importe
FROM linea_oc l
JOIN orden_compra oc ON oc.orden_compra_id = l.orden_compra_id
JOIN producto p      ON p.producto_id = l.producto_id
JOIN metodo_emparejamiento m ON m.metodo_id = p.metodo_id
JOIN proveedor pr    ON pr.proveedor_id = oc.proveedor_id
JOIN fuente f        ON f.fuente_id = oc.fuente_id
JOIN unidad u        ON u.unidad_id = l.unidad_id;

-- Resumen por producto (hoja "Productos (Resumen)"):
-- líneas y rango de precio unitario por fuente, más el comparativo global.
CREATE VIEW v_resumen_producto AS
SELECT
    p.producto_id,
    p.nombre                                            AS producto,
    m.nombre                                            AS metodo,
    p.confianza_pct,
    COUNT(*) FILTER (WHERE f.nombre = 'KEIRA')          AS lineas_keira,
    COUNT(*) FILTER (WHERE f.nombre = 'RBTEC')          AS lineas_rbtec,
    MIN(l.precio_unitario) FILTER (WHERE f.nombre = 'KEIRA') AS pu_min_keira,
    MAX(l.precio_unitario) FILTER (WHERE f.nombre = 'KEIRA') AS pu_max_keira,
    MIN(l.precio_unitario) FILTER (WHERE f.nombre = 'RBTEC') AS pu_min_rbtec,
    MAX(l.precio_unitario) FILTER (WHERE f.nombre = 'RBTEC') AS pu_max_rbtec,
    MIN(l.precio_unitario)                              AS pu_min,
    MAX(l.precio_unitario)                              AS pu_max,
    ROUND(AVG(l.precio_unitario), 2)                    AS pu_prom,
    ROUND(MAX(l.precio_unitario) / NULLIF(MIN(l.precio_unitario), 0), 1) AS delta_max_min
FROM producto p
JOIN metodo_emparejamiento m ON m.metodo_id = p.metodo_id
LEFT JOIN linea_oc l ON l.producto_id = p.producto_id
LEFT JOIN orden_compra oc ON oc.orden_compra_id = l.orden_compra_id
LEFT JOIN fuente f ON f.fuente_id = oc.fuente_id
GROUP BY p.producto_id;

-- Diferencia de precio promedio KEIRA vs RBTEC por producto
-- (columnas L-N de "Detalle Prov. (lectura)").
CREATE VIEW v_diferencia_fuentes AS
SELECT
    producto_id,
    producto,
    metodo,
    lineas_keira,
    lineas_rbtec,
    ROUND((pu_min_keira + pu_max_keira) / 2.0, 2)  AS rango_medio_keira,
    ROUND((pu_min_rbtec + pu_max_rbtec) / 2.0, 2)  AS rango_medio_rbtec,
    (SELECT ROUND(AVG(l.precio_unitario), 2)
       FROM linea_oc l
       JOIN orden_compra oc ON oc.orden_compra_id = l.orden_compra_id
       JOIN fuente f ON f.fuente_id = oc.fuente_id
      WHERE l.producto_id = r.producto_id AND f.nombre = 'KEIRA') AS prom_pu_keira,
    (SELECT ROUND(AVG(l.precio_unitario), 2)
       FROM linea_oc l
       JOIN orden_compra oc ON oc.orden_compra_id = l.orden_compra_id
       JOIN fuente f ON f.fuente_id = oc.fuente_id
      WHERE l.producto_id = r.producto_id AND f.nombre = 'RBTEC') AS prom_pu_rbtec
FROM v_resumen_producto r;

-- Comparación de precio unitario promedio por proveedor para cada producto
-- (hoja "Comparar PU x Proveedor", en formato largo en vez de pivote).
CREATE VIEW v_pu_por_proveedor AS
SELECT
    d.producto_id,
    d.producto,
    d.metodo,
    d.unidad,
    d.proveedor,
    ROUND(AVG(d.precio_unitario), 2)    AS pu_promedio,
    MIN(d.precio_unitario)              AS pu_min,
    MAX(d.precio_unitario)              AS pu_max,
    COUNT(*)                            AS lineas
FROM v_detalle d
GROUP BY d.producto_id, d.unidad, d.proveedor;

-- Mejor proveedor (PU promedio más bajo) por producto, con el ahorro
-- potencial frente al más caro.
CREATE VIEW v_mejor_proveedor AS
SELECT
    producto_id,
    producto,
    unidad,
    MIN(pu_promedio)                    AS pu_mejor,
    MAX(pu_promedio)                    AS pu_peor,
    (SELECT proveedor FROM v_pu_por_proveedor x
      WHERE x.producto_id = v.producto_id AND x.unidad = v.unidad
      ORDER BY x.pu_promedio ASC LIMIT 1) AS proveedor_mejor,
    ROUND(1.0 - MIN(pu_promedio) / NULLIF(MAX(pu_promedio), 0), 3) AS ahorro_pct,
    COUNT(DISTINCT proveedor)           AS proveedores
FROM v_pu_por_proveedor v
GROUP BY producto_id, unidad
HAVING COUNT(DISTINCT proveedor) > 1;

-- Proveedores presentes en ambas fuentes con los totales de los archivos
-- completos (hoja "Proveedores comunes"). Se apoya en total_proveedor_fuente
-- porque esos totales abarcan compras fuera de los productos emparejados.
CREATE VIEW v_proveedores_comunes AS
SELECT
    pr.proveedor_id,
    pr.nombre                                           AS proveedor,
    SUM(t.lineas)  FILTER (WHERE f.nombre = 'KEIRA')    AS lineas_keira,
    SUM(t.lineas)  FILTER (WHERE f.nombre = 'RBTEC')    AS lineas_rbtec,
    SUM(t.importe) FILTER (WHERE f.nombre = 'KEIRA')    AS importe_keira,
    SUM(t.importe) FILTER (WHERE f.nombre = 'RBTEC')    AS importe_rbtec,
    ROUND(SUM(t.importe), 2)                            AS importe_total
FROM proveedor pr
JOIN total_proveedor_fuente t ON t.proveedor_id = pr.proveedor_id
JOIN fuente f ON f.fuente_id = t.fuente_id
GROUP BY pr.proveedor_id
HAVING COUNT(DISTINCT f.nombre) = 2
ORDER BY importe_total DESC;

-- Variante derivada solo de las líneas emparejadas (lo que sí está en
-- linea_oc): útil para comparar contra los totales de archivo completo.
CREATE VIEW v_proveedores_comunes_emparejado AS
SELECT
    pr.proveedor_id,
    pr.nombre                                           AS proveedor,
    COUNT(*) FILTER (WHERE f.nombre = 'KEIRA')          AS lineas_keira,
    COUNT(*) FILTER (WHERE f.nombre = 'RBTEC')          AS lineas_rbtec,
    ROUND(SUM(l.importe) FILTER (WHERE f.nombre = 'KEIRA'), 2) AS importe_keira,
    ROUND(SUM(l.importe) FILTER (WHERE f.nombre = 'RBTEC'), 2) AS importe_rbtec,
    ROUND(SUM(l.importe), 2)                            AS importe_total
FROM proveedor pr
JOIN orden_compra oc ON oc.proveedor_id = pr.proveedor_id
JOIN fuente f        ON f.fuente_id = oc.fuente_id
JOIN linea_oc l      ON l.orden_compra_id = oc.orden_compra_id
GROUP BY pr.proveedor_id
HAVING COUNT(DISTINCT f.nombre) = 2
ORDER BY importe_total DESC;

-- KPIs generales (hoja "Dashboard").
CREATE VIEW v_kpi AS
SELECT
    (SELECT COUNT(*) FROM producto)                          AS productos_emparejados,
    (SELECT COUNT(*) FROM proveedor)                         AS proveedores,
    (SELECT COUNT(*) FROM orden_compra)                      AS ordenes_compra,
    (SELECT COUNT(*) FROM linea_oc)                          AS lineas,
    (SELECT ROUND(SUM(l.importe), 2) FROM linea_oc l
       JOIN orden_compra oc ON oc.orden_compra_id = l.orden_compra_id
       JOIN fuente f ON f.fuente_id = oc.fuente_id
      WHERE f.nombre = 'KEIRA')                              AS importe_keira,
    (SELECT ROUND(SUM(l.importe), 2) FROM linea_oc l
       JOIN orden_compra oc ON oc.orden_compra_id = l.orden_compra_id
       JOIN fuente f ON f.fuente_id = oc.fuente_id
      WHERE f.nombre = 'RBTEC')                              AS importe_rbtec,
    (SELECT MIN(fecha) FROM orden_compra)                    AS fecha_min,
    (SELECT MAX(fecha) FROM orden_compra)                    AS fecha_max,
    (SELECT COUNT(*) FROM (
        SELECT MAX(precio_unitario) / MIN(precio_unitario) AS razon
        FROM linea_oc GROUP BY producto_id)
      WHERE razon >= 3)                                      AS productos_gap_3x,
    (SELECT COUNT(*) FROM v_proveedores_comunes)             AS proveedores_comunes;

-- Conteo de productos por método de emparejamiento (hoja "_data").
CREATE VIEW v_productos_por_metodo AS
SELECT m.nombre AS metodo, COUNT(*) AS productos
FROM producto p
JOIN metodo_emparejamiento m ON m.metodo_id = p.metodo_id
GROUP BY m.metodo_id
ORDER BY productos DESC;
