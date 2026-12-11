# Imagen de Airflow 3 con el paquete del ETL (src/carburantes) instalado.
#
# Las versiones de las dependencias (pandas, boto3, google-cloud-bigquery...) salen de las
# restricciones oficiales de Airflow, como recomienda su documentación, para no romper
# ninguna de las librerías que ya trae la imagen.
ARG AIRFLOW_VERSION=3.4.1
ARG PYTHON_VERSION=3.12
FROM apache/airflow:${AIRFLOW_VERSION}-python${PYTHON_VERSION}

ARG AIRFLOW_VERSION
ARG PYTHON_VERSION

COPY --chown=airflow:root pyproject.toml README.md /opt/carburantes/
COPY --chown=airflow:root src /opt/carburantes/src
RUN pip install --no-cache-dir "apache-airflow==${AIRFLOW_VERSION}" /opt/carburantes \
    --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-${AIRFLOW_VERSION}/constraints-${PYTHON_VERSION}.txt"

# En local, docker compose monta además la carpeta dags/ para ver los cambios al momento
COPY --chown=airflow:root dags /opt/airflow/dags
