// Pruebas de los cálculos de la web (src/calculos.js), con el ejecutor de pruebas de Node.
import assert from 'node:assert/strict'
import { describe, test } from 'node:test'
import { comparar, filtrarPorMarca, ordenar, preciosDelEje, resumir } from '../src/calculos.js'

// Como las devuelve /api/v1/gasolineras/cerca, con los campos que usan estas funciones
const GASOLINERAS = [
  { ideess: 'cerca-cara', rotulo: 'REPSOL', distancia_km: 0.1, precio: 1.699 },
  { ideess: 'media', rotulo: 'BP LAS CHAPAS', distancia_km: 2.2, precio: 1.599 },
  { ideess: 'lejos-barata', rotulo: 'PLENOIL', distancia_km: 5.6, precio: 1.499 },
  { ideess: 'sin-rotulo', rotulo: null, distancia_km: 3, precio: 1.599 }
]
const ids = (gasolineras) => gasolineras.map((g) => g.ideess)

describe('filtrarPorMarca', () => {
  test('sin marcas, salen todas', () => {
    assert.equal(filtrarPorMarca(GASOLINERAS, '', '').length, 4)
  })

  test('da igual cómo se escriba, y basta con una parte del rótulo', () => {
    assert.deepEqual(ids(filtrarPorMarca(GASOLINERAS, ' repsol, bp ', '')), ['cerca-cara', 'media'])
  })

  test('quita las marcas que no se quieren', () => {
    assert.deepEqual(ids(filtrarPorMarca(GASOLINERAS, '', 'Repsol')), ['media', 'lejos-barata', 'sin-rotulo'])
  })
})

describe('ordenar', () => {
  test('por precio y, si hay empate, la más cercana primero', () => {
    assert.deepEqual(ids(ordenar(GASOLINERAS, 'precio')), ['lejos-barata', 'media', 'sin-rotulo', 'cerca-cara'])
  })

  test('por distancia', () => {
    assert.deepEqual(ids(ordenar(GASOLINERAS, 'distancia')), ['cerca-cara', 'media', 'sin-rotulo', 'lejos-barata'])
  })
})

describe('resumir', () => {
  test('la más barata, la más cercana, el precio medio y la diferencia', () => {
    const resumen = resumir(GASOLINERAS)
    assert.equal(resumen.masBarata.ideess, 'lejos-barata')
    assert.equal(resumen.masCercana.ideess, 'cerca-cara')
    assert.equal(resumen.precioMedio.toFixed(3), '1.599')
    assert.equal(resumen.diferencia.toFixed(3), '0.200')
  })

  test('sin gasolineras no hay resumen', () => {
    assert.equal(resumir([]), null)
  })
})

describe('comparar', () => {
  const dias = (precio) => [
    { precio: 1.5, precio_provincia: 1.6 },
    { precio, precio_provincia: 1.5 }
  ]

  test('compara el último día con la media de la provincia', () => {
    assert.equal(comparar(dias(1.42)).nivel, 'barata')
    assert.equal(comparar(dias(1.58)).nivel, 'cara')
    assert.equal(comparar(dias(1.505)).nivel, 'media') // medio céntimo no es nada
  })

  test('el cambio va del primer día al último', () => {
    assert.equal(comparar(dias(1.42)).cambio.toFixed(3), '-0.080')
  })
})

describe('preciosDelEje', () => {
  test('números redondos que cubren todos los precios', () => {
    assert.deepEqual(preciosDelEje(1.249, 1.483), [1.2, 1.3, 1.4, 1.5])
    assert.deepEqual(preciosDelEje(1.299, 1.303), [1.295, 1.3, 1.305])
  })

  test('si el precio no ha cambiado, la gráfica tiene al menos dos líneas', () => {
    assert.deepEqual(preciosDelEje(1.3, 1.3), [1.3, 1.305])
  })
})
