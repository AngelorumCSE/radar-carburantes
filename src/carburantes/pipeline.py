"""Los cinco pasos del ETL. El DAG de Airflow ejecuta cada uno en su propia tarea:

    extraer -> transformar -> validar -> cargar -> publicar

Cada paso lee de S3 lo que dejó el anterior y devuelve un resumen pequeño, un diccionario con
el día que se procesa y, desde transformar, la fecha que trae la respuesta y cuántos precios
se descartaron. Airflow se lo pasa a la tarea siguiente por XCom. Los datos en sí no van por
XCom, que está pensado para valores pequeños.
"""

import logging
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from carburantes import calidad, fichas, transformacion
from carburantes.almacen import crear_almacen
from carburantes.config import Ajustes
from carburantes.extraccion import descargar_dia, leer_listado
from carburantes.lago import LagoS3

log = logging.getLogger(__name__)

MADRID = ZoneInfo("Europe/Madrid")


def dia_a_procesar(
    fecha_parametro: str | None, inicio_intervalo: datetime | None, ahora: datetime
) -> date:
    """Qué día procesa una ejecución del DAG.

    Si se lanzó a mano con el parámetro «fecha», ese día. Si no, el día en que empieza su
    intervalo: la ejecución de las 7:00 del día 11 cubre desde las 7:00 del 10, así que
    procesa el 10, que ya ha terminado. Y si no tiene intervalo porque se lanzó a mano sin
    fecha, el de ayer.
    """
    if fecha_parametro:
        return date.fromisoformat(fecha_parametro)
    if inicio_intervalo:
        return inicio_intervalo.astimezone(MADRID).date()
    return ahora.astimezone(MADRID).date() - timedelta(days=1)


def extraer(fecha: date, ajustes: Ajustes) -> dict:
    """Paso 1: descarga el día de la API y lo guarda tal cual en S3 (capa bruta)."""
    lago = LagoS3(ajustes)
    if ajustes.s3_crear_bucket:
        lago.crear_bucket()
    contenido = descargar_dia(fecha, ajustes.url_api, ajustes.token_api)
    lago.guardar_bruto(fecha, contenido)
    log.info("Descargado el %s: %d bytes", fecha, len(contenido))
    return {"fecha": str(fecha)}


def transformar(resumen: dict, ajustes: Ajustes) -> dict:
    """Paso 2: convierte el JSON bruto en las tablas estaciones y precios y las guarda en S3."""
    fecha = date.fromisoformat(resumen["fecha"])
    lago = LagoS3(ajustes)
    resultado = transformacion.transformar(leer_listado(lago.leer_bruto(fecha)), fecha)
    lago.guardar_tabla("estaciones", fecha, resultado.estaciones)
    lago.guardar_tabla("precios", fecha, resultado.precios)
    for aviso in resultado.avisos:
        log.warning("Aviso del %s: %s", fecha, aviso)
    log.info(
        "Transformado el %s: %d gasolineras y %d precios",
        fecha,
        len(resultado.estaciones),
        len(resultado.precios),
    )
    return {
        "fecha": str(fecha),
        "fecha_api": resultado.fecha_api,
        "descartados": resultado.descartados,
    }


def validar(resumen: dict, ajustes: Ajustes) -> dict:
    """Paso 3: revisa las tablas que dejó transformar. Si hay problemas, para con un error."""
    fecha = date.fromisoformat(resumen["fecha"])
    lago = LagoS3(ajustes)
    problemas = calidad.comprobar(
        lago.leer_tabla("estaciones", fecha),
        lago.leer_tabla("precios", fecha),
        fecha=fecha,
        fecha_api=resumen["fecha_api"],
        descartados=resumen["descartados"],
        min_estaciones=ajustes.min_estaciones,
    )
    if problemas:
        raise ValueError(f"El {fecha} no pasa la calidad: " + "; ".join(problemas))
    log.info("El %s pasa las comprobaciones de calidad", fecha)
    return resumen


def cargar(resumen: dict, ajustes: Ajustes) -> dict:
    """Paso 4: publica el día en el almacén (BigQuery o Postgres), sustituyendo lo que hubiera."""
    fecha = date.fromisoformat(resumen["fecha"])
    lago = LagoS3(ajustes)
    almacen = crear_almacen(ajustes)
    almacen.preparar()
    almacen.cargar_dia(
        fecha, lago.leer_tabla("estaciones", fecha), lago.leer_tabla("precios", fecha)
    )
    log.info("Cargado el %s en %s", fecha, almacen.nombre)
    return resumen


def publicar(resumen: dict, ajustes: Ajustes) -> dict:
    """Paso 5: guarda en MongoDB una ficha por gasolinera con sus precios del día, para la
    búsqueda por cercanía de la API (ver fichas.py). Sin MONGODB_URI, no hace nada."""
    fecha = date.fromisoformat(resumen["fecha"])
    if not ajustes.mongodb_uri:
        log.info("Sin MONGODB_URI: el %s no se publica en MongoDB", fecha)
        return resumen
    lago = LagoS3(ajustes)
    del_dia = fichas.crear_fichas(
        lago.leer_tabla("estaciones", fecha), lago.leer_tabla("precios", fecha), fecha
    )
    if fichas.publicar_fichas(del_dia, fecha, ajustes.mongodb_uri):
        log.info("Publicadas en MongoDB %d fichas del %s", len(del_dia), fecha)
    else:
        log.info("MongoDB ya tiene un día posterior al %s: no se toca", fecha)
    return resumen
