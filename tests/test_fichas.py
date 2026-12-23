"""Las fichas de MongoDB: cómo salen de los datos de ejemplo y cómo se publican. MongoDB se
simula con MagicMock, igual que el cliente de BigQuery en test_almacen_bigquery.py."""

from unittest import mock

import pytest
from pymongo import ReplaceOne

from carburantes import fichas
from carburantes.fichas import crear_fichas, publicar_fichas
from tests.ayudas import DIA, transformado


@pytest.fixture
def del_dia() -> list[dict]:
    """Las fichas del día de ejemplo: 8 gasolineras de 4 provincias."""
    resultado = transformado()
    return crear_fichas(resultado.estaciones, resultado.precios, DIA)


@pytest.fixture
def coleccion(monkeypatch):
    """Una colección de MongoDB simulada que todavía no tiene fichas de un día posterior."""
    simulada = mock.MagicMock()
    simulada.find_one.return_value = None
    monkeypatch.setattr(fichas, "abrir_coleccion", lambda uri: simulada)
    return simulada


def test_una_ficha_por_gasolinera(del_dia):
    assert len(del_dia) == 8
    assert len({ficha["_id"] for ficha in del_dia}) == 8


def test_la_ficha_de_una_gasolinera(del_dia):
    ficha = next(f for f in del_dia if f["_id"] == "12021")
    assert ficha == {
        "_id": "12021",
        "rotulo": "PLENOIL",
        "direccion": "CALLE HERMANOS LUMIERE, 1",
        "municipio": "Málaga",
        "provincia": "Málaga",
        "id_provincia": "29",
        "horario": "L-D: 24H",
        "ubicacion": {"type": "Point", "coordinates": [-4.474472, 36.700583]},
        # El gasóleo B a 0,001 €/l se descartó al transformar
        "precios": {"gasoleo_a": 1.299, "gasolina_95_e5": 1.399},
        "fecha": "2026-12-10",
    }


def test_sin_coordenadas_no_hay_ubicacion(del_dia):
    # La de Mijas llega con coordenadas (0, 0), que transformar deja vacías
    ficha = next(f for f in del_dia if f["_id"] == "13876")
    assert "ubicacion" not in ficha
    assert ficha["precios"] == {"gasoleo_a": 1.399, "gasolina_95_e5": 1.489}


def test_publicar_sustituye_cada_ficha_por_su_id(del_dia, coleccion):
    assert publicar_fichas(del_dia, DIA, "mongodb://prueba") is True
    coleccion.create_index.assert_called_once_with([("ubicacion", "2dsphere")])
    operaciones = coleccion.bulk_write.call_args.args[0]
    assert operaciones == [ReplaceOne({"_id": f["_id"]}, f, upsert=True) for f in del_dia]
    # Y quita las gasolineras que ya no están en el listado del día
    coleccion.delete_many.assert_called_once_with({"fecha": {"$ne": "2026-12-10"}})
    coleccion.database.client.close.assert_called_once()


def test_un_dia_pasado_no_tapa_el_ultimo(del_dia, coleccion):
    coleccion.find_one.return_value = {"_id": "4375"}  # ya hay fichas de un día posterior
    assert publicar_fichas(del_dia, DIA, "mongodb://prueba") is False
    coleccion.find_one.assert_called_once_with(
        {"fecha": {"$gt": "2026-12-10"}}, projection={"_id": 1}
    )
    coleccion.bulk_write.assert_not_called()
    coleccion.delete_many.assert_not_called()
    coleccion.database.client.close.assert_called_once()


def test_sin_fichas_no_escribe_nada(coleccion):
    assert publicar_fichas([], DIA, "mongodb://prueba") is True
    coleccion.bulk_write.assert_not_called()


def test_abrir_la_coleccion_no_conecta_todavia():
    # MongoClient se conecta en la primera consulta, así que esto no necesita un MongoDB
    coleccion = fichas.abrir_coleccion("mongodb://nadie.invalid:27017")
    assert coleccion.full_name == "carburantes.gasolineras"
    coleccion.database.client.close()
