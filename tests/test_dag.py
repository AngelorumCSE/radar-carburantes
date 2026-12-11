"""Pruebas del DAG de Airflow. Se saltan si Airflow no está instalado.

La última ejecuta el DAG entero con dag.test(), que corre las cinco tareas en este mismo
proceso, así que la API, S3 y el almacén siguen simulados como en el resto de pruebas.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pendulum
import pytest
import responses

from carburantes.almacen.postgres import AlmacenPostgres
from carburantes.extraccion import url_del_dia
from tests.ayudas import DIA, URL_API, como_bytes, respuesta_api

CARPETA_DAGS = Path(__file__).resolve().parents[1] / "dags"

# Airflow lee su configuración al importarse: antes se le indica una carpeta temporal para
# su base de datos (SQLite) y la carpeta donde está el DAG.
os.environ["AIRFLOW_HOME"] = tempfile.mkdtemp(prefix="airflow-pruebas-")
os.environ["AIRFLOW__CORE__DAGS_FOLDER"] = str(CARPETA_DAGS)
os.environ["AIRFLOW__CORE__LOAD_EXAMPLES"] = "false"
pytest.importorskip("airflow", reason="Airflow no está instalado")

from airflow.dag_processing.dagbag import DagBag  # noqa: E402
from airflow.sdk import CronDataIntervalTimetable  # noqa: E402


def cargar_dag():
    """Lee el archivo del DAG como lo hace Airflow y comprueba que no tiene errores."""
    bolsa = DagBag(dag_folder=str(CARPETA_DAGS))
    assert bolsa.import_errors == {}
    return bolsa.dags["precios_carburantes"]


def test_cinco_tareas_en_cadena():
    dag = cargar_dag()
    assert {t.task_id: sorted(t.upstream_task_ids) for t in dag.tasks} == {
        "extraer": [],
        "transformar": ["extraer"],
        "validar": ["transformar"],
        "cargar": ["validar"],
        "publicar": ["cargar"],
    }


def test_calendario_y_reintentos():
    dag = cargar_dag()
    assert isinstance(dag.timetable, CronDataIntervalTimetable)
    assert "0 7 * * *" in repr(dag.timetable)
    assert "Europe/Madrid" in repr(dag.timetable)
    assert dag.max_active_runs == 1
    assert all(tarea.retries == 3 for tarea in dag.tasks)
    assert all(tarea.retry_exponential_backoff == 2.0 for tarea in dag.tasks)


def test_ejecucion_completa(entorno, ajustes, aws):
    # dag.test() necesita la base de datos de Airflow creada
    comando = [sys.executable, "-m", "airflow", "db", "migrate"]
    subprocess.run(comando, check=True, capture_output=True)
    dag = cargar_dag()
    for tarea in dag.tasks:
        tarea.retries = 0  # si algo falla, que la prueba falle ya en vez de esperar

    # Una ejecución con fecha lógica del 11 a las 7:00 cubre el intervalo que empieza el 10
    # a las 7:00, así que tiene que procesar el día 10.
    with responses.RequestsMock() as api:
        api.get(url_del_dia(URL_API, DIA), body=como_bytes(respuesta_api()))
        ejecucion = dag.test(logical_date=pendulum.datetime(2026, 12, 11, 7, tz="Europe/Madrid"))

    assert ejecucion.state == "success"
    assert AlmacenPostgres(ajustes.database_url).ultima_fecha() == DIA
