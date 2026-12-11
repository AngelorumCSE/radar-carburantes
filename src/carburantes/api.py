"""API REST en Flask para consultar los precios que carga el ETL.

    GET /health                       comprueba que el servicio está en marcha
    GET /api/v1/estado                almacén en uso y último día cargado
    GET /api/v1/productos             carburantes y sus identificadores
    GET /api/v1/precios/provincias    precio de un carburante en cada provincia
    GET /api/v1/precios/evolucion     evolución diaria del precio de un carburante
    GET /api/v1/gasolineras/baratas   las gasolineras más baratas
    GET /api/v1/gasolineras/<id>      ficha de una gasolinera con todos sus precios
    GET /ministerio/...               relevo hacia la API del Ministerio, solo para el ETL
                                      (ver relevo.py)

Si no se indica la fecha (?fecha=AAAA-MM-DD), se usa el último día cargado. Todas las
respuestas, también los errores, son JSON. En Docker se sirve con gunicorn:
    gunicorn "carburantes.api:create_app()"
"""

import re
from datetime import date, timedelta

from flask import Blueprint, Flask, abort, current_app, request
from werkzeug.exceptions import HTTPException

from carburantes.almacen import Almacen, crear_almacen
from carburantes.config import Ajustes
from carburantes.productos import POR_ID, PRODUCTOS
from carburantes.relevo import relevo

# Todas las rutas de datos empiezan por /api/v1
rutas = Blueprint("api", __name__, url_prefix="/api/v1")


def create_app(almacen: Almacen | None = None, ajustes: Ajustes | None = None) -> Flask:
    """Crea la aplicación. Las pruebas le pasan un almacén con datos de ejemplo."""
    ajustes = ajustes or Ajustes.desde_entorno()
    app = Flask(__name__)
    app.json.ensure_ascii = False  # las tildes tal cual, sin convertirlas en códigos
    app.json.sort_keys = False  # los campos, en el orden en que se escriben
    app.json.default = a_json  # las fechas, como "2026-12-10"
    app.extensions["almacen"] = almacen or crear_almacen(ajustes)
    app.config["RELEVO_CUENTA"] = ajustes.relevo_cuenta
    app.register_blueprint(rutas)
    app.register_blueprint(relevo)

    @app.get("/health")
    def salud():
        return {"estado": "ok"}

    @app.errorhandler(HTTPException)
    def error_en_json(error):
        """Los errores (400, 404...) también en JSON: {"error": "qué ha pasado"}."""
        return {"error": error.description}, error.code

    return app


def a_json(valor):
    """Escribe en JSON los valores que Flask no sabe convertir como queremos (las fechas)."""
    if isinstance(valor, date):
        return valor.isoformat()
    raise TypeError(f"No se puede convertir a JSON: {valor!r}")


# --- Lectura de los parámetros de la petición ----------------------------------------------


def almacen() -> Almacen:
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


def parametro_provincia() -> str | None:
    """El código de provincia (?provincia=29 es Málaga). Es opcional."""
    provincia = request.args.get("provincia")
    if provincia and not re.fullmatch(r"\d{2}", provincia):
        abort(400, "«provincia» es un código de dos cifras, como 29 (Málaga)")
    return provincia


def redondear(filas: list[dict]) -> list[dict]:
    """Precios con tres decimales, como los publica el Ministerio."""
    return [
        {k: round(v, 3) if k.startswith("precio") and v is not None else v for k, v in f.items()}
        for f in filas
    ]


# --- Rutas -----------------------------------------------------------------------------------


@rutas.get("/estado")
def estado():
    return {"almacen": almacen().nombre, "ultima_fecha": almacen().ultima_fecha()}


@rutas.get("/productos")
def productos():
    """El catálogo de carburantes (no consulta el almacén)."""
    return {"productos": [{"id": p.id, "nombre": p.nombre, "unidad": p.unidad} for p in PRODUCTOS]}


@rutas.get("/precios/provincias")
def precio_por_provincia():
    producto = parametro_producto()
    fecha = parametro_fecha("fecha", por_defecto=ultima_fecha())
    filas = almacen().precio_por_provincia(fecha, producto)
    return {"fecha": fecha, "producto": producto, "provincias": redondear(filas)}


@rutas.get("/precios/evolucion")
def evolucion():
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
    producto = parametro_producto()
    provincia = parametro_provincia()
    fecha = parametro_fecha("fecha", por_defecto=ultima_fecha())
    limite = request.args.get("limite", "10")
    if not limite.isdigit() or not 1 <= int(limite) <= 100:
        abort(400, "«limite» tiene que ser un número entre 1 y 100")
    filas = almacen().mas_baratas(fecha, producto, provincia, int(limite))
    return {
        "fecha": fecha,
        "producto": producto,
        "provincia": provincia,
        "gasolineras": redondear(filas),
    }


@rutas.get("/gasolineras/<ideess>")
def gasolinera(ideess: str):
    fecha = parametro_fecha("fecha", por_defecto=ultima_fecha())
    datos = almacen().gasolinera(ideess, fecha)
    if datos is None:
        abort(404, f"No hay datos de la gasolinera {ideess} el {fecha}")
    datos["precios"] = redondear(datos["precios"])
    return datos
