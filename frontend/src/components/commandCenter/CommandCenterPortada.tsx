import React, { Suspense, useEffect, useRef, useState } from 'react'
import { Box, Chip, Stack, Typography, alpha, useTheme } from '@mui/material'
import {
  ArrowForwardRounded, HistoryRounded, NotificationsActiveOutlined,
  OpenInNewRounded, DashboardOutlined,
} from '@mui/icons-material'
import { useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { format } from 'date-fns'
import { es } from 'date-fns/locale'
import { ACENTO, ESCENARIO, ESTADO, MARCA, PALETA, SUPERFICIE } from '@/config/marca'
import { apiClient } from '@/api/client'
import { useAuthStore } from '@/store/authStore'
import { useNavStore } from '@/store/navStore'
import { useVisibleWorkspaces } from '@/components/layout/WorkspacePanel'
import { COMMAND_CENTER_DASHBOARDS } from '@/config/commandCenter'
import {
  CURVA_CSS, DURACION_MS, Revelar, navegarConTransicion, useModoRendimiento,
} from '@/movimiento'

const AtmosferaLazy = React.lazy(() => import('@/movimiento/Atmosfera'))

/** Conteo ascendente una sola vez (600 ms) solo en modo alto. */
function CifraAnimada({ valor, esReducido }: { valor: number; esReducido: boolean }) {
  const [mostrado, setMostrado] = useState(esReducido ? valor : 0)
  const animadoRef = useRef(false)

  useEffect(() => {
    if (esReducido || animadoRef.current || valor === 0) {
      setMostrado(valor)
      if (valor > 0) animadoRef.current = true
      return
    }
    animadoRef.current = true
    const duracion = 600
    let inicio = 0
    let raf = 0

    const paso = (ts: number) => {
      if (!inicio) inicio = ts
      const p = Math.min(1, (ts - inicio) / duracion)
      const ease = 1 - Math.pow(1 - p, 3)
      setMostrado(Math.round(valor * ease))
      if (p < 1) raf = requestAnimationFrame(paso)
    }
    raf = requestAnimationFrame(paso)
    return () => cancelAnimationFrame(raf)
  }, [esReducido, valor])

  return <>{mostrado.toLocaleString('es-CO')}</>
}

/** Línea de tendencia SVG dibujada una sola vez con `stroke-dashoffset`. */
function LineaTendencia({ esReducido }: { esReducido: boolean }) {
  const [lista, setLista] = useState(esReducido)
  useEffect(() => {
    if (esReducido) return
    const id = requestAnimationFrame(() => setLista(true))
    return () => cancelAnimationFrame(id)
  }, [esReducido])

  return (
    <svg width="100%" height="36" viewBox="0 0 240 36" fill="none" aria-hidden="true" style={{ display: 'block' }}>
      <path
        d="M4 28 C 36 26, 48 14, 82 18 C 118 22, 134 8, 172 12 C 204 15, 220 6, 236 4"
        stroke={ACENTO.claro}
        strokeWidth="2"
        strokeLinecap="round"
        strokeDasharray="280"
        strokeDashoffset={lista ? 0 : 280}
        style={{
          transition: esReducido ? 'none' : 'stroke-dashoffset 700ms cubic-bezier(0.22, 1, 0.36, 1)',
        }}
      />
    </svg>
  )
}

/** Póster vertical de módulo con inclinación 3D <= 4° y reflejo único en hover. */
function PosterModulo({
  id,
  short,
  nombre,
  path,
  indice,
  esReducido,
  onAbrir,
}: {
  id: string
  short: string
  nombre: string
  path: string
  indice: number
  esReducido: boolean
  onAbrir: (ruta: string) => void
}) {
  const theme = useTheme()
  const { t } = useTranslation()
  const [rot, setRot] = useState({ rx: 0, ry: 0 })
  const [brilloActivo, setBrilloActivo] = useState(false)

  const onMouseMove = (e: React.MouseEvent<HTMLButtonElement>) => {
    if (esReducido) return
    const r = e.currentTarget.getBoundingClientRect()
    const px = (e.clientX - r.left) / r.width - 0.5
    const py = (e.clientY - r.top) / r.height - 0.5
    setRot({ rx: Number((-py * 8).toFixed(2)), ry: Number((px * 8).toFixed(2)) })
  }

  const onMouseEnter = () => {
    if (!esReducido) setBrilloActivo(true)
  }

  const onMouseLeave = () => {
    setRot({ rx: 0, ry: 0 })
    setBrilloActivo(false)
  }

  return (
    <Revelar
      indice={indice}
      sx={{
        flexShrink: 0,
        width: { xs: 210, sm: 'auto' },
        scrollSnapAlign: { xs: 'start', sm: 'none' },
      }}
    >
      <Box
        component="button"
        type="button"
        onClick={() => onAbrir(path)}
        onMouseMove={onMouseMove}
        onMouseEnter={onMouseEnter}
        onMouseLeave={onMouseLeave}
        aria-label={`${nombre} — ${t('commandCenter.abrirModulo', 'Entrar al módulo')}`}
        sx={{
          position: 'relative',
          width: '100%',
          height: 196,
          p: '1px',
          border: 'none',
          borderRadius: 3.5,
          background: ESCENARIO.bordeLuz,
          cursor: 'pointer',
          textAlign: 'left',
          font: 'inherit',
          display: 'block',
          overflow: 'hidden',
          viewTransitionName: `modulo-${id}`,
          transform: esReducido
            ? 'none'
            : `perspective(900px) rotateX(${rot.rx}deg) rotateY(${rot.ry}deg)`,
          transition: esReducido
            ? 'opacity 150ms ease'
            : `transform ${DURACION_MS.base}ms ${CURVA_CSS}`,
          boxShadow: theme.shadows[8],
          '&:focus-visible': {
            outline: `2px solid ${ACENTO.claro}`,
            outlineOffset: 3,
          },
        }}
      >
        <Box
          sx={{
            position: 'relative',
            width: '100%',
            height: '100%',
            borderRadius: '13px',
            bgcolor: ESCENARIO.tarjetaOscura,
            p: 2.25,
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'space-between',
            overflow: 'hidden',
          }}
        >
          {/* Reflejo único que cruza una sola vez al pasar el cursor */}
          {!esReducido && (
            <Box
              aria-hidden="true"
              sx={{
                position: 'absolute',
                inset: 0,
                background:
                  'linear-gradient(115deg, transparent 35%, rgba(123, 164, 245, 0.14) 50%, transparent 65%)',
                transform: brilloActivo ? 'translate3d(120%, 0, 0)' : 'translate3d(-120%, 0, 0)',
                transition: brilloActivo ? 'transform 520ms cubic-bezier(0.22, 1, 0.36, 1)' : 'none',
                pointerEvents: 'none',
              }}
            />
          )}

          {/* Sigla gigante semitransparente */}
          <Typography
            aria-hidden="true"
            sx={{
              position: 'absolute',
              right: -6,
              bottom: -14,
              fontSize: 82,
              fontWeight: 900,
              lineHeight: 0.9,
              letterSpacing: '-0.05em',
              color: alpha(ACENTO.claro, 0.08),
              userSelect: 'none',
              pointerEvents: 'none',
            }}
          >
            {short}
          </Typography>

          {/* Chip superior */}
          <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', zIndex: 1 }}>
            <Chip
              size="small"
              label={short}
              sx={{
                height: 22,
                fontSize: 10.5,
                fontWeight: 800,
                bgcolor: alpha(ACENTO.base, 0.22),
                color: ACENTO.claro,
                border: `1px solid ${alpha(ACENTO.claro, 0.25)}`,
              }}
            />
            <ArrowForwardRounded sx={{ fontSize: 17, color: ESCENARIO.textoSecundario }} />
          </Box>

          {/* Nombre del módulo */}
          <Box sx={{ zIndex: 1 }}>
            <Typography
              sx={{
                fontSize: 15.5,
                fontWeight: 800,
                color: ESCENARIO.textoPrimario,
                lineHeight: 1.25,
                mb: 0.5,
              }}
            >
              {nombre}
            </Typography>
            <Typography sx={{ fontSize: 11.5, color: ESCENARIO.textoSecundario }}>
              {t('commandCenter.abrirModulo', 'Entrar al módulo')}
            </Typography>
          </Box>
        </Box>
      </Box>
    </Revelar>
  )
}

export function CommandCenterPortada() {
  const navigate = useNavigate()
  const { t } = useTranslation()
  const { user } = useAuthStore()
  const visibleWorkspaces = useVisibleWorkspaces()
  const recientes = useNavStore(s => s.recientes)
  const { esReducido } = useModoRendimiento()

  const { data: alertas = [] } = useQuery<Array<{ id: number; titulo: string; nivel: string; created_at?: string }>>({
    queryKey: ['alertas-preview'],
    queryFn: () => apiClient.get('/alertas', { params: { resuelta: false, limit: 5 } }).then(r => r.data),
    staleTime: 60_000,
  })

  const modulosPoster = visibleWorkspaces.filter(w => w.id !== 'command')
  const tablerosActivos = COMMAND_CENTER_DASHBOARDS.filter(d => Boolean(d.url))
  const fechaHoy = format(new Date(), "EEEE, d 'de' MMMM yyyy", { locale: es }).toUpperCase()

  const cifras = [
    { etiqueta: 'Módulos activos', valor: modulosPoster.length, detalle: 'Contratados y visibles' },
    { etiqueta: 'Alertas del día', valor: alertas.length, detalle: 'Pendientes por atender' },
    { etiqueta: 'Tableros ejecutivos', valor: tablerosActivos.length, detalle: 'Conectados en vivo' },
    { etiqueta: 'Accesos recientes', valor: recientes.length, detalle: 'Listos para continuar' },
  ]

  const abrirRuta = (ruta: string) => navegarConTransicion(navigate, ruta)

  return (
    <Box
      data-tour="command.tablero"
      sx={{
        position: 'relative',
        flex: 1,
        minHeight: 'calc(100vh - 61px)',
        bgcolor: PALETA.abismo,
        color: ESCENARIO.textoPrimario,
        overflowX: 'hidden',
        px: { xs: 2, sm: 4 },
        py: { xs: 3, sm: 4.5 },
      }}
    >
      <Suspense fallback={null}>
        <AtmosferaLazy />
      </Suspense>

      <Box sx={{ position: 'relative', zIndex: 1, maxWidth: 1280, mx: 'auto' }}>
        {/* Portada: sobretítulo fecha + saludo + 4 cifras reales */}
        <Revelar indice={0}>
          <Typography
            sx={{
              fontSize: 11,
              fontWeight: 800,
              letterSpacing: '0.18em',
              color: ACENTO.claro,
              mb: 1,
            }}
          >
            {fechaHoy} · {MARCA.logotipo}
          </Typography>
          <Typography
            variant="h2"
            sx={{
              fontSize: { xs: '1.75rem', sm: '2.35rem' },
              fontWeight: 800,
              color: ESCENARIO.textoPrimario,
              letterSpacing: '-0.025em',
              mb: 0.75,
            }}
          >
            Hola{user?.nombre ? `, ${user.nombre}` : ''}
          </Typography>
          <Typography sx={{ fontSize: 14, color: ESCENARIO.textoSecundario, maxWidth: 580, mb: 3.5 }}>
            {MARCA.lema}. Elige un módulo o continúa exactamente donde quedaste.
          </Typography>
        </Revelar>

        {/* 4 cifras clave + línea de tendencia */}
        <Box
          sx={{
            display: 'grid',
            gridTemplateColumns: { xs: 'repeat(2, 1fr)', md: 'repeat(4, 1fr)' },
            gap: 2,
            mb: 4.5,
          }}
        >
          {cifras.map((c, i) => (
            <Revelar key={c.etiqueta} indice={i}>
              <Box
                sx={{
                  p: '1px',
                  borderRadius: 3,
                  background: ESCENARIO.bordeLuz,
                }}
              >
                <Box
                  sx={{
                    p: 2.25,
                    borderRadius: '11px',
                    bgcolor: ESCENARIO.tarjetaOscura,
                    height: '100%',
                  }}
                >
                  <Typography
                    sx={{
                      fontSize: 11,
                      fontWeight: 700,
                      letterSpacing: '0.07em',
                      textTransform: 'uppercase',
                      color: ESCENARIO.textoSecundario,
                      mb: 1,
                    }}
                  >
                    {c.etiqueta}
                  </Typography>
                  <Typography
                    sx={{
                      fontSize: '2rem',
                      fontWeight: 800,
                      lineHeight: 1,
                      color: ESCENARIO.textoPrimario,
                      fontVariantNumeric: 'tabular-nums',
                      mb: 0.75,
                    }}
                  >
                    <CifraAnimada valor={c.valor} esReducido={esReducido} />
                  </Typography>
                  <Typography sx={{ fontSize: 11.5, color: ESCENARIO.textoSecundario }}>
                    {c.detalle}
                  </Typography>
                  {i === 0 && (
                    <Box sx={{ mt: 1 }}>
                      <LineaTendencia esReducido={esReducido} />
                    </Box>
                  )}
                </Box>
              </Box>
            </Revelar>
          ))}
        </Box>

        {/* «Tus módulos» como pósters (carrusel horizontal nativo en 375px) */}
        <Typography
          sx={{
            fontSize: 12,
            fontWeight: 800,
            letterSpacing: '0.12em',
            textTransform: 'uppercase',
            color: ESCENARIO.textoSecundario,
            mb: 2,
          }}
        >
          {t('commandCenter.tusModulos', 'Tus módulos')}
        </Typography>

        <Box
          sx={{
            display: { xs: 'flex', sm: 'grid' },
            flexDirection: { xs: 'row', sm: undefined },
            overflowX: { xs: 'auto', sm: 'visible' },
            scrollSnapType: { xs: 'x mandatory', sm: 'none' },
            gridTemplateColumns: { sm: 'repeat(2, 1fr)', md: 'repeat(3, 1fr)', lg: 'repeat(4, 1fr)' },
            gap: 2,
            pb: { xs: 1.5, sm: 0 },
            mb: 4.5,
          }}
        >
          {modulosPoster.map((ws, i) => (
            <PosterModulo
              key={ws.id}
              id={ws.id}
              short={ws.short}
              nombre={t(ws.label)}
              path={ws.path}
              indice={i}
              esReducido={esReducido}
              onAbrir={abrirRuta}
            />
          ))}
        </Box>

        {/* Fila inferior: Continuar donde ibas + Alertas del día */}
        <Box
          sx={{
            display: 'grid',
            gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' },
            gap: 2.5,
            mb: tablerosActivos.length ? 4 : 0,
          }}
        >
          {/* Continuar donde ibas */}
          <Box sx={{ p: '1px', borderRadius: 3.5, background: ESCENARIO.bordeLuz }}>
            <Box sx={{ p: 2.5, borderRadius: '13px', bgcolor: ESCENARIO.tarjetaOscura, height: '100%' }}>
              <Stack direction="row" alignItems="center" spacing={1} sx={{ mb: 2 }}>
                <HistoryRounded sx={{ fontSize: 19, color: ACENTO.claro }} />
                <Typography sx={{ fontSize: 14, fontWeight: 700, color: ESCENARIO.textoPrimario }}>
                  {t('commandCenter.continuar', 'Continuar donde ibas')}
                </Typography>
              </Stack>

              {recientes.length === 0 ? (
                <Typography sx={{ fontSize: 13, color: ESCENARIO.textoSecundario }}>
                  Aquí aparecerán tus últimas pantallas visitadas para retomar tu trabajo en un clic.
                </Typography>
              ) : (
                <Stack spacing={1}>
                  {recientes.slice(0, 4).map(r => (
                    <Box
                      key={r.ruta}
                      component="button"
                      type="button"
                      onClick={() => abrirRuta(r.ruta)}
                      sx={{
                        width: '100%',
                        p: 1.25,
                        borderRadius: 2,
                        border: `1px solid ${SUPERFICIE.divisorOscuro}`,
                        bgcolor: SUPERFICIE.espacios,
                        color: ESCENARIO.textoPrimario,
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        cursor: 'pointer',
                        font: 'inherit',
                        textAlign: 'left',
                        '&:hover': { borderColor: ACENTO.claro },
                      }}
                    >
                      <Box sx={{ minWidth: 0 }}>
                        <Typography noWrap sx={{ fontSize: 13.5, fontWeight: 600, color: ESCENARIO.textoPrimario }}>
                          {r.etiqueta}
                        </Typography>
                        <Typography noWrap sx={{ fontSize: 11.5, color: ESCENARIO.textoSecundario }}>
                          {r.modulo}
                        </Typography>
                      </Box>
                      <ArrowForwardRounded sx={{ fontSize: 16, color: ACENTO.claro, flexShrink: 0 }} />
                    </Box>
                  ))}
                </Stack>
              )}
            </Box>
          </Box>

          {/* Alertas del día */}
          <Box sx={{ p: '1px', borderRadius: 3.5, background: ESCENARIO.bordeLuz }}>
            <Box sx={{ p: 2.5, borderRadius: '13px', bgcolor: ESCENARIO.tarjetaOscura, height: '100%' }}>
              <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mb: 2 }}>
                <Stack direction="row" alignItems="center" spacing={1}>
                  <NotificationsActiveOutlined sx={{ fontSize: 19, color: alertas.length ? ESTADO.alerta : ACENTO.claro }} />
                  <Typography sx={{ fontSize: 14, fontWeight: 700, color: ESCENARIO.textoPrimario }}>
                    {t('commandCenter.alertasDia', 'Alertas del día')}
                  </Typography>
                </Stack>
                <Box
                  component="button"
                  type="button"
                  onClick={() => abrirRuta('/alertas')}
                  sx={{
                    border: 'none',
                    bgcolor: 'transparent',
                    color: ACENTO.claro,
                    fontSize: 12,
                    fontWeight: 700,
                    cursor: 'pointer',
                    font: 'inherit',
                  }}
                >
                  Ver todas →
                </Box>
              </Stack>

              {alertas.length === 0 ? (
                <Typography sx={{ fontSize: 13, color: ESCENARIO.textoSecundario }}>
                  {t('commandCenter.sinAlertas', 'Sin alertas pendientes hoy')}
                </Typography>
              ) : (
                <Stack spacing={1}>
                  {alertas.slice(0, 4).map(a => (
                    <Box
                      key={a.id}
                      sx={{
                        p: 1.25,
                        borderRadius: 2,
                        border: `1px solid ${SUPERFICIE.divisorOscuro}`,
                        bgcolor: SUPERFICIE.espacios,
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        gap: 1,
                      }}
                    >
                      <Typography noWrap sx={{ fontSize: 13, fontWeight: 600, color: ESCENARIO.textoPrimario }}>
                        {a.titulo}
                      </Typography>
                      <Chip
                        size="small"
                        label={a.nivel}
                        sx={{
                          height: 20,
                          fontSize: 10,
                          fontWeight: 800,
                          bgcolor:
                            a.nivel === 'CRITICA'
                              ? alpha(ESTADO.peligro, 0.2)
                              : alpha(ESTADO.alerta, 0.2),
                          color: a.nivel === 'CRITICA' ? ESTADO.peligro : ESTADO.alerta,
                        }}
                      />
                    </Box>
                  ))}
                </Stack>
              )}
            </Box>
          </Box>
        </Box>

        {/* Tableros Power BI conectados */}
        {tablerosActivos.length > 0 && (
          <Box>
            <Stack direction="row" alignItems="center" spacing={1} sx={{ mb: 1.5 }}>
              <DashboardOutlined sx={{ fontSize: 17, color: ACENTO.claro }} />
              <Typography
                sx={{
                  fontSize: 12,
                  fontWeight: 800,
                  letterSpacing: '0.12em',
                  textTransform: 'uppercase',
                  color: ESCENARIO.textoSecundario,
                }}
              >
                {t('commandCenter.tablerosEjecutivos', 'Tableros ejecutivos')}
              </Typography>
            </Stack>
            <Stack direction="row" flexWrap="wrap" gap={1.25}>
              {tablerosActivos.map(d => (
                <Chip
                  key={d.id}
                  clickable
                  label={d.shortLabel}
                  icon={<OpenInNewRounded sx={{ fontSize: '15px !important', color: `${ACENTO.claro} !important` }} />}
                  onClick={() => abrirRuta(d.path)}
                  sx={{
                    px: 0.75,
                    height: 34,
                    fontSize: 12.5,
                    fontWeight: 600,
                    bgcolor: ESCENARIO.tarjetaOscura,
                    color: ESCENARIO.textoPrimario,
                    border: `1px solid ${SUPERFICIE.divisorOscuro}`,
                    '&:hover': { borderColor: ACENTO.claro, bgcolor: alpha(ACENTO.base, 0.16) },
                  }}
                />
              ))}
            </Stack>
          </Box>
        )}
      </Box>
    </Box>
  )
}
