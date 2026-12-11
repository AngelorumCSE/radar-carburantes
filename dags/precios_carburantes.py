"""
### Radar de carburantes: el ETL diario

Cada día a las 7:00, hora de Madrid, descarga de la API del Ministerio los precios del día
anterior en todas las gasolineras de España y los deja listos para consultar.

1. `extraer` descarga el JSON del día y lo guarda tal cual en S3 (capa bruta).
2. `transformar` lo convierte en las tablas `estaciones` y `precios` y las guarda en S3.
3. `validar` comprueba la calidad. Si algo falla, ese día no se carga.
4. `cargar` sustituye ese día en el almacén (BigQuery o Postgres).
5. `publicar` guarda en MongoDB una ficha por gasolinera con sus precios, para buscar las
   que están cerca de un punto. Sin `MONGODB_URI`, no hace nada.

Para volver a procesar un día, lanza el DAG a mano con el parámetro `fecha` (AAAA-MM-DD).

En la versión publicada no hay un Airflow encendido todo el día: GitHub Actions ejecuta este
mismo DAG cada mañana con `airflow dags test` (ver .github/workflows/etl-diario.yml).

Las tareas reciben el resumen de la anterior. Si `validar` falla, ni `cargar` ni `publicar`
llegan a ejecutarse.

El DAG solo organiza las tareas. La lógica está en el paquete `carburantes`, dentro de src/.
"""

from datetime import UTC, datetime, timedelta

import pendulum
from airflow.sdk import CronDataIntervalTimetable, Param, dag, get_current_context, task

from carburantes import pipeline
from carburantes.config import Ajustes


@dag(
    dag_id="precios_carburantes",
    # Cada día a las 7:00 en Madrid. Con este calendario cada ejecución tiene un intervalo, y
    # la del día 11, que cubre del 10 al 11, procesa el día 10 (ver pipeline.dia_a_procesar).
    schedule=CronDataIntervalTimetable("0 7 * * *", timezone="Europe/Madrid"),
    start_date=pendulum.datetime(2026, 12, 1, tz="Europe/Madrid"),
    catchup=False,  # los días pasados no se rellenan solos; para eso está el backfill
    # Un día detrás de otro, para no saturar la API del Ministerio. Los backfill no miran este
    # límite, llevan el suyo (ver «cargar-dias» en el Makefile)
    max_active_runs=1,
    default_args={
        "retries": 3,  # si una tarea falla (por ejemplo, la API no responde), se repite 3 veces
        "retry_delay": timedelta(minutes=2),
        # Cada espera dobla la anterior: 2, 4 y 8 minutos como poco, porque Airflow les suma
        # un margen para que los reintentos de varias tareas no coincidan
        "retry_exponential_backoff": 2.0,
    },
    params={
        "fecha": Param(
            None,
            type=["null", "string"],
            format="date",
            description="Día a procesar (AAAA-MM-DD). Déjalo vacío para el que toca.",
        )
    },
    tags=["carburantes", "etl"],
    doc_md=__doc__,
)
def precios_carburantes():
    @task
    def extraer() -> dict:
        """Elige el día que toca y lo descarga de la API a S3."""
        contexto = get_current_context()
        fecha = pipeline.dia_a_procesar(
            contexto["params"]["fecha"],
            contexto.get("data_interval_start"),
            datetime.now(UTC),
        )
        return pipeline.extraer(fecha, Ajustes.desde_entorno())

    @task
    def transformar(resumen: dict) -> dict:
        """Convierte el JSON que dejó extraer en las tablas limpias y las guarda en S3."""
        return pipeline.transformar(resumen, Ajustes.desde_entorno())

    @task
    def validar(resumen: dict) -> dict:
        """Revisa las tablas. Si algo no cuadra lanza un error y cargar no llega a ejecutarse."""
        return pipeline.validar(resumen, Ajustes.desde_entorno())

    @task
    def cargar(resumen: dict) -> dict:
        """Sustituye ese día en el almacén, que es de donde lee la API."""
        return pipeline.cargar(resumen, Ajustes.desde_entorno())

    @task
    def publicar(resumen: dict) -> dict:
        """Guarda las fichas de las gasolineras en MongoDB, para buscar las cercanas."""
        return pipeline.publicar(resumen, Ajustes.desde_entorno())

    # extraer -> transformar -> validar -> cargar -> publicar
    publicar(cargar(validar(transformar(extraer()))))


precios_carburantes()
