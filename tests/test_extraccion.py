"""Pruebas de la descarga, con la API del Ministerio simulada (librería responses)."""

import gzip
from datetime import date

import pytest
import responses
from responses import matchers

from carburantes.extraccion import descargar_dia, leer_listado, url_del_dia
from tests.ayudas import DIA, URL_API, como_bytes, respuesta_api

URL_DIA = f"{URL_API}/EstacionesTerrestresHist/10-12-2026"


def test_url_del_dia():
    esperada = f"{URL_API}/EstacionesTerrestresHist/05-01-2026"
    assert url_del_dia(URL_API, date(2026, 1, 5)) == esperada


@responses.activate
def test_descarga_y_conserva_las_tildes_aunque_diga_text_html():
    # La API a veces responde con Content-Type text/html: requests leería el texto como Latin-1
    responses.get(URL_DIA, body=como_bytes(respuesta_api()), content_type="text/html")
    primera = leer_listado(descargar_dia(DIA, URL_API))["ListaEESSPrecio"][0]
    assert primera["Rótulo"] == "REPSOL"
    assert primera["Provincia"] == "MÁLAGA"


@responses.activate
def test_a_traves_del_relevo_envia_el_token_y_descomprime_la_respuesta():
    # El relevo (relevo.py) pide un token y devuelve el JSON comprimido con gzip
    responses.get(
        URL_DIA,
        body=gzip.compress(como_bytes(respuesta_api())),
        headers={"Content-Encoding": "gzip"},
        match=[matchers.header_matcher({"Authorization": "Bearer token-de-google"})],
    )
    listado = leer_listado(descargar_dia(DIA, URL_API, token="token-de-google"))
    assert len(listado["ListaEESSPrecio"]) == 8


@responses.activate
def test_error_http_de_la_api():
    # Con la fecha de hoy, la API responde 400: solo tiene datos hasta ayer
    responses.get(URL_DIA, status=400, body="La fecha no puede ser posterior a ayer")
    with pytest.raises(RuntimeError, match="HTTP 400.*posterior a ayer"):
        descargar_dia(DIA, URL_API)


@responses.activate
def test_no_acepta_respuestas_que_no_son_json():
    responses.get(URL_DIA, body=b"<html>Mantenimiento</html>")
    with pytest.raises(ValueError):
        descargar_dia(DIA, URL_API)


@pytest.mark.parametrize(
    ("contenido", "mensaje"),
    [
        (b'{"Fecha": "x"}', "lista de gasolineras"),
        (b'{"ListaEESSPrecio": [], "ResultadoConsulta": "ERROR"}', "indica un error"),
    ],
)
def test_detecta_respuestas_incorrectas(contenido, mensaje):
    with pytest.raises(ValueError, match=mensaje):
        leer_listado(contenido)
