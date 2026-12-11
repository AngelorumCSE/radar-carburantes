"""Paquete con toda la lógica del ETL de precios de carburantes.

El DAG de Airflow (dags/) y la API en Flask (api.py) se limitan a llamar a estas funciones.
Por eso casi todo se puede probar sin tener Airflow en marcha.
"""

__version__ = "1.0.0"
