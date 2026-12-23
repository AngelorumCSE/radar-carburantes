// Gráfica de líneas dibujada con SVG: el precio de la gasolinera y, a trazos, la media de su
// provincia. Al pasar el ratón salen los dos precios de ese día.
//
// Dibujarla es convertir cada precio en un punto de la pantalla. De eso se encargan x(), que
// reparte los días de izquierda a derecha, e y(), que pone los precios altos arriba.

import { useEffect, useRef, useState } from 'react'
import { preciosDelEje } from '../calculos.js'
import { formatearFechaCorta, formatearPrecio } from '../formato.js'

// Medidas en píxeles. Alrededor de las líneas queda sitio para los números y las fechas
const ALTO = 220
const ARRIBA = 10
const ABAJO = ALTO - 24
const IZQUIERDA = 46
const MARGEN_DERECHO = 14

export default function Grafica({ dias, provincia }) {
  const caja = useRef(null)
  const [ancho, setAncho] = useState(600)
  const [senalado, setSenalado] = useState(null) // el día que señala el ratón: 0 es el primero

  // La gráfica ocupa todo el ancho que haya, y se vuelve a medir si la ventana cambia
  useEffect(() => {
    const observador = new ResizeObserver(([entrada]) => setAncho(entrada.contentRect.width))
    observador.observe(caja.current)
    return () => observador.disconnect()
  }, [])

  const ultimo = dias.length - 1
  const derecha = ancho - MARGEN_DERECHO
  const precios = dias.flatMap((d) => [d.precio, d.precio_provincia])
  const eje = preciosDelEje(Math.min(...precios), Math.max(...precios))
  const minimo = eje[0]
  const maximo = eje.at(-1)

  const x = (i) => IZQUIERDA + (i / ultimo) * (derecha - IZQUIERDA)
  const y = (precio) => ABAJO - ((precio - minimo) / (maximo - minimo)) * (ABAJO - ARRIBA)
  // Los puntos de una línea, como los pide SVG: '46,120 60,118 74,121'
  const puntos = (campo) => dias.map((d, i) => `${x(i)},${y(d[campo])}`).join(' ')

  // Lo contrario de x(): del sitio del ratón al día más cercano
  function senalar(evento) {
    const raton = evento.clientX - caja.current.getBoundingClientRect().left
    const i = Math.round(((raton - IZQUIERDA) / (derecha - IZQUIERDA)) * ultimo)
    setSenalado(Math.min(Math.max(i, 0), ultimo)) // sin salirse del primero ni del último
  }

  const marcado = senalado ?? ultimo // si no hay ratón, el punto está en el último día
  const dia = dias[marcado]

  return (
    <div className="grafica">
      <p className="leyenda nota">
        <span className="linea-precio" /> Esta gasolinera <span className="linea-media" /> Media de {provincia}
      </p>
      <div ref={caja} className="grafica-caja" onPointerMove={senalar} onPointerLeave={() => setSenalado(null)}>
        <svg width={ancho} height={ALTO} role="img" aria-label="Precio de cada día. Los números están en la tabla.">
          {eje.map((precio) => (
            <g key={precio}>
              <line x1={IZQUIERDA} x2={derecha} y1={y(precio)} y2={y(precio)} className="guia" />
              <text x={IZQUIERDA - 8} y={y(precio) + 4} textAnchor="end">
                {formatearPrecio(precio)}
              </text>
            </g>
          ))}
          <text x={IZQUIERDA} y={ALTO - 6}>
            {formatearFechaCorta(dias[0].fecha)}
          </text>
          <text x={derecha} y={ALTO - 6} textAnchor="end">
            {formatearFechaCorta(dias[ultimo].fecha)}
          </text>

          {senalado !== null && <line x1={x(marcado)} x2={x(marcado)} y1={ARRIBA} y2={ABAJO} className="cursor" />}
          <polyline points={puntos('precio_provincia')} className="trazo-media" />
          <polyline points={puntos('precio')} className="trazo-precio" />
          <circle cx={x(marcado)} cy={y(dia.precio)} r="5" className="punto" />
        </svg>

        {senalado !== null && (
          // En la mitad derecha el globo sale a la izquierda del ratón, para que no se corte
          <div
            className="globo"
            style={marcado > ultimo / 2 ? { right: ancho - x(marcado) + 12 } : { left: x(marcado) + 12 }}
          >
            {formatearFechaCorta(dia.fecha)}
            <span>
              <i className="linea-precio" /> <strong>{formatearPrecio(dia.precio)}</strong>
            </span>
            <span>
              <i className="linea-media" /> <strong>{formatearPrecio(dia.precio_provincia)}</strong>
            </span>
          </div>
        )}
      </div>
    </div>
  )
}
