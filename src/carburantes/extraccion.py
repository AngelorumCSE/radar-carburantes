"""Descarga los precios de un día de la API REST del Ministerio.

Se usa el servicio histórico (EstacionesTerrestresHist), que devuelve todas las gasolineras
de España en un día ya pasado, unos 12 MB de JSON. Como siempre se pide una fecha concreta,
repetir la descarga da los mismos datos y se pueden cargar también días antiguos.

La API tiene un par de manías. Solo tiene datos hasta ayer, y si se le pide el día de hoy
responde con un error 400. Y a veces dice que envía HTML (Content-Type: text/html) cuando en
realidad envía JSON: si se dejara a requests convertir eso en texto, lo leería como Latin-1
y "Dirección" acabaría como "DirecciÃ³n". Por eso el JSON se lee directamente de los bytes.

Si la descarga falla, Airflow la reintenta (los reintentos están en el DAG).
"""

import json
from datetime import date

import requests

CABECERAS = {
    "Accept": "application/json",
    # Para que el Ministerio sepa quién hace la petición
    "User-Agent": "precios-carburantes (+https://github.com/AngelorumCSE/precios-carburantes-pipeline)",
}


def url_del_dia(url_base: str, fecha: date) -> str:
    """La URL del listado de un día, por ejemplo .../EstacionesTerrestresHist/10-12-2026."""
    return f"{url_base}/EstacionesTerrestresHist/{fecha:%d-%m-%Y}"


def leer_listado(contenido: bytes) -> dict:
    """Convierte la respuesta en un diccionario y comprueba que es un listado correcto."""
    datos = json.loads(contenido)  # json.loads acepta bytes y reconoce el UTF-8 solo
    if not isinstance(datos, dict) or "ListaEESSPrecio" not in datos:
        raise ValueError("La respuesta de la API no trae la lista de gasolineras")
    if datos.get("ResultadoConsulta") != "OK":
        raise ValueError(f"La API indica un error: {datos.get('ResultadoConsulta')!r}")
    return datos


def descargar_dia(fecha: date, url_base: str, token: str | None = None) -> bytes:
    """Descarga el listado de un día y lo devuelve tal cual (en bytes), ya comprobado.

    El token solo hace falta para descargar a través del relevo de la API (ver relevo.py).
    """
    cabeceras = CABECERAS | ({"Authorization": f"Bearer {token}"} if token else {})
    respuesta = requests.get(url_del_dia(url_base, fecha), headers=cabeceras, timeout=120)
    if respuesta.status_code != 200:
        raise RuntimeError(
            f"La API respondió HTTP {respuesta.status_code} al pedir el {fecha}: "
            f"{respuesta.text[:200]}"
        )
    leer_listado(respuesta.content)  # mejor fallar aquí que guardar en S3 algo roto
    return respuesta.content
