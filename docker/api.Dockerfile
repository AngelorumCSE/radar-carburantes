# Imagen de la API en Flask, servida con gunicorn.
ARG PYTHON_VERSION=3.12
FROM python:${PYTHON_VERSION}-slim

ARG PYTHON_VERSION
ARG AIRFLOW_VERSION=3.4.1
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
# Mismas versiones que en la imagen de Airflow, para que el ETL y la API usen las mismas
# librerías (pandas, SQLAlchemy, google-cloud-bigquery...)
RUN pip install ".[api]" \
    --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-${AIRFLOW_VERSION}/constraints-${PYTHON_VERSION}.txt"

# Sin permisos de administrador dentro del contenedor
RUN useradd --create-home --uid 10001 api
USER api

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=4)"]
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "2", "--access-logfile", "-", "carburantes.api:create_app()"]
