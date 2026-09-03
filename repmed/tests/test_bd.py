"""Base de datos: catalogo automatico de pozos y guardado de aforos."""

import pytest

import bd
import nucleo
from fabrica_exports import generar_registros


def _generar(export, manual, tmp_path, **kw):
    return nucleo.generar(export, manual, salida=tmp_path / "out",
                          bd=tmp_path / "bd.sqlite", log=lambda _l: None, **kw)


def test_pozo_nuevo_se_registra_automaticamente(fabrica, manual, tmp_path):
    export = fabrica(regs=generar_registros(pozo="SEN 123"))
    res = _generar(export, manual, tmp_path)
    assert res.generado and res.pozo_nuevo
    assert res.folio == "REPMED_RBTEC_SEN123_31.08.2026"   # clave de folio por default
    with bd.BaseDatos(tmp_path / "bd.sqlite") as base:
        pozo = base.buscar_pozo("SEN 123")
        assert pozo["origen"] == "automatico" and pozo["macropera"] == ""
        aforos = base.aforos(pozo["pozo_id"])
        assert len(aforos) == 1 and aforos[0]["folio"] == res.folio


def test_pozo_del_catalogo_recibe_el_aforo(fabrica, manual, tmp_path):
    """'PUETO CEIBA 157' (typo del SCADA) cae en PUERTO CEIBA 157 via alias."""
    res = _generar(fabrica(), manual, tmp_path)
    assert not res.pozo_nuevo
    assert res.pozo["nombre"] == "PUERTO CEIBA 157"
    with bd.BaseDatos(tmp_path / "bd.sqlite") as base:
        pozos = {p["nombre"]: p for p in base.pozos()}
        assert pozos["PUERTO CEIBA 157"]["aforos"] == 1
        assert pozos["PUERTO CEIBA 157"]["origen"] == "catalogo"
        assert "PUETO CEIBA 157" in (pozos["PUERTO CEIBA 157"]["alias"] or "")
        assert pozos["CIBIX 36"]["aforos"] == 0


def test_regenerar_el_mismo_folio_no_duplica(fabrica, manual, tmp_path):
    _generar(fabrica(), manual, tmp_path)
    manual["observaciones"] = "Segunda corrida"
    _generar(fabrica(), manual, tmp_path)
    with bd.BaseDatos(tmp_path / "bd.sqlite") as base:
        aforos = base.aforos()
        assert len(aforos) == 1 and aforos[0]["veces_generado"] == 2
        aforo = base.con.execute("SELECT observaciones FROM aforo").fetchone()
        assert aforo["observaciones"] == "Segunda corrida"


def test_se_guardan_valores_y_serie_completa(fabrica, manual, tmp_path):
    res = _generar(fabrica(), manual, tmp_path)
    with bd.BaseDatos(tmp_path / "bd.sqlite") as base:
        valores = base.valores_aforo(res.aforo_id)
        assert valores["qt_mezcla"] == res.datos["qt_mezcla"]
        assert valores["pct_aceite"] + valores["pct_agua"] == pytest.approx(100, abs=0.01)
        assert len(base.serie(res.aforo_id, "AcumTotalizadoLiquido")) == 1441
        assert len(base.serie(res.aforo_id, "Presion_separador")) == 1441
        fila = base.con.execute("SELECT * FROM aforo WHERE aforo_id = ?", (res.aforo_id,)).fetchone()
        assert fila["operador"] == manual["operador"]
        assert fila["presion_linea_bateria"] == 37.0
        assert fila["export_sha256"] and len(fila["export_sha256"]) == 64
        assert fila["ruta_pdf"].endswith(".pdf")


def test_sin_series_solo_guarda_resultados(fabrica, manual, tmp_path):
    res = _generar(fabrica(), manual, tmp_path, con_series=False)
    with bd.BaseDatos(tmp_path / "bd.sqlite") as base:
        assert base.serie(res.aforo_id, "AcumTotalizadoLiquido") == []
        assert base.valores_aforo(res.aforo_id)["qt_mezcla"] == res.datos["qt_mezcla"]


def test_csv_es_semilla_y_no_pisa_ediciones(raiz, tmp_path):
    with bd.BaseDatos(tmp_path / "bd.sqlite") as base:
        assert base.sincronizar_catalogo_csv(raiz / "catalogo_pozos.csv") == 3
        assert base.sincronizar_catalogo_csv(raiz / "catalogo_pozos.csv") == 0
        pozo = base.buscar_pozo("CIBIX 36")
        base.actualizar_pozo(pozo["pozo_id"], macropera="CABEZAL NUEVO")
        base.sincronizar_catalogo_csv(raiz / "catalogo_pozos.csv")
        assert base.buscar_pozo("CIBIX 36")["macropera"] == "CABEZAL NUEVO"


def test_completar_pozo_automatico_afecta_la_siguiente_corrida(fabrica, manual, tmp_path):
    export = fabrica(regs=generar_registros(pozo="SEN 123"))
    _generar(export, manual, tmp_path)
    with bd.BaseDatos(tmp_path / "bd.sqlite") as base:
        p = base.buscar_pozo("SEN 123")
        p = base.actualizar_pozo(p["pozo_id"], macropera="MACROPERA SEN 120",
                                 lugar="NACAJUCA, TAB", clave_folio="asen")
        assert p["origen"] == "manual" and p["clave_folio"] == "ASEN"
    res = _generar(export, manual, tmp_path)
    assert not res.pozo_nuevo
    assert res.folio == "REPMED_ASEN_SEN123_31.08.2026"
    assert res.datos["macropera"] == "MACROPERA SEN 120"


def test_nombres_se_normalizan(tmp_path):
    with bd.BaseDatos(tmp_path / "bd.sqlite") as base:
        base.registrar_pozo("  sen   123 ", origen="automatico")
        assert base.buscar_pozo("SEN 123")["nombre"] == "SEN 123"
        assert base.buscar_pozo("sen 123")["pozo_id"] == base.buscar_pozo("SEN  123")["pozo_id"]
        assert base.buscar_pozo("SEN123") is None


def test_nombre_vacio_no_se_registra(tmp_path):
    with bd.BaseDatos(tmp_path / "bd.sqlite") as base:
        with pytest.raises(ValueError, match="Nombre_pozo"):
            base.resolver_pozo("   ")


# --- datos deducidos del nombre del archivo -----------------------------------

def test_interpretar_nombre_del_archivo(config):
    import nombre_archivo
    p = nombre_archivo.interpretar("MACROPERA_159__POZO_157_PUERTO_CEIBA_051735.xlsx", config)
    assert p["pozo"] == "PUERTO CEIBA 157"
    assert p["campo"] == "PUERTO CEIBA"
    assert p["macropera"] == "MACROPERA PUERTO CEIBA 159"
    p = nombre_archivo.interpretar("CABEZAL_32__POZO_36_CIBIX_120000.xlsx", config)
    assert p["pozo"] == "CIBIX 36" and p["macropera"] == "CABEZAL CIBIX 32"
    p = nombre_archivo.interpretar("B.S.__POZO_26_OXIACAQUE_083000.xlsx", config)
    assert p["pozo"] == "OXIACAQUE 26" and p["macropera"] == "B.S. OXIACAQUE"
    assert nombre_archivo.interpretar("export.xlsx", config) == {}


def test_pozo_nuevo_toma_nombre_y_macropera_del_archivo(fabrica, manual, tmp_path):
    """SCADA: 'PUETO CEIBA 158' (typo). Archivo: MACROPERA_159__POZO_158_PUERTO_CEIBA_...
    -> se registra PUERTO CEIBA 158 con macropera del archivo y lugar/clave de su
    hermano PUERTO CEIBA 157 (del catalogo)."""
    export = fabrica("MACROPERA_159__POZO_158_PUERTO_CEIBA_051735.xlsx",
                     regs=generar_registros(pozo="PUETO CEIBA 158"))
    res = _generar(export, manual, tmp_path)
    assert res.pozo_nuevo
    assert res.pozo["nombre"] == "PUERTO CEIBA 158"
    assert res.pozo["macropera"] == "MACROPERA PUERTO CEIBA 159"
    assert res.pozo["lugar"] == "PARAISO, TAB"
    assert res.pozo["clave_folio"] == "APCE"
    assert res.folio == "REPMED_APCE_PUERTOCEIBA158_31.08.2026"
    assert res.datos["macropera"] == "MACROPERA PUERTO CEIBA 159"
    with bd.BaseDatos(tmp_path / "bd.sqlite") as base:
        assert base.buscar_pozo("PUETO CEIBA 158")["pozo_id"] == res.pozo["pozo_id"]


def test_campo_nuevo_sin_hermano_deja_lugar_vacio(fabrica, manual, tmp_path):
    export = fabrica("CABEZAL_120__POZO_123_SEN_051735.xlsx", regs=generar_registros(pozo="SEN 123"))
    res = _generar(export, manual, tmp_path)
    assert res.pozo["nombre"] == "SEN 123"
    assert res.pozo["macropera"] == "CABEZAL SEN 120"
    assert res.pozo["lugar"] == "" and res.pozo["clave_folio"] == "RBTEC"


def test_archivo_de_otro_pozo_se_ignora(fabrica, manual, tmp_path):
    """El SCADA dice SEN 123 pero el archivo dice pozo 99: manda el SCADA."""
    export = fabrica("CABEZAL_120__POZO_99_SEN_051735.xlsx", regs=generar_registros(pozo="SEN 123"))
    res = _generar(export, manual, tmp_path)
    assert res.pozo["nombre"] == "SEN 123" and res.pozo["macropera"] == ""


def test_pozo_existente_se_completa_sin_pisar(fabrica, manual, tmp_path):
    with bd.BaseDatos(tmp_path / "bd.sqlite") as base:
        base.registrar_pozo("SEN 123", macropera="MI CABEZAL", origen="manual")
    export = fabrica("CABEZAL_120__POZO_123_SEN_051735.xlsx", regs=generar_registros(pozo="SEN 123"))
    res = _generar(export, manual, tmp_path)
    assert not res.pozo_nuevo
    assert res.pozo["macropera"] == "MI CABEZAL"      # lo que ya tenia se respeta
