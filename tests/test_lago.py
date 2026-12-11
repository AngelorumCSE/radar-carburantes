"""Pruebas del lago de datos en S3, con S3 simulado (librería moto)."""

import gzip

import pytest

from carburantes.lago import LagoS3, clave_bruto, clave_tabla
from tests.ayudas import DIA, como_bytes, respuesta_api, transformado


@pytest.fixture
def lago(ajustes, aws) -> LagoS3:
    lago = LagoS3(ajustes)
    lago.crear_bucket()
    return lago


def test_crea_el_bucket_en_su_region_y_repetirlo_no_falla(lago):
    lago.crear_bucket()  # el fixture ya lo ha creado: la segunda vez no pasa nada
    region = lago.cliente.get_bucket_location(Bucket=lago.bucket)["LocationConstraint"]
    assert region == "eu-south-2"


def test_claves_con_particiones_por_fecha():
    assert clave_bruto(DIA) == "bruto/precios/fecha=2026-12-10/estaciones.json.gz"
    assert clave_tabla("precios", DIA) == "procesado/precios/fecha=2026-12-10/precios.parquet"


def test_sube_sin_preguntar_antes_por_el_100_continue(lago):
    # Backblaze B2 responde mal a «Expect: 100-continue» (ver lago.py)
    enviadas = {}
    lago.cliente.meta.events.register(
        "before-sign.s3.PutObject", lambda request, **_: enviadas.update(request.headers)
    )
    lago.guardar_bruto(DIA, b"{}")
    assert enviadas  # la subida ha pasado por aquí
    assert "Expect" not in enviadas


def test_capa_bruta_comprimida(lago):
    contenido = como_bytes(respuesta_api())
    lago.guardar_bruto(DIA, contenido)
    guardado = lago.cliente.get_object(Bucket=lago.bucket, Key=clave_bruto(DIA))["Body"].read()
    assert gzip.decompress(guardado) == contenido
    assert lago.leer_bruto(DIA) == contenido


def test_tablas_en_parquet_conservan_los_tipos(lago):
    precios = transformado().precios
    lago.guardar_tabla("precios", DIA, precios)
    leida = lago.leer_tabla("precios", DIA)
    assert leida.equals(precios)
    assert leida["fecha"].iloc[0] == DIA  # sigue siendo una fecha, no un texto
