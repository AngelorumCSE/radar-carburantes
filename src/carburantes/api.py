"""API REST en FastAPI para consultar los precios que carga el ETL.

La usa la web del mapa (carpeta web/) y la puede usar cualquiera. Todas las rutas, con sus
parámetros y un botón para probarlas, están en /docs, una página que FastAPI crea sola a
partir de este archivo.

Aquí no hay SQL. Cada ruta lee los parámetros, llama al almacén (almacen/base.py) o a MongoDB
(fichas.py) y devuelve el resultado en JSON.

FastAPI revisa los parámetros con los tipos de cada función. Si falta uno o no es válido,
responde 422 y explica cuál, sin que la función llegue a ejecutarse.
"""

from datetime import date, timedelta
from functools import cache
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Response
from pymongo.collection import Collection
from pymongo.errors import PyMongoError

from carburantes.almacen import Almacen, crear_almacen
from carburantes.config import Ajustes
from carburantes.fichas import abrir_coleccion, buscar_cerca
from carburantes.productos import POR_ID, PRODUCTOS
from carburantes.relevo import relevo
from carburantes.transformacion import LATITUD_ESPANA, LONGITUD_ESPANA

# --- Conexiones ------------------------------------------------------------------------------
# Depends le dice a FastAPI: «antes de entrar en la ruta, llama a esta función y pásame lo que
# devuelva». Así cada ruta recibe la conexión ya abierta, y las pruebas pueden cambiarla por una
# base de datos de ejemplo. Con @cache, la conexión se abre una vez y se reutiliza.


@cache
def abrir_almacen() -> Almacen:
    """El almacén con el histórico: BigQuery en la nube y Postgres en local."""
    return crear_almacen(Ajustes.desde_entorno())


@cache
def abrir_fichas() -> Collection | None:
    """Las fichas de MongoDB, para buscar cerca de un punto (None si no está configurado)."""
    uri = Ajustes.desde_entorno().mongodb_uri
    return abrir_coleccion(uri, espera_ms=5_000) if uri else None


ElAlmacen = Annotated[Almacen, Depends(abrir_almacen)]
LasFichas = Annotated[Collection | None, Depends(abrir_fichas)]


# --- Parámetros que comparten varias rutas ---------------------------------------------------


def elegir_fecha(almacen: ElAlmacen, fecha: date | None = None) -> date:
    """El día que se pide con ?fecha=2026-12-10 o, si no se pide ninguno, el último cargado."""
    fecha = fecha or almacen.ultima_fecha()
    if fecha is None:
        raise HTTPException(404, "Todavía no hay datos: ejecuta el DAG precios_carburantes")
    return fecha


def elegir_periodo(
    almacen: ElAlmacen, desde: date | None = None, hasta: date | None = None
) -> tuple[date, date]:
    """El periodo que se pide con ?desde= y ?hasta=. Por defecto, los últimos 30 días."""
    hasta = elegir_fecha(almacen, hasta)
    desde = desde or hasta - timedelta(days=29)
    if not 0 <= (hasta - desde).days <= 366:
        raise HTTPException(400, "«desde» va antes que «hasta», con un año de diferencia máxima")
    return desde, hasta


# Nombres cortos para los tipos que se repiten en las rutas
Fecha = Annotated[date, Depends(elegir_fecha)]
Periodo = Annotated[tuple[date, date], Depends(elegir_periodo)]
Carburante = Literal[*POR_ID]  # solo valen los identificadores del catálogo, como gasoleo_a
Provincia = Annotated[str | None, Query(pattern="^[0-9]{2}$")]  # dos cifras: 29 es Málaga


# --- Respuestas ------------------------------------------------------------------------------


def guardar_una_hora(respuesta: Response) -> None:
    """Los precios cambian una vez al día, así que Vercel guarda cada respuesta una hora
    (3.600 segundos) y no vuelve a preguntar a la base de datos. Pasada la hora, y durante un
    día (86.400), sigue dando la guardada al momento mientras pide la nueva."""
    respuesta.headers["Cache-Control"] = "public, s-maxage=3600, stale-while-revalidate=86400"


def redondear(filas: list[dict]) -> list[dict]:
    """Deja con tres decimales, como los publica el Ministerio, los campos que empiezan por
    «precio».

    Antes redondea a nueve. Cada base de datos suma a su manera, y la misma media puede salir
    1,43150000000002 en Postgres y 1,43149999999998 en SQLite: con tres decimales serían 1,432
    y 1,431. Con los dos redondeos sale lo mismo en todas."""
    for fila in filas:
        for campo, valor in fila.items():
            if campo.startswith("precio") and valor is not None:
                fila[campo] = round(round(valor, 9), 3)
    return filas


# --- Rutas -----------------------------------------------------------------------------------

rutas = APIRouter(prefix="/api/v1", dependencies=[Depends(guardar_una_hora)])


@rutas.get("/estado")
def estado(almacen: ElAlmacen) -> dict:
    """Qué almacén se está usando y hasta qué día hay datos."""
    return {"almacen": almacen.nombre, "ultima_fecha": almacen.ultima_fecha()}


@rutas.get("/productos")
def productos() -> dict:
    """Los carburantes, con el identificador que usan las demás rutas."""
    return {"productos": [{"id": p.id, "nombre": p.nombre, "unidad": p.unidad} for p in PRODUCTOS]}


@rutas.get("/precios/provincias")
def precio_por_provincia(almacen: ElAlmacen, fecha: Fecha, producto: Carburante) -> dict:
    """Precio medio, mínimo y máximo de un carburante en cada provincia."""
    filas = almacen.precio_por_provincia(fecha, producto)
    return {"fecha": fecha, "producto": producto, "provincias": redondear(filas)}


@rutas.get("/precios/evolucion")
def evolucion(
    almacen: ElAlmacen, periodo: Periodo, producto: Carburante, provincia: Provincia = None
) -> dict:
    """El precio medio de un carburante día a día, con su media de los últimos 7 días, en toda
    España o en una provincia."""
    desde, hasta = periodo
    return {
        "producto": producto,
        "provincia": provincia,
        "desde": desde,
        "hasta": hasta,
        "dias": redondear(almacen.evolucion(producto, desde, hasta, provincia)),
    }


@rutas.get("/precios/variacion")
def variacion_por_provincia(almacen: ElAlmacen, fecha: Fecha, producto: Carburante) -> dict:
    """Cuánto ha cambiado el precio medio de cada provincia desde el día cargado anterior."""
    filas = almacen.variacion_por_provincia(fecha, producto)
    return {"fecha": fecha, "producto": producto, "provincias": redondear(filas)}


@rutas.get("/gasolineras/baratas")
def mas_baratas(
    almacen: ElAlmacen,
    fecha: Fecha,
    producto: Carburante,
    provincia: Provincia = None,
    limite: Annotated[int, Query(ge=1, le=100)] = 10,
) -> dict:
    """Las gasolineras más baratas de toda España o de una provincia."""
    filas = almacen.mas_baratas(fecha, producto, provincia, limite)
    return {
        "fecha": fecha,
        "producto": producto,
        "provincia": provincia,
        "gasolineras": redondear(filas),
    }


@rutas.get("/gasolineras/baratas-por-provincia")
def baratas_por_provincia(
    almacen: ElAlmacen,
    fecha: Fecha,
    producto: Carburante,
    por_provincia: Annotated[int, Query(ge=1, le=10)] = 3,
) -> dict:
    """Las gasolineras más baratas de cada provincia."""
    filas = almacen.baratas_por_provincia(fecha, producto, por_provincia)
    return {
        "fecha": fecha,
        "producto": producto,
        "por_provincia": por_provincia,
        "gasolineras": redondear(filas),
    }


@rutas.get("/gasolineras/cerca")
def cerca(
    fichas: LasFichas,
    producto: Carburante,
    lat: Annotated[float, Query(ge=LATITUD_ESPANA[0], le=LATITUD_ESPANA[1])],
    lon: Annotated[float, Query(ge=LONGITUD_ESPANA[0], le=LONGITUD_ESPANA[1])],
    km: Annotated[float, Query(ge=1, le=50)] = 5,
    limite: Annotated[int, Query(ge=1, le=1000)] = 10,
) -> dict:
    """Las gasolineras a menos de «km» de un punto, de la más cercana a la más lejana. Sale de
    MongoDB y no del almacén, porque tiene un índice para buscar por distancia."""
    if fichas is None:
        raise HTTPException(404, "Esta búsqueda necesita MongoDB, y aquí no está configurado")
    try:
        fecha, gasolineras = buscar_cerca(fichas, lat, lon, km, producto, limite)
    except PyMongoError as error:
        raise HTTPException(503, "MongoDB no responde. Prueba dentro de un rato") from error
    return {
        "fecha": fecha,
        "producto": producto,
        "lat": lat,
        "lon": lon,
        "km": km,
        "gasolineras": redondear(gasolineras),
    }


# Esta va después de «baratas» y «cerca» porque FastAPI usa la primera ruta que encaja, y en
# {ideess} encaja cualquier texto
@rutas.get("/gasolineras/{ideess}")
def gasolinera(almacen: ElAlmacen, fecha: Fecha, ideess: str) -> dict:
    """Los datos de una gasolinera con todos sus precios de un día."""
    datos = almacen.gasolinera(ideess, fecha)
    if datos is None:
        raise HTTPException(404, f"No hay datos de la gasolinera {ideess} el {fecha}")
    datos["precios"] = redondear(datos["precios"])
    return datos


@rutas.get("/gasolineras/{ideess}/evolucion")
def evolucion_de_una_gasolinera(
    almacen: ElAlmacen, periodo: Periodo, ideess: str, producto: Carburante
) -> dict:
    """El precio de una gasolinera día a día, junto a la media de su provincia ese mismo día."""
    desde, hasta = periodo
    return {
        "ideess": ideess,
        "producto": producto,
        "desde": desde,
        "hasta": hasta,
        "dias": redondear(almacen.evolucion_gasolinera(ideess, producto, desde, hasta)),
    }


# --- La aplicación ---------------------------------------------------------------------------

app = FastAPI(
    title="Radar de carburantes",
    description="Los precios de todas las gasolineras de España, día a día.",
    version="2.0.0",
)
app.include_router(rutas)
app.include_router(relevo)


@app.get("/health", include_in_schema=False)
def salud() -> dict:
    """Para saber si el servicio está en pie (lo usan Docker y la CI)."""
    return {"estado": "ok"}
