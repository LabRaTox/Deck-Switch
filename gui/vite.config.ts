import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

import paket from './package.json' with { type: 'json' }

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  // Damit das Fenster merkt, dass es älter ist als das Backend.
  define: { __APP_VERSION__: JSON.stringify(paket.version) },
})
