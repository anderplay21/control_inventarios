import React, { useEffect, useId, useState } from 'react'
import { Box, Button, Paper, Portal, Typography, useTheme } from '@mui/material'
import { motion } from 'framer-motion'
import { useTranslation } from 'react-i18next'
import { ACENTO, PALETA, SUPERFICIE } from '@/config/marca'
import { CURVA_CINEMATOGRAFICA, DURACION_S, useModoRendimiento } from '@/movimiento'

export interface RectObjetivo {
  top: number
  left: number
  width: number
  height: number
}

interface TourOverlayProps {
  visible: boolean
  elemento: HTMLElement | null
  esModal: boolean
  esAccion: boolean
  onConfirmarSalida: () => void
  onRectCambio?: (rect: RectObjetivo | null) => void
}

const PADDING_FOCO = 8
const RADIO_FOCO = 12

export function TourOverlay({
  visible,
  elemento,
  esModal,
  esAccion,
  onConfirmarSalida,
  onRectCambio,
}: TourOverlayProps) {
  const theme = useTheme()
  const { t } = useTranslation()
  const { esReducido } = useModoRendimiento()
  const maskId = useId()
  const [rect, setRect] = useState<RectObjetivo | null>(null)
  const [confirmandoSalida, setConfirmandoSalida] = useState(false)

  useEffect(() => {
    setConfirmandoSalida(false)
  }, [elemento, esModal, visible])

  useEffect(() => {
    if (!visible || esModal || !elemento) {
      setRect(null)
      onRectCambio?.(null)
      return
    }

    let rafId = 0
    let ultimo = ''

    const medir = () => {
      if (!elemento.isConnected) {
        setRect(null)
        onRectCambio?.(null)
        return
      }
      const r = elemento.getBoundingClientRect()
      const next: RectObjetivo = {
        top: Math.max(0, r.top - PADDING_FOCO),
        left: Math.max(0, r.left - PADDING_FOCO),
        width: r.width + PADDING_FOCO * 2,
        height: r.height + PADDING_FOCO * 2,
      }
      const firma = `${Math.round(next.top)}:${Math.round(next.left)}:${Math.round(next.width)}:${Math.round(next.height)}`
      if (firma !== ultimo) {
        ultimo = firma
        setRect(next)
        onRectCambio?.(next)
      }
    }

    const programarMedicion = () => {
      cancelAnimationFrame(rafId)
      rafId = requestAnimationFrame(medir)
    }

    medir()

    const ro = new ResizeObserver(programarMedicion)
    ro.observe(elemento)
    ro.observe(document.body)

    const mo = new MutationObserver(programarMedicion)
    mo.observe(document.body, { childList: true, subtree: true, attributes: true })

    window.addEventListener('resize', programarMedicion, { passive: true })
    window.addEventListener('scroll', programarMedicion, { passive: true, capture: true })

    return () => {
      cancelAnimationFrame(rafId)
      ro.disconnect()
      mo.disconnect()
      window.removeEventListener('resize', programarMedicion)
      window.removeEventListener('scroll', programarMedicion, { capture: true })
    }
  }, [visible, esModal, elemento, onRectCambio])

  if (!visible) return null

  const zBase = theme.zIndex.modal + 10
  const duracion = esReducido ? 0 : DURACION_S.base
  const tieneRecorte = !esModal && rect !== null && rect.width > 0 && rect.height > 0

  const manejarClicFondo = (e: React.MouseEvent) => {
    e.stopPropagation()
    setConfirmandoSalida(true)
  }

  return (
    <Portal>
      {/* Capa visual con recorte SVG redondeado */}
      <Box
        aria-hidden="true"
        sx={{
          position: 'fixed',
          inset: 0,
          zIndex: zBase,
          pointerEvents: 'none',
        }}
      >
        <svg
          width="100%"
          height="100%"
          style={{ position: 'fixed', inset: 0, width: '100vw', height: '100vh', display: 'block' }}
        >
          <defs>
            <mask id={maskId}>
              <rect x="0" y="0" width="100%" height="100%" fill="white" />
              {tieneRecorte && rect && (
                <motion.rect
                  initial={false}
                  animate={{
                    x: rect.left,
                    y: rect.top,
                    width: rect.width,
                    height: rect.height,
                  }}
                  transition={{ duration: duracion, ease: 'easeOut' }}
                  rx={RADIO_FOCO}
                  ry={RADIO_FOCO}
                  fill="black"
                />
              )}
            </mask>
          </defs>
          <rect
            x="0"
            y="0"
            width="100%"
            height="100%"
            fill="rgba(13, 13, 13, 0.55)"
            mask={`url(#${maskId})`}
          />
        </svg>

        {/* Halo de 2 px en ACENTO.base (solo transform y opacity, sin animar box-shadow) */}
        {tieneRecorte && rect && (
          <motion.div
            initial={false}
            animate={{
              x: rect.left,
              y: rect.top,
              opacity: 1,
            }}
            transition={{ duration: duracion, ease: CURVA_CINEMATOGRAFICA }}
            style={{
              position: 'fixed',
              top: 0,
              left: 0,
              width: rect.width,
              height: rect.height,
              borderRadius: RADIO_FOCO,
              border: `2px solid ${ACENTO.base}`,
              pointerEvents: 'none',
              boxSizing: 'border-box',
            }}
          />
        )}
      </Box>

      {/* Capa invisible que captura clics fuera del elemento señalado */}
      {!tieneRecorte ? (
        <Box
          onClick={manejarClicFondo}
          sx={{ position: 'fixed', inset: 0, zIndex: zBase }}
        />
      ) : (
        <>
          {/* Arriba */}
          <Box
            onClick={manejarClicFondo}
            sx={{ position: 'fixed', top: 0, left: 0, right: 0, height: Math.max(0, rect!.top), zIndex: zBase }}
          />
          {/* Abajo */}
          <Box
            onClick={manejarClicFondo}
            sx={{
              position: 'fixed',
              top: rect!.top + rect!.height,
              left: 0,
              right: 0,
              bottom: 0,
              zIndex: zBase,
            }}
          />
          {/* Izquierda */}
          <Box
            onClick={manejarClicFondo}
            sx={{
              position: 'fixed',
              top: rect!.top,
              left: 0,
              width: Math.max(0, rect!.left),
              height: rect!.height,
              zIndex: zBase,
            }}
          />
          {/* Derecha */}
          <Box
            onClick={manejarClicFondo}
            sx={{
              position: 'fixed',
              top: rect!.top,
              left: rect!.left + rect!.width,
              right: 0,
              height: rect!.height,
              zIndex: zBase,
            }}
          />
          {/* En pasos no-acción también bloqueamos clics accidentales sobre el ancla */}
          {!esAccion && (
            <Box
              onClick={manejarClicFondo}
              sx={{
                position: 'fixed',
                top: rect!.top,
                left: rect!.left,
                width: rect!.width,
                height: rect!.height,
                zIndex: zBase,
              }}
            />
          )}
        </>
      )}

      {/* Aviso discreto al hacer clic fuera del globo */}
      {confirmandoSalida && (
        <Paper
          elevation={12}
          role="alertdialog"
          aria-label={t('primerosPasos.salirConfirmar', '¿Salir del tutorial?')}
          sx={{
            position: 'fixed',
            top: 20,
            left: '50%',
            transform: 'translateX(-50%)',
            zIndex: zBase + 3,
            px: 2,
            py: 1.25,
            borderRadius: 3,
            bgcolor: SUPERFICIE.tarjeta,
            border: `1px solid ${PALETA.niebla}`,
            boxShadow: theme.shadows[16],
            display: 'flex',
            alignItems: 'center',
            gap: 1.5,
          }}
        >
          <Typography sx={{ fontSize: 13.5, fontWeight: 600, color: PALETA.tinta }}>
            {t('primerosPasos.salirConfirmar', '¿Salir del tutorial?')}
          </Typography>
          <Button
            size="small"
            variant="text"
            onClick={() => setConfirmandoSalida(false)}
            sx={{ fontSize: 12.5, color: PALETA.grafito }}
          >
            {t('primerosPasos.seguir', 'Seguir')}
          </Button>
          <Button
            size="small"
            variant="contained"
            onClick={() => {
              setConfirmandoSalida(false)
              onConfirmarSalida()
            }}
            sx={{ fontSize: 12.5, bgcolor: ACENTO.base }}
          >
            {t('primerosPasos.salir', 'Salir')}
          </Button>
        </Paper>
      )}
    </Portal>
  )
}
