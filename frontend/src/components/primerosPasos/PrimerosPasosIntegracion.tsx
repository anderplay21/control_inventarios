import React, { useEffect, useRef } from 'react'
import { Box, Button, Paper, Stack, Typography, useTheme } from '@mui/material'
import { PlayArrowRounded, CloseRounded } from '@mui/icons-material'
import { useLocation, useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import toast from 'react-hot-toast'
import { ACENTO, PALETA, SUPERFICIE } from '@/config/marca'
import { useAuthStore } from '@/store/authStore'
import { useVisibleWorkspaces } from '@/components/layout/WorkspacePanel'
import { BienvenidaModal } from './BienvenidaModal'
import { ChecklistPrimerosPasos } from './ChecklistPrimerosPasos'
import { obtenerTour } from './registro'
import { usePrimerosPasos, useSincronizadorPrimerosPasos } from './usePrimerosPasos'
import { useTour } from './useTour'

export function PrimerosPasosIntegracion() {
  useSincronizadorPrimerosPasos()

  const theme = useTheme()
  const { t } = useTranslation()
  const { pathname, search } = useLocation()
  const navigate = useNavigate()
  const { isAuthenticated, user, portal } = useAuthStore()
  const visibleWorkspaces = useVisibleWorkspaces()
  const { progreso, cargando, actualizar } = usePrimerosPasos()
  const { estado, iniciar } = useTour()
  const ofrecidosRef = useRef<Set<string>>(new Set())

  const enIngreso =
    /^\/(login|empresa|reservar|portal|scanner-movil|sin-acceso)/.test(pathname) || pathname === '/'

  // Soporte de parámetro ?tour=eam.basico en la URL
  useEffect(() => {
    if (!isAuthenticated || portal || !user || enIngreso) return
    const params = new URLSearchParams(search)
    const tourParam = params.get('tour')
    if (!tourParam) return

    const tour = obtenerTour(tourParam)
    if (tour) {
      iniciar(tour.id)
    }
    params.delete('tour')
    const nuevoSearch = params.toString()
    navigate(`${pathname}${nuevoSearch ? `?${nuevoSearch}` : ''}`, { replace: true })
  }, [enIngreso, iniciar, isAuthenticated, navigate, pathname, portal, search, user])

  // Ofrecer tour la primera vez que entra a un módulo (o si subió la versión)
  useEffect(() => {
    if (
      !isAuthenticated ||
      portal ||
      !user ||
      enIngreso ||
      cargando ||
      progreso.empresa_habilitado === false ||
      !progreso.bienvenida_vista ||
      estado.activo
    ) {
      return
    }

    const ws = visibleWorkspaces.find(w => w.isActive(pathname))
    if (!ws) return

    const tourId = `${ws.id}.basico`
    const tour = obtenerTour(tourId)
    if (!tour) return

    const reg = progreso.tours?.[tourId]
    const yaVistoEnEstaVersion = Boolean(reg && reg.version >= tour.version && reg.estado !== 'en_curso')
    if (yaVistoEnEstaVersion || ofrecidosRef.current.has(tourId)) return

    ofrecidosRef.current.add(tourId)

    const timer = window.setTimeout(() => {
      const nombreMod = t(ws.label)
      toast.custom(
        tst => (
          <Paper
            elevation={8}
            sx={{
              px: 2,
              py: 1.5,
              borderRadius: 3,
              bgcolor: SUPERFICIE.tarjeta,
              border: `1px solid ${PALETA.niebla}`,
              boxShadow: theme.shadows[12],
              maxWidth: 360,
            }}
          >
            <Stack spacing={1}>
              <Typography sx={{ fontSize: 13.5, fontWeight: 700, color: PALETA.tinta }}>
                {t('primerosPasos.ofertaModulo', {
                  modulo: nombreMod,
                  defaultValue: `¿Te mostramos ${nombreMod} en 1 minuto?`,
                })}
              </Typography>
              <Stack direction="row" spacing={1} justifyContent="flex-end">
                <Button
                  size="small"
                  startIcon={<CloseRounded sx={{ fontSize: 15 }} />}
                  onClick={() => {
                    toast.dismiss(tst.id)
                    actualizar({
                      tour_id: tourId,
                      tour: { estado: 'saltado', paso: 0, version: tour.version },
                    })
                  }}
                  sx={{ fontSize: 12, color: PALETA.grafito }}
                >
                  {t('primerosPasos.ahoraNo', 'Ahora no')}
                </Button>
                <Button
                  size="small"
                  variant="contained"
                  startIcon={<PlayArrowRounded sx={{ fontSize: 15 }} />}
                  onClick={() => {
                    toast.dismiss(tst.id)
                    iniciar(tourId)
                  }}
                  sx={{ fontSize: 12, bgcolor: ACENTO.base }}
                >
                  {t('primerosPasos.verRecorrido', 'Ver recorrido')}
                </Button>
              </Stack>
            </Stack>
          </Paper>
        ),
        { id: `oferta-${tourId}`, duration: 9000, position: 'bottom-left' }
      )
    }, 650)

    return () => window.clearTimeout(timer)
  }, [
    actualizar,
    cargando,
    enIngreso,
    estado.activo,
    iniciar,
    isAuthenticated,
    pathname,
    portal,
    progreso.bienvenida_vista,
    progreso.empresa_habilitado,
    progreso.tours,
    t,
    theme.shadows,
    user,
    visibleWorkspaces,
  ])

  return (
    <Box component="span">
      <BienvenidaModal />
      <ChecklistPrimerosPasos />
    </Box>
  )
}
