# Credenciales (no se suben a Git)

Docker compose monta esta carpeta en `/opt/credenciales` dentro de los contenedores. Git
ignora todo lo que pongas aquí salvo este archivo.

Para usar BigQuery:

1. En Google Cloud, crea una cuenta de servicio con los roles **Editor de datos de
   BigQuery** (`roles/bigquery.dataEditor`) y **Usuario de trabajos de BigQuery**
   (`roles/bigquery.jobUser`).
2. Descarga su clave JSON y guárdala aquí como `bigquery.json`.
3. En `.env`, pon `ALMACEN=bigquery`, `BIGQUERY_PROYECTO` y
   `GOOGLE_APPLICATION_CREDENTIALS=/opt/credenciales/bigquery.json`.
