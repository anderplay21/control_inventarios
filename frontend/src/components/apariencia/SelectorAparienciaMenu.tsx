import React, { useState } from 'react'
import { IconButton, ListItemIcon, ListItemText, Menu, MenuItem, Tooltip } from '@mui/material'
import {
  LightModeOutlined, DarkModeOutlined, ContrastRounded, SettingsBrightnessOutlined, CheckRounded,
} from '@mui/icons-material'
import { useTranslation } from 'react-i18next'
import { VAR } from '@/config/marca'
import { useApariencia, type ModoApariencia } from '@/store/aparienciaStore'

const ITEMS: Array<{ id: ModoApariencia; labelKey: string; def: string; icon: React.ReactNode }> = [
  { id: 'claro', labelKey: 'apariencia.claro', def: 'Claro', icon: <LightModeOutlined fontSize="small" /> },
  { id: 'escenario', labelKey: 'apariencia.escenario', def: 'Escenario', icon: <ContrastRounded fontSize="small" /> },
  { id: 'oscuro', labelKey: 'apariencia.oscuro', def: 'Oscuro', icon: <DarkModeOutlined fontSize="small" /> },
  { id: 'auto', labelKey: 'apariencia.auto', def: 'Automático', icon: <SettingsBrightnessOutlined fontSize="small" /> },
]

export function SelectorAparienciaMenu({ buttonSx }: { buttonSx?: Record<string, unknown> }) {
  const { t } = useTranslation()
  const { modo, setModo } = useApariencia()
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)

  const iconoActual =
    modo === 'claro' ? <LightModeOutlined fontSize="small" />
      : modo === 'oscuro' ? <DarkModeOutlined fontSize="small" />
        : modo === 'auto' ? <SettingsBrightnessOutlined fontSize="small" />
          : <ContrastRounded fontSize="small" />

  return (
    <>
      <Tooltip title={t('apariencia.titulo', 'Apariencia')}>
        <IconButton
          size="small"
          aria-label={t('apariencia.titulo', 'Apariencia')}
          onClick={e => setAnchor(e.currentTarget)}
          sx={buttonSx}
        >
          {iconoActual}
        </IconButton>
      </Tooltip>
      <Menu
        anchorEl={anchor}
        open={Boolean(anchor)}
        onClose={() => setAnchor(null)}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
        transformOrigin={{ vertical: 'top', horizontal: 'right' }}
      >
        {ITEMS.map(it => (
          <MenuItem
            key={it.id}
            selected={modo === it.id}
            onClick={() => {
              setModo(it.id)
              setAnchor(null)
            }}
          >
            <ListItemIcon sx={{ color: modo === it.id ? VAR.acento : VAR.textoSecundario }}>
              {it.icon}
            </ListItemIcon>
            <ListItemText
              primary={t(it.labelKey, it.def)}
              primaryTypographyProps={{ fontSize: 13.5, fontWeight: modo === it.id ? 700 : 500 }}
            />
            {modo === it.id && <CheckRounded fontSize="small" sx={{ ml: 1.5, color: VAR.acento }} />}
          </MenuItem>
        ))}
      </Menu>
    </>
  )
}
