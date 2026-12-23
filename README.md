# Radar de carburantes

[![CI](https://github.com/AngelorumCSE/radar-carburantes/actions/workflows/ci.yml/badge.svg)](https://github.com/AngelorumCSE/radar-carburantes/actions/workflows/ci.yml)
[![ETL diario](https://github.com/AngelorumCSE/radar-carburantes/actions/workflows/etl-diario.yml/badge.svg)](https://github.com/AngelorumCSE/radar-carburantes/actions/workflows/etl-diario.yml)
[![Último día cargado](https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2FAngelorumCSE%2Fradar-carburantes%2Fmain%2Festado%2Fultima_carga.json)](https://precios-carburantes.vercel.app/api/v1/estado)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Apache Airflow](https://img.shields.io/badge/Apache_Airflow-3.4-017CEE?logo=apacheairflow&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.165-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19-20232A?logo=react&logoColor=61DAFB)
![BigQuery](https://img.shields.io/badge/BigQuery-669DF6?logo=googlebigquery&logoColor=white)
![Amazon S3](https://img.shields.io/badge/Amazon_S3-569A31?logo=amazons3&logoColor=white)
![MongoDB](https://img.shields.io/badge/MongoDB-47A248?logo=mongodb&logoColor=white)
![Docker](https://img.shields.io/badge/Docker_Compose-2496ED?logo=docker&logoColor=white)
[![Licencia MIT](https://img.shields.io/badge/licencia-MIT-green)](LICENSE)

Un mapa con las gasolineras más baratas cerca de ti y el precio de cada una día a día, para
saber si es cara o barata y si está subiendo o bajando.

**Pruébalo en https://precios-carburantes.vercel.app** · [Probar la API](https://precios-carburantes.vercel.app/docs)

![El mapa de Radar de carburantes, con el histórico de una gasolinera de Madrid](docs/web.png)

Los precios son los oficiales. Cada mañana el proyecto recoge los de todas las gasolineras de
España (unas 11.500), los comprueba y los guarda junto a los de los días anteriores. Funciona
solo y no cuesta nada.

> *In English.* A map of the cheapest petrol stations in Spain and the daily price history of
> each one. Every morning an Apache Airflow DAG downloads the official prices, keeps the raw
> files in an S3 data lake, checks them and loads them into BigQuery, plus one document per
> station into MongoDB for nearby searches. A FastAPI service exposes the data and a React app
> shows it. It runs unattended on free tiers, with Docker Compose for local use and an end-to-end
> test in CI.

## Cómo funciona

```mermaid
flowchart TD
  M["API REST del Ministerio"] --> dag
  subgraph dag ["DAG de Airflow (cada mañana)"]
    direction LR
    X[extraer] --> T[transformar] --> V[validar] -->|si pasa la calidad| C[cargar] --> P[publicar]
  end
  dag -.->|"JSON bruto y Parquet"| S3[("Lago de datos en S3")]
  dag -->|"el día, ya validado"| BQ[("BigQuery")]
  dag -->|"una ficha por gasolinera"| MG[("MongoDB")]
  BQ -->|"histórico"| F["API REST en FastAPI"]
  MG -->|"gasolineras cercanas"| F
  F --> W["Web con el mapa"]
```

Airflow procesa cada mañana el día anterior en cinco tareas:

1. `extraer` descarga el listado del Ministerio (unos 12 MB de JSON) y lo guarda tal cual en S3.
2. `transformar` lo convierte con pandas en dos tablas limpias, `estaciones` y `precios`.
3. `validar` comprueba que el día está completo y que los precios tienen sentido.
4. `cargar` lo guarda en BigQuery.
5. `publicar` deja en MongoDB una ficha por gasolinera, con sus precios de ese día.

La web está hecha en React y pide los datos a una API en FastAPI. Para saber qué gasolineras
tienes cerca, la API pregunta a MongoDB, que tiene un índice para buscar por distancia. El precio
día a día sale de BigQuery, donde está el histórico.

En la versión publicada, el S3 es Backblaze B2, que usa la misma API y tiene 10 GB gratis.

## Algunas decisiones

**Repetir un día no estropea nada.** Cada carga sustituye ese día entero en S3, en BigQuery y
en MongoDB. Se puede lanzar dos veces, o volver a cargar un mes pasado, sin duplicar precios.

**Un día malo no llega a la web.** Si faltan gasolineras o hay demasiados precios
imposibles, el proceso se para antes de cargar y la web sigue con el día anterior.

**El Ministerio solo acepta conexiones desde la Unión Europea.** El proceso diario corre en
los servidores de GitHub, que están en Estados Unidos, así que descarga a través de la propia
API, publicada en Fráncfort. Para que nadie más use ese atajo, cada petición lleva un token
firmado por Google ([cómo está montado](docs/detalles.md#en-la-nube-gratis)).

**El SQL del histórico.** Para comparar una gasolinera con su provincia hace falta la media de
cada día sin perder las filas de cada gasolinera. Eso lo resuelve una función de ventana:

```sql
WITH con_media AS (
    SELECT fecha, ideess, precio,
           AVG(precio) OVER (PARTITION BY fecha, id_provincia) AS precio_provincia
    FROM precios
    WHERE producto = 'gasolina_95_e5' AND fecha BETWEEN '2026-12-01' AND '2026-12-22'
)
SELECT fecha, precio, precio_provincia
FROM con_media
WHERE ideess = '12145' -- la de la captura
ORDER BY fecha
```

El filtro de la gasolinera va al final porque el `WHERE` se aplica antes que las ventanas: dentro
del primer bloque, la media sería la de una sola gasolinera.
[Las otras consultas](docs/detalles.md#consultas-con-funciones-de-ventana) usan `LAG`,
`ROW_NUMBER` y una media móvil de 7 días.

## Probarlo en tu ordenador

Hace falta Docker con al menos 4 GB de memoria. No hay que crear cuentas ni poner claves: en
local, Postgres hace de BigQuery y un simulador hace de S3.

```bash
docker compose up -d --build
```

- La web, en http://localhost:8000, y la API, en http://localhost:8000/docs.
- Airflow, en http://localhost:8080, sin usuario ni contraseña.

Al arrancar carga el día de ayer, así que los primeros precios tardan un poco en salir. Para
pararlo, `docker compose down`.

Las pruebas no salen a Internet ni tocan la nube:

```bash
make instalar      # Airflow, el proyecto y las herramientas de pruebas
make pruebas       # pytest con cobertura
make pruebas-web   # las de la web, con Node
```

En cada cambio, GitHub Actions las pasa todas, exige que cubran al menos el 90 % del código y
levanta el proyecto entero con Docker para comprobar que un día llega desde la descarga hasta la
API.

## El código

Cada archivo empieza con un comentario que explica para qué sirve. Un buen sitio para empezar es
`dags/precios_carburantes.py`, el DAG, y seguir por `pipeline.py`.

```
dags/precios_carburantes.py      DAG de Airflow
src/carburantes/
  config.py                      configuración con variables de entorno
  productos.py                   catálogo de carburantes y sus unidades
  extraccion.py                  descarga de la API del Ministerio
  transformacion.py              del JSON a las tablas estaciones y precios
  calidad.py                     comprobaciones antes de publicar
  lago.py                        lago de datos en S3 (bruto y procesado)
  pipeline.py                    los cinco pasos del ETL
  almacen/                       BigQuery, Postgres y las consultas SQL de la API
  fichas.py                      las fichas de las gasolineras en MongoDB y su búsqueda
  api.py                         la API en FastAPI
  relevo.py                      relevo hacia el Ministerio, solo para el ETL
  estado.py                      la insignia del último día cargado
web/                             la web del mapa: React, Leaflet y sus pruebas
asgi.py                          junta la web y la API en una sola aplicación
tests/                           pruebas (pytest) y una respuesta de ejemplo de la API
docker/                          Dockerfiles, inicio de Postgres y la prueba de la CI
docs/                            la explicación en detalle y las capturas
infra/aws/politica-iam-s3.json   permisos mínimos de IAM para el bucket
docker-compose.yml               el entorno local completo
.github/workflows/               la CI y el ETL diario
estado/ultima_carga.json         último día cargado (lo escribe el ETL diario)
vercel.json                      cómo se publica en Vercel
```

## Más detalle

En [docs/detalles.md](docs/detalles.md) está lo que aquí falta: el
[modelo de datos](docs/detalles.md#modelo-de-datos), [todas las rutas de la
API](docs/detalles.md#las-rutas-de-la-api), las
[decisiones de diseño](docs/detalles.md#decisiones-de-diseño), las
[manías de la API del Ministerio](docs/detalles.md#rarezas-de-la-api-del-ministerio) y cómo
[usarlo con S3, BigQuery y MongoDB Atlas de
verdad](docs/detalles.md#usar-s3-bigquery-y-mongodb-atlas-de-verdad).

La web del mapa empezó como un proyecto aparte,
[gasolineras-cercanas](https://github.com/AngelorumCSE/gasolineras-cercanas), que preguntaba los
precios del momento al Ministerio. Al traerla aquí ganó el histórico, y aquel repositorio está
archivado.

Autor: Ángel Carlos Soler Encinas · Licencia [MIT](LICENSE)
