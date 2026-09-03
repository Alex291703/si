"""La linea de comandos de punta a punta."""

import os
import subprocess
import sys

from fabrica_exports import generar_registros


def _correr(raiz, export, salida, *extra):
    return subprocess.run(
        [sys.executable, str(raiz / "generar_repmed.py"), str(export),
         "--operador", "OPERADOR PRUEBA", "--estrangulamiento", '5/8"',
         "--presion-bateria", "37", "--observaciones", "Prueba", "--salida", str(salida),
         "--bd", str(salida.parent / "repmed_prueba.sqlite"), *extra],
        capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=raiz,
        env={**os.environ, "PYTHONUTF8": "1"})


def test_corrida_completa(raiz, fabrica, tmp_path):
    salida = tmp_path / "salidas"
    r = _correr(raiz, fabrica(desorden="parcial"), salida)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "se reordeno" in r.stdout
    assert "Folio: REPMED_APCE_PUERTOCEIBA157_31.08.2026" in r.stdout
    nombres = sorted(p.name for p in salida.iterdir())
    assert nombres == [
        "REPMED_APCE_PUERTOCEIBA157_31.08.2026.pdf",
        "REPMED_APCE_PUERTOCEIBA157_31.08.2026.txt",
        "REPMED_APCE_PUERTOCEIBA157_31.08.2026.xlsx",
    ]


def test_aforo_corto_regresa_1_y_no_genera(raiz, fabrica, tmp_path):
    salida = tmp_path / "salidas"
    r = _correr(raiz, fabrica(regs=generar_registros(minutos=19 * 60 + 1)), salida)
    assert r.returncode == 1
    assert "Duracion del aforo fuera de rango" in r.stdout
    assert not salida.exists()


def test_forzar_genera_aunque_este_en_rojo(raiz, fabrica, tmp_path):
    salida = tmp_path / "salidas"
    r = _correr(raiz, fabrica(regs=generar_registros(minutos=19 * 60 + 1)), salida, "--forzar")
    assert r.returncode == 0, r.stdout + r.stderr
    assert any(p.suffix == ".xlsx" for p in salida.iterdir())


def test_sin_pdf(raiz, fabrica, tmp_path):
    salida = tmp_path / "salidas"
    r = _correr(raiz, fabrica(), salida, "--sin-pdf")
    assert r.returncode == 0
    assert not any(p.suffix == ".pdf" for p in salida.iterdir())


def test_tag_faltante_termina_con_error(raiz, fabrica, tmp_path):
    r = _correr(raiz, fabrica(quitar_tags=["Tot_gasmedprod"]), tmp_path / "s")
    assert r.returncode != 0
    assert "Tot_gasmedprod" in r.stderr


def test_pozo_fuera_de_catalogo_se_registra_y_genera(raiz, fabrica, tmp_path):
    r = _correr(raiz, fabrica(regs=generar_registros(pozo="SEN 123")), tmp_path / "s")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "no estaba registrado; se registro automaticamente" in r.stdout
    assert "Folio: REPMED_RBTEC_SEN123_31.08.2026" in r.stdout
    assert (tmp_path / "repmed_prueba.sqlite").exists()


def test_sin_nombre_de_pozo_termina_con_error(raiz, fabrica, tmp_path):
    r = _correr(raiz, fabrica(quitar_tags=["Nombre_pozo"]), tmp_path / "s")
    assert r.returncode != 0
    assert "Nombre_pozo" in r.stderr
