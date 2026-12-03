import React from 'react'
import {
  Box, Button, Card, Chip, Divider, LinearProgress, Stack, Switch, Typography, alpha,
} from '@mui/material'
import { SchoolOutlined, RefreshRounded, TrendingUpRounded, WarningAmberRounded } from '@mui/icons-material'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { useTranslation } from 'react-i18next'
import { ACENTO, ESTADO, PALETA, SUPERFICIE } from '@/config/marca'
import { useAuthStore } from '@/store/authStore'
import { primerosPasosApi } from '@/api/primerosPasos'
import { obtenerTour } from './registro'
import { QUERY_KEY_PRIMEROS_PASOS } from './usePrimerosPasos'

export function AdminPrimerosPasos() {
  const { user } = useAuthStore()
  const { t } = useTranslation()
  const qc = useQueryClient()

  const esAdmin = user?.rol === 'ADMINISTRADOR'

  const { data: config } = useQuery({
    queryKey: ['primeros-pasos', 'config'],
    queryFn: () => primerosPasosApi.obtenerConfig(),
    enabled: esAdmin,
  })

  const { data: metricas } = useQuery({
    queryKey: ['primeros-pasos', 'metricas'],
    queryFn: () => primerosPasosApi.obtenerMetricas(),
    enabled: esAdmin,
  })

  const mutConfig = useMutation({
    mutationFn: (payload: { habilitado?: boolean; forzar_todos?: boolean }) =>
      primerosPasosApi.actualizarConfig(payload),
    onSuccess: (_data, vars) => {
      qc.invalidateQueries({ queryKey: ['primeros-pasos', 'config'] })
      qc.invalidateQueries({ queryKey: QUERY_KEY_PRIMEROS_PASOS })
      if (vars.forzar_todos) {
        toast.success('Se volverá a mostrar Primeros pasos a todos los usuarios')
      } else {
        toast.success('Configuración de Primeros pasos actualizada')
      }
    },
    onError: () => toast.error('No se pudo actualizar la configuración'),
  })

  if (!esAdmin) return null

  const habilitado = config?.habilitado ?? true
  const pct = metricas?.porcentaje_completado ?? 0

  return (
    <Card
      sx={{
        mt: 3,
        maxWidth: 680,
        borderRadius: 4,
        overflow: 'hidden',
        border: `1px solid ${PALETA.niebla}`,
        bgcolor: SUPERFICIE.tarjeta,
      }}
    >
      {/* Cabecera */}
      <Box
        sx={{
          px: 3,
          py: 2.25,
          background: `linear-gradient(135deg, ${alpha(ACENTO.base, 0.1)} 0%, ${alpha(ACENTO.base, 0.03)} 100%)`,
          borderBottom: `1px solid ${PALETA.niebla}`,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 2,
          flexWrap: 'wrap',
        }}
      >
        <Stack direction="row" alignItems="center" spacing={1.5}>
          <Box
            sx={{
              width: 38,
              height: 38,
              borderRadius: '10px',
              bgcolor: alpha(ACENTO.base, 0.14),
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
            }}
          >
            <SchoolOutlined sx={{ color: ACENTO.base, fontSize: 20 }} />
          </Box>
          <Box>
            <Typography sx={{ fontWeight: 700, fontSize: 15, color: PALETA.tinta }}>
              Primeros pasos y tutoriales interactivos
            </Typography>
            <Typography sx={{ fontSize: 12, color: PALETA.grafito }}>
              Controla la incorporación guiada de tu empresa y consulta su avance
            </Typography>
          </Box>
        </Stack>

        <Stack direction="row" alignItems="center" spacing={1}>
          <Typography sx={{ fontSize: 12.5, fontWeight: 600, color: habilitado ? ACENTO.base : PALETA.acero }}>
            {habilitado ? 'Activo' : 'Desactivado'}
          </Typography>
          <Switch
            checked={habilitado}
            disabled={mutConfig.isPending}
            onChange={e => mutConfig.mutate({ habilitado: e.target.checked })}
            color="primary"
          />
        </Stack>
      </Box>

      <Box sx={{ p: 3 }}>
        {/* Acción global */}
        <Stack
          direction={{ xs: 'column', sm: 'row' }}
          alignItems={{ xs: 'stretch', sm: 'center' }}
          justifyContent="space-between"
          spacing={1.5}
          sx={{ mb: 2.5 }}
        >
          <Box>
            <Typography sx={{ fontSize: 13.5, fontWeight: 600, color: PALETA.tinta }}>
              Relanzar incorporación a todo el equipo
            </Typography>
            <Typography sx={{ fontSize: 12, color: PALETA.grafito }}>
              Vuelve a mostrar la bienvenida y la lista de Primeros pasos a todos los usuarios.
            </Typography>
          </Box>
          <Button
            variant="outlined"
            size="small"
            startIcon={<RefreshRounded />}
            disabled={mutConfig.isPending || !habilitado}
            onClick={() => mutConfig.mutate({ forzar_todos: true })}
            sx={{ flexShrink: 0 }}
          >
            Volver a mostrar a todos
          </Button>
        </Stack>

        <Divider sx={{ my: 2 }} />

        {/* Métricas */}
        <Stack direction="row" alignItems="center" spacing={1} sx={{ mb: 1.5 }}>
          <TrendingUpRounded sx={{ fontSize: 18, color: ACENTO.base }} />
          <Typography sx={{ fontSize: 13.5, fontWeight: 700, color: PALETA.tinta }}>
            Métricas de adopción
          </Typography>
        </Stack>

        <Box
          sx={{
            p: 2,
            borderRadius: 3,
            bgcolor: SUPERFICIE.contenido,
            border: `1px solid ${PALETA.niebla}`,
            mb: 2,
          }}
        >
          <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mb: 1 }}>
            <Typography sx={{ fontSize: 13, color: PALETA.grafito }}>
              Usuarios que completaron el recorrido general
            </Typography>
            <Typography sx={{ fontSize: 16, fontWeight: 800, color: ACENTO.base }}>
              {pct}%
            </Typography>
          </Stack>
          <LinearProgress
            variant="determinate"
            value={pct}
            sx={{
              height: 6,
              borderRadius: 99,
              bgcolor: ACENTO.vapor,
              '& .MuiLinearProgress-bar': { bgcolor: ACENTO.base, borderRadius: 99 },
            }}
          />
          <Typography sx={{ fontSize: 11.5, color: PALETA.acero, mt: 0.75 }}>
            {metricas?.usuarios_tour_general_completado ?? 0} de {metricas?.total_usuarios ?? 0} usuarios activos ·{' '}
            {metricas?.usuarios_bienvenida_vista ?? 0} vieron la bienvenida
          </Typography>
        </Box>

        {/* Tours más abandonados y paso exacto */}
        <Typography sx={{ fontSize: 12.5, fontWeight: 700, color: PALETA.tinta, mb: 1 }}>
          Tours más abandonados (y paso de abandono)
        </Typography>

        {!metricas?.abandonos?.length ? (
          <Typography sx={{ fontSize: 12.5, color: PALETA.acero }}>
            Aún no hay abandonos registrados.
          </Typography>
        ) : (
          <Stack spacing={0.75}>
            {metricas.abandonos.slice(0, 6).map((ab, idx) => {
              const tour = obtenerTour(ab.tour_id)
              return (
                <Box
                  key={`${ab.tour_id}-${ab.paso}-${idx}`}
                  sx={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    px: 1.5,
                    py: 1,
                    borderRadius: 2,
                    bgcolor: SUPERFICIE.contenido,
                    border: `1px solid ${PALETA.niebla}`,
                  }}
                >
                  <Stack direction="row" alignItems="center" spacing={1}>
                    <WarningAmberRounded sx={{ fontSize: 16, color: ESTADO.alerta }} />
                    <Typography sx={{ fontSize: 12.5, fontWeight: 600, color: PALETA.tinta }}>
                      {tour ? t(tour.titulo) : ab.tour_id}
                    </Typography>
                  </Stack>
                  <Stack direction="row" alignItems="center" spacing={1}>
                    <Chip
                      size="small"
                      label={`Paso ${ab.paso + 1}`}
                      sx={{ height: 20, fontSize: 11, fontWeight: 600 }}
                    />
                    <Typography sx={{ fontSize: 12, fontWeight: 700, color: PALETA.grafito }}>
                      {ab.total} {ab.total === 1 ? 'vez' : 'veces'}
                    </Typography>
                  </Stack>
                </Box>
              )
            })}
          </Stack>
        )}
      </Box>
    </Card>
  )
}
