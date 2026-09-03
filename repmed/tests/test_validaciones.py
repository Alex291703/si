"""Validaciones: huecos, duracion del aforo, tags faltantes."""

import pytest

import saf900
from fabrica_exports import generar_registros


def _validar(ruta, config):
    aforo = saf900.leer_export(ruta)
    valores = saf900.resolver(aforo, config)
    problemas, avisos = saf900.validar(aforo, valores, config)
    return aforo, valores, problemas, avisos


# --- huecos ------------------------------------------------------------------

def test_hueco_de_8_minutos_bloquea(fabrica, config):
    _, _, problemas, _ = _validar(fabrica(huecos=[(600, 8)]), config)
    assert any("Faltan 8 minutos" in p for p in problemas)


def test_hueco_de_3_minutos_pasa(fabrica, config):
    _, _, problemas, _ = _validar(fabrica(huecos=[(600, 3)]), config)
    assert problemas == []


def test_huecos_dispersos_se_suman(fabrica, config):
    """Cinco huecos de 1-2 minutos (6 en total) bloquean: la regla cuenta minutos
    faltantes en todo el aforo, no el tamaño del hueco mas grande."""
    _, _, problemas, _ = _validar(
        fabrica(huecos=[(100, 1), (400, 1), (700, 2), (900, 1), (1100, 1)]), config)
    assert any("Faltan 6 minutos" in p for p in problemas)


def test_umbral_de_huecos_viene_del_config(fabrica, config):
    cfg = {**config, "validaciones": {**config["validaciones"], "max_huecos_minutos": 10}}
    _, _, problemas, _ = _validar(fabrica(huecos=[(600, 8)]), cfg)
    assert problemas == []


# --- duracion ----------------------------------------------------------------

def test_aforo_de_19_horas_bloquea(fabrica, config):
    regs = generar_registros(minutos=19 * 60 + 1)
    aforo, _, problemas, _ = _validar(fabrica(regs=regs), config)
    assert aforo.horas == pytest.approx(19.0)
    assert any("Duracion del aforo fuera de rango: 19.00 h" in p for p in problemas)


def test_aforo_de_20_horas_exactas_pasa(fabrica, config):
    regs = generar_registros(minutos=20 * 60 + 1)
    _, _, problemas, _ = _validar(fabrica(regs=regs), config)
    assert problemas == []


def test_aforo_de_27_horas_bloquea(fabrica, config):
    regs = generar_registros(minutos=27 * 60 + 1)
    _, _, problemas, _ = _validar(fabrica(regs=regs), config)
    assert any("Duracion del aforo fuera de rango" in p for p in problemas)


def test_aforo_corto_con_forzar_si_genera(fabrica, tmp_path, manual):
    import nucleo
    regs = generar_registros(minutos=19 * 60 + 1)
    res = nucleo.generar(fabrica(regs=regs), manual, salida=tmp_path / "out", forzar=True, log=lambda _l: None)
    assert res.generado and res.problemas
    assert res.xlsx.exists() and res.txt.exists() and res.pdf.exists()


def test_aforo_corto_sin_forzar_no_genera(fabrica, tmp_path, manual):
    import nucleo
    regs = generar_registros(minutos=19 * 60 + 1)
    res = nucleo.generar(fabrica(regs=regs), manual, salida=tmp_path / "out", log=lambda _l: None)
    assert res.bloqueado and not res.generado
    assert not (tmp_path / "out").exists()


# --- tags faltantes ----------------------------------------------------------

def test_tag_faltante_avisa_cual_es(fabrica, config):
    aforo = saf900.leer_export(fabrica(quitar_tags=["Tot_gasmedprod"]))
    with pytest.raises(KeyError, match="Tot_gasmedprod"):
        saf900.resolver(aforo, config)


def test_tag_de_grafica_faltante_no_impide_generar(fabrica, tmp_path, manual):
    """Si falta un tag que solo se usa en graficas, el reporte sale sin esa serie."""
    import nucleo
    res = nucleo.generar(fabrica(quitar_tags=["Presion_dif_med"]), manual,
                         salida=tmp_path / "out", log=lambda _l: None)
    assert res.generado


@pytest.mark.xfail(strict=True, reason="Hallazgo: si falta Nombre_pozo el mensaje dice "
                                       "\"El pozo '' no esta en el catalogo\" en vez de nombrar el tag.")
def test_tag_nombre_pozo_faltante_deberia_nombrar_el_tag(fabrica, config, catalogo, manual):
    import salidas
    aforo = saf900.leer_export(fabrica(quitar_tags=["Nombre_pozo"]))
    valores = saf900.resolver(aforo, config)
    with pytest.raises(KeyError, match="Nombre_pozo"):
        salidas.armar_datos(aforo, valores, catalogo, manual)


# --- avisos de rango ---------------------------------------------------------

def test_temperatura_fuera_de_rango_solo_avisa(fabrica, config):
    regs = generar_registros(temp_mezcla=106.0)
    _, _, problemas, avisos = _validar(fabrica(regs=regs), config)
    assert problemas == []
    assert any("Temperatura_mezcla" in a and "fuera del rango" in a for a in avisos)
