"""Fixtures compartidos: exports sinteticos del SAF-900 en carpetas temporales."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import saf900  # noqa: E402
from fabrica_exports import escribir_export, generar_registros  # noqa: E402

MANUAL = {
    "operador": "OPERADOR DE PRUEBA",
    "estrangulamiento": '5/8"',
    "observaciones": "Prueba automatizada.",
    "presion_linea_bateria": 37.0,
}


@pytest.fixture(scope="session")
def raiz() -> Path:
    return RAIZ


@pytest.fixture(scope="session")
def config() -> dict:
    return saf900.cargar_config(RAIZ / "config_reglas.json")


@pytest.fixture(scope="session")
def catalogo() -> dict:
    return saf900.cargar_catalogo(RAIZ / "catalogo_pozos.csv")


@pytest.fixture(scope="session")
def registros() -> list[dict]:
    """Aforo sintetico de 24 h (1441 minutos) en orden cronologico."""
    return generar_registros()


@pytest.fixture(scope="session")
def _cache_exports(tmp_path_factory):
    """Los exports con los registros base se escriben una sola vez por sesion:
    escribir 77 columnas x 1441 filas tarda varios segundos."""
    return {"carpeta": tmp_path_factory.mktemp("exports"), "archivos": {}}


@pytest.fixture
def fabrica(tmp_path, registros, _cache_exports):
    """fabrica(nombre, regs=None, **opciones_de_escritura) -> ruta del export."""
    def _hacer(nombre: str = "export.xlsx", regs: list[dict] | None = None, **kw) -> Path:
        if regs is None:
            llave = repr(sorted(kw.items()))
            if llave not in _cache_exports["archivos"]:
                destino = _cache_exports["carpeta"] / f"{len(_cache_exports['archivos']):02d}_{nombre}"
                _cache_exports["archivos"][llave] = escribir_export(destino, registros, **kw)
            return _cache_exports["archivos"][llave]
        return escribir_export(tmp_path / nombre, regs, **kw)
    return _hacer


@pytest.fixture
def manual() -> dict:
    return dict(MANUAL)
