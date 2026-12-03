import React, { useEffect, useRef, useState } from 'react'
import { Box, type SxProps, type Theme } from '@mui/material'
import { CURVA_CSS, DURACION_MS, retardoEscalonado } from './tiempos'
import { useModoRendimiento } from './useModoRendimiento'

interface RevelarProps {
  children: React.ReactNode
  /** Índice para escalonado (solo los primeros 6 se retrasan; el resto entra sin delay). */
  indice?: number
  /** Desplazamiento vertical inicial en px (solo transform + opacity). */
  desplazamientoY?: number
  sx?: SxProps<Theme>
}

/**
 * Aparición al entrar en pantalla con `IntersectionObserver`, una sola vez.
 * Solo anima `transform` y `opacity`. En modo reducido aparece sin movimiento.
 */
export function Revelar({ children, indice = 0, desplazamientoY = 14, sx }: RevelarProps) {
  const { esReducido } = useModoRendimiento()
  const ref = useRef<HTMLDivElement | null>(null)
  const [visible, setVisible] = useState(esReducido)

  useEffect(() => {
    if (esReducido) {
      setVisible(true)
      return
    }
    const el = ref.current
    if (!el || typeof IntersectionObserver === 'undefined') {
      setVisible(true)
      return
    }
    const obs = new IntersectionObserver(
      entries => {
        if (entries.some(e => e.isIntersecting)) {
          setVisible(true)
          obs.disconnect()
        }
      },
      { rootMargin: '0px 0px -24px 0px', threshold: 0.01 }
    )
    obs.observe(el)
    return () => obs.disconnect()
  }, [esReducido])

  const delayS = esReducido ? 0 : retardoEscalonado(indice)

  return (
    <Box
      ref={ref}
      sx={{
        opacity: visible ? 1 : 0,
        transform: visible || esReducido ? 'translate3d(0, 0, 0)' : `translate3d(0, ${desplazamientoY}px, 0)`,
        transition: esReducido
          ? `opacity ${DURACION_MS.rapida}ms ease`
          : `opacity ${DURACION_MS.media}ms ${CURVA_CSS} ${delayS}s, transform ${DURACION_MS.media}ms ${CURVA_CSS} ${delayS}s`,
        ...sx,
      }}
    >
      {children}
    </Box>
  )
}
