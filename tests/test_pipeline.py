"""Pruebas de los cuatro pasos del ETL, con la API, S3 y el almacén simulados."""

from dataclasses import replace
from datetime import UTC, date, datetime

import pendulum
import pytest
import responses

from carburantes import pipeline
from carburantes.almacen import crear_almacen
from carburantes.config import Ajustes
from carburantes.extraccion import url_del_dia
from carburantes.lago import LagoS3
from tests.ayudas import DIA, DIA_ANTERIOR, URL_API, como_bytes, respuesta_api

AHORA = datetime(2026, 12, 11, 6, 5, tzinfo=UTC)  # las 7:05 del 11 en Madrid


@pytest.fixture
def api():
    """La API del Ministerio simulada, con los días 9 y 10 de diciembre."""
    with responses.RequestsMock(assert_all_requests_are_fired=False) as simulada:
        for fecha, subida in ((DIA_ANTERIOR, 0.02), (DIA, 0.0)):
            cuerpo = como_bytes(respuesta_api(fecha, subida))
            simulada.get(url_del_dia(URL_API, fecha), body=cuerpo, content_type="text/html")
        yield simulada


def procesar(fecha: date, ajustes: Ajustes) -> dict:
    """Los cuatro pasos seguidos, como los ejecuta el DAG."""
    resumen = pipeline.extraer(fecha, ajustes)
    resumen = pipeline.transformar(resumen, ajustes)
    resumen = pipeline.validar(resumen, ajustes)
    return pipeline.cargar(resumen, ajustes)


def archivos_en_s3(ajustes: Ajustes) -> list[str]:
    lago = LagoS3(ajustes)
    return sorted(o["Key"] for o in lago.cliente.list_objects_v2(Bucket=lago.bucket)["Contents"])


# --- Qué día procesa cada ejecución -----------------------------------------------------------


def test_el_parametro_fecha_manda():
    assert pipeline.dia_a_procesar("2026-11-03", None, AHORA) == date(2026, 11, 3)


def test_una_ejecucion_programada_procesa_el_inicio_de_su_intervalo():
    # La ejecución de las 7:00 del 11 cubre del 10 a las 7:00 al 11 a las 7:00
    inicio = pendulum.datetime(2026, 12, 10, 7, tz="Europe/Madrid")
    assert pipeline.dia_a_procesar(None, inicio, AHORA) == date(2026, 12, 10)


def test_el_dia_se_calcula_en_hora_de_madrid():
    # El 30 de junio a las 23:30 en UTC ya es 1 de julio en Madrid (horario de verano)
    inicio = datetime(2026, 6, 30, 23, 30, tzinfo=UTC)
    assert pipeline.dia_a_procesar(None, inicio, AHORA) == date(2026, 7, 1)


def test_sin_intervalo_procesa_ayer():
    assert pipeline.dia_a_procesar(None, None, AHORA) == date(2026, 12, 10)


# --- El ETL completo ---------------------------------------------------------------------------


def test_los_cuatro_pasos(ajustes, aws, api):
    assert procesar(DIA, ajustes) == {
        "fecha": "2026-12-10",
        "fecha_api": "2026-12-10",
        "descartados": 1,
    }
    assert archivos_en_s3(ajustes) == [
        "bruto/precios/fecha=2026-12-10/estaciones.json.gz",
        "procesado/estaciones/fecha=2026-12-10/estaciones.parquet",
        "procesado/precios/fecha=2026-12-10/precios.parquet",
    ]
    assert crear_almacen(ajustes).ultima_fecha() == DIA


def test_repetir_un_dia_no_duplica(ajustes, aws, api):
    procesar(DIA, ajustes)
    procesar(DIA, ajustes)
    procesar(DIA_ANTERIOR, ajustes)
    almacen = crear_almacen(ajustes)
    assert len(almacen.evolucion("gasoleo_a", DIA_ANTERIOR, DIA)) == 2
    assert almacen.consultar("SELECT COUNT(*) AS n FROM precios")[0]["n"] == 46


def test_si_falla_la_calidad_no_se_publica_nada(ajustes, aws, api):
    exigente = replace(ajustes, min_estaciones=7000)
    with pytest.raises(ValueError, match="Solo hay 8 gasolineras"):
        procesar(DIA, exigente)
    # Las tablas quedan en S3 para revisarlas, pero en el almacén no hay nada
    assert "procesado/precios/fecha=2026-12-10/precios.parquet" in archivos_en_s3(ajustes)
    assert crear_almacen(ajustes).ultima_fecha() is None


def test_si_la_api_falla_no_se_guarda_nada(ajustes, aws):
    with responses.RequestsMock() as simulada:
        simulada.get(url_del_dia(URL_API, DIA), status=503)
        with pytest.raises(RuntimeError, match="HTTP 503"):
            pipeline.extraer(DIA, ajustes)
    assert LagoS3(ajustes).cliente.list_objects_v2(Bucket="carburantes-pruebas")["KeyCount"] == 0


# --- Configuración -----------------------------------------------------------------------------


def test_ajustes_desde_variables_de_entorno(entorno, ajustes, monkeypatch):
    monkeypatch.setenv("S3_ENDPOINT_URL", "")  # vacía: S3 de AWS
    monkeypatch.setenv("CARBURANTES_API_TOKEN", "token-de-google")
    monkeypatch.setenv("RELEVO_CUENTA", "etl@proyecto.iam.gserviceaccount.com")
    leidos = Ajustes.desde_entorno()
    assert leidos.url_api == URL_API
    assert leidos.token_api == "token-de-google"
    assert leidos.relevo_cuenta == "etl@proyecto.iam.gserviceaccount.com"
    assert leidos.s3_crear_bucket is True
    assert leidos.s3_endpoint_url is None
    assert leidos.database_url == ajustes.database_url
    assert leidos.min_estaciones == 1
    assert leidos.almacen == "postgres"  # valor por defecto


def test_almacen_desconocido(ajustes):
    with pytest.raises(ValueError, match="ALMACEN"):
        crear_almacen(Ajustes(almacen="mysql"))
