"""
Fabrica de exports sinteticos con el formato del SCADA SAF-900.

Sirve para las pruebas automatizadas y para reproducir escenarios sin depender
de un export real: 77 tags por minuto, TODOS los valores como texto, fechas
en formato regional ("31/08/2026 05:01:00 p. m.") y filas desordenadas.

Uso desde la linea de comandos (genera los escenarios de prueba en una carpeta):

    python tests/fabrica_exports.py --salida exports/
"""

from __future__ import annotations

import argparse
import random
from datetime import datetime, timedelta
from pathlib import Path

import openpyxl

# Tags que usa el generador (nombres tal como los exporta el SAF-900).
TAGS_CONOCIDOS = [
    "DateTime", "LastValue", "Nombre_pozo", "Tag_Separador",
    "AcumTotalizadoLiquido", "Tot_aceimedprod", "Tot_aguamedprod", "Tot_gasmedprod",
    "Totalizado_mezcla",
    "Flujo_mezcla", "Flujo_aceite", "Flujo_agua", "Flujo_gas",
    "Presion_Cabeza", "Presion_linea", "Presion_separador", "Presion_dif_med",
    "Temperatura_sep", "Temperatura_mezcla", "Nivel_separador",
    "Densidad_mezcla", "Densidad_aceite", "Densidad_agua",
    "RGA_tot", "Corte_agua_inst",
    "DiaInt_PlacaMed", "DiaInt_PlacaProd", "Diametro_Placa_Sep",
]
# El export real trae 77 columnas; el resto son tags que el reporte no usa.
TAGS_RELLENO = [f"Tag_auxiliar_{i:02d}" for i in range(1, 77 - len(TAGS_CONOCIDOS) + 1)]
TAGS_SAF900 = TAGS_CONOCIDOS + TAGS_RELLENO
assert len(TAGS_SAF900) == 77

# Parametros "de planta" del aforo sintetico (parecidos a Puerto Ceiba 157).
PARAMETROS_BASE = {
    "pozo": "PUETO CEIBA 157",        # con el error de dedo del SCADA
    "separador": "FA-06",
    "flujo_mezcla_bpd": 4460.0,
    "fraccion_aceite": 0.466,
    "flujo_gas_mmpcd": 0.58,
    "presion_cabeza": 48.0,
    "presion_linea": 38.0,
    "presion_separador": 37.2,
    "presion_dif_med": 12.0,
    "temp_separador": 67.0,
    "temp_mezcla": 60.0,
    "nivel_separador": 58.9,
    "densidad_aceite": 0.9210,
    "densidad_agua": 1.0230,
    "rga_tot": 250.0,
    "placa_medicion": 1.5,
    "placa_produccion": 2.75,
    "placa_gas": 1.75,
}


def generar_registros(inicio: datetime = datetime(2026, 8, 31, 17, 1),
                      minutos: int = 1441,
                      semilla: int = 7,
                      **cambios) -> list[dict]:
    """Simula un aforo minuto a minuto y devuelve una lista de diccionarios
    (un registro por minuto, en orden cronologico, con valores numericos)."""
    p = dict(PARAMETROS_BASE, **cambios)
    rnd = random.Random(semilla)
    registros = []
    acum_liq = acum_ac = acum_ag = acum_gas = 0.0
    for i in range(minutos):
        t = inicio + timedelta(minutes=i)
        ruido = lambda v, pct: v * (1 + rnd.uniform(-pct, pct))
        flujo_mezcla = ruido(p["flujo_mezcla_bpd"], 0.12)
        corte_ac = min(max(p["fraccion_aceite"] + rnd.uniform(-0.13, 0.13), 0), 1)
        flujo_aceite = flujo_mezcla * corte_ac
        flujo_agua = flujo_mezcla - flujo_aceite
        flujo_gas = ruido(p["flujo_gas_mmpcd"], 0.4)
        # Los acumulados integran los flujos (bpd -> barriles por minuto).
        acum_liq += flujo_mezcla / 1440
        acum_ac += flujo_aceite / 1440
        acum_ag += flujo_agua / 1440
        acum_gas += flujo_gas / 1440
        ro, rw = p["densidad_aceite"], p["densidad_agua"]
        dens_mezcla = corte_ac * ro + (1 - corte_ac) * rw
        registros.append({
            "DateTime": t,
            "LastValue": i + 1,
            "Nombre_pozo": p["pozo"],
            "Tag_Separador": p["separador"],
            "AcumTotalizadoLiquido": acum_liq,
            "Tot_aceimedprod": acum_ac,
            "Tot_aguamedprod": acum_ag,
            "Tot_gasmedprod": acum_gas,
            "Totalizado_mezcla": acum_liq * 1.37,   # otro tag; NO sirve para el reporte
            "Flujo_mezcla": flujo_mezcla,
            "Flujo_aceite": flujo_aceite,
            "Flujo_agua": flujo_agua,
            "Flujo_gas": flujo_gas,
            "Presion_Cabeza": ruido(p["presion_cabeza"], 0.03),
            "Presion_linea": ruido(p["presion_linea"], 0.02),
            "Presion_separador": ruido(p["presion_separador"], 0.02),
            "Presion_dif_med": ruido(p["presion_dif_med"], 0.3),
            "Temperatura_sep": ruido(p["temp_separador"], 0.02),
            "Temperatura_mezcla": ruido(p["temp_mezcla"], 0.02),
            "Nivel_separador": ruido(p["nivel_separador"], 0.05),
            "Densidad_mezcla": dens_mezcla,
            "Densidad_aceite": ro,
            "Densidad_agua": rw,
            "RGA_tot": ruido(p["rga_tot"], 0.1),
            "Corte_agua_inst": (1 - corte_ac) * 100,
            "DiaInt_PlacaMed": p["placa_medicion"],
            "DiaInt_PlacaProd": p["placa_produccion"],
            "Diametro_Placa_Sep": p["placa_gas"],
            **{tag: rnd.uniform(0, 100) for tag in TAGS_RELLENO},
        })
    return registros


def _fecha_saf900(t: datetime, estilo: str = "regional") -> str:
    """Formato de fecha del export. 'regional' imita a Windows en es-MX:
    '31/08/2026 05:01:00 p. m.' (con espacio duro antes de la m)."""
    if estilo == "iso":
        return t.strftime("%Y-%m-%d %H:%M:%S")
    if estilo == "24h":
        return t.strftime("%d/%m/%Y %H:%M:%S")
    sufijo = "a. m." if t.hour < 12 else "p. m."
    return f"{t.strftime('%d/%m/%Y %I:%M:%S')} {sufijo}"


def _texto(v, decimal: str = ".") -> str:
    if isinstance(v, float):
        s = f"{v:.6g}"
        return s.replace(".", decimal) if decimal != "." else s
    return str(v)


def escribir_export(ruta: str | Path,
                    registros: list[dict],
                    desorden: str | None = "parcial",
                    duplicados: int = 0,
                    huecos: list[tuple[int, int]] | None = None,
                    quitar_tags: list[str] | None = None,
                    estilo_fecha: str = "regional",
                    decimal: str = ".",
                    semilla: int = 11) -> Path:
    """Escribe un Excel con el formato del SAF-900.

    desorden:   None (cronologico), 'parcial' (bloques fuera de lugar, como
                viene el export real) o 'total' (barajado por completo).
    duplicados: cuantas filas repetir con el mismo timestamp.
    huecos:     lista de (indice_inicial, minutos) a borrar de la serie.
    quitar_tags: columnas que NO se incluyen en el export.
    """
    rnd = random.Random(semilla)
    filas = list(registros)

    for ini, n in (huecos or []):
        del filas[ini:ini + n]

    if duplicados:
        for _ in range(duplicados):
            filas.append(dict(filas[rnd.randrange(len(filas))]))

    if desorden == "parcial":
        # Mueve varios bloques de filas a otra posicion, como hace el SCADA.
        for _ in range(6):
            a = rnd.randrange(0, max(1, len(filas) - 40))
            bloque = filas[a:a + 30]
            del filas[a:a + 30]
            b = rnd.randrange(0, max(1, len(filas)))
            filas[b:b] = bloque
    elif desorden == "total":
        rnd.shuffle(filas)

    tags = [t for t in TAGS_SAF900 if t not in (quitar_tags or [])]
    wb = openpyxl.Workbook(write_only=True)   # modo rapido: 77 x 1441 celdas
    ws = wb.create_sheet("Export")
    ws.append(tags)
    for r in filas:
        fila = []
        for tag in tags:
            v = r.get(tag)
            if tag == "DateTime":
                fila.append(_fecha_saf900(v, estilo_fecha))
            else:
                fila.append(_texto(v, decimal))   # TODO como texto, asi exporta el SAF-900
        ws.append(fila)
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    wb.save(ruta)
    return ruta


# --------------------------------------------------------------------------
# Escenarios listos para reproducir problemas
# --------------------------------------------------------------------------

def escenarios() -> dict[str, dict]:
    """Nombre de archivo -> argumentos para generar_registros / escribir_export."""
    return {
        "01_limpio_ordenado":       dict(gen={}, esc=dict(desorden=None)),
        "02_desordenado_parcial":   dict(gen={}, esc=dict(desorden="parcial")),
        "03_desordenado_total":     dict(gen={}, esc=dict(desorden="total")),
        "04_duplicados":            dict(gen={}, esc=dict(duplicados=25)),
        "05_hueco_8min":            dict(gen={}, esc=dict(huecos=[(600, 8)])),
        "06_huecos_dispersos":      dict(gen={}, esc=dict(huecos=[(100, 1), (400, 1), (700, 2), (900, 1), (1100, 1)])),
        "07_sin_tag_Tot_gasmedprod": dict(gen={}, esc=dict(quitar_tags=["Tot_gasmedprod"])),
        "08_sin_tag_Nombre_pozo":   dict(gen={}, esc=dict(quitar_tags=["Nombre_pozo"])),
        "09_pozo_fuera_catalogo":   dict(gen=dict(pozo="SEN 123"), esc={}),
        "10_aforo_19h":             dict(gen=dict(minutos=19 * 60 + 1), esc={}),
        "11_fecha_24h":             dict(gen={}, esc=dict(estilo_fecha="24h")),
        "12_decimal_coma":          dict(gen={}, esc=dict(decimal=",")),
        "13_temp_mezcla_106":       dict(gen=dict(temp_mezcla=106.0), esc={}),
        "14_inicio_medianoche_23h": dict(gen=dict(inicio=datetime(2026, 9, 1, 0, 0), minutos=23 * 60 + 1), esc={}),
    }


def generar_escenarios(carpeta: str | Path) -> list[Path]:
    carpeta = Path(carpeta)
    rutas = []
    for nombre, cfg in escenarios().items():
        regs = generar_registros(**cfg["gen"])
        rutas.append(escribir_export(carpeta / f"{nombre}.xlsx", regs, **cfg["esc"]))
    return rutas


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Genera exports sinteticos del SAF-900.")
    ap.add_argument("--salida", default="exports", help="Carpeta destino")
    args = ap.parse_args()
    for ruta in generar_escenarios(args.salida):
        print(ruta)
