import React, { Suspense, useEffect, useState } from 'react'
import { Box, Button, Chip, Stack, Typography, alpha } from '@mui/material'
import { PlayArrowRounded } from '@mui/icons-material'
import { useTranslation } from 'react-i18next'
import { ACENTO, ESCENARIO, PALETA, SUPERFICIE } from '@/config/marca'
import { obtenerTour } from '@/components/primerosPasos/registro'
import { usePrimerosPasos } from '@/components/primerosPasos/usePrimerosPasos'
import { useTour } from '@/components/primerosPasos/useTour'
import { Revelar, useModoRendimiento } from '@/movimiento'

const AtmosferaLazy = React.lazy(() => import('@/movimiento/Atmosfera'))

interface PortadaModuloProps {
  id: string
  short: string
  labelKey: string
  tituloPantalla?: string
  totalPantallas: number
}

/** Anillo SVG de avance/cumplimiento animado una sola vez al montar. */
function AnilloAvance({ porcentaje, esReducido }: { porcentaje: number; esReducido: boolean }) {
  const radio = 22
  const circunferencia = 2 * Math.PI * radio
  const [animado, setAnimado] = useState(esReducido)

  useEffect(() => {
    if (esReducido) return
    const id = requestAnimationFrame(() => setAnimado(true))
    return () => cancelAnimationFrame(id)
  }, [esReducido])

  const offset = circunferencia - (Math.min(100, Math.max(0, porcentaje)) / 100) * circunferencia

  return (
    <Box sx={{ position: 'relative', width: 56, height: 56, flexShrink: 0 }}>
      <svg width="56" height="56" viewBox="0 0 56 56" aria-hidden="true" style={{ transform: 'rotate(-90deg)' }}>
        <circle
          cx="28"
          cy="28"
          r={radio}
          fill="none"
          stroke={SUPERFICIE.divisorOscuro}
          strokeWidth="4"
        />
        <circle
          cx="28"
          cy="28"
          r={radio}
          fill="none"
          stroke={ACENTO.claro}
          strokeWidth="4"
          strokeLinecap="round"
          strokeDasharray={circunferencia}
          strokeDashoffset={animado ? offset : circunferencia}
          style={{
            transition: esReducido ? 'none' : 'stroke-dashoffset 600ms cubic-bezier(0.22, 1, 0.36, 1)',
          }}
        />
      </svg>
      <Typography
        sx={{
          position: 'absolute',
          inset: 0,
          display: 'grid',
          placeItems: 'center',
          fontSize: 12,
          fontWeight: 800,
          color: ESCENARIO.textoPrimario,
          fontVariantNumeric: 'tabular-nums',
        }}
      >
        {Math.round(porcentaje)}%
      </Typography>
    </Box>
  )
}

export function PortadaModulo({
  id,
  short,
  labelKey,
  tituloPantalla,
  totalPantallas,
}: PortadaModuloProps) {
  const { t } = useTranslation()
  const { esReducido } = useModoRendimiento()
  const { progreso } = usePrimerosPasos()
  const { iniciar } = useTour()

  const nombreModulo = t(labelKey)
  const tourBasico = obtenerTour(`${id}.basico`)
  const estadoTour = tourBasico ? progreso.tours?.[tourBasico.id] : undefined
  const avance =
    estadoTour?.estado === 'completado'
      ? 100
      : estadoTour?.estado === 'en_curso' && tourBasico
        ? Math.round(((estadoTour.paso + 1) / tourBasico.pasos.length) * 100)
        : 25

  return (
    <Box
      sx={{
        position: 'relative',
        overflow: 'hidden',
        bgcolor: PALETA.abismo,
        color: ESCENARIO.textoPrimario,
        px: { xs: 2.5, sm: 4 },
        pt: { xs: 3, sm: 3.5 },
        pb: { xs: 4.5, sm: 5.5 },
        viewTransitionName: `modulo-${id}`,
      }}
    >
      <Suspense fallback={null}>
        <AtmosferaLazy />
      </Suspense>

      {/* Sigla gigante semitransparente */}
      <Typography
        aria-hidden="true"
        sx={{
          position: 'absolute',
          right: { xs: -10, sm: 24 },
          bottom: -24,
          fontSize: { xs: 110, sm: 156 },
          fontWeight: 900,
          lineHeight: 0.85,
          letterSpacing: '-0.05em',
          color: alpha(ACENTO.claro, 0.07),
          userSelect: 'none',
          pointerEvents: 'none',
          zIndex: 0,
        }}
      >
        {short}
      </Typography>

      <Box
        sx={{
          position: 'relative',
          zIndex: 1,
          display: 'flex',
          alignItems: { xs: 'flex-start', sm: 'center' },
          justifyContent: 'space-between',
          flexDirection: { xs: 'column', sm: 'row' },
          gap: 2,
        }}
      >
        <Revelar indice={0}>
          <Stack direction="row" alignItems="center" spacing={1} sx={{ mb: 1 }}>
            <Chip
              size="small"
              label={short}
              sx={{
                height: 22,
                fontSize: 10.5,
                fontWeight: 800,
                bgcolor: alpha(ACENTO.base, 0.24),
                color: ACENTO.claro,
                border: `1px solid ${alpha(ACENTO.claro, 0.3)}`,
              }}
            />
            <Chip
              size="small"
              label={`${totalPantallas} pantallas`}
              sx={{
                height: 22,
                fontSize: 10.5,
                fontWeight: 600,
                bgcolor: 'rgba(255,255,255,0.06)',
                color: ESCENARIO.textoSecundario,
                border: `1px solid ${SUPERFICIE.divisorOscuro}`,
              }}
            />
          </Stack>

          <Typography
            variant="h3"
            sx={{
              fontSize: { xs: '1.5rem', sm: '1.95rem' },
              fontWeight: 800,
              color: ESCENARIO.textoPrimario,
              letterSpacing: '-0.02em',
              lineHeight: 1.15,
            }}
          >
            {nombreModulo}
          </Typography>
          {tituloPantalla && tituloPantalla !== nombreModulo && (
            <Typography sx={{ fontSize: 13, color: ESCENARIO.textoSecundario, mt: 0.4 }}>
              {tituloPantalla}
            </Typography>
          )}
        </Revelar>

        <Revelar indice={1}>
          <Stack direction="row" alignItems="center" spacing={2}>
            {tourBasico && progreso.empresa_habilitado !== false && (
              <Button
                size="small"
                variant="outlined"
                startIcon={<PlayArrowRounded />}
                onClick={() => iniciar(tourBasico.id)}
                sx={{
                  color: ESCENARIO.textoPrimario,
                  borderColor: alpha(ACENTO.claro, 0.4),
                  bgcolor: alpha(ACENTO.base, 0.14),
                  '&:hover': {
                    borderColor: ACENTO.claro,
                    bgcolor: alpha(ACENTO.base, 0.26),
                  },
                }}
              >
                Guía del módulo
              </Button>
            )}
            <AnilloAvance porcentaje={avance} esReducido={esReducido} />
          </Stack>
        </Revelar>
      </Box>
    </Box>
  )
}
