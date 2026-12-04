import React from 'react'
import {
  Box, Button, Chip, Dialog, DialogContent, Stack, Typography, alpha, useTheme,
} from '@mui/material'
import { PlayArrowRounded, ExploreOutlined, AutoAwesomeRounded } from '@mui/icons-material'
import { useLocation, useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { ACENTO, MARCA, PALETA, SUPERFICIE, VAR } from '@/config/marca'
import { useAuthStore } from '@/store/authStore'
import { useVisibleWorkspaces } from '@/components/layout/WorkspacePanel'
import { obtenerTour } from './registro'
import { usePrimerosPasos } from './usePrimerosPasos'
import { useTour } from './useTour'

export function BienvenidaModal() {
  const theme = useTheme()
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const { isAuthenticated, user, portal } = useAuthStore()
  const visibleWorkspaces = useVisibleWorkspaces()
  const { progreso, cargando, actualizar } = usePrimerosPasos()
  const { estado, iniciar } = useTour()

  const enRutaPublica =
    /^\/(login|empresa|reservar|portal|scanner-movil|sin-acceso)/.test(pathname) || pathname === '/'

  const visible =
    isAuthenticated &&
    !portal &&
    Boolean(user) &&
    !enRutaPublica &&
    !cargando &&
    progreso.empresa_habilitado !== false &&
    !progreso.bienvenida_vista &&
    !estado.activo

  if (!visible) return null

  const marcarVista = () => {
    actualizar({ bienvenida_vista: true })
  }

  const iniciarRecorridoGeneral = () => {
    marcarVista()
    iniciar('plataforma.basico')
  }

  const elegirModulo = (wsId: string, path: string) => {
    marcarVista()
    navigate(path)
    const tourModulo = obtenerTour(`${wsId}.basico`)
    if (tourModulo) {
      window.setTimeout(() => iniciar(tourModulo.id), 180)
    }
  }

  return (
    <Dialog
      open={visible}
      onClose={marcarVista}
      maxWidth="sm"
      fullWidth
      sx={{ zIndex: theme.zIndex.modal }}
      PaperProps={{
        sx: {
          borderRadius: 4,
          overflow: 'hidden',
          bgcolor: VAR.superficieElevada,
          boxShadow: theme.shadows[20],
          border: `1px solid ${VAR.divisor}`,
        },
      }}
    >
      {/* Cabecera de marca */}
      <Box
        sx={{
          px: 3,
          py: 2.5,
          background: `linear-gradient(135deg, ${PALETA.abismo} 0%, ${SUPERFICIE.barra} 100%)`,
          color: PALETA.lienzo,
          borderBottom: `1px solid ${SUPERFICIE.divisorOscuro}`,
        }}
      >
        <Stack direction="row" alignItems="center" spacing={1.5}>
          <Box
            sx={{
              width: 38,
              height: 38,
              borderRadius: '11px',
              background: `linear-gradient(135deg, ${ACENTO.base} 0%, ${ACENTO.profundo} 100%)`,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              flexShrink: 0,
            }}
          >
            <AutoAwesomeRounded sx={{ fontSize: 20, color: PALETA.lienzo }} />
          </Box>
          <Box>
            <Typography sx={{ fontSize: 11, fontWeight: 700, letterSpacing: '0.14em', color: ACENTO.claro }}>
              {MARCA.logotipo}
            </Typography>
            <Typography sx={{ fontSize: 12, color: 'rgba(255,255,255,0.68)' }}>
              {MARCA.lema}
            </Typography>
          </Box>
        </Stack>
      </Box>

      <DialogContent sx={{ p: 3 }}>
        <Typography variant="h4" sx={{ fontWeight: 800, color: VAR.textoPrincipal, mb: 0.75 }}>
          {t('primerosPasos.bienvenida.hola', {
            nombre: user?.nombre ?? '',
            defaultValue: `¡Hola${user?.nombre ? `, ${user.nombre}` : ''}!`,
          })}
        </Typography>
        <Typography sx={{ fontSize: 14, color: VAR.textoSecundario, mb: 2.5 }}>
          {t(
            'primerosPasos.bienvenida.subtitulo',
            'Preparamos un recorrido rápido para que domines tu espacio de trabajo desde el primer minuto.'
          )}
        </Typography>

        <Typography sx={{ fontSize: 12.5, fontWeight: 700, color: VAR.textoPrincipal, mb: 1.25 }}>
          {t('primerosPasos.bienvenida.pregunta', '¿Qué quieres lograr primero?')}
        </Typography>

        <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1, mb: 3 }}>
          {visibleWorkspaces.map(ws => (
            <Chip
              key={ws.id}
              label={t(ws.label)}
              clickable
              onClick={() => elegirModulo(ws.id, ws.path)}
              sx={{
                fontWeight: 600,
                fontSize: 12.5,
                bgcolor: alpha(ws.color, 0.08),
                color: VAR.textoPrincipal,
                border: `1px solid ${alpha(ws.color, 0.28)}`,
                '&:hover': {
                  bgcolor: alpha(ws.color, 0.16),
                  borderColor: ws.color,
                },
              }}
            />
          ))}
        </Box>

        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.25} justifyContent="flex-end">
          <Button
            variant="outlined"
            startIcon={<ExploreOutlined />}
            onClick={marcarVista}
            sx={{ color: VAR.textoSecundario }}
          >
            {t('primerosPasos.bienvenida.explorar', 'Explorar por mi cuenta')}
          </Button>
          <Button
            variant="contained"
            startIcon={<PlayArrowRounded />}
            onClick={iniciarRecorridoGeneral}
            sx={{ bgcolor: ACENTO.base }}
          >
            {t('primerosPasos.bienvenida.iniciarTour', 'Hacer el recorrido (2 min)')}
          </Button>
        </Stack>
      </DialogContent>
    </Dialog>
  )
}
