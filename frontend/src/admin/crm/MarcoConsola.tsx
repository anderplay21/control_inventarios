/**
 * Reemplazo de `@/components/layout/Layout` en la compilación de la consola.
 *
 * Las pantallas del CRM se envuelven en el marco del portal (barra, menú de
 * módulos, buscador…), que en la consola sobra: ya están dentro de su pestaña.
 * Este marco solo entrega el contenido.
 */
import type { ReactNode } from 'react'

export function Layout({ children }: { children: ReactNode; title?: string; noPadding?: boolean }) {
  return <>{children}</>
}

export default Layout
