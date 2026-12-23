"""Pruebas del relevo hacia la API del Ministerio (src/carburantes/relevo.py).

La comprobación de los tokens de Google y la API del Ministerio se simulan, así que ninguna
prueba sale a Internet.
"""

import pytest
import requests
import responses
from fastapi.testclient import TestClient

from carburantes import relevo
from carburantes.api import app
from carburantes.config import AUDIENCIA_RELEVO, URL_API_MINISTERIO, Ajustes

CUENTA_ETL = "etl-carburantes@proyecto.iam.gserviceaccount.com"
RUTA = "EstacionesTerrestresHist/10-12-2026"
CON_TOKEN = {"Authorization": "Bearer token-de-google"}


@pytest.fixture
def cliente():
    """La API con el relevo encendido para la cuenta del ETL."""
    app.dependency_overrides = {
        Ajustes.desde_entorno: lambda: Ajustes(relevo_cuenta=CUENTA_ETL),
    }
    yield TestClient(app)
    app.dependency_overrides = {}


@pytest.fixture
def google(monkeypatch):
    """Simula la comprobación de Google. Devuelve los datos que tendrá el token."""
    datos = {"email": CUENTA_ETL, "email_verified": True}

    def comprobar(token, peticion, audience):
        if token != "token-de-google" or audience != AUDIENCIA_RELEVO:
            raise ValueError("firma o audiencia incorrecta")
        return datos

    monkeypatch.setattr(relevo.id_token, "verify_oauth2_token", comprobar)
    return datos


@responses.activate
def test_reenvia_la_respuesta_del_ministerio_comprimida(cliente, google):
    responses.get(f"{URL_API_MINISTERIO}/{RUTA}", body=b'{"Fecha": "10/12/2026"}')
    respuesta = cliente.get(f"/ministerio/{RUTA}", headers=CON_TOKEN)
    assert respuesta.status_code == 200
    # El cliente ve la cabecera y descomprime solo, como hará requests en el ETL
    assert respuesta.headers["Content-Encoding"] == "gzip"
    assert respuesta.content == b'{"Fecha": "10/12/2026"}'


@responses.activate
def test_reenvia_tambien_los_errores_del_ministerio(cliente, google):
    responses.get(f"{URL_API_MINISTERIO}/{RUTA}", status=400, body=b"Fecha posterior a ayer")
    respuesta = cliente.get(f"/ministerio/{RUTA}", headers=CON_TOKEN)
    assert respuesta.status_code == 400
    assert respuesta.content == b"Fecha posterior a ayer"


@responses.activate
def test_si_el_ministerio_no_responde_devuelve_502(cliente, google):
    responses.get(f"{URL_API_MINISTERIO}/{RUTA}", body=requests.ConnectTimeout("sin respuesta"))
    respuesta = cliente.get(f"/ministerio/{RUTA}", headers=CON_TOKEN)
    assert respuesta.status_code == 502
    assert "no responde" in respuesta.json()["detail"]


def test_sin_token_responde_403(cliente, google):
    respuesta = cliente.get(f"/ministerio/{RUTA}")
    assert respuesta.status_code == 403
    assert "solo atiende al ETL" in respuesta.json()["detail"]


def test_con_un_token_falso_responde_403(cliente, google):
    respuesta = cliente.get(f"/ministerio/{RUTA}", headers={"Authorization": "Bearer otro"})
    assert respuesta.status_code == 403
    assert "No se ha podido validar" in respuesta.json()["detail"]


@pytest.mark.parametrize(
    "cambio", [{"email": "otra@proyecto.iam.gserviceaccount.com"}, {"email_verified": False}]
)
def test_un_token_de_otra_cuenta_responde_403(cliente, google, cambio):
    google.update(cambio)
    respuesta = cliente.get(f"/ministerio/{RUTA}", headers=CON_TOKEN)
    assert respuesta.status_code == 403
    assert "no es de la cuenta del ETL" in respuesta.json()["detail"]


def test_sin_cuenta_configurada_el_relevo_esta_apagado(cliente, google):
    app.dependency_overrides[Ajustes.desde_entorno] = lambda: Ajustes()
    assert cliente.get(f"/ministerio/{RUTA}", headers=CON_TOKEN).status_code == 403
