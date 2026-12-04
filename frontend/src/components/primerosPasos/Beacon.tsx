import React from 'react'
import { Box, Tooltip, alpha } from '@mui/material'
import { ACENTO } from '@/config/marca'
import { useModoRendimiento } from '@/movimiento'
import { useTour } from './useTour'
import { usePrimerosPasos } from './usePrimerosPasos'

interface BeaconProps {
  /** Identificador de novedad (si ya se vio o completó el tour, puede ocultarse). */
  tourId?: string
  etiqueta?: string
  onClick?: () => void
  /** Posicionamiento relativo al contenedor padre. */
  sx?: Record<string, unknown>
}

export function Beacon({ tourId, etiqueta = 'Nuevo', onClick, sx }: BeaconProps) {
  const { estado, iniciar } = useTour()
  const { progreso } = usePrimerosPasos()
  const { esReducido } = useModoRendimiento()

  // Nunca se muestran beacons si hay un tour activo o si la empresa desactivó primeros pasos
  if (estado.activo || progreso.empresa_habilitado === false) return null

  const manejarClic = (e: React.MouseEvent) => {
    e.stopPropagation()
    if (onClick) onClick()
    else if (tourId) iniciar(tourId)
  }

  return (
    <Tooltip title={etiqueta} arrow placement="top">
      <Box
        component="button"
        type="button"
        aria-label={etiqueta}
        onClick={manejarClic}
        sx={{
          position: 'relative',
          display: 'inline-flex',
          alignItems: 'center',
          justifyContent: 'center',
          width: 10,
          height: 10,
          p: 0,
          border: 'none',
          borderRadius: '50%',
          bgcolor: ACENTO.base,
          cursor: 'pointer',
          flexShrink: 0,
          '&:focus-visible': {
            outline: `2px solid ${ACENTO.claro}`,
            outlineOffset: 2,
          },
          ...(!esReducido && {
            '&::after': {
              content: '""',
              position: 'absolute',
              inset: -4,
              borderRadius: '50%',
              border: `2px solid ${alpha(ACENTO.base, 0.7)}`,
              animation: 'twBeaconPulse 1.8s cubic-bezier(0.22, 1, 0.36, 1) infinite',
            },
            '@keyframes twBeaconPulse': {
              '0%': { transform: 'scale(0.75)', opacity: 0.9 },
              '75%, 100%': { transform: 'scale(2)', opacity: 0 },
            },
          }),
          ...sx,
        }}
      />
    </Tooltip>
  )
}
