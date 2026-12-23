// La lista de gasolineras. Al pulsar una, el mapa la marca y sale su histórico.

import { contarGasolineras, formatearDireccion, formatearDistancia, formatearPrecio } from '../formato.js'

function Gasolinera({ gasolinera: g, esLaMasBarata, esLaMasCercana, esLaElegida, alElegir }) {
  return (
    <li>
      <button type="button" className="gasolinera" aria-pressed={esLaElegida} onClick={() => alElegir(g.ideess)}>
        <span className="gasolinera-datos">
          <strong>{g.rotulo}</strong>
          {esLaMasBarata && <span className="chapa chapa-barata">La más barata</span>}
          {esLaMasCercana && <span className="chapa">La más cercana</span>}
          <span className="nota">{formatearDireccion(g)}</span>
          {g.horario && <span className="nota">{g.horario}</span>}
        </span>
        <span className="gasolinera-precio">
          <strong>{formatearPrecio(g.precio)}</strong>
          <span className="nota">{formatearDistancia(g.distancia_km)}</span>
        </span>
      </button>
    </li>
  )
}

export default function Lista({ gasolineras, total, orden, resumen, elegida, alElegir }) {
  const primero = orden === 'precio' ? 'primero las más baratas' : 'primero las más cercanas'
  const cuantas = gasolineras.length < total ? `Las ${gasolineras.length} primeras de ${total}` : contarGasolineras(total)

  return (
    <section className="tarjeta lista" aria-label="Lista de gasolineras">
      <p className="nota">
        {cuantas}, {primero}
      </p>
      <ul>
        {gasolineras.map((g) => (
          <Gasolinera
            key={g.ideess}
            gasolinera={g}
            esLaMasBarata={g === resumen.masBarata}
            esLaMasCercana={g === resumen.masCercana}
            esLaElegida={g === elegida}
            alElegir={alElegir}
          />
        ))}
      </ul>
    </section>
  )
}
