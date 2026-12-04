/**
 * TMS · Centro de Alertas (`/tms/alertas`)
 *
 * Bandeja operable ordenada por riesgo (severidad, SLA vencido y antigüedad),
 * acciones masivas, enlace directo en URL (`?alerta=123`) y panel lateral de
 * detalle con evidencia, mini mapa, contacto WhatsApp (`wa.me`), historial del
 * viaje y bitácora completa de gestión.
 */
import { useMemo, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  Alert, Box, Button, Checkbox, Chip, CircularProgress, Dialog, DialogActions,
  DialogContent, DialogTitle, Divider, Drawer, FormControlLabel, IconButton,
  InputAdornment, MenuItem, Paper, Stack, Switch, Table, TableBody, TableCell,
  TableContainer, TableHead, TableRow, TextField, Tooltip, Typography, alpha,
} from '@mui/material'
import {
  CheckCircle, Close, DoneAll, ErrorOutline, NotificationsActive, OpenInNew,
  Phone, PlayArrow, Refresh, Replay, Search, Send, TrendingUp, WhatsApp,
} from '@mui/icons-material'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { Layout } from '@/components/layout/Layout'
import { MapaSeguimiento } from '@/components/mapa/MapaSeguimiento'
import { EnlaceEntidad } from '@/components/tms/vista360/EnlaceEntidad'
import { AlertaBandejaItemTMS, tmsApi } from '@/api/tms'
import { ACENTO, COLOR_MODULO, ESTADO, VAR } from '@/config/marca'

const TMS_COLOR = COLOR_MODULO

const ESTADOS_FILTRO = [
  { value: 'ABIERTAS', label: 'Abiertas' },
  { value: '', label: 'Todas' },
  { value: 'NUEVA', label: 'Nuevas' },
  { value: 'RECONOCIDA', label: 'Reconocidas' },
  { value: 'EN_GESTION', label: 'En gestión' },
  { value: 'CERRADA', label: 'Cerradas' },
  { value: 'DESCARTADA', label: 'Descartadas' },
]

const NIVELES = ['', 'CRITICA', 'ALTA', 'MEDIA', 'BAJA', 'INFO']

const TIPOS_ALERTA_LABELS: Record<string, string> = {
  RETRASO_VIAJE: 'Retraso de viaje',
  SIN_GPS: 'Sin señal GPS',
  GPS_SIN_COMUNICACION: 'Sin señal GPS',
  VELOCIDAD_EXCESIVA: 'Velocidad excesiva',
  VENCIMIENTO_DOCUMENTO: 'Vencimiento documento',
  VEHICULO_FUERA_SERVICIO: 'Vehículo fuera de servicio',
  CONDUCTOR_SIN_DESCANSO: 'Conductor sin descanso',
  DESVIO_RUTA: 'Desvío de ruta',
  SOSPECHA_DESVIO: 'Sospecha de desvío',
  DESVIO_CONFIRMADO: 'Desvío confirmado',
  REINCORPORACION: 'Reincorporación',
  RETROCESO: 'Retroceso',
  DETENCION_PROLONGADA: 'Detención prolongada',
  SIN_POD: 'Sin prueba de entrega',
  DOCUMENTOS_INCOMPLETOS: 'Documentos incompletos',
}

function colorNivel(nivel: string): string {
  if (nivel === 'CRITICA') return ESTADO.peligro
  if (nivel === 'ALTA' || nivel === 'MEDIA') return ESTADO.alerta
  if (nivel === 'BAJA') return ACENTO.base
  return VAR.textoSecundario
}

function colorEstado(estado: string): string {
  if (estado === 'NUEVA') return ESTADO.peligro
  if (estado === 'RECONOCIDA' || estado === 'EN_GESTION') return ESTADO.alerta
  if (estado === 'CERRADA') return ESTADO.exito
  return VAR.textoSecundario
}

function fmtFecha(s?: string | null): string {
  if (!s) return '—'
  const d = new Date(s)
  return Number.isNaN(d.getTime())
    ? '—'
    : d.toLocaleString('es-CO', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })
}

function enlaceWaMe(telefono?: string | null, texto = ''): string | null {
  if (!telefono) return null
  const dig = telefono.replace(/\D/g, '')
  if (!dig) return null
  const num = dig.length === 10 ? `57${dig}` : dig
  return `https://wa.me/${num}${texto ? `?text=${encodeURIComponent(texto)}` : ''}`
}

export default function TMSAlertas() {
  const qc = useQueryClient()
  const nav = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()

  const alertaUrlId = searchParams.get('alerta') ? Number(searchParams.get('alerta')) : null

  const [estado, setEstado] = useState('ABIERTAS')
  const [nivel, setNivel] = useState('')
  const [tipo, setTipo] = useState('')
  const [soloSla, setSoloSla] = useState(false)
  const [busqueda, setBusqueda] = useState('')
  const [seleccion, setSeleccion] = useState<number[]>([])
  const [comentario, setComentario] = useState('')
  const [cerrarDialog, setCerrarDialog] = useState<{ ids: number[]; modo: 'cerrar' | 'descartar' } | null>(null)
  const [causaId, setCausaId] = useState<string>('')
  const [comentarioCierre, setComentarioCierre] = useState('')

  const paramsQuery = useMemo(() => ({
    estado: estado || undefined,
    nivel: nivel || undefined,
    tipo: tipo || undefined,
    solo_sla_vencido: soloSla || undefined,
    q: busqueda.trim() || undefined,
  }), [estado, nivel, tipo, soloSla, busqueda])

  const { data: bandeja, isLoading, refetch } = useQuery({
    queryKey: ['tms-alertas-bandeja', paramsQuery],
    queryFn: () => tmsApi.bandejaAlertas(paramsQuery),
    refetchInterval: 30_000,
  })

  const { data: causas = [] } = useQuery({
    queryKey: ['tms-alertas-causas'],
    queryFn: () => tmsApi.causasCierreAlertas(),
    staleTime: 300_000,
  })

  const { data: detalle, isLoading: cargandoDet } = useQuery({
    queryKey: ['tms-alerta-detalle', alertaUrlId],
    queryFn: () => tmsApi.detalleAlerta(alertaUrlId!),
    enabled: alertaUrlId !== null && Number.isFinite(alertaUrlId),
  })

  const refrescar = () => {
    qc.invalidateQueries({ queryKey: ['tms-alertas-bandeja'] })
    if (alertaUrlId) qc.invalidateQueries({ queryKey: ['tms-alerta-detalle', alertaUrlId] })
  }

  const mutAccion = useMutation({
    mutationFn: (vars: {
      id: number
      accion: 'reconocer' | 'asignar' | 'comentar' | 'escalar' | 'cerrar' | 'descartar' | 'reabrir'
      texto?: string
      causa_cierre_id?: number
    }) => tmsApi.accionAlerta(vars.id, {
      accion: vars.accion,
      texto: vars.texto,
      causa_cierre_id: vars.causa_cierre_id,
    }),
    onSuccess: (_, v) => {
      toast.success(`Acción «${v.accion}» registrada`)
      setComentario('')
      refrescar()
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || 'No se pudo aplicar la acción'),
  })

  const mutMasivo = useMutation({
    mutationFn: (body: { alerta_ids: number[]; accion: 'reconocer' | 'cerrar' | 'descartar'; causa_cierre_id?: number; texto?: string }) =>
      tmsApi.accionAlertasMasivo(body),
    onSuccess: (res) => {
      toast.success(`${res.procesadas} alerta(s) actualizadas`)
      setSeleccion([])
      setCerrarDialog(null)
      setCausaId('')
      setComentarioCierre('')
      refrescar()
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || 'No se pudo completar la acción masiva'),
  })

  const abrirDetalle = (id: number) => {
    const next = new URLSearchParams(searchParams)
    next.set('alerta', String(id))
    setSearchParams(next)
  }

  const cerrarDetalle = () => {
    const next = new URLSearchParams(searchParams)
    next.delete('alerta')
    setSearchParams(next)
  }

  const items = bandeja?.items ?? []
  const cnt = bandeja?.contadores ?? {}

  const toggleSel = (id: number) =>
    setSeleccion(prev => (prev.includes(id) ? prev.filter(x => x !== id) : [...prev, id]))

  const confirmarCierre = () => {
    if (!cerrarDialog) return
    if (cerrarDialog.ids.length === 1) {
      mutAccion.mutate({
        id: cerrarDialog.ids[0],
        accion: cerrarDialog.modo,
        causa_cierre_id: causaId ? Number(causaId) : undefined,
        texto: comentarioCierre.trim() || undefined,
      })
      setCerrarDialog(null)
      setCausaId('')
      setComentarioCierre('')
    } else {
      mutMasivo.mutate({
        alerta_ids: cerrarDialog.ids,
        accion: cerrarDialog.modo,
        causa_cierre_id: causaId ? Number(causaId) : undefined,
        texto: comentarioCierre.trim() || undefined,
      })
    }
  }

  return (
    <Layout>
      <Box sx={{ p: 3 }}>
        {/* Encabezado */}
        <Stack direction={{ xs: 'column', sm: 'row' }} alignItems={{ sm: 'center' }} justifyContent="space-between" spacing={2} mb={2.5}>
          <Stack direction="row" alignItems="center" spacing={1.5}>
            <Box sx={{ p: 1.25, borderRadius: 2, bgcolor: alpha(TMS_COLOR, 0.12), display: 'flex' }}>
              <NotificationsActive sx={{ color: TMS_COLOR, fontSize: 26 }} />
            </Box>
            <Box>
              <Typography variant="h5" fontWeight={800}>Centro de Alertas TMS</Typography>
              <Typography variant="body2" color="text.secondary">
                Bandeja operable ordenada por riesgo, SLA y escalamiento
              </Typography>
            </Box>
          </Stack>
          <Stack direction="row" spacing={1}>
            <Button size="small" variant="outlined" onClick={() => nav('/tms/config')}>
              Configurar reglas
            </Button>
            <Button size="small" variant="contained" startIcon={<Refresh />} onClick={() => refetch()} sx={{ bgcolor: TMS_COLOR }}>
              Actualizar
            </Button>
          </Stack>
        </Stack>

        {/* Contadores clicables por estado */}
        <Stack direction="row" spacing={1.5} mb={2.5} flexWrap="wrap" useFlexGap>
          {[
            { k: 'NUEVA', label: 'Nuevas', valor: cnt.NUEVA ?? 0, color: ESTADO.peligro },
            { k: 'RECONOCIDA', label: 'Reconocidas', valor: cnt.RECONOCIDA ?? 0, color: ESTADO.alerta },
            { k: 'EN_GESTION', label: 'En gestión', valor: cnt.EN_GESTION ?? 0, color: ACENTO.base },
            { k: 'CERRADA', label: 'Cerradas', valor: cnt.CERRADA ?? 0, color: ESTADO.exito },
            { k: 'SLA', label: 'SLA vencido', valor: cnt.SLA_VENCIDO ?? 0, color: ESTADO.peligro },
          ].map(card => (
            <Paper
              key={card.k}
              variant="outlined"
              onClick={() => {
                if (card.k === 'SLA') { setSoloSla(s => !s); setEstado('ABIERTAS') }
                else { setSoloSla(false); setEstado(card.k) }
              }}
              sx={{
                px: 2, py: 1.25, borderRadius: 2, cursor: 'pointer', minWidth: 135,
                borderColor: (card.k === 'SLA' ? soloSla : estado === card.k) ? card.color : VAR.borde,
                bgcolor: (card.k === 'SLA' ? soloSla : estado === card.k) ? alpha(card.color, 0.08) : VAR.superficie,
              }}
            >
              <Typography variant="caption" color="text.secondary">{card.label}</Typography>
              <Typography variant="h5" fontWeight={800} sx={{ color: card.color }}>{card.valor}</Typography>
            </Paper>
          ))}
        </Stack>

        {/* Filtros y acciones masivas */}
        <Paper variant="outlined" sx={{ p: 2, mb: 2, borderRadius: 2 }}>
          <Stack direction={{ xs: 'column', md: 'row' }} spacing={1.5} alignItems={{ md: 'center' }} flexWrap="wrap" useFlexGap>
            <TextField
              size="small"
              placeholder="Buscar por mensaje, código o placa..."
              value={busqueda}
              onChange={e => setBusqueda(e.target.value)}
              InputProps={{ startAdornment: <InputAdornment position="start"><Search fontSize="small" /></InputAdornment> }}
              sx={{ flex: 1, minWidth: 220 }}
            />
            <TextField select size="small" label="Estado" value={estado} onChange={e => setEstado(e.target.value)} sx={{ minWidth: 145 }}>
              {ESTADOS_FILTRO.map(o => <MenuItem key={o.value} value={o.value}>{o.label}</MenuItem>)}
            </TextField>
            <TextField select size="small" label="Severidad" value={nivel} onChange={e => setNivel(e.target.value)} sx={{ minWidth: 130 }}>
              <MenuItem value="">Todas</MenuItem>
              {NIVELES.filter(Boolean).map(n => <MenuItem key={n} value={n}>{n}</MenuItem>)}
            </TextField>
            <TextField select size="small" label="Tipo" value={tipo} onChange={e => setTipo(e.target.value)} sx={{ minWidth: 185 }}>
              <MenuItem value="">Todos los tipos</MenuItem>
              {Object.entries(TIPOS_ALERTA_LABELS).map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}
            </TextField>
            <FormControlLabel
              control={<Switch size="small" checked={soloSla} onChange={(_, c) => setSoloSla(c)} />}
              label={<Typography variant="caption" fontWeight={600}>Solo SLA vencido</Typography>}
            />
          </Stack>

          {seleccion.length > 0 && (
            <Stack direction="row" spacing={1} alignItems="center" mt={1.5} pt={1.5} sx={{ borderTop: `1px solid ${VAR.borde}` }}>
              <Typography variant="caption" fontWeight={700}>{seleccion.length} seleccionada(s):</Typography>
              <Button
                size="small"
                variant="outlined"
                startIcon={<CheckCircle />}
                disabled={mutMasivo.isPending}
                onClick={() => mutMasivo.mutate({ alerta_ids: seleccion, accion: 'reconocer' })}
              >
                Reconocer
              </Button>
              <Button
                size="small"
                variant="contained"
                color="success"
                startIcon={<DoneAll />}
                disabled={mutMasivo.isPending}
                onClick={() => setCerrarDialog({ ids: seleccion, modo: 'cerrar' })}
              >
                Cerrar con causa
              </Button>
              <Button size="small" color="inherit" onClick={() => setSeleccion([])}>Limpiar</Button>
            </Stack>
          )}
        </Paper>

        {/* Tabla de alertas */}
        <TableContainer component={Paper} variant="outlined" sx={{ borderRadius: 2 }}>
          <Table size="small">
            <TableHead>
              <TableRow sx={{ bgcolor: alpha(TMS_COLOR, 0.06) }}>
                <TableCell padding="checkbox">
                  <Checkbox
                    size="small"
                    checked={items.length > 0 && seleccion.length === items.length}
                    onChange={(_, c) => setSeleccion(c ? items.map(i => i.id) : [])}
                  />
                </TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Severidad</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Tipo / Mensaje</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Viaje / Placa</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Estado</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>SLA</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Responsable</TableCell>
                <TableCell sx={{ fontWeight: 700 }} align="right">Fecha</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {isLoading ? (
                <TableRow><TableCell colSpan={8} align="center" sx={{ py: 4 }}><CircularProgress size={24} /></TableCell></TableRow>
              ) : items.length === 0 ? (
                <TableRow><TableCell colSpan={8} align="center" sx={{ py: 4, color: 'text.secondary' }}>Sin alertas para los filtros seleccionados</TableCell></TableRow>
              ) : items.map((a: AlertaBandejaItemTMS) => (
                <TableRow
                  key={a.id}
                  hover
                  selected={alertaUrlId === a.id}
                  onClick={() => abrirDetalle(a.id)}
                  sx={{ cursor: 'pointer' }}
                >
                  <TableCell padding="checkbox" onClick={e => e.stopPropagation()}>
                    <Checkbox size="small" checked={seleccion.includes(a.id)} onChange={() => toggleSel(a.id)} />
                  </TableCell>
                  <TableCell>
                    <Chip
                      size="small"
                      label={a.nivel}
                      sx={{ fontWeight: 700, fontSize: 11, color: colorNivel(a.nivel), bgcolor: alpha(colorNivel(a.nivel), 0.14) }}
                    />
                  </TableCell>
                  <TableCell>
                    <Typography variant="body2" fontWeight={700}>
                      {TIPOS_ALERTA_LABELS[a.tipo] ?? a.tipo}
                    </Typography>
                    <Typography variant="caption" color="text.secondary" display="block" sx={{ maxWidth: 420 }} noWrap>
                      {a.mensaje}
                    </Typography>
                  </TableCell>
                  <TableCell>
                    <Typography variant="caption" fontWeight={700} display="block">
                      {a.viaje_id ? <EnlaceEntidad tipo="viaje" id={a.viaje_id} etiqueta={a.viaje_codigo ?? `Viaje #${a.viaje_id}`} /> : (a.viaje_codigo ?? '—')}
                    </Typography>
                    <Typography variant="caption" color="text.secondary">
                      {a.vehiculo_id ? <EnlaceEntidad tipo="vehiculo" id={a.vehiculo_id} etiqueta={a.vehiculo_placa ?? `#${a.vehiculo_id}`} negrita={false} /> : (a.vehiculo_placa ?? '')}
                    </Typography>
                  </TableCell>
                  <TableCell>
                    <Chip
                      size="small"
                      label={a.estado.replace('_', ' ')}
                      sx={{ fontWeight: 600, fontSize: 11, color: colorEstado(a.estado), bgcolor: alpha(colorEstado(a.estado), 0.14) }}
                    />
                  </TableCell>
                  <TableCell>
                    {a.sla_vencido ? (
                      <Chip size="small" icon={<ErrorOutline fontSize="small" />} label={a.escalada ? `Escalada N${a.nivel_escalamiento}` : 'Vencido'} color="error" variant="outlined" />
                    ) : a.vence_sla_en ? (
                      <Typography variant="caption" color="text.secondary">{fmtFecha(a.vence_sla_en)}</Typography>
                    ) : '—'}
                  </TableCell>
                  <TableCell>
                    <Typography variant="caption">{a.responsable_nombre ?? 'Sin asignar'}</Typography>
                  </TableCell>
                  <TableCell align="right">
                    <Typography variant="caption" color="text.secondary">{fmtFecha(a.fecha_alerta)}</Typography>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      </Box>

      {/* Panel lateral de detalle de alerta */}
      <Drawer anchor="right" open={alertaUrlId !== null} onClose={cerrarDetalle} PaperProps={{ sx: { width: { xs: '100%', sm: 500 }, p: 2.5, bgcolor: VAR.superficie, color: VAR.textoPrincipal } }}>
        {cargandoDet || !detalle ? (
          <Box textAlign="center" py={6}><CircularProgress /></Box>
        ) : (
          <Stack spacing={2}>
            <Stack direction="row" justifyContent="space-between" alignItems="flex-start">
              <Box>
                <Stack direction="row" spacing={1} alignItems="center" mb={0.5}>
                  <Chip size="small" label={detalle.nivel} sx={{ fontWeight: 700, color: colorNivel(detalle.nivel), bgcolor: alpha(colorNivel(detalle.nivel), 0.14) }} />
                  <Chip size="small" label={detalle.estado.replace('_', ' ')} sx={{ fontWeight: 600, color: colorEstado(detalle.estado), bgcolor: alpha(colorEstado(detalle.estado), 0.14) }} />
                  {detalle.escalada && <Chip size="small" label={`Escalada N${detalle.nivel_escalamiento}`} color="error" />}
                </Stack>
                <Typography variant="h6" fontWeight={800}>
                  #{detalle.id} · {TIPOS_ALERTA_LABELS[detalle.tipo] ?? detalle.tipo}
                </Typography>
              </Box>
              <IconButton size="small" onClick={cerrarDetalle}><Close /></IconButton>
            </Stack>

            <Alert severity={detalle.nivel === 'CRITICA' ? 'error' : detalle.nivel === 'ALTA' ? 'warning' : 'info'}>
              {detalle.mensaje}
            </Alert>

            {/* Evidencia */}
            {Object.keys(detalle.datos || {}).length > 0 && (
              <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2 }}>
                <Typography variant="caption" fontWeight={700} color="text.secondary" display="block" mb={0.75}>
                  EVIDENCIA REGISTRADA
                </Typography>
                <Stack direction="row" spacing={0.75} flexWrap="wrap" useFlexGap>
                  {Object.entries(detalle.datos).map(([k, v]) => (
                    <Chip key={k} size="small" variant="outlined" label={`${k}: ${typeof v === 'object' ? JSON.stringify(v) : String(v)}`} />
                  ))}
                </Stack>
              </Paper>
            )}

            {/* Mini mapa si hay posición */}
            {detalle.posicion && (
              <MapaSeguimiento
                actual={{ lat: detalle.posicion.lat, lng: detalle.posicion.lng, etiqueta: detalle.viaje?.codigo ?? `Alerta #${detalle.id}` }}
                claveAjuste={`alerta-${detalle.id}`}
                altura={180}
                mostrarLeyenda={false}
              />
            )}

            {/* Entidades relacionadas + WhatsApp wa.me */}
            <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2 }}>
              <Stack spacing={1}>
                {detalle.viaje && (
                  <Stack direction="row" justifyContent="space-between" alignItems="center">
                    <Box>
                      <Typography variant="caption" color="text.secondary">Viaje</Typography>
                      <Typography variant="body2" fontWeight={700}>
                        <EnlaceEntidad tipo="viaje" id={detalle.viaje.id} etiqueta={detalle.viaje.codigo} /> ({detalle.viaje.origen_ciudad || '—'} → {detalle.viaje.destino_ciudad || '—'})
                      </Typography>
                    </Box>
                    <Tooltip title="Abrir seguimiento">
                      <IconButton size="small" onClick={() => nav('/tms/tracking')}><OpenInNew fontSize="small" /></IconButton>
                    </Tooltip>
                  </Stack>
                )}
                {detalle.vehiculo && (
                  <Stack direction="row" justifyContent="space-between" alignItems="center">
                    <Box>
                      <Typography variant="caption" color="text.secondary">Vehículo</Typography>
                      <Typography variant="body2" fontWeight={700}>
                        <EnlaceEntidad tipo="vehiculo" id={detalle.vehiculo.id} etiqueta={detalle.vehiculo.placa} /> {[detalle.vehiculo.marca, detalle.vehiculo.modelo].filter(Boolean).join(' ')}
                      </Typography>
                    </Box>
                    <Tooltip title="Ver vehículos">
                      <IconButton size="small" onClick={() => nav('/tms/vehiculos')}><OpenInNew fontSize="small" /></IconButton>
                    </Tooltip>
                  </Stack>
                )}
                {detalle.conductor && (
                  <Stack direction="row" justifyContent="space-between" alignItems="center">
                    <Box>
                      <Typography variant="caption" color="text.secondary">Conductor</Typography>
                      <Typography variant="body2" fontWeight={700}>
                        <EnlaceEntidad tipo="conductor" id={detalle.conductor.id} etiqueta={detalle.conductor.nombre} />
                      </Typography>
                      {detalle.conductor.telefono && (
                        <Typography variant="caption" color="text.secondary">{detalle.conductor.telefono}</Typography>
                      )}
                    </Box>
                    <Stack direction="row" spacing={0.5}>
                      {detalle.conductor.telefono && (
                        <>
                          <Tooltip title="Llamar">
                            <IconButton size="small" component="a" href={`tel:${detalle.conductor.telefono}`}>
                              <Phone fontSize="small" />
                            </IconButton>
                          </Tooltip>
                          <Tooltip title="Abrir chat de WhatsApp (sin enviar automáticamente)">
                            <IconButton
                              size="small"
                              component="a"
                              target="_blank"
                              rel="noopener noreferrer"
                              href={enlaceWaMe(detalle.conductor.telefono, `Hola ${detalle.conductor.nombre}, seguimiento alerta #${detalle.id}`) ?? '#'}
                              sx={{ color: ESTADO.exito }}
                            >
                              <WhatsApp fontSize="small" />
                            </IconButton>
                          </Tooltip>
                        </>
                      )}
                    </Stack>
                  </Stack>
                )}
              </Stack>
            </Paper>

            {/* Acciones rápidas de gestión */}
            <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
              {detalle.estado === 'NUEVA' && (
                <Button size="small" variant="contained" startIcon={<PlayArrow />} onClick={() => mutAccion.mutate({ id: detalle.id, accion: 'reconocer' })} sx={{ bgcolor: TMS_COLOR }}>
                  Reconocer
                </Button>
              )}
              {['NUEVA', 'RECONOCIDA', 'EN_GESTION'].includes(detalle.estado) && (
                <>
                  <Button size="small" variant="outlined" startIcon={<TrendingUp />} onClick={() => mutAccion.mutate({ id: detalle.id, accion: 'escalar' })}>
                    Escalar
                  </Button>
                  <Button size="small" variant="contained" color="success" startIcon={<DoneAll />} onClick={() => setCerrarDialog({ ids: [detalle.id], modo: 'cerrar' })}>
                    Cerrar con causa
                  </Button>
                  <Button size="small" color="inherit" onClick={() => setCerrarDialog({ ids: [detalle.id], modo: 'descartar' })}>
                    Descartar
                  </Button>
                </>
              )}
              {['CERRADA', 'DESCARTADA'].includes(detalle.estado) && (
                <Button size="small" variant="outlined" startIcon={<Replay />} onClick={() => mutAccion.mutate({ id: detalle.id, accion: 'reabrir' })}>
                  Reabrir
                </Button>
              )}
            </Stack>

            {/* Agregar comentario */}
            <Stack direction="row" spacing={1}>
              <TextField
                size="small"
                fullWidth
                placeholder="Registrar comentario de gestión..."
                value={comentario}
                onChange={e => setComentario(e.target.value)}
              />
              <Button
                variant="outlined"
                startIcon={<Send />}
                disabled={!comentario.trim() || mutAccion.isPending}
                onClick={() => mutAccion.mutate({ id: detalle.id, accion: 'comentar', texto: comentario.trim() })}
              >
                Enviar
              </Button>
            </Stack>

            <Divider />

            {/* Bitácora */}
            <Box>
              <Typography variant="subtitle2" fontWeight={700} mb={1}>Bitácora de gestión</Typography>
              <Stack spacing={1}>
                {detalle.bitacora.map(b => (
                  <Paper key={b.id} variant="outlined" sx={{ p: 1, borderRadius: 1.5 }}>
                    <Stack direction="row" justifyContent="space-between">
                      <Typography variant="caption" fontWeight={700}>{b.accion} · {b.usuario_nombre}</Typography>
                      <Typography variant="caption" color="text.secondary">{fmtFecha(b.creado_en)}</Typography>
                    </Stack>
                    {b.texto && <Typography variant="caption" color="text.secondary">{b.texto}</Typography>}
                  </Paper>
                ))}
              </Stack>
            </Box>

            {/* Historial de alertas del viaje */}
            {detalle.historial_viaje.length > 0 && (
              <Box>
                <Typography variant="subtitle2" fontWeight={700} mb={1}>Otras alertas del mismo viaje</Typography>
                <Stack spacing={0.75}>
                  {detalle.historial_viaje.map(h => (
                    <Paper key={h.id} variant="outlined" sx={{ p: 1, cursor: 'pointer' }} onClick={() => abrirDetalle(h.id)}>
                      <Typography variant="caption" fontWeight={700}>{TIPOS_ALERTA_LABELS[h.tipo] ?? h.tipo} · {h.estado}</Typography>
                      <Typography variant="caption" color="text.secondary" display="block" noWrap>{h.mensaje}</Typography>
                    </Paper>
                  ))}
                </Stack>
              </Box>
            )}
          </Stack>
        )}
      </Drawer>

      {/* Diálogo cerrar / descartar con causa */}
      <Dialog open={!!cerrarDialog} onClose={() => setCerrarDialog(null)} maxWidth="xs" fullWidth>
        <DialogTitle>{cerrarDialog?.modo === 'descartar' ? 'Descartar alerta(s)' : 'Cerrar alerta(s) con causa'}</DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ pt: 1 }}>
            <TextField select size="small" label="Causa de cierre" fullWidth value={causaId} onChange={e => setCausaId(e.target.value)}>
              <MenuItem value="">— Sin causa específica —</MenuItem>
              {causas.filter(c => c.activo).map(c => (
                <MenuItem key={c.id} value={String(c.id)}>{c.nombre}</MenuItem>
              ))}
            </TextField>
            <TextField
              size="small"
              label="Comentario de cierre"
              fullWidth
              multiline
              minRows={2}
              value={comentarioCierre}
              onChange={e => setComentarioCierre(e.target.value)}
            />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setCerrarDialog(null)}>Cancelar</Button>
          <Button variant="contained" onClick={confirmarCierre} sx={{ bgcolor: TMS_COLOR }}>Confirmar</Button>
        </DialogActions>
      </Dialog>
    </Layout>
  )
}
