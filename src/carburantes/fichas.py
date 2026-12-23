"""Fichas de las gasolineras en MongoDB, para buscar las que están cerca de un punto.

El almacén (BigQuery o Postgres) guarda el histórico y responde a las consultas que recorren
muchas filas, como la media de cada provincia. Buscar las gasolineras a menos de 5 km de un
punto es otra cosa: una consulta pequeña y frecuente, y MongoDB la resuelve con un índice
geográfico (2dsphere). Por eso, después de cargar cada día, el paso publicar guarda en MongoDB
una ficha por gasolinera, con los precios de ese día dentro:

    {
        "_id": "12021",
        "rotulo": "PLENOIL",
        "direccion": "CALLE HERMANOS LUMIERE, 1",
        "municipio": "Málaga",
        "provincia": "Málaga",
        "id_provincia": "29",
        "horario": "L-D: 24H",
        "ubicacion": {"type": "Point", "coordinates": [-4.474472, 36.700583]},
        "precios": {"gasoleo_a": 1.299, "gasolina_95_e5": 1.399},
        "fecha": "2026-12-10"
    }

En Postgres o en BigQuery, los precios están en otra tabla y hay que unirlas. Aquí cada ficha
lleva los suyos, así que una sola lectura lo trae todo. MongoDB solo guarda el último día: el
histórico sigue en el almacén.

Todo lo que toca MongoDB está en este archivo: el ETL llama a crear_fichas y publicar_fichas,
y la API, a buscar_cerca.
"""

from datetime import date

import pandas as pd
from pymongo import MongoClient, ReplaceOne
from pymongo.collection import Collection

BASE_DE_DATOS = "carburantes"
COLECCION = "gasolineras"


def texto(valor) -> str | None:
    """Un texto de la tabla estaciones, o None si está vacío (en pandas, NaN)."""
    return None if pd.isna(valor) else str(valor)


def crear_fichas(estaciones: pd.DataFrame, precios: pd.DataFrame, fecha: date) -> list[dict]:
    """Una ficha por gasolinera, con sus precios del día. No toca MongoDB."""
    precios_de: dict[str, dict[str, float]] = {}
    for fila in precios.itertuples(index=False):
        precios_de.setdefault(fila.ideess, {})[fila.producto] = float(fila.precio)

    fichas = []
    for fila in estaciones.itertuples(index=False):
        ficha = {
            "_id": fila.ideess,  # el identificador del Ministerio: una ficha por gasolinera
            "rotulo": texto(fila.rotulo),
            "direccion": texto(fila.direccion),
            "municipio": texto(fila.municipio),
            "provincia": texto(fila.provincia),
            "id_provincia": texto(fila.id_provincia),
            "horario": texto(fila.horario),
        }
        # En GeoJSON va primero la longitud y después la latitud: al revés, Málaga caería en
        # Tanzania. Las gasolineras sin coordenadas se quedan sin ubicación y el índice
        # geográfico no las tiene en cuenta
        if pd.notna(fila.latitud) and pd.notna(fila.longitud):
            ficha["ubicacion"] = {
                "type": "Point",
                "coordinates": [float(fila.longitud), float(fila.latitud)],
            }
        ficha["precios"] = precios_de.get(fila.ideess, {})
        ficha["fecha"] = str(fecha)
        fichas.append(ficha)
    return fichas


def abrir_coleccion(uri: str, espera_ms: int = 10_000) -> Collection:
    """La colección de las fichas. MongoClient no se conecta hasta la primera consulta, y si
    MongoDB no responde, la consulta falla a los espera_ms milisegundos."""
    cliente = MongoClient(uri, serverSelectionTimeoutMS=espera_ms, appname="radar-carburantes")
    return cliente[BASE_DE_DATOS][COLECCION]


def publicar_fichas(fichas: list[dict], fecha: date | str, uri: str) -> bool:
    """Sustituye las fichas de MongoDB por las de este día.

    No hace nada, y devuelve False, si MongoDB ya tiene un día posterior: al volver a
    procesar un día pasado, sus precios no deben tapar los del último.
    """
    fecha = str(fecha)  # en MongoDB la fecha va como texto, "2026-12-10", que se ordena bien
    coleccion = abrir_coleccion(uri)
    try:
        if coleccion.find_one({"fecha": {"$gt": fecha}}, projection={"_id": 1}):
            return False
        coleccion.create_index([("ubicacion", "2dsphere")])  # si ya existe, no hace nada
        if fichas:
            # Cada ficha sustituye a la que tenga su mismo _id, así que repetir el paso no
            # duplica nada. Es la misma idea que cargar cada día en su partición
            operaciones = [ReplaceOne({"_id": f["_id"]}, f, upsert=True) for f in fichas]
            coleccion.bulk_write(operaciones, ordered=False)
        coleccion.delete_many({"fecha": {"$ne": fecha}})  # las que ya no están en el listado
        return True
    finally:
        coleccion.database.client.close()


def buscar_cerca(
    coleccion: Collection, lat: float, lon: float, km: float, producto: str, limite: int
) -> tuple[str | None, list[dict]]:
    """Las gasolineras a menos de km kilómetros del punto que venden ese carburante, de la
    más cercana a la más lejana, y el día de sus precios (None si no sale ninguna).

    $geoNear usa el índice 2dsphere: no recorre todas las fichas y las entrega ya ordenadas
    por distancia, con la distancia calculada en metros."""
    consulta = [
        {
            "$geoNear": {
                "near": {"type": "Point", "coordinates": [lon, lat]},  # primero la longitud
                "distanceField": "distancia_m",
                "maxDistance": km * 1000,
                "spherical": True,  # distancias sobre la esfera terrestre, no sobre un plano
                "query": {f"precios.{producto}": {"$exists": True}},  # solo las que lo venden
            }
        },
        {"$limit": limite},
        # Solo los campos que se devuelven, para no traer de MongoDB todos los precios
        {
            "$project": {
                "rotulo": 1,
                "direccion": 1,
                "municipio": 1,
                "provincia": 1,
                "horario": 1,
                "ubicacion": 1,
                "fecha": 1,
                "distancia_m": 1,
                f"precios.{producto}": 1,
            }
        },
    ]
    encontradas = list(coleccion.aggregate(consulta))
    gasolineras = [
        {
            "ideess": g["_id"],
            "rotulo": g.get("rotulo"),
            "direccion": g.get("direccion"),
            "municipio": g.get("municipio"),
            "provincia": g.get("provincia"),
            "horario": g.get("horario"),
            "latitud": g["ubicacion"]["coordinates"][1],
            "longitud": g["ubicacion"]["coordinates"][0],
            "distancia_km": round(g["distancia_m"] / 1000, 2),
            "precio": g["precios"][producto],
        }
        for g in encontradas
    ]
    fecha = encontradas[0]["fecha"] if encontradas else None  # todas son del mismo día
    return fecha, gasolineras
