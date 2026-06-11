-- =============================================================================
-- Comparativo de compras KEIRA vs RBTEC — Esquema normalizado (SQLite)
-- =============================================================================
-- Modelo en 3FN. El hecho central es linea_oc (cada renglón de una orden de
-- compra). Todo lo demás del libro de Excel (resúmenes, comparativos,
-- dashboard) se reconstruye con las vistas de sql/views.sql.
-- =============================================================================

PRAGMA foreign_keys = ON;

-- Origen de los datos: cada archivo/empresa comparada (KEIRA, RBTEC).
CREATE TABLE fuente (
    fuente_id   INTEGER PRIMARY KEY,
    nombre      TEXT NOT NULL UNIQUE
);

-- Cómo se emparejó cada producto entre los dos archivos
-- (Exacto, Similitud alta, Similitud (desc. distinta), Código de producto).
CREATE TABLE metodo_emparejamiento (
    metodo_id   INTEGER PRIMARY KEY,
    nombre      TEXT NOT NULL UNIQUE
);

CREATE TABLE proveedor (
    proveedor_id    INTEGER PRIMARY KEY,
    nombre          TEXT NOT NULL UNIQUE
);

CREATE TABLE unidad (
    unidad_id   INTEGER PRIMARY KEY,
    nombre      TEXT NOT NULL UNIQUE
);

-- Catálogo de productos ya emparejados entre KEIRA y RBTEC.
-- nombre es la descripción canónica del match; las descripciones tal cual
-- aparecen en cada archivo se conservan para auditoría del emparejamiento.
CREATE TABLE producto (
    producto_id         INTEGER PRIMARY KEY,
    nombre              TEXT NOT NULL UNIQUE,
    metodo_id           INTEGER NOT NULL REFERENCES metodo_emparejamiento(metodo_id),
    confianza_pct       REAL NOT NULL CHECK (confianza_pct BETWEEN 0 AND 100),
    descripcion_keira   TEXT,
    descripcion_rbtec   TEXT
);

-- Una orden de compra pertenece a una fuente y a un proveedor y tiene una
-- sola fecha (verificado contra los datos: 318 OC, sin conflictos).
CREATE TABLE orden_compra (
    orden_compra_id INTEGER PRIMARY KEY,
    numero          TEXT NOT NULL,
    fuente_id       INTEGER NOT NULL REFERENCES fuente(fuente_id),
    proveedor_id    INTEGER NOT NULL REFERENCES proveedor(proveedor_id),
    fecha           TEXT NOT NULL CHECK (fecha GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    UNIQUE (fuente_id, numero)
);

-- Tabla de hechos: cada renglón comprado.
-- descripcion_original es el texto literal del archivo fuente (puede diferir
-- del nombre canónico del producto cuando el match no fue exacto).
-- importe se conserva tal cual viene del archivo (no siempre es exactamente
-- cantidad * precio_unitario por redondeos del origen).
CREATE TABLE linea_oc (
    linea_id        INTEGER PRIMARY KEY,
    orden_compra_id INTEGER NOT NULL REFERENCES orden_compra(orden_compra_id),
    producto_id     INTEGER NOT NULL REFERENCES producto(producto_id),
    descripcion_original TEXT NOT NULL,
    cantidad        REAL NOT NULL CHECK (cantidad > 0),
    unidad_id       INTEGER NOT NULL REFERENCES unidad(unidad_id),
    precio_unitario REAL NOT NULL CHECK (precio_unitario >= 0),
    importe         REAL NOT NULL CHECK (importe >= 0)
);

-- Totales por proveedor calculados sobre los archivos COMPLETOS de origen
-- (hoja "Proveedores comunes"). Se almacenan como datos propios porque NO son
-- derivables de linea_oc: el detalle solo incluye líneas de productos
-- emparejados, mientras que estos totales abarcan todas las compras.
CREATE TABLE total_proveedor_fuente (
    proveedor_id    INTEGER NOT NULL REFERENCES proveedor(proveedor_id),
    fuente_id       INTEGER NOT NULL REFERENCES fuente(fuente_id),
    lineas          INTEGER NOT NULL CHECK (lineas >= 0),
    importe         REAL NOT NULL CHECK (importe >= 0),
    PRIMARY KEY (proveedor_id, fuente_id)
);

CREATE INDEX idx_linea_oc_producto  ON linea_oc(producto_id);
CREATE INDEX idx_linea_oc_orden     ON linea_oc(orden_compra_id);
CREATE INDEX idx_orden_proveedor    ON orden_compra(proveedor_id);
CREATE INDEX idx_orden_fecha        ON orden_compra(fecha);
CREATE INDEX idx_orden_fuente       ON orden_compra(fuente_id);
