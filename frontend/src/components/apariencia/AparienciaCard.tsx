import React from 'react'
import { Box, Card, Chip, Stack, Typography, alpha } from '@mui/material'
import { PaletteOutlined, CheckCircleRounded } from '@mui/icons-material'
import { useTranslation } from 'react-i18next'
import { ACENTO, ARMAZON, TEMAS, VAR } from '@/config/marca'
import { useApariencia, type ModoApariencia } from '@/store/aparienciaStore'

interface OpcionModo {
  id: ModoApariencia
  tituloKey: string
  tituloDefault: string
  descKey: string
  descDefault: string
  armazonBg: string
  contenidoBg: string
  tarjetaBg: string
  borde: string
}

const OPCIONES: OpcionModo[] = [
  {
    id: 'claro',
    tituloKey: 'apariencia.claro',
    tituloDefault: 'Claro',
    descKey: 'apariencia.claroDesc',
    descDefault: 'Armazón y contenido claros',
    armazonBg: ARMAZON.claro.espacios,
    contenidoBg: TEMAS.claro.fondo,
    tarjetaBg: TEMAS.claro.superficie,
    borde: TEMAS.claro.borde,
  },
  {
    id: 'escenario',
    tituloKey: 'apariencia.escenario',
    tituloDefault: 'Escenario',
    descKey: 'apariencia.escenarioDesc',
    descDefault: 'Armazón oscuro, trabajo claro',
    armazonBg: ARMAZON.oscuro.espacios,
    contenidoBg: TEMAS.claro.fondo,
    tarjetaBg: TEMAS.claro.superficie,
    borde: TEMAS.claro.borde,
  },
  {
    id: 'oscuro',
    tituloKey: 'apariencia.oscuro',
    tituloDefault: 'Oscuro',
    descKey: 'apariencia.oscuroDesc',
    descDefault: 'Armazón y contenido oscuros',
    armazonBg: ARMAZON.oscuro.espacios,
    contenidoBg: TEMAS.oscuro.fondo,
    tarjetaBg: TEMAS.oscuro.superficie,
    borde: TEMAS.oscuro.borde,
  },
  {
    id: 'auto',
    tituloKey: 'apariencia.auto',
    tituloDefault: 'Automático',
    descKey: 'apariencia.autoDesc',
    descDefault: 'Sigue al sistema operativo',
    armazonBg: ARMAZON.oscuro.barra,
    contenidoBg: TEMAS.oscuro.superficieElevada,
    tarjetaBg: TEMAS.claro.superficie,
    borde: TEMAS.claro.borde,
  },
]

function MiniaturaModo({ op }: { op: OpcionModo }) {
  return (
    <Box
      aria-hidden="true"
      sx={{
        width: '100%',
        height: 64,
        borderRadius: 2,
        overflow: 'hidden',
        border: `1px solid ${op.borde}`,
        display: 'flex',
        flexDirection: 'column',
        bgcolor: op.contenidoBg,
      }}
    >
      {/* Cabecera */}
      <Box sx={{ height: 12, bgcolor: op.armazonBg, borderBottom: `1px solid ${op.borde}` }} />
      <Box sx={{ flex: 1, display: 'flex' }}>
        {/* Panel lateral */}
        <Box sx={{ width: 22, bgcolor: op.armazonBg, borderRight: `1px solid ${op.borde}` }} />
        {/* Contenido */}
        <Box sx={{ flex: 1, p: 0.75, display: 'flex', flexDirection: 'column', gap: 0.5 }}>
          <Box sx={{ height: 6, width: '55%', borderRadius: 1, bgcolor: ACENTO.base }} />
          <Box
            sx={{
              flex: 1,
              borderRadius: 1,
              bgcolor: op.tarjetaBg,
              border: `1px solid ${op.borde}`,
            }}
          />
        </Box>
      </Box>
    </Box>
  )
}

export function AparienciaCard() {
  const { t } = useTranslation()
  const { modo, setModo } = useApariencia()

  return (
    <Card
      sx={{
        borderRadius: 4,
        overflow: 'hidden',
        border: `1px solid ${VAR.divisor}`,
        bgcolor: VAR.superficie,
      }}
    >
      <Box
        sx={{
          px: 3,
          py: 2.25,
          background: `linear-gradient(135deg, ${alpha(ACENTO.base, 0.1)} 0%, ${alpha(ACENTO.base, 0.03)} 100%)`,
          borderBottom: `1px solid ${VAR.divisor}`,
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
            <PaletteOutlined sx={{ color: VAR.acento, fontSize: 20 }} />
          </Box>
          <Box>
            <Typography sx={{ fontWeight: 700, fontSize: 15, color: VAR.textoPrincipal }}>
              {t('apariencia.titulo', 'Apariencia')}
            </Typography>
            <Typography sx={{ fontSize: 12, color: VAR.textoSecundario }}>
              {t('apariencia.descripcion', 'Elige cómo prefieres ver el armazón y tus pantallas de trabajo')}
            </Typography>
          </Box>
        </Stack>

        <Chip
          size="small"
          label={t(`apariencia.${modo}`, modo)}
          sx={{
            fontWeight: 700,
            fontSize: 11,
            bgcolor: VAR.acentoSuave,
            color: VAR.acentoTexto,
          }}
        />
      </Box>

      <Box sx={{ p: 3 }}>
        <Box
          role="radiogroup"
          aria-label={t('apariencia.titulo', 'Apariencia')}
          sx={{
            display: 'grid',
            gridTemplateColumns: { xs: 'repeat(2, 1fr)', sm: 'repeat(4, 1fr)' },
            gap: 1.5,
          }}
        >
          {OPCIONES.map(op => {
            const activo = modo === op.id
            return (
              <Box
                key={op.id}
                component="button"
                type="button"
                role="radio"
                aria-checked={activo}
                onClick={() => setModo(op.id)}
                sx={{
                  p: 1.25,
                  borderRadius: 3,
                  border: `2px solid ${activo ? ACENTO.base : VAR.divisor}`,
                  bgcolor: activo ? VAR.acentoSuave : VAR.fondoSutil,
                  cursor: 'pointer',
                  textAlign: 'left',
                  font: 'inherit',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 1,
                  transition: 'border-color 150ms ease, background-color 150ms ease',
                  '&:hover': { borderColor: ACENTO.base },
                  '&:focus-visible': { outline: `2px solid ${ACENTO.base}`, outlineOffset: 2 },
                }}
              >
                <MiniaturaModo op={op} />
                <Box>
                  <Stack direction="row" alignItems="center" justifyContent="space-between" spacing={0.5}>
                    <Typography sx={{ fontSize: 13, fontWeight: 700, color: VAR.textoPrincipal }}>
                      {t(op.tituloKey, op.tituloDefault)}
                    </Typography>
                    {activo && <CheckCircleRounded sx={{ fontSize: 15, color: VAR.acento }} />}
                  </Stack>
                  <Typography sx={{ fontSize: 11, color: VAR.textoSecundario, lineHeight: 1.3 }}>
                    {t(op.descKey, op.descDefault)}
                  </Typography>
                </Box>
              </Box>
            )
          })}
        </Box>
      </Box>
    </Card>
  )
}
