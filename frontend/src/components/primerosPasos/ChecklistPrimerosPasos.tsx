import React, { useEffect, useMemo, useState } from 'react'
import {
  Box, Button, Checkbox, Chip, Collapse, Divider, IconButton, Paper, Stack, Tooltip,
  Typography, alpha, useMediaQuery, useTheme, CircularProgress,
} from '@mui/material'
import {
  CheckCircleRounded, CloseRounded, ExpandMoreRounded, VisibilityOffOutlined,
  PlayArrowRounded, CelebrationRounded,
} from '@mui/icons-material'
import { motion, useReducedMotion } from 'framer-motion'
import { useLocation } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { ACENTO, ESTADO, PALETA, SUPERFICIE, VAR } from '@/config/marca'
import { useAuthStore } from '@/store/authStore'
import { useVisibleWorkspaces } from '@/components/layout/WorkspacePanel'
import { HITOS_PRIMEROS_PASOS, type DefinicionHito } from './hitos'
import { obtenerTour } from './registro'
import { usePrimerosPasos } from './usePrimerosPasos'
import { useTour } from './useTour'

const COLORES_CONFETI = [ACENTO.base, ACENTO.claro, ESTADO.exito, VAR.textoPrincipal]

function ConfetiDiscreto() {
  const reduceMotion = useReducedMotion()
  if (reduceMotion) return null

  const piezas = Array.from({ length: 14 }, (_, i) => ({
    id: i,
    left: `${8 + (i * 6.5) % 86}%`,
    delay: (i % 5) * 0.08,
    color: COLORES_CONFETI[i % COLORES_CONFETI.length],
    rot: (i % 2 === 0 ? 1 : -1) * (40 + i * 12),
  }))

  return (
    <Box
      aria-hidden="true"
      sx={{
        position: 'absolute',
        inset: 0,
        pointerEvents: 'none',
        overflow: 'hidden',
        zIndex: 1,
      }}
    >
      {piezas.map(p => (
        <motion.div
          key={p.id}
          initial={{ top: -8, opacity: 1, rotate: 0 }}
          animate={{ top: '105%', opacity: 0, rotate: p.rot }}
          transition={{ duration: 1.4, delay: p.delay, ease: 'easeOut' }}
          style={{
            position: 'absolute',
            left: p.left,
            width: 7,
            height: 7,
            borderRadius: 2,
            backgroundColor: p.color,
          }}
        />
      ))}
    </Box>
  )
}

export function ChecklistPrimerosPasos() {
  const theme = useTheme()
  const { t } = useTranslation()
  const { pathname } = useLocation()
  const movil = useMediaQuery(theme.breakpoints.down('sm'))
  const { isAuthenticated, user, portal } = useAuthStore()
  const visibleWorkspaces = useVisibleWorkspaces()
  const { progreso, actualizar } = usePrimerosPasos()
  const { estado, iniciar } = useTour()
  const [abierto, setAbierto] = useState(false)
  const [celebrando, setCelebrando] = useState(false)

  const enIngreso =
    /^\/(login|empresa|reservar|portal|scanner-movil|sin-acceso)/.test(pathname) || pathname === '/'

  const puedeTittanBot =
    isAuthenticated &&
    !portal &&
    Boolean(user) &&
    (user?.rol === 'ADMINISTRADOR' || Boolean(user?.permisos?.asistente))

  const tareasVisibles = useMemo(() => {
    const idsVisibles = new Set(['plataforma', ...visibleWorkspaces.map(w => w.id)])
    const esAdmin = user?.rol === 'ADMINISTRADOR'
    return HITOS_PRIMEROS_PASOS.filter(h => {
      if (!idsVisibles.has(h.modulo)) return false
      if (h.permiso && !esAdmin && !user?.permisos?.[h.permiso]) return false
      return true
    })
  }, [user, visibleWorkspaces])

  const completadas = useMemo(
    () => tareasVisibles.filter(h => Boolean(progreso.hitos?.[h.id])).length,
    [progreso.hitos, tareasVisibles]
  )

  const porcentaje =
    tareasVisibles.length > 0 ? Math.round((completadas / tareasVisibles.length) * 100) : 0

  useEffect(() => {
    if (porcentaje === 100 && tareasVisibles.length > 0 && abierto) {
      setCelebrando(true)
      const timer = window.setTimeout(() => setCelebrando(false), 2200)
      return () => window.clearTimeout(timer)
    }
  }, [abierto, porcentaje, tareasVisibles.length])

  const grupos = useMemo(() => {
    const mapa = new Map<string, { nombre: string; color: string; items: DefinicionHito[] }>()
    for (const h of tareasVisibles) {
      let info = mapa.get(h.modulo)
      if (!info) {
        if (h.modulo === 'plataforma') {
          info = { nombre: t('primerosPasos.plataforma', 'Plataforma'), color: ACENTO.base, items: [] }
        } else {
          const ws = visibleWorkspaces.find(w => w.id === h.modulo)
          info = {
            nombre: ws ? t(ws.label) : h.modulo,
            color: ws?.color ?? ACENTO.base,
            items: [],
          }
        }
        mapa.set(h.modulo, info)
      }
      info.items.push(h)
    }
    return Array.from(mapa.entries())
  }, [t, tareasVisibles, visibleWorkspaces])

  if (
    !isAuthenticated ||
    portal ||
    !user ||
    enIngreso ||
    progreso.empresa_habilitado === false ||
    progreso.checklist_oculto ||
    tareasVisibles.length === 0
  ) {
    return null
  }

  const rightOffset = puedeTittanBot ? (movil ? 84 : 92) : movil ? 16 : 24
  const bottomOffset = movil ? 'calc(16px + env(safe-area-inset-bottom))' : 24

  const lanzarTourTarea = (h: DefinicionHito) => {
    const tour = obtenerTour(h.tourId) ?? obtenerTour(`${h.modulo}.basico`) ?? obtenerTour('plataforma.basico')
    if (tour) {
      setAbierto(false)
      iniciar(tour.id)
    }
  }

  return (
    <>
      {/* Botón flotante con anillo de avance */}
      {!abierto && (
        <Tooltip title={t('primerosPasos.checklist.titulo', 'Primeros pasos')} placement="left">
          <Paper
            data-tour="plataforma.checklist"
            component="button"
            type="button"
            onClick={() => setAbierto(true)}
            aria-label={t('primerosPasos.checklist.abrir', 'Abrir lista de Primeros pasos')}
            elevation={6}
            sx={{
              position: 'fixed',
              zIndex: 1290,
              right: rightOffset,
              bottom: bottomOffset,
              height: 48,
              px: 1.5,
              borderRadius: 99,
              border: `1px solid ${VAR.divisor}`,
              bgcolor: VAR.superficieElevada,
              color: VAR.textoPrincipal,
              display: 'flex',
              alignItems: 'center',
              gap: 1.1,
              cursor: 'pointer',
              boxShadow: theme.shadows[8],
              transition: 'transform 0.15s ease, box-shadow 0.2s ease',
              '&:hover': {
                transform: 'translateY(-2px)',
                boxShadow: theme.shadows[12],
                borderColor: ACENTO.claro,
              },
              '&:focus-visible': {
                outline: `2px solid ${ACENTO.base}`,
                outlineOffset: 2,
              },
            }}
          >
            <Box sx={{ position: 'relative', display: 'inline-flex', alignItems: 'center', justifyContent: 'center' }}>
              <CircularProgress
                variant="determinate"
                value={100}
                size={28}
                thickness={4.5}
                sx={{ color: ACENTO.vapor }}
              />
              <CircularProgress
                variant="determinate"
                value={porcentaje}
                size={28}
                thickness={4.5}
                sx={{
                  color: porcentaje === 100 ? ESTADO.exito : ACENTO.base,
                  position: 'absolute',
                  left: 0,
                }}
              />
              <Typography
                sx={{
                  position: 'absolute',
                  fontSize: 9,
                  fontWeight: 800,
                  color: VAR.textoPrincipal,
                }}
              >
                {porcentaje}%
              </Typography>
            </Box>
            <Typography sx={{ fontSize: 12.5, fontWeight: 700, display: { xs: 'none', sm: 'block' } }}>
              {t('primerosPasos.checklist.boton', 'Primeros pasos')}
            </Typography>
          </Paper>
        </Tooltip>
      )}

      {/* Panel expandido de 360px */}
      {abierto && !estado.activo && (
        <Paper
          role="dialog"
          aria-label={t('primerosPasos.checklist.titulo', 'Primeros pasos')}
          elevation={16}
          sx={{
            position: 'fixed',
            zIndex: 1295,
            right: movil ? 16 : 24,
            bottom: bottomOffset,
            width: movil ? 'calc(100vw - 32px)' : 360,
            maxHeight: 'min(540px, calc(100vh - 100px))',
            display: 'flex',
            flexDirection: 'column',
            borderRadius: 3.5,
            overflow: 'hidden',
            bgcolor: VAR.superficieElevada,
            border: `1px solid ${VAR.divisor}`,
            boxShadow: theme.shadows[16],
          }}
        >
          {celebrando && <ConfetiDiscreto />}

          {/* Cabecera */}
          <Box
            sx={{
              px: 2,
              py: 1.5,
              background: `linear-gradient(135deg, ${PALETA.abismo} 0%, ${SUPERFICIE.barra} 100%)`,
              color: PALETA.lienzo,
            }}
          >
            <Stack direction="row" alignItems="center" justifyContent="space-between">
              <Stack direction="row" alignItems="center" spacing={1}>
                <Typography sx={{ fontSize: 14.5, fontWeight: 800 }}>
                  {t('primerosPasos.checklist.titulo', 'Primeros pasos')}
                </Typography>
                <Chip
                  size="small"
                  label={`${completadas}/${tareasVisibles.length}`}
                  sx={{
                    height: 20,
                    fontSize: 11,
                    fontWeight: 700,
                    bgcolor: alpha(ACENTO.claro, 0.2),
                    color: ACENTO.claro,
                  }}
                />
              </Stack>
              <Stack direction="row" spacing={0.5}>
                <Tooltip title={t('primerosPasos.checklist.minimizar', 'Minimizar')}>
                  <IconButton
                    size="small"
                    onClick={() => setAbierto(false)}
                    aria-label={t('primerosPasos.checklist.minimizar', 'Minimizar')}
                    sx={{ color: 'rgba(255,255,255,0.75)' }}
                  >
                    <ExpandMoreRounded fontSize="small" />
                  </IconButton>
                </Tooltip>
                <Tooltip title={t('primerosPasos.checklist.noVolver', 'No volver a mostrar')}>
                  <IconButton
                    size="small"
                    onClick={() => {
                      setAbierto(false)
                      actualizar({ checklist_oculto: true })
                    }}
                    aria-label={t('primerosPasos.checklist.noVolver', 'No volver a mostrar')}
                    sx={{ color: 'rgba(255,255,255,0.65)' }}
                  >
                    <CloseRounded fontSize="small" />
                  </IconButton>
                </Tooltip>
              </Stack>
            </Stack>

            <Box sx={{ mt: 1, height: 4, borderRadius: 99, bgcolor: 'rgba(255,255,255,0.14)', overflow: 'hidden' }}>
              <Box
                sx={{
                  width: `${porcentaje}%`,
                  height: '100%',
                  bgcolor: porcentaje === 100 ? ESTADO.exito : ACENTO.claro,
                  transition: 'width 0.3s ease',
                }}
              />
            </Box>
          </Box>

          {/* Mensaje al completar 100% */}
          <Collapse in={porcentaje === 100}>
            <Box
              sx={{
                px: 2,
                py: 1.5,
                bgcolor: alpha(ESTADO.exito, 0.08),
                borderBottom: `1px solid ${alpha(ESTADO.exito, 0.2)}`,
              }}
            >
              <Stack direction="row" alignItems="center" spacing={1}>
                <CelebrationRounded sx={{ color: ESTADO.exito, fontSize: 20 }} />
                <Box sx={{ flex: 1 }}>
                  <Typography sx={{ fontSize: 13, fontWeight: 700, color: VAR.textoPrincipal }}>
                    {t('primerosPasos.checklist.todoListo', '¡Completaste todos los primeros pasos!')}
                  </Typography>
                  <Typography sx={{ fontSize: 11.5, color: VAR.textoSecundario }}>
                    {t('primerosPasos.checklist.puedesOcultar', 'Ya puedes ocultar este panel si no lo necesitas.')}
                  </Typography>
                </Box>
                <Button
                  size="small"
                  onClick={() => {
                    setAbierto(false)
                    actualizar({ checklist_oculto: true })
                  }}
                  sx={{ fontSize: 11.5, fontWeight: 700, color: ESTADO.exito }}
                >
                  {t('primerosPasos.checklist.ocultar', 'Ocultar')}
                </Button>
              </Stack>
            </Box>
          </Collapse>

          {/* Lista agrupada por módulo */}
          <Box sx={{ flex: 1, overflowY: 'auto', p: 1.5 }}>
            {grupos.map(([modId, grupo], gi) => (
              <Box key={modId} sx={{ mb: gi < grupos.length - 1 ? 1.75 : 0 }}>
                <Typography
                  sx={{
                    fontSize: 10.5,
                    fontWeight: 800,
                    letterSpacing: '0.07em',
                    textTransform: 'uppercase',
                    color: VAR.textoTerciario,
                    px: 0.75,
                    mb: 0.75,
                  }}
                >
                  {grupo.nombre}
                </Typography>
                <Stack spacing={0.5}>
                  {grupo.items.map(h => {
                    const hecho = Boolean(progreso.hitos?.[h.id])
                    return (
                      <Box
                        key={h.id}
                        sx={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: 0.75,
                          px: 1,
                          py: 0.75,
                          borderRadius: 2,
                          bgcolor: hecho ? alpha(ESTADO.exito, 0.05) : VAR.fondoSutil,
                          border: `1px solid ${hecho ? alpha(ESTADO.exito, 0.22) : VAR.divisor}`,
                        }}
                      >
                        <Checkbox
                          checked={hecho}
                          disabled
                          size="small"
                          checkedIcon={<CheckCircleRounded sx={{ fontSize: 18, color: ESTADO.exito }} />}
                          sx={{ p: 0.25 }}
                        />
                        <Box sx={{ flex: 1, minWidth: 0 }}>
                          <Typography
                            sx={{
                              fontSize: 12.5,
                              fontWeight: hecho ? 500 : 600,
                              color: hecho ? VAR.textoTerciario : VAR.textoPrincipal,
                              textDecoration: hecho ? 'line-through' : 'none',
                              lineHeight: 1.3,
                            }}
                          >
                            {t(h.tituloKey, h.tituloDefault)}
                          </Typography>
                          <Typography sx={{ fontSize: 11, color: VAR.textoTerciario }}>
                            {h.duracionMin} min
                          </Typography>
                        </Box>
                        {!hecho && (
                          <Button
                            size="small"
                            variant="text"
                            endIcon={<PlayArrowRounded sx={{ fontSize: 14 }} />}
                            onClick={() => lanzarTourTarea(h)}
                            sx={{
                              fontSize: 11.5,
                              fontWeight: 700,
                              color: ACENTO.base,
                              px: 0.75,
                              minWidth: 'auto',
                              flexShrink: 0,
                            }}
                          >
                            {t('primerosPasos.checklist.muestrame', 'Muéstrame')}
                          </Button>
                        )}
                      </Box>
                    )
                  })}
                </Stack>
              </Box>
            ))}
          </Box>

          <Divider />
          <Box sx={{ px: 1.5, py: 1, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <Button
              size="small"
              startIcon={<VisibilityOffOutlined sx={{ fontSize: 15 }} />}
              onClick={() => {
                setAbierto(false)
                actualizar({ checklist_oculto: true })
              }}
              sx={{ fontSize: 11.5, color: VAR.textoTerciario }}
            >
              {t('primerosPasos.checklist.noVolver', 'No volver a mostrar')}
            </Button>
          </Box>
        </Paper>
      )}
    </>
  )
}
