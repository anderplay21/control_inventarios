import React, { useMemo, useState } from 'react'
import {
  Box, Chip, Dialog, DialogContent, DialogTitle, Divider, IconButton, InputAdornment,
  ListItemIcon, ListItemText, Menu, MenuItem, Select, Stack, TextField, Tooltip,
  Typography, alpha, useTheme,
} from '@mui/material'
import {
  HelpOutlineRounded, PlayCircleOutlineRounded, MenuBookOutlined, ChecklistRounded,
  AutoAwesomeRounded, RestartAltRounded, SearchRounded, CheckCircleRounded,
  CloseRounded,
} from '@mui/icons-material'
import { useLocation } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import toast from 'react-hot-toast'
import { ACENTO, ESTADO, PALETA, SUPERFICIE } from '@/config/marca'
import { useAuthStore } from '@/store/authStore'
import { useVisibleWorkspaces } from '@/components/layout/WorkspacePanel'
import { abrirTittanBot } from '@/components/tittanbot/TittanBot'
import { TODOS_LOS_TOURS, infoModuloTour } from './registro'
import { usePrimerosPasos } from './usePrimerosPasos'
import { useTour } from './useTour'

export function CentroAyuda({ buttonSx }: { buttonSx?: Record<string, unknown> }) {
  const theme = useTheme()
  const { t } = useTranslation()
  const { pathname } = useLocation()
  const { user, portal } = useAuthStore()
  const visibleWorkspaces = useVisibleWorkspaces()
  const { progreso, actualizar, reiniciar } = usePrimerosPasos()
  const { iniciar } = useTour()

  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const [catalogoAbierto, setCatalogoAbierto] = useState(false)
  const [busqueda, setBusqueda] = useState('')
  const [filtroModulo, setFiltroModulo] = useState<string>('todos')

  const puedeTittanBot =
    !portal &&
    Boolean(user) &&
    (user?.rol === 'ADMINISTRADOR' || Boolean(user?.permisos?.asistente))

  const toursDisponibles = useMemo(() => {
    const visibles = new Set(['plataforma', ...visibleWorkspaces.map(w => w.id)])
    const esAdmin = user?.rol === 'ADMINISTRADOR'
    return TODOS_LOS_TOURS.filter(tour => {
      if (!visibles.has(tour.modulo)) return false
      const pasosVisibles = tour.pasos.filter(p => !p.permiso || esAdmin || user?.permisos?.[p.permiso])
      return pasosVisibles.length > 0
    })
  }, [user, visibleWorkspaces])

  const moduloActual = useMemo(
    () => visibleWorkspaces.find(w => w.isActive(pathname))?.id ?? 'plataforma',
    [pathname, visibleWorkspaces]
  )

  const toursDelModulo = useMemo(
    () => toursDisponibles.filter(tour => tour.modulo === moduloActual),
    [moduloActual, toursDisponibles]
  )

  const toursFiltrados = useMemo(() => {
    const q = busqueda.trim().toLowerCase()
    return toursDisponibles.filter(tour => {
      if (filtroModulo !== 'todos' && tour.modulo !== filtroModulo) return false
      if (!q) return true
      const titulo = t(tour.titulo).toLowerCase()
      const desc = t(tour.descripcion).toLowerCase()
      return titulo.includes(q) || desc.includes(q) || tour.id.toLowerCase().includes(q)
    })
  }, [busqueda, filtroModulo, t, toursDisponibles])

  if (progreso.empresa_habilitado === false) return null

  const lanzarTour = (tourId: string) => {
    setAnchor(null)
    setCatalogoAbierto(false)
    iniciar(tourId)
  }

  return (
    <>
      <Tooltip title={t('primerosPasos.ayuda.titulo', 'Centro de ayuda')}>
        <IconButton
          data-tour="plataforma.ayuda"
          size="small"
          aria-label={t('primerosPasos.ayuda.titulo', 'Centro de ayuda')}
          onClick={e => setAnchor(e.currentTarget)}
          sx={buttonSx}
        >
          <HelpOutlineRounded fontSize="small" />
        </IconButton>
      </Tooltip>

      <Menu
        anchorEl={anchor}
        open={Boolean(anchor)}
        onClose={() => setAnchor(null)}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
        transformOrigin={{ vertical: 'top', horizontal: 'right' }}
        PaperProps={{
          elevation: 8,
          sx: {
            mt: 0.75,
            minWidth: 270,
            borderRadius: 3,
            border: `1px solid ${PALETA.niebla}`,
            boxShadow: theme.shadows[12],
          },
        }}
      >
        <Box sx={{ px: 2, py: 1 }}>
          <Typography sx={{ fontSize: 11, fontWeight: 800, color: PALETA.acero, letterSpacing: '0.06em', textTransform: 'uppercase' }}>
            {t('primerosPasos.ayuda.titulo', 'Centro de ayuda')}
          </Typography>
        </Box>

        {toursDelModulo.map(tour => (
          <MenuItem key={tour.id} onClick={() => lanzarTour(tour.id)}>
            <ListItemIcon>
              <PlayCircleOutlineRounded fontSize="small" sx={{ color: ACENTO.base }} />
            </ListItemIcon>
            <ListItemText
              primary={t(tour.titulo)}
              secondary={`${tour.duracionMin} min · ${t('primerosPasos.ayuda.esteModulo', 'Este módulo')}`}
              primaryTypographyProps={{ fontSize: 13.5, fontWeight: 600 }}
              secondaryTypographyProps={{ fontSize: 11.5 }}
            />
          </MenuItem>
        ))}

        {toursDelModulo.length === 0 && (
          <MenuItem onClick={() => lanzarTour('plataforma.basico')}>
            <ListItemIcon>
              <PlayCircleOutlineRounded fontSize="small" sx={{ color: ACENTO.base }} />
            </ListItemIcon>
            <ListItemText
              primary={t('tours.plataforma.basico.titulo', 'Recorrido general de TittanWare')}
              secondary="2 min"
              primaryTypographyProps={{ fontSize: 13.5, fontWeight: 600 }}
              secondaryTypographyProps={{ fontSize: 11.5 }}
            />
          </MenuItem>
        )}

        <Divider sx={{ my: 0.5 }} />

        <MenuItem
          onClick={() => {
            setAnchor(null)
            setCatalogoAbierto(true)
          }}
        >
          <ListItemIcon>
            <MenuBookOutlined fontSize="small" sx={{ color: PALETA.grafito }} />
          </ListItemIcon>
          <ListItemText
            primary={t('primerosPasos.ayuda.todosTutoriales', 'Todos los tutoriales')}
            primaryTypographyProps={{ fontSize: 13.5 }}
          />
        </MenuItem>

        <MenuItem
          onClick={() => {
            setAnchor(null)
            actualizar({ checklist_oculto: false })
            toast.success(t('primerosPasos.ayuda.checklistActivado', 'Lista de Primeros pasos activada'))
          }}
        >
          <ListItemIcon>
            <ChecklistRounded fontSize="small" sx={{ color: PALETA.grafito }} />
          </ListItemIcon>
          <ListItemText
            primary={t('primerosPasos.ayuda.primerosPasos', 'Primeros pasos')}
            primaryTypographyProps={{ fontSize: 13.5 }}
          />
        </MenuItem>

        {puedeTittanBot && (
          <MenuItem
            onClick={() => {
              setAnchor(null)
              abrirTittanBot()
            }}
          >
            <ListItemIcon>
              <AutoAwesomeRounded fontSize="small" sx={{ color: ACENTO.base }} />
            </ListItemIcon>
            <ListItemText
              primary={t('primerosPasos.ayuda.preguntarBot', 'Preguntar a TittanBot')}
              primaryTypographyProps={{ fontSize: 13.5 }}
            />
          </MenuItem>
        )}

        <Divider sx={{ my: 0.5 }} />

        <MenuItem
          onClick={() => {
            setAnchor(null)
            reiniciar()
            toast.success(t('primerosPasos.ayuda.reiniciados', 'Tutoriales reiniciados'))
          }}
        >
          <ListItemIcon>
            <RestartAltRounded fontSize="small" sx={{ color: PALETA.acero }} />
          </ListItemIcon>
          <ListItemText
            primary={t('primerosPasos.ayuda.reiniciar', 'Reiniciar tutoriales')}
            primaryTypographyProps={{ fontSize: 13.5, color: PALETA.grafito }}
          />
        </MenuItem>
      </Menu>

      {/* Catálogo de todos los tutoriales */}
      <Dialog
        open={catalogoAbierto}
        onClose={() => setCatalogoAbierto(false)}
        maxWidth="md"
        fullWidth
        PaperProps={{
          sx: {
            borderRadius: 4,
            bgcolor: SUPERFICIE.tarjeta,
            boxShadow: theme.shadows[20],
          },
        }}
      >
        <DialogTitle sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', pb: 1.5 }}>
          <Box>
            <Typography variant="h5" sx={{ fontWeight: 800 }}>
              {t('primerosPasos.ayuda.todosTutoriales', 'Todos los tutoriales')}
            </Typography>
            <Typography sx={{ fontSize: 13, color: PALETA.grafito }}>
              {t('primerosPasos.ayuda.catalogoSubtitulo', 'Elige cualquier guía interactiva para aprender paso a paso.')}
            </Typography>
          </Box>
          <IconButton onClick={() => setCatalogoAbierto(false)} aria-label={t('primerosPasos.cerrarTutorial', 'Cerrar')}>
            <CloseRounded />
          </IconButton>
        </DialogTitle>

        <DialogContent dividers sx={{ bgcolor: SUPERFICIE.contenido }}>
          <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5} sx={{ mb: 2.5 }}>
            <TextField
              size="small"
              fullWidth
              value={busqueda}
              onChange={e => setBusqueda(e.target.value)}
              placeholder={t('primerosPasos.ayuda.buscarPlaceholder', 'Buscar tutorial...')}
              InputProps={{
                startAdornment: (
                  <InputAdornment position="start">
                    <SearchRounded fontSize="small" sx={{ color: PALETA.acero }} />
                  </InputAdornment>
                ),
              }}
              sx={{ bgcolor: SUPERFICIE.tarjeta, borderRadius: 2 }}
            />
            <Select
              size="small"
              value={filtroModulo}
              onChange={e => setFiltroModulo(e.target.value)}
              sx={{ minWidth: 200, bgcolor: SUPERFICIE.tarjeta, borderRadius: 2 }}
            >
              <MenuItem value="todos">{t('primerosPasos.ayuda.todosModulos', 'Todos los módulos')}</MenuItem>
              <MenuItem value="plataforma">{t('primerosPasos.plataforma', 'Plataforma')}</MenuItem>
              {visibleWorkspaces.map(ws => (
                <MenuItem key={ws.id} value={ws.id}>
                  {t(ws.label)}
                </MenuItem>
              ))}
            </Select>
          </Stack>

          <Box
            sx={{
              display: 'grid',
              gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, 1fr)' },
              gap: 1.5,
            }}
          >
            {toursFiltrados.map(tour => {
              const modInfo = infoModuloTour(tour.modulo)
              const reg = progreso.tours?.[tour.id]
              const completado = reg?.estado === 'completado' && reg?.version >= tour.version
              return (
                <Box
                  key={tour.id}
                  onClick={() => lanzarTour(tour.id)}
                  role="button"
                  tabIndex={0}
                  onKeyDown={e => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault()
                      lanzarTour(tour.id)
                    }
                  }}
                  sx={{
                    p: 2,
                    borderRadius: 3,
                    bgcolor: SUPERFICIE.tarjeta,
                    border: `1px solid ${PALETA.niebla}`,
                    cursor: 'pointer',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 1,
                    transition: 'border-color 0.15s ease, box-shadow 0.15s ease',
                    '&:hover': {
                      borderColor: ACENTO.base,
                      boxShadow: theme.shadows[4],
                    },
                  }}
                >
                  <Stack direction="row" alignItems="center" justifyContent="space-between" spacing={1}>
                    <Chip
                      size="small"
                      label={t(modInfo.nombreKey, tour.modulo)}
                      sx={{
                        height: 20,
                        fontSize: 10.5,
                        fontWeight: 700,
                        bgcolor: alpha(modInfo.color, 0.12),
                        color: modInfo.color,
                      }}
                    />
                    <Stack direction="row" alignItems="center" spacing={0.5}>
                      {completado && <CheckCircleRounded sx={{ fontSize: 16, color: ESTADO.exito }} />}
                      <Typography sx={{ fontSize: 11, fontWeight: 600, color: PALETA.acero }}>
                        {tour.duracionMin} min · {tour.pasos.length} pasos
                      </Typography>
                    </Stack>
                  </Stack>

                  <Typography sx={{ fontSize: 14, fontWeight: 700, color: PALETA.tinta }}>
                    {t(tour.titulo)}
                  </Typography>
                  <Typography sx={{ fontSize: 12.5, color: PALETA.grafito, flex: 1 }}>
                    {t(tour.descripcion)}
                  </Typography>
                </Box>
              )
            })}
          </Box>

          {toursFiltrados.length === 0 && (
            <Typography sx={{ py: 4, textAlign: 'center', color: PALETA.acero, fontSize: 13.5 }}>
              {t('primerosPasos.ayuda.sinResultados', 'No hay tutoriales que coincidan con tu búsqueda.')}
            </Typography>
          )}
        </DialogContent>
      </Dialog>
    </>
  )
}
