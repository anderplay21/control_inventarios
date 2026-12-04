import React, { useEffect, useRef, useState } from 'react'
import { Box } from '@mui/material'
import { ESCENARIO } from '@/config/marca'
import { useApariencia } from '@/store/aparienciaStore'
import { useModoRendimiento } from './useModoRendimiento'

const INACTIVIDAD_MS = 60_000

/**
 * Escenario atmosférico («luz azul sobre acero oscuro»):
 * - Resplandor radial azul fijo que solo anima `transform` y `opacity` (ciclo 14 s).
 * - Viñeta periférica suave.
 * - Grano de película con textura PNG fija en mosaico (`/grano.png`, 3.5 % opacidad).
 *
 * Presupuesto de rendimiento:
 * - En modo reducido no renderiza grano ni resplandor animado.
 * - Se pausa automáticamente cuando `document.hidden`, tras 60 s sin actividad
 *   del usuario, o cuando el contenedor sale de la vista (`IntersectionObserver`).
 * - Solo va detrás de escenarios oscuros (nunca en pantallas claras de trabajo).
 */
export function Atmosfera({ conGrano = true }: { conGrano?: boolean }) {
  const { esReducido } = useModoRendimiento()
  const { armazonOscuro } = useApariencia()
  const ref = useRef<HTMLDivElement | null>(null)
  const [enVista, setEnVista] = useState(true)
  const [oculto, setOculto] = useState(
    typeof document !== 'undefined' ? document.hidden : false
  )
  const [inactivo, setInactivo] = useState(false)

  useEffect(() => {
    if (esReducido || !armazonOscuro) return

    const onVisibilidad = () => setOculto(document.hidden)
    document.addEventListener('visibilitychange', onVisibilidad)

    let timer = window.setTimeout(() => setInactivo(true), INACTIVIDAD_MS)
    const reactivar = () => {
      setInactivo(false)
      window.clearTimeout(timer)
      timer = window.setTimeout(() => setInactivo(true), INACTIVIDAD_MS)
    }

    const eventos: Array<keyof WindowEventMap> = ['pointermove', 'keydown', 'scroll', 'touchstart']
    eventos.forEach(ev => window.addEventListener(ev, reactivar, { passive: true }))

    let obs: IntersectionObserver | null = null
    if (ref.current && typeof IntersectionObserver !== 'undefined') {
      obs = new IntersectionObserver(
        entries => setEnVista(entries.some(e => e.isIntersecting)),
        { threshold: 0.01 }
      )
      obs.observe(ref.current)
    }

    return () => {
      document.removeEventListener('visibilitychange', onVisibilidad)
      window.clearTimeout(timer)
      eventos.forEach(ev => window.removeEventListener(ev, reactivar))
      obs?.disconnect()
    }
  }, [armazonOscuro, esReducido])

  // La atmósfera (resplandor, grano y viñeta) solo se dibuja si el armazón es oscuro.
  if (!armazonOscuro) return null

  const animando = !esReducido && enVista && !oculto && !inactivo

  return (
    <Box
      ref={ref}
      aria-hidden="true"
      sx={{
        position: 'absolute',
        inset: 0,
        overflow: 'hidden',
        pointerEvents: 'none',
        zIndex: 0,
      }}
    >
      {/* Resplandor ambiental azul — un solo elemento, degradado radial fijo */}
      {!esReducido && (
        <Box
          sx={{
            position: 'absolute',
            inset: '-15% -10% auto -10%',
            height: '85%',
            background: ESCENARIO.resplandorAzul,
            animation: 'resplandorRespira 14s ease-in-out infinite',
            animationPlayState: animando ? 'running' : 'paused',
            willChange: animando ? 'transform, opacity' : 'auto',
          }}
        />
      )}

      {/* Viñeta suave */}
      <Box
        sx={{
          position: 'absolute',
          inset: 0,
          background: ESCENARIO.vineta,
        }}
      />

      {/* Grano de película fijo en mosaico (solo en modo alto) */}
      {!esReducido && conGrano && (
        <Box
          sx={{
            position: 'absolute',
            inset: 0,
            backgroundImage: 'url(/grano.png)',
            backgroundRepeat: 'repeat',
            backgroundSize: '96px 96px',
            opacity: 0.035,
          }}
        />
      )}
    </Box>
  )
}
export default Atmosfera
