"""Escribe estado/ultima_carga.json, el archivo de la insignia «último día cargado».

Lo ejecuta el ETL diario de GitHub Actions al terminar, con «python -m carburantes.estado»,
y después lo guarda en el repositorio. El formato es el de las insignias dinámicas de
shields.io: el README pide la insignia a img.shields.io con la dirección de este archivo, y
así cualquiera ve en la portada del repositorio hasta qué día hay datos.
"""

import json
from pathlib import Path

from carburantes.almacen import Almacen, crear_almacen
from carburantes.config import Ajustes

RUTA = Path("estado/ultima_carga.json")


def insignia(almacen: Almacen) -> dict:
    """La insignia con el último día cargado y cuántas gasolineras trae ese día."""
    fecha = almacen.ultima_fecha()
    if fecha is None:
        mensaje, color = "sin datos", "lightgrey"
    else:
        sql = "SELECT COUNT(*) AS n FROM {estaciones} WHERE fecha = :fecha"
        gasolineras = almacen.consultar(sql, fecha=fecha)[0]["n"]
        # Con el punto de los miles, como se escribe en España: 11.559
        mensaje = f"{fecha} · {gasolineras:,} gasolineras".replace(",", ".")
        color = "brightgreen"
    return {"schemaVersion": 1, "label": "último día cargado", "message": mensaje, "color": color}


def escribir(almacen: Almacen, ruta: Path = RUTA) -> None:
    """Guarda la insignia en el archivo, creando la carpeta si hace falta."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    texto = json.dumps(insignia(almacen), ensure_ascii=False, indent=2) + "\n"
    ruta.write_text(texto, encoding="utf-8")


if __name__ == "__main__":  # pragma: no cover (lo ejecuta el workflow etl-diario.yml)
    escribir(crear_almacen(Ajustes.desde_entorno()))
