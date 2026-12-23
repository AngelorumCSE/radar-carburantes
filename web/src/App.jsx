// La página completa. Aquí se guarda lo que elige el usuario y lo que responde la API, y cada
// componente recibe solo lo que necesita:
//
//   Filtros    carburante, radio, orden, marcas y punto de búsqueda
//   Resumen    las cuatro cifras de arriba
//   Mapa       las gasolineras con su precio
//   Historico  el precio de la gasolinera elegida, día a día
//   Lista      las gasolineras con su dirección y su horario

import { useEffect, useState } from 'react'
import Filtros, { CIUDADES } from './componentes/Filtros.jsx'
import Historico from './componentes/Historico.jsx'
import Lista from './componentes/Lista.jsx'
import Mapa from './componentes/Mapa.jsx'
import Resumen from './componentes/Resumen.jsx'
import { pedirGasolineras } from './api.js'
import { filtrarPorMarca, ordenar, resumir } from './calculos.js'
import { buscarCarburante } from './carburantes.js'
import { contarGasolineras, formatearFecha } from './formato.js'

const CUANTAS_SE_VEN = 20 // gasolineras que caben en el mapa y en la lista sin agobiar

export default function App() {
  const [filtros, setFiltros] = useState({
    carburante: 'gasolina_95_e5',
    km: 5,
    orden: 'precio',
    soloEstas: '',
    sinEstas: ''
  })
  const [punto, setPunto] = useState(CIUDADES[0]) // { nombre, lat, lon }
  const [datos, setDatos] = useState(null) // la última respuesta de la API
  const [cargando, setCargando] = useState(true)
  const [error, setError] = useState('')
  const [idElegida, setIdElegida] = useState(null)

  // Pide las gasolineras al abrir la web y cada vez que cambian el punto, el radio o el
  // carburante. El orden y las marcas no están aquí porque se aplican sin volver a preguntar.
  const { carburante, km } = filtros
  useEffect(() => {
    let vigente = true // pasa a false si se elige otra cosa antes de que llegue la respuesta
    setCargando(true)
    setError('')
    pedirGasolineras(punto, km, carburante)
      .then((respuesta) => vigente && setDatos({ ...respuesta, punto, km, carburante }))
      .catch((e) => vigente && setError(e.message))
      .finally(() => vigente && setCargando(false))
    return () => {
      vigente = false
    }
  }, [punto, km, carburante])

  const encontradas = datos ? filtrarPorMarca(datos.gasolineras, filtros.soloEstas, filtros.sinEstas) : []
  const ordenadas = ordenar(encontradas, filtros.orden)
  const visibles = ordenadas.slice(0, CUANTAS_SE_VEN)
  const resumen = resumir(encontradas)
  // Mientras no se elige ninguna, o si la elegida ya no sale, se enseña la más barata
  const elegida = encontradas.find((g) => g.ideess === idElegida) ?? resumen?.masBarata

  // La lista está debajo del histórico, y sin este salto no siempre se vería cambiar
  function elegirEnLaLista(id) {
    setIdElegida(id)
    document.getElementById('historico').scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }

  return (
    <div className="pagina">
      <header className="cabecera">
        <svg className="logo" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M6 19V6.5A1.5 1.5 0 0 1 7.5 5h5A1.5 1.5 0 0 1 14 6.5V19M5 19h10M8 9h4" />
          <path d="M14 11h1a1.5 1.5 0 0 1 1.5 1.5v3a1.25 1.25 0 0 0 2.5 0V9l-2-2" />
        </svg>
        <div>
          <h1>Radar de carburantes</h1>
          <p>La gasolinera más barata cerca de ti y cómo ha cambiado su precio día a día.</p>
        </div>
        {datos?.fecha && (
          <p className="fecha">
            Precios del <strong>{formatearFecha(datos.fecha)}</strong>
            <br />
            Se actualizan cada mañana con los del día anterior
          </p>
        )}
      </header>

      <Filtros filtros={filtros} setFiltros={setFiltros} punto={punto} setPunto={setPunto} />

      {error && (
        <p className="aviso" role="alert">
          {error}
        </p>
      )}
      {!datos && cargando && <p className="vacio">Buscando gasolineras…</p>}

      {datos && (
        // Mientras llega una búsqueda nueva, la anterior se queda en pantalla más clara
        <main className={cargando ? 'cargando' : ''} aria-busy={cargando}>
          <h2 className="titulo">
            {buscarCarburante(datos.carburante).nombre} a menos de {datos.km} km de {datos.punto.nombre}:{' '}
            {contarGasolineras(encontradas.length)}
          </h2>
          {resumen ? (
            <Resumen resumen={resumen} carburante={buscarCarburante(datos.carburante)} />
          ) : (
            <p className="vacio">Prueba con un radio más grande, otro carburante u otras marcas.</p>
          )}

          <div className="columnas">
            <Mapa
              punto={datos.punto}
              km={datos.km}
              gasolineras={visibles}
              masBarata={resumen?.masBarata}
              elegida={elegida}
              alElegir={setIdElegida}
              alElegirPunto={setPunto}
            />
            {elegida && <Historico gasolinera={elegida} carburante={datos.carburante} fecha={datos.fecha} />}
          </div>
          {resumen && (
            <Lista
              gasolineras={visibles}
              total={encontradas.length}
              orden={filtros.orden}
              resumen={resumen}
              elegida={elegida}
              alElegir={elegirEnLaLista}
            />
          )}
        </main>
      )}

      <footer className="pie">
        Datos del{' '}
        <a href="https://geoportalgasolineras.es/" target="_blank" rel="noreferrer">
          Geoportal de Gasolineras
        </a>{' '}
        (Ministerio para la Transición Ecológica). Puedes usarlos desde la <a href="/docs">API</a> y ver cómo está
        hecho en{' '}
        <a href="https://github.com/AngelorumCSE/radar-carburantes" target="_blank" rel="noreferrer">
          GitHub
        </a>
        .
      </footer>
    </div>
  )
}
