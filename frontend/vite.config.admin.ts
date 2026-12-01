/**
 * Compilación de la consola del operador, separada de la del portal.
 *
 * Se construye aparte para que el código que administra a todas las empresas no
 * quede dentro del paquete que descarga cada cliente. Sale a `dist-admin/` y el
 * proxy la sirve solo en el host `admin.*`.
 */
import { defineConfig, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'
import path from 'path'

const src = path.resolve(__dirname, './src')

/**
 * La consola muestra las pantallas del CRM del portal tal cual (pestaña «CRM»).
 * Dos piezas del portal se cambian solo en esta compilación:
 *  · `src/api/client.ts` → `admin/crm/clienteConsola.ts`: el mismo `apiClient`,
 *    pero con la sesión de la consola en vez de la del portal.
 *  · `components/layout/Layout` → `admin/crm/MarcoConsola.tsx`: sin la barra ni
 *    el menú del portal, que dentro de la consola sobran.
 * Se intercepta por archivo resuelto y no por texto del import, porque
 * `src/api/*` lo importa como `./client` y las páginas como `@/api/client`.
 */
function piezasDeLaConsola(): Plugin {
  const cambios = new Map([
    [path.join(src, 'api', 'client.ts'), path.join(src, 'admin', 'crm', 'clienteConsola.ts')],
    [path.join(src, 'components', 'layout', 'Layout.tsx'), path.join(src, 'admin', 'crm', 'MarcoConsola.tsx')],
  ])
  return {
    name: 'piezas-de-la-consola',
    enforce: 'pre',
    async resolveId(fuente, importador, opciones) {
      if (!importador || !/client|Layout/.test(fuente)) return null
      const r = await this.resolve(fuente, importador, { ...opciones, skipSelf: true })
      const destino = r && cambios.get(path.normalize(r.id))
      return destino ?? null
    },
  }
}

export default defineConfig({
  plugins: [piezasDeLaConsola(), react()],
  resolve: {
    alias: {
      '@': src,
      '@compartido': path.resolve(__dirname, './compartido'),
    },
  },
  build: {
    outDir: 'dist-admin',
    emptyOutDir: true,
    rollupOptions: { input: path.resolve(__dirname, 'admin.html') },
  },
})
