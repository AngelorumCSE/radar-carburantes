"""Comprobaciones de calidad antes de publicar un día.

Siguen el patrón «escribir, auditar, publicar»: la tarea transformar deja las tablas en S3,
aquí se revisan y, solo si todo está bien, la tarea cargar las publica en el almacén que
consulta la API. Si algo falla, Airflow marca la tarea como fallida y la API nunca enseña
datos a medias o erróneos.
"""

from datetime import date

import pandas as pd

# Si se descarta más del 1 % de los precios, seguramente ha cambiado el formato de la API.
# Con menos de 10 descartes no se para: serán errores sueltos de alguna gasolinera.
MAX_PROPORCION_DESCARTADOS = 0.01
MIN_DESCARTADOS_PARA_PARAR = 10


def comprobar(
    estaciones: pd.DataFrame,
    precios: pd.DataFrame,
    *,
    fecha: date,
    fecha_api: str | None,
    descartados: int,
    min_estaciones: int,
) -> list[str]:
    """Devuelve la lista de problemas encontrados (vacía si el día está bien)."""
    problemas = []

    # ¿Son los datos del día que se pidió?
    if fecha_api != str(fecha):
        problemas.append(
            f"La API ha devuelto los datos del {fecha_api or '(sin fecha)'}, no del {fecha}"
        )

    # ¿Está completa la descarga?
    if len(estaciones) < min_estaciones:
        problemas.append(
            f"Solo hay {len(estaciones)} gasolineras (mínimo {min_estaciones}): "
            "la descarga parece incompleta"
        )
    if precios.empty:
        problemas.append("No hay ningún precio")

    # ¿Hay duplicados o precios de gasolineras que no existen?
    if estaciones["ideess"].duplicated().any():
        problemas.append("Hay gasolineras repetidas")
    if precios.duplicated(["ideess", "producto"]).any():
        problemas.append("Hay precios repetidos de la misma gasolinera y carburante")
    if not precios["ideess"].isin(estaciones["ideess"]).all():
        problemas.append("Hay precios de gasolineras que no están en la tabla de estaciones")

    # ¿Se han tenido que descartar demasiados precios?
    total = len(precios) + descartados
    demasiados = descartados > MAX_PROPORCION_DESCARTADOS * total
    if demasiados and descartados >= MIN_DESCARTADOS_PARA_PARAR:
        problemas.append(
            f"Se han descartado {descartados} de {total} precios: "
            "¿ha cambiado el formato de la API?"
        )
    return problemas
