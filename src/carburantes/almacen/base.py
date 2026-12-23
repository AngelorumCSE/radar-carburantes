"""Las consultas que usa la API, comunes a los dos almacenes.

Cada almacén implementa solo preparar (crear sus tablas), cargar_dia y consultar. Las
consultas se escriben aquí una vez, en SQL estándar que BigQuery, Postgres y SQLite entienden
igual. {precios} y {estaciones} se sustituyen después por el nombre completo de cada tabla, y
los valores van siempre como parámetros (:fecha, :producto...), nunca pegados al texto de la
consulta, que es como se evita la inyección SQL.
"""

from datetime import date, timedelta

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
        carga, así que si un día está ahí, sus precios también."""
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
        provincia, con la media móvil de los últimos 7 días cargados.

        La media de un día necesita los seis anteriores, así que la consulta lee desde seis
        días antes de «desde» y solo al final se queda con el periodo pedido."""
        parametros = {
            "producto": producto,
            "desde": desde,
            "hasta": hasta,
            # La resta se hace aquí y no en el SQL, porque cada base de datos la escribe
            # de una forma distinta
            "desde_ventana": desde - timedelta(days=6),
        }
        filtro = ""
        if provincia:
            filtro = "AND id_provincia = :provincia"
            parametros["provincia"] = provincia
        # dias: el GROUP BY de siempre, una fila por día, pero desde seis días antes.
        # con_media: a cada día le añade la media de su precio medio y el de las seis filas
        # anteriores. El filtro del periodo pedido va al final; si fuera en dias, el primer
        # día no tendría días anteriores con los que hacer la media.
        sql = f"""
            WITH dias AS (
                SELECT fecha, AVG(precio) AS precio_medio, MIN(precio) AS precio_minimo,
                       MAX(precio) AS precio_maximo, COUNT(*) AS gasolineras
                FROM {{precios}}
                WHERE producto = :producto AND fecha BETWEEN :desde_ventana AND :hasta {filtro}
                GROUP BY fecha
            ),
            con_media AS (
                SELECT fecha, precio_medio, precio_minimo, precio_maximo, gasolineras,
                       AVG(precio_medio) OVER (
                           ORDER BY fecha ROWS BETWEEN 6 PRECEDING AND CURRENT ROW
                       ) AS precio_media_7_dias
                FROM dias
            )
            SELECT * FROM con_media WHERE fecha >= :desde ORDER BY fecha
        """
        return self.consultar(sql, **parametros)

    def variacion_por_provincia(self, fecha: date, producto: str) -> list[dict]:
        """Cuánto ha cambiado el precio medio de cada provincia respecto al día cargado
        anterior, de la que más sube a la que más baja. Busca ese día hasta una semana atrás,
        por si alguno no pasó la calidad; sin día anterior, la lista sale vacía."""
        # medias: precio medio de cada provincia y día de la última semana.
        # con_anterior: LAG trae, dentro de cada provincia (PARTITION BY), el precio medio
        # del día cargado anterior. Sin PARTITION BY traería el de otra provincia.
        # provincias: el nombre de cada provincia, que solo está en estaciones.
        # La consulta final se queda con el día pedido. No puede filtrarse antes, porque
        # el WHERE se aplica antes que las ventanas y LAG no vería los días anteriores.
        sql = """
            WITH medias AS (
                SELECT fecha, id_provincia, AVG(precio) AS precio_medio
                FROM {precios}
                WHERE producto = :producto AND fecha BETWEEN :desde AND :fecha
                GROUP BY fecha, id_provincia
            ),
            con_anterior AS (
                SELECT fecha, id_provincia, precio_medio,
                       LAG(precio_medio) OVER (
                           PARTITION BY id_provincia ORDER BY fecha
                       ) AS precio_anterior
                FROM medias
            ),
            provincias AS (
                SELECT DISTINCT id_provincia, provincia FROM {estaciones} WHERE fecha = :fecha
            )
            SELECT c.id_provincia, n.provincia, c.precio_medio, c.precio_anterior,
                   c.precio_medio - c.precio_anterior AS precio_variacion
            FROM con_anterior AS c
            JOIN provincias AS n ON n.id_provincia = c.id_provincia
            WHERE c.fecha = :fecha AND c.precio_anterior IS NOT NULL
            ORDER BY precio_variacion DESC, c.id_provincia
        """
        return self.consultar(sql, fecha=fecha, producto=producto, desde=fecha - timedelta(days=7))

    def baratas_por_provincia(
        self, fecha: date, producto: str, por_provincia: int = 3
    ) -> list[dict]:
        """Las gasolineras más baratas de cada provincia un día para un carburante."""
        # ROW_NUMBER numera las gasolineras de cada provincia de la más barata a la más cara;
        # ideess desempata para que el resultado sea siempre el mismo. El puesto no se puede
        # filtrar en la misma SELECT que lo calcula, y por eso la numeración va en una CTE.
        # ROW_NUMBER y no RANK: con RANK, un empate en el último puesto devolvería más filas.
        sql = """
            WITH ordenadas AS (
                SELECT id_provincia, ideess, precio,
                       ROW_NUMBER() OVER (
                           PARTITION BY id_provincia ORDER BY precio, ideess
                       ) AS puesto
                FROM {precios}
                WHERE fecha = :fecha AND producto = :producto
            )
            SELECT o.id_provincia, e.provincia, o.puesto, o.ideess, e.rotulo, e.municipio,
                   o.precio
            FROM ordenadas AS o
            JOIN {estaciones} AS e ON e.fecha = :fecha AND e.ideess = o.ideess
            WHERE o.puesto <= :por_provincia
            ORDER BY o.id_provincia, o.puesto
        """
        return self.consultar(sql, fecha=fecha, producto=producto, por_provincia=por_provincia)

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

    def evolucion_gasolinera(
        self, ideess: str, producto: str, desde: date, hasta: date
    ) -> list[dict]:
        """El precio de una gasolinera cada día de un periodo y, al lado, la media de su
        provincia ese día, para saber si es cara o barata."""
        # con_media: a cada precio le añade la media de su provincia ese día. Con GROUP BY se
        # perderían las filas de cada gasolinera; la ventana las conserva.
        # La gasolinera se elige en la consulta final. Si se filtrara antes, la media sería la
        # de una sola gasolinera, porque el WHERE se aplica antes que las ventanas.
        sql = """
            WITH con_media AS (
                SELECT fecha, ideess, precio,
                       AVG(precio) OVER (PARTITION BY fecha, id_provincia) AS precio_provincia
                FROM {precios}
                WHERE producto = :producto AND fecha BETWEEN :desde AND :hasta
            )
            SELECT fecha, precio, precio_provincia
            FROM con_media
            WHERE ideess = :ideess
            ORDER BY fecha
        """
        return self.consultar(sql, ideess=ideess, producto=producto, desde=desde, hasta=hasta)
