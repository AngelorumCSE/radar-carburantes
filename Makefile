# Atajos para las tareas habituales: make instalar, make pruebas, make arrancar...

# Versiones de Airflow y Python del proyecto. Las de las demás librerías salen de las
# restricciones oficiales de Airflow, para usar en todas partes las mismas.
AIRFLOW_VERSION := 3.4.1
PYTHON_VERSION := 3.12
RESTRICCIONES := https://raw.githubusercontent.com/apache/airflow/constraints-$(AIRFLOW_VERSION)/constraints-$(PYTHON_VERSION).txt

.PHONY: instalar pruebas pruebas-web estilo arrancar parar cargar-dias

instalar:  # instala el proyecto, Airflow y las herramientas de pruebas (en un entorno virtual)
	pip install "apache-airflow==$(AIRFLOW_VERSION)" -e ".[api,dev]" --constraint "$(RESTRICCIONES)"

pruebas:  # ejecuta las pruebas y mide la cobertura
	pytest --cov

pruebas-web:  # ejecuta las pruebas de la web (hace falta Node)
	cd web && npm ci && npm test

estilo:  # revisa el estilo del código
	ruff check .
	ruff format --check .

arrancar:  # levanta Airflow, Postgres, MongoDB, el simulador de S3, la API y la web
	docker compose up -d --build

parar:  # para los contenedores (los datos de Postgres y MongoDB se conservan)
	docker compose down

# Carga días pasados con un backfill de Airflow. Ejemplo:
#   make cargar-dias DESDE=2026-11-01 HASTA=2026-11-30
# La hora de --to-date hace falta porque Airflow toma una fecha sin hora como las 00:00 y
# la ejecución de cada día empieza a las 7:00: sin ella, el último día quedaría fuera.
# Un backfill lanza hasta 10 días a la vez, aunque el DAG tenga max_active_runs=1. Con
# --max-active-runs 1 van de uno en uno, para no pedirle al Ministerio diez días de golpe.
cargar-dias:
	docker compose exec airflow-scheduler airflow backfill create --dag-id precios_carburantes \
		--from-date $(DESDE) --to-date "$(HASTA)T23:59:59+01:00" --max-active-runs 1
