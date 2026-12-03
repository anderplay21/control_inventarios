import React from 'react'
import {
  Box, Card, Chip, Stack, ToggleButton, ToggleButtonGroup, Typography, alpha,
} from '@mui/material'
import { AutoAwesomeOutlined } from '@mui/icons-material'
import { useTranslation } from 'react-i18next'
import { ACENTO, PALETA, SUPERFICIE } from '@/config/marca'
import { useModoRendimiento, type PreferenciaEfectos } from './useModoRendimiento'

export function EfectosVisualesCard() {
  const { t } = useTranslation()
  const { preferencia, modo, setPreferencia } = useModoRendimiento()

  return (
    <Card
      sx={{
        borderRadius: 4,
        overflow: 'hidden',
        border: `1px solid ${PALETA.niebla}`,
        bgcolor: SUPERFICIE.tarjeta,
      }}
    >
      <Box
        sx={{
          px: 3,
          py: 2.25,
          background: `linear-gradient(135deg, ${alpha(ACENTO.base, 0.1)} 0%, ${alpha(ACENTO.base, 0.03)} 100%)`,
          borderBottom: `1px solid ${PALETA.niebla}`,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 1.5,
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
            <AutoAwesomeOutlined sx={{ color: ACENTO.base, fontSize: 20 }} />
          </Box>
          <Box>
            <Typography sx={{ fontWeight: 700, fontSize: 15, color: PALETA.tinta }}>
              {t('movimiento.titulo', 'Efectos visuales')}
            </Typography>
            <Typography sx={{ fontSize: 12, color: PALETA.grafito }}>
              {t('movimiento.descripcion', 'Ajusta las animaciones y la atmósfera según tu equipo')}
            </Typography>
          </Box>
        </Stack>

        <Chip
          size="small"
          label={
            modo === 'alto'
              ? t('movimiento.estadoAlto', 'Activo: Completos')
              : t('movimiento.estadoReducido', 'Activo: Reducidos')
          }
          sx={{
            fontWeight: 700,
            fontSize: 11,
            bgcolor: alpha(ACENTO.base, 0.1),
            color: ACENTO.profundo,
          }}
        />
      </Box>

      <Box sx={{ p: 3 }}>
        <ToggleButtonGroup
          exclusive
          fullWidth
          value={preferencia}
          onChange={(_e, val: PreferenciaEfectos | null) => {
            if (val) setPreferencia(val)
          }}
          aria-label={t('movimiento.titulo', 'Efectos visuales')}
          sx={{ mb: 1.5 }}
        >
          <ToggleButton value="auto">
            {t('movimiento.auto', 'Automático')}
          </ToggleButton>
          <ToggleButton value="alto">
            {t('movimiento.completos', 'Completos')}
          </ToggleButton>
          <ToggleButton value="reducido">
            {t('movimiento.reducidos', 'Reducidos')}
          </ToggleButton>
        </ToggleButtonGroup>

        <Typography sx={{ fontSize: 12, color: PALETA.grafito }}>
          {t(
            'movimiento.ayuda',
            'En modo automático, TittanWare reduce efectos si tu equipo tiene pocos recursos, ahorro de datos o preferencia de movimiento reducido.'
          )}
        </Typography>
      </Box>
    </Card>
  )
}
