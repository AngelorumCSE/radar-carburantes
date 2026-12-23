"""Pruebas de la API con un almacén SQLite con dos días cargados y una colección de MongoDB
simulada para la búsqueda por cercanía."""

from unittest import mock

import pytest
from fastapi.testclient import TestClient
from pymongo.errors import ServerSelectionTimeoutError

from carburantes import api
from carburantes.almacen.postgres import AlmacenPostgres
from carburantes.api import abrir_almacen, abrir_fichas, app, redondear

# Lo que devuelve MongoDB con las fichas de ejemplo para el punto (36.72, -4.42), en el centro
# de Málaga, y 10 km: las dos gasolineras más cercanas, con las distancias que calcula $geoNear
CERCANAS = [
    {
        "_id": "4375",
        "rotulo": "REPSOL",
        "direccion": "AVENIDA DE VELAZQUEZ, 120",
        "municipio": "Málaga",
        "provincia": "Málaga",
        "horario": "L-D: 24H",
        "ubicacion": {"type": "Point", "coordinates": [-4.4455, 36.689861]},
        "precios": {"gasoleo_a": 1.459},
        "fecha": "2026-12-10",
        "distancia_m": 4054.08,
    },
    {
        "_id": "12021",
        "rotulo": "PLENOIL",
        "direccion": "CALLE HERMANOS LUMIERE, 1",
        "municipio": "Málaga",
        "provincia": "Málaga",
        "horario": "L-D: 24H",
        "ubicacion": {"type": "Point", "coordinates": [-4.474472, 36.700583]},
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
    """Hace peticiones a la API sin levantar un servidor. FastAPI permite cambiar lo que
    entrega cada Depends, y así las rutas reciben los datos de ejemplo sin enterarse."""
    app.dependency_overrides = {
        abrir_almacen: lambda: almacen_con_datos,
        abrir_fichas: lambda: fichas,
    }
    yield TestClient(app)
    app.dependency_overrides = {}


def test_salud(cliente):
    assert cliente.get("/health").json() == {"estado": "ok"}


def test_estado(cliente):
    assert cliente.get("/api/v1/estado").json() == {
        "almacen": "sqlite",
        "ultima_fecha": "2026-12-10",
    }


def test_productos(cliente):
    productos = cliente.get("/api/v1/productos").json()["productos"]
    assert {"id": "gasoleo_a", "nombre": "Gasóleo A", "unidad": "€/l"} in productos


def test_precio_por_provincia_del_ultimo_dia(cliente):
    respuesta = cliente.get("/api/v1/precios/provincias?producto=gasoleo_a")
    assert respuesta.json()["fecha"] == "2026-12-10"
    assert respuesta.json()["provincias"][1] == {
        "id_provincia": "29",
        "provincia": "Málaga",
        "precio_medio": 1.411,
        "precio_minimo": 1.299,
        "precio_maximo": 1.489,
        "gasolineras": 4,
    }
    assert "Málaga".encode() in respuesta.content  # con su tilde, sin convertirla en un código


def test_precio_por_provincia_de_otro_dia(cliente):
    respuesta = cliente.get("/api/v1/precios/provincias?producto=gasoleo_a&fecha=2026-12-09")
    assert respuesta.json()["provincias"][1]["precio_medio"] == 1.431


def test_evolucion(cliente):
    datos = cliente.get("/api/v1/precios/evolucion?producto=gasoleo_a&provincia=29").json()
    assert (datos["desde"], datos["hasta"]) == ("2026-11-11", "2026-12-10")  # últimos 30 días
    assert [dia["fecha"] for dia in datos["dias"]] == ["2026-12-09", "2026-12-10"]


def test_gasolineras_mas_baratas(cliente):
    datos = cliente.get(
        "/api/v1/gasolineras/baratas?producto=gasoleo_a&provincia=29&limite=1"
    ).json()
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
    datos = cliente.get("/api/v1/gasolineras/5232").json()
    assert (datos["ideess"], datos["fecha"], datos["municipio"]) == (
        "5232",
        "2026-12-10",
        "Torremolinos",
    )
    assert {"producto": "glp", "precio": 0.899} in datos["precios"]


@pytest.mark.parametrize(
    ("ruta", "parametro"),
    [
        ("precios/provincias", "producto"),  # falta
        ("precios/provincias?producto=gasolina", "producto"),  # no está en el catálogo
        ("precios/provincias?producto=gasoleo_a&fecha=10-12-2026", "fecha"),
        ("gasolineras/baratas?producto=gasoleo_a&provincia=Malaga", "provincia"),
        ("gasolineras/baratas?producto=gasoleo_a&limite=0", "limite"),
        ("gasolineras/baratas-por-provincia?producto=gasoleo_a&por_provincia=11", "por_provincia"),
        ("gasolineras/cerca?lat=36.72&producto=gasoleo_a", "lon"),
        ("gasolineras/cerca?lat=36,72&lon=-4.42&producto=gasoleo_a", "lat"),  # con coma
        ("gasolineras/cerca?lat=48.85&lon=2.35&producto=gasoleo_a", "lat"),  # París
        ("gasolineras/cerca?lat=nan&lon=-4.42&producto=gasoleo_a", "lat"),
        ("gasolineras/cerca?lat=36.72&lon=-4.42&km=51&producto=gasoleo_a", "km"),
        ("gasolineras/cerca?lat=36.72&lon=-4.42&limite=0&producto=gasoleo_a", "limite"),
    ],
)
def test_parametros_incorrectos(cliente, ruta, parametro):
    respuesta = cliente.get(f"/api/v1/{ruta}")
    assert respuesta.status_code == 422
    # FastAPI dice qué parámetro falla: "loc" es ["query", "producto"], por ejemplo
    assert [error["loc"][-1] for error in respuesta.json()["detail"]] == [parametro]


@pytest.mark.parametrize("desde", ["2025-01-01", "2026-12-11"])  # más de un año, y al revés
def test_periodo_incorrecto(cliente, desde):
    respuesta = cliente.get(f"/api/v1/precios/evolucion?producto=gasoleo_a&desde={desde}")
    assert respuesta.status_code == 400
    assert "«desde» va antes que «hasta»" in respuesta.json()["detail"]


def test_gasolinera_que_no_existe(cliente):
    respuesta = cliente.get("/api/v1/gasolineras/999")
    assert respuesta.status_code == 404
    assert respuesta.json() == {"detail": "No hay datos de la gasolinera 999 el 2026-12-10"}


def test_antes_de_la_primera_carga(cliente, tmp_path):
    # Sin tablas todavía: la API responde 404 con una explicación, no un error 500
    vacio = AlmacenPostgres(f"sqlite:///{tmp_path / 'vacio.db'}")
    app.dependency_overrides[abrir_almacen] = lambda: vacio
    assert cliente.get("/api/v1/estado").json()["ultima_fecha"] is None
    respuesta = cliente.get("/api/v1/precios/provincias?producto=gasoleo_a")
    assert respuesta.status_code == 404
    assert "Todavía no hay datos" in respuesta.json()["detail"]


def test_vercel_guarda_las_respuestas_pero_no_los_errores(cliente):
    assert "s-maxage=3600" in cliente.get("/api/v1/estado").headers["Cache-Control"]
    assert "Cache-Control" not in cliente.get("/api/v1/gasolineras/999").headers


def test_variacion_por_provincia(cliente):
    datos = cliente.get("/api/v1/precios/variacion?producto=gasoleo_a").json()
    assert datos["fecha"] == "2026-12-10"
    # Las cuatro varían lo mismo, así que el orden entre ellas no está garantizado
    assert sorted(p["id_provincia"] for p in datos["provincias"]) == ["01", "28", "29", "38"]
    # El día 9 era 2 céntimos más caro en todas partes
    assert all(p["precio_variacion"] == -0.02 for p in datos["provincias"])


def test_variacion_sin_dia_anterior(cliente):
    datos = cliente.get("/api/v1/precios/variacion?producto=gasoleo_a&fecha=2026-12-09").json()
    assert datos["provincias"] == []


def test_evolucion_trae_la_media_de_7_dias(cliente):
    url = "/api/v1/precios/evolucion?producto=gasoleo_a&desde=2026-12-10&hasta=2026-12-10"
    (dia,) = cliente.get(url).json()["dias"]
    # Solo se pide el día 10, pero su media cuenta también el 9, que es 2 céntimos más caro
    assert dia["precio_media_7_dias"] == pytest.approx(dia["precio_medio"] + 0.01, abs=0.0006)


def test_baratas_por_provincia(cliente):
    url = "/api/v1/gasolineras/baratas-por-provincia?producto=gasoleo_a&por_provincia=1"
    gasolineras = cliente.get(url).json()["gasolineras"]
    assert [(g["id_provincia"], g["rotulo"], g["precio"]) for g in gasolineras] == [
        ("01", "ES VITORIA-GASTEIZ", 1.579),
        ("28", "BALLENOIL", 1.349),
        ("29", "PLENOIL", 1.299),
        ("38", "DISA", 1.149),
    ]
    assert all(g["puesto"] == 1 for g in gasolineras)


def test_baratas_por_provincia_con_tres(cliente):
    url = "/api/v1/gasolineras/baratas-por-provincia?producto=gasoleo_a&por_provincia=3"
    gasolineras = cliente.get(url).json()["gasolineras"]
    # Una de Álava, dos de Madrid, tres de Málaga y una de Santa Cruz de Tenerife
    assert [g["id_provincia"] for g in gasolineras] == ["01", "28", "28", "29", "29", "29", "38"]
    assert [g["puesto"] for g in gasolineras] == [1, 1, 2, 1, 2, 3, 1]


def test_evolucion_de_una_gasolinera(cliente):
    datos = cliente.get("/api/v1/gasolineras/12021/evolucion?producto=gasoleo_a").json()
    # A su lado, la media de las cuatro gasolineras de Málaga ese mismo día
    assert datos["dias"] == [
        {"fecha": "2026-12-09", "precio": 1.319, "precio_provincia": 1.431},
        {"fecha": "2026-12-10", "precio": 1.299, "precio_provincia": 1.411},
    ]


def test_evolucion_de_una_gasolinera_que_no_vende_ese_carburante(cliente):
    datos = cliente.get("/api/v1/gasolineras/12021/evolucion?producto=gnc").json()
    assert datos["dias"] == []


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
    assert respuesta.json() == {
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
                "provincia": "Málaga",
                "horario": "L-D: 24H",
                "latitud": 36.689861,
                "longitud": -4.4455,
                "distancia_km": 4.05,
                "precio": 1.459,
            },
            {
                "ideess": "12021",
                "rotulo": "PLENOIL",
                "direccion": "CALLE HERMANOS LUMIERE, 1",
                "municipio": "Málaga",
                "provincia": "Málaga",
                "horario": "L-D: 24H",
                "latitud": 36.700583,
                "longitud": -4.474472,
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
    datos = cliente.get("/api/v1/gasolineras/cerca?lat=28.46&lon=-16.25&km=1&producto=gnc").json()
    assert (datos["fecha"], datos["gasolineras"]) == (None, [])


def test_sin_mongodb_la_busqueda_por_cercania_esta_apagada(cliente):
    app.dependency_overrides[abrir_fichas] = lambda: None
    respuesta = cliente.get("/api/v1/gasolineras/cerca?lat=36.72&lon=-4.42&producto=gasoleo_a")
    assert respuesta.status_code == 404
    assert "necesita MongoDB" in respuesta.json()["detail"]


def test_si_mongodb_no_responde_503(cliente, fichas):
    fichas.aggregate.side_effect = ServerSelectionTimeoutError("sin conexión")
    respuesta = cliente.get("/api/v1/gasolineras/cerca?lat=36.72&lon=-4.42&producto=gasoleo_a")
    assert respuesta.status_code == 503
    assert "MongoDB" in respuesta.json()["detail"]


# --- Conexiones ----------------------------------------------------------------------------


def test_las_conexiones_salen_de_las_variables_de_entorno(entorno, monkeypatch):
    # Con __wrapped__ se llama a la función sin @cache, para no guardar nada entre pruebas
    assert api.abrir_almacen.__wrapped__().nombre == "sqlite"
    monkeypatch.delenv("MONGODB_URI", raising=False)
    assert api.abrir_fichas.__wrapped__() is None
    monkeypatch.setenv("MONGODB_URI", "mongodb://nadie.invalid:27017")
    coleccion = api.abrir_fichas.__wrapped__()
    assert coleccion.full_name == "carburantes.gasolineras"
    coleccion.database.client.close()
