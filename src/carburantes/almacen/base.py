"""Lo que tienen en común los dos almacenes: las consultas que usa la API.

Cada almacén solo implementa tres métodos: preparar (crear sus tablas), cargar_dia y
consultar. Las consultas se escriben aquí una sola vez, en SQL estándar que entienden igual
BigQuery, Postgres y SQLite:
  - {precios} y {estaciones} se sustituyen por el nombre completo de cada tabla;
  - los valores van como parámetros (:fecha, :producto...), nunca pegados al texto de la
    consulta, para evitar la inyección SQL.
"""

from datetime import date

import pandas as pd


class Almacen:
    """Clase base de AlmacenPostgres y AlmacenBigQuery."""

    nombre = "almacén"

    def preparar(self) -> None:
        """Crea las tablas si no existen."""
        raise NotImplementedError

    def cargar_dia(self, fecha: date, estaciones: pd.DataFrame, precios: pd.DataFrame) -> None:
        """Sustituye los datos de ese día. Repetir la carga no duplica nada."""
        raise NotImplementedError

    def consultar(self, sql: str, **parametros) -> list[dict]:
        """Ejecuta una consulta y devuelve sus filas como diccionarios."""
        raise NotImplementedError

    # --- Consultas que usa la API ---------------------------------------------------------

    def ultima_fecha(self) -> date | None:
        """El último día cargado. Se mira en estaciones porque es la última tabla que se
        carga: si un día está ahí, sus precios ya están cargados."""
        return self.consultar("SELECT MAX(fecha) AS fecha FROM {estaciones}")[0]["fecha"]

    def precio_por_provincia(self, fecha: date, producto: str) -> list[dict]:
        """Precio medio, mínimo y máximo de un carburante en cada provincia, de la más barata
        a la más cara."""
        sql = """
            SELECT e.id_provincia, e.provincia,
                   AVG(p.precio) AS precio_medio, MIN(p.precio) AS precio_minimo,
                   MAX(p.precio) AS precio_maximo, COUNT(*) AS gasolineras
            FROM {precios} AS p
            JOIN {estaciones} AS e ON e.fecha = p.fecha AND e.ideess = p.ideess
            WHERE p.fecha = :fecha AND p.producto = :producto
            GROUP BY e.id_provincia, e.provincia
            ORDER BY precio_medio
        """
        return self.consultar(sql, fecha=fecha, producto=producto)

    def evolucion(
        self, producto: str, desde: date, hasta: date, provincia: str | None = None
    ) -> list[dict]:
        """Precio medio, mínimo y máximo de cada día de un periodo, en toda España o en una
        provincia."""
        parametros = {"producto": producto, "desde": desde, "hasta": hasta}
        filtro = ""
        if provincia:
            filtro = "AND id_provincia = :provincia"
            parametros["provincia"] = provincia
        sql = f"""
            SELECT fecha, AVG(precio) AS precio_medio, MIN(precio) AS precio_minimo,
                   MAX(precio) AS precio_maximo, COUNT(*) AS gasolineras
            FROM {{precios}}
            WHERE producto = :producto AND fecha BETWEEN :desde AND :hasta {filtro}
            GROUP BY fecha
            ORDER BY fecha
        """
        return self.consultar(sql, **parametros)

    def mas_baratas(
        self, fecha: date, producto: str, provincia: str | None = None, limite: int = 10
    ) -> list[dict]:
        """Las gasolineras más baratas de un día para un carburante."""
        parametros = {"fecha": fecha, "producto": producto}
        filtro = ""
        if provincia:
            filtro = "AND p.id_provincia = :provincia"
            parametros["provincia"] = provincia
        # El límite sí va en el texto, pero antes se convierte en un número entero
        sql = f"""
            SELECT p.ideess, e.rotulo, e.direccion, e.municipio, e.provincia,
                   e.latitud, e.longitud, p.precio
            FROM {{precios}} AS p
            JOIN {{estaciones}} AS e ON e.fecha = p.fecha AND e.ideess = p.ideess
            WHERE p.fecha = :fecha AND p.producto = :producto {filtro}
            ORDER BY p.precio, p.ideess
            LIMIT {int(limite)}
        """
        return self.consultar(sql, **parametros)

    def gasolinera(self, ideess: str, fecha: date) -> dict | None:
        """Los datos de una gasolinera un día, con todos sus precios (None si no está)."""
        filas = self.consultar(
            "SELECT * FROM {estaciones} WHERE ideess = :ideess AND fecha = :fecha",
            ideess=ideess,
            fecha=fecha,
        )
        if not filas:
            return None
        precios = self.consultar(
            "SELECT producto, precio FROM {precios} WHERE ideess = :ideess AND fecha = :fecha"
            " ORDER BY producto",
            ideess=ideess,
            fecha=fecha,
        )
        return {**filas[0], "precios": precios}
