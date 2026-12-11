"""Objetos que comparten las pruebas (fixtures de pytest).

Ninguna prueba sale a Internet ni toca la nube. La API del Ministerio se simula con
responses y S3 con moto, y el almacén es una base de datos SQLite en un archivo temporal.
"""

import pytest
from moto import mock_aws

from carburantes.almacen.postgres import AlmacenPostgres
from carburantes.config import Ajustes
from tests.ayudas import DIA, DIA_ANTERIOR, URL_API, transformado


@pytest.fixture
def ajustes(tmp_path) -> Ajustes:
    """Configuración para las pruebas: API simulada, S3 simulado y SQLite."""
    return Ajustes(
        url_api=URL_API,
        s3_bucket="carburantes-pruebas",
        s3_crear_bucket=True,
        database_url=f"sqlite:///{tmp_path / 'almacen.db'}",
        min_estaciones=1,  # el ejemplo solo tiene 8 gasolineras
    )


@pytest.fixture
def entorno(ajustes, monkeypatch):
    """Las mismas opciones como variables de entorno (las que lee el DAG)."""
    monkeypatch.setenv("CARBURANTES_API_URL", ajustes.url_api)
    monkeypatch.setenv("S3_BUCKET", ajustes.s3_bucket)
    monkeypatch.setenv("S3_CREAR_BUCKET", "true")
    monkeypatch.setenv("DATABASE_URL", ajustes.database_url)
    monkeypatch.setenv("CALIDAD_MIN_ESTACIONES", "1")


@pytest.fixture
def aws(monkeypatch):
    """S3 simulado con moto. Las credenciales son falsas para no tocar nunca AWS de verdad."""
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "pruebas")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "pruebas")
    with mock_aws():
        yield


@pytest.fixture
def almacen(ajustes) -> AlmacenPostgres:
    """Almacén vacío (SQLite) con las tablas creadas."""
    almacen = AlmacenPostgres(ajustes.database_url)
    almacen.preparar()
    return almacen


@pytest.fixture
def almacen_con_datos(almacen) -> AlmacenPostgres:
    """Almacén con dos días: el 9 de diciembre (2 céntimos más caro) y el 10."""
    for fecha, subida in ((DIA_ANTERIOR, 0.02), (DIA, 0.0)):
        resultado = transformado(fecha, subida)
        almacen.cargar_dia(fecha, resultado.estaciones, resultado.precios)
    return almacen
