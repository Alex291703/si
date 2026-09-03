"""Catalogo de pozos, folio, Excel, texto de WhatsApp y PDF."""

import re

import openpyxl
import pytest

import reporte_pdf
import saf900
import salidas
from fabrica_exports import generar_registros


def _datos(ruta, config, catalogo, manual):
    aforo = saf900.leer_export(ruta)
    valores = saf900.resolver(aforo, config)
    return aforo, salidas.armar_datos(aforo, valores, catalogo, manual)


def test_pozo_fuera_del_catalogo(fabrica, config, catalogo, manual):
    regs = generar_registros(pozo="SEN 123")
    aforo = saf900.leer_export(fabrica(regs=regs))
    valores = saf900.resolver(aforo, config)
    with pytest.raises(KeyError) as exc:
        salidas.armar_datos(aforo, valores, catalogo, manual)
    mensaje = str(exc.value)
    assert "SEN 123" in mensaje and "catalogo_pozos.csv" in mensaje


def test_catalogo_corrige_el_nombre_del_scada(fabrica, config, catalogo, manual):
    aforo, d = _datos(fabrica(), config, catalogo, manual)
    assert d["pozo_raw"] == "PUETO CEIBA 157"
    assert d["pozo"] == "PUERTO CEIBA 157"
    assert d["macropera"] == "MACROPERA PUERTO CEIBA 159"
    assert d["folio"] == "REPMED_APCE_PUERTOCEIBA157_31.08.2026"
    assert d["horas"] == 24
    assert d["hora_inicio"] == "17:01:00"


def test_cortes_suman_100_y_salen_de_acumulados(fabrica, config, catalogo, manual):
    _, d = _datos(fabrica(), config, catalogo, manual)
    assert d["pct_aceite"] + d["pct_agua"] == pytest.approx(100, abs=0.01)
    assert d["pct_aceite"] == pytest.approx(d["qo_aceite"] / d["qt_mezcla"] * 100, abs=0.01)


def test_excel_generado(fabrica, config, catalogo, manual, raiz, tmp_path):
    aforo, d = _datos(fabrica(), config, catalogo, manual)
    ruta = salidas.generar_excel(raiz / "plantilla_repmed.xlsx", tmp_path / "rep.xlsx", aforo, d, config)
    wb = openpyxl.load_workbook(ruta)
    ws = wb["Reporte MEDICION"]
    assert ws["B20"].value == d["qt_mezcla"]
    assert ws["E20"].value == d["qo_aceite"]
    assert ws["I20"].value == d["qw_agua"]
    assert ws["K20"].value == d["qgas"]
    assert ws["E12"].value == "PUERTO CEIBA 157"
    assert ws["L4"].value == d["folio"]
    assert ws["I36"].value == '5/8"'
    assert ws["K10"].value == "17:01:00"
    assert "Series" in wb.sheetnames and wb["Series"].sheet_state == "hidden"
    assert len(wb["Graficos Principales"]._charts) == 4


def test_graficas_se_definen_en_el_config(fabrica, config, catalogo, manual, raiz, tmp_path):
    aforo, d = _datos(fabrica(), config, catalogo, manual)
    sin_graficas = {k: v for k, v in config.items() if k != "graficas"}
    with pytest.raises(ValueError, match="graficas"):
        salidas.generar_excel(raiz / "plantilla_repmed.xlsx", tmp_path / "x.xlsx", aforo, d, sin_graficas)


def test_texto_whatsapp(fabrica, config, catalogo, manual):
    aforo, d = _datos(fabrica(), config, catalogo, manual)
    texto = salidas.generar_texto(aforo, d)
    assert "FINALIZA MEDICIÓN" in texto
    assert "Puerto Ceiba 157" in texto
    assert "24 de 24 horas" in texto
    assert "PRESIÓN DE LÍNEA A BATERÍA" in texto and "37.00 kg/cm2" in texto
    assert f"{d['qt_mezcla']:.2f} B" in texto
    assert texto.rstrip().endswith("pozo 157 exitosamente")


def test_texto_sin_presion_bateria(fabrica, config, catalogo, manual):
    manual["presion_linea_bateria"] = None
    aforo, d = _datos(fabrica(), config, catalogo, manual)
    assert "BATERÍA" not in salidas.generar_texto(aforo, d)


def _paginas(ruta) -> int:
    datos = ruta.read_bytes()
    return len(re.findall(rb"/Type\s*/Page[^s]", datos))


def test_pdf_del_repmed(fabrica, config, catalogo, manual, tmp_path):
    aforo, d = _datos(fabrica(), config, catalogo, manual)
    ruta = reporte_pdf.generar_pdf(tmp_path / "rep.pdf", aforo, d, config)
    datos = ruta.read_bytes()
    assert datos.startswith(b"%PDF")
    assert _paginas(ruta) == 2          # reporte + graficas
    assert d["folio"].encode() in datos  # el folio va en el titulo del documento


def test_pdf_con_foto_de_muestra(fabrica, config, catalogo, manual, tmp_path):
    PIL = pytest.importorskip("PIL.Image")
    foto = tmp_path / "muestra.png"
    PIL.new("RGB", (320, 240), (200, 120, 60)).save(foto)
    aforo, d = _datos(fabrica(), config, catalogo, manual)
    ruta = reporte_pdf.generar_pdf(tmp_path / "rep.pdf", aforo, d, config, foto)
    assert _paginas(ruta) == 3
