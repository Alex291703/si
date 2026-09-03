"""
Flujo completo de generacion del REPMED, compartido por la linea de comandos
(generar_repmed.py) y la interfaz grafica (app_gui.py).

Lee el export -> aplica reglas -> valida -> arma datos -> escribe Excel, texto
y PDF. Los mensajes se mandan a la funcion `log` para que cada interfaz los
muestre a su manera.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import reporte_pdf
import rutas
import saf900
import salidas


@dataclass
class Resultado:
    """Lo que produjo una corrida. Si `generado` es False, solo hay diagnostico."""

    generado: bool = False
    bloqueado: bool = False
    folio: str = ""
    xlsx: Path | None = None
    txt: Path | None = None
    pdf: Path | None = None
    texto: str = ""
    datos: dict = field(default_factory=dict)
    avisos_saneo: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    problemas: list[str] = field(default_factory=list)
    resumen: str = ""


def generar(export: str | Path,
            manual: dict,
            *,
            plantilla: str | Path | None = None,
            config: str | Path | None = None,
            catalogo: str | Path | None = None,
            salida: str | Path | None = None,
            muestra: str | Path | None = None,
            forzar: bool = False,
            con_pdf: bool = True,
            log: Callable[[str], None] = print) -> Resultado:
    """Corre el flujo completo. Lanza excepciones cuando el export no se puede
    procesar (tag faltante, pozo fuera del catalogo, archivo ilegible)."""
    plantilla = Path(plantilla) if plantilla else rutas.archivo_datos("plantilla_repmed.xlsx")
    config_ruta = Path(config) if config else rutas.archivo_datos("config_reglas.json")
    catalogo_ruta = Path(catalogo) if catalogo else rutas.archivo_datos("catalogo_pozos.csv")
    destino = Path(salida) if salida else rutas.carpeta_salidas()

    res = Resultado()
    aforo = saf900.leer_export(export)
    cfg = saf900.cargar_config(config_ruta)
    cat = saf900.cargar_catalogo(catalogo_ruta)

    log(f"Aforo leido: {len(aforo.registros)} registros | "
        f"{aforo.inicio:%d/%m/%Y %H:%M} -> {aforo.fin:%d/%m/%Y %H:%M} "
        f"({aforo.horas:.2f} h)")
    res.avisos_saneo = list(aforo.avisos)
    for aviso in aforo.avisos:
        log(f"  [saneo] {aviso}")

    valores = saf900.resolver(aforo, cfg)
    problemas, avisos = saf900.validar(aforo, valores, cfg)
    res.problemas, res.avisos = problemas, avisos
    for a in avisos:
        log(f"  [aviso] {a}")
    if problemas:
        log("\nVALIDACIONES EN ROJO:")
        for p in problemas:
            log(f"  [!] {p}")
        if not forzar:
            log("\nNo genero nada. Revisa lo de arriba o corre con --forzar.")
            res.bloqueado = True
            return res
    elif not avisos:
        log("  [ok] Todas las validaciones pasaron.")

    d = salidas.armar_datos(aforo, valores, cat, manual)
    res.datos = d
    res.folio = d["folio"]

    res.xlsx = salidas.generar_excel(plantilla, destino / f"{d['folio']}.xlsx",
                                     aforo, d, cfg, muestra)
    res.texto = salidas.generar_texto(aforo, d)
    res.txt = destino / f"{d['folio']}.txt"
    res.txt.write_text(res.texto, encoding="utf-8")
    if con_pdf:
        res.pdf = reporte_pdf.generar_pdf(destino / f"{d['folio']}.pdf", aforo, d, cfg, muestra)

    res.resumen = (f"Qt {d['qt_mezcla']:.2f} B | Qo {d['qo_aceite']:.2f} B | "
                   f"Qw {d['qw_agua']:.2f} B | Gas {d['qgas']:.4f} MMpc\n"
                   f"Corte: {d['pct_aceite']:.2f}% aceite / {d['pct_agua']:.2f}% agua")
    log(f"\nFolio: {d['folio']}")
    log("  " + res.resumen.replace("\n", "\n  "))
    log(f"\n  {res.xlsx}\n  {res.txt}" + (f"\n  {res.pdf}" if res.pdf else ""))
    res.generado = True
    return res
