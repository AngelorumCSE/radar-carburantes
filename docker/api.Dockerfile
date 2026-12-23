# Imagen de la API y la web del mapa, servidas juntas con uvicorn.
ARG PYTHON_VERSION=3.12

# Primera parte: compila la web con Node. De aquí solo se aprovecha la carpeta dist
FROM node:24-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web ./
RUN npm run build

# Segunda parte: la imagen final, solo con Python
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
COPY asgi.py ./
COPY --from=web /web/dist ./web/dist

# Sin permisos de administrador dentro del contenedor
RUN useradd --create-home --uid 10001 api
USER api

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=4)"]
CMD ["uvicorn", "asgi:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
