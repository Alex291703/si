"""Lectura y saneo del export: fechas, texto->numero, orden, duplicados."""

from datetime import datetime

import pytest

import saf900
from fabrica_exports import generar_registros


@pytest.mark.parametrize("texto, esperado", [
    ("31/08/2026 05:18:00 p. m.", datetime(2026, 8, 31, 17, 18)),
    ("31/08/2026 05:18:00 p. m.", datetime(2026, 8, 31, 17, 18)),   # espacio duro de Windows
    ("31/08/2026 05:18:00 a. m.", datetime(2026, 8, 31, 5, 18)),
    ("31/08/2026 12:05:00 p. m.", datetime(2026, 8, 31, 12, 5)),
    ("31/08/2026 12:05:00 a. m.", datetime(2026, 8, 31, 0, 5)),
    ("31/08/2026 17:18:00", datetime(2026, 8, 31, 17, 18)),
    ("2026-08-31 17:18:00", datetime(2026, 8, 31, 17, 18)),
])
def test_fechas_del_saf900(texto, esperado):
    assert saf900._parse_fecha(texto) == esperado


def test_fecha_ilegible_avisa():
    with pytest.raises(ValueError, match="No pude interpretar"):
        saf900._parse_fecha("ayer en la tarde")


def test_valores_de_texto_se_convierten_a_numero(fabrica):
    aforo = saf900.leer_export(fabrica(desorden=None))
    primero = aforo.registros[0]
    assert isinstance(primero["AcumTotalizadoLiquido"], float)
    assert isinstance(primero["Presion_separador"], float)
    assert primero["Nombre_pozo"] == "PUETO CEIBA 157"      # los textos se quedan como texto
    assert len(aforo.tags) == 77


def test_export_desordenado_se_reordena(fabrica, registros, config):
    ordenado = saf900.leer_export(fabrica("ordenado.xlsx", desorden=None))
    parcial = saf900.leer_export(fabrica("parcial.xlsx", desorden="parcial"))
    total = saf900.leer_export(fabrica("total.xlsx", desorden="total"))

    for aforo in (parcial, total):
        tiempos = [r[saf900.COL_TIEMPO] for r in aforo.registros]
        assert tiempos == sorted(tiempos), "los registros deben quedar cronologicos"
        assert len(aforo.registros) == len(registros)
        assert any("fuera de orden" in a for a in aforo.avisos)
        # Mismo resultado que el export ordenado: nada depende del orden del archivo.
        assert saf900.resolver(aforo, config) == saf900.resolver(ordenado, config)
        problemas, _ = saf900.validar(aforo, saf900.resolver(aforo, config), config)
        assert problemas == []
    assert ordenado.avisos == []


def test_totalizadores_no_retroceden_tras_ordenar(fabrica, config):
    aforo = saf900.leer_export(fabrica(desorden="total"))
    for tag in ("AcumTotalizadoLiquido", "Tot_aceimedprod", "Tot_aguamedprod"):
        s = aforo.serie(tag)
        assert all(b >= a for a, b in zip(s, s[1:]))


def test_timestamps_duplicados_se_descartan(fabrica, registros, config):
    aforo = saf900.leer_export(fabrica(duplicados=25))
    assert len(aforo.registros) == len(registros)
    tiempos = [r[saf900.COL_TIEMPO] for r in aforo.registros]
    assert len(set(tiempos)) == len(tiempos)
    assert any("25 timestamps duplicados" in a for a in aforo.avisos)
    problemas, _ = saf900.validar(aforo, saf900.resolver(aforo, config), config)
    assert problemas == []


def test_duplicado_con_valor_distinto_se_queda_con_el_ultimo_del_archivo(tmp_path, config):
    """Cuando dos filas traen el mismo minuto, gana la que aparece al final del export."""
    from fabrica_exports import escribir_export
    regs = generar_registros(minutos=1441)
    copia = dict(regs[500])
    copia["Presion_Cabeza"] = 999.0
    filas = regs + [copia]
    aforo = saf900.leer_export(escribir_export(tmp_path / "dup.xlsx", filas, desorden=None))
    assert aforo.registros[500]["Presion_Cabeza"] == 999.0


def test_archivo_que_no_es_export():
    import openpyxl
    from pathlib import Path
    import tempfile
    ruta = Path(tempfile.mkdtemp()) / "otro.xlsx"
    wb = openpyxl.Workbook()
    wb.active.append(["Fecha", "Valor"])
    wb.active.append(["2026-01-01", "1"])
    wb.save(ruta)
    with pytest.raises(ValueError, match="DateTime"):
        saf900.leer_export(ruta)
