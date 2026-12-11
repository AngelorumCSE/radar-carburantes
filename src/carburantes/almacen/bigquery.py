"""Almacén en Google BigQuery, el almacén de datos de Google Cloud.

  - Las tablas están particionadas por fecha (una partición por día) y agrupadas
    (clustering) por provincia y carburante. Así, una consulta de un día o de una provincia
    solo lee esa parte de la tabla, y en BigQuery se paga por los datos que se leen.
  - Cada día se carga con un «trabajo de carga» que sustituye solo su partición: el destino
    es «precios$20261210» y el modo, WRITE_TRUNCATE. Repetirlo no duplica datos y no hace
    falta DML (DELETE, MERGE...), que el sandbox gratuito de BigQuery no permite.
  - Se carga primero precios y después estaciones. La API toma como último día el último de
    estaciones, así que nunca ve un día a medio cargar.

Credenciales: las de Google por defecto, por ejemplo GOOGLE_APPLICATION_CREDENTIALS con la
clave de una cuenta de servicio.
"""

import re
from datetime import date

import pandas as pd
from google.api_core.exceptions import NotFound
from google.cloud import bigquery

from carburantes.almacen.base import Almacen
from carburantes.config import Ajustes

UBICACION = "EU"  # los datos se guardan en la Unión Europea

# Columnas de cada tabla (en este orden se cargan: primero precios, después estaciones)
ESQUEMAS = {
    "precios": [
        bigquery.SchemaField("fecha", "DATE", mode="REQUIRED"),
        bigquery.SchemaField("ideess", "STRING", mode="REQUIRED"),
        bigquery.SchemaField("producto", "STRING", mode="REQUIRED"),
        bigquery.SchemaField("id_provincia", "STRING"),
        bigquery.SchemaField("precio", "FLOAT64", mode="REQUIRED"),
    ],
    "estaciones": [
        bigquery.SchemaField("fecha", "DATE", mode="REQUIRED"),
        bigquery.SchemaField("ideess", "STRING", mode="REQUIRED"),
        bigquery.SchemaField("rotulo", "STRING"),
        bigquery.SchemaField("direccion", "STRING"),
        bigquery.SchemaField("codigo_postal", "STRING"),
        bigquery.SchemaField("localidad", "STRING"),
        bigquery.SchemaField("municipio", "STRING"),
        bigquery.SchemaField("provincia", "STRING"),
        bigquery.SchemaField("id_provincia", "STRING"),
        bigquery.SchemaField("latitud", "FLOAT64"),
        bigquery.SchemaField("longitud", "FLOAT64"),
        bigquery.SchemaField("horario", "STRING"),
    ],
}

# Columnas por las que se agrupa cada tabla dentro de cada partición (clustering)
AGRUPAR_POR = {"precios": ["id_provincia", "producto"], "estaciones": ["id_provincia"]}

# Tipo de Python -> tipo de BigQuery, para los parámetros de las consultas
TIPOS = {date: "DATE", str: "STRING", int: "INT64", float: "FLOAT64"}


class AlmacenBigQuery(Almacen):
    nombre = "bigquery"

    def __init__(self, ajustes: Ajustes, cliente: bigquery.Client | None = None):
        self.cliente = cliente or bigquery.Client(
            project=ajustes.bigquery_proyecto, location=UBICACION
        )
        self.dataset = f"{self.cliente.project}.{ajustes.bigquery_dataset}"

    def tabla(self, nombre: str) -> str:
        """Nombre completo de una tabla: proyecto.dataset.tabla."""
        return f"{self.dataset}.{nombre}"

    def preparar(self) -> None:
        """Crea el dataset y las dos tablas, particionadas por día, si no existen."""
        self.cliente.create_dataset(self.dataset, exists_ok=True)
        for nombre, esquema in ESQUEMAS.items():
            tabla = bigquery.Table(self.tabla(nombre), schema=esquema)
            tabla.time_partitioning = bigquery.TimePartitioning(field="fecha")  # una por día
            tabla.clustering_fields = AGRUPAR_POR[nombre]
            self.cliente.create_table(tabla, exists_ok=True)

    def cargar_dia(self, fecha: date, estaciones: pd.DataFrame, precios: pd.DataFrame) -> None:
        datos = {"precios": precios, "estaciones": estaciones}
        for nombre, esquema in ESQUEMAS.items():
            configuracion = bigquery.LoadJobConfig(
                schema=esquema, write_disposition="WRITE_TRUNCATE"
            )
            columnas = [campo.name for campo in esquema]
            destino = f"{self.tabla(nombre)}${fecha:%Y%m%d}"  # solo la partición de ese día
            trabajo = self.cliente.load_table_from_dataframe(
                datos[nombre][columnas], destino, job_config=configuracion
            )
            trabajo.result()  # espera a que termine (y lanza un error si falla)

    def ultima_fecha(self) -> date | None:
        try:
            return super().ultima_fecha()
        except NotFound:  # antes de la primera carga no existen las tablas
            return None

    def consultar(self, sql: str, **parametros) -> list[dict]:
        # Las consultas comunes usan :nombre para los parámetros; BigQuery usa @nombre
        sql = re.sub(r":(\w+)", r"@\1", sql)
        sql = sql.format(
            precios=f"`{self.tabla('precios')}`", estaciones=f"`{self.tabla('estaciones')}`"
        )
        configuracion = bigquery.QueryJobConfig(
            query_parameters=[
                bigquery.ScalarQueryParameter(nombre, TIPOS[type(valor)], valor)
                for nombre, valor in parametros.items()
            ]
        )
        filas = self.cliente.query(sql, job_config=configuracion).result()
        return [dict(fila.items()) for fila in filas]
