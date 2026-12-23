// Configuración de Vite, que compila la web en la carpeta dist.
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  // Con «npm run dev», las peticiones a /api se mandan a la API, que tiene que estar en marcha
  // en el puerto 8000. Ya publicadas, la web y la API comparten dirección y no hace falta
  server: { proxy: { '/api': 'http://localhost:8000' } }
})
