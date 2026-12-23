// Las cuatro cifras de la búsqueda.

import { formatearDistancia, formatearEuros, formatearPrecio } from '../formato.js'

function Cifra({ titulo, valor, nota }) {
  return (
    <div className="cifra">
      <div className="nota">{titulo}</div>
      <div className="cifra-valor">{valor}</div>
      <div className="nota cortar">{nota}</div>
    </div>
  )
}

export default function Resumen({ resumen, carburante }) {
  const { masBarata, masCercana, precioMedio, diferencia } = resumen
  // Un depósito normal: 50 litros o, si es de gas, unos 15 kilos
  const deposito = carburante.unidad === 'l' ? { cantidad: 50, texto: '50 litros' } : { cantidad: 15, texto: '15 kilos' }

  return (
    <div className="resumen">
      <Cifra
        titulo="La más barata"
        valor={`${formatearPrecio(masBarata.precio)} €/${carburante.unidad}`}
        nota={`${masBarata.rotulo}, a ${formatearDistancia(masBarata.distancia_km)}`}
      />
      <Cifra
        titulo="La más cercana"
        valor={formatearDistancia(masCercana.distancia_km)}
        nota={`${masCercana.rotulo}, a ${formatearPrecio(masCercana.precio)} €/${carburante.unidad}`}
      />
      <Cifra titulo="Precio medio" valor={`${formatearPrecio(precioMedio)} €/${carburante.unidad}`} nota="en esta zona" />
      <Cifra
        titulo={`Ahorro en ${deposito.texto}`}
        valor={formatearEuros(diferencia * deposito.cantidad)}
        nota="entre la más cara y la más barata"
      />
    </div>
  )
}
