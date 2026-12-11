"""Pruebas del almacén de Postgres, ejecutadas sobre SQLite (el código es el mismo)."""

import pytest
from sqlalchemy.exc import IntegrityError

from carburantes.almacen.postgres import AlmacenPostgres
from tests.ayudas import DIA, DIA_ANTERIOR, transformado


def contar(almacen: AlmacenPostgres, tabla: str) -> int:
    return almacen.consultar(f"SELECT COUNT(*) AS n FROM {tabla}")[0]["n"]


def test_sin_tablas_no_hay_ultima_fecha(ajustes):
    # Antes de la primera carga las tablas no existen y la API debe poder preguntarlo
    assert AlmacenPostgres(ajustes.database_url).ultima_fecha() is None


def test_preparar_dos_veces_no_falla(almacen):
    almacen.preparar()
    assert almacen.ultima_fecha() is None  # tablas creadas pero vacías


def test_cargar_un_dia_dos_veces_no_duplica(almacen):
    resultado = transformado()
    almacen.cargar_dia(DIA, resultado.estaciones, resultado.precios)
    almacen.cargar_dia(DIA, resultado.estaciones, resultado.precios)
    assert contar(almacen, "estaciones") == 8
    assert contar(almacen, "precios") == 23


def test_recargar_un_dia_no_toca_los_demas(almacen_con_datos):
    resultado = transformado(DIA)
    almacen_con_datos.cargar_dia(DIA, resultado.estaciones, resultado.precios.head(5))
    assert contar(almacen_con_datos, "precios") == 23 + 5


def test_si_la_carga_falla_el_dia_se_queda_como_estaba(almacen_con_datos):
    resultado = transformado()
    repetidos = resultado.precios.iloc[[0, 0]]  # la clave primaria no admite duplicados
    with pytest.raises(IntegrityError):
        almacen_con_datos.cargar_dia(DIA, resultado.estaciones, repetidos)
    assert contar(almacen_con_datos, "precios") == 46  # los dos días siguen completos


def test_ultima_fecha(almacen_con_datos):
    assert almacen_con_datos.ultima_fecha() == DIA


def test_precio_por_provincia(almacen_con_datos):
    filas = almacen_con_datos.precio_por_provincia(DIA, "gasoleo_a")
    assert [f["provincia"] for f in filas] == [
        "Santa Cruz de Tenerife",
        "Málaga",
        "Madrid",
        "Araba/Álava",
    ]  # de la más barata a la más cara
    malaga = filas[1]
    assert malaga["precio_minimo"] == pytest.approx(1.299)
    assert malaga["precio_maximo"] == pytest.approx(1.489)
    assert malaga["gasolineras"] == 4


def test_evolucion(almacen_con_datos):
    espana = almacen_con_datos.evolucion("gasoleo_a", DIA_ANTERIOR, DIA)
    assert [f["fecha"] for f in espana] == [DIA_ANTERIOR, DIA]
    assert espana[0]["precio_medio"] - espana[1]["precio_medio"] == pytest.approx(0.02)
    malaga = almacen_con_datos.evolucion("gasoleo_a", DIA_ANTERIOR, DIA, provincia="29")
    assert malaga[1]["gasolineras"] == 4


def test_mas_baratas(almacen_con_datos):
    tres = almacen_con_datos.mas_baratas(DIA, "gasoleo_a", limite=3)
    assert [f["ideess"] for f in tres] == ["6630", "12021", "11538"]
    madrid = almacen_con_datos.mas_baratas(DIA, "gasolina_95_e5", provincia="28")
    assert [f["rotulo"] for f in madrid] == ["BALLENOIL", "CEPSA"]


def test_gasolinera_con_sus_precios(almacen_con_datos):
    gasolinera = almacen_con_datos.gasolinera("4375", DIA)
    assert gasolinera["rotulo"] == "REPSOL"
    assert gasolinera["fecha"] == DIA
    assert [p["producto"] for p in gasolinera["precios"]] == [
        "gasoleo_a",
        "gasoleo_premium",
        "gasolina_95_e5",
        "gasolina_98_e5",
    ]
    assert almacen_con_datos.gasolinera("1", DIA) is None
