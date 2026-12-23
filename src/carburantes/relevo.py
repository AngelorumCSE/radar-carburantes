"""Relevo hacia la API del Ministerio, para que el ETL pueda descargar desde fuera de la UE.

El servidor del Ministerio solo acepta conexiones desde países de la Unión Europea, y los
servidores de GitHub Actions, donde se ejecuta el ETL de cada día, están en Estados Unidos.
La API de este proyecto está publicada en Fráncfort, así que el ETL descarga a través de ella:

    ETL (GitHub Actions, EE. UU.) -> /ministerio/... (Vercel, Fráncfort) -> Ministerio

El relevo solo atiende al ETL, para no convertirse en un proxy abierto. Cada petición trae un
token de identidad firmado por Google, que GitHub consigue sin claves gracias a Workload
Identity Federation (ver .github/workflows/etl-diario.yml). Aquí se comprueba la firma y que
el token es de la cuenta de servicio del ETL, la de la variable RELEVO_CUENTA. Si esa
variable no existe, el relevo está apagado.

La respuesta sale comprimida con gzip porque el listado de un día ocupa unos 12 MB y Vercel
no deja devolver más de 4,5 MB. Comprimido se queda en menos de 1 MB, y requests lo
descomprime solo al recibirlo.
"""

import gzip
from typing import Annotated

import requests
from fastapi import APIRouter, Depends, Header, HTTPException, Response
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request as PeticionGoogle
from google.oauth2 import id_token

from carburantes.config import AUDIENCIA_RELEVO, URL_API_MINISTERIO, Ajustes
from carburantes.extraccion import CABECERAS


def comprobar_que_es_el_etl(
    ajustes: Annotated[Ajustes, Depends(Ajustes.desde_entorno)],
    authorization: Annotated[str, Header()] = "",
) -> None:
    """Corta la petición con un 403 si no trae un token de Google de la cuenta del ETL."""
    token = authorization.removeprefix("Bearer ")
    if not ajustes.relevo_cuenta or not token:
        raise HTTPException(403, "Este relevo solo atiende al ETL del proyecto")
    try:
        # Comprueba la firma con las claves públicas de Google, la caducidad y la audiencia
        datos = id_token.verify_oauth2_token(token, PeticionGoogle(), audience=AUDIENCIA_RELEVO)
    except (ValueError, GoogleAuthError) as error:
        raise HTTPException(403, "No se ha podido validar el token") from error
    if datos.get("email") != ajustes.relevo_cuenta or not datos.get("email_verified"):
        raise HTTPException(403, "El token no es de la cuenta del ETL")


# FastAPI hace la comprobación antes de entrar en la ruta. No sale en /docs, porque solo la
# usa el ETL
relevo = APIRouter(
    prefix="/ministerio",
    dependencies=[Depends(comprobar_que_es_el_etl)],
    include_in_schema=False,
)


@relevo.get("/{ruta:path}")
def ministerio(ruta: str) -> Response:
    """Pide al Ministerio la misma ruta y devuelve su respuesta tal cual, comprimida."""
    try:
        # Espera menos que el ETL (120 s), para que al ETL le llegue este error y no el suyo
        respuesta = requests.get(f"{URL_API_MINISTERIO}/{ruta}", headers=CABECERAS, timeout=100)
    except requests.RequestException as error:
        raise HTTPException(502, f"El Ministerio no responde: {error}") from error
    return Response(
        content=gzip.compress(respuesta.content),
        status_code=respuesta.status_code,
        headers={
            "Content-Type": respuesta.headers.get("Content-Type", "application/json"),
            "Content-Encoding": "gzip",
        },
    )
