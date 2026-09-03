# Base de datos — Comparativo de compras KEIRA vs RBTEC

> Este repositorio también contiene el **generador de REPMED** (reportes de
> aforo de pozos a partir del export del SAF-900) en la carpeta
> [`repmed/`](repmed/README.md).

Base de datos SQLite normalizada (3FN) construida a partir del libro
`Comparativo_KEIRA_vs_RBTEC.xlsx`. El Excel mezcla datos crudos con hojas de
análisis; aquí los datos viven una sola vez en tablas normalizadas y todas las
hojas de análisis se reconstruyen con vistas SQL.

## Estructura del proyecto

```
data/   Comparativo_KEIRA_vs_RBTEC.xlsx   ← libro de origen
sql/    schema.sql                         ← tablas, llaves, índices
        views.sql                          ← vistas de análisis
etl/    cargar.py                          ← carga del Excel a SQLite
db/     comparativo.sqlite                 ← base generada (lista para usar)
```

## Modelo de datos

```mermaid
erDiagram
    fuente ||--o{ orden_compra : emite
    proveedor ||--o{ orden_compra : surte
    orden_compra ||--o{ linea_oc : contiene
    producto ||--o{ linea_oc : "se compra en"
    unidad ||--o{ linea_oc : "se mide en"
    metodo_emparejamiento ||--o{ producto : clasifica
    proveedor ||--o{ total_proveedor_fuente : totaliza
    fuente ||--o{ total_proveedor_fuente : totaliza

    producto {
        int producto_id PK
        text nombre UK
        int metodo_id FK
        real confianza_pct
        text descripcion_keira
        text descripcion_rbtec
    }
    orden_compra {
        int orden_compra_id PK
        text numero
        int fuente_id FK
        int proveedor_id FK
        text fecha
    }
    linea_oc {
        int linea_id PK
        int orden_compra_id FK
        int producto_id FK
        text descripcion_original
        real cantidad
        int unidad_id FK
        real precio_unitario
        real importe
    }
    total_proveedor_fuente {
        int proveedor_id PK_FK
        int fuente_id PK_FK
        int lineas
        real importe
    }
```

- **`linea_oc`** es la tabla de hechos: cada renglón comprado (3,330 líneas).
- **`producto`** es el catálogo de productos ya emparejados entre los dos
  archivos (1,107), con el método y la confianza del emparejamiento y las
  descripciones tal cual en cada archivo.
- **`orden_compra`** (318) pertenece a una fuente (KEIRA o RBTEC) y a un
  proveedor, con `UNIQUE (fuente_id, numero)`.
- **`total_proveedor_fuente`** guarda los totales por proveedor de los
  archivos *completos* (hoja "Proveedores comunes"). Se almacena aparte porque
  abarca compras que no están en el detalle de productos emparejados, por lo
  que no es derivable de `linea_oc`.

## Vistas (equivalencia con las hojas del Excel)

| Vista | Hoja original |
|---|---|
| `v_detalle` | Detalle por OC / Detalle Prov. |
| `v_resumen_producto` | Productos (Resumen) |
| `v_diferencia_fuentes` | Diferencia prom. KEIRA vs RBTEC por producto |
| `v_pu_por_proveedor` | Comparar PU x Proveedor (formato largo) |
| `v_mejor_proveedor` | Mejor precio por producto y ahorro potencial |
| `v_proveedores_comunes` | Proveedores comunes |
| `v_proveedores_comunes_emparejado` | Variante solo con líneas emparejadas |
| `v_kpi` | Dashboard (tarjetas de indicadores) |
| `v_productos_por_metodo` | _data (distribución por método) |

## Uso

Regenerar la base desde el Excel:

```bash
pip install openpyxl
python3 etl/cargar.py data/Comparativo_KEIRA_vs_RBTEC.xlsx -o db/comparativo.sqlite
```

El ETL valida al final que los conteos por producto y los proveedores comunes
coincidan exactamente con el libro de origen, y termina con error si algo no
cuadra.

Consultas de ejemplo:

```sql
-- ¿Dónde está el mayor ahorro potencial cambiando de proveedor?
SELECT producto, proveedor_mejor, pu_mejor, pu_peor, ahorro_pct
FROM v_mejor_proveedor
ORDER BY (pu_peor - pu_mejor) DESC
LIMIT 10;

-- Productos donde RBTEC paga en promedio más caro que KEIRA
SELECT producto, prom_pu_keira, prom_pu_rbtec,
       ROUND(prom_pu_rbtec - prom_pu_keira, 2) AS sobreprecio
FROM v_diferencia_fuentes
WHERE prom_pu_rbtec > prom_pu_keira
ORDER BY sobreprecio DESC;

-- Gasto mensual por fuente
SELECT substr(oc.fecha, 1, 7) AS mes, f.nombre AS fuente,
       ROUND(SUM(l.importe), 2) AS importe
FROM linea_oc l
JOIN orden_compra oc USING (orden_compra_id)
JOIN fuente f USING (fuente_id)
GROUP BY mes, fuente
ORDER BY mes;
```

## Decisiones de diseño y limpieza de datos

- **Nombres truncados en el origen.** En la hoja de detalle, "Producto
  (match)" está cortado a 120 caracteres. El ETL alinea los grupos de detalle
  con el catálogo (que sí tiene el nombre completo) de forma secuencial y
  valida prefijo + método. Tres manómetros que solo difieren después del
  carácter 120 quedan fusionados en el origen; el ETL los reparte usando las
  líneas esperadas por producto y fuente del propio resumen.
- **Importes tal cual.** `importe` se conserva como viene del archivo (no
  siempre es exactamente `cantidad × precio_unitario` por redondeos del
  origen).
- **Fechas ISO** (`YYYY-MM-DD`) con `CHECK` de formato; rango 2025-05-02 a
  2026-05-25.
- **Llaves foráneas + `CHECK`s** en cantidades, precios y porcentajes;
  índices en las columnas de unión y filtrado habituales.
