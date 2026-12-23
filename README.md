# Radar de carburantes

[![CI](https://github.com/AngelorumCSE/radar-carburantes/actions/workflows/ci.yml/badge.svg)](https://github.com/AngelorumCSE/radar-carburantes/actions/workflows/ci.yml)
[![Último día cargado](https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2FAngelorumCSE%2Fradar-carburantes%2Fmain%2Festado%2Fultima_carga.json)](https://precios-carburantes.vercel.app/api/v1/estado)
![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![Apache Airflow](https://img.shields.io/badge/Apache_Airflow-017CEE?logo=apacheairflow&logoColor=white)
![BigQuery](https://img.shields.io/badge/BigQuery-669DF6?logo=googlebigquery&logoColor=white)
![MongoDB](https://img.shields.io/badge/MongoDB-47A248?logo=mongodb&logoColor=white)
![Amazon S3](https://img.shields.io/badge/S3-569A31?logo=amazons3&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-20232A?logo=react&logoColor=61DAFB)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)

Un mapa con las gasolineras más baratas cerca de ti y el precio de cada una día a día, para saber
si es cara o barata y si está subiendo o bajando.

<a href="https://precios-carburantes.vercel.app"><img src="docs/boton.svg" alt="Abrir el mapa"></a>

<a href="https://precios-carburantes.vercel.app"><img src="docs/web.png" alt="El mapa, con el histórico de una gasolinera de Madrid"></a>

Los precios son los oficiales. Cada mañana, un proceso recoge los de todas las gasolineras de
España (unas 11.500), comprueba que están bien y los guarda junto a los de los días anteriores.
Funciona solo y no cuesta nada.

## Cómo funciona

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/esquema-oscuro.png">
  <img src="docs/esquema-claro.png" alt="Airflow recoge cada mañana los precios del Ministerio, los limpia y los guarda en S3, BigQuery y MongoDB. De ahí los leen la API en FastAPI y el mapa en React.">
</picture>

El proceso de cada mañana tiene cinco pasos:

1. **Extraer.** Descarga del Ministerio el listado del día anterior, 12 MB de JSON, y guarda una
   copia tal cual en S3.
2. **Transformar.** Lo limpia con pandas. Los precios llegan como textos con coma («1,299») y la
   mayoría de los campos, vacíos.
3. **Validar.** Comprueba que no faltan gasolineras y que los precios tienen sentido. Si algo no
   cuadra, ese día no se publica y la web sigue con el anterior.
4. **Cargar.** Guarda el día en BigQuery, donde está el histórico.
5. **Publicar.** Deja en MongoDB una ficha por gasolinera, con sus coordenadas y sus precios.

Airflow los ejecuta en orden y, si uno falla, lo repite. Después, una API en FastAPI lee los datos
y se los da al mapa. La API también se puede [probar aparte](https://precios-carburantes.vercel.app/docs).

## Decisiones

**Repetir un día no estropea nada.** Cada carga sustituye ese día entero en S3, en BigQuery y en
MongoDB. Se puede lanzar dos veces, o volver a cargar un mes pasado, sin duplicar precios.

**Dos bases de datos, cada una para lo suyo.** BigQuery está hecho para recorrer muchas filas de
una vez, como la media de una provincia durante un mes. MongoDB tiene un índice geográfico y
contesta enseguida qué gasolineras hay a menos de 5 km de un punto.

**El Ministerio solo acepta conexiones desde la Unión Europea.** El proceso corre en los servidores
de GitHub, que están en Estados Unidos, así que descarga a través de mi propia API, publicada en
Fráncfort. Para que nadie más use ese atajo, cada petición lleva un token firmado por Google.

**La gráfica compara cada gasolinera con su provincia.** Hace falta la media de la provincia en cada
día sin perder las filas de las gasolineras, y eso lo resuelve una función de ventana de SQL:

```sql
WITH con_media AS (
    SELECT fecha, ideess, precio,
           AVG(precio) OVER (PARTITION BY fecha, id_provincia) AS precio_provincia
    FROM precios
    WHERE producto = 'gasolina_95_e5' AND fecha BETWEEN '2026-12-01' AND '2026-12-22'
)
SELECT fecha, precio, precio_provincia
FROM con_media
WHERE ideess = '12145'   -- la gasolinera de la captura
ORDER BY fecha
```

La gasolinera se elige al final. Si se filtrara dentro del primer bloque, la media sería la de una
sola gasolinera.

## Probarlo en tu ordenador

Hace falta Docker con 4 GB de memoria. No hay que crear cuentas ni poner claves: en local, Postgres
hace de BigQuery y un simulador hace de S3.

```bash
git clone https://github.com/AngelorumCSE/radar-carburantes.git
cd radar-carburantes
docker compose up -d --build
```

El mapa sale en http://localhost:8000 y Airflow, en http://localhost:8080. Al arrancar carga el día
de ayer, así que los primeros precios tardan un poco. Para pararlo, `docker compose down`.

Las pruebas no salen a Internet ni tocan la nube:

```bash
make instalar      # Airflow, el proyecto y las herramientas de pruebas
make pruebas
```

En cada cambio, GitHub las pasa todas y además levanta el proyecto entero con Docker, para comprobar
que un día llega desde la descarga hasta la API.

## Dónde está cada cosa

| Archivo | Qué hay |
|---|---|
| [`dags/precios_carburantes.py`](dags/precios_carburantes.py) | El proceso diario: qué pasos tiene y en qué orden. Un buen sitio para empezar a leer |
| [`src/carburantes/pipeline.py`](src/carburantes/pipeline.py) | Lo que hace cada paso |
| [`src/carburantes/transformacion.py`](src/carburantes/transformacion.py) | La limpieza de los datos |
| [`src/carburantes/almacen/base.py`](src/carburantes/almacen/base.py) | Las consultas SQL |
| [`src/carburantes/fichas.py`](src/carburantes/fichas.py) | La búsqueda de las gasolineras cercanas |
| [`src/carburantes/api.py`](src/carburantes/api.py) | La API |
| [`web/`](web/) | El mapa |
| [`tests/`](tests/) | Las pruebas |
| [`.github/workflows/`](.github/workflows/) | Lo que hace GitHub: las pruebas en cada cambio y el proceso de cada mañana |

En [docs/detalles.md](docs/detalles.md) están el resto de consultas SQL, las rutas de la API, cómo
funciona en la nube sin pagar y las manías de la API del Ministerio.

## In English

A map of the cheapest petrol stations in Spain, with the daily price history of each one. Every
morning an Apache Airflow DAG downloads the official prices of some 11,500 stations, keeps the raw
files in an S3 data lake, checks them and loads them into BigQuery (history) and MongoDB (nearby
search). A FastAPI service feeds the React map. It runs unattended on free tiers.

---

Los datos son del Geoportal de Gasolineras, del Ministerio para la Transición Ecológica. Este
proyecto sustituye a [gasolineras-cercanas](https://github.com/AngelorumCSE/gasolineras-cercanas),
que solo enseñaba los precios del momento. Licencia [MIT](LICENSE).
