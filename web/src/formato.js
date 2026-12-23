// Precios, distancias y fechas escritos como en España.

const PRECIO = new Intl.NumberFormat('es-ES', { minimumFractionDigits: 3 })
const UN_DECIMAL = new Intl.NumberFormat('es-ES', { maximumFractionDigits: 1 })
const EUROS = new Intl.NumberFormat('es-ES', { style: 'currency', currency: 'EUR' })
// En UTC, porque «2026-12-22» son las 0:00 en UTC y en Canarias o en América sería otro día
const FECHA = new Intl.DateTimeFormat('es-ES', { day: 'numeric', month: 'long', timeZone: 'UTC' })
const FECHA_CORTA = new Intl.DateTimeFormat('es-ES', { day: 'numeric', month: 'short', timeZone: 'UTC' })

// 1.299 -> '1,299'
export function formatearPrecio(precio) {
  return PRECIO.format(precio)
}

// 11.5 -> '11,50 €'
export function formatearEuros(cantidad) {
  return EUROS.format(cantidad)
}

// -0.082 -> '8,2 céntimos'. Sin signo, porque la frase ya dice si son de más o de menos
export function formatearCentimos(euros) {
  const texto = UN_DECIMAL.format(Math.abs(euros) * 100)
  return `${texto} ${texto === '1' ? 'céntimo' : 'céntimos'}`
}

// 0.35 -> '350 m'; 4.27 -> '4,3 km'
export function formatearDistancia(km) {
  return km < 1 ? `${Math.round(km * 1000)} m` : `${UN_DECIMAL.format(km)} km`
}

// 'CALLE LARIOS, 1, Málaga'. Algunas direcciones del Ministerio acaban en coma y se le quita.
export function formatearDireccion({ direccion, municipio }) {
  return `${(direccion ?? '').replace(/[, ]+$/, '')}, ${municipio}`
}

// '2026-12-22' -> '22 de diciembre'
export function formatearFecha(fecha) {
  return FECHA.format(new Date(fecha))
}

// '2026-12-22' -> '22 dic'
export function formatearFechaCorta(fecha) {
  return FECHA_CORTA.format(new Date(fecha))
}

// 1 -> '1 gasolinera'; 57 -> '57 gasolineras'
export function contarGasolineras(cuantas) {
  return `${cuantas} ${cuantas === 1 ? 'gasolinera' : 'gasolineras'}`
}
