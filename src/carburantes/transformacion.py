"""Transformación: del JSON del Ministerio a dos tablas limpias.

  - estaciones: una fila por gasolinera y día (rótulo, dirección, provincia, coordenadas...).
  - precios: una fila por gasolinera, carburante y día. La API trae un campo por carburante
    y casi todos vienen vacíos; así solo se guardan los precios que existen.

Limpieza: números con coma decimal ("1,459") a número, textos sin espacios de sobra,
provincias con mayúscula inicial, coordenadas fuera de España vacías y precios imposibles
descartados (se cuentan para la comprobación de calidad).
"""

import re
from dataclasses import dataclass, field
from datetime import date, datetime

import pandas as pd

from carburantes.productos import POR_CAMPO, PRECIO_MINIMO, precio_maximo

# Campo de la API -> columna de la tabla estaciones
CAMPOS_ESTACION = {
    "IDEESS": "ideess",  # identificador de la gasolinera en el Ministerio
    "Rótulo": "rotulo",
    "Dirección": "direccion",
    "C.P.": "codigo_postal",
    "Localidad": "localidad",
    "Municipio": "municipio",
    "Provincia": "provincia",
    "IDProvincia": "id_provincia",  # código de la provincia: 29 es Málaga
    "Latitud": "latitud",
    "Longitud (WGS84)": "longitud",
    "Horario": "horario",
}

# Rectángulo que contiene España (Península, Baleares, Canarias, Ceuta y Melilla)
LATITUD_ESPANA = (27.4, 44.0)
LONGITUD_ESPANA = (-18.4, 4.6)


@dataclass
class Resultado:
    """Lo que sale de transformar la respuesta de un día."""

    estaciones: pd.DataFrame
    precios: pd.DataFrame
    fecha_api: str | None  # la fecha que indica la propia respuesta, como "2026-12-10"
    descartados: int  # precios ilegibles o imposibles que se han quitado
    avisos: list[str] = field(default_factory=list)  # cosas raras que no impiden cargar


def a_numero(textos: pd.Series) -> pd.Series:
    """'1,459' -> 1.459. Lo que no es un número (como '') queda vacío (NaN)."""
    return pd.to_numeric(textos.str.replace(",", "."), errors="coerce").astype(float)


def nombre_propio(texto: str) -> str:
    """'SANTA CRUZ DE TENERIFE' -> 'Santa Cruz de Tenerife' (de, la, los... en minúscula)."""
    titulo = texto.title()
    return re.sub(r"(?<= )(De|Del|La|Las|Los|El|Y)(?= )", lambda m: m.group(1).lower(), titulo)


def fecha_de_la_respuesta(datos: dict) -> str | None:
    """{'Fecha': '10/12/2026 0:00:00'} -> '2026-12-10', o None si no la trae."""
    try:
        return str(datetime.strptime(str(datos.get("Fecha"))[:10], "%d/%m/%Y").date())
    except ValueError:
        return None


def transformar(datos: dict, fecha: date) -> Resultado:
    """Convierte la respuesta de un día (ya leída con leer_listado) en las dos tablas."""
    avisos = []
    bruto = pd.DataFrame(datos["ListaEESSPrecio"])

    # Si el Ministerio añade un carburante que no está en el catálogo, se avisa y se ignora
    nuevos = [c for c in bruto.columns if c.startswith("Precio ") and c not in POR_CAMPO]
    if nuevos:
        avisos.append(f"Carburantes que no están en el catálogo: {', '.join(nuevos)}")

    # reindex deja solo los campos que usamos (y los crea vacíos si la API dejara de
    # enviar alguno). Todo llega como texto: se quitan los espacios de sobra.
    bruto = bruto.reindex(columns=[*CAMPOS_ESTACION, *POR_CAMPO], fill_value="")
    bruto = bruto.fillna("").astype(str)
    bruto = bruto.apply(lambda columna: columna.str.strip())

    # Sin identificador no se puede usar; si una gasolinera viene repetida, vale la primera
    bruto = bruto[bruto["IDEESS"] != ""]
    repetidas = int(bruto["IDEESS"].duplicated().sum())
    if repetidas:
        avisos.append(f"{repetidas} gasolineras repetidas en la respuesta")
        bruto = bruto.drop_duplicates("IDEESS")

    estaciones = tabla_estaciones(bruto, fecha, avisos)
    precios, descartados = tabla_precios(bruto, fecha)
    if descartados:
        avisos.append(f"{descartados} precios descartados por ilegibles o imposibles")
    return Resultado(estaciones, precios, fecha_de_la_respuesta(datos), descartados, avisos)


def tabla_estaciones(bruto: pd.DataFrame, fecha: date, avisos: list[str]) -> pd.DataFrame:
    """Tabla estaciones: los datos de cada gasolinera ese día."""
    estaciones = bruto[list(CAMPOS_ESTACION)].rename(columns=CAMPOS_ESTACION)
    estaciones["provincia"] = estaciones["provincia"].map(nombre_propio)
    estaciones["latitud"] = a_numero(estaciones["latitud"])
    estaciones["longitud"] = a_numero(estaciones["longitud"])

    # Coordenadas fuera de España, como (0, 0): son errores, así que se dejan vacías
    latitud_ok = estaciones["latitud"].between(*LATITUD_ESPANA)
    longitud_ok = estaciones["longitud"].between(*LONGITUD_ESPANA)
    fuera = ~(latitud_ok & longitud_ok)
    estaciones.loc[fuera, ["latitud", "longitud"]] = None
    if fuera.any():
        avisos.append(f"{int(fuera.sum())} gasolineras sin coordenadas válidas")

    estaciones = estaciones.mask(estaciones == "")  # textos vacíos -> nulos (NULL en SQL)
    estaciones.insert(0, "fecha", fecha)
    return estaciones.reset_index(drop=True)


def tabla_precios(bruto: pd.DataFrame, fecha: date) -> tuple[pd.DataFrame, int]:
    """Tabla precios y número de precios descartados.

    Pasa de «ancho» (una columna por carburante) a «largo» (una fila por gasolinera y
    carburante) y se queda solo con los precios que existen y son posibles.
    """
    largo = bruto.melt(
        id_vars=["IDEESS", "IDProvincia"],
        value_vars=list(POR_CAMPO),
        var_name="campo",
        value_name="texto",
    )
    largo = largo[largo["texto"] != ""]  # la gasolinera no vende ese carburante

    producto = {campo: p.id for campo, p in POR_CAMPO.items()}
    maximo = {campo: precio_maximo(p) for campo, p in POR_CAMPO.items()}
    largo = largo.assign(
        producto=largo["campo"].map(producto),
        precio=a_numero(largo["texto"]),
        maximo=largo["campo"].map(maximo).astype(float),
    )
    posible = largo["precio"].between(PRECIO_MINIMO, largo["maximo"])  # NaN no es posible

    precios = largo.loc[posible, ["IDEESS", "IDProvincia", "producto", "precio"]].rename(
        columns={"IDEESS": "ideess", "IDProvincia": "id_provincia"}
    )
    precios.insert(0, "fecha", fecha)
    precios = precios.sort_values(["ideess", "producto"]).reset_index(drop=True)
    return precios, int((~posible).sum())
