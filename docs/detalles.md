# Más detalle

Lo que no cabe en el [README](../README.md).

- [Un precio, de principio a fin](#un-precio-de-principio-a-fin)
- [Por qué está hecho así](#por-qué-está-hecho-así)
- [Las consultas SQL](#las-consultas-sql)
- [Las gasolineras cercanas](#las-gasolineras-cercanas)
- [En la nube, gratis](#en-la-nube-gratis)
- [Las manías de la API del Ministerio](#las-manías-de-la-api-del-ministerio)
- [Las tablas](#las-tablas)
- [Las rutas de la API](#las-rutas-de-la-api)
- [Usarlo en tu ordenador](#usarlo-en-tu-ordenador)
- [Las pruebas](#las-pruebas)

## Un precio, de principio a fin

El del gasóleo A en la gasolinera PLENOIL de la calle Hermanos Lumière, en Málaga, el 10 de diciembre
de 2026. Es uno de los datos con los que se hacen las pruebas.

1. **Extraer.** Llega dentro del listado del día como un texto con coma: `"Precio Gasoleo A": "1,299"`.
   Se guarda así, comprimido, en la carpeta `bruto/` de S3.
2. **Transformar.** Pasa a ser una fila de la tabla `precios`, con la fecha, la gasolinera (`12021`),
   el carburante (`gasoleo_a`) y el número 1,299. La tabla se guarda en Parquet, en `procesado/`. El
   gasóleo B de esa misma gasolinera se descarta, porque llega a 0,001 €/l por un error al teclearlo.
3. **Validar.** Se revisa el día entero: que es el que se pidió, que no faltan gasolineras, que no hay
   repetidos y que no se han descartado demasiados precios.
4. **Cargar.** El precio queda en BigQuery, en la partición del 10 de diciembre.
5. **Publicar.** Y en MongoDB, dentro de la ficha de la gasolinera.

Al final, la API devuelve esa gasolinera como la más barata de Málaga y la encuentra a 5,3 km del
centro.

De un paso al siguiente solo va un resumen con el día y cuántos precios se han descartado. Los datos
van siempre por S3, porque Airflow no está pensado para pasar tablas entre tareas.

## Por qué está hecho así

**Cada ejecución procesa un día, el que ya ha terminado.** La de las 7:00 del día 11 carga el 10. Como
sustituye ese día entero, se puede repetir las veces que haga falta.

**Se guarda la respuesta original.** Si un día cambia la limpieza, se vuelve a transformar desde S3 sin
pedir nada al Ministerio.

**Las tablas de BigQuery están partidas por día y agrupadas por provincia y carburante.** BigQuery cobra
por lo que lee cada consulta, y así la de un día solo lee ese trozo. Cada carga sustituye su partición.

**Las consultas son las mismas en BigQuery, en Postgres y en SQLite**, que es donde se hacen las
pruebas. Por eso las fechas, como «seis días antes», se calculan en Python: cada base de datos las
resta de una forma.

**El DAG de Airflow solo dice qué va después de qué.** Lo que hace cada paso está en el paquete
`carburantes`, que no depende de Airflow. Así se prueba sin él y la API puede usar el mismo código.

## Las consultas SQL

Están en [`almacen/base.py`](../src/carburantes/almacen/base.py), con un comentario que explica cada
bloque. Cuatro usan funciones de ventana, que calculan algo sobre un grupo de filas sin juntarlas en
una sola:

| Para saber | Función |
|---|---|
| Si una gasolinera es cara o barata para su provincia | `AVG(precio) OVER (PARTITION BY fecha, id_provincia)` |
| Cómo va el precio sin los saltos de cada día | `AVG(precio_medio) OVER (ORDER BY fecha ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)` |
| Cuánto ha subido una provincia desde el día anterior | `LAG(precio_medio) OVER (PARTITION BY id_provincia ORDER BY fecha)` |
| Las tres más baratas de cada provincia | `ROW_NUMBER() OVER (PARTITION BY id_provincia ORDER BY precio, ideess)` |

En todas, el filtro final va fuera del bloque que calcula la ventana. El `WHERE` se aplica antes que las
ventanas, y si se pusiera dentro, `LAG` no vería el día anterior.

La última usa `ROW_NUMBER` y no `RANK` porque, con un empate en el tercer puesto, `RANK` devolvería
cuatro gasolineras.

## Las gasolineras cercanas

En MongoDB hay una ficha por gasolinera, con los precios del último día dentro:

```json
{
  "_id": "12021",
  "rotulo": "PLENOIL",
  "direccion": "CALLE HERMANOS LUMIERE, 1",
  "municipio": "Málaga",
  "ubicacion": {"type": "Point", "coordinates": [-4.474472, 36.700583]},
  "precios": {"gasoleo_a": 1.299, "gasolina_95_e5": 1.399},
  "fecha": "2026-12-10"
}
```

La colección tiene un índice geográfico (`2dsphere`) y la búsqueda usa `$geoNear`, que da las
gasolineras ya ordenadas por distancia sin recorrerlas todas. En las coordenadas va primero la longitud:
al revés, Málaga caería en Tanzania.

Como cada ficha lleva sus precios, una sola lectura trae todo lo que enseña el mapa. El histórico no
está aquí, sino en BigQuery.

## En la nube, gratis

| Pieza | Servicio | Qué da gratis |
|---|---|---|
| Proceso diario | GitHub Actions | sin límite en repositorios públicos |
| Copias de los datos | Backblaze B2, que imita la API de S3 | 10 GB |
| Histórico | BigQuery, en modo sandbox | 10 GB y 1 TB de consultas al mes |
| Gasolineras cercanas | MongoDB Atlas | 512 MB |
| Mapa y API | Vercel | plan Hobby |

Ninguno pide tarjeta.

**Airflow no está siempre encendido.** Cada día, GitHub lo instala en una máquina suya, ejecuta el DAG con
`airflow dags test` y la apaga. Tarda unos dos minutos. GitHub no garantiza la hora: suele ir con retraso
y alguna vez se salta una ejecución. Por eso hay una segunda, que vuelve a cargar el mismo día sin
duplicar nada.

**Google no necesita una clave guardada en GitHub.** En cada ejecución, GitHub firma un token y Google lo
cambia por unas credenciales temporales. Solo funciona desde este repositorio.

**La descarga da un rodeo.** El Ministerio no contesta fuera de la Unión Europea, y las máquinas de
GitHub están en Estados Unidos. La API tiene una ruta, `/ministerio/...`, que repite la petición desde
Fráncfort:

```mermaid
flowchart LR
  G["GitHub<br/>(EE. UU.)"] -- "petición con un<br/>token de Google" --> V["Mi API en Vercel<br/>(Fráncfort)"] --> M["Ministerio"]
```

La API comprueba la firma del token antes de hacer nada y devuelve la respuesta comprimida, porque
Vercel no deja pasar más de 4,5 MB y el listado ocupa 12. El código está en
[`relevo.py`](../src/carburantes/relevo.py).

**En el sandbox de BigQuery las tablas caducan a los 60 días.** Cada carga les alarga la caducidad, así
que solo desaparecen los días de hace más de dos meses.

**Cada parte tiene solo los permisos que usa.** El proceso diario puede escribir en BigQuery y en MongoDB.
La API, que es la que está abierta a todo el mundo, solo puede leer.

## Las manías de la API del Ministerio

- Solo tiene datos hasta ayer. Si se le pide el día de hoy, contesta con un error 400.
- A veces dice que manda HTML cuando manda JSON. Si se deja a `requests` convertirlo en texto, `Dirección`
  acaba como `DirecciÃ³n`. Por eso el JSON se lee directamente de los bytes.
- Hay gasolineras en las coordenadas (0, 0) y precios mal tecleados. Las coordenadas fuera de España se
  dejan vacías y los precios imposibles se descartan y se cuentan.
- Está en dos direcciones. La otra, `sedeaplicaciones.minetur.gob.es`, daba error 503 en diciembre de
  2026.

## Las tablas

En `estaciones` hay una fila por gasolinera y día. En `precios`, una por gasolinera, carburante y día.

```mermaid
erDiagram
  estaciones ||--o{ precios : "fecha + ideess"
  estaciones {
    DATE fecha PK
    STRING ideess PK "identificador del Ministerio"
    STRING rotulo
    STRING direccion
    STRING municipio
    STRING provincia
    STRING id_provincia "29 es Málaga"
    FLOAT latitud
    FLOAT longitud
    STRING horario
  }
  precios {
    DATE fecha PK
    STRING ideess PK
    STRING producto PK "gasoleo_a, gasolina_95_e5..."
    STRING id_provincia "repetido, para filtrar sin JOIN"
    FLOAT precio "€ por litro o por kilo"
  }
```

El Ministerio manda 23 campos por gasolinera, uno por carburante, y casi todos vacíos. Aquí solo se
guardan los precios que existen. El 10 de diciembre de 2026 fueron 43.159, de 11.559 gasolineras.

## Las rutas de la API

Se pueden probar en [/docs](https://precios-carburantes.vercel.app/docs), una página que FastAPI crea
sola. Si no se dice la fecha, usan el último día cargado.

| Ruta | Qué devuelve |
|---|---|
| `/api/v1/estado` | Hasta qué día hay datos |
| `/api/v1/productos` | Los carburantes y sus identificadores |
| `/api/v1/precios/provincias?producto=gasoleo_a` | El precio medio, mínimo y máximo de cada provincia |
| `/api/v1/precios/evolucion?producto=gasoleo_a` | El precio medio día a día, con la media de 7 días |
| `/api/v1/precios/variacion?producto=gasoleo_a` | Cuánto ha cambiado cada provincia desde el día anterior |
| `/api/v1/gasolineras/baratas?producto=gasoleo_a&provincia=29` | Las más baratas |
| `/api/v1/gasolineras/baratas-por-provincia?producto=gasoleo_a` | Las tres más baratas de cada provincia |
| `/api/v1/gasolineras/cerca?lat=36.72&lon=-4.42&km=5&producto=gasoleo_a` | Las que están cerca de un punto |
| `/api/v1/gasolineras/12021` | Una gasolinera con todos sus precios |
| `/api/v1/gasolineras/12021/evolucion?producto=gasoleo_a` | Su precio día a día, junto a la media de su provincia |

FastAPI revisa los parámetros. Si falta uno o no vale, contesta 422 y dice cuál. Vercel guarda cada
respuesta una hora, porque los precios cambian una vez al día.

## Usarlo en tu ordenador

`docker compose up -d --build` levanta la web, la API, Postgres, MongoDB, Airflow y un simulador de S3.
Al terminar de cargar, el DAG queda así:

![El DAG en Airflow, con diez días cargados](airflow.png)

Para cargar días pasados, de uno en uno:

```bash
make cargar-dias DESDE=2026-11-01 HASTA=2026-11-30
```

**Con tus propias cuentas.** Copia `.env.example` como `.env`, rellena lo que quieras cambiar y repite
`docker compose up -d`. Los permisos que necesita S3 están en
[`politica-iam-s3.json`](../infra/aws/politica-iam-s3.json). Para BigQuery hace falta una cuenta de
servicio con los roles «Editor de datos» y «Usuario de trabajos», y su clave va en `credenciales/`. Las
tablas, la colección y el índice se crean solos la primera vez.

En local, Airflow no pide contraseña. No lo abras a Internet así.

## Las pruebas

No salen a Internet. El Ministerio, S3, BigQuery y MongoDB se imitan, y el DAG se ejecuta entero.

En cada cambio, GitHub comprueba el estilo y pasa las pruebas, que tienen que cubrir al menos el 90 % del
código. Después levanta todo con Docker y un Ministerio de mentira, espera a que el DAG cargue un día y
comprueba que la API lo devuelve y que el mapa se abre.
