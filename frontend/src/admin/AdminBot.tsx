/**
 * Copiloto IA de alto nivel para la Consola de Administración.
 *
 * Actúa estrictamente con los permisos del operador logueado en la consola,
 * soporta Google Gemini o Anthropic Claude según la configuración del servidor,
 * y muestra tarjetas de confirmación antes de ejecutar cualquier cambio o envío
 * por Telegram/WhatsApp.
 */
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import {
  Alert, Box, Button, Chip, CircularProgress, Collapse, Divider, Fab, IconButton,
  InputBase, List, ListItemButton, ListItemText, Paper, Stack, Tooltip, Typography,
  useMediaQuery, Zoom, alpha,
} from '@mui/material'
import {
  AddCommentOutlined, AutoAwesomeRounded, BlockRounded, CheckRounded, CloseRounded,
  DeleteOutlineRounded, HistoryRounded, SendRounded, ShieldOutlined,
} from '@mui/icons-material'
import { ACENTO, PALETA, SUPERFICIE } from '@/config/marca'
import {
  adminBotApi, mensajeDeError,
  type AccionBotAdmin, type ConversacionBotResumen, type EstadoBotAdmin,
} from './api'

interface MensajeChat {
  rol: 'usuario' | 'asistente'
  texto: string
  accion?: AccionBotAdmin
  resuelta?: 'si' | 'no'
  error?: boolean
}

const DEGRADADO = `linear-gradient(135deg, ${SUPERFICIE.barra} 0%, ${ACENTO.profundo} 55%, ${ACENTO.base} 100%)`

function TextoMarkdown({ texto }: { texto: string }) {
  const lineas = texto.split('\n')
  const formato = (s: string): ReactNode[] =>
    s.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((p, i) => {
      if (p.startsWith('**') && p.endsWith('**')) return <b key={i}>{p.slice(2, -2)}</b>
      if (p.startsWith('`') && p.endsWith('`')) {
        return (
          <Box key={i} component="code" sx={{
            px: 0.6, py: 0.1, borderRadius: 1, bgcolor: 'rgba(15,23,42,0.08)',
            fontFamily: 'monospace', fontSize: '0.88em',
          }}>
            {p.slice(1, -1)}
          </Box>
        )
      }
      return <span key={i}>{p}</span>
    })

  return (
    <>
      {lineas.map((l, i) => {
        const vineta = /^\s*[-•*]\s+(.*)$/.exec(l)
        const numero = /^\s*(\d+)[.)]\s+(.*)$/.exec(l)
        if (vineta) {
          return (
            <Box key={i} sx={{ display: 'flex', gap: 0.75, pl: 0.5 }}>
              <span>•</span><span>{formato(vineta[1])}</span>
            </Box>
          )
        }
        if (numero) {
          return (
            <Box key={i} sx={{ display: 'flex', gap: 0.75, pl: 0.5 }}>
              <span>{numero[1]}.</span><span>{formato(numero[2])}</span>
            </Box>
          )
        }
        if (!l.trim()) return <Box key={i} sx={{ height: 6 }} />
        return <Box key={i}>{formato(l)}</Box>
      })}
    </>
  )
}

export default function AdminBot() {
  const [abierto, setAbierto] = useState(false)
  const [verHistorial, setVerHistorial] = useState(false)
  const [estado, setEstado] = useState<EstadoBotAdmin | null>(null)
  const [conversacionId, setConversacionId] = useState<number | null>(null)
  const [conversaciones, setConversaciones] = useState<ConversacionBotResumen[]>([])
  const [mensajes, setMensajes] = useState<MensajeChat[]>([])
  const [texto, setTexto] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const movil = useMediaQuery('(max-width:640px)')
  const listaRef = useRef<HTMLDivElement>(null)
  const entradaRef = useRef<HTMLInputElement>(null)

  const sugerencias = useMemo(() => {
    const perms = new Set(estado?.permisos ?? [])
    const items: string[] = ['Dame el estatus completo de la plataforma hoy']
    if (perms.has('contabilidad.ver')) items.push('¿Qué empresas están en mora y cuánto deben?')
    if (perms.has('soporte.ver')) items.push('Muéstrame los tickets críticos o sin responder')
    if (perms.has('empresas.ver')) items.push('¿Qué fallos recientes han reportado los navegadores?')
    items.push('Envía el resumen de estatus por Telegram')
    return items.slice(0, 4)
  }, [estado?.permisos])

  useEffect(() => {
    if (!abierto) return
    if (!estado) {
      adminBotApi.estado().then(setEstado).catch(() => {})
    }
    adminBotApi.conversaciones().then(setConversaciones).catch(() => {})
    setTimeout(() => entradaRef.current?.focus(), 140)
  }, [abierto, estado])

  useEffect(() => {
    listaRef.current?.scrollTo({ top: listaRef.current.scrollHeight, behavior: 'smooth' })
  }, [mensajes, ocupado])

  const nuevaConversacion = () => {
    setConversacionId(null)
    setMensajes([])
    setVerHistorial(false)
    setTimeout(() => entradaRef.current?.focus(), 80)
  }

  const cargarConversacion = async (cid: number) => {
    setOcupado(true)
    try {
      const d = await adminBotApi.conversacion(cid)
      setConversacionId(d.id)
      const list: MensajeChat[] = d.mensajes.map(m => ({ rol: m.rol, texto: m.texto }))
      if (d.pendiente && list.length > 0 && list[list.length - 1].rol === 'asistente') {
        list[list.length - 1].accion = d.pendiente
      }
      setMensajes(list)
      setVerHistorial(false)
    } catch (e) {
      setMensajes([{ rol: 'asistente', texto: mensajeDeError(e), error: true }])
    } finally {
      setOcupado(false)
    }
  }

  const enviar = async (prompt?: string) => {
    const msg = (prompt ?? texto).trim()
    if (!msg || ocupado) return
    setTexto('')
    setVerHistorial(false)
    setMensajes(prev => [
      ...prev.map(m => (m.accion && !m.resuelta ? { ...m, resuelta: 'no' as const } : m)),
      { rol: 'usuario', texto: msg },
    ])
    setOcupado(true)
    try {
      const r = await adminBotApi.mensaje(msg, conversacionId)
      setConversacionId(r.conversacion_id)
      setMensajes(prev => [...prev, { rol: 'asistente', texto: r.texto, accion: r.accion }])
      adminBotApi.conversaciones().then(setConversaciones).catch(() => {})
    } catch (e) {
      setMensajes(prev => [...prev, { rol: 'asistente', texto: mensajeDeError(e), error: true }])
    } finally {
      setOcupado(false)
      setTimeout(() => entradaRef.current?.focus(), 60)
    }
  }

  const confirmar = async (idx: number, aceptar: boolean) => {
    if (!conversacionId || ocupado) return
    setOcupado(true)
    setMensajes(prev => prev.map((m, i) => (i === idx ? { ...m, resuelta: aceptar ? 'si' : 'no' } : m)))
    try {
      const r = await adminBotApi.confirmar(conversacionId, aceptar)
      setMensajes(prev => [...prev, { rol: 'asistente', texto: r.texto, error: aceptar && !r.exito }])
    } catch (e) {
      setMensajes(prev => [...prev, { rol: 'asistente', texto: mensajeDeError(e), error: true }])
    } finally {
      setOcupado(false)
    }
  }

  const etiquetaProveedor = estado?.activo
    ? `${estado.proveedor === 'gemini' ? 'Gemini' : 'Claude'} · ${estado.modelo}`
    : 'Sin API Key configurada'

  return (
    <>
      {!abierto && (
        <Zoom in>
          <Tooltip title="Copiloto IA de Administración" placement="left">
            <Fab
              onClick={() => setAbierto(true)}
              aria-label="Abrir Copiloto IA Admin"
              sx={{
                position: 'fixed', zIndex: 1300, right: movil ? 16 : 26, bottom: movil ? 16 : 26,
                background: DEGRADADO, color: '#fff',
                boxShadow: `0 12px 30px -6px ${alpha(ACENTO.profundo, 0.65)}`,
                '&:hover': { filter: 'brightness(1.08)' },
              }}
            >
              <AutoAwesomeRounded />
            </Fab>
          </Tooltip>
        </Zoom>
      )}

      {abierto && (
        <Paper
          elevation={14}
          role="dialog"
          aria-label="Copiloto IA de Administración"
          sx={{
            position: 'fixed', zIndex: 1300, display: 'flex', flexDirection: 'column', overflow: 'hidden',
            right: movil ? 0 : 24, bottom: movil ? 0 : 24,
            width: movil ? '100vw' : 450,
            height: movil ? '100dvh' : 'min(700px, calc(100vh - 48px))',
            borderRadius: movil ? 0 : 4,
            border: `1px solid ${PALETA.niebla}`,
          }}
        >
          {/* Cabecera */}
          <Stack direction="row" alignItems="center" spacing={1.2} sx={{ px: 2, py: 1.5, background: DEGRADADO, color: '#fff' }}>
            <Box sx={{
              width: 36, height: 36, borderRadius: 2.5, bgcolor: 'rgba(255,255,255,0.16)',
              display: 'grid', placeItems: 'center', flexShrink: 0,
            }}>
              <AutoAwesomeRounded fontSize="small" />
            </Box>
            <Box sx={{ flex: 1, minWidth: 0 }}>
              <Typography fontWeight={800} fontSize={14.5} lineHeight={1.2}>
                Copiloto IA · Consola Admin
              </Typography>
              <Stack direction="row" spacing={0.75} alignItems="center" mt={0.25} flexWrap="wrap">
                <Typography variant="caption" sx={{ color: 'rgba(255,255,255,0.82)', fontSize: 11 }}>
                  {etiquetaProveedor}
                </Typography>
                {estado?.rol && (
                  <Chip
                    size="small"
                    icon={<ShieldOutlined sx={{ fontSize: '12px !important', color: '#fff !important' }} />}
                    label={estado.rol}
                    sx={{
                      height: 18, fontSize: 10, fontWeight: 700,
                      bgcolor: 'rgba(255,255,255,0.16)', color: '#fff',
                    }}
                  />
                )}
              </Stack>
            </Box>
            <Tooltip title="Historial">
              <IconButton size="small" sx={{ color: '#fff' }} onClick={() => setVerHistorial(v => !v)}>
                <HistoryRounded fontSize="small" />
              </IconButton>
            </Tooltip>
            <Tooltip title="Nueva conversación">
              <IconButton size="small" sx={{ color: '#fff' }} onClick={nuevaConversacion}>
                <AddCommentOutlined fontSize="small" />
              </IconButton>
            </Tooltip>
            <Tooltip title="Cerrar">
              <IconButton size="small" sx={{ color: '#fff' }} onClick={() => setAbierto(false)}>
                <CloseRounded fontSize="small" />
              </IconButton>
            </Tooltip>
          </Stack>

          {/* Historial desplegable */}
          <Collapse in={verHistorial}>
            <Box sx={{ maxHeight: 200, overflowY: 'auto', bgcolor: '#F8FAFC', borderBottom: `1px solid ${PALETA.niebla}` }}>
              <Typography variant="caption" sx={{ px: 2, pt: 1, pb: 0.5, display: 'block', fontWeight: 700, color: PALETA.acero }}>
                CONVERSACIONES RECIENTES
              </Typography>
              {conversaciones.length === 0 ? (
                <Typography variant="caption" sx={{ px: 2, pb: 1.5, display: 'block', color: PALETA.acero }}>
                  Aún no hay conversaciones guardadas.
                </Typography>
              ) : (
                <List dense disablePadding>
                  {conversaciones.map(c => (
                    <ListItemButton
                      key={c.id}
                      selected={c.id === conversacionId}
                      onClick={() => cargarConversacion(c.id)}
                      sx={{ py: 0.5, px: 2 }}
                    >
                      <ListItemText
                        primary={c.titulo || `Chat #${c.id}`}
                        secondary={`${c.canal} · ${new Date(c.ultimo_en).toLocaleDateString('es-CO')}`}
                        primaryTypographyProps={{ fontSize: 12.5, noWrap: true, fontWeight: 600 }}
                        secondaryTypographyProps={{ fontSize: 11 }}
                      />
                      <IconButton
                        size="small"
                        onClick={e => {
                          e.stopPropagation()
                          adminBotApi.borrarConversacion(c.id).then(() => {
                            setConversaciones(prev => prev.filter(x => x.id !== c.id))
                            if (c.id === conversacionId) nuevaConversacion()
                          })
                        }}
                      >
                        <DeleteOutlineRounded fontSize="inherit" />
                      </IconButton>
                    </ListItemButton>
                  ))}
                </List>
              )}
            </Box>
          </Collapse>

          {/* Mensajes */}
          <Box ref={listaRef} sx={{ flex: 1, overflowY: 'auto', p: 2, display: 'flex', flexDirection: 'column', gap: 1.25, bgcolor: '#FFFFFF' }}>
            {estado && !estado.activo && (
              <Alert severity="warning" sx={{ borderRadius: 2, fontSize: 12.5 }}>
                {estado.detalle || 'Configure GEMINI_API_KEY (Google AI Studio) o TITTANBOT_API_KEY en el servidor para activar el Copiloto IA.'}
              </Alert>
            )}

            {mensajes.length === 0 && (
              <Stack spacing={1.5} sx={{ my: 'auto', py: 2 }}>
                <Typography fontWeight={700} fontSize={14.5} color={PALETA.tinta}>
                  ¿En qué le ayudo hoy con la plataforma?
                </Typography>
                <Typography fontSize={12.5} color="text.secondary">
                  Trabajo con sus permisos exactos ({estado?.rol ?? 'OPERADOR'}) sobre empresas, cartera, soporte,
                  proyectos, fallos y automatizaciones por Telegram y WhatsApp.
                </Typography>
                <Stack spacing={0.85}>
                  {sugerencias.map(s => (
                    <Button
                      key={s}
                      variant="outlined"
                      size="small"
                      onClick={() => enviar(s)}
                      disabled={ocupado || (estado !== null && !estado.activo)}
                      sx={{
                        justifyContent: 'flex-start', textAlign: 'left', textTransform: 'none',
                        borderRadius: 2.5, py: 0.9, px: 1.5, fontSize: 12.5, color: PALETA.tinta,
                        borderColor: PALETA.niebla,
                        '&:hover': { borderColor: ACENTO.base, bgcolor: alpha(ACENTO.base, 0.04) },
                      }}
                    >
                      {s}
                    </Button>
                  ))}
                </Stack>
              </Stack>
            )}

            {mensajes.map((m, idx) => {
              const mio = m.rol === 'usuario'
              return (
                <Box key={idx} sx={{ display: 'flex', justifyContent: mio ? 'flex-end' : 'flex-start' }}>
                  <Box sx={{
                    maxWidth: '90%', px: 1.5, py: 1, borderRadius: 2.5, fontSize: 13.3, lineHeight: 1.5,
                    wordBreak: 'break-word',
                    ...(mio
                      ? { bgcolor: ACENTO.profundo, color: '#fff', borderBottomRightRadius: 6 }
                      : {
                          bgcolor: m.error ? '#FEF2F2' : '#F3F4F6',
                          color: m.error ? '#991B1B' : PALETA.tinta,
                          borderBottomLeftRadius: 6,
                        }),
                  }}>
                    {m.texto && <TextoMarkdown texto={m.texto} />}

                    {m.accion && (
                      <Box sx={{
                        mt: m.texto ? 1 : 0, p: 1.25, borderRadius: 2, bgcolor: '#fff',
                        border: `1px solid ${alpha(ACENTO.base, 0.4)}`,
                      }}>
                        <Typography sx={{ fontSize: 10.5, fontWeight: 800, color: ACENTO.profundo, letterSpacing: '0.06em', mb: 0.5 }}>
                          CONFIRMAR ACCIÓN
                        </Typography>
                        <Typography sx={{ fontSize: 12.6, color: PALETA.tinta }}>
                          {m.accion.resumen.split(' · ').map((p, i) => <Box key={i}>{p}</Box>)}
                        </Typography>
                        {!m.resuelta ? (
                          <Stack direction="row" spacing={1} mt={1.25}>
                            <Button
                              size="small" variant="contained" disabled={ocupado} startIcon={<CheckRounded />}
                              onClick={() => confirmar(idx, true)}
                              sx={{ textTransform: 'none', fontWeight: 700, borderRadius: 99, bgcolor: ACENTO.base }}
                            >
                              Confirmar
                            </Button>
                            <Button
                              size="small" disabled={ocupado} onClick={() => confirmar(idx, false)}
                              sx={{ textTransform: 'none', borderRadius: 99, color: PALETA.grafito }}
                            >
                              Cancelar
                            </Button>
                          </Stack>
                        ) : (
                          <Chip
                            size="small"
                            icon={m.resuelta === 'si' ? <CheckRounded /> : <BlockRounded />}
                            label={m.resuelta === 'si' ? 'Confirmada' : 'Cancelada'}
                            sx={{ mt: 1, height: 22, fontSize: 11, fontWeight: 700 }}
                          />
                        )}
                      </Box>
                    )}
                  </Box>
                </Box>
              )
            })}

            {ocupado && (
              <Stack direction="row" spacing={1} alignItems="center" sx={{ px: 1, py: 0.5 }}>
                <CircularProgress size={16} />
                <Typography variant="caption" color="text.secondary">
                  Consultando la consola…
                </Typography>
              </Stack>
            )}
          </Box>

          <Divider />

          {/* Barra de entrada */}
          <Stack direction="row" spacing={1} alignItems="center" sx={{ p: 1.25, bgcolor: '#F8FAFC' }}>
            <InputBase
              inputRef={entradaRef}
              fullWidth
              multiline
              maxRows={4}
              placeholder="Pregunte el estatus o pida una acción…"
              value={texto}
              disabled={ocupado || (estado !== null && !estado.activo)}
              onChange={e => setTexto(e.target.value)}
              onKeyDown={e => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault()
                  enviar()
                }
              }}
              sx={{
                px: 1.5, py: 0.75, borderRadius: 3, bgcolor: '#fff', fontSize: 13.5,
                border: `1px solid ${PALETA.niebla}`,
              }}
            />
            <IconButton
              color="primary"
              disabled={ocupado || !texto.trim() || (estado !== null && !estado.activo)}
              onClick={() => enviar()}
              sx={{
                bgcolor: ACENTO.base, color: '#fff', width: 40, height: 40,
                '&:hover': { bgcolor: ACENTO.profundo },
                '&.Mui-disabled': { bgcolor: PALETA.niebla, color: '#fff' },
              }}
            >
              <SendRounded fontSize="small" />
            </IconButton>
          </Stack>
        </Paper>
      )}
    </>
  )
}
