"""
Exporta el REPMED a PDF.

Reproduce el contenido del FMT_REP-MED (hoja "Reporte MEDICION") y las
graficas de tendencia (hoja "Graficos Principales") usando reportlab, sin
depender de Excel ni de LibreOffice. Las series de las graficas salen de
config_reglas.json ("graficas"); aqui no se hardcodea ningun tag.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.charts.legends import Legend
from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.charts.textlabels import Label
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph,
                                SimpleDocTemplate, Spacer, Table, TableStyle)

from saf900 import COL_TIEMPO, Aforo
from salidas import paso_muestreo, series_graficas

ANCHO_PAGINA, ALTO_PAGINA = A4
MARGEN = 12 * mm
ANCHO_UTIL = ANCHO_PAGINA - 2 * MARGEN

AZUL = colors.HexColor("#1F3864")
AZUL_CLARO = colors.HexColor("#D9E1F2")
GRIS = colors.HexColor("#A6A6A6")
GRIS_CLARO = colors.HexColor("#F2F2F2")
PALETA = [colors.HexColor(c) for c in
          ("#1F77B4", "#D62728", "#2CA02C", "#FF7F0E", "#9467BD", "#8C564B")]

E = {
    "titulo": ParagraphStyle("titulo", fontName="Helvetica-Bold", fontSize=13,
                             leading=16, alignment=TA_CENTER, textColor=AZUL),
    "subtitulo": ParagraphStyle("subtitulo", fontName="Helvetica", fontSize=9,
                                leading=11, alignment=TA_CENTER, textColor=colors.black),
    "seccion": ParagraphStyle("seccion", fontName="Helvetica-Bold", fontSize=9.5,
                              leading=12, textColor=colors.white),
    "etiqueta": ParagraphStyle("etiqueta", fontName="Helvetica-Bold", fontSize=8, leading=10),
    "valor": ParagraphStyle("valor", fontName="Helvetica", fontSize=9, leading=11),
    "valor_grande": ParagraphStyle("valor_grande", fontName="Helvetica-Bold", fontSize=11,
                                   leading=13, alignment=TA_CENTER),
    "cabecera": ParagraphStyle("cabecera", fontName="Helvetica-Bold", fontSize=8,
                               leading=10, alignment=TA_CENTER),
    "unidad": ParagraphStyle("unidad", fontName="Helvetica", fontSize=8, leading=10,
                             alignment=TA_CENTER, textColor=colors.HexColor("#555555")),
    "normal": ParagraphStyle("normal", fontName="Helvetica", fontSize=8.5, leading=11),
    "firma": ParagraphStyle("firma", fontName="Helvetica", fontSize=8, leading=10,
                            alignment=TA_CENTER),
}


def _num(v, dec: int = 2) -> str:
    if v is None or v == "":
        return "-"
    if isinstance(v, (int, float)):
        return f"{v:,.{dec}f}"
    return str(v)


def _p(texto, estilo="valor") -> Paragraph:
    texto = "" if texto is None else str(texto)
    texto = texto.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return Paragraph(texto.replace("\n", "<br/>"), E[estilo])


def _seccion(titulo: str, ancho: float = ANCHO_UTIL) -> Table:
    t = Table([[_p(titulo, "seccion")]], colWidths=[ancho])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), AZUL),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
    ]))
    return t


def _tabla_valores(columnas: list[tuple[str, str, str]]) -> Table:
    """columnas: [(encabezado, valor, unidad)] -> tabla de 3 renglones."""
    n = len(columnas)
    ancho = ANCHO_UTIL / n
    filas = [
        [_p(c[0], "cabecera") for c in columnas],
        [_p(c[1], "valor_grande") for c in columnas],
        [_p(c[2], "unidad") for c in columnas],
    ]
    t = Table(filas, colWidths=[ancho] * n)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), AZUL_CLARO),
        ("BOX", (0, 0), (-1, -1), 0.6, GRIS),
        ("INNERGRID", (0, 0), (-1, -1), 0.3, GRIS),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    return t


def _bloque(titulo: str, columnas: list[tuple[str, str, str]]) -> KeepTogether:
    return KeepTogether([_seccion(titulo), _tabla_valores(columnas), Spacer(1, 2 * mm)])


# --------------------------------------------------------------------------
# Graficas
# --------------------------------------------------------------------------

def _formato_eje(vmax: float):
    if vmax < 1:
        return "%0.3f"
    if vmax < 20:
        return "%0.2f"
    if vmax < 200:
        return "%0.1f"
    return "%0.0f"


def _grafica_barras(d: dict, ancho: float, alto: float) -> Drawing:
    """Las dos graficas de barras de la hoja 1: liquidos y gas."""
    dw = Drawing(ancho, alto)
    mitad = ancho / 2

    liq = VerticalBarChart()
    liq.x, liq.y, liq.width, liq.height = 40, 24, mitad - 70, alto - 48
    liq.data = [[d["qt_mezcla"], d["qo_aceite"], d["qw_agua"]]]
    liq.categoryAxis.categoryNames = ["Qt Mezcla", "Qo Aceite", "Qw Agua"]
    liq.categoryAxis.labels.fontSize = 7
    liq.categoryAxis.labels.fontName = "Helvetica"
    liq.valueAxis.valueMin = 0
    liq.valueAxis.valueMax = max(liq.data[0] or [1]) * 1.3 or 1
    liq.valueAxis.labels.fontSize = 7
    liq.valueAxis.labels.fontName = "Helvetica"
    liq.valueAxis.labelTextFormat = _formato_eje(max(liq.data[0] or [0]))
    liq.barLabelFormat = "%0.2f"
    liq.barLabels.fontSize = 7
    liq.barLabels.fontName = "Helvetica"
    liq.barLabels.nudge = 7
    liq.bars[0].fillColor = PALETA[0]
    dw.add(liq)
    dw.add(String(liq.x + liq.width / 2, alto - 14, "Totalizados liquidos (bld)",
                  fontName="Helvetica-Bold", fontSize=8, textAnchor="middle"))

    gas = VerticalBarChart()
    gas.x, gas.y, gas.width, gas.height = mitad + 50, 24, mitad - 90, alto - 48
    gas.data = [[d["qgas"]]]
    gas.categoryAxis.categoryNames = ["Gas"]
    gas.categoryAxis.labels.fontSize = 7
    gas.categoryAxis.labels.fontName = "Helvetica"
    gas.valueAxis.valueMin = 0
    gas.valueAxis.valueMax = (d["qgas"] or 1) * 1.3
    gas.valueAxis.labels.fontSize = 7
    gas.valueAxis.labels.fontName = "Helvetica"
    gas.valueAxis.labelTextFormat = _formato_eje(d["qgas"] or 0)
    gas.barLabelFormat = "%0.4f"
    gas.barLabels.fontSize = 7
    gas.barLabels.fontName = "Helvetica"
    gas.barLabels.nudge = 7
    gas.bars[0].fillColor = PALETA[3]
    dw.add(gas)
    dw.add(String(gas.x + gas.width / 2, alto - 14, "Total de gas (MMpc)",
                  fontName="Helvetica-Bold", fontSize=8, textAnchor="middle"))
    return dw


def _grafica_lineas(aforo: Aforo, titulo: str, unidad: str,
                    series: list[tuple[str, str]], paso: int,
                    ancho: float, alto: float) -> Drawing:
    dw = Drawing(ancho, alto)
    dw.add(String(ancho / 2, alto - 12, titulo, fontName="Helvetica-Bold",
                  fontSize=9, textAnchor="middle"))
    t0 = aforo.inicio
    muestras = aforo.registros[::max(1, paso)]
    if muestras[-1] is not aforo.registros[-1]:
        muestras.append(aforo.registros[-1])

    datos, nombres = [], []
    for nombre, tag in series:
        if tag not in aforo.tags:
            continue
        puntos = [((r[COL_TIEMPO] - t0).total_seconds() / 60, r[tag])
                  for r in muestras if isinstance(r.get(tag), float)]
        if puntos:
            datos.append(puntos)
            nombres.append(nombre)
    if not datos:
        dw.add(String(ancho / 2, alto / 2, "Sin datos para esta grafica en el export",
                      fontName="Helvetica", fontSize=8, textAnchor="middle"))
        return dw

    lp = LinePlot()
    lp.x, lp.y = 55, 26
    lp.width, lp.height = ancho - 75, alto - 66
    lp.data = datos
    for i in range(len(datos)):
        lp.lines[i].strokeColor = PALETA[i % len(PALETA)]
        lp.lines[i].strokeWidth = 1
    total_min = max(1.0, aforo.horas * 60)
    lp.xValueAxis.valueMin = 0
    lp.xValueAxis.valueMax = total_min
    paso_eje = 120 if total_min > 600 else 60
    lp.xValueAxis.valueSteps = list(range(0, int(total_min) + 1, paso_eje))
    lp.xValueAxis.labelTextFormat = lambda m: (t0 + timedelta(minutes=m)).strftime("%H:%M")
    lp.xValueAxis.labels.fontSize = 7
    lp.xValueAxis.labels.fontName = "Helvetica"
    vmax = max(y for serie in datos for _, y in serie)
    vmin = min(y for serie in datos for _, y in serie)
    lp.yValueAxis.valueMin = min(0, vmin)
    lp.yValueAxis.labelTextFormat = _formato_eje(abs(vmax))
    lp.yValueAxis.labels.fontSize = 7
    lp.yValueAxis.labels.fontName = "Helvetica"
    dw.add(lp)
    unidad_lbl = Label()
    unidad_lbl.setOrigin(12, lp.y + lp.height / 2)
    unidad_lbl.setText(unidad)
    unidad_lbl.angle = 90
    unidad_lbl.fontName, unidad_lbl.fontSize = "Helvetica", 7
    unidad_lbl.boxAnchor = "c"
    dw.add(unidad_lbl)
    dw.add(String(lp.x + lp.width / 2, 6, "Hora", fontName="Helvetica", fontSize=7,
                  textAnchor="middle"))

    leyenda = Legend()
    leyenda.x, leyenda.y = lp.x + lp.width, alto - 22
    leyenda.boxAnchor = "ne"
    leyenda.alignment = "right"
    leyenda.fontSize = 7
    leyenda.fontName = "Helvetica"
    leyenda.dxTextSpace = 4
    leyenda.columnMaximum = 1
    leyenda.deltax = 60
    leyenda.colorNamePairs = [(PALETA[i % len(PALETA)], n) for i, n in enumerate(nombres)]
    dw.add(leyenda)
    return dw


# --------------------------------------------------------------------------
# Documento
# --------------------------------------------------------------------------

def _pie_de_pagina(folio: str):
    def dibujar(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#666666"))
        canvas.drawString(MARGEN, 8 * mm, f"{folio}  |  Sistema de Medición SAF-900  |  R.B. Tec México")
        canvas.drawRightString(ANCHO_PAGINA - MARGEN, 8 * mm, f"Página {doc.page}")
        canvas.restoreState()
    return dibujar


def _pagina_reporte(aforo: Aforo, d: dict) -> list:
    el = [
        _p("REPORTE DE MEDICIÓN DE FLUIDOS DE PRODUCCIÓN", "titulo"),
        _p("Sistema de Medición versión SAF-900", "subtitulo"),
        Spacer(1, 3 * mm),
    ]

    ident = [
        [_p("Fecha de inicio aforo:", "etiqueta"), _p(aforo.inicio.strftime("%d/%m/%Y")),
         _p("FOLIO:", "etiqueta"), _p(d["folio"])],
        [_p("Fecha de término aforo:", "etiqueta"), _p(aforo.fin.strftime("%d/%m/%Y")),
         _p("Tiempo de aforo:", "etiqueta"), _p(f"{d['horas']} Hrs.")],
        [_p("Lugar:", "etiqueta"), _p(d.get("lugar", "")),
         _p("Equipo de medición:", "etiqueta"), _p(d.get("separador", ""))],
        [_p("Plataforma / Macropera / Cabezal:", "etiqueta"), _p(d.get("macropera", "")),
         _p("Hora de inicio:", "etiqueta"), _p(f"{d['hora_inicio']} Hrs.")],
        [_p("Nombre del pozo:", "etiqueta"), _p(d.get("pozo", "")),
         _p("Hora de terminación:", "etiqueta"), _p(f"{d['hora_fin']} Hrs.")],
        [_p("Nombre del operador:", "etiqueta"), _p(d.get("operador", "")), _p(""), _p("")],
    ]
    anchos = [ANCHO_UTIL * f for f in (0.22, 0.30, 0.16, 0.32)]
    t = Table(ident, colWidths=anchos)
    t.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.6, GRIS),
        ("INNERGRID", (0, 0), (-1, -1), 0.3, GRIS),
        ("BACKGROUND", (0, 0), (0, -1), GRIS_CLARO),
        ("BACKGROUND", (2, 0), (2, -1), GRIS_CLARO),
        ("SPAN", (1, 5), (3, 5)),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
    ]))
    el += [t, Spacer(1, 2 * mm), _p("Informe de Medición", "titulo"), Spacer(1, 1 * mm)]

    el.append(_bloque("Totalizados", [
        ("Total Bruto Líquidos (Qt)", _num(d["qt_mezcla"]), "bld"),
        ("Total neto Aceite (Qo)", _num(d["qo_aceite"]), f"bld  ·  {_num(d['pct_aceite'])} %"),
        ("Total Neto Agua (Qw)", _num(d["qw_agua"]), f"bld  ·  {_num(d['pct_agua'])} %"),
        ("Total de Gas (Qgas)", _num(d["qgas"], 4), "MMPCD"),
    ]))
    el.append(_bloque("Densidades y datos adicionales", [
        ("Densidad Mezcla", _num(d["densidad_mezcla"], 4), "gr/cm3"),
        ("RGA", _num(d["rga"]), "pie3/bl"),
    ]))
    el.append(_bloque("Placas de orificio", [
        ("Placa Orificio Medición", _num(d["placa_medicion"], 3), "in"),
        ("Placa Orificio Producción", _num(d["placa_produccion"], 3), "in"),
        ("Placa Orificio Gas", _num(d["placa_gas"], 3), "in"),
    ]))
    presiones = [
        ("Presión Cabeza (TP y/o TR)", _num(d["presion_cabeza"]), "Kg/cm2"),
        ("Presión Línea (P.LDD)", _num(d["presion_linea"]), "Kg/cm2"),
        ("Presión Separador", _num(d["presion_separador"]), "Kg/cm2"),
        ("Estrangulamiento", d.get("estrangulamiento") or "-", "pulg."),
    ]
    if d.get("presion_linea_bateria") is not None:
        presiones.insert(3, ("Presión Línea a Batería", _num(d["presion_linea_bateria"]), "Kg/cm2"))
    el.append(_bloque("Presiones", presiones))
    el.append(_bloque("Temperaturas y niveles", [
        ("Temp. Mezcla", _num(d["temp_mezcla"]), "°C"),
        ("Temp. Separador", _num(d["temp_separador"]), "°C"),
        ("Nivel Separador", _num(d["nivel_separador"]), "%"),
    ]))

    obs = Table([[_p(d.get("observaciones") or " ", "normal")]], colWidths=[ANCHO_UTIL],
                rowHeights=[12 * mm])
    obs.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, GRIS),
                             ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    el.append(KeepTogether([_seccion("Observaciones"), obs, Spacer(1, 2 * mm)]))

    el.append(KeepTogether([_seccion("Gráfico de acumulados"),
                            _grafica_barras(d, ANCHO_UTIL, 34 * mm), Spacer(1, 1 * mm)]))

    firmas = Table([
        ["", ""],
        [_p("Nombre y Firma del Responsable\nde Medición (RBTEC MEX)", "firma"),
         _p("Nombre y Firma del Responsable\n(PEMEX)", "firma")],
    ], colWidths=[ANCHO_UTIL / 2] * 2, rowHeights=[9 * mm, None])
    firmas.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (0, 0), 0.6, colors.black),
        ("LINEBELOW", (1, 0), (1, 0), 0.6, colors.black),
        ("LEFTPADDING", (0, 0), (-1, -1), 18), ("RIGHTPADDING", (0, 0), (-1, -1), 18),
    ]))
    el.append(KeepTogether([firmas]))
    return el


def _pagina_graficas(aforo: Aforo, config: dict) -> list:
    graficas = series_graficas(config)
    paso = paso_muestreo(config)
    alto = (ALTO_PAGINA - 2 * MARGEN - 12 * mm) / max(1, len(graficas))
    el = [_p("Gráficos principales", "titulo"), Spacer(1, 2 * mm)]
    for titulo, unidad, _fila, series in graficas:
        el.append(_grafica_lineas(aforo, titulo, unidad, series, paso, ANCHO_UTIL, alto - 2 * mm))
    return el


def generar_pdf(destino: str | Path, aforo: Aforo, d: dict, config: dict,
                muestra_img: str | Path | None = None) -> Path:
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(destino), pagesize=A4,
        leftMargin=MARGEN, rightMargin=MARGEN, topMargin=9 * mm, bottomMargin=12 * mm,
        title=d["folio"], author="R.B. Tec México", subject="REPMED",
    )
    elementos = _pagina_reporte(aforo, d)
    elementos.append(PageBreak())
    elementos += _pagina_graficas(aforo, config)
    if muestra_img and Path(muestra_img).exists():
        elementos.append(PageBreak())
        elementos.append(_p("Muestra", "titulo"))
        elementos.append(Spacer(1, 3 * mm))
        img = Image(str(muestra_img))
        escala = min(ANCHO_UTIL / img.imageWidth, (ALTO_PAGINA - 60 * mm) / img.imageHeight, 1)
        img.drawWidth, img.drawHeight = img.imageWidth * escala, img.imageHeight * escala
        elementos.append(img)
    pie = _pie_de_pagina(d["folio"])
    doc.build(elementos, onFirstPage=pie, onLaterPages=pie)
    return destino
