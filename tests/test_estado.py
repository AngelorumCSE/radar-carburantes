"""Pruebas del archivo de la insignia «último día cargado» (src/carburantes/estado.py)."""

import json

from carburantes import estado


def test_escribe_el_ultimo_dia_y_sus_gasolineras(almacen_con_datos, tmp_path):
    ruta = tmp_path / "estado" / "ultima_carga.json"
    estado.escribir(almacen_con_datos, ruta)
    assert json.loads(ruta.read_text(encoding="utf-8")) == {
        "schemaVersion": 1,
        "label": "último día cargado",
        "message": "2026-12-10 · 8 gasolineras",  # el ejemplo de tests/datos
        "color": "brightgreen",
    }


def test_sin_datos_lo_dice(almacen):
    assert estado.insignia(almacen)["message"] == "sin datos"
