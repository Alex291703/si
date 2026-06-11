#!/usr/bin/env python3
"""ETL: carga el libro Comparativo_KEIRA_vs_RBTEC.xlsx a una base SQLite.

Fuentes de verdad dentro del libro:
  - "Productos (Resumen)"        -> catálogo de productos emparejados.
  - "Detalle Prov. (lectura)"    -> líneas de OC (hecho central).

El resto de las hojas (Dashboard, comparativos, proveedores comunes) son
derivadas y se reconstruyen con las vistas de sql/views.sql.

Detalle importante: la columna "Producto (match)" de la hoja de detalle está
truncada a 120 caracteres, mientras que el catálogo conserva el nombre
completo (hasta 200). Como ambos están en el mismo orden, los grupos de
detalle se alinean secuencialmente con el catálogo y se valida que el nombre
truncado sea prefijo del nombre completo y que el método coincida.

Uso:
    python3 etl/cargar.py data/Comparativo_KEIRA_vs_RBTEC.xlsx -o db/comparativo.sqlite
"""

import argparse
import sqlite3
import sys
from pathlib import Path

import openpyxl

RAIZ = Path(__file__).resolve().parent.parent


def leer_libro(ruta_xlsx):
    wb = openpyxl.load_workbook(ruta_xlsx, data_only=True, read_only=True)

    resumen = [
        r for r in wb["Productos (Resumen)"].iter_rows(min_row=2, values_only=True)
        if r[1] not in (None, "")
    ]

    # Forward-fill de producto/método y agrupación: cada celda no vacía en la
    # columna A abre un nuevo grupo de líneas para un producto.
    grupos = []
    for r in wb["Detalle Prov. (lectura)"].iter_rows(min_row=2, values_only=True):
        if r[3] in (None, ""):  # sin archivo => fila vacía
            continue
        if r[0] not in (None, ""):
            grupos.append({"nombre": r[0], "metodo": r[1], "lineas": []})
        grupos[-1]["lineas"].append(r)

    comunes = [
        r for r in wb["Proveedores comunes"].iter_rows(min_row=2, values_only=True)
        if r[1] not in (None, "")
    ]
    return resumen, grupos, comunes


def alinear(resumen, grupos):
    """Asigna a cada grupo de detalle sus filas del catálogo, en orden.

    Caso especial: si el nombre truncado del grupo es prefijo de varias filas
    consecutivas del catálogo (productos que solo difieren después del
    carácter 120), el grupo cubre todas esas filas y sus líneas se repartirán
    después según las líneas esperadas por producto y fuente.
    """
    ri = 0
    for g in grupos:
        while ri < len(resumen):
            fila = resumen[ri]
            ri += 1
            if fila[1] == g["nombre"] or fila[1].startswith(g["nombre"]):
                if g["metodo"] != fila[2]:
                    raise ValueError(
                        f"Método no coincide para {g['nombre'][:60]!r}: "
                        f"{g['metodo']!r} vs {fila[2]!r}"
                    )
                filas = [fila]
                # ¿Cubre el grupo más filas consecutivas con el mismo prefijo?
                esperadas = int(fila[6] or 0) + int(fila[7] or 0)
                while (esperadas < len(g["lineas"]) and ri < len(resumen)
                       and resumen[ri][1].startswith(g["nombre"])):
                    filas.append(resumen[ri])
                    esperadas += int(resumen[ri][6] or 0) + int(resumen[ri][7] or 0)
                    ri += 1
                if esperadas != len(g["lineas"]):
                    raise ValueError(
                        f"Líneas no cuadran para {g['nombre'][:60]!r}: "
                        f"esperadas {esperadas}, reales {len(g['lineas'])}"
                    )
                g["resumen"] = filas
                break
        else:
            raise ValueError(f"Grupo sin fila de catálogo: {g['nombre'][:80]!r}")


def crear_bd(ruta_db):
    ruta_db = Path(ruta_db)
    ruta_db.parent.mkdir(parents=True, exist_ok=True)
    if ruta_db.exists():
        ruta_db.unlink()
    con = sqlite3.connect(ruta_db)
    con.executescript((RAIZ / "sql" / "schema.sql").read_text(encoding="utf-8"))
    con.executescript((RAIZ / "sql" / "views.sql").read_text(encoding="utf-8"))
    return con


def cargar(con, resumen, grupos, comunes):
    cur = con.cursor()

    def id_catalogo(tabla, columna_id, nombre, cache={}):
        clave = (tabla, nombre)
        if clave not in cache:
            cur.execute(f"INSERT OR IGNORE INTO {tabla} (nombre) VALUES (?)", (nombre,))
            cur.execute(f"SELECT {columna_id} FROM {tabla} WHERE nombre = ?", (nombre,))
            cache[clave] = cur.fetchone()[0]
        return cache[clave]

    # Catálogo de productos (incluye los que no tienen líneas de detalle).
    producto_ids = {}
    for fila in resumen:
        metodo_id = id_catalogo("metodo_emparejamiento", "metodo_id", fila[2])
        cur.execute(
            "INSERT INTO producto (nombre, metodo_id, confianza_pct,"
            " descripcion_keira, descripcion_rbtec) VALUES (?, ?, ?, ?, ?)",
            (fila[1], metodo_id, float(fila[3]), fila[4], fila[5]),
        )
        producto_ids[fila[1]] = cur.lastrowid

    # Órdenes de compra y líneas.
    oc_ids = {}
    for g in grupos:
        for producto_id, r in repartir_lineas(g, producto_ids):
            proveedor, fuente = r[2], r[3]
            descripcion, no_oc, fecha = r[4], r[5], str(r[6])
            cantidad, unidad, pu, importe = r[7], r[8], r[9], r[10]

            fuente_id = id_catalogo("fuente", "fuente_id", fuente)
            clave_oc = (fuente_id, no_oc)
            if clave_oc not in oc_ids:
                proveedor_id = id_catalogo("proveedor", "proveedor_id", proveedor)
                cur.execute(
                    "INSERT INTO orden_compra (numero, fuente_id, proveedor_id, fecha)"
                    " VALUES (?, ?, ?, ?)",
                    (no_oc, fuente_id, proveedor_id, fecha),
                )
                oc_ids[clave_oc] = cur.lastrowid

            cur.execute(
                "INSERT INTO linea_oc (orden_compra_id, producto_id,"
                " descripcion_original, cantidad, unidad_id, precio_unitario, importe)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    oc_ids[clave_oc],
                    producto_id,
                    descripcion,
                    float(cantidad),
                    id_catalogo("unidad", "unidad_id", unidad),
                    float(pu),
                    float(importe),
                ),
            )

    # Totales por proveedor sobre los archivos completos (hoja
    # "Proveedores comunes"): columnas = #, proveedor, líneas KEIRA,
    # líneas RBTEC, importe KEIRA, importe RBTEC, importe total.
    for fila in comunes:
        proveedor_id = id_catalogo("proveedor", "proveedor_id", fila[1])
        for fuente, lineas, importe in (
            ("KEIRA", fila[2], fila[4]),
            ("RBTEC", fila[3], fila[5]),
        ):
            cur.execute(
                "INSERT INTO total_proveedor_fuente"
                " (proveedor_id, fuente_id, lineas, importe) VALUES (?, ?, ?, ?)",
                (proveedor_id, id_catalogo("fuente", "fuente_id", fuente),
                 int(lineas), float(importe)),
            )
    con.commit()


def repartir_lineas(grupo, producto_ids):
    """Asigna cada línea del grupo a su producto del catálogo.

    Para grupos normales (una fila de catálogo) todas las líneas van al mismo
    producto. Para grupos ambiguos por truncamiento (varias filas), las líneas
    se reparten por fuente según las líneas esperadas de cada producto
    (columnas "Líneas KEIRA"/"Líneas RBTEC" del resumen), respetando el orden.
    """
    filas = grupo["resumen"]
    if len(filas) == 1:
        pid = producto_ids[filas[0][1]]
        return [(pid, r) for r in grupo["lineas"]]

    colas = {"KEIRA": [], "RBTEC": []}
    for r in grupo["lineas"]:
        colas[r[3]].append(r)
    asignacion = []
    for fila in filas:
        pid = producto_ids[fila[1]]
        for fuente, col_esp in (("KEIRA", 6), ("RBTEC", 7)):
            for _ in range(int(fila[col_esp] or 0)):
                asignacion.append((pid, colas[fuente].pop(0)))
    return asignacion


def verificar(con, resumen, grupos, comunes):
    cur = con.cursor()
    esperado_lineas = sum(len(g["lineas"]) for g in grupos)
    # Contraste por producto: líneas KEIRA/RBTEC en la BD vs el resumen.
    esperado_por_producto = {r[1]: (int(r[6] or 0), int(r[7] or 0)) for r in resumen}
    discrepancias = sum(
        1
        for nombre, lk, lr in cur.execute(
            "SELECT producto, lineas_keira, lineas_rbtec FROM v_resumen_producto"
        )
        if esperado_por_producto.get(nombre) != (lk, lr)
    )
    chequeos = [
        ("productos", "SELECT COUNT(*) FROM producto", len(resumen)),
        ("lineas", "SELECT COUNT(*) FROM linea_oc", esperado_lineas),
        ("proveedores comunes", "SELECT COUNT(*) FROM v_proveedores_comunes",
         len(comunes)),
        ("productos con líneas distintas al resumen",
         f"SELECT {discrepancias}", 0),
    ]
    ok = True
    for nombre, sql, esperado in chequeos:
        real = cur.execute(sql).fetchone()[0]
        estado = "OK" if real == esperado else "ERROR"
        ok = ok and real == esperado
        print(f"  [{estado}] {nombre}: {real} (esperado {esperado})")
    for fila in cur.execute("SELECT * FROM v_kpi"):
        cols = [d[0] for d in cur.description]
        for c, v in zip(cols, fila):
            print(f"  {c}: {v}")
    if cur.execute("PRAGMA foreign_key_check").fetchall():
        print("  [ERROR] llaves foráneas rotas")
        ok = False
    integridad = cur.execute("PRAGMA integrity_check").fetchone()[0]
    print(f"  integrity_check: {integridad}")
    return ok and integridad == "ok"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("xlsx", help="Ruta al libro de Excel de origen")
    ap.add_argument("-o", "--db", default=str(RAIZ / "db" / "comparativo.sqlite"),
                    help="Ruta de la base SQLite a generar")
    args = ap.parse_args()

    resumen, grupos, comunes = leer_libro(args.xlsx)
    alinear(resumen, grupos)
    con = crear_bd(args.db)
    cargar(con, resumen, grupos, comunes)
    print(f"Base generada: {args.db}")
    ok = verificar(con, resumen, grupos, comunes)
    con.close()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
