"""
### Precios de carburantes: ETL diario

Cada día a las 7:00 (hora de Madrid) descarga de la API del Ministerio los precios del día
anterior en todas las gasolineras de España y los deja listos para consultar:

1. **extraer**: descarga el JSON del día y lo guarda tal cual en S3 (capa bruta).
2. **transformar**: lo convierte en las tablas `estaciones` y `precios` y las guarda en S3.
3. **validar**: comprueba la calidad; si algo falla, el día no se carga.
4. **cargar**: sustituye ese día en el almacén (BigQuery o Postgres).

**Reprocesar un día:** lanza el DAG a mano con el parámetro `fecha` (AAAA-MM-DD).

El DAG solo organiza las tareas: la lógica está en el paquete `carburantes` (carpeta src/).
"""

from datetime import UTC, datetime, timedelta

import pendulum
from airflow.sdk import CronDataIntervalTimetable, Param, dag, get_current_context, task

from carburantes import pipeline
from carburantes.config import Ajustes


@dag(
    dag_id="precios_carburantes",
    # Cada día a las 7:00 en Madrid. Con este calendario, cada ejecución tiene un intervalo:
    # la del día 11 cubre del 10 al 11 y procesa el día 10 (ver pipeline.dia_a_procesar).
    schedule=CronDataIntervalTimetable("0 7 * * *", timezone="Europe/Madrid"),
    start_date=pendulum.datetime(2026, 12, 1, tz="Europe/Madrid"),
    catchup=False,  # no rellena solo los días pasados: eso se hace a propósito, con un backfill
    max_active_runs=1,  # un día detrás de otro, para no saturar la API del Ministerio
    default_args={
        "retries": 3,  # si una tarea falla (por ejemplo, la API no responde), se repite 3 veces
        "retry_delay": timedelta(minutes=2),
        "retry_exponential_backoff": True,  # esperando cada vez más: 2, 4 y 8 minutos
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
        return pipeline.transformar(resumen, Ajustes.desde_entorno())

    @task
    def validar(resumen: dict) -> dict:
        return pipeline.validar(resumen, Ajustes.desde_entorno())

    @task
    def cargar(resumen: dict) -> dict:
        return pipeline.cargar(resumen, Ajustes.desde_entorno())

    # Cada tarea recibe el resumen de la anterior: extraer -> transformar -> validar -> cargar
    cargar(validar(transformar(extraer())))


precios_carburantes()
