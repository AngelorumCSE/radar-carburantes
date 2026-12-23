"""Junta la API (src/carburantes/api.py) y la web del mapa (web/) en una sola aplicación.

Es el punto de entrada en Vercel y en Docker. Las direcciones que tienen una ruta, como
/api/v1/estado, las atiende la API, y las demás devuelven los archivos de la web, que antes
hay que compilar con «npm run build» (Vercel y Docker lo hacen solos).

La configuración de Vercel está en vercel.json, que al ser JSON no admite comentarios.
«buildCommand» compila la web. «regions» pone la API en Fráncfort (fra1), dentro de la UE, que
es desde donde el Ministerio acepta conexiones. Y con «ignoreCommand» no se vuelve a desplegar
si el último commit no toca ni la web ni la API, como pasa con el que hace el ETL cada día.

En Vercel no se pueden subir archivos de credenciales, así que la clave de la cuenta de
servicio de BigQuery, que solo puede leer, llega en la variable GOOGLE_CREDENTIALS_JSON y se
escribe en /tmp, la única carpeta en la que se puede escribir allí.
"""

import os
import sys
from pathlib import Path

RAIZ = Path(__file__).parent
sys.path.insert(0, str(RAIZ / "src"))  # el paquete carburantes está en src/

if os.environ.get("GOOGLE_CREDENTIALS_JSON"):
    clave = Path("/tmp/bigquery.json")
    clave.write_text(os.environ["GOOGLE_CREDENTIALS_JSON"])
    clave.chmod(0o600)
    os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = str(clave)

from carburantes.api import app  # noqa: E402 (después de preparar las credenciales)

app.frontend("/", directory=RAIZ / "web" / "dist")
