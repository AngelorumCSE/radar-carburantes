"""Almacén en Google BigQuery, el almacén de datos de Google Cloud.

Las tablas están particionadas por fecha, una partición por día, y agrupadas (clustering) por
provincia y carburante. BigQuery cobra por los datos que lee cada consulta, y así la consulta
de un día o de una provincia solo lee ese trozo de la tabla.

Cada día se carga con un trabajo de carga que sustituye solo su partición: el destino es
«precios$20261210», con WRITE_TRUNCATE, así que repetirlo no duplica nada. Tampoco hace falta
DML (DELETE, MERGE...), que el sandbox gratuito de BigQuery no permite.

Primero se carga precios y después estaciones. Como la API toma como último día el último de
estaciones, nunca ve un día a medio cargar.

En el sandbox gratuito, que no pide tarjeta, las tablas caducan a los 60 días. Para que no
desaparezcan, cada carga les alarga la caducidad, y solo se van borrando las particiones de
hace más de 60 días.

Usa las credenciales de Google por defecto, por ejemplo GOOGLE_APPLICATION_CREDENTIALS con
la clave de una cuenta de servicio.
"""

import re
from datetime import UTC, date, datetime, timedelta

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
        dataset = self.cliente.create_dataset(self.dataset, exists_ok=True)
        for nombre, esquema in ESQUEMAS.items():
            tabla = bigquery.Table(self.tabla(nombre), schema=esquema)
            tabla.time_partitioning = bigquery.TimePartitioning(field="fecha")  # una por día
            tabla.clustering_fields = AGRUPAR_POR[nombre]
            tabla = self.cliente.create_table(tabla, exists_ok=True)
            # Si el dataset pone caducidad a las tablas (el sandbox, 60 días), se renueva
            if dataset.default_table_expiration_ms:
                vida = timedelta(milliseconds=dataset.default_table_expiration_ms)
                tabla.expires = datetime.now(UTC) + vida - timedelta(days=1)
                self.cliente.update_table(tabla, ["expires"])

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
