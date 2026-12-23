// El histórico de la gasolinera elegida: si es cara o barata para su provincia, cuánto ha
// cambiado y la gráfica con el precio de cada día.

import { useEffect, useState } from 'react'
import Grafica from './Grafica.jsx'
import { pedirHistorico } from '../api.js'
import { comparar } from '../calculos.js'
import { buscarCarburante } from '../carburantes.js'
import { formatearCentimos, formatearDireccion, formatearFecha, formatearPrecio } from '../formato.js'

const CHAPAS = {
  barata: { texto: 'Barata', clase: 'chapa-barata' },
  media: { texto: 'En la media', clase: '' },
  cara: { texto: 'Cara', clase: 'chapa-cara' }
}

// 'Cuesta 8,2 céntimos menos que la media de Madrid.'
function fraseDeLaMedia({ nivel, diferencia }, provincia) {
  if (nivel === 'media') return `Cuesta casi lo mismo que la media de ${provincia}.`
  return `Cuesta ${formatearCentimos(diferencia)} ${nivel === 'barata' ? 'menos' : 'más'} que la media de ${provincia}.`
}

// 'Desde el 1 de diciembre ha bajado 3 céntimos.'
function fraseDelCambio({ cambio }, desde) {
  const dia = `Desde el ${formatearFecha(desde)}`
  if (Math.abs(cambio) < 0.001) return `${dia} no ha cambiado.`
  return `${dia} ha ${cambio < 0 ? 'bajado' : 'subido'} ${formatearCentimos(cambio)}.`
}

export default function Historico({ gasolinera: g, carburante, fecha }) {
  const [dias, setDias] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let vigente = true // igual que en App.jsx: ignora la respuesta si ya se ha elegido otra
    setDias(null)
    setError('')
    pedirHistorico(g.ideess, carburante, fecha)
      .then((respuesta) => vigente && setDias(respuesta.dias))
      .catch((e) => vigente && setError(e.message))
    return () => {
      vigente = false
    }
  }, [g.ideess, carburante, fecha])

  const comparacion = dias?.length > 0 ? comparar(dias) : null
  const chapa = comparacion && CHAPAS[comparacion.nivel]

  return (
    <section id="historico" className="tarjeta historico" aria-label="Histórico de la gasolinera elegida">
      <div className="historico-titulo">
        <div>
          <h3>
            {g.rotulo} {chapa && <span className={`chapa ${chapa.clase}`}>{chapa.texto}</span>}
          </h3>
          <p className="nota">
            {formatearDireccion(g)} ·{' '}
            <a
              href={`https://www.google.com/maps/dir/?api=1&destination=${g.latitud},${g.longitud}`}
              target="_blank"
              rel="noreferrer"
            >
              Cómo llegar
            </a>
          </p>
        </div>
        <strong className="cifra-valor">
          {formatearPrecio(g.precio)} €/{buscarCarburante(carburante).unidad}
        </strong>
      </div>

      {error && <p className="aviso">{error}</p>}
      {!dias && !error && <p className="nota">Buscando sus precios de los últimos 30 días…</p>}
      {dias?.length === 0 && <p className="nota">Todavía no hay histórico de esta gasolinera.</p>}
      {comparacion && (
        <>
          <p>
            {fraseDeLaMedia(comparacion, g.provincia)} {fraseDelCambio(comparacion, dias[0].fecha)}
          </p>
          {dias.length > 1 && <Grafica dias={dias} provincia={g.provincia} />}
          <details>
            <summary>Ver los precios en una tabla</summary>
            <table>
              <thead>
                <tr>
                  <th>Día</th>
                  <th>Esta gasolinera</th>
                  <th>Media de {g.provincia}</th>
                </tr>
              </thead>
              <tbody>
                {dias.toReversed().map((d) => (
                  <tr key={d.fecha}>
                    <td>{formatearFecha(d.fecha)}</td>
                    <td>{formatearPrecio(d.precio)}</td>
                    <td>{formatearPrecio(d.precio_provincia)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
        </>
      )}
    </section>
  )
}
