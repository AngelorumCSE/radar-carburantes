"""Datos de ejemplo para las pruebas.

tests/datos/hist_10-12-2026.json imita una respuesta de la API del Ministerio: 8
gasolineras de 4 provincias, con coma decimal, claves con tilde, espacios de sobra, una
gasolinera con coordenadas (0, 0) y un precio mal tecleado (0,001 €/l).
"""

import json
from datetime import date
from pathlib import Path

from carburantes.extraccion import leer_listado
from carburantes.transformacion import Resultado, transformar

URL_API = "https://api.prueba/PreciosCarburantes"  # la API simulada de las pruebas
DIA = date(2026, 12, 10)  # el día de la respuesta de ejemplo
DIA_ANTERIOR = date(2026, 12, 9)


def respuesta_api(fecha: date = DIA, subida: float = 0.0) -> dict:
    """La respuesta de ejemplo para otro día y, si se pide, con los precios subidos."""
    ruta = Path(__file__).parent / "datos" / "hist_10-12-2026.json"
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    datos["Fecha"] = f"{fecha:%d/%m/%Y} 0:00:00"
    for gasolinera in datos["ListaEESSPrecio"]:
        for campo, valor in gasolinera.items():
            if subida and campo.startswith("Precio ") and valor and valor != "0,001":
                nuevo = float(valor.replace(",", ".")) + subida
                gasolinera[campo] = f"{nuevo:.3f}".replace(".", ",")
    return datos


def como_bytes(datos: dict) -> bytes:
    """Lo que enviaría la API: el JSON en bytes (UTF-8)."""
    return json.dumps(datos, ensure_ascii=False).encode("utf-8")


def transformado(fecha: date = DIA, subida: float = 0.0) -> Resultado:
    """Las tablas limpias de la respuesta de ejemplo."""
    return transformar(leer_listado(como_bytes(respuesta_api(fecha, subida))), fecha)
