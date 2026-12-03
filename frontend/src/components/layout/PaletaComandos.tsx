import React, { useEffect, useMemo, useRef, useState } from 'react'
import {
  Box, Chip, Dialog, InputBase, Stack, Typography, alpha, useTheme,
} from '@mui/material'
import {
  SearchRounded, AutoAwesomeRounded, DashboardOutlined, PlayCircleOutlineRounded,
  TuneRounded, KeyboardReturnRounded,
} from '@mui/icons-material'
import { useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { ACENTO, ESCENARIO, PALETA, SUPERFICIE } from '@/config/marca'
import { useAuthStore } from '@/store/authStore'
import { useNavStore } from '@/store/navStore'
import { abrirTittanBot } from '@/components/tittanbot/TittanBot'
import { iniciarTourGlobal } from '@/components/primerosPasos/TourProvider'
import { navegarConTransicion, useModoRendimiento } from '@/movimiento'
import { usePantallas, type Pantalla } from './PanelNavegacion'

const normal = (s: string) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()

interface ItemPaleta {
  id: string
  grupo: 'pantallas' | 'acciones' | 'asistente'
  titulo: string
  detalle?: string
  sigla?: string
  icono: React.ReactNode
  ejecutar: () => void
}

export default function PaletaComandos() {
  const theme = useTheme()
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { user, portal } = useAuthStore()
  const { paletaAbierta, setPaletaAbierta } = useNavStore()
  const { esReducido, preferencia, setPreferencia } = useModoRendimiento()
  const pantallas = usePantallas()

  const [consulta, setConsulta] = useState('')
  const [cursor, setCursor] = useState(0)
  const inputRef = useRef<HTMLInputElement>(null)

  const puedeTittanBot =
    !portal && Boolean(user) && (user?.rol === 'ADMINISTRADOR' || Boolean(user?.permisos?.asistente))

  useEffect(() => {
    if (paletaAbierta) {
      setConsulta('')
      setCursor(0)
      window.setTimeout(() => inputRef.current?.focus(), 40)
    }
  }, [paletaAbierta])

  const cerrar = () => setPaletaAbierta(false)

  const items = useMemo<ItemPaleta[]>(() => {
    const q = normal(consulta.trim())
    const palabras = q ? q.split(/\s+/) : []

    const pantallasFiltradas: Pantalla[] = (
      q
        ? pantallas.filter(p => {
            const hay = normal(`${p.etiqueta} ${p.seccion} ${p.modulo.nombre} ${p.modulo.corto}`)
            return palabras.every(w => hay.includes(w))
          })
        : pantallas
    ).slice(0, 10)

    const salida: ItemPaleta[] = pantallasFiltradas.map(p => ({
      id: `p:${p.ruta}`,
      grupo: 'pantallas',
      titulo: p.etiqueta,
      detalle: p.seccion ? `${p.modulo.nombre} · ${p.seccion}` : p.modulo.nombre,
      sigla: p.modulo.corto,
      icono: p.icono,
      ejecutar: () => {
        cerrar()
        navegarConTransicion(navigate, p.ruta)
      },
    }))

    const accionesBase: ItemPaleta[] = [
      {
        id: 'a:inicio',
        grupo: 'acciones',
        titulo: t('paletaComandos.irInicio', 'Ir al Command Center'),
        sigla: 'CC',
        icono: <DashboardOutlined fontSize="small" />,
        ejecutar: () => {
          cerrar()
          navegarConTransicion(navigate, '/command-center')
        },
      },
      {
        id: 'a:tour',
        grupo: 'acciones',
        titulo: t('paletaComandos.abrirAyuda', 'Ver todos los tutoriales'),
        sigla: '?',
        icono: <PlayCircleOutlineRounded fontSize="small" />,
        ejecutar: () => {
          cerrar()
          iniciarTourGlobal('plataforma.basico')
        },
      },
      {
        id: 'a:efectos',
        grupo: 'acciones',
        titulo: t('paletaComandos.cambiarEfectos', 'Alternar efectos visuales'),
        detalle: preferencia === 'reducido' ? 'Reducidos → Automático' : 'Cambiar a Reducidos',
        sigla: 'FX',
        icono: <TuneRounded fontSize="small" />,
        ejecutar: () => {
          setPreferencia(preferencia === 'reducido' ? 'auto' : 'reducido')
          cerrar()
        },
      },
    ]

    const accionesFiltradas = q
      ? accionesBase.filter(a => palabras.every(w => normal(`${a.titulo} ${a.detalle ?? ''}`).includes(w)))
      : accionesBase

    salida.push(...accionesFiltradas)

    if (puedeTittanBot) {
      salida.push({
        id: 'bot:preguntar',
        grupo: 'asistente',
        titulo: consulta.trim()
          ? t('paletaComandos.preguntarBot', {
              consulta: consulta.trim(),
              defaultValue: `Preguntar a TittanBot: «${consulta.trim()}»`,
            })
          : t('paletaComandos.asistente', 'Preguntar a TittanBot'),
        sigla: 'IA',
        icono: <AutoAwesomeRounded fontSize="small" />,
        ejecutar: () => {
          cerrar()
          abrirTittanBot()
        },
      })
    }

    return salida
  }, [consulta, navigate, pantallas, preferencia, puedeTittanBot, setPreferencia, t])

  useEffect(() => {
    setCursor(0)
  }, [consulta])

  const manejarTecla = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setCursor(c => (items.length ? (c + 1) % items.length : 0))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setCursor(c => (items.length ? (c - 1 + items.length) % items.length : 0))
    } else if (e.key === 'Enter' && items[cursor]) {
      e.preventDefault()
      items[cursor].ejecutar()
    } else if (e.key === 'Escape') {
      e.preventDefault()
      cerrar()
    }
  }

  const grupos: Array<{ id: ItemPaleta['grupo']; titulo: string }> = [
    { id: 'pantallas', titulo: t('paletaComandos.pantallas', 'Pantallas') },
    { id: 'acciones', titulo: t('paletaComandos.acciones', 'Acciones rápidas') },
    { id: 'asistente', titulo: t('paletaComandos.asistente', 'Preguntar a TittanBot') },
  ]

  let indiceGlobal = -1

  return (
    <Dialog
      open={paletaAbierta}
      onClose={cerrar}
      maxWidth="sm"
      fullWidth
      aria-label={t('paletaComandos.placeholder', 'Paleta de comandos')}
      PaperProps={{
        sx: {
          mt: '-12vh',
          borderRadius: 3.5,
          overflow: 'hidden',
          bgcolor: esReducido ? ESCENARIO.solidoOscuro96 : ESCENARIO.vidrioOscuro,
          ...(esReducido
            ? {}
            : {
                backdropFilter: 'blur(16px) saturate(140%)',
                WebkitBackdropFilter: 'blur(16px) saturate(140%)',
              }),
          color: ESCENARIO.textoPrimario,
          border: `1px solid ${SUPERFICIE.divisorOscuro}`,
          boxShadow: theme.shadows[24],
        },
      }}
      slotProps={{
        backdrop: {
          sx: { bgcolor: 'rgba(13, 13, 13, 0.58)' },
        },
      }}
    >
      {/* Buscador superior */}
      <Box
        sx={{
          display: 'flex',
          alignItems: 'center',
          gap: 1.25,
          px: 2.25,
          py: 1.5,
          borderBottom: `1px solid ${SUPERFICIE.divisorOscuro}`,
        }}
      >
        <SearchRounded sx={{ color: ACENTO.claro, fontSize: 20 }} />
        <InputBase
          inputRef={inputRef}
          fullWidth
          value={consulta}
          onChange={e => setConsulta(e.target.value)}
          onKeyDown={manejarTecla}
          placeholder={t('paletaComandos.placeholder', 'Buscar pantallas, módulos o acciones…')}
          inputProps={{ 'aria-label': t('paletaComandos.placeholder', 'Buscar pantallas, módulos o acciones…') }}
          sx={{
            fontSize: 15,
            fontWeight: 500,
            color: ESCENARIO.textoPrimario,
            '& input::placeholder': { color: ESCENARIO.textoSecundario, opacity: 1 },
          }}
        />
        <Typography
          component="kbd"
          sx={{
            fontSize: 10.5,
            fontWeight: 700,
            color: ESCENARIO.textoSecundario,
            border: `1px solid ${SUPERFICIE.divisorOscuro}`,
            borderRadius: 1,
            px: 0.75,
            py: 0.25,
            fontFamily: 'inherit',
          }}
        >
          ESC
        </Typography>
      </Box>

      {/* Resultados agrupados */}
      <Box sx={{ maxHeight: 380, overflowY: 'auto', p: 1.25 }}>
        {items.length === 0 ? (
          <Typography sx={{ py: 4, textAlign: 'center', fontSize: 13.5, color: ESCENARIO.textoSecundario }}>
            {t('paletaComandos.sinResultados', 'Sin coincidencias. Prueba con otro término o pregunta a TittanBot.')}
          </Typography>
        ) : (
          grupos.map(g => {
            const delGrupo = items.filter(it => it.grupo === g.id)
            if (delGrupo.length === 0) return null
            return (
              <Box key={g.id} sx={{ mb: 1.25 }}>
                <Typography
                  sx={{
                    px: 1.25,
                    py: 0.5,
                    fontSize: 10.5,
                    fontWeight: 800,
                    letterSpacing: '0.08em',
                    textTransform: 'uppercase',
                    color: ESCENARIO.textoSecundario,
                  }}
                >
                  {g.titulo}
                </Typography>
                <Stack spacing={0.25}>
                  {delGrupo.map(it => {
                    indiceGlobal += 1
                    const idx = indiceGlobal
                    const activo = idx === cursor
                    return (
                      <Box
                        key={it.id}
                        role="option"
                        aria-selected={activo}
                        onMouseEnter={() => setCursor(idx)}
                        onClick={it.ejecutar}
                        sx={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: 1.25,
                          px: 1.25,
                          py: 1,
                          borderRadius: 2,
                          cursor: 'pointer',
                          background: activo ? ESCENARIO.activoNavegacion : 'transparent',
                          borderLeft: activo ? `3px solid ${ACENTO.claro}` : '3px solid transparent',
                          transition: 'background 0.12s ease',
                        }}
                      >
                        <Box
                          sx={{
                            display: 'flex',
                            color: activo ? ACENTO.claro : ESCENARIO.textoSecundario,
                            '& svg': { fontSize: 18 },
                          }}
                        >
                          {it.icono}
                        </Box>
                        <Box sx={{ flex: 1, minWidth: 0 }}>
                          <Typography
                            noWrap
                            sx={{
                              fontSize: 13.5,
                              fontWeight: activo ? 700 : 500,
                              color: ESCENARIO.textoPrimario,
                            }}
                          >
                            {it.titulo}
                          </Typography>
                          {it.detalle && (
                            <Typography noWrap sx={{ fontSize: 11.5, color: ESCENARIO.textoSecundario }}>
                              {it.detalle}
                            </Typography>
                          )}
                        </Box>
                        {it.sigla && (
                          <Chip
                            size="small"
                            label={it.sigla}
                            sx={{
                              height: 20,
                              fontSize: 10,
                              fontWeight: 800,
                              bgcolor: alpha(ACENTO.claro, activo ? 0.24 : 0.12),
                              color: activo ? ESCENARIO.textoPrimario : ACENTO.claro,
                              '& .MuiChip-label': { px: 0.9 },
                            }}
                          />
                        )}
                        {activo && <KeyboardReturnRounded sx={{ fontSize: 15, color: ACENTO.claro }} />}
                      </Box>
                    )
                  })}
                </Stack>
              </Box>
            )
          })
        )}
      </Box>

      {/* Pie con atajos */}
      <Box
        sx={{
          px: 2,
          py: 1,
          borderTop: `1px solid ${SUPERFICIE.divisorOscuro}`,
          bgcolor: PALETA.abismo,
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
        }}
      >
        <Typography sx={{ fontSize: 11, color: ESCENARIO.textoSecundario }}>
          {t('paletaComandos.atajo', '↑↓ navegar · Enter abrir · Esc cerrar')}
        </Typography>
      </Box>
    </Dialog>
  )
}
