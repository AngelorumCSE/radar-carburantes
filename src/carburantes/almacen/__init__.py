"""El almacén de datos, donde quedan los datos limpios que consulta la API.

Hay dos con los mismos métodos (ver base.py). BigQuery (bigquery.py) es el de la nube y
Postgres (postgres.py), el de local con Docker; las pruebas usan SQLite con ese mismo código.
La variable de entorno ALMACEN decide cuál se usa.
"""

from carburantes.almacen.base import Almacen
from carburantes.almacen.bigquery import AlmacenBigQuery
from carburantes.almacen.postgres import AlmacenPostgres
from carburantes.config import Ajustes


def crear_almacen(ajustes: Ajustes) -> Almacen:
    """Crea el almacén que indica la configuración."""
    if ajustes.almacen == "bigquery":
        return AlmacenBigQuery(ajustes)
    if ajustes.almacen == "postgres":
        return AlmacenPostgres(ajustes.database_url)
    raise ValueError(f"ALMACEN tiene que ser 'postgres' o 'bigquery', no {ajustes.almacen!r}")
