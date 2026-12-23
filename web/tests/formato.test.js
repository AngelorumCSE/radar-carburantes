// Pruebas de los textos que enseña la web (src/formato.js).
import assert from 'node:assert/strict'
import { test } from 'node:test'
import {
  contarGasolineras,
  formatearCentimos,
  formatearDireccion,
  formatearDistancia,
  formatearFecha,
  formatearPrecio
} from '../src/formato.js'

test('los precios llevan coma y tres decimales', () => {
  assert.equal(formatearPrecio(1.3), '1,300')
})

test('los céntimos van sin signo, y en singular si es uno', () => {
  assert.equal(formatearCentimos(-0.082), '8,2 céntimos')
  assert.equal(formatearCentimos(0.01), '1 céntimo')
})

test('menos de un kilómetro va en metros', () => {
  assert.equal(formatearDistancia(0.35), '350 m')
  assert.equal(formatearDistancia(4.27), '4,3 km')
})

test('la dirección no acaba en dos comas', () => {
  assert.equal(formatearDireccion({ direccion: 'CALLE LARIOS,', municipio: 'Málaga' }), 'CALLE LARIOS, Málaga')
})

test('la fecha no cambia de día aunque el ordenador esté en otra zona horaria', () => {
  assert.equal(formatearFecha('2026-12-22'), '22 de diciembre')
})

test('una gasolinera, dos gasolineras', () => {
  assert.equal(contarGasolineras(1), '1 gasolinera')
  assert.equal(contarGasolineras(2), '2 gasolineras')
})
