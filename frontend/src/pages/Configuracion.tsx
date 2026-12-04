import React from 'react'
import { useTranslation } from 'react-i18next'
import {
  Box, Card, Typography, alpha,
} from '@mui/material'
import { Language as LanguageIcon } from '@mui/icons-material'
import { Layout } from '@/components/layout/Layout'
import { LanguageSelector } from '@/components/LanguageSelector'
import { SUPPORTED_LANGUAGES } from '@/i18n'

import { COLOR_MODULO, VAR } from '@/config/marca'
import { AdminCatalogos } from '@/components/catalogo/AdminCatalogos'
import { LogoEmpresa } from '@/components/LogoEmpresa'
import { DestinatariosInformes } from '@/components/mensajeria/Mensajeria'
import { AdminPrimerosPasos } from '@/components/primerosPasos/AdminPrimerosPasos'
import { EfectosVisualesCard } from '@/movimiento/EfectosVisualesCard'
import { AparienciaCard } from '@/components/apariencia/AparienciaCard'
const CARD_BG = '#FFFFFF'
const ACCENT    = '#1A1A1A'
const SECTION_COLOR = COLOR_MODULO

export default function Configuracion() {
  const { t, i18n } = useTranslation()

  const current = SUPPORTED_LANGUAGES.find(l => l.code === i18n.language)
    ?? SUPPORTED_LANGUAGES.find(l => l.code === 'es')!

  return (
    <Layout title={t('config.title')}>
      <Typography variant="body2" sx={{ color: VAR.textoSecundario, mb: 3 }}>
        {t('config.subtitle')}
      </Typography>

      <Box sx={{ display: 'flex', flexDirection: 'column', gap: 3, maxWidth: 680 }}>

        <LogoEmpresa />

        <AparienciaCard />

        <EfectosVisualesCard />

        {/* Language section */}
        <Card sx={{ borderRadius: '16px', overflow: 'hidden', border: '1px solid #E5E7EB' }}>
          {/* Header */}
          <Box sx={{
            px: 3, py: 2.5,
            background: `linear-gradient(135deg, ${alpha(ACCENT, 0.12)} 0%, ${alpha(ACCENT, 0.04)} 100%)`,
            borderBottom: '1px solid #E5E7EB',
            display: 'flex', alignItems: 'center', gap: 1.5,
          }}>
            <Box sx={{
              width: 38, height: 38, borderRadius: '10px',
              bgcolor: alpha(ACCENT, 0.15), display: 'flex', alignItems: 'center', justifyContent: 'center',
            }}>
              <LanguageIcon sx={{ color: ACCENT, fontSize: 20 }} />
            </Box>
            <Box>
              <Typography sx={{ fontWeight: 700, fontSize: 15, color: VAR.textoPrincipal }}>
                {t('config.languageSection')}
              </Typography>
              <Typography sx={{ fontSize: 12, color: VAR.textoSecundario }}>
                {t('config.languageDesc')}
              </Typography>
            </Box>
          </Box>

          {/* Language grid */}
          <Box sx={{ p: 3 }}>
            <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1.5, mb: 2.5 }}>
              {SUPPORTED_LANGUAGES.map(lang => {
                const isActive = lang.code === i18n.language
                return (
                  <Box
                    key={lang.code}
                    onClick={() => i18n.changeLanguage(lang.code)}
                    sx={{
                      display: 'flex', alignItems: 'center', gap: 1,
                      px: 2, py: 1.25,
                      borderRadius: '10px',
                      border: `1px solid ${isActive ? ACCENT : '#E5E7EB'}`,
                      bgcolor: isActive ? alpha(ACCENT, 0.12) : '#F8FAFC',
                      cursor: 'pointer',
                      transition: 'all 0.15s ease',
                      '&:hover': {
                        bgcolor: isActive ? alpha(ACCENT, 0.18) : '#F1F5F9',
                        borderColor: isActive ? ACCENT : '#CBD5E1',
                      },
                    }}
                  >
                    <Typography sx={{ fontSize: 20, lineHeight: 1 }}>{lang.flag}</Typography>
                    <Typography sx={{
                      fontSize: 13.5,
                      fontWeight: isActive ? 700 : 400,
                      color: isActive ? '#1E293B' : '#64748B',
                    }}>
                      {lang.name}
                    </Typography>
                  </Box>
                )
              })}
            </Box>

            {/* Current selection display */}
            <Box sx={{
              display: 'flex', alignItems: 'center', gap: 1.5,
              p: 2, borderRadius: '10px',
              bgcolor: alpha(ACCENT, 0.06),
              border: '1px solid rgba(47, 111, 235, 0.15)',
            }}>
              <Typography sx={{ fontSize: 24, lineHeight: 1 }}>{current.flag}</Typography>
              <Box>
                <Typography sx={{ fontSize: 12, color: VAR.textoSecundario, fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.06em' }}>
                  {t('config.currentLanguage')}
                </Typography>
                <Typography sx={{ fontSize: 14, fontWeight: 700, color: ACCENT }}>
                  {current.name}
                </Typography>
              </Box>
            </Box>
          </Box>
        </Card>

      </Box>

      {/* Destinatarios de informes de llantas: el administrador o el permiso «mensajeria». */}
      <DestinatariosInformes />

      {/* Configuración y métricas de Primeros pasos (solo administrador). */}
      <AdminPrimerosPasos />
    
      {/* Listas controladas del módulo. Se arman solas desde el registro del
          backend: agregar un catálogo es una línea allá, no una pantalla acá. */}
      <Box sx={{ mt: 4 }}>
        <AdminCatalogos modulo="CI" color={COLOR_MODULO} titulo="Catálogos del módulo" />
      </Box>
    </Layout>
  )
}
