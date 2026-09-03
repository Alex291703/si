"""Genera el REPMED en Excel (con graficas nativas) y el reporte escrito."""

from __future__ import annotations

import statistics
from datetime import timedelta
from pathlib import Path

import openpyxl
from openpyxl.chart import BarChart, LineChart, Reference

from saf900 import Aforo, COL_TIEMPO

HOJA_REPORTE = "Reporte MEDICION"
HOJA_GRAFICAS = "Graficos Principales"
HOJA_SERIES = "Series"

# Mapa de celdas de la plantilla FMT_REP-MED. Si mueven una fila, se ajusta aqui.
CELDAS = {
    "fecha_inicio": "E4",
    "folio": "L4",
    "lugar": "E8",
    "horas": "K8",
    "separador": "M8",
    "macropera": "E10",
    "hora_inicio": "K10",
    "pozo": "E12",
    "hora_fin": "K12",
    "operador": "E14",
    "qt_mezcla": "B20",
    "qo_aceite": "E20",
    "qw_agua": "I20",
    "qgas": "K20",
    "pct_aceite": "E21",
    "pct_agua": "I21",
    "densidad_mezcla": "B26",
    "rga": "G26",
    "placa_medicion": "B31",
    "placa_produccion": "E31",
    "placa_gas": "I31",
    "presion_cabeza": "B36",
    "presion_linea": "E36",
    "estrangulamiento": "I36",
    "temp_mezcla": "B41",
    "temp_separador": "E41",
    "nivel_separador": "I41",
    "observaciones": "B44",
}

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]

# Las graficas de tendencia se definen en config_reglas.json ("graficas").
# Aqui NO se hardcodea ningun tag.


def series_graficas(config: dict) -> list[tuple]:
    """Convierte config["graficas"]["tendencias"] a (titulo, unidad, fila, [(nombre, tag)])."""
    bloque = config.get("graficas") or {}
    tendencias = bloque.get("tendencias")
    if not tendencias:
        raise ValueError(
            "config_reglas.json no tiene la seccion 'graficas' -> 'tendencias'. "
            "Ahi se definen las series de las graficas de tendencia."
        )
    return [
        (g["titulo"], g.get("unidad", ""), int(g["fila_excel"]),
         [(s["nombre"], s["tag"]) for s in g["series"]])
        for g in tendencias
    ]


def paso_muestreo(config: dict) -> int:
    return int((config.get("graficas") or {}).get("paso_minutos", 5))


def _folio(datos: dict, cat: dict, inicio) -> str:
    clave = (cat.get("clave_folio") or "RBTEC").strip()
    pozo = datos["pozo"].replace(" ", "")
    return f"REPMED_{clave}_{pozo}_{inicio.strftime('%d.%m.%Y')}"


def armar_datos(aforo: Aforo, valores: dict, catalogo: dict, manual: dict) -> dict:
    """Junta los valores calculados, el catalogo maestro y la captura manual."""
    llave = valores.get("pozo_raw", "").strip().upper()
    cat = catalogo.get(llave, {})
    if not cat:
        raise KeyError(
            f"El pozo {llave!r} no esta en el catalogo. Agregalo a catalogo_pozos.csv "
            "(asi se corrigen tambien los errores de dedo del SCADA)."
        )

    d = dict(valores)
    d["pozo"] = cat.get("pozo") or valores["pozo_raw"]
    d["macropera"] = cat.get("macropera", "")
    d["lugar"] = cat.get("lugar", "")
    d["fecha_inicio"] = aforo.inicio.replace(hour=0, minute=0, second=0, microsecond=0)
    d["hora_inicio"] = aforo.inicio.strftime("%H:%M:%S")
    d["hora_fin"] = aforo.fin.strftime("%H:%M:%S")
    d["horas"] = round(aforo.horas)
    d["horas_exactas"] = round(aforo.horas, 2)
    d["fecha_medicion_larga"] = (
        f"{aforo.inicio.day} de {MESES[aforo.inicio.month - 1]} del {aforo.inicio.year}"
    )
    d.update(manual)
    d["folio"] = _folio(d, cat, aforo.inicio)
    return d


# --------------------------------------------------------------------------
# Excel
# --------------------------------------------------------------------------

def _escribir_series(wb, aforo: Aforo, graficas: list[tuple], paso_min: int = 5) -> tuple:
    """Vuelca las series muestreadas a una hoja para alimentar las graficas."""
    if HOJA_SERIES in wb.sheetnames:
        del wb[HOJA_SERIES]
    ws = wb.create_sheet(HOJA_SERIES)

    etiquetas = {tag: nombre for _, _, _, series in graficas
                 for nombre, tag in series}
    tags = [t for t in dict.fromkeys(etiquetas) if t in aforo.tags]

    ws.append(["Hora"] + [etiquetas[t] for t in tags])
    muestras = aforo.registros[::paso_min]
    if muestras[-1] is not aforo.registros[-1]:
        muestras.append(aforo.registros[-1])
    for r in muestras:
        ws.append([r[COL_TIEMPO]] + [r.get(t) if isinstance(r.get(t), float) else None
                                     for t in tags])
    for celda in ws["A"][1:]:
        celda.number_format = "dd/mm hh:mm"
    ws.sheet_state = "hidden"
    return ws, tags, len(muestras)


def _linea(ws_series, tags, n_filas, titulo, eje_y, series):
    ch = LineChart()
    ch.title = titulo
    ch.y_axis.title = eje_y
    ch.x_axis.title = "Hora"
    ch.height, ch.width = 8.5, 24
    ch.style = 2
    for nombre, tag in series:
        if tag not in tags:
            continue
        col = tags.index(tag) + 2
        ref = Reference(ws_series, min_col=col, min_row=1, max_row=n_filas + 1)
        ch.add_data(ref, titles_from_data=True)
        ch.series[-1].smooth = False
    ch.set_categories(Reference(ws_series, min_col=1, min_row=2, max_row=n_filas + 1))
    return ch


def _graficas_resumen(ws):
    """Recrea las dos graficas de barras de la hoja 1 (openpyxl no las conserva)."""
    liq = BarChart()
    liq.title = "Totalizados liquidos (BLD)"
    liq.add_data(Reference(ws, min_col=2, min_row=20, max_row=20), titles_from_data=False)
    liq.height, liq.width = 6, 9
    liq.legend = None

    gas = BarChart()
    gas.title = "Total de gas (MMPcd)"
    gas.add_data(Reference(ws, min_col=11, min_row=20, max_row=20), titles_from_data=False)
    gas.height, gas.width = 6, 9
    gas.legend = None
    return liq, gas


def generar_excel(plantilla: str | Path, destino: str | Path,
                  aforo: Aforo, d: dict, config: dict,
                  muestra_img: str | Path | None = None) -> Path:
    graficas = series_graficas(config)
    wb = openpyxl.load_workbook(plantilla)
    ws = wb[HOJA_REPORTE]

    for campo, celda in CELDAS.items():
        if campo in d and d[campo] is not None:
            ws[celda] = d[campo]

    ws[CELDAS["fecha_inicio"]].number_format = "[$-F800]dddd\\,\\ mmmm\\ dd\\,\\ yyyy"
    for campo in ("hora_inicio", "hora_fin"):
        ws[CELDAS[campo]].number_format = "@"
    ws[CELDAS["estrangulamiento"]].number_format = "@"
    from copy import copy
    for campo in ("macropera", "folio", "pozo", "lugar", "operador"):
        celda = ws[CELDAS[campo]]
        al = copy(celda.alignment)
        al.shrinkToFit = True
        celda.alignment = al

    # Graficas de tendencia nativas: fuera las capturas de pantalla.
    ws_g = wb[HOJA_GRAFICAS]
    conservar = [im for im in ws_g._images if im.anchor._from.row > 130]
    if muestra_img and Path(muestra_img).exists():
        from openpyxl.drawing.image import Image as XLImage
        img = XLImage(str(muestra_img))
        img.anchor = "E143"
        conservar = [img]
    ws_g._images = conservar
    ws_g._charts = []

    ws_series, tags, n = _escribir_series(wb, aforo, graficas, paso_muestreo(config))
    for titulo, eje_y, fila, series in graficas:
        ws_g.add_chart(_linea(ws_series, tags, n, titulo, eje_y, series), f"B{fila}")

    for ch, ancla in zip(_graficas_resumen(ws), ("B58", "I58")):
        ws.add_chart(ch, ancla)

    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    wb.save(destino)
    return destino


# --------------------------------------------------------------------------
# Reporte escrito (WhatsApp)
# --------------------------------------------------------------------------

def generar_texto(aforo: Aforo, d: dict) -> str:
    fin = aforo.fin
    saludo = "BUENOS DIAS" if fin.hour < 12 else ("BUENAS TARDES" if fin.hour < 19 else "BUENAS NOCHES")
    p_bat = d.get("presion_linea_bateria")
    linea_bat = (f"*  PRESIÓN DE LÍNEA A BATERÍA:*\n     {p_bat:.2f} kg/cm2\n"
                 if p_bat is not None else "")
    return f"""*{saludo}* ~*{fin.strftime('%d/%m/%Y')}*
*FINALIZA MEDICIÓN*
 *INSTALACIÓN:*
{d['macropera'].title()}
*ACTIVIDAD A REALIZAR:*
_Medición de pozos con Separador Bifásico Por la Cia. *R.B.TEC MÉXICO S.A. DE C.V.*_
*FECHA DE MEDICIÓN:*
{d['fecha_medicion_larga']}
 *Hora de Inicio de Medición:*
{aforo.inicio.strftime('%H:%M')} hrs
*POZO EN MEDICIÓN :*
{d['pozo'].title()}
{d['horas']} de {d['horas']} horas
- *PRESIÓN DE BOCA DE POZO :*
    {d['presion_cabeza']:.2f} kg/cm2
- *PRESIÓN DE SEPARADOR:*
    {d['presion_separador']:.2f} kg/cm2
- *PRESIÓN DE LA LÍNEA SALIDA :*
     {d['presion_linea']:.2f} kg/cm2
{linea_bat}- *TEMPERATURA DEL SEPARADOR:* {d['temp_separador']:.2f} °C
*RELACIÓN PORCENTAJE AGUA/ACEITE:*
* *AGUA:* {d['pct_agua']:.0f} %
* *ACEITE*: {d['pct_aceite']:.0f} %
*FLUJO ACUMULADO {d['horas']} DE {d['horas']} HORAS.*
*Q. MEZCLA* :  {d['qt_mezcla']:.2f} B
*Q. ACEITE*:  {d['qo_aceite']:.2f} B
*Q. AGUA*:  {d['qw_agua']:.2f} B
*Gas:*  {d['qgas']:.4f} MMpc
Finaliza la medición por {d['horas']} hrs del pozo {d['pozo'].split()[-1]} exitosamente"""
