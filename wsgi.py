"""Punto de entrada de la API en Vercel, donde está publicada la demo.

Vercel busca un archivo wsgi.py con una variable «app» y lo sirve como una función serverless.
En local y en Docker no se usa: allí la API arranca con gunicorn (ver docker/api.Dockerfile).

La configuración está en vercel.json, que al ser JSON no admite comentarios. Tiene dos cosas.
«regions» pone la función en Fráncfort (fra1), dentro de la UE, que es desde donde el
Ministerio acepta conexiones. E «ignoreCommand» evita despliegues inútiles: si el último commit
no toca el código de la API, como pasa con el commit diario de la insignia, Vercel no vuelve
a desplegar.

En Vercel no se pueden subir archivos de credenciales, así que la clave de la cuenta de
servicio de BigQuery, que solo puede leer, llega en la variable GOOGLE_CREDENTIALS_JSON y se
escribe en /tmp, la única carpeta en la que se puede escribir allí.
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))  # el paquete carburantes está en src/

if os.environ.get("GOOGLE_CREDENTIALS_JSON"):
    clave = Path("/tmp/bigquery.json")
    clave.write_text(os.environ["GOOGLE_CREDENTIALS_JSON"])
    clave.chmod(0o600)
    os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = str(clave)

from carburantes.api import create_app  # noqa: E402 (después de preparar las credenciales)

app = create_app()
