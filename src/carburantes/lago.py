"""Lago de datos en S3, el de AWS o uno compatible. Cada día se guarda en dos capas:

  bruto/precios/fecha=2026-12-10/estaciones.json.gz          la respuesta de la API, tal cual
  procesado/estaciones/fecha=2026-12-10/estaciones.parquet   las tablas ya limpias
  procesado/precios/fecha=2026-12-10/precios.parquet

Con la respuesta original guardada, cualquier día se puede volver a transformar sin pedírselo
otra vez al Ministerio. Las carpetas «fecha=...» son particiones que entienden AWS Athena y
Glue, por si algún día se quiere consultar el lago directamente.

En local, S3_ENDPOINT_URL apunta a un simulador de S3. En AWS, boto3 coge las credenciales de
siempre, que pueden ser un rol de IAM o las variables AWS_ACCESS_KEY_ID y
AWS_SECRET_ACCESS_KEY. Con otro servicio compatible con S3, como Backblaze B2, basta con
poner su dirección en S3_ENDPOINT_URL.
"""

import contextlib
import gzip
import io
from datetime import date

import boto3
import pandas as pd
from botocore.handlers import add_expect_header

from carburantes.config import Ajustes


def clave_bruto(fecha: date) -> str:
    """Ruta en S3 de la respuesta original de un día."""
    return f"bruto/precios/fecha={fecha}/estaciones.json.gz"


def clave_tabla(tabla: str, fecha: date) -> str:
    """Ruta en S3 de una tabla limpia de un día ("estaciones" o "precios")."""
    return f"procesado/{tabla}/fecha={fecha}/{tabla}.parquet"


class LagoS3:
    """Lee y escribe los datos de cada día en un bucket de S3."""

    def __init__(self, ajustes: Ajustes):
        self.bucket = ajustes.s3_bucket
        self.region = ajustes.aws_region
        self.cliente = boto3.client(
            "s3", endpoint_url=ajustes.s3_endpoint_url, region_name=ajustes.aws_region
        )
        # Al subir un archivo, boto3 pregunta antes si puede enviarlo («Expect: 100-continue»).
        # Backblaze B2 contesta a esa pregunta con una cabecera de más, la respuesta llega
        # rota y la subida falla. Sin la pregunta funciona igual, también en S3 de AWS.
        self.cliente.meta.events.unregister("before-call.s3", add_expect_header)

    def crear_bucket(self) -> None:
        """Crea el bucket si no existe. Solo hace falta en local; en AWS ya estará creado."""
        # Fuera de us-east-1, S3 pide indicar la región del bucket
        opciones = {}
        if self.region != "us-east-1":
            opciones["CreateBucketConfiguration"] = {"LocationConstraint": self.region}
        # Se intenta crear sin mirar antes si existe, y si ya estaba creado se ignora el error.
        # Mirar primero y crear después falla cuando dos tareas arrancan a la vez: las dos ven
        # que no existe y la segunda en crearlo se encuentra con que ya está.
        with contextlib.suppress(self.cliente.exceptions.BucketAlreadyOwnedByYou):
            self.cliente.create_bucket(Bucket=self.bucket, **opciones)

    def guardar_bruto(self, fecha: date, contenido: bytes) -> None:
        """Guarda la respuesta de la API comprimida con gzip."""
        self.cliente.put_object(
            Bucket=self.bucket, Key=clave_bruto(fecha), Body=gzip.compress(contenido)
        )

    def leer_bruto(self, fecha: date) -> bytes:
        """Devuelve la respuesta original de un día, ya descomprimida."""
        objeto = self.cliente.get_object(Bucket=self.bucket, Key=clave_bruto(fecha))
        return gzip.decompress(objeto["Body"].read())

    def guardar_tabla(self, tabla: str, fecha: date, datos: pd.DataFrame) -> None:
        """Guarda una tabla en Parquet, el formato habitual en datos (por columnas y comprimido)."""
        self.cliente.put_object(
            Bucket=self.bucket, Key=clave_tabla(tabla, fecha), Body=datos.to_parquet(index=False)
        )

    def leer_tabla(self, tabla: str, fecha: date) -> pd.DataFrame:
        """Lee una tabla limpia de un día y la devuelve como DataFrame de pandas."""
        objeto = self.cliente.get_object(Bucket=self.bucket, Key=clave_tabla(tabla, fecha))
        return pd.read_parquet(io.BytesIO(objeto["Body"].read()))
