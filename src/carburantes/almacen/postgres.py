"""Almacén en Postgres (en local con Docker). Las pruebas usan SQLite con este mismo código.

Usa SQLAlchemy, que funciona igual con las dos bases de datos. Cada día se carga en una
transacción: se borran sus filas y se insertan las nuevas. Si algo falla a mitad, la base de
datos lo deshace todo y el día se queda como estaba.
"""

from datetime import date

import pandas as pd
from sqlalchemy import (
    Column,
    Date,
    Float,
    MetaData,
    String,
    Table,
    bindparam,
    create_engine,
    delete,
    insert,
    inspect,
    text,
)

from carburantes.almacen.base import Almacen

# Definición de las dos tablas (SQLAlchemy las crea con CREATE TABLE si no existen)
metadata = MetaData()

ESTACIONES = Table(
    "estaciones",
    metadata,
    Column("fecha", Date, primary_key=True),  # la clave es (fecha, gasolinera)
    Column("ideess", String, primary_key=True),
    Column("rotulo", String),
    Column("direccion", String),
    Column("codigo_postal", String),
    Column("localidad", String),
    Column("municipio", String),
    Column("provincia", String),
    Column("id_provincia", String),
    Column("latitud", Float),
    Column("longitud", Float),
    Column("horario", String),
)

PRECIOS = Table(
    "precios",
    metadata,
    Column("fecha", Date, primary_key=True),  # la clave es (fecha, gasolinera, carburante)
    Column("ideess", String, primary_key=True),
    Column("producto", String, primary_key=True),
    Column("id_provincia", String),
    Column("precio", Float, nullable=False),
)


def filas(tabla: pd.DataFrame) -> list[dict]:
    """Las filas de un DataFrame como diccionarios, con None (NULL) en lugar de NaN."""
    datos = tabla.astype(object)
    return datos.where(datos.notna(), None).to_dict("records")


class AlmacenPostgres(Almacen):
    def __init__(self, url: str):
        self.engine = create_engine(url)  # conexión a la base de datos
        self.nombre = self.engine.dialect.name  # "postgresql" (o "sqlite" en las pruebas)

    def preparar(self) -> None:
        metadata.create_all(self.engine)

    def cargar_dia(self, fecha: date, estaciones: pd.DataFrame, precios: pd.DataFrame) -> None:
        with self.engine.begin() as conexion:  # una transacción: o se carga todo o nada
            conexion.execute(delete(PRECIOS).where(PRECIOS.c.fecha == fecha))
            conexion.execute(delete(ESTACIONES).where(ESTACIONES.c.fecha == fecha))
            if len(estaciones):
                conexion.execute(insert(ESTACIONES), filas(estaciones[ESTACIONES.columns.keys()]))
            if len(precios):
                conexion.execute(insert(PRECIOS), filas(precios[PRECIOS.columns.keys()]))

    def ultima_fecha(self) -> date | None:
        # Antes de la primera carga las tablas no existen: todavía no hay ningún día
        if not inspect(self.engine).has_table("estaciones"):
            return None
        return super().ultima_fecha()

    def consultar(self, sql: str, **parametros) -> list[dict]:
        consulta = text(sql.format(precios="precios", estaciones="estaciones"))
        # Los parámetros de fecha llevan su tipo para que SQLite (en las pruebas) los compare bien
        fechas = [bindparam(k, type_=Date) for k, v in parametros.items() if isinstance(v, date)]
        consulta = consulta.bindparams(*fechas)
        with self.engine.connect() as conexion:
            resultado = [dict(fila._mapping) for fila in conexion.execute(consulta, parametros)]
        # SQLite devuelve las fechas como texto: se convierten a fecha como en Postgres
        for fila in resultado:
            if isinstance(fila.get("fecha"), str):
                fila["fecha"] = date.fromisoformat(fila["fecha"])
        return resultado
