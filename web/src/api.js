// Peticiones a la API. Si algo falla, lanzan un Error con un mensaje para enseñar en pantalla.

async function pedir(ruta, parametros) {
  let respuesta
  try {
    respuesta = await fetch(`/api/v1/${ruta}?${new URLSearchParams(parametros)}`)
  } catch {
    throw new Error('No se ha podido conectar. Comprueba tu conexión a Internet.')
  }
  // 422 es que un parámetro no vale. Todos salen de un desplegable menos el punto del mapa
  if (respuesta.status === 422) throw new Error('Ese punto está fuera de España. Prueba con otro.')
  if (!respuesta.ok) throw new Error('No se han podido pedir los precios. Prueba dentro de un rato.')
  return respuesta.json()
}

// Las gasolineras a menos de km kilómetros de un punto: { fecha, gasolineras }
export function pedirGasolineras(punto, km, producto) {
  return pedir('gasolineras/cerca', { lat: punto.lat, lon: punto.lon, km, producto, limite: 1000 })
}

// El precio de una gasolinera en los 30 días que terminan en «hasta», junto a la media de su
// provincia: { dias: [{ fecha, precio, precio_provincia }] }
export function pedirHistorico(ideess, producto, hasta) {
  return pedir(`gasolineras/${ideess}/evolucion`, { producto, hasta })
}
