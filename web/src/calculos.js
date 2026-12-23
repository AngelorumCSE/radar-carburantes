// Cálculos que hace la web con lo que devuelve la API. Son funciones que no tocan la
// pantalla, y por eso se prueban sin navegador (tests/calculos.test.js).

// 'Repsol, bp' -> ['REPSOL', 'BP']
function leerMarcas(texto) {
  return texto
    .split(',')
    .map((marca) => marca.trim().toUpperCase())
    .filter((marca) => marca !== '')
}

// Se queda con las gasolineras de unas marcas y quita las de otras. Basta con que el rótulo
// contenga la marca: 'BP' vale para 'BP LAS CHAPAS'.
export function filtrarPorMarca(gasolineras, soloEstas, sinEstas) {
  const incluir = leerMarcas(soloEstas)
  const quitar = leerMarcas(sinEstas)
  return gasolineras.filter((g) => {
    const rotulo = (g.rotulo ?? '').toUpperCase()
    if (quitar.some((marca) => rotulo.includes(marca))) return false
    return incluir.length === 0 || incluir.some((marca) => rotulo.includes(marca))
  })
}

// Ordena por 'precio' (si hay empate, la más cercana primero) o por 'distancia'.
export function ordenar(gasolineras, orden) {
  const porDistancia = (a, b) => a.distancia_km - b.distancia_km
  const porPrecio = (a, b) => a.precio - b.precio || porDistancia(a, b)
  return [...gasolineras].sort(orden === 'precio' ? porPrecio : porDistancia)
}

// La más barata, la más cercana, el precio medio y la diferencia entre la más cara y la más
// barata. Sin gasolineras no hay resumen (null).
export function resumir(gasolineras) {
  if (gasolineras.length === 0) return null
  const porPrecio = ordenar(gasolineras, 'precio')
  const suma = gasolineras.reduce((total, g) => total + g.precio, 0)
  return {
    masBarata: porPrecio[0],
    masCercana: ordenar(gasolineras, 'distancia')[0],
    precioMedio: suma / gasolineras.length,
    diferencia: porPrecio.at(-1).precio - porPrecio[0].precio
  }
}

// Compara el último precio de una gasolinera con la media de su provincia ese día. Por menos
// de un céntimo no se considera ni barata ni cara.
export function comparar(dias) {
  const ultimo = dias.at(-1)
  const diferencia = ultimo.precio - ultimo.precio_provincia
  let nivel = 'media'
  if (diferencia <= -0.01) nivel = 'barata'
  if (diferencia >= 0.01) nivel = 'cara'
  return { nivel, diferencia, cambio: ultimo.precio - dias[0].precio }
}

// Los precios que se escriben en el eje de la gráfica: números redondos que van desde un poco
// por debajo del mínimo hasta un poco por encima del máximo. De 1,249 a 1,483 salen 1,2, 1,3,
// 1,4 y 1,5.
export function preciosDelEje(minimo, maximo) {
  // Se calcula en milésimas de euro, que son números enteros, para no arrastrar decimales
  const desde = Math.round(minimo * 1000)
  const hasta = Math.max(Math.round(maximo * 1000), desde + 1) // +1 por si el precio no cambia
  // El primer salto con el que bastan tres pasos para ir de un precio al otro
  const salto = [5, 10, 20, 50, 100, 200, 500, 1000, 10000].find((s) => s * 3 >= hasta - desde)

  const precios = []
  for (let precio = Math.floor(desde / salto) * salto; precio < hasta + salto; precio += salto) {
    precios.push(precio / 1000)
  }
  return precios
}
