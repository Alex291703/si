"""
Deduce datos del pozo a partir del nombre del export del SAF-900.

El SCADA nombra los archivos como
    MACROPERA_159__POZO_157_PUERTO_CEIBA_051735.xlsx
    <instalacion>__POZO_<numero>_<campo>_<hhmmss>.xlsx

De ahi salen el nombre correcto del pozo ("PUERTO CEIBA 157"), la macropera o
cabezal ("MACROPERA PUERTO CEIBA 159") y el campo ("PUERTO CEIBA"). El patron
se configura en config_reglas.json -> "nombre_archivo" -> "patron".
"""

from __future__ import annotations

import re
from pathlib import Path

PATRON_DEFAULT = r"^(?P<instalacion>.+?)__POZO_(?P<pozo_numero>\d+)_(?P<campo>.+?)(?:_\d{4,6})?$"


def _limpio(texto: str) -> str:
    return re.sub(r"\s+", " ", texto.replace("_", " ")).strip().upper()


def interpretar(nombre: str | Path, config: dict | None = None) -> dict:
    """Devuelve {} si el nombre no sigue el patron. Si sigue, devuelve:
    pozo, pozo_numero, campo, instalacion_tipo, instalacion_numero, macropera."""
    patron = ((config or {}).get("nombre_archivo") or {}).get("patron") or PATRON_DEFAULT
    base = Path(str(nombre)).stem
    m = re.match(patron, base, flags=re.IGNORECASE)
    if not m:
        return {}
    g = m.groupdict()
    campo = _limpio(g.get("campo", ""))
    numero = (g.get("pozo_numero") or "").strip()
    if not campo or not numero:
        return {}
    instalacion = _limpio(g.get("instalacion", ""))
    inst_numero = " ".join(p for p in instalacion.split() if p.isdigit())
    inst_tipo = " ".join(p for p in instalacion.split() if not p.isdigit())
    macropera = " ".join(p for p in (inst_tipo, campo, inst_numero) if p) if instalacion else ""
    return {
        "pozo": f"{campo} {numero}",
        "pozo_numero": numero,
        "campo": campo,
        "instalacion_tipo": inst_tipo,
        "instalacion_numero": inst_numero,
        "macropera": macropera,
    }


def numero_de(nombre_pozo: str) -> str:
    """'PUETO CEIBA 157' -> '157' (el ultimo grupo de digitos)."""
    m = re.findall(r"\d+", str(nombre_pozo or ""))
    return m[-1] if m else ""


def campo_de(nombre_pozo: str) -> str:
    """'PUERTO CEIBA 157' -> 'PUERTO CEIBA'."""
    return re.sub(r"\s*\d+\s*$", "", str(nombre_pozo or "")).strip().upper()
