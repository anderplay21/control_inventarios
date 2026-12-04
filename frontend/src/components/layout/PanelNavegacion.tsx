/**
 * El panel de navegación a la izquierda, al estilo de VS Code, en escenario
 * oscuro «luz azul sobre acero oscuro» (abismo → tinta → hoja clara).
 *
 * Respeta el ancho redimensionable (ANCHO_MIN..ANCHO_MAX) y `position: sticky`.
 */
import React, { Suspense, useEffect, useMemo, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import {
  Box, Drawer, IconButton, InputBase, Tooltip, Typography, alpha,
} from '@mui/material'
import {
  ChevronRightRounded, KeyboardDoubleArrowLeftRounded, SearchRounded, StarRounded,
  StarBorderRounded, CloseRounded, ViewSidebarOutlined, HomeOutlined,
} from '@mui/icons-material'
import { motion } from 'framer-motion'
import { useAuthStore } from '@/store/authStore'
import { useNavStore, ANCHO_MIN, ANCHO_MAX } from '@/store/navStore'
import { ACENTO, ESCENARIO, ESTADO, SUPERFICIE } from '@/config/marca'
import {
  CURVA_CINEMATOGRAFICA, DURACION_S, navegarConTransicion, useModoRendimiento,
} from '@/movimiento'
import { moduloDeRuta, useModuleNav } from './Sidebar'
import { useVisibleWorkspaces } from './WorkspacePanel'

const PaletaComandosLazy = React.lazy(() => import('./PaletaComandos'))

export const ALTO_ENCABEZADO = 61
const ANCHO_FRANJA = 60

interface Entrada {
  label: string
  icon: React.ReactNode
  path: string
  section?: string
  exact?: boolean
}

export interface Pantalla {
  ruta: string
  etiqueta: string
  seccion: string
  icono: React.ReactNode
  modulo: { id: string; corto: string; nombre: string; color: string }
}

/** Sin tildes ni mayúsculas: «lubricacion» encuentra «Lubricación». */
const normal = (s: string) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()

/** La entrada activa es la de ruta más larga que contiene a la actual. */
function rutaActiva(pathname: string, items: { path: string; exact?: boolean }[]) {
  let mejor: string | null = null
  for (const i of items) {
    const coincide = pathname === i.path ||
      (!i.exact && i.path !== '/dashboard' && i.path !== '/' && pathname.startsWith(i.path + '/'))
    if (coincide && (!mejor || i.path.length > mejor.length)) mejor = i.path
  }
  return mejor
}

/** Todas las pantallas de todos los módulos que el usuario puede ver. */
export function usePantallas(): Pantalla[] {
  const espacios = useVisibleWorkspaces()
  const { t } = useTranslation()
  const { user } = useAuthStore()
  return useMemo(() => {
    const vistas = new Set<string>()
    const salida: Pantalla[] = []
    for (const e of espacios) {
      const m = moduloDeRuta(e.path, t, user)
      const modulo = { id: e.id, corto: e.short ?? m.logoShort, nombre: t(e.label), color: e.color }
      for (const i of m.navItems as Entrada[]) {
        if (vistas.has(i.path)) continue
        vistas.add(i.path)
        salida.push({
          ruta: i.path,
          etiqueta: t(i.label),
          seccion: i.section ? t(i.section) : '',
          icono: i.icon,
          modulo,
        })
      }
    }
    return salida
  }, [espacios, t, user])
}

// ─── Franja de módulos (escenario abismo + indicador deslizante) ─────────────

function FranjaModulos({ onIr }: { onIr?: () => void }) {
  const espacios = useVisibleWorkspaces()
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const { t } = useTranslation()
  const { plegado, setPlegado, alternarPlegado } = useNavStore()
  const { esReducido } = useModoRendimiento()
  const lista = useRef<HTMLDivElement>(null)

  useEffect(() => {
    lista.current?.querySelector<HTMLElement>('[data-activo="true"]')?.scrollIntoView({ block: 'nearest' })
  }, [pathname])

  return (
    <Box data-tour="plataforma.modulos" sx={{
      width: ANCHO_FRANJA, flexShrink: 0, height: '100%', display: 'flex', flexDirection: 'column',
      bgcolor: SUPERFICIE.espacios, borderRight: `1px solid ${SUPERFICIE.divisorOscuro}`,
    }}>
      <Box ref={lista} role="tablist" aria-orientation="vertical" aria-label="Módulos" sx={{
        flex: 1, overflowY: 'auto', overflowX: 'hidden', py: 1, display: 'flex', flexDirection: 'column',
        alignItems: 'center', gap: 0.5, scrollbarWidth: 'none', '&::-webkit-scrollbar': { display: 'none' },
      }}>
        {espacios.map(e => {
          const activo = e.isActive(pathname)
          const corto = e.short ?? moduloDeRuta(e.path, t, null).logoShort
          return (
            <Tooltip key={e.id} title={t(e.label)} placement="right" arrow enterDelay={250}>
              <Box component="button" type="button" role="tab" aria-selected={activo}
                aria-label={t(e.label)} data-activo={activo ? 'true' : 'false'}
                onClick={() => {
                  if (activo) { alternarPlegado(); return }
                  if (plegado) setPlegado(false)
                  navegarConTransicion(navigate, e.path)
                  onIr?.()
                }}
                sx={{
                  position: 'relative', width: 44, height: 40, flexShrink: 0, border: 'none',
                  borderRadius: '10px', cursor: 'pointer', font: 'inherit',
                  display: 'flex', alignItems: 'center', justifyContent: 'center',
                  bgcolor: 'transparent',
                  color: activo ? ESCENARIO.textoPrimario : ESCENARIO.textoSecundario,
                  transition: 'color 150ms ease',
                  '&:hover': { color: ESCENARIO.textoPrimario },
                  '&:focus-visible': { outline: `2px solid ${ACENTO.claro}`, outlineOffset: 1 },
                }}>
                {activo && (
                  esReducido ? (
                    <Box
                      aria-hidden="true"
                      sx={{
                        position: 'absolute', inset: 0, borderRadius: '10px',
                        bgcolor: alpha(ACENTO.base, 0.24),
                        '&::before': {
                          content: '""', position: 'absolute', left: -8, top: 8, bottom: 8, width: 3,
                          borderRadius: '0 3px 3px 0', background: ESCENARIO.lineaLuz,
                        },
                      }}
                    />
                  ) : (
                    <motion.div
                      layoutId="tw-franja-activa"
                      aria-hidden="true"
                      transition={{ duration: DURACION_S.base, ease: CURVA_CINEMATOGRAFICA }}
                      style={{
                        position: 'absolute',
                        inset: 0,
                        borderRadius: 10,
                        backgroundColor: alpha(ACENTO.base, 0.24),
                      }}
                    >
                      <Box sx={{
                        position: 'absolute', left: -8, top: 8, bottom: 8, width: 3,
                        borderRadius: '0 3px 3px 0', background: ESCENARIO.lineaLuz,
                      }} />
                    </motion.div>
                  )
                )}
                <Typography component="span" sx={{
                  position: 'relative', zIndex: 1,
                  fontSize: corto.length > 3 ? 9.5 : 10.5, fontWeight: 800, letterSpacing: '-0.2px', color: 'inherit',
                }}>
                  {corto}
                </Typography>
              </Box>
            </Tooltip>
          )
        })}
      </Box>
      <Box sx={{ py: 1, display: 'flex', justifyContent: 'center', borderTop: `1px solid ${SUPERFICIE.divisorOscuro}` }}>
        <Tooltip title={plegado ? 'Mostrar el menú (Ctrl+B)' : 'Ocultar el menú (Ctrl+B)'} placement="right" arrow>
          <IconButton onClick={alternarPlegado} aria-label={plegado ? 'Mostrar el menú' : 'Ocultar el menú'}
            sx={{ color: ESCENARIO.textoSecundario, borderRadius: '10px', '&:hover': { color: ESCENARIO.textoPrimario, bgcolor: 'rgba(255,255,255,0.07)' } }}>
            <ViewSidebarOutlined fontSize="small" sx={{ transform: 'scaleX(-1)' }} />
          </IconButton>
        </Tooltip>
      </Box>
    </Box>
  )
}

// ─── Una fila del árbol (escenario tinta + píldora deslizante) ───────────────

function Fila({ icono, etiqueta, detalle, activo, favorito, onClick, onFavorito, resaltado, esReducido }: {
  icono: React.ReactNode; etiqueta: string; detalle?: React.ReactNode; activo: boolean
  favorito?: boolean; onClick: () => void; onFavorito?: () => void; resaltado?: boolean; esReducido: boolean
}) {
  return (
    <Box role="none" sx={{
      position: 'relative', mx: 1, borderRadius: '9px',
      bgcolor: resaltado && !activo ? 'rgba(255,255,255,0.06)' : 'transparent',
      '&:hover': !activo ? { bgcolor: 'rgba(255,255,255,0.05)' } : undefined,
      '&:hover .estrella, & .estrella.fija': { opacity: 1 },
    }}>
      {activo && (
        esReducido ? (
          <Box
            aria-hidden="true"
            sx={{
              position: 'absolute', inset: 0, borderRadius: '9px',
              background: ESCENARIO.activoNavegacion,
              '&::before': {
                content: '""', position: 'absolute', left: -8, top: 7, bottom: 7, width: 3,
                borderRadius: '0 3px 3px 0', background: ESCENARIO.lineaLuz,
              },
            }}
          />
        ) : (
          <motion.div
            layoutId="tw-nav-activa"
            aria-hidden="true"
            transition={{ duration: DURACION_S.base, ease: CURVA_CINEMATOGRAFICA }}
            style={{
              position: 'absolute',
              inset: 0,
              borderRadius: 9,
              background: ESCENARIO.activoNavegacion,
            }}
          >
            <Box sx={{
              position: 'absolute', left: -8, top: 7, bottom: 7, width: 3,
              borderRadius: '0 3px 3px 0', background: ESCENARIO.lineaLuz,
            }} />
          </motion.div>
        )
      )}

      <Box component="a" role="link" href="#" aria-current={activo ? 'page' : undefined}
        onClick={(ev: React.MouseEvent) => { ev.preventDefault(); onClick() }}
        sx={{
          position: 'relative', zIndex: 1,
          display: 'flex', alignItems: 'center', gap: 1.25, pl: 1.25, pr: onFavorito ? 4 : 1.25, py: 0.8,
          textDecoration: 'none',
          color: activo ? ESCENARIO.textoPrimario : ESCENARIO.textoSecundario,
          borderRadius: '9px',
          transition: 'color 150ms ease',
          '&:hover': { color: ESCENARIO.textoPrimario },
          '&:focus-visible': { outline: `2px solid ${ACENTO.claro}`, outlineOffset: -2 },
        }}>
        <Box sx={{
          display: 'flex', color: activo ? ACENTO.claro : 'inherit', flexShrink: 0,
          '& svg': { fontSize: 18 },
        }}>{icono}</Box>
        <Box sx={{ minWidth: 0, flex: 1 }}>
          <Typography noWrap sx={{ fontSize: 13.2, fontWeight: activo ? 700 : 500, lineHeight: 1.3, color: 'inherit' }}>
            {etiqueta}
          </Typography>
          {detalle && (
            <Typography noWrap component="div" sx={{ fontSize: 11, color: ESCENARIO.textoSecundario, lineHeight: 1.3 }}>
              {detalle}
            </Typography>
          )}
        </Box>
      </Box>
      {onFavorito && (
        <Tooltip title={favorito ? 'Quitar de favoritos' : 'Agregar a favoritos'} placement="right">
          <IconButton size="small" className={`estrella${favorito ? ' fija' : ''}`}
            aria-label={favorito ? `Quitar ${etiqueta} de favoritos` : `Agregar ${etiqueta} a favoritos`}
            onClick={onFavorito}
            sx={{
              position: 'absolute', zIndex: 2, right: 4, top: '50%', transform: 'translateY(-50%)',
              opacity: 0, transition: 'opacity 150ms ease', p: 0.4,
              color: favorito ? ESTADO.alerta : ESCENARIO.textoSecundario, '&:hover': { color: ESTADO.alerta },
              '&:focus-visible': { opacity: 1 },
            }}>
            {favorito ? <StarRounded sx={{ fontSize: 16 }} /> : <StarBorderRounded sx={{ fontSize: 16 }} />}
          </IconButton>
        </Tooltip>
      )}
    </Box>
  )
}

function TituloSeccion({ texto, abierta, cuenta, onClick }: {
  texto: string; abierta?: boolean; cuenta?: number; onClick?: () => void
}) {
  return (
    <Box component={onClick ? 'button' : 'div'} type={onClick ? 'button' : undefined}
      onClick={onClick} aria-expanded={onClick ? abierta : undefined}
      sx={{
        display: 'flex', alignItems: 'center', gap: 0.5, width: 'calc(100% - 16px)', mx: 1, mt: 1.25, mb: 0.25,
        px: 0.75, py: 0.5, border: 'none', bgcolor: 'transparent', borderRadius: '6px', font: 'inherit',
        cursor: onClick ? 'pointer' : 'default', color: ESCENARIO.textoSecundario, textAlign: 'left',
        '&:hover': onClick ? { color: ESCENARIO.textoPrimario, bgcolor: 'rgba(255,255,255,0.05)' } : undefined,
        '&:focus-visible': { outline: `2px solid ${ACENTO.claro}` },
      }}>
      {onClick && (
        <ChevronRightRounded sx={{ fontSize: 16, transition: 'transform 150ms ease', transform: abierta ? 'rotate(90deg)' : 'none' }} />
      )}
      <Typography component="span" sx={{ fontSize: 10.5, fontWeight: 800, letterSpacing: '0.09em', textTransform: 'uppercase', flex: 1 }} noWrap>
        {texto}
      </Typography>
      {cuenta != null && !abierta && (
        <Typography component="span" sx={{ fontSize: 10.5, color: ESCENARIO.textoSecundario, fontWeight: 600 }}>{cuenta}</Typography>
      )}
    </Box>
  )
}

// ─── Árbol del módulo activo (escenario tinta) ───────────────────────────────

function ArbolModulo({ ancho, onIr, buscador }: {
  ancho: number; onIr?: () => void; buscador: React.RefObject<HTMLInputElement | null>
}) {
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const { t } = useTranslation()
  const mod = useModuleNav()
  const pantallas = usePantallas()
  const { secciones, alternarSeccion, favoritos, alternarFavorito, setPlegado, setPaletaAbierta, registrarReciente } = useNavStore()
  const { esReducido } = useModoRendimiento()
  const [texto, setTexto] = useState('')
  const [cursor, setCursor] = useState(0)
  const cuerpo = useRef<HTMLDivElement>(null)

  const items = mod.navItems as Entrada[]
  const activa = rutaActiva(pathname, items)
  const porRuta = useMemo(() => new Map(pantallas.map(p => [p.ruta, p])), [pantallas])

  // Registrar pantalla activa en «recientes» para el Command Center.
  // Solo cuando cambia la ruta activa: `porRuta` se reconstruye en cada pintado
  // (los espacios visibles son un arreglo nuevo cada vez), y depender de él
  // volvía a registrar sin parar. Se lee por referencia para tener el último.
  const porRutaRef = useRef(porRuta)
  porRutaRef.current = porRuta
  useEffect(() => {
    if (!activa) return
    const p = porRutaRef.current.get(activa)
    if (p) {
      registrarReciente({ ruta: p.ruta, etiqueta: p.etiqueta, modulo: p.modulo.nombre })
    }
  }, [activa, registrarReciente])

  const sueltos = items.filter(i => !i.section || !mod.sections.includes(i.section))
  const grupos = mod.sections
    .map(s => ({ seccion: s, items: items.filter(i => i.section === s) }))
    .filter(g => g.items.length > 0)
  const clave = (s: string) => `${mod.logoShort}:${s}`
  const abierta = (s: string) => secciones[clave(s)] ?? true

  useEffect(() => {
    const g = grupos.find(x => x.items.some(i => i.path === activa))
    if (g && !abierta(g.seccion)) alternarSeccion(clave(g.seccion), true)
    cuerpo.current?.querySelector<HTMLElement>('[aria-current="page"]')?.scrollIntoView({ block: 'nearest' })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activa])

  const q = normal(texto.trim())
  const resultados = useMemo(() => {
    if (!q) return []
    const palabras = q.split(/\s+/)
    return pantallas
      .map(p => {
        const hay = normal(`${p.etiqueta} ${p.seccion} ${p.modulo.nombre} ${p.modulo.corto}`)
        if (!palabras.every(w => hay.includes(w))) return null
        const puntaje = (normal(p.etiqueta).startsWith(palabras[0]) ? 0 : 2)
          + (p.modulo.corto === mod.logoShort ? 0 : 1)
        return { p, puntaje }
      })
      .filter(Boolean)
      .sort((a, b) => a!.puntaje - b!.puntaje || a!.p.etiqueta.localeCompare(b!.p.etiqueta))
      .slice(0, 40)
      .map(x => x!.p)
  }, [q, pantallas, mod.logoShort])
  useEffect(() => { setCursor(0) }, [q])

  const ir = (ruta: string) => {
    setTexto('')
    navegarConTransicion(navigate, ruta)
    onIr?.()
  }
  const favs = favoritos.map(r => porRuta.get(r)).filter(Boolean) as Pantalla[]

  const teclas = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setCursor(c => Math.min(c + 1, resultados.length - 1)) }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setCursor(c => Math.max(c - 1, 0)) }
    else if (e.key === 'Enter' && resultados[cursor]) { ir(resultados[cursor].ruta); (e.target as HTMLElement).blur() }
    else if (e.key === 'Escape') { setTexto(''); (e.target as HTMLElement).blur() }
  }

  const fila = (i: Entrada) => (
    <Fila key={i.path} icono={i.icon} etiqueta={t(i.label)}
      activo={i.path === activa} favorito={favoritos.includes(i.path)}
      esReducido={esReducido}
      onClick={() => ir(i.path)} onFavorito={() => alternarFavorito(i.path)} />
  )

  return (
    <Box data-tour="plataforma.navegacion" sx={{
      width: ancho, flexShrink: 0, height: '100%', display: 'flex', flexDirection: 'column',
      bgcolor: SUPERFICIE.barra, borderRight: `1px solid ${SUPERFICIE.divisorOscuro}`, minWidth: 0,
    }}>
      {/* Módulo activo */}
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.25, px: 1.75, pt: 1.75, pb: 1.25 }}>
        <Box sx={{
          width: 32, height: 32, borderRadius: '9px', flexShrink: 0,
          background: `linear-gradient(135deg, ${ACENTO.base} 0%, ${ACENTO.profundo} 100%)`,
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          border: '1px solid rgba(255,255,255,0.14)',
        }}>
          <Typography sx={{ color: ESCENARIO.textoPrimario, fontWeight: 800, fontSize: 11, letterSpacing: '-0.4px' }}>{mod.logoShort}</Typography>
        </Box>
        <Box sx={{ minWidth: 0, flex: 1 }}>
          <Typography noWrap sx={{ fontWeight: 800, fontSize: 13.5, lineHeight: 1.2, color: ESCENARIO.textoPrimario }}>{mod.logoLine1}</Typography>
          <Typography noWrap sx={{ fontWeight: 600, fontSize: 11.5, lineHeight: 1.2, color: ESCENARIO.textoSecundario }}>{mod.logoLine2}</Typography>
        </Box>
        {!onIr && (
          <Tooltip title="Ocultar el menú (Ctrl+B)">
            <IconButton size="small" onClick={() => setPlegado(true)} aria-label="Ocultar el menú"
              sx={{ color: ESCENARIO.textoSecundario, '&:hover': { color: ESCENARIO.textoPrimario } }}>
              <KeyboardDoubleArrowLeftRounded fontSize="small" />
            </IconButton>
          </Tooltip>
        )}
      </Box>

      {/* Buscador de pantallas + acceso directo a la paleta Ctrl+K */}
      <Box data-tour="plataforma.buscador" sx={{ px: 1.5, pb: 1 }}>
        <Box sx={{
          display: 'flex', alignItems: 'center', gap: 0.75, px: 1.1, height: 34, borderRadius: '9px',
          bgcolor: SUPERFICIE.espacios, border: `1px solid ${SUPERFICIE.divisorOscuro}`,
          '&:focus-within': { borderColor: ACENTO.claro },
        }}>
          <SearchRounded sx={{ fontSize: 17, color: ESCENARIO.textoSecundario }} />
          <InputBase inputRef={buscador} value={texto} onChange={e => setTexto(e.target.value)} onKeyDown={teclas}
            placeholder="Buscar pantalla…" inputProps={{ 'aria-label': 'Buscar pantalla en todos los módulos' }}
            sx={{
              flex: 1, fontSize: 13, color: ESCENARIO.textoPrimario,
              '& input::placeholder': { color: ESCENARIO.textoSecundario, opacity: 1 },
            }} />
          {texto ? (
            <IconButton size="small" onClick={() => setTexto('')} aria-label="Borrar la búsqueda"
              sx={{ p: 0.25, color: ESCENARIO.textoSecundario }}>
              <CloseRounded sx={{ fontSize: 15 }} />
            </IconButton>
          ) : (
            <Box
              component="button"
              type="button"
              onClick={() => setPaletaAbierta(true)}
              aria-label="Abrir paleta de comandos"
              sx={{
                fontSize: 10, color: ESCENARIO.textoSecundario, bgcolor: 'transparent',
                border: `1px solid ${SUPERFICIE.divisorOscuro}`, borderRadius: '4px',
                px: 0.6, py: 0.15, fontFamily: 'inherit', cursor: 'pointer',
                display: ancho > 230 ? 'block' : 'none',
                '&:hover': { color: ESCENARIO.textoPrimario, borderColor: ACENTO.claro },
              }}
            >
              Ctrl K
            </Box>
          )}
        </Box>
      </Box>

      <Box ref={cuerpo} sx={{
        flex: 1, overflowY: 'auto', overflowX: 'hidden', pb: 2,
        scrollbarWidth: 'thin', scrollbarColor: 'rgba(255,255,255,0.16) transparent',
      }}>
        {q ? (
          <>
            <TituloSeccion texto={resultados.length ? `${resultados.length} pantalla(s)` : 'Sin resultados'} />
            {resultados.map((p, i) => (
              <Fila key={p.ruta} icono={p.icono} etiqueta={p.etiqueta}
                detalle={`${p.modulo.nombre}${p.seccion ? ` · ${p.seccion}` : ''}`}
                activo={p.ruta === activa} resaltado={i === cursor} esReducido={esReducido}
                onClick={() => ir(p.ruta)} />
            ))}
            {!resultados.length && (
              <Typography sx={{ px: 2.5, fontSize: 12.5, color: ESCENARIO.textoSecundario }}>
                Ninguna pantalla se llama así. Pruebe con otra palabra: «órdenes», «llantas», «inventario»…
              </Typography>
            )}
          </>
        ) : (
          <>
            {favs.length > 0 && (
              <>
                <TituloSeccion texto="Favoritos" />
                {favs.map(p => (
                  <Fila key={`f-${p.ruta}`} icono={<StarRounded sx={{ color: ESTADO.alerta }} />} etiqueta={p.etiqueta}
                    detalle={p.modulo.corto !== mod.logoShort ? p.modulo.nombre : undefined}
                    activo={p.ruta === activa} favorito esReducido={esReducido}
                    onClick={() => ir(p.ruta)} onFavorito={() => alternarFavorito(p.ruta)} />
                ))}
              </>
            )}
            {sueltos.length > 0 && (
              <>
                {(favs.length > 0 || grupos.length > 0) && <Box sx={{ height: 6 }} />}
                {sueltos.map(fila)}
              </>
            )}
            {grupos.map(g => {
              const ab = abierta(g.seccion)
              return (
                <Box key={g.seccion} role="group" aria-label={t(g.seccion)}>
                  <TituloSeccion texto={t(g.seccion)} abierta={ab} cuenta={g.items.length}
                    onClick={() => alternarSeccion(clave(g.seccion), !ab)} />
                  {ab && g.items.map(fila)}
                </Box>
              )
            })}
            {!items.length && (
              <Fila icono={<HomeOutlined />} etiqueta="Inicio" activo={false} esReducido={esReducido} onClick={() => ir('/')} />
            )}
          </>
        )}
      </Box>
    </Box>
  )
}

// ─── El panel completo ───────────────────────────────────────────────────────

export function PanelNavegacion() {
  const { plegado, ancho, setAncho, alternarPlegado, setPlegado, movil, setMovil, paletaAbierta, setPaletaAbierta } = useNavStore()
  const buscador = useRef<HTMLInputElement>(null)
  const buscadorMovil = useRef<HTMLInputElement>(null)
  const [arrastrando, setArrastrando] = useState(false)
  const inicio = useRef<{ x: number; ancho: number } | null>(null)
  const { pathname } = useLocation()

  useEffect(() => { setMovil(false) }, [pathname, setMovil])

  // Atajos: Ctrl+B pliega, Ctrl/⌘+K abre la paleta de comandos.
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey) return
      const k = e.key.toLowerCase()
      if (k === 'b') { e.preventDefault(); alternarPlegado() }
      if (k === 'k') {
        e.preventDefault()
        setPaletaAbierta(true)
      }
    }
    window.addEventListener('keydown', tecla)
    return () => window.removeEventListener('keydown', tecla)
  }, [alternarPlegado, setPaletaAbierta])

  useEffect(() => {
    if (!arrastrando) return
    const mover = (e: PointerEvent) => {
      if (!inicio.current) return
      const nuevo = inicio.current.ancho + e.clientX - inicio.current.x
      if (nuevo < ANCHO_MIN - 70) { setPlegado(true); setArrastrando(false); return }
      setAncho(nuevo)
    }
    const soltar = () => setArrastrando(false)
    window.addEventListener('pointermove', mover)
    window.addEventListener('pointerup', soltar)
    document.body.style.cursor = 'col-resize'
    document.body.style.userSelect = 'none'
    return () => {
      window.removeEventListener('pointermove', mover)
      window.removeEventListener('pointerup', soltar)
      document.body.style.cursor = ''
      document.body.style.userSelect = ''
    }
  }, [arrastrando, setAncho, setPlegado])

  return (
    <>
      <Box component="nav" aria-label="Navegación principal" sx={{
        display: { xs: 'none', md: 'flex' }, position: 'sticky', top: ALTO_ENCABEZADO, zIndex: 1050,
        height: `calc(100vh - ${ALTO_ENCABEZADO}px)`, flexShrink: 0,
      }}>
        <FranjaModulos />
        {!plegado && (
          <Box sx={{ position: 'relative', display: 'flex' }}>
            <ArbolModulo ancho={ancho} buscador={buscador} />
            <Tooltip title="Arrastre para cambiar el ancho · doble clic para el ancho normal" placement="right" enterDelay={700}>
              <Box role="separator" aria-orientation="vertical" aria-label="Cambiar el ancho del menú"
                onPointerDown={e => { inicio.current = { x: e.clientX, ancho }; setArrastrando(true) }}
                onDoubleClick={() => setAncho(256)}
                sx={{
                  position: 'absolute', top: 0, bottom: 0, right: -3, width: 6, cursor: 'col-resize', zIndex: 2,
                  '&::after': {
                    content: '""', position: 'absolute', top: 0, bottom: 0, left: 2, width: 2,
                    bgcolor: arrastrando ? ACENTO.claro : 'transparent', transition: 'background 150ms ease',
                  },
                  '&:hover::after': { bgcolor: alpha(ACENTO.claro, 0.6) },
                }} />
            </Tooltip>
          </Box>
        )}
      </Box>

      {/* En pantallas angostas, el mismo panel como cajón. */}
      <Drawer open={movil} onClose={() => setMovil(false)} disableAutoFocus sx={{ display: { md: 'none' } }}
        PaperProps={{ sx: { flexDirection: 'row', height: '100%', maxWidth: '92vw', bgcolor: SUPERFICIE.barra } }}>
        <FranjaModulos onIr={() => setMovil(false)} />
        <ArbolModulo ancho={Math.min(280, window.innerWidth - ANCHO_FRANJA - 30)}
          onIr={() => setMovil(false)} buscador={buscadorMovil} />
      </Drawer>

      {/* Paleta de comandos Ctrl/⌘ + K cargada con React.lazy */}
      <Suspense fallback={null}>
        {paletaAbierta && <PaletaComandosLazy />}
      </Suspense>
    </>
  )
}

/** Las migas del encabezado: módulo › sección › pantalla. */
export function useMigas(titulo?: string) {
  const { pathname } = useLocation()
  const { t } = useTranslation()
  const mod = useModuleNav()
  const items = mod.navItems as Entrada[]
  const activa = rutaActiva(pathname, items)
  const item = items.find(i => i.path === activa)
  return {
    modulo: [mod.logoLine1, mod.logoLine2].filter(Boolean).join(' '),
    color: mod.activeColor,
    seccion: item?.section ? t(item.section) : undefined,
    pantalla: item ? t(item.label) : titulo,
  }
}

export { ANCHO_MAX }
