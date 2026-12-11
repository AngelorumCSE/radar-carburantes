# Pipeline de precios de carburantes

[![CI](https://github.com/AngelorumCSE/precios-carburantes-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/AngelorumCSE/precios-carburantes-pipeline/actions/workflows/ci.yml)
[![ETL diario](https://github.com/AngelorumCSE/precios-carburantes-pipeline/actions/workflows/etl-diario.yml/badge.svg)](https://github.com/AngelorumCSE/precios-carburantes-pipeline/actions/workflows/etl-diario.yml)
[![Último día cargado](https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2FAngelorumCSE%2Fprecios-carburantes-pipeline%2Fmain%2Festado%2Fultima_carga.json)](https://precios-carburantes.vercel.app/api/v1/estado)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Apache Airflow](https://img.shields.io/badge/Apache_Airflow-3.4-017CEE?logo=apacheairflow&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.1-000000?logo=flask&logoColor=white)
![BigQuery](https://img.shields.io/badge/BigQuery-669DF6?logo=googlebigquery&logoColor=white)
![Amazon S3](https://img.shields.io/badge/Amazon_S3-569A31?logo=amazons3&logoColor=white)
![MongoDB](https://img.shields.io/badge/MongoDB-47A248?logo=mongodb&logoColor=white)
![Docker](https://img.shields.io/badge/Docker_Compose-2496ED?logo=docker&logoColor=white)
[![Licencia MIT](https://img.shields.io/badge/licencia-MIT-green)](LICENSE)

Cada mañana, este proyecto guarda los precios de todas las gasolineras de España (unas
11.500) y los publica en una API REST, que también sabe buscar las que están cerca de un
punto. Es la parte de datos de
[gasolineras-cercanas](https://github.com/AngelorumCSE/gasolineras-cercanas): aquella web
enseña los precios de ahora mismo y aquí se construye el histórico para poder analizarlo.

La API está publicada en https://precios-carburantes.vercel.app, con unas cuantas consultas
de ejemplo en la portada, y se actualiza sola cada mañana sin coste (ver
[En la nube, gratis](#en-la-nube-gratis)).

> *English summary.* A daily batch pipeline for Spanish fuel prices. Every morning an Apache
> Airflow 3 DAG pulls the official snapshot of all petrol stations from the Ministry's REST API
> and keeps the raw JSON in an S3 data lake. The data is turned into clean Parquet tables with
> pandas, and they must pass data-quality checks (write-audit-publish) before the day goes into
> Google BigQuery. Tables are partitioned by date and each load replaces a single partition, so
> re-runs and backfills never duplicate anything. A last task writes one MongoDB document per
> station, with its prices nested and a 2dsphere index, so the API can find the stations within
> a few kilometres of a point. A small Flask API serves the results, with SQL that uses CTEs
> and window functions (LAG, ROW_NUMBER and a 7-day moving average) and a $geoNear
> aggregation for the nearby search. Locally it all runs with Docker Compose, with Postgres,
> MongoDB and an S3 emulator standing in for the cloud, and GitHub Actions checks every push
> with a full end-to-end run in Docker. The live version costs nothing: GitHub Actions runs the
> DAG every morning, Backblaze B2 serves as S3, BigQuery runs in its free sandbox, MongoDB
> Atlas on its free cluster and Vercel hosts the API in Frankfurt. The Ministry only accepts
> connections from the EU, so the API also relays the daily download for the US-based GitHub
> runners, accepting only Google-signed tokens from the ETL.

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
  BQ --> F["API REST en Flask"]
  MG -->|"gasolineras cercanas"| F
```

Cada mañana, un DAG de Airflow procesa el día anterior en cinco tareas:

1. `extraer` descarga el día de la API del Ministerio y guarda la respuesta tal cual,
   comprimida, en S3 (`bruto/`).
2. `transformar` la convierte en dos tablas limpias, `estaciones` y `precios`, y las guarda
   en Parquet en S3 (`procesado/`).
3. `validar` comprueba la calidad de las tablas. Si algo no cuadra, el DAG se para y ese día
   no se publica.
4. `cargar` sustituye ese día en BigQuery (o en Postgres, en local), que es de donde lee la
   API.
5. `publicar` guarda en MongoDB una ficha por gasolinera, con sus precios del día dentro,
   para la ruta que busca las gasolineras cercanas a un punto (ver
   [Gasolineras cercanas con MongoDB](#gasolineras-cercanas-con-mongodb)).

Entre una tarea y la siguiente solo viaja por XCom un resumen pequeño: el día que se procesa,
la fecha que trae la respuesta del Ministerio y cuántos precios se descartaron. Los datos van
siempre por S3.

### Decisiones de diseño

Cada ejecución procesa un día concreto, el que marca su intervalo: con
`CronDataIntervalTimetable`, la ejecución de las 7:00 del día 11 procesa el día 10. Gracias a
eso, repetir una ejecución o cargar meses pasados con un backfill da siempre el mismo
resultado.

S3 tiene dos capas. En `bruto/` queda la respuesta original y en `procesado/`, las tablas
limpias, en carpetas `fecha=AAAA-MM-DD` que Athena o Glue leen como particiones. Si un día
cambia la limpieza, se reprocesa desde S3 sin volver a pedir nada al Ministerio.

Antes de publicar, `validar` comprueba que los datos son del día pedido, que no faltan
gasolineras, que no hay duplicados y que no se han descartado demasiados precios. Es el
patrón write-audit-publish: si algo falla, la API sigue enseñando los datos de antes.

Si una tarea falla, por ejemplo porque el Ministerio no responde, Airflow la repite hasta
tres veces. Cada espera dobla la anterior: 2, 4 y 8 minutos como poco.

En BigQuery las tablas están particionadas por día y agrupadas (clustering) por provincia y
carburante. Cada carga sustituye solo la partición de su día (`precios$20261210` con
`WRITE_TRUNCATE`), así que repetirla no duplica nada, y tampoco necesita DML, que el sandbox
gratuito de BigQuery no permite.

Las consultas de la API son las mismas en BigQuery, Postgres y SQLite (con SQLite se hacen
las pruebas). Por eso las fechas que necesitan, como «seis días antes» para la media móvil,
se calculan en Python y llegan como parámetros: cada base de datos resta fechas a su manera.
Y por eso los precios se redondean en Python y no con `ROUND`, que en Postgres no existe para
números `double precision`.

La API del Ministerio trae un campo por carburante, 23 en total y casi siempre vacíos. En la
tabla `precios` hay una fila por gasolinera, carburante y día, y solo se guardan los precios
que existen.

El DAG se limita a organizar las tareas. La lógica está en el paquete `carburantes` (carpeta
`src/`), que no depende de Airflow: se prueba sin él y la API reutiliza su código. Y el
código es el mismo en local que en la nube; unas pocas variables de entorno deciden si se
usa S3 de AWS, otro compatible o un simulador, y BigQuery o Postgres (ver `.env.example`).

### Rarezas de la API del Ministerio

Los números llegan con coma decimal (`"1,459"`) y los campos vacíos, como textos vacíos. A
veces la respuesta dice que es HTML (`Content-Type: text/html`) aunque sea JSON, y si se deja
que `requests` la convierta en texto, la lee como Latin-1 y `Dirección` acaba como
`DirecciÃ³n`. Por eso el JSON se lee directamente de los bytes.

También aparecen coordenadas imposibles, como (0, 0), y algún precio mal tecleado. Las
coordenadas fuera de España se dejan vacías; los precios imposibles se descartan y se
cuentan.

El servicio histórico solo tiene datos hasta ayer, y con la fecha de hoy responde HTTP 400.
Está publicado en dos dominios: `energia.serviciosmin.gob.es`, que es el que usa el proyecto,
y `sedeaplicaciones.minetur.gob.es`, que en diciembre de 2026 respondía con error 503. Se
puede cambiar con la variable `CARBURANTES_API_URL`.

Además, el servidor solo acepta conexiones desde la Unión Europea. En diciembre de 2026, una
prueba con check-host.net desde unas 60 ubicaciones conectaba desde Alemania, Francia o
Portugal y se quedaba sin respuesta desde Estados Unidos, Reino Unido o Suiza. Desde un
ordenador en España no se nota, pero los servidores de GitHub Actions están en Estados
Unidos (ver [En la nube, gratis](#en-la-nube-gratis)).

## Modelo de datos

En `estaciones` hay una fila por gasolinera y día, y en `precios`, una por gasolinera,
carburante y día. Las dos se unen por la fecha y el identificador de la gasolinera.

```mermaid
erDiagram
  estaciones ||--o{ precios : "fecha + ideess"
  estaciones {
    DATE fecha PK "día de los datos"
    STRING ideess PK "identificador del Ministerio"
    STRING rotulo
    STRING direccion
    STRING codigo_postal
    STRING localidad
    STRING municipio
    STRING provincia
    STRING id_provincia "código del INE, 29 es Málaga"
    FLOAT latitud
    FLOAT longitud
    STRING horario
  }
  precios {
    DATE fecha PK
    STRING ideess PK
    STRING producto PK "gasoleo_a, gasolina_95_e5..."
    STRING id_provincia "copia de estaciones, para filtrar sin JOIN"
    FLOAT precio "en euros por litro o por kilo"
  }
```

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

Si no se indica `fecha=AAAA-MM-DD`, las rutas usan el último día cargado. Las respuestas son
JSON, también los errores. Lo único en HTML es la portada (`/`), una página con enlaces a
consultas de ejemplo para quien llega desde el navegador.

| Ruta | Qué devuelve |
|---|---|
| `GET /api/v1/estado` | El almacén en uso y el último día cargado |
| `GET /api/v1/productos` | Los carburantes y sus identificadores |
| `GET /api/v1/precios/provincias?producto=gasoleo_a` | Precio medio, mínimo y máximo en cada provincia |
| `GET /api/v1/precios/evolucion?producto=gasoleo_a&provincia=29` | Evolución diaria con la media móvil de 7 días; por defecto, los últimos 30 días (`desde` y `hasta` para elegir otros) |
| `GET /api/v1/precios/variacion?producto=gasoleo_a` | Cuánto ha cambiado el precio medio de cada provincia desde el día cargado anterior, de la que más sube a la que más baja |
| `GET /api/v1/gasolineras/baratas?producto=gasoleo_a&provincia=29&limite=10` | Las gasolineras más baratas |
| `GET /api/v1/gasolineras/baratas-por-provincia?producto=gasoleo_a&por_provincia=3` | Las más baratas de cada provincia (de 1 a 10 por provincia) |
| `GET /api/v1/gasolineras/cerca?lat=36.72&lon=-4.42&km=5&producto=gasoleo_a` | Las gasolineras que venden ese carburante a menos de `km` kilómetros de un punto (de 1 a 50), de la más cercana a la más lejana. Sale de MongoDB |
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

## Consultas con funciones de ventana

Tres rutas de la API usan algo más que `JOIN` y `GROUP BY`. La de la variación por provincia
es esta (está en `src/carburantes/almacen/base.py`, con `{precios}` en lugar del nombre de la
tabla y los valores como parámetros):

```sql
WITH medias AS (
    SELECT fecha, id_provincia, AVG(precio) AS precio_medio
    FROM {precios}
    WHERE producto = :producto AND fecha BETWEEN :desde AND :fecha
    GROUP BY fecha, id_provincia
),
con_anterior AS (
    SELECT fecha, id_provincia, precio_medio,
           LAG(precio_medio) OVER (
               PARTITION BY id_provincia ORDER BY fecha
           ) AS precio_anterior
    FROM medias
),
provincias AS (
    SELECT DISTINCT id_provincia, provincia FROM {estaciones} WHERE fecha = :fecha
)
SELECT c.id_provincia, n.provincia, c.precio_medio, c.precio_anterior,
       c.precio_medio - c.precio_anterior AS precio_variacion
FROM con_anterior AS c
JOIN provincias AS n ON n.id_provincia = c.id_provincia
WHERE c.fecha = :fecha AND c.precio_anterior IS NOT NULL
ORDER BY precio_variacion DESC, c.id_provincia
```

`medias` calcula el precio medio de cada provincia y día de la última semana, y `con_anterior`
usa `LAG` para traer a cada fila el precio del día cargado anterior de la misma provincia
(por eso lleva `PARTITION BY`). `provincias` solo aporta el nombre de cada provincia. El
filtro del día pedido va en la consulta final porque el `WHERE` se aplica antes que las
ventanas: puesto en `medias`, `LAG` no vería ningún día anterior.

Se mira una semana atrás y no solo el día anterior porque un día que no pasa la calidad no
se carga, y así la comparación se hace con el último día que sí está.

Las otras dos siguen la misma idea. La evolución calcula la media móvil con
`AVG(precio_medio) OVER (ORDER BY fecha ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)` y empieza
a leer seis días antes del periodo pedido, para que el primer día también tenga su media. Las
más baratas de cada provincia numeran las gasolineras con `ROW_NUMBER()` dentro de cada
provincia y se quedan con los primeros puestos. Es `ROW_NUMBER` y no `RANK` para que un
empate no devuelva más gasolineras de las pedidas.

## Gasolineras cercanas con MongoDB

La ruta `/api/v1/gasolineras/cerca` devuelve las gasolineras que hay a menos de unos
kilómetros de un punto, de la más cercana a la más lejana y con el precio del carburante
pedido. No sale de BigQuery sino de MongoDB.

BigQuery está pensado para recorrer muchas filas de una vez, como hace la media de cada
provincia. Buscar las gasolineras a menos de 5 km de un punto es otra cosa: una consulta
pequeña y frecuente, que MongoDB resuelve con un índice geográfico (`2dsphere`) sin recorrer
todas las fichas.

Después de cargar el día, el paso `publicar` guarda en la colección `gasolineras` una ficha
por gasolinera (`src/carburantes/fichas.py`):

```json
{
  "_id": "12021",
  "rotulo": "PLENOIL",
  "direccion": "CALLE HERMANOS LUMIERE, 1",
  "municipio": "Málaga",
  "provincia": "Málaga",
  "id_provincia": "29",
  "ubicacion": {"type": "Point", "coordinates": [-4.474472, 36.700583]},
  "precios": {"gasoleo_a": 1.299, "gasolina_95_e5": 1.399},
  "fecha": "2026-12-10"
}
```

En las coordenadas va primero la longitud, como pide GeoJSON; al revés, Málaga caería en
Tanzania. Las gasolineras sin coordenadas válidas se guardan sin `ubicacion` y el índice no
las tiene en cuenta. En Postgres o en BigQuery, los precios están en otra tabla y hay que
unirlas. Aquí cada ficha lleva los suyos, así que una sola lectura trae todo lo que devuelve
la ruta.

La consulta es una agregación con `$geoNear`, que usa el índice y entrega las gasolineras ya
ordenadas por distancia, con la distancia calculada:

```python
coleccion.aggregate(
    [
        {
            "$geoNear": {
                "near": {"type": "Point", "coordinates": [lon, lat]},
                "distanceField": "distancia_m",
                "maxDistance": km * 1000,
                "spherical": True,
                "query": {f"precios.{producto}": {"$exists": True}},  # solo las que lo venden
            }
        },
        {"$limit": limite},
        {"$project": ...},  # solo los campos que devuelve la ruta
    ]
)
```

Repetir `publicar` no duplica nada. Cada ficha lleva como `_id` el identificador de la
gasolinera y sustituye a la que hubiera (`ReplaceOne` con `upsert`), que es la misma idea que
cargar cada día en su partición. Después se borran las fichas de otros días, que son las de
gasolineras que ya no aparecen en el listado. MongoDB guarda solo el último día, porque el
histórico ya está en el almacén; por eso, si se vuelve a procesar un día pasado, `publicar`
no toca nada cuando MongoDB ya tiene uno más reciente.

Sin `MONGODB_URI`, el paso `publicar` no hace nada y la ruta responde 404, igual que el relevo
está apagado sin `RELEVO_CUENTA`.

## En la nube, gratis

La versión publicada funciona sola, sin servidores propios y sin tarjeta de crédito. Se puede
probar con estas direcciones:

- https://precios-carburantes.vercel.app/api/v1/estado
- https://precios-carburantes.vercel.app/api/v1/precios/provincias?producto=gasoleo_a
- https://precios-carburantes.vercel.app/api/v1/gasolineras/baratas?producto=gasoleo_a&provincia=29&limite=5
- https://precios-carburantes.vercel.app/api/v1/gasolineras/cerca?lat=36.7213&lon=-4.4214&km=5&producto=gasoleo_a

```mermaid
flowchart LR
  GH["GitHub Actions<br/>(cada mañana)"] --> DAG["DAG de Airflow"]
  DAG -- "descarga por /ministerio" --> V["API en Vercel<br/>(Fráncfort)"]
  V --> M["API del Ministerio<br/>(solo acepta la UE)"]
  DAG --> B2[("Backblaze B2<br/>(API de S3)")]
  DAG --> BQ[("BigQuery<br/>(sandbox)")]
  DAG --> MG[("MongoDB Atlas<br/>(clúster gratuito)")]
  BQ --> V
  MG --> V
```

| Pieza | Servicio | Plan gratuito |
|---|---|---|
| Reloj del ETL | GitHub Actions | Sin coste en repositorios públicos |
| Lago de datos | Backblaze B2, con su API de S3 | 10 GB |
| Almacén | Sandbox de BigQuery | 10 GB y 1 TB de consultas al mes |
| Búsqueda por cercanía | MongoDB Atlas | Clúster gratuito de 512 MB |
| API | Vercel | Plan Hobby |

Así va una mañana cualquiera:

```mermaid
sequenceDiagram
  autonumber
  participant GH as GitHub Actions
  participant G as Google Cloud
  participant V as API en Vercel
  participant M as Ministerio
  GH->>G: token OIDC de esta ejecución
  G-->>GH: credenciales y token de identidad
  GH->>V: extraer pide /ministerio/... con el token
  V->>G: comprueba la firma del token
  V->>M: la misma petición, desde Fráncfort
  Note right of M: solo acepta<br/>conexiones de la UE
  M-->>V: el día entero (unos 12 MB de JSON)
  V-->>GH: el JSON comprimido (menos de 1 MB)
  Note over GH,G: el DAG sigue en la máquina de GitHub:<br/>guarda en B2, valida, carga en BigQuery<br/>y publica las fichas en MongoDB Atlas
```

GitHub Actions hace de reloj. Cada mañana, a las 7:17 en invierno y a las 8:17 en verano, el
workflow `etl-diario.yml` instala Airflow y ejecuta el DAG con `airflow dags test`, que corre
las cinco tareas en la propia máquina de GitHub y termina con error si alguna falla. Así no
hace falta un Airflow encendido todo el día: la máquina dura unos dos minutos y se apaga al
acabar. Antes de apagarse, `python -m carburantes.estado` apunta el último día cargado en
`estado/ultima_carga.json`, que es lo que enseña la insignia de arriba. Ese commit diario
sirve también para otra cosa: GitHub desactiva los workflows programados de los repositorios
públicos que pasan 60 días sin actividad.

Para entrar en Google Cloud, el ETL no guarda ninguna clave (pasos 1 y 2). En cada ejecución
GitHub firma un token que Google cambia por credenciales temporales de la cuenta de servicio
`etl-carburantes` (Workload Identity Federation), y solo pueden hacerlo los workflows de este
repositorio. Las claves del lago sí son secretos del repositorio, con permiso únicamente sobre
su bucket.

El sandbox de BigQuery no pide tarjeta, pero borra las tablas a los 60 días. Cada carga les
alarga la caducidad, así que lo único que desaparece son las particiones de hace más de 60
días. Y como el proyecto no usa DML, que el sandbox no permite, todo lo demás funciona igual
que en un proyecto de pago.

La API corre en Vercel como una función serverless en Fráncfort (`wsgi.py` y `vercel.json`).
Allí sí hay una clave de Google, la de la cuenta `api-carburantes`, que solo puede leer y
lanzar consultas, guardada como secreto en Vercel.

Queda el problema del Ministerio, que no responde fuera de la UE (pasos 3 a 7). Para eso la
API tiene una ruta más, `/ministerio/...`, que repite la petición desde Fráncfort y devuelve
la respuesta comprimida con gzip, porque Vercel no deja devolver más de 4,5 MB y el listado
de un día ocupa unos 12. Para no ser un proxy abierto, solo atiende al ETL. Cada petición
lleva un token de identidad firmado por Google para la cuenta `etl-carburantes`, que GitHub
consigue con la misma federación, y el relevo comprueba la firma antes de hacer nada
(`src/carburantes/relevo.py`).

MongoDB Atlas tiene dos usuarios de base de datos: `etl`, que lee y escribe solo en la base
`carburantes`, y `api`, que solo lee. Es el mismo reparto que las dos cuentas de servicio de
Google. Ni GitHub Actions ni Vercel salen a Internet con una dirección fija, así que Atlas
acepta conexiones desde cualquiera y la protección queda en las contraseñas, largas y
generadas por Atlas. El clúster gratuito se pausa si pasa 30 días sin conexiones, cosa que no
ocurre porque el ETL se conecta cada mañana.

B2 tiene su propia manía. Al subir un archivo, boto3 pregunta antes si puede enviarlo
(`Expect: 100-continue`), y B2 contesta con una cabecera de más que rompe la respuesta. El
lago se salta esa pregunta, cosa que a S3 de AWS le da igual (ver `lago.py`).

Por si quieres montarlo igual, esto es lo que hay configurado en cada sitio. El dataset y
las tablas de BigQuery no están en la lista porque los crea el ETL la primera vez.

| Dónde | Qué hay |
|---|---|
| GitHub | Variables del repositorio con el proyecto de Google, el proveedor y la cuenta de la federación, el bucket con su dirección y su región, y la dirección del relevo. Como secretos, las dos claves del lago y `MONGODB_URI`, con el usuario `etl`. Los nombres están en `etl-diario.yml` |
| Google Cloud | Un proyecto con BigQuery en modo sandbox, dos cuentas de servicio (`etl-carburantes`, que escribe, y `api-carburantes`, que solo lee) y la federación que deja a este repositorio usar la primera |
| Vercel | El proyecto enlazado al repositorio y cinco variables: `ALMACEN`, `BIGQUERY_PROYECTO`, `RELEVO_CUENTA`, `GOOGLE_CREDENTIALS_JSON` y `MONGODB_URI`, esta con el usuario `api` |
| Backblaze B2 | Un bucket y una clave de aplicación que solo sirve para ese bucket |
| MongoDB Atlas | Un clúster gratuito en Fráncfort, los usuarios `etl` y `api`, y acceso desde cualquier dirección. La base, la colección y el índice los crea el ETL |

## Ejecutar en local

Hace falta Docker Desktop (o Docker con Compose) con al menos 4 GB de memoria.

```bash
docker compose up -d --build     # o: make arrancar
```

- Airflow: http://localhost:8080 (en local se entra sin usuario ni contraseña).
- API: http://localhost:8000 (la portada, con consultas de ejemplo).
- Almacén (Postgres): `localhost:5433`, con base de datos, usuario y contraseña
  `carburantes`.
- MongoDB: `mongodb://localhost:27018/carburantes`, sin usuario (para mongosh o Compass).

Por dentro se levantan estos contenedores, y uno más, `airflow-init`, que prepara la base de
datos de Airflow y termina:

```mermaid
flowchart LR
  MIN["API del Ministerio"] --> SCH
  subgraph compose ["docker compose"]
    AS["airflow-apiserver<br/>web en :8080"]
    DP["airflow-dag-processor<br/>lee dags/"]
    SCH["airflow-scheduler<br/>ejecuta las tareas"]
    S3[("s3: simulador moto<br/>en :5001")]
    PG[("postgres en :5433<br/>bases airflow y carburantes")]
    MG[("mongo en :27018<br/>fichas de las gasolineras")]
    API["api: Flask con gunicorn<br/>en :8000"]
  end
  SCH --> S3
  SCH --> PG
  SCH --> MG
  AS --> PG
  DP --> PG
  SCH -. "estado de las tareas" .-> AS
  PG --> API
  MG --> API
```

Al arrancar, el DAG ya está activo y carga el día de ayer (necesita Internet). Con datos
reales cada día tarda menos de un minuto: el 10 de diciembre de 2026 dejó 11.559
gasolineras y 43.159 precios de 52 provincias (con Ceuta y Melilla), sin ningún precio
descartado. Para cargar días pasados con un backfill de Airflow, que los procesa de uno en
uno:

```bash
make cargar-dias DESDE=2026-11-01 HASTA=2026-11-30
```

Así queda el DAG en Airflow después de cargar los diez primeros días de diciembre:

![El DAG precios_carburantes en Airflow, con sus diez ejecuciones en verde](docs/airflow.png)

Para volver a procesar un día concreto, lanza el DAG desde Airflow con el parámetro `fecha`,
o desde la terminal:

```bash
docker compose exec airflow-scheduler airflow dags trigger precios_carburantes --conf '{"fecha": "2026-12-01"}'
```

Y para pararlo todo, `make parar`. Los datos de Postgres se conservan para la próxima vez.

## Usar AWS y BigQuery de verdad

Copia `.env.example` en `.env`, cambia las variables que se indican y vuelve a ejecutar
`docker compose up -d`.

Para S3, crea un bucket (por ejemplo en `eu-south-2`, la región de España) y un usuario de
IAM con la política de `infra/aws/politica-iam-s3.json`, que solo deja leer y escribir en
`bruto/` y `procesado/`. En `.env`, deja `S3_ENDPOINT_URL` vacía y pon el bucket y las
claves. Con otro servicio compatible, como Backblaze B2, pon además su dirección en
`S3_ENDPOINT_URL`.

Para BigQuery, crea una cuenta de servicio con los roles Editor de datos de BigQuery y
Usuario de trabajos de BigQuery, y guarda su clave en `credenciales/` (ver
`credenciales/LEEME.md`). Sirve el sandbox gratuito, que no pide tarjeta, porque el proyecto
no usa DML. Eso sí, en el sandbox las tablas y las particiones se borran solas a los 60 días.

Para MongoDB Atlas, crea un clúster gratuito y un usuario que pueda leer y escribir en la base
`carburantes`, y pon su dirección de conexión (`mongodb+srv://...`) en `MONGODB_URI`. La
colección y su índice geográfico los crea el paso `publicar` la primera vez.

Con credenciales de verdad, cambia también `AIRFLOW_JWT_SECRET` y no expongas Airflow fuera
de tu ordenador, porque en local entra cualquiera sin contraseña.

## Pruebas y CI

```bash
make instalar   # Airflow 3.4, el proyecto y las herramientas de pruebas
make pruebas    # pytest con cobertura
make estilo     # ruff
```

Las pruebas no salen a Internet ni tocan la nube. La API del Ministerio se simula con
`responses`, S3 con `moto`, y BigQuery y MongoDB con objetos de mentira (`MagicMock`); como
almacén se usa SQLite. Se prueban la limpieza de los datos, la calidad, las cargas repetidas,
las fichas de MongoDB, las consultas y cada ruta de la API, relevo incluido. El DAG también se
ejecuta entero, con `dag.test()`.

En cada `push`, GitHub Actions pasa `ruff` y las pruebas con Airflow 3.4, y exige que
cubran al menos el 90 % del código. Después levanta todo con Docker y una API del Ministerio
simulada, espera a que el DAG cargue un día y comprueba que la API lo devuelve, también en la
búsqueda por cercanía, que lee del MongoDB de docker compose.

```mermaid
flowchart LR
  P["push o pull request"] --> E["estilo: ruff"]
  P --> T["pruebas: pytest<br/>cobertura mínima del 90 %"]
  T --> D["Docker de principio a fin<br/>con la API del Ministerio simulada"]
```

## Cómo leer el código

Cada archivo empieza con un comentario que explica para qué sirve. Este es el mapa de quién
llama a quién:

```mermaid
flowchart LR
  DAG["el DAG de Airflow<br/>(carpeta dags/)"] --> PIPE["pipeline.py<br/>los cinco pasos"]
  PIPE --> EXT["extraccion.py<br/>descarga del Ministerio"]
  PIPE --> TRA["transformacion.py<br/>del JSON a las tablas"]
  PIPE --> CAL["calidad.py<br/>comprobaciones"]
  PIPE --> LAGO["lago.py<br/>S3"]
  PIPE --> ALM["almacen/<br/>BigQuery o Postgres"]
  PIPE --> FIC["fichas.py<br/>MongoDB"]
  EST["estado.py<br/>la insignia"] --> ALM
  WSGI["wsgi.py<br/>entrada en Vercel"] --> API["api.py<br/>la API en Flask"]
  API --> ALM
  API --> FIC
  API --> REL["relevo.py<br/>hacia el Ministerio"]
```

Para seguir un día de principio a fin, empieza por el DAG y sigue las flechas.
`pipeline.py` llama a `extraccion.py`, `transformacion.py` y `calidad.py`, en ese orden, y va
dejando los datos en el lago hasta que el almacén los publica; después, `fichas.py` deja en
MongoDB las fichas para la búsqueda por cercanía. De los dos lee `api.py`. Lo
demás (`relevo.py`, `wsgi.py` y `estado.py`) solo lo usa la versión publicada. En el dibujo
faltan `config.py`, que lo usan casi todos, y `productos.py`, el catálogo de carburantes.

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
  pipeline.py                    los cinco pasos del ETL
  almacen/                       BigQuery, Postgres y las consultas de la API
  fichas.py                      las fichas de las gasolineras en MongoDB
  api.py                         la API en Flask
  relevo.py                      relevo hacia el Ministerio, solo para el ETL
  estado.py                      la insignia del último día cargado
tests/                           pruebas (pytest) y una respuesta de ejemplo de la API
docker/                          Dockerfiles, inicio de Postgres y la prueba de la CI
docs/airflow.png                 la captura de Airflow de este README
infra/aws/politica-iam-s3.json   permisos mínimos de IAM para el bucket
docker-compose.yml               el entorno local completo
.github/workflows/               la CI y el ETL diario
estado/ultima_carga.json         último día cargado (lo escribe el ETL diario)
wsgi.py, vercel.json             la API publicada en Vercel
```

## Ideas para seguir

- Crear el bucket, el dataset y los permisos con Terraform.
- Cambiar GitHub Actions por Cloud Composer o Amazon MWAA, si hiciera falta un Airflow
  siempre encendido.
- Quitar la clave de Google que usa la API, porque Vercel también puede entrar en Google
  Cloud con tokens OIDC.
- Un cuadro de mando en Looker Studio sobre las tablas de BigQuery.
- Avisar por correo o por Slack cuando un día no pase la calidad.

Autor: Ángel Carlos Soler Encinas · Licencia [MIT](LICENSE)
