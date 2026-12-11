"""Pruebas de la API en Flask con un almacén SQLite con dos días cargados."""

import html
import re

import pytest

from carburantes.almacen.postgres import AlmacenPostgres
from carburantes.api import create_app


@pytest.fixture
def cliente(almacen_con_datos):
    """Cliente de pruebas de Flask: hace peticiones sin levantar un servidor."""
    return create_app(almacen_con_datos).test_client()


def test_los_enlaces_de_la_portada_funcionan(cliente):
    portada = cliente.get("/")
    assert portada.mimetype == "text/html"
    enlaces = re.findall(r'href="(/[^"]*)"', portada.text)
    assert len(enlaces) == 5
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
