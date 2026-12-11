"""Pruebas de la API en Flask con un almacén SQLite con dos días cargados y una colección
de MongoDB simulada para la búsqueda por cercanía."""

import html
import re
from dataclasses import replace
from unittest import mock

import pytest
from pymongo.errors import ServerSelectionTimeoutError

from carburantes.almacen.postgres import AlmacenPostgres
from carburantes.api import create_app, redondear

# Lo que devuelve MongoDB con las fichas de ejemplo para el punto (36.72, -4.42), en el centro
# de Málaga, y 10 km: las dos gasolineras más cercanas, con las distancias que calcula $geoNear
CERCANAS = [
    {
        "_id": "4375",
        "rotulo": "REPSOL",
        "direccion": "AVENIDA DE VELAZQUEZ, 120",
        "municipio": "Málaga",
        "precios": {"gasoleo_a": 1.459},
        "fecha": "2026-12-10",
        "distancia_m": 4054.08,
    },
    {
        "_id": "12021",
        "rotulo": "PLENOIL",
        "direccion": "CALLE HERMANOS LUMIERE, 1",
        "municipio": "Málaga",
        "precios": {"gasoleo_a": 1.299},
        "fecha": "2026-12-10",
        "distancia_m": 5320.01,
    },
]


@pytest.fixture
def fichas():
    """Una colección de MongoDB simulada que devuelve las dos gasolineras de CERCANAS."""
    coleccion = mock.MagicMock()
    coleccion.aggregate.return_value = CERCANAS
    return coleccion


@pytest.fixture
def cliente(almacen_con_datos, fichas):
    """Cliente de pruebas de Flask: hace peticiones sin levantar un servidor."""
    return create_app(almacen_con_datos, fichas=fichas).test_client()


def test_los_enlaces_de_la_portada_funcionan(cliente):
    portada = cliente.get("/")
    assert portada.mimetype == "text/html"
    enlaces = re.findall(r'href="(/[^"]*)"', portada.text)
    assert len(enlaces) == 8
    for enlace in enlaces:
        # En el HTML los «&» van escritos como «&amp;»
        assert cliente.get(html.unescape(enlace)).status_code == 200, enlace


def test_salud(cliente):
    assert cliente.get("/health").json == {"estado": "ok"}


def test_estado(cliente):
    assert cliente.get("/api/v1/estado").json == {"almacen": "sqlite", "ultima_fecha": "2026-12-10"}


def test_productos(cliente):
    productos = cliente.get("/api/v1/productos").json["productos"]
    assert {"id": "gasoleo_a", "nombre": "Gasóleo A", "unidad": "€/l"} in productos


def test_precio_por_provincia_del_ultimo_dia(cliente):
    respuesta = cliente.get("/api/v1/precios/provincias?producto=gasoleo_a")
    assert respuesta.json["fecha"] == "2026-12-10"
    assert respuesta.json["provincias"][1] == {
        "id_provincia": "29",
        "provincia": "Málaga",
        "precio_medio": 1.411,
        "precio_minimo": 1.299,
        "precio_maximo": 1.489,
        "gasolineras": 4,
    }
    assert "Málaga".encode() in respuesta.data  # con su tilde, sin convertirla en un código


def test_precio_por_provincia_de_otro_dia(cliente):
    respuesta = cliente.get("/api/v1/precios/provincias?producto=gasoleo_a&fecha=2026-12-09")
    assert respuesta.json["provincias"][1]["precio_medio"] == 1.431


def test_evolucion(cliente):
    datos = cliente.get("/api/v1/precios/evolucion?producto=gasoleo_a&provincia=29").json
    assert (datos["desde"], datos["hasta"]) == ("2026-11-11", "2026-12-10")  # últimos 30 días
    assert [dia["fecha"] for dia in datos["dias"]] == ["2026-12-09", "2026-12-10"]


def test_gasolineras_mas_baratas(cliente):
    datos = cliente.get("/api/v1/gasolineras/baratas?producto=gasoleo_a&provincia=29&limite=1").json
    assert datos["gasolineras"] == [
        {
            "ideess": "12021",
            "rotulo": "PLENOIL",
            "direccion": "CALLE HERMANOS LUMIERE, 1",
            "municipio": "Málaga",
            "provincia": "Málaga",
            "latitud": 36.700583,
            "longitud": -4.474472,
            "precio": 1.299,
        }
    ]


def test_ficha_de_una_gasolinera(cliente):
    datos = cliente.get("/api/v1/gasolineras/5232").json
    assert (datos["ideess"], datos["fecha"], datos["municipio"]) == (
        "5232",
        "2026-12-10",
        "Torremolinos",
    )
    assert {"producto": "glp", "precio": 0.899} in datos["precios"]


@pytest.mark.parametrize(
    ("ruta", "mensaje"),
    [
        ("/api/v1/precios/provincias", "Indica un carburante"),
        ("/api/v1/precios/provincias?producto=gasolina", "Indica un carburante"),
        ("/api/v1/precios/provincias?producto=gasoleo_a&fecha=10-12-2026", "AAAA-MM-DD"),
        ("/api/v1/gasolineras/baratas?producto=gasoleo_a&provincia=Malaga", "dos cifras"),
        ("/api/v1/gasolineras/baratas?producto=gasoleo_a&limite=0", "entre 1 y 100"),
        ("/api/v1/precios/evolucion?producto=gasoleo_a&desde=2025-01-01", "como mucho un año"),
        ("/api/v1/gasolineras/cerca?lat=36.72&lon=-4.42&producto=nada", "Indica un carburante"),
        ("/api/v1/gasolineras/cerca?lat=36.72&producto=gasoleo_a", "«lon» tiene que ser"),
        ("/api/v1/gasolineras/cerca?lat=36,72&lon=-4.42&producto=gasoleo_a", "punto decimal"),
        ("/api/v1/gasolineras/cerca?lat=48.85&lon=2.35&producto=gasoleo_a", "en España"),
        ("/api/v1/gasolineras/cerca?lat=nan&lon=-4.42&producto=gasoleo_a", "en España"),
        ("/api/v1/gasolineras/cerca?lat=36.72&lon=-4.42&km=0.5&producto=gasoleo_a", "entre 1 y 50"),
        ("/api/v1/gasolineras/cerca?lat=36.72&lon=-4.42&km=51&producto=gasoleo_a", "entre 1 y 50"),
        (
            "/api/v1/gasolineras/cerca?lat=36.72&lon=-4.42&producto=gasoleo_a&limite=0",
            "entre 1 y 100",
        ),
    ],
)
def test_parametros_incorrectos(cliente, ruta, mensaje):
    respuesta = cliente.get(ruta)
    assert respuesta.status_code == 400
    assert mensaje in respuesta.json["error"]


def test_gasolinera_que_no_existe(cliente):
    respuesta = cliente.get("/api/v1/gasolineras/999")
    assert respuesta.status_code == 404
    assert respuesta.json == {"error": "No hay datos de la gasolinera 999 el 2026-12-10"}


def test_antes_de_la_primera_carga(ajustes):
    # Sin tablas todavía: la API responde 404 con una explicación, no un error 500
    cliente = create_app(AlmacenPostgres(ajustes.database_url)).test_client()
    assert cliente.get("/api/v1/estado").json["ultima_fecha"] is None
    respuesta = cliente.get("/api/v1/precios/provincias?producto=gasoleo_a&fecha=2026-12-10")
    assert respuesta.status_code == 404
    assert "Todavía no hay datos" in respuesta.json["error"]


def test_los_errores_de_flask_salen_en_json_y_en_espanol(cliente):
    no_existe = cliente.get("/api/v1/no-existe")
    assert no_existe.status_code == 404
    assert no_existe.json == {
        "error": "Esa dirección no existe. En la portada (/) hay consultas de ejemplo"
    }
    otro_metodo = cliente.post("/api/v1/productos")
    assert otro_metodo.status_code == 405
    assert otro_metodo.json == {"error": "Esta API solo admite peticiones GET"}


def test_un_fallo_inesperado_responde_500_en_json(almacen_con_datos, monkeypatch):
    def romperse():
        raise RuntimeError("sin conexión con el almacén")

    monkeypatch.setattr(almacen_con_datos, "ultima_fecha", romperse)
    aplicacion = create_app(almacen_con_datos)
    aplicacion.testing = False  # como en producción: el fallo no llega hasta la prueba
    respuesta = aplicacion.test_client().get("/api/v1/estado")
    assert respuesta.status_code == 500
    assert respuesta.json == {"error": "Ha fallado algo en el servidor"}


def test_variacion_por_provincia(cliente):
    datos = cliente.get("/api/v1/precios/variacion?producto=gasoleo_a").json
    assert datos["fecha"] == "2026-12-10"
    # Las cuatro varían lo mismo, así que el orden entre ellas no está garantizado
    assert sorted(p["id_provincia"] for p in datos["provincias"]) == ["01", "28", "29", "38"]
    # El día 9 era 2 céntimos más caro en todas partes
    assert all(p["precio_variacion"] == -0.02 for p in datos["provincias"])


def test_variacion_sin_dia_anterior(cliente):
    datos = cliente.get("/api/v1/precios/variacion?producto=gasoleo_a&fecha=2026-12-09").json
    assert datos["provincias"] == []


def test_evolucion_trae_la_media_de_7_dias(cliente):
    url = "/api/v1/precios/evolucion?producto=gasoleo_a&desde=2026-12-10&hasta=2026-12-10"
    (dia,) = cliente.get(url).json["dias"]
    # Solo se pide el día 10, pero su media cuenta también el 9, que es 2 céntimos más caro
    assert dia["precio_media_7_dias"] == pytest.approx(dia["precio_medio"] + 0.01, abs=0.0006)


def test_baratas_por_provincia(cliente):
    url = "/api/v1/gasolineras/baratas-por-provincia?producto=gasoleo_a&por_provincia=1"
    gasolineras = cliente.get(url).json["gasolineras"]
    assert [(g["id_provincia"], g["rotulo"], g["precio"]) for g in gasolineras] == [
        ("01", "ES VITORIA-GASTEIZ", 1.579),
        ("28", "BALLENOIL", 1.349),
        ("29", "PLENOIL", 1.299),
        ("38", "DISA", 1.149),
    ]
    assert all(g["puesto"] == 1 for g in gasolineras)


def test_baratas_por_provincia_con_tres(cliente):
    url = "/api/v1/gasolineras/baratas-por-provincia?producto=gasoleo_a&por_provincia=3"
    gasolineras = cliente.get(url).json["gasolineras"]
    # Una de Álava, dos de Madrid, tres de Málaga y una de Santa Cruz de Tenerife
    assert [g["id_provincia"] for g in gasolineras] == ["01", "28", "28", "29", "29", "29", "38"]
    assert [g["puesto"] for g in gasolineras] == [1, 1, 2, 1, 2, 3, 1]


@pytest.mark.parametrize("valor", ["0", "11", "abc"])
def test_por_provincia_fuera_de_rango(cliente, valor):
    url = f"/api/v1/gasolineras/baratas-por-provincia?producto=gasoleo_a&por_provincia={valor}"
    assert cliente.get(url).status_code == 400


def test_el_redondeo_no_depende_de_la_base_de_datos():
    # La misma media, sumada por Postgres y por SQLite, puede diferir en la última cifra
    postgres = redondear([{"precio_medio": 1.4315000000000002}])
    sqlite = redondear([{"precio_medio": 1.4314999999999998}])
    assert postgres == sqlite


# --- Gasolineras cercanas (MongoDB) --------------------------------------------------------


def test_gasolineras_cerca(cliente, fichas):
    respuesta = cliente.get(
        "/api/v1/gasolineras/cerca?lat=36.72&lon=-4.42&km=10&producto=gasoleo_a"
    )
    assert respuesta.json == {
        "fecha": "2026-12-10",
        "producto": "gasoleo_a",
        "lat": 36.72,
        "lon": -4.42,
        "km": 10.0,
        "gasolineras": [
            {
                "ideess": "4375",
                "rotulo": "REPSOL",
                "direccion": "AVENIDA DE VELAZQUEZ, 120",
                "municipio": "Málaga",
                "distancia_km": 4.05,
                "precio": 1.459,
            },
            {
                "ideess": "12021",
                "rotulo": "PLENOIL",
                "direccion": "CALLE HERMANOS LUMIERE, 1",
                "municipio": "Málaga",
                "distancia_km": 5.32,
                "precio": 1.299,
            },
        ],
    }
    # La consulta que llega a MongoDB: primero la longitud, la distancia en metros y solo las
    # gasolineras que venden ese carburante
    geo_near, limite, _ = fichas.aggregate.call_args.args[0]
    assert geo_near["$geoNear"]["near"] == {"type": "Point", "coordinates": [-4.42, 36.72]}
    assert geo_near["$geoNear"]["maxDistance"] == 10000
    assert geo_near["$geoNear"]["query"] == {"precios.gasoleo_a": {"$exists": True}}
    assert limite == {"$limit": 10}


def test_gasolineras_cerca_sin_resultados(cliente, fichas):
    fichas.aggregate.return_value = []
    datos = cliente.get("/api/v1/gasolineras/cerca?lat=28.46&lon=-16.25&km=1&producto=gnc").json
    assert (datos["fecha"], datos["gasolineras"]) == (None, [])


def test_sin_mongodb_la_busqueda_por_cercania_esta_apagada(almacen_con_datos):
    cliente = create_app(almacen_con_datos).test_client()  # sin MONGODB_URI
    respuesta = cliente.get("/api/v1/gasolineras/cerca?lat=36.72&lon=-4.42&producto=gasoleo_a")
    assert respuesta.status_code == 404
    assert "necesita MongoDB" in respuesta.json["error"]


def test_si_mongodb_no_responde_503(cliente, fichas):
    fichas.aggregate.side_effect = ServerSelectionTimeoutError("sin conexión")
    respuesta = cliente.get("/api/v1/gasolineras/cerca?lat=36.72&lon=-4.42&producto=gasoleo_a")
    assert respuesta.status_code == 503
    assert "MongoDB" in respuesta.json["error"]


def test_con_mongodb_uri_la_api_abre_la_coleccion(almacen_con_datos, ajustes):
    aplicacion = create_app(
        almacen_con_datos, replace(ajustes, mongodb_uri="mongodb://nadie.invalid:27017")
    )
    coleccion = aplicacion.extensions["fichas"]
    assert coleccion.full_name == "carburantes.gasolineras"
    coleccion.database.client.close()
