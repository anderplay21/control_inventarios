import React from 'react'
import type { NavigateFunction, NavigateOptions, To } from 'react-router-dom'
import { Box } from '@mui/material'
import { DURACION_MS } from './tiempos'
import { useModoRendimientoStore } from './useModoRendimiento'

type DocConViewTransition = Document & {
  startViewTransition?: (cb: () => void) => { finished: Promise<void> }
}

/**
 * Navega usando la View Transitions API cuando está disponible y el modo de
 * rendimiento es `alto`; en caso contrario navega directo (el respaldo de
 * fundido de 150 ms lo maneja `TransicionRuta` / CSS).
 */
export function navegarConTransicion(
  navigate: NavigateFunction,
  to: To,
  options?: NavigateOptions
) {
  const modo = useModoRendimientoStore.getState().modo
  const doc = typeof document !== 'undefined' ? (document as DocConViewTransition) : null

  if (modo === 'alto' && doc?.startViewTransition) {
    doc.startViewTransition(() => {
      navigate(to, options)
    })
    return
  }
  navigate(to, options)
}

/**
 * Envoltorio ligero de transición para páginas cuando el navegador no soporta
 * View Transitions API o está en modo reducido (fundido de 150 ms).
 */
export function TransicionRuta({
  children,
  clave,
}: {
  children: React.ReactNode
  clave?: string
}) {
  return (
    <Box
      key={clave}
      sx={{
        flex: 1,
        display: 'flex',
        flexDirection: 'column',
        minHeight: 0,
        minWidth: 0,
        animation: `fadeIn ${DURACION_MS.rapida}ms ease both`,
      }}
    >
      {children}
    </Box>
  )
}
