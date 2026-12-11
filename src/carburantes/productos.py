"""Catálogo de los carburantes que publica la API del Ministerio.

La API trae un campo por carburante ("Precio Gasoleo A", "Precio Gasolina 95 E5"...) y aquí
cada uno recibe un identificador corto y su unidad. El gas natural, el biogás y el hidrógeno
se venden por kilo; todo lo demás, por litro.
"""

from dataclasses import dataclass

LITRO = "€/l"
KILO = "€/kg"

# Por debajo de este precio es que alguien se equivocó al teclearlo (por ejemplo, 0,001 €)
PRECIO_MINIMO = 0.2


@dataclass(frozen=True)
class Producto:
    id: str  # identificador corto que usan las tablas y la API
    nombre: str
    campo_api: str  # campo de la API que trae su precio
    unidad: str | None  # None si la API no la indica y no la sabemos seguro


PRODUCTOS = [
    Producto("gasolina_95_e5", "Gasolina 95 E5", "Precio Gasolina 95 E5", LITRO),
    Producto("gasolina_95_e10", "Gasolina 95 E10", "Precio Gasolina 95 E10", LITRO),
    Producto("gasolina_95_e25", "Gasolina 95 E25", "Precio Gasolina 95 E25", LITRO),
    Producto("gasolina_95_e85", "Gasolina 95 E85", "Precio Gasolina 95 E85", LITRO),
    Producto("gasolina_95_premium", "Gasolina 95 Premium", "Precio Gasolina 95 E5 Premium", LITRO),
    Producto("gasolina_98_e5", "Gasolina 98 E5", "Precio Gasolina 98 E5", LITRO),
    Producto("gasolina_98_e10", "Gasolina 98 E10", "Precio Gasolina 98 E10", LITRO),
    Producto("gasolina_renovable", "Gasolina renovable", "Precio Gasolina Renovable", LITRO),
    Producto("gasoleo_a", "Gasóleo A", "Precio Gasoleo A", LITRO),
    Producto("gasoleo_premium", "Gasóleo Premium", "Precio Gasoleo Premium", LITRO),
    Producto("gasoleo_b", "Gasóleo B (agrícola)", "Precio Gasoleo B", LITRO),
    Producto("diesel_renovable", "Diésel renovable", "Precio Diésel Renovable", LITRO),
    Producto("biodiesel", "Biodiésel", "Precio Biodiesel", LITRO),
    Producto("bioetanol", "Bioetanol", "Precio Bioetanol", LITRO),
    Producto("glp", "GLP (autogás)", "Precio Gases licuados del petróleo", LITRO),
    Producto("adblue", "AdBlue", "Precio Adblue", LITRO),
    Producto("gnc", "Gas natural comprimido", "Precio Gas Natural Comprimido", KILO),
    Producto("gnl", "Gas natural licuado", "Precio Gas Natural Licuado", KILO),
    Producto("biogas_comprimido", "Biogás comprimido", "Precio Biogas Natural Comprimido", KILO),
    Producto("biogas_licuado", "Biogás licuado", "Precio Biogas Natural Licuado", KILO),
    Producto("hidrogeno", "Hidrógeno", "Precio Hidrogeno", KILO),
    Producto("amoniaco", "Amoniaco", "Precio Amoniaco", None),
    Producto("metanol", "Metanol", "Precio Metanol", None),
]

# Para buscar un producto por su identificador o por su campo de la API
POR_ID = {producto.id: producto for producto in PRODUCTOS}
POR_CAMPO = {producto.campo_api: producto for producto in PRODUCTOS}


def precio_maximo(producto: Producto) -> float:
    """Por encima de este precio también es un error de tecleo (por ejemplo, 14,59 €/l)."""
    # Por litro nada pasa de 5 €. Por kilo el tope es 40 €, porque el hidrógeno llega a 25 €
    return 5.0 if producto.unidad == LITRO else 40.0
