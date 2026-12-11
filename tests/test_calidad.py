"""Pruebas de las comprobaciones de calidad."""

import pandas as pd

from carburantes.calidad import comprobar
from tests.ayudas import DIA, transformado


def revisar(estaciones=None, precios=None, **cambios) -> list[str]:
    """Pasa las comprobaciones al día de ejemplo, con los cambios que pida cada prueba."""
    resultado = transformado()
    opciones = {
        "fecha": DIA,
        "fecha_api": resultado.fecha_api,
        "descartados": resultado.descartados,
        "min_estaciones": 1,
        **cambios,
    }
    return comprobar(
        resultado.estaciones if estaciones is None else estaciones,
        resultado.precios if precios is None else precios,
        **opciones,
    )


def test_un_dia_correcto():
    assert revisar() == []


def test_datos_de_otro_dia_o_sin_fecha():
    assert revisar(fecha_api="2026-12-09") == [
        "La API ha devuelto los datos del 2026-12-09, no del 2026-12-10"
    ]
    assert revisar(fecha_api=None) == [
        "La API ha devuelto los datos del (sin fecha), no del 2026-12-10"
    ]


def test_descarga_incompleta():
    assert revisar(min_estaciones=7000) == [
        "Solo hay 8 gasolineras (mínimo 7000): la descarga parece incompleta"
    ]


def test_duplicados_y_precios_sin_gasolinera():
    resultado = transformado()
    estaciones = pd.concat([resultado.estaciones, resultado.estaciones.head(1)])
    huerfano = resultado.precios.head(1).assign(ideess="999999")
    precios = pd.concat([resultado.precios, resultado.precios.head(1), huerfano])
    assert revisar(estaciones=estaciones, precios=precios) == [
        "Hay gasolineras repetidas",
        "Hay precios repetidos de la misma gasolinera y carburante",
        "Hay precios de gasolineras que no están en la tabla de estaciones",
    ]


def test_sin_precios():
    assert revisar(precios=transformado().precios.head(0)) == ["No hay ningún precio"]


def test_demasiados_descartes():
    # Con 23 precios buenos, 9 descartes son muchos, pero por debajo de 10 nunca se para
    assert revisar(descartados=9) == []
    assert revisar(descartados=10) == [
        "Se han descartado 10 de 33 precios: ¿ha cambiado el formato de la API?"
    ]
