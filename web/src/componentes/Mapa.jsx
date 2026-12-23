// El mapa: cada gasolinera es una etiqueta con su precio. La más barata va en verde y la que se
// elige, en azul y más grande.
//
// El mapa lo dibuja Leaflet con las imágenes de OpenStreetMap. react-leaflet permite escribirlo
// con componentes de React, como <Marker> o <Circle>.

import { useEffect } from 'react'
import L from 'leaflet'
import { Circle, CircleMarker, MapContainer, Marker, TileLayer, Tooltip, useMap, useMapEvents } from 'react-leaflet'
import 'leaflet/dist/leaflet.css'
import { formatearDistancia, formatearPrecio } from '../formato.js'

// Etiqueta con el precio. En Leaflet, un marcador se dibuja con un trozo de HTML
function etiqueta(precio, clases) {
  return L.divIcon({
    className: '', // sin esto, Leaflet le pone un cuadrado blanco detrás
    html: `<span class="etiqueta ${clases}">${formatearPrecio(precio)}</span>`,
    iconSize: [0, 0] // el tamaño lo pone el CSS
  })
}

// No dibuja nada. Ajusta el mapa al círculo de búsqueda cuando cambia, y al pulsar en un sitio
// busca desde allí. Va aparte porque useMap solo funciona dentro de <MapContainer>.
function Controles({ punto, km, alElegirPunto }) {
  const mapa = useMap()
  useEffect(() => {
    // Un cuadrado con el punto en el centro y el doble del radio de lado, en metros
    mapa.fitBounds(L.latLng(punto.lat, punto.lon).toBounds(km * 2000))
  }, [mapa, punto, km])
  useMapEvents({
    click: ({ latlng }) => alElegirPunto({ nombre: 'ese punto', lat: latlng.lat, lon: latlng.lng })
  })
  return null
}

export default function Mapa({ punto, km, gasolineras, masBarata, elegida, alElegir, alElegirPunto }) {
  const centro = [punto.lat, punto.lon]

  // La elegida puede no estar entre las que se ven si se ha cambiado el orden
  const enElMapa = elegida && !gasolineras.includes(elegida) ? [...gasolineras, elegida] : gasolineras

  return (
    <MapContainer center={centro} zoom={12} zoomSnap={0.25} scrollWheelZoom={false} className="mapa">
      <TileLayer
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        maxZoom={19}
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
      />
      <Controles punto={punto} km={km} alElegirPunto={alElegirPunto} />
      <Circle
        center={centro}
        radius={km * 1000}
        pathOptions={{ color: '#2563eb', weight: 1.5, dashArray: '6 6', fillOpacity: 0.04 }}
        interactive={false}
      />
      <CircleMarker
        center={centro}
        radius={7}
        pathOptions={{ color: 'white', weight: 3, fillColor: '#0f172a', fillOpacity: 1 }}
        interactive={false}
      />
      {enElMapa.map((g) => {
        const esLaElegida = g === elegida
        const esLaMasBarata = g === masBarata
        const clases = [esLaElegida && 'etiqueta-elegida', esLaMasBarata && 'etiqueta-barata'].filter(Boolean)
        return (
          <Marker
            key={g.ideess}
            position={[g.latitud, g.longitud]}
            icon={etiqueta(g.precio, clases.join(' '))}
            // Las etiquetas se tapan unas a otras: esas dos van por encima de las demás
            zIndexOffset={clases.length > 0 ? 1000 : 0}
            eventHandlers={{ click: () => alElegir(g.ideess) }}
          >
            <Tooltip direction="top" offset={[0, -14]}>
              {g.rotulo}, a {formatearDistancia(g.distancia_km)}
            </Tooltip>
          </Marker>
        )
      })}
    </MapContainer>
  )
}
