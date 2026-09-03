#!/usr/bin/env python3
"""
Generador de REPMED a partir del export por minuto del SAF-900.

Uso:
    python generar_repmed.py EXPORT.xlsx \
        --plantilla plantilla_repmed.xlsx \
        --operador "LUIS ALBERTO CRUZ SOLORZANO" \
        --estrangulamiento '5/8"' \
        --presion-bateria 37.00 \
        --observaciones "Sin novedad." \
        --salida ./salidas

Genera REPMED_<clave>_<POZO>_<fecha>.xlsx, .txt (WhatsApp) y .pdf, y guarda el
aforo completo en repmed.sqlite (el pozo se registra solo si no existe).
"""

from __future__ import annotations

import argparse
import sys

import nucleo
import rutas


def _salida_utf8() -> None:
    """En Windows la consola redirigida usa cp1252; forzamos UTF-8 para que las
    letras con acento y la ñ no truenen ni salgan mal."""
    for flujo in (sys.stdout, sys.stderr):
        if flujo is not None and hasattr(flujo, "reconfigure"):
            try:
                flujo.reconfigure(encoding="utf-8", errors="replace")
            except Exception:  # noqa: BLE001
                pass


def main(argv: list[str] | None = None) -> int:
    _salida_utf8()
    ap = argparse.ArgumentParser(description="Genera el REPMED desde un export del SAF-900.")
    ap.add_argument("export", help="Excel por minuto que saca el SAF-900")
    ap.add_argument("--plantilla", default=None, help="Default: plantilla_repmed.xlsx junto al programa")
    ap.add_argument("--config", default=None, help="Default: config_reglas.json junto al programa")
    ap.add_argument("--catalogo", default=None, help="Default: catalogo_pozos.csv junto al programa")
    ap.add_argument("--salida", default=None, help=f"Default: {rutas.carpeta_salidas()}")
    ap.add_argument("--operador", default="", help="Nombre del operador de medicion")
    ap.add_argument("--estrangulamiento", default="", help='Ej: 5/8"')
    ap.add_argument("--presion-bateria", type=float, default=None,
                    help="Presion de linea a bateria (no viene en el export)")
    ap.add_argument("--observaciones", default="")
    ap.add_argument("--muestra", default=None, help="Foto de la muestra (opcional)")
    ap.add_argument("--forzar", action="store_true",
                    help="Genera aunque haya validaciones en rojo")
    ap.add_argument("--sin-pdf", action="store_true", help="No generar el PDF")
    ap.add_argument("--bd", default=None, help=f"Base de datos SQLite. Default: {rutas.archivo_bd()}")
    ap.add_argument("--sin-series", action="store_true",
                    help="No guardar la serie minuto a minuto en la base (solo los resultados)")
    args = ap.parse_args(argv)

    manual = {
        "operador": args.operador,
        "estrangulamiento": args.estrangulamiento,
        "observaciones": args.observaciones,
        "presion_linea_bateria": args.presion_bateria,
    }
    res = nucleo.generar(
        args.export, manual,
        plantilla=args.plantilla, config=args.config, catalogo=args.catalogo,
        salida=args.salida, muestra=args.muestra, forzar=args.forzar,
        con_pdf=not args.sin_pdf, bd=args.bd, con_series=not args.sin_series, log=print,
    )
    return 0 if res.generado else 1


if __name__ == "__main__":
    sys.exit(main())
