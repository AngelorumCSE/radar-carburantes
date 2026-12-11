"""API REST en Flask para consultar los precios que carga el ETL.

    GET /                             portada con enlaces de ejemplo (la única en HTML)
    GET /health                       comprueba que el servicio está en marcha
    GET /api/v1/estado                almacén en uso y último día cargado
    GET /api/v1/productos             carburantes y sus identificadores
    GET /api/v1/precios/provincias    precio de un carburante en cada provincia
    GET /api/v1/precios/evolucion     evolución diaria del precio, con la media de 7 días
    GET /api/v1/precios/variacion     cuánto ha cambiado en cada provincia desde el día
                                      anterior
    GET /api/v1/gasolineras/baratas   las gasolineras más baratas
    GET /api/v1/gasolineras/baratas-por-provincia
                                      las más baratas de cada provincia
    GET /api/v1/gasolineras/cerca     las que están cerca de un punto, ordenadas por
                                      distancia (sale de MongoDB, ver fichas.py)
    GET /api/v1/gasolineras/<id>      ficha de una gasolinera con todos sus precios
    GET /ministerio/...               relevo hacia la API del Ministerio, solo para el ETL
                                      (ver relevo.py)

Si no se indica la fecha (?fecha=AAAA-MM-DD), se usa el último día cargado. Salvo la portada,
todas las respuestas son JSON, también los errores. En Docker se sirve con gunicorn:
    gunicorn "carburantes.api:create_app()"
"""

import re
from datetime import date, timedelta

from flask import Blueprint, Flask, abort, current_app, request
from pymongo.collection import Collection
from pymongo.errors import PyMongoError
from werkzeug.exceptions import HTTPException

from carburantes.almacen import Almacen, crear_almacen
from carburantes.config import Ajustes
from carburantes.fichas import abrir_coleccion
from carburantes.productos import POR_ID, PRODUCTOS
from carburantes.relevo import relevo
from carburantes.transformacion import LATITUD_ESPANA, LONGITUD_ESPANA

# Todas las rutas de datos empiezan por /api/v1
rutas = Blueprint("api", __name__, url_prefix="/api/v1")

# Flask escribe en inglés los errores que genera él solo, como el de una ruta que no existe.
# Aquí están en español, igual que los mensajes que escribe la propia API.
ERRORES_DE_FLASK = {
    404: "Esa dirección no existe. En la portada (/) hay consultas de ejemplo",
    405: "Esta API solo admite peticiones GET",
    500: "Ha fallado algo en el servidor",
}

# La portada. Quien abre la dirección de la API en el navegador no sabe qué rutas hay, así
# que se encuentra una página con unas cuantas consultas de ejemplo para pinchar.
PORTADA = """<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Precios de carburantes de España</title>
</head>
<body style="font-family: system-ui, sans-serif; max-width: 42rem; margin: 2rem auto;
             padding: 0 1rem; line-height: 1.5">
<h1>Precios de carburantes de España</h1>
<p>Cada mañana, un ETL en Airflow descarga de la API del Ministerio los precios del día
anterior en todas las gasolineras de España. Esta API en Flask los sirve en JSON. Algunas
consultas para probar:</p>
<ul>
<li><a href="/api/v1/estado">El último día cargado</a></li>
<li><a href="/api/v1/productos">Los carburantes y sus identificadores</a></li>
<li><a href="/api/v1/precios/provincias?producto=gasoleo_a">
    El precio del gasóleo A en cada provincia</a></li>
<li><a href="/api/v1/precios/evolucion?producto=gasoleo_a&amp;provincia=29">
    La evolución del gasóleo A en Málaga</a></li>
<li><a href="/api/v1/precios/variacion?producto=gasoleo_a">
    Cuánto ha cambiado el gasóleo A en cada provincia desde el día anterior</a></li>
<li><a href="/api/v1/gasolineras/baratas-por-provincia?producto=gasoleo_a&amp;por_provincia=3">
    Las tres gasolineras con el gasóleo A más barato de cada provincia</a></li>
<li><a href="/api/v1/gasolineras/baratas?producto=gasolina_95_e5&amp;provincia=28&amp;limite=5">
    Las cinco gasolineras de Madrid con la gasolina 95 más barata</a></li>
<li><a href="/api/v1/gasolineras/cerca?lat=36.7213&amp;lon=-4.4214&amp;km=5&amp;producto=gasoleo_a">
    Las gasolineras a menos de 5 km del centro de Málaga, con el precio del gasóleo A</a></li>
</ul>
<p>El código y la explicación están en
<a href="https://github.com/AngelorumCSE/precios-carburantes-pipeline">GitHub</a>.</p>
</body>
</html>
"""


def create_app(
    almacen: Almacen | None = None,
    ajustes: Ajustes | None = None,
    fichas: Collection | None = None,
) -> Flask:
    """Crea la aplicación. Las pruebas le pasan un almacén con datos de ejemplo y, si hace
    falta, una colección de MongoDB simulada."""
    ajustes = ajustes or Ajustes.desde_entorno()
    app = Flask(__name__)
    app.json.ensure_ascii = False  # las tildes tal cual, sin convertirlas en códigos
    app.json.sort_keys = False  # los campos, en el orden en que se escriben
    app.json.default = a_json  # las fechas, como "2026-12-10"
    app.extensions["almacen"] = almacen or crear_almacen(ajustes)
    # Las fichas de MongoDB, para buscar gasolineras cerca de un punto. El cliente se crea
    # una vez y se reutiliza en todas las peticiones; sin MONGODB_URI no hay colección
    if fichas is None and ajustes.mongodb_uri:
        fichas = abrir_coleccion(ajustes.mongodb_uri, espera_ms=5_000)
    app.extensions["fichas"] = fichas
    app.config["RELEVO_CUENTA"] = ajustes.relevo_cuenta
    app.register_blueprint(rutas)
    app.register_blueprint(relevo)

    @app.get("/")
    def portada():
        return PORTADA  # Flask envía un texto como HTML

    @app.get("/health")
    def salud():
        """Para saber si el servicio está en pie (lo usan Docker y la CI)."""
        return {"estado": "ok"}

    @app.errorhandler(HTTPException)
    def error_en_json(error):
        """Los errores (400, 404...) también en JSON: {"error": "qué ha pasado"}."""
        mensaje = error.description
        # Si el mensaje es el que trae Flask de fábrica, se cambia por el de aquí. Los que
        # escribe la API con abort(404, "...") son distintos y se quedan como están.
        if mensaje == type(error).description:
            mensaje = ERRORES_DE_FLASK.get(error.code, mensaje)
        return {"error": mensaje}, error.code

    return app


def a_json(valor):
    """Escribe en JSON los valores que Flask no sabe convertir como queremos (las fechas)."""
    if isinstance(valor, date):
        return valor.isoformat()
    raise TypeError(f"No se puede convertir a JSON: {valor!r}")


# --- Lectura de los parámetros de la petición ----------------------------------------------


def almacen() -> Almacen:
    """El almacén que create_app guardó en la aplicación."""
    return current_app.extensions["almacen"]


def ultima_fecha() -> date:
    """El último día cargado. Si todavía no hay ninguno, responde 404."""
    fecha = almacen().ultima_fecha()
    if fecha is None:
        abort(404, "Todavía no hay datos: ejecuta el DAG precios_carburantes en Airflow")
    return fecha


def parametro_fecha(nombre: str, por_defecto: date) -> date:
    """Una fecha de la petición (AAAA-MM-DD) o, si no viene, el valor por defecto."""
    texto = request.args.get(nombre)
    if not texto:
        return por_defecto
    try:
        return date.fromisoformat(texto)
    except ValueError:
        abort(400, f"«{nombre}» tiene que ser una fecha con el formato AAAA-MM-DD")


def parametro_producto() -> str:
    """El carburante pedido (?producto=gasoleo_a). Es obligatorio."""
    producto = request.args.get("producto")
    if producto not in POR_ID:
        abort(400, "Indica un carburante, por ejemplo ?producto=gasoleo_a (ver /api/v1/productos)")
    return producto


def parametro_numero(nombre: str, por_defecto: float | None = None) -> float:
    """Un número de la petición, como ?km=5 o ?lat=36.72. Sin valor por defecto, es
    obligatorio."""
    texto = request.args.get(nombre)
    if not texto and por_defecto is not None:
        return por_defecto
    try:
        return float(texto)
    except (TypeError, ValueError):
        abort(400, f"«{nombre}» tiene que ser un número, con punto decimal (36.72)")


def parametro_limite() -> int:
    """Cuántas gasolineras devolver (?limite=10): entre 1 y 100, y 10 si no se indica."""
    limite = request.args.get("limite", "10")
    if not limite.isdigit() or not 1 <= int(limite) <= 100:
        abort(400, "«limite» tiene que ser un número entre 1 y 100")
    return int(limite)


def parametro_provincia() -> str | None:
    """El código de provincia (?provincia=29 es Málaga). Es opcional."""
    provincia = request.args.get("provincia")
    if provincia and not re.fullmatch(r"\d{2}", provincia):
        abort(400, "«provincia» es un código de dos cifras, como 29 (Málaga)")
    return provincia


def redondear(filas: list[dict]) -> list[dict]:
    """Precios con tres decimales, como los publica el Ministerio.

    Antes se redondea a nueve decimales. Cada base de datos suma a su manera, y la misma
    media puede salir 1,43150000000002 en Postgres y 1,43149999999998 en SQLite. Con tres
    decimales serían 1,432 y 1,431; así salen igual en las tres bases de datos."""
    return [
        {
            k: round(round(v, 9), 3) if k.startswith("precio") and v is not None else v
            for k, v in f.items()
        }
        for f in filas
    ]


# --- Rutas -----------------------------------------------------------------------------------


@rutas.get("/estado")
def estado():
    """Qué almacén se está usando y hasta qué día hay datos."""
    return {"almacen": almacen().nombre, "ultima_fecha": almacen().ultima_fecha()}


@rutas.get("/productos")
def productos():
    """El catálogo de carburantes (no consulta el almacén)."""
    return {"productos": [{"id": p.id, "nombre": p.nombre, "unidad": p.unidad} for p in PRODUCTOS]}


@rutas.get("/precios/provincias")
def precio_por_provincia():
    """Precio medio, mínimo y máximo de un carburante en cada provincia un día."""
    producto = parametro_producto()
    fecha = parametro_fecha("fecha", por_defecto=ultima_fecha())
    filas = almacen().precio_por_provincia(fecha, producto)
    return {"fecha": fecha, "producto": producto, "provincias": redondear(filas)}


@rutas.get("/precios/evolucion")
def evolucion():
    """El precio de un carburante día a día, con la media móvil de 7 días. Si no se pide
    otro periodo, los últimos 30 días."""
    producto = parametro_producto()
    provincia = parametro_provincia()
    hasta = parametro_fecha("hasta", por_defecto=ultima_fecha())
    desde = parametro_fecha("desde", por_defecto=hasta - timedelta(days=29))  # 30 días
    if desde > hasta or (hasta - desde).days > 366:
        abort(400, "El periodo va de «desde» a «hasta» y puede durar como mucho un año")
    filas = almacen().evolucion(producto, desde, hasta, provincia)
    return {
        "producto": producto,
        "provincia": provincia,
        "desde": desde,
        "hasta": hasta,
        "dias": redondear(filas),
    }


@rutas.get("/gasolineras/baratas")
def mas_baratas():
    """Las gasolineras con el carburante más barato, en toda España o en una provincia."""
    producto = parametro_producto()
    provincia = parametro_provincia()
    fecha = parametro_fecha("fecha", por_defecto=ultima_fecha())
    filas = almacen().mas_baratas(fecha, producto, provincia, parametro_limite())
    return {
        "fecha": fecha,
        "producto": producto,
        "provincia": provincia,
        "gasolineras": redondear(filas),
    }


@rutas.get("/precios/variacion")
def variacion_por_provincia():
    """Cuánto ha cambiado el precio medio de cada provincia desde el día cargado anterior."""
    producto = parametro_producto()
    fecha = parametro_fecha("fecha", por_defecto=ultima_fecha())
    filas = almacen().variacion_por_provincia(fecha, producto)
    return {"fecha": fecha, "producto": producto, "provincias": redondear(filas)}


# Flask da prioridad a las rutas fijas, así que esta no choca con /gasolineras/<ideess>
@rutas.get("/gasolineras/baratas-por-provincia")
def baratas_por_provincia():
    """Las gasolineras con el carburante más barato de cada provincia."""
    producto = parametro_producto()
    fecha = parametro_fecha("fecha", por_defecto=ultima_fecha())
    por_provincia = request.args.get("por_provincia", "3")
    if not por_provincia.isdigit() or not 1 <= int(por_provincia) <= 10:
        abort(400, "«por_provincia» tiene que ser un número entre 1 y 10")
    filas = almacen().baratas_por_provincia(fecha, producto, int(por_provincia))
    return {
        "fecha": fecha,
        "producto": producto,
        "por_provincia": int(por_provincia),
        "gasolineras": redondear(filas),
    }


@rutas.get("/gasolineras/cerca")
def cerca():
    """Las gasolineras a menos de «km» de un punto que venden un carburante, de la más
    cercana a la más lejana y con su precio. Sale de MongoDB y no del almacén: es una
    búsqueda geográfica, y MongoDB tiene un índice para eso (ver fichas.py)."""
    coleccion = current_app.extensions["fichas"]
    if coleccion is None:
        abort(404, "La búsqueda por cercanía necesita MongoDB, y esta API no lo tiene configurado")
    producto = parametro_producto()
    lat, lon = parametro_numero("lat"), parametro_numero("lon")
    en_espana = (
        LATITUD_ESPANA[0] <= lat <= LATITUD_ESPANA[1]
        and LONGITUD_ESPANA[0] <= lon <= LONGITUD_ESPANA[1]
    )
    if not en_espana:
        abort(400, "El punto tiene que estar en España, como lat=36.72&lon=-4.42 (Málaga)")
    km = parametro_numero("km", por_defecto=5)
    if not 1 <= km <= 50:
        abort(400, "«km» tiene que estar entre 1 y 50")
    consulta = [
        {
            "$geoNear": {
                "near": {"type": "Point", "coordinates": [lon, lat]},  # primero la longitud
                "distanceField": "distancia_m",  # la distancia en metros, ya calculada
                "maxDistance": km * 1000,
                "spherical": True,
                "query": {f"precios.{producto}": {"$exists": True}},  # las que lo venden
            }
        },
        {"$limit": parametro_limite()},  # $geoNear ya las devuelve de cerca a lejos
        {
            # Solo lo que se devuelve, para no traer de MongoDB todos los precios
            "$project": {
                "rotulo": 1,
                "direccion": 1,
                "municipio": 1,
                "fecha": 1,
                "distancia_m": 1,
                f"precios.{producto}": 1,
            }
        },
    ]
    try:
        encontradas = list(coleccion.aggregate(consulta))
    except PyMongoError:
        abort(503, "Ahora mismo no se puede consultar MongoDB. Prueba dentro de un rato")
    gasolineras = [
        {
            "ideess": g["_id"],
            "rotulo": g.get("rotulo"),
            "direccion": g.get("direccion"),
            "municipio": g.get("municipio"),
            "distancia_km": round(g["distancia_m"] / 1000, 2),
            "precio": g["precios"][producto],
        }
        for g in encontradas
    ]
    return {
        "fecha": encontradas[0]["fecha"] if encontradas else None,  # el día de las fichas
        "producto": producto,
        "lat": lat,
        "lon": lon,
        "km": km,
        "gasolineras": redondear(gasolineras),
    }


@rutas.get("/gasolineras/<ideess>")
def gasolinera(ideess: str):
    """La ficha de una gasolinera con todos sus precios de un día."""
    fecha = parametro_fecha("fecha", por_defecto=ultima_fecha())
    datos = almacen().gasolinera(ideess, fecha)
    if datos is None:
        abort(404, f"No hay datos de la gasolinera {ideess} el {fecha}")
    datos["precios"] = redondear(datos["precios"])
    return datos
