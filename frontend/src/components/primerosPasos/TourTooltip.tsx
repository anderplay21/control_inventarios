import React, { useEffect, useMemo, useRef, useState } from 'react'
import {
  Box, Button, Chip, IconButton, LinearProgress, Paper, Popper, Portal, Stack, Typography,
  alpha, useMediaQuery, useTheme,
} from '@mui/material'
import { CloseRounded, ArrowBackRounded, ArrowForwardRounded, CheckRounded } from '@mui/icons-material'
import { motion } from 'framer-motion'
import { useTranslation } from 'react-i18next'
import { ACENTO, ESCENARIO, PALETA, SUPERFICIE, VAR } from '@/config/marca'
import { CURVA_CINEMATOGRAFICA, DURACION_S, useModoRendimiento } from '@/movimiento'
import type { PasoTour } from './types'

interface TourTooltipProps {
  paso: PasoTour
  pasoIndex: number
  totalPasos: number
  elemento: HTMLElement | null
  nombreModulo: string
  colorModulo: string
  onSiguiente: () => void
  onAtras: () => void
  onSaltar: () => void
  onTerminar: () => void
}

/** Renderiza texto con **negrita** sin usar dangerouslySetInnerHTML. */
function TextoConNegrita({ texto }: { texto: string }) {
  const partes = texto.split(/(\*\*[^*]+\*\*)/g)
  return (
    <>
      {partes.map((p, i) =>
        p.startsWith('**') && p.endsWith('**') ? (
          <Box component="strong" key={i} sx={{ fontWeight: 700, color: VAR.textoPrincipal }}>
            {p.slice(2, -2)}
          </Box>
        ) : (
          <React.Fragment key={i}>{p}</React.Fragment>
        )
      )}
    </>
  )
}

function mapPlacement(pos?: PasoTour['posicion']): 'top' | 'right' | 'bottom' | 'left' | 'auto' {
  if (!pos || pos === 'auto') return 'auto'
  return pos
}

export function TourTooltip({
  paso,
  pasoIndex,
  totalPasos,
  elemento,
  nombreModulo,
  colorModulo,
  onSiguiente,
  onAtras,
  onSaltar,
  onTerminar,
}: TourTooltipProps) {
  const theme = useTheme()
  const { t } = useTranslation()
  const { esReducido } = useModoRendimiento()
  const esMovil = useMediaQuery(theme.breakpoints.down('sm'))
  const [arrowRef, setArrowRef] = useState<HTMLDivElement | null>(null)
  const cardRef = useRef<HTMLDivElement | null>(null)

  const esUltimo = pasoIndex >= totalPasos - 1
  const esPrimero = pasoIndex === 0
  const esModal = paso.tipo === 'modal' || !elemento
  const esAccion = paso.tipo === 'accion'
  const progreso = totalPasos > 0 ? ((pasoIndex + 1) / totalPasos) * 100 : 100
  const zTooltip = theme.zIndex.modal + 12

  const tituloTexto = t(paso.titulo)
  const cuerpoTexto = t(paso.cuerpo)

  // Foco inicial en el diálogo al cambiar de paso
  useEffect(() => {
    const id = requestAnimationFrame(() => {
      cardRef.current?.focus({ preventScroll: true })
    })
    return () => cancelAnimationFrame(id)
  }, [paso.id, pasoIndex])

  // Navegación por teclado (← → Esc) y trampa de foco (Tab)
  useEffect(() => {
    const manejarTecla = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault()
        onSaltar()
        return
      }
      if (e.key === 'ArrowRight' && !esAccion) {
        e.preventDefault()
        if (esUltimo) onTerminar()
        else onSiguiente()
        return
      }
      if (e.key === 'ArrowLeft' && !esPrimero) {
        e.preventDefault()
        onAtras()
        return
      }
      if (e.key === 'Tab' && cardRef.current) {
        const enfocables = Array.from(
          cardRef.current.querySelectorAll<HTMLElement>(
            'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
          )
        )
        if (enfocables.length === 0) return
        const primero = enfocables[0]
        const ultimo = enfocables[enfocables.length - 1]
        if (e.shiftKey && document.activeElement === primero) {
          e.preventDefault()
          ultimo.focus()
        } else if (!e.shiftKey && document.activeElement === ultimo) {
          e.preventDefault()
          primero.focus()
        }
      }
    }

    window.addEventListener('keydown', manejarTecla)
    return () => window.removeEventListener('keydown', manejarTecla)
  }, [esAccion, esPrimero, esUltimo, onAtras, onSaltar, onSiguiente, onTerminar])

  const popperModifiers = useMemo(
    () => [
      { name: 'offset', options: { offset: [0, 14] } },
      { name: 'preventOverflow', options: { padding: 12, altAxis: true } },
      { name: 'flip', enabled: true, options: { fallbackPlacements: ['bottom', 'top', 'right', 'left'] } },
      ...(arrowRef ? [{ name: 'arrow', options: { element: arrowRef, padding: 12 } }] : []),
    ],
    [arrowRef]
  )

  const contenido = (
    <motion.div
      key={paso.id}
      initial={esReducido ? false : { opacity: 0, y: esMovil ? 20 : 8, scale: esMovil ? 1 : 0.98 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{ duration: esReducido ? 0 : DURACION_S.base, ease: CURVA_CINEMATOGRAFICA }}
    >
      <Paper
        ref={cardRef}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-labelledby={`tour-titulo-${paso.id}`}
        aria-describedby={`tour-cuerpo-${paso.id}`}
        sx={{
          width: esMovil ? '100%' : 360,
          maxWidth: esMovil ? '100%' : 'calc(100vw - 24px)',
          bgcolor: esReducido ? VAR.superficieElevada : VAR.superficieElevada,
          ...(esReducido
            ? {}
            : {
                backdropFilter: 'blur(12px)',
                WebkitBackdropFilter: 'blur(12px)',
              }),
          boxShadow: theme.shadows[16],
          borderRadius: esMovil ? '18px 18px 0 0' : 3,
          border: `1px solid ${VAR.divisor}`,
          overflow: 'hidden',
          outline: 'none',
          pb: esMovil ? 'env(safe-area-inset-bottom)' : 0,
        }}
      >
        {/* Barra de avance fina en acento */}
        <LinearProgress
          variant="determinate"
          value={progreso}
          sx={{
            height: 3,
            bgcolor: ACENTO.vapor,
            '& .MuiLinearProgress-bar': {
              bgcolor: ACENTO.base,
              transition: esReducido ? 'none' : 'transform 220ms cubic-bezier(0.22, 1, 0.36, 1)',
            },
          }}
        />

        <Box sx={{ p: 2.25 }}>
          {/* Cabecera: chip de módulo + contador + cerrar */}
          <Stack direction="row" alignItems="center" justifyContent="space-between" spacing={1} sx={{ mb: 1.25 }}>
            <Chip
              size="small"
              label={nombreModulo}
              sx={{
                height: 22,
                fontSize: 11,
                fontWeight: 700,
                bgcolor: alpha(colorModulo, 0.12),
                color: colorModulo,
                border: `1px solid ${alpha(colorModulo, 0.28)}`,
                '& .MuiChip-label': { px: 1 },
              }}
            />
            <Stack direction="row" alignItems="center" spacing={0.5}>
              <Typography
                aria-live="polite"
                sx={{ fontSize: 11.5, fontWeight: 600, color: VAR.textoTerciario }}
              >
                {t('primerosPasos.pasoContador', {
                  actual: pasoIndex + 1,
                  total: totalPasos,
                  defaultValue: `Paso ${pasoIndex + 1} de ${totalPasos}`,
                })}
              </Typography>
              <IconButton
                size="small"
                onClick={onSaltar}
                aria-label={t('primerosPasos.cerrarTutorial', 'Cerrar tutorial')}
                sx={{ color: VAR.textoTerciario, ml: 0.25, p: 0.4 }}
              >
                <CloseRounded sx={{ fontSize: 17 }} />
              </IconButton>
            </Stack>
          </Stack>

          {/* Título */}
          <Typography
            id={`tour-titulo-${paso.id}`}
            variant="h6"
            sx={{ fontSize: 15.5, fontWeight: 700, color: VAR.textoPrincipal, mb: 0.75, lineHeight: 1.3 }}
          >
            {tituloTexto}
          </Typography>

          {/* Cuerpo */}
          <Typography
            id={`tour-cuerpo-${paso.id}`}
            sx={{ fontSize: 13.5, color: VAR.textoSecundario, lineHeight: 1.55 }}
          >
            <TextoConNegrita texto={cuerpoTexto} />
          </Typography>

          {/* Imagen o GIF opcional */}
          {paso.imagen && (
            <Box
              component="img"
              src={paso.imagen}
              alt={tituloTexto}
              sx={{
                mt: 1.5,
                width: '100%',
                maxHeight: 160,
                objectFit: 'cover',
                borderRadius: 2,
                border: `1px solid ${VAR.divisor}`,
              }}
            />
          )}

          {/* Indicador para pasos de acción */}
          {esAccion && (
            <Box
              sx={{
                mt: 1.5,
                px: 1.25,
                py: 0.75,
                borderRadius: 2,
                bgcolor: ACENTO.vapor,
                color: ACENTO.profundo,
                fontSize: 12,
                fontWeight: 600,
              }}
            >
              {t('primerosPasos.esperandoAccion', 'Realiza la acción señalada en pantalla para continuar.')}
            </Box>
          )}

          {/* Acciones */}
          <Stack
            direction="row"
            alignItems="center"
            justifyContent="space-between"
            spacing={1}
            sx={{ mt: 2 }}
          >
            <Button
              size="small"
              variant="text"
              onClick={onSaltar}
              sx={{ fontSize: 12.5, color: VAR.textoTerciario, px: 0.75, minWidth: 'auto' }}
            >
              {t('primerosPasos.saltar', 'Saltar tutorial')}
            </Button>

            <Stack direction="row" spacing={1}>
              {!esPrimero && (
                <Button
                  size="small"
                  variant="outlined"
                  startIcon={<ArrowBackRounded sx={{ fontSize: 16 }} />}
                  onClick={onAtras}
                  sx={{ fontSize: 12.5, px: 1.25 }}
                >
                  {t('primerosPasos.atras', 'Atrás')}
                </Button>
              )}
              {!esAccion && (
                <Button
                  size="small"
                  variant="contained"
                  endIcon={
                    esUltimo ? (
                      <CheckRounded sx={{ fontSize: 16 }} />
                    ) : (
                      <ArrowForwardRounded sx={{ fontSize: 16 }} />
                    )
                  }
                  onClick={esUltimo ? onTerminar : onSiguiente}
                  sx={{ fontSize: 12.5, px: 1.5, bgcolor: ACENTO.base }}
                >
                  {esUltimo
                    ? t('primerosPasos.finalizar', 'Finalizar')
                    : t('primerosPasos.siguiente', 'Siguiente')}
                </Button>
              )}
            </Stack>
          </Stack>
        </Box>
      </Paper>
    </motion.div>
  )

  // Móvil: hoja inferior sin flecha
  if (esMovil) {
    return (
      <Portal>
        <Box
          sx={{
            position: 'fixed',
            left: 0,
            right: 0,
            bottom: 0,
            zIndex: zTooltip,
          }}
        >
          {contenido}
        </Box>
      </Portal>
    )
  }

  // Paso modal centrado
  if (esModal) {
    return (
      <Portal>
        <Box
          sx={{
            position: 'fixed',
            top: '50%',
            left: '50%',
            transform: 'translate(-50%, -50%)',
            zIndex: zTooltip,
          }}
        >
          {contenido}
        </Box>
      </Portal>
    )
  }

  // Desktop anclado con Popper y flecha del mismo color del globo
  return (
    <Popper
      open
      anchorEl={elemento}
      placement={mapPlacement(paso.posicion)}
      modifiers={popperModifiers}
      sx={{
        zIndex: zTooltip,
        '&[data-popper-placement*="top"] .tw-tour-arrow': {
          bottom: -6,
          '&::before': { borderTop: 'none', borderLeft: 'none' },
        },
        '&[data-popper-placement*="bottom"] .tw-tour-arrow': {
          top: -6,
          '&::before': { borderBottom: 'none', borderRight: 'none' },
        },
        '&[data-popper-placement*="right"] .tw-tour-arrow': {
          left: -6,
          '&::before': { borderTop: 'none', borderRight: 'none' },
        },
        '&[data-popper-placement*="left"] .tw-tour-arrow': {
          right: -6,
          '&::before': { borderBottom: 'none', borderLeft: 'none' },
        },
      }}
    >
      <Box sx={{ position: 'relative' }}>
        <Box
          ref={setArrowRef}
          className="tw-tour-arrow"
          sx={{
            position: 'absolute',
            width: 12,
            height: 12,
            pointerEvents: 'none',
            '&::before': {
              content: '""',
              display: 'block',
              width: 12,
              height: 12,
              bgcolor: VAR.superficieElevada,
              border: `1px solid ${VAR.divisor}`,
              transform: 'rotate(45deg)',
            },
          }}
        />
        {contenido}
      </Box>
    </Popper>
  )
}
