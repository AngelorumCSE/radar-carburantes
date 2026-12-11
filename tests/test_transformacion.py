"""Pruebas de la transformación del JSON en las tablas estaciones y precios."""

import math

import pytest

from carburantes.transformacion import (
    CAMPOS_ESTACION,
    fecha_de_la_respuesta,
    nombre_propio,
    transformar,
)
from tests.ayudas import DIA, respuesta_api, transformado


def test_tabla_estaciones():
    estaciones = transformado().estaciones
    assert list(estaciones.columns) == ["fecha", *CAMPOS_ESTACION.values()]
    assert len(estaciones) == 8
    repsol = estaciones.set_index("ideess").loc["4375"]
    assert repsol["fecha"] == DIA
    assert repsol["provincia"] == "Málaga"  # "MÁLAGA" en la API
    assert repsol["localidad"] == "MALAGA"  # sin los espacios de sobra
    assert repsol["latitud"] == pytest.approx(36.689861)  # "36,689861" en la API


def test_coordenadas_fuera_de_espana_quedan_vacias():
    resultado = transformado()
    mijas = resultado.estaciones.set_index("ideess").loc["13876"]  # (0, 0) en la API
    assert math.isnan(mijas["latitud"])
    assert math.isnan(mijas["longitud"])
    assert "1 gasolineras sin coordenadas válidas" in resultado.avisos


def test_tabla_precios_en_formato_largo():
    precios = transformado().precios
    assert list(precios.columns) == ["fecha", "ideess", "id_provincia", "producto", "precio"]
    assert len(precios) == 23  # solo los precios que existen
    fila = precios[(precios.ideess == "4375") & (precios.producto == "gasoleo_a")].iloc[0]
    assert fila["precio"] == pytest.approx(1.459)
    assert fila["id_provincia"] == "29"
    assert {"gnc", "glp", "adblue", "diesel_renovable"} <= set(precios["producto"])


def test_descarta_precios_imposibles():
    resultado = transformado()
    # PLENOIL tiene el gasóleo B a 0,001 €/l: un error de tecleo
    assert resultado.descartados == 1
    plenoil = resultado.precios[resultado.precios.ideess == "12021"]
    assert "gasoleo_b" not in set(plenoil["producto"])


def test_textos_vacios_como_nulos():
    datos = respuesta_api()
    datos["ListaEESSPrecio"][0]["Horario"] = "   "
    estaciones = transformar(datos, DIA).estaciones
    assert estaciones.set_index("ideess").loc["4375"].isna()["horario"]


def test_gasolineras_repetidas():
    datos = respuesta_api()
    datos["ListaEESSPrecio"].append(dict(datos["ListaEESSPrecio"][0]))
    resultado = transformar(datos, DIA)
    assert len(resultado.estaciones) == 8
    assert "1 gasolineras repetidas en la respuesta" in resultado.avisos


def test_carburante_desconocido_se_avisa_y_se_ignora():
    datos = respuesta_api()
    datos["ListaEESSPrecio"][0]["Precio Queroseno"] = "1,100"
    resultado = transformar(datos, DIA)
    assert len(resultado.precios) == 23
    assert "Carburantes que no están en el catálogo: Precio Queroseno" in resultado.avisos


def test_campo_que_falta_queda_vacio():
    datos = respuesta_api()
    for gasolinera in datos["ListaEESSPrecio"]:
        del gasolinera["Horario"]
    assert transformar(datos, DIA).estaciones["horario"].isna().all()


def test_respuesta_vacia():
    resultado = transformar({"ListaEESSPrecio": []}, DIA)
    assert resultado.estaciones.empty
    assert resultado.precios.empty
    assert resultado.fecha_api is None


def test_fecha_de_la_respuesta():
    assert fecha_de_la_respuesta({"Fecha": "10/12/2026 0:00:00"}) == "2026-12-10"
    assert fecha_de_la_respuesta({"Fecha": "ayer"}) is None
    assert fecha_de_la_respuesta({}) is None


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("MÁLAGA", "Málaga"),
        ("SANTA CRUZ DE TENERIFE", "Santa Cruz de Tenerife"),
        ("PALMAS (LAS)", "Palmas (Las)"),
        ("ARABA/ÁLAVA", "Araba/Álava"),
        ("VALENCIA / VALÈNCIA", "Valencia / València"),
    ],
)
def test_nombre_propio(texto, esperado):
    assert nombre_propio(texto) == esperado
