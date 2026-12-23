// Lo que se puede elegir: carburante, radio, orden, marcas y dónde buscar.

import { useState } from 'react'
import { CARBURANTES } from '../carburantes.js'

// La primera es la que sale al abrir la web
export const CIUDADES = [
  { nombre: 'Madrid', lat: 40.4168, lon: -3.7038 },
  { nombre: 'Barcelona', lat: 41.3874, lon: 2.1686 },
  { nombre: 'Valencia', lat: 39.4699, lon: -0.3763 },
  { nombre: 'Sevilla', lat: 37.3891, lon: -5.9845 },
  { nombre: 'Málaga', lat: 36.7213, lon: -4.4214 },
  { nombre: 'Zaragoza', lat: 41.6488, lon: -0.8891 },
  { nombre: 'Bilbao', lat: 43.263, lon: -2.935 }
]
const RADIOS_KM = [2, 5, 10, 20, 50]

export default function Filtros({ filtros, setFiltros, punto, setPunto }) {
  const [avisoUbicacion, setAvisoUbicacion] = useState('')

  // Cambia un filtro sin tocar los demás
  function cambiar(campo, valor) {
    setFiltros({ ...filtros, [campo]: valor })
  }

  // Pide la ubicación al navegador y, si el usuario da permiso, busca alrededor
  function usarMiUbicacion() {
    setAvisoUbicacion('Buscando tu ubicación…')
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        setAvisoUbicacion('')
        setPunto({ nombre: 'tu ubicación', lat: coords.latitude, lon: coords.longitude })
      },
      () => setAvisoUbicacion('No se ha podido usar tu ubicación. Elige una ciudad o pulsa en el mapa.'),
      { timeout: 10000 }
    )
  }

  return (
    <section className="tarjeta" aria-label="Filtros">
      <div className="filtros">
        <label>
          Carburante
          <select value={filtros.carburante} onChange={(e) => cambiar('carburante', e.target.value)}>
            {CARBURANTES.map((c) => (
              <option key={c.id} value={c.id}>
                {c.nombre}
              </option>
            ))}
          </select>
        </label>
        <label>
          Radio
          <select value={filtros.km} onChange={(e) => cambiar('km', Number(e.target.value))}>
            {RADIOS_KM.map((km) => (
              <option key={km} value={km}>
                {km} km
              </option>
            ))}
          </select>
        </label>
        <label>
          Ordenar por
          <select value={filtros.orden} onChange={(e) => cambiar('orden', e.target.value)}>
            <option value="precio">Precio</option>
            <option value="distancia">Distancia</option>
          </select>
        </label>
        <label>
          Solo estas marcas
          <input
            value={filtros.soloEstas}
            onChange={(e) => cambiar('soloEstas', e.target.value)}
            placeholder="Repsol, BP"
          />
        </label>
        <label>
          Sin estas marcas
          <input value={filtros.sinEstas} onChange={(e) => cambiar('sinEstas', e.target.value)} placeholder="Shell" />
        </label>
      </div>

      <div className="lugares">
        <button type="button" className="boton" onClick={usarMiUbicacion}>
          Usar mi ubicación
        </button>
        {CIUDADES.map((ciudad) => (
          <button
            key={ciudad.nombre}
            type="button"
            className="boton"
            aria-pressed={ciudad.nombre === punto.nombre}
            onClick={() => setPunto(ciudad)}
          >
            {ciudad.nombre}
          </button>
        ))}
        <span className="nota">{avisoUbicacion || 'También puedes pulsar en cualquier punto del mapa.'}</span>
      </div>
    </section>
  )
}
