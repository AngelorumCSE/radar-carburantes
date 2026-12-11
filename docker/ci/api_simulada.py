"""API del Ministerio simulada, para probar el DAG de principio a fin en la CI.

Responde a /PreciosCarburantes/EstacionesTerrestresHist/{dd-mm-aaaa} con la respuesta de
ejemplo de tests/datos (8 gasolineras) y la fecha pedida. Así la CI no depende de que la
API de verdad esté disponible.
"""

import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

EJEMPLO = Path("/datos/hist_10-12-2026.json")
RUTA = re.compile(r"^/PreciosCarburantes/EstacionesTerrestresHist/(\d{2})-(\d{2})-(\d{4})$")


class ApiSimulada(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 (nombre que exige http.server)
        coincidencia = RUTA.match(self.path)
        if not coincidencia:
            self.send_error(404)
            return
        dia, mes, anio = coincidencia.groups()
        datos = json.loads(EJEMPLO.read_text(encoding="utf-8"))
        datos["Fecha"] = f"{dia}/{mes}/{anio} 0:00:00"
        cuerpo = json.dumps(datos, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html")  # como hace a veces la API de verdad
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), ApiSimulada).serve_forever()
