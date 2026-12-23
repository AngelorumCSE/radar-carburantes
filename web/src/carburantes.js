// Carburantes que se pueden elegir en la web, con el mismo id que usa la API. Hay más en
// /api/v1/productos, pero casi ninguna gasolinera los vende.
export const CARBURANTES = [
  { id: 'gasolina_95_e5', nombre: 'Gasolina 95', unidad: 'l' },
  { id: 'gasolina_98_e5', nombre: 'Gasolina 98', unidad: 'l' },
  { id: 'gasoleo_a', nombre: 'Gasóleo A (diésel)', unidad: 'l' },
  { id: 'gasoleo_premium', nombre: 'Gasóleo Premium', unidad: 'l' },
  { id: 'gasoleo_b', nombre: 'Gasóleo B (agrícola)', unidad: 'l' },
  { id: 'glp', nombre: 'GLP (autogás)', unidad: 'l' },
  { id: 'gnc', nombre: 'Gas natural comprimido', unidad: 'kg' }, // el gas natural va por kilos
  { id: 'gnl', nombre: 'Gas natural licuado', unidad: 'kg' }
]

// 'gnc' -> { id: 'gnc', nombre: 'Gas natural comprimido', unidad: 'kg' }
export function buscarCarburante(id) {
  return CARBURANTES.find((c) => c.id === id)
}
