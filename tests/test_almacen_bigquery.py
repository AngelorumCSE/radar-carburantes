"""Pruebas del almacén de BigQuery con un cliente simulado (sin conectar con Google Cloud).

Comprueban lo que el código le pide a BigQuery: crear tablas particionadas, cargar cada
día solo en su partición y enviar las consultas con sus parámetros.
"""

from datetime import date
from unittest import mock

import pytest
from google.api_core.exceptions import NotFound
from google.cloud import bigquery

from carburantes.almacen import crear_almacen
from carburantes.almacen.bigquery import ESQUEMAS, AlmacenBigQuery
from carburantes.config import Ajustes
from tests.ayudas import DIA, transformado


@pytest.fixture
def cliente():
    """Un cliente de BigQuery de mentira que apunta las llamadas que recibe."""
    cliente = mock.MagicMock(spec=bigquery.Client)
    cliente.project = "mi-proyecto"
    return cliente


@pytest.fixture
def almacen(cliente) -> AlmacenBigQuery:
    return AlmacenBigQuery(Ajustes(almacen="bigquery"), cliente=cliente)


def test_preparar_crea_el_dataset_y_las_tablas_particionadas(almacen, cliente):
    almacen.preparar()
    cliente.create_dataset.assert_called_once_with("mi-proyecto.carburantes", exists_ok=True)
    tablas = {
        llamada.args[0].table_id: llamada.args[0] for llamada in cliente.create_table.call_args_list
    }
    assert set(tablas) == {"precios", "estaciones"}
    assert tablas["precios"].time_partitioning.field == "fecha"
    assert tablas["precios"].clustering_fields == ["id_provincia", "producto"]


def test_carga_cada_dia_solo_en_su_particion(almacen, cliente):
    resultado = transformado()
    almacen.cargar_dia(DIA, resultado.estaciones, resultado.precios)
    llamadas = cliente.load_table_from_dataframe.call_args_list
    # Primero precios y después estaciones (la API mira la última fecha de estaciones)
    assert [llamada.args[1] for llamada in llamadas] == [
        "mi-proyecto.carburantes.precios$20261210",
        "mi-proyecto.carburantes.estaciones$20261210",
    ]
    for llamada, esquema in zip(llamadas, ESQUEMAS.values(), strict=True):
        datos, configuracion = llamada.args[0], llamada.kwargs["job_config"]
        assert configuracion.write_disposition == "WRITE_TRUNCATE"
        assert list(datos.columns) == [campo.name for campo in esquema]


def test_consultas_con_parametros_de_bigquery(almacen, cliente):
    cliente.query.return_value.result.return_value = [{"ideess": "6630", "precio": 1.149}]
    filas = almacen.mas_baratas(DIA, "gasoleo_a", provincia="38", limite=5)
    assert filas == [{"ideess": "6630", "precio": 1.149}]

    sql = cliente.query.call_args.args[0]
    assert "FROM `mi-proyecto.carburantes.precios` AS p" in sql
    assert "p.fecha = @fecha AND p.producto = @producto AND p.id_provincia = @provincia" in sql
    assert "LIMIT 5" in sql
    parametros = cliente.query.call_args.kwargs["job_config"].query_parameters
    assert {(p.name, p.type_) for p in parametros} == {
        ("fecha", "DATE"),
        ("producto", "STRING"),
        ("provincia", "STRING"),
    }


def test_ultima_fecha(almacen, cliente):
    cliente.query.return_value.result.return_value = [{"fecha": date(2026, 12, 10)}]
    assert almacen.ultima_fecha() == date(2026, 12, 10)


def test_sin_tablas_no_hay_ultima_fecha(almacen, cliente):
    cliente.query.side_effect = NotFound("Not found: Table mi-proyecto:carburantes.estaciones")
    assert almacen.ultima_fecha() is None


def test_crear_almacen_de_bigquery():
    ajustes = Ajustes(almacen="bigquery", bigquery_proyecto="mi-proyecto")
    with mock.patch("carburantes.almacen.bigquery.bigquery.Client") as clase_cliente:
        clase_cliente.return_value.project = "mi-proyecto"
        almacen = crear_almacen(ajustes)
    assert isinstance(almacen, AlmacenBigQuery)
    clase_cliente.assert_called_once_with(project="mi-proyecto", location="EU")
    assert almacen.tabla("precios") == "mi-proyecto.carburantes.precios"
