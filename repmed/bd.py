"""
Base de datos del generador de REPMED (SQLite, un solo archivo).

Guarda el catalogo de pozos y TODO lo que produce cada corrida: captura
manual, valores calculados, avisos, rutas de los archivos y la serie minuto a
minuto del export.

Regla de pozos:
  - El nombre que trae el SCADA se busca entre los alias y los nombres
    registrados. Si existe, el aforo se guarda en ese pozo.
  - Si no existe, el pozo se registra automaticamente (origen 'automatico')
    con el nombre y la macropera deducidos del nombre del archivo del export
    (ver nombre_archivo.py) y con lugar y clave de folio heredados de otro
    pozo del mismo campo si lo hay. Lo que no se pueda deducir queda vacio
    para completarlo con `actualizar_pozo`. Nunca se pisa lo ya capturado.
  - catalogo_pozos.csv es la semilla: sus renglones se importan a la base
    sin sobreescribir lo que ya se edito en ella.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path

import nombre_archivo
from saf900 import COL_TIEMPO, Aforo

CLAVE_FOLIO_DEFAULT = "RBTEC"
NOMBRE_ARCHIVO = "repmed.sqlite"

ESQUEMA = """
CREATE TABLE IF NOT EXISTS pozo (
    pozo_id     INTEGER PRIMARY KEY,
    nombre      TEXT NOT NULL UNIQUE,
    macropera   TEXT NOT NULL DEFAULT '',
    lugar       TEXT NOT NULL DEFAULT '',
    clave_folio TEXT NOT NULL DEFAULT 'RBTEC',
    origen      TEXT NOT NULL DEFAULT 'catalogo'
                CHECK (origen IN ('catalogo', 'automatico', 'manual')),
    creado_en   TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS alias_scada (
    alias   TEXT PRIMARY KEY,
    pozo_id INTEGER NOT NULL REFERENCES pozo(pozo_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS aforo (
    aforo_id              INTEGER PRIMARY KEY,
    pozo_id               INTEGER NOT NULL REFERENCES pozo(pozo_id),
    folio                 TEXT NOT NULL UNIQUE,
    nombre_scada          TEXT NOT NULL,
    separador             TEXT,
    inicio                TEXT NOT NULL,
    fin                   TEXT NOT NULL,
    horas                 REAL NOT NULL,
    registros             INTEGER NOT NULL,
    operador              TEXT,
    estrangulamiento      TEXT,
    presion_linea_bateria REAL,
    observaciones         TEXT,
    export_nombre         TEXT,
    export_sha256         TEXT,
    forzado               INTEGER NOT NULL DEFAULT 0,
    avisos                TEXT NOT NULL DEFAULT '[]',
    problemas             TEXT NOT NULL DEFAULT '[]',
    ruta_xlsx             TEXT,
    ruta_pdf              TEXT,
    ruta_txt              TEXT,
    texto_whatsapp        TEXT,
    veces_generado        INTEGER NOT NULL DEFAULT 1,
    generado_en           TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS ix_aforo_pozo ON aforo(pozo_id, inicio);

CREATE TABLE IF NOT EXISTS aforo_valor (
    aforo_id  INTEGER NOT NULL REFERENCES aforo(aforo_id) ON DELETE CASCADE,
    campo     TEXT NOT NULL,
    valor_num REAL,
    valor_txt TEXT,
    PRIMARY KEY (aforo_id, campo)
);

CREATE TABLE IF NOT EXISTS tag (
    tag_id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS serie (
    aforo_id INTEGER NOT NULL REFERENCES aforo(aforo_id) ON DELETE CASCADE,
    tag_id   INTEGER NOT NULL REFERENCES tag(tag_id),
    minuto   TEXT NOT NULL,
    valor    REAL NOT NULL,
    PRIMARY KEY (aforo_id, tag_id, minuto)
) WITHOUT ROWID;

CREATE VIEW IF NOT EXISTS v_aforos AS
SELECT p.pozo_id, p.nombre AS pozo, p.macropera, p.lugar, p.clave_folio, p.origen,
       a.aforo_id, a.folio, a.inicio, a.fin, a.horas, a.operador, a.estrangulamiento,
       a.presion_linea_bateria, a.forzado, a.veces_generado, a.generado_en,
       (SELECT valor_num FROM aforo_valor v WHERE v.aforo_id = a.aforo_id AND v.campo = 'qt_mezcla')  AS qt_mezcla,
       (SELECT valor_num FROM aforo_valor v WHERE v.aforo_id = a.aforo_id AND v.campo = 'qo_aceite')  AS qo_aceite,
       (SELECT valor_num FROM aforo_valor v WHERE v.aforo_id = a.aforo_id AND v.campo = 'qw_agua')    AS qw_agua,
       (SELECT valor_num FROM aforo_valor v WHERE v.aforo_id = a.aforo_id AND v.campo = 'qgas')       AS qgas,
       (SELECT valor_num FROM aforo_valor v WHERE v.aforo_id = a.aforo_id AND v.campo = 'pct_aceite') AS pct_aceite,
       (SELECT valor_num FROM aforo_valor v WHERE v.aforo_id = a.aforo_id AND v.campo = 'pct_agua')   AS pct_agua
FROM aforo a JOIN pozo p USING (pozo_id)
ORDER BY a.inicio DESC;
"""


def normalizar(nombre: str) -> str:
    """'  pueto  ceiba 157 ' -> 'PUETO CEIBA 157'."""
    return re.sub(r"\s+", " ", str(nombre or "")).strip().upper()


def sha256_archivo(ruta: str | Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as fh:
        for bloque in iter(lambda: fh.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


class BaseDatos:
    def __init__(self, ruta: str | Path):
        self.ruta = Path(ruta)
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(self.ruta)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA foreign_keys = ON")
        self.con.execute("PRAGMA journal_mode = WAL")
        self.con.executescript(ESQUEMA)

    def cerrar(self) -> None:
        self.con.close()

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.cerrar()

    # ------------------------------------------------------------------
    # Catalogo de pozos
    # ------------------------------------------------------------------
    def _fila_pozo(self, fila) -> dict | None:
        if fila is None:
            return None
        d = dict(fila)
        d["pozo"] = d["nombre"]   # misma llave que usa salidas.armar_datos
        return d

    def buscar_pozo(self, nombre_scada: str) -> dict | None:
        """Busca por alias del SCADA y luego por nombre registrado."""
        llave = normalizar(nombre_scada)
        if not llave:
            return None
        fila = self.con.execute(
            "SELECT p.* FROM alias_scada a JOIN pozo p USING (pozo_id) WHERE a.alias = ?",
            (llave,)).fetchone()
        if fila is None:
            fila = self.con.execute("SELECT * FROM pozo WHERE nombre = ?", (llave,)).fetchone()
        return self._fila_pozo(fila)

    def registrar_pozo(self, nombre: str, macropera: str = "", lugar: str = "",
                       clave_folio: str = CLAVE_FOLIO_DEFAULT, origen: str = "manual",
                       alias: str | None = None) -> dict:
        nombre = normalizar(nombre)
        if not nombre:
            raise ValueError("El nombre del pozo no puede ir vacio.")
        with self.con:
            self.con.execute(
                "INSERT OR IGNORE INTO pozo (nombre, macropera, lugar, clave_folio, origen) "
                "VALUES (?, ?, ?, ?, ?)",
                (nombre, macropera.strip(), lugar.strip(),
                 (clave_folio or CLAVE_FOLIO_DEFAULT).strip().upper(), origen))
            pozo_id = self.con.execute("SELECT pozo_id FROM pozo WHERE nombre = ?",
                                       (nombre,)).fetchone()[0]
            for a in {nombre, normalizar(alias) if alias else ""} - {""}:
                self.con.execute("INSERT OR IGNORE INTO alias_scada (alias, pozo_id) VALUES (?, ?)",
                                 (a, pozo_id))
        return self.pozo(pozo_id)

    def hermano_del_campo(self, campo: str, excepto_id: int | None = None) -> dict | None:
        """Otro pozo del mismo campo (p. ej. PUERTO CEIBA 157 para PUERTO CEIBA 158)
        del que se pueden heredar lugar y clave de folio."""
        campo = normalizar(campo)
        if not campo:
            return None
        fila = self.con.execute(
            "SELECT * FROM pozo WHERE nombre LIKE ? AND (lugar <> '' OR clave_folio <> ?) "
            "AND pozo_id IS NOT ? ORDER BY origen = 'catalogo' DESC, pozo_id LIMIT 1",
            (campo + " %", CLAVE_FOLIO_DEFAULT, excepto_id)).fetchone()
        return self._fila_pozo(fila)

    def resolver_pozo(self, nombre_scada: str, pista: dict | None = None) -> tuple[dict, bool, list[str]]:
        """Devuelve (pozo, creado, notas).

        pista: lo que se dedujo del nombre del archivo (nombre_archivo.interpretar).
        Si el nombre del SCADA no esta registrado, se registra automaticamente
        usando la pista para el nombre correcto y la macropera, y heredando lugar
        y clave de folio de otro pozo del mismo campo. Si ya existe pero le faltan
        datos, se completan con lo mismo (nunca se pisa lo que ya tiene)."""
        llave = normalizar(nombre_scada)
        if not llave:
            raise ValueError(
                "El export no trae el nombre del pozo (tag Nombre_pozo vacio o ausente); "
                "no puedo saber de que pozo es el aforo.")
        pista = dict(pista or {})
        notas: list[str] = []
        # La pista solo vale si habla del mismo pozo (mismo numero que el SCADA).
        if pista and nombre_archivo.numero_de(llave) != pista.get("pozo_numero", ""):
            notas.append(f"El nombre del archivo habla del pozo {pista.get('pozo')} pero el SCADA "
                         f"trae {llave}; se ignora el nombre del archivo.")
            pista = {}

        pozo = self.buscar_pozo(llave)
        creado = False
        if pozo is None and pista.get("pozo"):
            # Quiza ya existe con el nombre bien escrito (el SCADA trae un typo).
            pozo = self.buscar_pozo(pista["pozo"])
            if pozo:
                self.agregar_alias(pozo["pozo_id"], llave)
                notas.append(f"'{llave}' se registro como alias de {pozo['nombre']}.")
        if pozo is None:
            nombre = pista.get("pozo") or llave
            pozo = self.registrar_pozo(nombre, macropera=pista.get("macropera", ""),
                                       origen="automatico", alias=llave)
            creado = True

        # Completar huecos: macropera del nombre del archivo; lugar y clave del campo.
        cambios = {}
        if not pozo["macropera"] and pista.get("macropera"):
            cambios["macropera"] = pista["macropera"]
        if not pozo["lugar"] or pozo["clave_folio"] == CLAVE_FOLIO_DEFAULT:
            campo = pista.get("campo") or nombre_archivo.campo_de(pozo["nombre"])
            hermano = self.hermano_del_campo(campo, excepto_id=pozo["pozo_id"])
            if hermano:
                if not pozo["lugar"] and hermano["lugar"]:
                    cambios["lugar"] = hermano["lugar"]
                if pozo["clave_folio"] == CLAVE_FOLIO_DEFAULT and hermano["clave_folio"] != CLAVE_FOLIO_DEFAULT:
                    cambios["clave_folio"] = hermano["clave_folio"]
                if cambios:
                    notas.append(f"Lugar/clave heredados de {hermano['nombre']}.")
        if cambios:
            with self.con:
                asignaciones = ", ".join(f"{k} = ?" for k in cambios)
                self.con.execute(f"UPDATE pozo SET {asignaciones} WHERE pozo_id = ?",
                                 (*cambios.values(), pozo["pozo_id"]))
            pozo = self.pozo(pozo["pozo_id"])
        return pozo, creado, notas

    def actualizar_pozo(self, pozo_id: int, **campos) -> dict:
        permitidos = {"nombre", "macropera", "lugar", "clave_folio"}
        cambios = {k: (normalizar(v) if k == "nombre" else str(v).strip())
                   for k, v in campos.items() if k in permitidos}
        if "clave_folio" in cambios:
            cambios["clave_folio"] = cambios["clave_folio"].upper() or CLAVE_FOLIO_DEFAULT
        if cambios:
            asignaciones = ", ".join(f"{k} = ?" for k in cambios)
            with self.con:
                self.con.execute(f"UPDATE pozo SET {asignaciones}, origen = CASE origen "
                                 f"WHEN 'automatico' THEN 'manual' ELSE origen END WHERE pozo_id = ?",
                                 (*cambios.values(), pozo_id))
                if "nombre" in cambios:
                    self.con.execute("INSERT OR IGNORE INTO alias_scada (alias, pozo_id) VALUES (?, ?)",
                                     (cambios["nombre"], pozo_id))
        return self.pozo(pozo_id)

    def agregar_alias(self, pozo_id: int, alias: str) -> None:
        with self.con:
            self.con.execute("INSERT OR REPLACE INTO alias_scada (alias, pozo_id) VALUES (?, ?)",
                             (normalizar(alias), pozo_id))

    def pozo(self, pozo_id: int) -> dict:
        return self._fila_pozo(self.con.execute("SELECT * FROM pozo WHERE pozo_id = ?",
                                                (pozo_id,)).fetchone())

    def pozos(self) -> list[dict]:
        filas = self.con.execute(
            "SELECT p.*, (SELECT COUNT(*) FROM aforo a WHERE a.pozo_id = p.pozo_id) AS aforos, "
            "(SELECT group_concat(alias, ' | ') FROM alias_scada s WHERE s.pozo_id = p.pozo_id "
            " AND s.alias <> p.nombre) AS alias "
            "FROM pozo p ORDER BY p.nombre").fetchall()
        return [self._fila_pozo(f) for f in filas]

    def sincronizar_catalogo_csv(self, ruta_csv: str | Path) -> int:
        """Importa a la base los renglones del CSV que aun no existen.
        Nunca sobreescribe lo que ya esta en la base. Devuelve cuantos entraron."""
        ruta_csv = Path(ruta_csv)
        if not ruta_csv.exists():
            return 0
        nuevos = 0
        with open(ruta_csv, encoding="utf-8-sig", newline="") as fh:
            for fila in csv.DictReader(fh):
                alias = normalizar(fila.get("nombre_scada", ""))
                nombre = normalizar(fila.get("pozo", "")) or alias
                if not nombre:
                    continue
                if self.buscar_pozo(alias or nombre):
                    # Ya existe: solo aseguramos que el alias apunte al pozo.
                    pozo = self.buscar_pozo(nombre) or self.buscar_pozo(alias)
                    if alias and pozo and not self.buscar_pozo(alias):
                        self.agregar_alias(pozo["pozo_id"], alias)
                    continue
                self.registrar_pozo(nombre, fila.get("macropera", ""), fila.get("lugar", ""),
                                    fila.get("clave_folio", "") or CLAVE_FOLIO_DEFAULT,
                                    origen="catalogo", alias=alias)
                nuevos += 1
        return nuevos

    # ------------------------------------------------------------------
    # Aforos
    # ------------------------------------------------------------------
    def guardar_aforo(self, aforo: Aforo, datos: dict, pozo_id: int, *,
                      avisos: list[str], problemas: list[str], forzado: bool,
                      rutas_salida: dict, texto: str, guardar_series: bool = True) -> int:
        """Guarda (o reemplaza, si el folio ya existia) el aforo completo."""
        folio = datos["folio"]
        with self.con:
            previo = self.con.execute("SELECT aforo_id, veces_generado FROM aforo WHERE folio = ?",
                                      (folio,)).fetchone()
            veces = 1
            if previo:
                veces = previo["veces_generado"] + 1
                self.con.execute("DELETE FROM aforo WHERE aforo_id = ?", (previo["aforo_id"],))
            cur = self.con.execute(
                """INSERT INTO aforo (pozo_id, folio, nombre_scada, separador, inicio, fin, horas,
                        registros, operador, estrangulamiento, presion_linea_bateria, observaciones,
                        export_nombre, export_sha256, forzado, avisos, problemas,
                        ruta_xlsx, ruta_pdf, ruta_txt, texto_whatsapp, veces_generado)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (pozo_id, folio, datos.get("pozo_raw", ""), datos.get("separador", ""),
                 aforo.inicio.isoformat(sep=" "), aforo.fin.isoformat(sep=" "),
                 round(aforo.horas, 4), len(aforo.registros),
                 datos.get("operador"), datos.get("estrangulamiento"),
                 datos.get("presion_linea_bateria"), datos.get("observaciones"),
                 aforo.origen.name, sha256_archivo(aforo.origen) if aforo.origen.exists() else None,
                 int(bool(forzado)), json.dumps(avisos, ensure_ascii=False),
                 json.dumps(problemas, ensure_ascii=False),
                 _txt(rutas_salida.get("xlsx")), _txt(rutas_salida.get("pdf")),
                 _txt(rutas_salida.get("txt")), texto, veces))
            aforo_id = cur.lastrowid

            valores = []
            for campo, valor in datos.items():
                if campo in ("folio", "pozo_raw", "operador", "estrangulamiento",
                             "presion_linea_bateria", "observaciones"):
                    continue
                if isinstance(valor, bool) or valor is None:
                    continue
                if isinstance(valor, (int, float)):
                    valores.append((aforo_id, campo, float(valor), None))
                elif isinstance(valor, datetime):
                    valores.append((aforo_id, campo, None, valor.isoformat(sep=" ")))
                elif isinstance(valor, str):
                    valores.append((aforo_id, campo, None, valor))
            self.con.executemany(
                "INSERT INTO aforo_valor (aforo_id, campo, valor_num, valor_txt) VALUES (?,?,?,?)",
                valores)

            if guardar_series:
                self._guardar_series(aforo_id, aforo)
        return aforo_id

    def _guardar_series(self, aforo_id: int, aforo: Aforo) -> None:
        tags = [t for t in aforo.tags if t and t != COL_TIEMPO]
        self.con.executemany("INSERT OR IGNORE INTO tag (nombre) VALUES (?)", [(t,) for t in tags])
        ids = {f["nombre"]: f["tag_id"] for f in self.con.execute("SELECT tag_id, nombre FROM tag")}
        filas = []
        for r in aforo.registros:
            minuto = r[COL_TIEMPO].isoformat(sep=" ")
            for t in tags:
                v = r.get(t)
                if isinstance(v, float):
                    filas.append((aforo_id, ids[t], minuto, v))
        self.con.executemany(
            "INSERT OR REPLACE INTO serie (aforo_id, tag_id, minuto, valor) VALUES (?,?,?,?)", filas)

    def aforos(self, pozo_id: int | None = None) -> list[dict]:
        if pozo_id is None:
            filas = self.con.execute("SELECT * FROM v_aforos").fetchall()
        else:
            filas = self.con.execute("SELECT * FROM v_aforos WHERE pozo_id = ?", (pozo_id,)).fetchall()
        return [dict(f) for f in filas]

    def valores_aforo(self, aforo_id: int) -> dict:
        out = {}
        for f in self.con.execute("SELECT campo, valor_num, valor_txt FROM aforo_valor WHERE aforo_id = ?",
                                  (aforo_id,)):
            out[f["campo"]] = f["valor_num"] if f["valor_num"] is not None else f["valor_txt"]
        return out

    def serie(self, aforo_id: int, tag: str) -> list[tuple[str, float]]:
        return [(f["minuto"], f["valor"]) for f in self.con.execute(
            "SELECT s.minuto, s.valor FROM serie s JOIN tag t USING (tag_id) "
            "WHERE s.aforo_id = ? AND t.nombre = ? ORDER BY s.minuto", (aforo_id, tag))]

    def resumen(self) -> dict:
        return {
            "pozos": self.con.execute("SELECT COUNT(*) FROM pozo").fetchone()[0],
            "aforos": self.con.execute("SELECT COUNT(*) FROM aforo").fetchone()[0],
            "puntos_serie": self.con.execute("SELECT COUNT(*) FROM serie").fetchone()[0],
        }


def _txt(v) -> str | None:
    return None if v is None else str(v)
