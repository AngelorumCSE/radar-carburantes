-- Se ejecuta solo la primera vez que arranca Postgres (con el volumen vacío).
-- La base de datos de Airflow la crea la propia imagen (POSTGRES_DB); esta es la del
-- almacén de datos, separada y con su propio usuario.
CREATE USER carburantes WITH PASSWORD 'carburantes';
CREATE DATABASE carburantes OWNER carburantes;
