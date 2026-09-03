# -*- mode: python ; coding: utf-8 -*-
"""
Receta de PyInstaller para el ejecutable de Windows.

    python -m PyInstaller --noconfirm --clean empaquetado/REPMED.spec

Produce dist/REPMED/REPMED.exe. config_reglas.json, catalogo_pozos.csv y
plantilla_repmed.xlsx van dentro del ejecutable como respaldo, pero el
programa los busca PRIMERO junto al .exe para que se puedan editar sin
recompilar (ver rutas.py).
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

RAIZ = Path(SPECPATH).resolve().parent  # noqa: F821 - SPECPATH lo define PyInstaller

datas = [(str(RAIZ / nombre), ".") for nombre in
         ("config_reglas.json", "catalogo_pozos.csv", "plantilla_repmed.xlsx")]
ocultos = []
try:
    import tkinterdnd2  # noqa: F401
    datas += collect_data_files("tkinterdnd2")
    ocultos.append("tkinterdnd2")
except ImportError:
    pass

a = Analysis(  # noqa: F821
    [str(RAIZ / "app_gui.py")],
    pathex=[str(RAIZ)],
    binaries=[],
    datas=datas,
    hiddenimports=ocultos,
    hookspath=[],
    runtime_hooks=[],
    excludes=["matplotlib", "numpy", "pandas", "scipy", "PyQt5", "PySide2", "IPython"],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821

exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="REPMED",
    debug=False,
    strip=False,
    upx=False,
    console=False,          # sin ventana negra de consola
    disable_windowed_traceback=False,
    icon=None,
)
