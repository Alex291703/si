"""
Rutas de archivos del programa, tanto corriendo desde el codigo fuente como
empaquetado con PyInstaller.

Regla: config_reglas.json, catalogo_pozos.csv y plantilla_repmed.xlsx se
buscan PRIMERO junto al ejecutable (para que se puedan editar sin recompilar)
y, si no estan ahi, se usa la copia que viene dentro del paquete.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ARCHIVOS_DATOS = ("config_reglas.json", "catalogo_pozos.csv", "plantilla_repmed.xlsx")


def congelado() -> bool:
    """True cuando corre como ejecutable de PyInstaller."""
    return bool(getattr(sys, "frozen", False))


def carpeta_programa() -> Path:
    """Carpeta donde vive el .exe (o, en desarrollo, el codigo fuente)."""
    if congelado():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def carpeta_empaquetada() -> Path:
    """Carpeta con los archivos incluidos dentro del ejecutable."""
    if congelado():
        return Path(getattr(sys, "_MEIPASS", carpeta_programa()))
    return carpeta_programa()


def archivo_datos(nombre: str) -> Path:
    """Localiza un archivo de datos (config, catalogo, plantilla)."""
    externo = carpeta_programa() / nombre
    if externo.exists():
        return externo
    interno = carpeta_empaquetada() / nombre
    if interno.exists():
        return interno
    raise FileNotFoundError(
        f"No encuentro {nombre}. Debe estar junto al programa en {carpeta_programa()}."
    )


def archivo_bd() -> Path:
    """Base de datos SQLite con el catalogo de pozos y todos los aforos."""
    return carpeta_programa() / "repmed.sqlite"


def carpeta_salidas() -> Path:
    """Carpeta por default para los reportes generados."""
    return carpeta_programa() / "salidas"


def carpeta_preferencias() -> Path:
    """Donde la interfaz guarda las preferencias del usuario (ultimo operador, etc.)."""
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", Path.home()))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "REPMED"
