"""
Lectura, saneo y motor de reglas para los exports del SCADA SAF-900.

El export trae 77 tags con muestreo por minuto, PERO:
  - las filas NO vienen en orden cronologico (en el archivo de prueba habia
    189 filas fuera de secuencia). Sin ordenar, los totalizadores parecen
    retroceder y cualquier delta o grafica sale mal.
  - todos los valores vienen como texto, no como numero.
  - el nombre del pozo puede venir con errores de dedo del SCADA
    ("PUETO CEIBA 157").
"""

from __future__ import annotations

import csv
import json
import re
import statistics
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import openpyxl

COL_TIEMPO = "DateTime"
COL_SECUENCIA = "LastValue"


# --------------------------------------------------------------------------
# Lectura
# --------------------------------------------------------------------------

def _parse_fecha(texto: str) -> datetime:
    """'31/08/2026 05:18:00 p. m.' -> datetime. Tolera NBSP y variantes."""
    s = unicodedata.normalize("NFKC", str(texto)).strip()
    s = re.sub(r"\s+", " ", s)
    s = s.replace("a. m.", "AM").replace("p. m.", "PM")
    s = s.replace("a.m.", "AM").replace("p.m.", "PM")
    for fmt in ("%d/%m/%Y %I:%M:%S %p", "%d/%m/%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    raise ValueError(f"No pude interpretar la fecha: {texto!r}")


def _num(valor):
    """Convierte a float. El SAF-900 exporta todo como texto."""
    if valor is None:
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    s = str(valor).strip().replace(",", "")
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


@dataclass
class Aforo:
    """Un aforo ya leido, ordenado y tipado."""

    registros: list[dict]
    tags: list[str]
    origen: Path
    avisos: list[str] = field(default_factory=list)

    @property
    def inicio(self) -> datetime:
        return self.registros[0][COL_TIEMPO]

    @property
    def fin(self) -> datetime:
        return self.registros[-1][COL_TIEMPO]

    @property
    def horas(self) -> float:
        return (self.fin - self.inicio).total_seconds() / 3600

    def serie(self, tag: str) -> list[float]:
        if tag not in self.tags:
            raise KeyError(f"El export no tiene el tag {tag!r}")
        return [r[tag] for r in self.registros if isinstance(r.get(tag), float)]

    def texto(self, tag: str) -> str:
        for r in reversed(self.registros):
            v = r.get(tag)
            if v not in (None, ""):
                return str(v).strip()
        return ""


def leer_export(ruta: str | Path) -> Aforo:
    ruta = Path(ruta)
    wb = openpyxl.load_workbook(ruta, read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    filas = ws.iter_rows(values_only=True)

    encabezado = [str(c).strip() if c is not None else "" for c in next(filas)]
    if COL_TIEMPO not in encabezado:
        raise ValueError(
            f"{ruta.name}: no encontre la columna {COL_TIEMPO!r}. "
            "¿Seguro que es un export del SAF-900?"
        )

    crudos, descartadas = [], 0
    for fila in filas:
        if fila is None or all(c is None for c in fila):
            continue
        reg = dict(zip(encabezado, fila))
        try:
            reg[COL_TIEMPO] = _parse_fecha(reg[COL_TIEMPO])
        except (ValueError, TypeError):
            descartadas += 1
            continue
        for tag in encabezado:
            if tag in (COL_TIEMPO, ""):
                continue
            n = _num(reg.get(tag))
            if n is not None:
                reg[tag] = n
        crudos.append(reg)
    wb.close()

    if not crudos:
        raise ValueError(f"{ruta.name}: no hay registros legibles.")

    desorden = sum(
        1 for a, b in zip(crudos, crudos[1:]) if b[COL_TIEMPO] < a[COL_TIEMPO]
    )
    registros = sorted(crudos, key=lambda r: r[COL_TIEMPO])

    # Deduplicado por minuto: nos quedamos con el ultimo de cada timestamp.
    unicos: dict[datetime, dict] = {}
    for r in registros:
        unicos[r[COL_TIEMPO]] = r
    duplicados = len(registros) - len(unicos)
    registros = [unicos[k] for k in sorted(unicos)]

    aforo = Aforo(registros=registros, tags=encabezado, origen=ruta)
    if desorden:
        aforo.avisos.append(
            f"El export traia {desorden} filas fuera de orden cronologico; se reordeno."
        )
    if duplicados:
        aforo.avisos.append(f"Se descartaron {duplicados} timestamps duplicados.")
    if descartadas:
        aforo.avisos.append(f"Se descartaron {descartadas} filas con fecha ilegible.")
    return aforo


# --------------------------------------------------------------------------
# Motor de reglas
# --------------------------------------------------------------------------

_AGREGADORES = {
    "ultimo": lambda s: s[-1],
    "primero": lambda s: s[0],
    "promedio": lambda s: statistics.fmean(s),
    "mediana": lambda s: statistics.median(s),
    "maximo": max,
    "minimo": min,
    "delta": lambda s: s[-1] - s[0],
}


def _aplicar(aforo: Aforo, spec: dict, resueltos: dict):
    regla = spec.get("regla")

    if regla == "constante":
        return spec["valor"]

    if regla == "ratio_acumulado":
        num = resueltos[spec["numerador"]]
        den = resueltos[spec["denominador"]]
        return 0.0 if not den else num / den * 100

    if regla == "calculado":
        formula = spec["formula"]
        if formula == "densidad_ponderada":
            qo, qw = resueltos["qo_aceite"], resueltos["qw_agua"]
            ro = resueltos.get("densidad_aceite") or aforo.serie("Densidad_aceite")[-1]
            rw = resueltos.get("densidad_agua") or aforo.serie("Densidad_agua")[-1]
            total = qo + qw
            return (qo * ro + qw * rw) / total if total else 0.0
        if formula == "rga_de_totales":
            qo = resueltos["qo_aceite"]
            qgas_mmpc = resueltos["qgas"]
            return (qgas_mmpc * 1_000_000) / qo if qo else 0.0
        raise ValueError(f"Formula desconocida: {formula}")

    if regla in _AGREGADORES:
        serie = aforo.serie(spec["tag"])
        if not serie:
            raise ValueError(f"El tag {spec['tag']!r} no trae valores numericos.")
        return _AGREGADORES[regla](serie)

    raise ValueError(f"Regla desconocida: {regla!r}")


# Orden de resolucion: los ratios y calculados dependen de bloques previos.
_ORDEN = [
    "identificacion",
    "totalizados",
    "densidades",
    "cortes",
    "gas",
    "presiones_temperaturas",
    "placas_orificio",
]


def resolver(aforo: Aforo, config: dict) -> dict:
    """Aplica las reglas del config y devuelve un diccionario plano de valores."""
    out: dict = {}
    for bloque in _ORDEN:
        for campo, spec in config.get(bloque, {}).items():
            if campo.startswith("_") or not isinstance(spec, dict):
                continue
            if spec.get("regla") in (None,):
                continue
            if bloque == "identificacion":
                out[campo] = aforo.texto(spec["tag"])
                continue
            valor = _aplicar(aforo, spec, out)
            dec = spec.get("decimales")
            out[campo] = round(valor, dec) if dec is not None else valor
    return out


# --------------------------------------------------------------------------
# Validaciones
# --------------------------------------------------------------------------

def validar(aforo: Aforo, datos: dict, config: dict) -> tuple[list[str], list[str]]:
    """Devuelve (errores, avisos). Los errores bloquean; los avisos solo se imprimen."""
    v = config.get("validaciones", {})
    problemas: list[str] = []
    avisos: list[str] = []

    qt, qo, qw = datos["qt_mezcla"], datos["qo_aceite"], datos["qw_agua"]
    if qt:
        desvio = abs(qt - (qo + qw)) / qt * 100
        if desvio > v.get("tolerancia_suma_liquidos_pct", 1.0):
            problemas.append(
                f"Qt ({qt:.2f}) no cuadra con Qo+Qw ({qo + qw:.2f}): {desvio:.2f}% de desvio."
            )

    suma = datos["pct_aceite"] + datos["pct_agua"]
    if abs(suma - 100) > 0.5:
        problemas.append(f"%aceite + %agua = {suma:.2f}, deberia ser 100.")

    h = aforo.horas
    if not (v.get("min_horas_aforo", 0) <= h <= v.get("max_horas_aforo", 999)):
        problemas.append(f"Duracion del aforo fuera de rango: {h:.2f} h.")

    esperados = int(round(h * 60)) + 1
    faltantes = esperados - len(aforo.registros)
    if faltantes > v.get("max_huecos_minutos", 5):
        problemas.append(f"Faltan {faltantes} minutos de datos en el periodo del aforo.")

    for tag, (lo, hi) in v.get("rangos", {}).items():
        if tag not in aforo.tags:
            continue
        serie = aforo.serie(tag)
        if serie and not (lo <= statistics.fmean(serie) <= hi):
            avisos.append(
                f"{tag}: promedio {statistics.fmean(serie):.2f} fuera del rango [{lo}, {hi}]."
            )

    for tot in ("AcumTotalizadoLiquido", "Tot_aceimedprod", "Tot_aguamedprod"):
        if tot in aforo.tags:
            s = aforo.serie(tot)
            caidas = sum(1 for a, b in zip(s, s[1:]) if b < a - 0.001)
            if caidas:
                problemas.append(
                    f"{tot}: {caidas} retrocesos aun despues de ordenar. Revisar el export."
                )
    return problemas, avisos


# --------------------------------------------------------------------------
# Catalogo maestro
# --------------------------------------------------------------------------

def cargar_catalogo(ruta: str | Path) -> dict[str, dict]:
    with open(ruta, encoding="utf-8-sig", newline="") as fh:
        return {
            fila["nombre_scada"].strip().upper(): fila
            for fila in csv.DictReader(fh)
            if fila.get("nombre_scada")
        }


def cargar_config(ruta: str | Path) -> dict:
    return json.loads(Path(ruta).read_text(encoding="utf-8"))
