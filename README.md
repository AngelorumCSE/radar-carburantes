# Precios de carburantes: pipeline de datos

[![CI](https://github.com/AngelorumCSE/precios-carburantes-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/AngelorumCSE/precios-carburantes-pipeline/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Apache Airflow](https://img.shields.io/badge/Apache_Airflow-3.4-017CEE?logo=apacheairflow&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.1-000000?logo=flask&logoColor=white)
![BigQuery](https://img.shields.io/badge/BigQuery-669DF6?logo=googlebigquery&logoColor=white)
![Amazon S3](https://img.shields.io/badge/Amazon_S3-569A31?logo=amazons3&logoColor=white)
![Docker](https://img.shields.io/badge/Docker_Compose-2496ED?logo=docker&logoColor=white)

Pipeline de datos que guarda cada día los precios de todas las gasolineras de España (unas
11.500) y los ofrece en una API REST. Es la parte de datos de
[gasolineras-cercanas](https://github.com/AngelorumCSE/gasolineras-cercanas): aquella web
consulta los precios de ahora mismo y este proyecto construye el histórico para analizarlo.

> **English summary.** A daily batch pipeline for Spanish fuel prices. An Apache Airflow 3
> DAG downloads the official snapshot of every petrol station from the Ministry's REST API,
> lands the raw JSON in Amazon S3, turns it into clean Parquet tables with pandas, audits
> them with data-quality checks (write-audit-publish) and loads the day into Google
> BigQuery, in date-partitioned, clustered tables that are overwritten one partition at a
> time, so re-runs and backfills never duplicate data. A Flask REST API serves province
> averages, daily trends and the cheapest stations. Everything runs locally with Docker
> Compose (Postgres and an S3 emulator stand in for the cloud), and GitHub Actions runs
> linting, the test suite and an end-to-end Docker test on every push.

## Cómo funciona

```mermaid
flowchart LR
  M["API REST del Ministerio"] --> X
  subgraph dag ["DAG de Airflow (cada día a las 7:00)"]
    direction LR
    X[extraer] --> T[transformar] --> V[validar] --> C[cargar]
  end
  X -.->|JSON bruto| S3[("Amazon S3")]
  T -.->|Parquet| S3
  C --> BQ[("BigQuery")]
  BQ --> F["API REST en Flask"]
```

Cada día a las 7:00, un DAG de Airflow procesa el día anterior en cuatro tareas:

1. **extraer** descarga el día de la API del Ministerio y guarda la respuesta tal cual,
   comprimida, en S3 (`bruto/`).
2. **transformar** la convierte en dos tablas limpias, `estaciones` y `precios`, y las
   guarda en Parquet en S3 (`procesado/`).
3. **validar** comprueba la calidad de las tablas. Si algo está mal, el DAG se para y ese
   día no se publica.
4. **cargar** sustituye ese día en BigQuery (o en Postgres, en local), que es lo que
   consulta la API.

### Decisiones de diseño

- **Un día concreto por ejecución.** El DAG no pide «los precios de ahora», sino los de un
  día, así que repetir una ejecución o cargar meses pasados (backfill) da siempre el mismo
  resultado. Usa un calendario con intervalos (`CronDataIntervalTimetable`): la ejecución
  de las 7:00 del día 11 procesa el día 10.
- **Dos capas en S3.** La respuesta original se guarda en `bruto/` y las tablas limpias en
  `procesado/`, en carpetas `fecha=AAAA-MM-DD` que Athena o Glue leen como particiones. Si
  cambia la limpieza, se reprocesa desde S3 sin volver a pedir nada al Ministerio.
- **Escribir, auditar, publicar.** `validar` comprueba que los datos son del día pedido,
  que no faltan gasolineras, que no hay duplicados y que no se han descartado demasiados
  precios. La API nunca enseña datos a medias.
- **Cargas idempotentes en BigQuery.** Las tablas están particionadas por día y agrupadas
  (clustering) por provincia y carburante. Cada día se carga con un trabajo de carga que
  sustituye solo su partición (`precios$20261210` con `WRITE_TRUNCATE`): repetirlo no
  duplica nada y no necesita DML, que el sandbox gratuito de BigQuery no permite.
- **Formato largo.** La API trae un campo por carburante (23, casi siempre vacíos). En
  `precios` hay una fila por gasolinera, carburante y día, solo con los precios que existen.
- **El DAG solo organiza.** La lógica está en el paquete `carburantes` (carpeta `src/`),
  que no depende de Airflow: se prueba sin él y la API reutiliza su código.
- **El mismo código en local y en la nube.** Unas variables de entorno eligen entre S3 de
  AWS o un simulador y entre BigQuery o Postgres (ver `.env.example`).

### Detalles de la API del Ministerio

- Los números llevan coma decimal (`"1,459"`) y los campos vacíos son textos vacíos.
- A veces dice que envía HTML (`Content-Type: text/html`) aunque envía JSON. Si se deja que
  `requests` convierta la respuesta en texto, la lee como Latin-1 y estropea las tildes
  (`Dirección` pasa a ser `DirecciÃ³n`); por eso el JSON se lee directamente de los bytes.
- Puede haber coordenadas erróneas, como (0, 0), y precios mal tecleados. Las coordenadas
  fuera de España se dejan vacías y los precios imposibles se descartan y se cuentan.
- El servicio histórico solo tiene datos hasta ayer: con la fecha de hoy responde HTTP 400.
- La API está publicada en dos dominios: `energia.serviciosmin.gob.es`, el que usa el
  proyecto, y `sedeaplicaciones.minetur.gob.es`, que en diciembre de 2026 respondía con
  error 503. Se puede cambiar con la variable `CARBURANTES_API_URL`.

## Modelo de datos

| Tabla | Una fila por | Columnas |
|---|---|---|
| `estaciones` | gasolinera y día | `fecha`, `ideess` (identificador del Ministerio), `rotulo`, `direccion`, `codigo_postal`, `localidad`, `municipio`, `provincia`, `id_provincia`, `latitud`, `longitud`, `horario` |
| `precios` | gasolinera, carburante y día | `fecha`, `ideess`, `producto`, `id_provincia`, `precio` |

Los precios están en €/l, salvo el gas natural, el biogás y el hidrógeno, que van en €/kg (el
catálogo está en `src/carburantes/productos.py`). Por ejemplo, en BigQuery:

```sql
-- Precio medio del gasóleo A en cada provincia el 10 de diciembre de 2026
SELECT e.provincia, ROUND(AVG(p.precio), 3) AS precio_medio, COUNT(*) AS gasolineras
FROM carburantes.precios AS p
JOIN carburantes.estaciones AS e USING (fecha, ideess)
WHERE p.fecha = '2026-12-10' AND p.producto = 'gasoleo_a'
GROUP BY e.provincia
ORDER BY precio_medio;
```

## La API

Si no se indica `fecha=AAAA-MM-DD`, las rutas usan el último día cargado. Todas las
respuestas, también los errores, son JSON.

| Ruta | Qué devuelve |
|---|---|
| `GET /api/v1/estado` | El almacén en uso y el último día cargado |
| `GET /api/v1/productos` | Los carburantes y sus identificadores |
| `GET /api/v1/precios/provincias?producto=gasoleo_a` | Precio medio, mínimo y máximo en cada provincia |
| `GET /api/v1/precios/evolucion?producto=gasoleo_a&provincia=29` | Evolución diaria; por defecto, los últimos 30 días (`desde` y `hasta` para elegir otros) |
| `GET /api/v1/gasolineras/baratas?producto=gasoleo_a&provincia=29&limite=10` | Las gasolineras más baratas |
| `GET /api/v1/gasolineras/{id}` | La ficha de una gasolinera con todos sus precios |

`provincia` es el código del INE (29 es Málaga). Un ejemplo con los datos de prueba
(`tests/datos`):

```bash
curl "http://localhost:8000/api/v1/gasolineras/baratas?producto=gasoleo_a&provincia=29&limite=1"
```

```json
{
  "fecha": "2026-12-10",
  "producto": "gasoleo_a",
  "provincia": "29",
  "gasolineras": [
    {
      "ideess": "12021",
      "rotulo": "PLENOIL",
      "direccion": "CALLE HERMANOS LUMIERE, 1",
      "municipio": "Málaga",
      "provincia": "Málaga",
      "latitud": 36.700583,
      "longitud": -4.474472,
      "precio": 1.299
    }
  ]
}
```

## Ejecutar en local

Requisitos: Docker Desktop (o Docker con Compose) con al menos 4 GB de memoria.

```bash
docker compose up -d --build     # o: make arrancar
```

- **Airflow:** http://localhost:8080 (en local se entra sin usuario ni contraseña).
- **API:** http://localhost:8000/api/v1/estado
- **Almacén (Postgres):** `localhost:5433`; base de datos, usuario y contraseña
  `carburantes`.

Al arrancar, el DAG ya está activo y carga el día de ayer (necesita Internet). Con datos
reales, cada día tarda menos de un minuto: el 10 de diciembre de 2026 dejó 11.559
gasolineras y 43.159 precios de 52 provincias (con Ceuta y Melilla), sin ningún precio
descartado. Para cargar días pasados con un backfill de Airflow:

```bash
make cargar-dias DESDE=2026-11-01 HASTA=2026-11-30
```

Para volver a procesar un día concreto, lanza el DAG desde Airflow con el parámetro `fecha`,
o desde la terminal:

```bash
docker compose exec airflow-scheduler airflow dags trigger precios_carburantes --conf '{"fecha": "2026-12-01"}'
```

## Usar AWS y BigQuery de verdad

Copia `.env.example` en `.env`, cambia las variables que se indican y vuelve a ejecutar
`docker compose up -d`.

- **S3:** crea un bucket (por ejemplo, en `eu-south-2`, la región de España) y un usuario
  de IAM con la política de `infra/aws/politica-iam-s3.json`, que solo deja leer y escribir
  en `bruto/` y `procesado/`. En `.env`, deja `S3_ENDPOINT_URL` vacía y pon el bucket y las
  claves.
- **BigQuery:** crea una cuenta de servicio con los roles Editor de datos de BigQuery y
  Usuario de trabajos de BigQuery y guarda su clave en `credenciales/` (ver
  `credenciales/LEEME.md`). Vale el sandbox gratuito, sin tarjeta, porque no se usa DML;
  allí las tablas y las particiones se borran solas a los 60 días.
- Con credenciales de verdad, cambia también `AIRFLOW_JWT_SECRET` y no expongas Airflow
  fuera de tu ordenador: en local entra cualquiera sin contraseña.

## Pruebas y CI

```bash
make instalar   # Airflow 3.4, el proyecto y las herramientas de pruebas
make pruebas    # pytest con cobertura
make estilo     # ruff
```

Las pruebas no usan Internet ni la nube: la API del Ministerio se simula con `responses`,
S3 con `moto`, BigQuery con un cliente simulado y el almacén es SQLite. Cubren la limpieza
de los datos, las comprobaciones de calidad, las cargas idempotentes, las consultas, cada
ruta de la API y el DAG, que se ejecuta entero con `dag.test()`.

GitHub Actions, en cada `push`:

1. **Estilo:** `ruff check` y `ruff format --check`.
2. **Pruebas:** `pytest` con Airflow 3.4 y al menos un 90 % del código cubierto.
3. **Docker de principio a fin:** construye las imágenes, levanta todo con una API del
   Ministerio simulada, espera a que el DAG cargue un día y comprueba que la API lo devuelve.

## Cómo leer el código

Cada archivo empieza con un comentario que explica para qué sirve. En este orden se sigue
un día de principio a fin:

1. `dags/precios_carburantes.py`: el DAG y sus cuatro tareas.
2. `src/carburantes/pipeline.py`: los cuatro pasos.
3. `extraccion.py`, `transformacion.py` y `calidad.py`: descargar, limpiar y revisar.
4. `lago.py` (S3) y `almacen/` (BigQuery, Postgres y las consultas comunes, en `base.py`).
5. `api.py`: la API en Flask.

## Estructura

```
dags/precios_carburantes.py      DAG de Airflow
src/carburantes/
  config.py                      configuración con variables de entorno
  productos.py                   catálogo de carburantes y sus unidades
  extraccion.py                  descarga de la API del Ministerio
  transformacion.py              del JSON a las tablas estaciones y precios
  calidad.py                     comprobaciones antes de publicar
  lago.py                        lago de datos en S3 (bruto y procesado)
  pipeline.py                    los cuatro pasos del ETL
  almacen/                       BigQuery, Postgres y las consultas de la API
  api.py                         la API en Flask
tests/                           pruebas (pytest) y una respuesta de ejemplo de la API
docker/                          Dockerfiles, inicio de Postgres y la prueba de la CI
infra/aws/politica-iam-s3.json   permisos mínimos de IAM para el bucket
docker-compose.yml               el entorno local completo
```

## Ideas para seguir

- Crear el bucket, el dataset y los permisos con Terraform.
- Llevarlo a la nube con Cloud Composer o Amazon MWAA, y la API a Cloud Run.
- Un cuadro de mando en Looker Studio sobre las tablas de BigQuery.
- Avisar por correo o por Slack cuando un día no pase la calidad.
