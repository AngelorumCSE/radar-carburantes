"""Configuración del proyecto, leída de variables de entorno.

El código es el mismo en todas partes y lo único que cambia son estas variables. En local,
con Docker, se usan Postgres, MongoDB y un simulador de S3. En la nube, BigQuery, MongoDB
Atlas y un S3 de verdad: el de AWS o uno compatible, como Backblaze B2, que es el que usa la
versión publicada. Las pruebas tiran de SQLite, de un S3 simulado y de una colección de
MongoDB simulada. Cada variable está explicada en .env.example.
"""

import os
from dataclasses import dataclass

# API REST de precios de carburantes del Ministerio. También está publicada en
# sedeaplicaciones.minetur.gob.es, pero ese dominio respondía con error 503 (dic. 2026).
URL_API_MINISTERIO = (
    "https://energia.serviciosmin.gob.es/ServiciosRESTCarburantes/PreciosCarburantes"
)

# Audiencia de los tokens de Google con los que el ETL se identifica ante el relevo de la API
# (ver relevo.py). Un token pedido para otra audiencia no sirve aquí.
AUDIENCIA_RELEVO = "precios-carburantes-relevo"


def _variable(nombre: str, por_defecto=None):
    """El valor de una variable de entorno, o el valor por defecto si no existe o está vacía."""
    return os.environ.get(nombre, "").strip() or por_defecto


@dataclass(frozen=True)
class Ajustes:
    """Toda la configuración. Los valores por defecto sirven para trabajar en local."""

    url_api: str = URL_API_MINISTERIO
    token_api: str | None = None  # solo para descargar a través del relevo (ver relevo.py)

    # Lago de datos en S3
    s3_bucket: str = "precios-carburantes"
    s3_endpoint_url: str | None = None  # None: S3 de AWS; con una URL, otro (simulador, B2)
    s3_crear_bucket: bool = False  # crear el bucket si no existe (solo en local)
    aws_region: str = "eu-south-2"  # la región de AWS en España

    # Almacén de datos: "postgres" o "bigquery"
    almacen: str = "postgres"
    database_url: str = "postgresql+psycopg://carburantes:carburantes@localhost:5432/carburantes"
    bigquery_proyecto: str | None = None  # si es None, el de las credenciales de Google
    bigquery_dataset: str = "carburantes"

    # Si llegan menos gasolineras, la descarga se da por incompleta (hoy hay unas 11.500)
    min_estaciones: int = 7000

    # Cuenta de servicio de Google que puede usar el relevo de la API. Sin ella, está apagado
    relevo_cuenta: str | None = None

    # MongoDB, con una ficha por gasolinera para buscar las cercanas (ver fichas.py). Sin
    # ella, el paso publicar no hace nada y la ruta /gasolineras/cerca responde 404
    mongodb_uri: str | None = None

    @classmethod
    def desde_entorno(cls) -> "Ajustes":
        """Crea los ajustes a partir de las variables de entorno."""
        return cls(
            url_api=_variable("CARBURANTES_API_URL", cls.url_api),
            token_api=_variable("CARBURANTES_API_TOKEN"),
            s3_bucket=_variable("S3_BUCKET", cls.s3_bucket),
            s3_endpoint_url=_variable("S3_ENDPOINT_URL"),
            s3_crear_bucket=_variable("S3_CREAR_BUCKET", "false").lower() == "true",
            aws_region=_variable("AWS_DEFAULT_REGION", cls.aws_region),
            almacen=_variable("ALMACEN", cls.almacen),
            database_url=_variable("DATABASE_URL", cls.database_url),
            bigquery_proyecto=_variable("BIGQUERY_PROYECTO"),
            bigquery_dataset=_variable("BIGQUERY_DATASET", cls.bigquery_dataset),
            min_estaciones=int(_variable("CALIDAD_MIN_ESTACIONES", cls.min_estaciones)),
            relevo_cuenta=_variable("RELEVO_CUENTA"),
            mongodb_uri=_variable("MONGODB_URI"),
        )
