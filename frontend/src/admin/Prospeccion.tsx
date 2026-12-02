/**
 * Prospectos — la base de posibles clientes de la operadora, primera sección
 * del CRM de la consola (Prospectos → Leads → Oportunidades → Clientes).
 *
 * No son las solicitudes de la página web (esas están en Soporte → Solicitudes
 * web): son empresas que el equipo comercial va a buscar. Llegan por cargue
 * (Excel, o la búsqueda automática con IA por `POST /prospeccion/importar`) o
 * a mano, y se trabajan llamada a llamada:
 *
 *   Nuevo ──(primera gestión)──► En trámite ──► Pasado al CRM
 *                                     └────────► Rechazado (con motivo) ──► reabrir
 *
 * Cada llamada, correo o cambio de estado queda en la historia del prospecto.
 */
import { useMemo, useRef, useState } from 'react'
import {
  Alert, Box, Button, Card, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Divider, Drawer,
  IconButton, InputAdornment, LinearProgress, MenuItem, Skeleton, Stack, Table, TableBody, TableCell,
  TableHead, TablePagination, TableRow, TextField, Tooltip, Typography,
} from '@mui/material'
import Grid from '@mui/material/Grid2'
import {
  Add, Call, Close, ContentCopy, DeleteOutline, Download, Edit, Email, EventBusy, FileUpload, Handshake, Key, Language,
  Replay, Search, ThumbDown, WhatsApp,
} from '@mui/icons-material'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { ACENTO, ESTADO, PALETA } from '@/config/marca'
import {
  mensajeDeError, prospeccionApi, type EstadoProspeccion, type FiltroProspeccion, type GestionProspecto,
  type LlaveApi, type ProspectoBase, type ProspectoEditable, type ResultadoCargue,
} from './api'

const ESTADOS: { clave: EstadoProspeccion; nombre: string; plural: string; color: string }[] = [
  { clave: 'NUEVO', nombre: 'Nuevo', plural: 'Nuevos', color: ACENTO.base },
  { clave: 'EN_TRAMITE', nombre: 'En trámite', plural: 'En trámite', color: ESTADO.alerta },
  { clave: 'CONVERTIDO', nombre: 'Lead', plural: 'Convertidos en lead', color: ESTADO.exito },
  { clave: 'RECHAZADO', nombre: 'Rechazado', plural: 'Rechazados', color: PALETA.acero },
]
const DE_ESTADO = Object.fromEntries(ESTADOS.map(e => [e.clave, e])) as Record<EstadoProspeccion, typeof ESTADOS[0]>

const TIPO: Record<string, string> = {
  LLAMADA: 'Llamada', CORREO: 'Correo', WHATSAPP: 'WhatsApp', REUNION: 'Reunión', VISITA: 'Visita',
  NOTA: 'Nota', CAMBIO_ESTADO: 'Cambio de estado', IMPORTACION: 'Cargue',
}
const RESULTADO: Record<string, string> = {
  CONTESTO: 'Contestó', NO_CONTESTO: 'No contestó', BUZON: 'Buzón de voz', VOLVER_A_LLAMAR: 'Volver a llamar',
  INTERESADO: 'Interesado', NO_INTERESADO: 'No interesado', NUMERO_ERRADO: 'Número errado',
  ENVIO_INFORMACION: 'Se envió información', AGENDO_REUNION: 'Agendó reunión',
}
const FUENTE: Record<string, string> = {
  MANUAL: 'Manual', EXCEL: 'Excel', IA: 'IA', WEB: 'Web', REFERIDO: 'Referido', FERIA: 'Feria', OTRA: 'Otra',
}
const MOTIVOS_RECHAZO = ['No le interesa', 'Sin presupuesto', 'Ya tiene proveedor', 'No es el perfil de cliente',
  'Datos errados o no se pudo contactar', 'Empresa cerrada o inactiva', 'Otro']

// Las fechas del servidor van en UTC sin zona: se les agrega la Z solo si falta.
const fechaDe = (iso?: string | null) => iso ? new Date(/[zZ]|[+-]\d\d:\d\d$/.test(iso) ? iso : iso + 'Z') : null
const corta = (iso?: string | null) => {
  const d = fechaDe(iso)
  return d && !isNaN(d.getTime()) ? d.toLocaleString('es-CO', { dateStyle: 'medium', timeStyle: 'short' }) : '—'
}
const vencida = (p: ProspectoBase) => {
  const d = fechaDe(p.proxima_accion_en)
  return !!d && d.getTime() <= Date.now() && (p.estado === 'NUEVO' || p.estado === 'EN_TRAMITE')
}
/** «2026-12-02T10:30» para un <input type="datetime-local">, desde UTC. */
const aLocal = (iso?: string | null) => {
  const d = fechaDe(iso)
  if (!d) return ''
  const z = new Date(d.getTime() - d.getTimezoneOffset() * 60000)
  return z.toISOString().slice(0, 16)
}
const desdeLocal = (v: string) => (v ? new Date(v).toISOString() : null)
const soloDigitos = (t?: string | null) => (t || '').replace(/\D/g, '')
const whatsapp = (t?: string | null) => {
  const d = soloDigitos(t)
  return d.length === 10 ? `57${d}` : d
}

function ChipEstado({ estado }: { estado: EstadoProspeccion }) {
  const e = DE_ESTADO[estado]
  return <Chip label={e.nombre} size="small" sx={{ fontWeight: 700, fontSize: 10.5, bgcolor: `${e.color}1F`, color: e.color }} />
}

export default function Prospeccion() {
  const qc = useQueryClient()
  const [filtro, setFiltro] = useState<FiltroProspeccion>({ estado: 'NUEVO' })
  const [pagina, setPagina] = useState(0)
  const [porPagina, setPorPagina] = useState(25)
  const [abierto, setAbierto] = useState<ProspectoBase | null>(null)
  const [editando, setEditando] = useState<ProspectoBase | 'nuevo' | null>(null)
  const [cargando, setCargando] = useState(false)
  const [conexion, setConexion] = useState(false)

  const resumen = useQuery({ queryKey: ['prospeccion', 'resumen'], queryFn: prospeccionApi.resumen })
  const lista = useQuery({
    queryKey: ['prospeccion', 'lista', filtro, pagina, porPagina],
    queryFn: () => prospeccionApi.listar(filtro, porPagina, pagina * porPagina),
    placeholderData: prev => prev,
  })
  const refrescar = () => qc.invalidateQueries({ queryKey: ['prospeccion'] })
  const cambiar = (f: Partial<FiltroProspeccion>) => { setFiltro(v => ({ ...v, ...f })); setPagina(0) }
  const r = resumen.data

  return (
    <Box>
      <Stack direction={{ xs: 'column', md: 'row' }} spacing={1.5} mb={2} alignItems={{ md: 'center' }}>
        <Box sx={{ flex: 1 }}>
          <Typography variant="h6" fontWeight={800}>Prospección</Typography>
          <Typography variant="body2" color="text.secondary">
            La base de posibles clientes: se carga, se llama y cada uno termina convertido en lead o rechazado con su motivo.
          </Typography>
        </Box>
        <Button variant="outlined" startIcon={<Download />} sx={{ textTransform: 'none' }}
          onClick={() => prospeccionApi.exportar(filtro).catch(e => toast.error(mensajeDeError(e)))}>
          Exportar
        </Button>
        <Button variant="outlined" startIcon={<Key />} sx={{ textTransform: 'none' }}
          onClick={() => setConexion(true)}>
          Conexión por API
        </Button>
        <Button variant="outlined" startIcon={<FileUpload />} sx={{ textTransform: 'none' }}
          onClick={() => setCargando(true)}>
          Cargar Excel
        </Button>
        <Button variant="contained" startIcon={<Add />} sx={{ textTransform: 'none', fontWeight: 700 }}
          onClick={() => setEditando('nuevo')}>
          Nuevo prospecto
        </Button>
      </Stack>

      {/* Los estados son también el filtro principal. */}
      <Grid container spacing={1.5} mb={2}>
        {ESTADOS.map(e => {
          const activo = filtro.estado === e.clave && !filtro.vencidos
          return (
            <Grid key={e.clave} size={{ xs: 6, md: 2.4 }}>
              <Card onClick={() => cambiar({ estado: activo ? '' : e.clave, vencidos: false })}
                sx={{ p: 1.5, borderRadius: 2.5, cursor: 'pointer', borderTop: `3px solid ${e.color}`,
                      outline: activo ? `2px solid ${e.color}` : 'none' }}>
                <Typography variant="caption" color="text.secondary" fontWeight={700}>{e.plural.toUpperCase()}</Typography>
                <Typography variant="h5" fontWeight={800}>{r ? r.por_estado[e.clave]?.toLocaleString('es-CO') : '…'}</Typography>
              </Card>
            </Grid>
          )
        })}
        <Grid size={{ xs: 12, md: 2.4 }}>
          <Card onClick={() => cambiar({ vencidos: !filtro.vencidos, estado: '' })}
            sx={{ p: 1.5, borderRadius: 2.5, cursor: 'pointer', borderTop: `3px solid ${ESTADO.peligro}`,
                  outline: filtro.vencidos ? `2px solid ${ESTADO.peligro}` : 'none' }}>
            <Typography variant="caption" color="text.secondary" fontWeight={700}>ACCIÓN VENCIDA</Typography>
            <Typography variant="h5" fontWeight={800} color={r?.vencidos ? ESTADO.peligro : undefined}>
              {r ? r.vencidos.toLocaleString('es-CO') : '…'}
            </Typography>
          </Card>
        </Grid>
      </Grid>

      <Card sx={{ borderRadius: 3, p: 1.5, mb: 2 }}>
        <Stack direction="row" spacing={1.25} flexWrap="wrap" useFlexGap>
          <TextField size="small" placeholder="Buscar empresa, contacto, NIT, correo o teléfono" sx={{ flex: 1, minWidth: 260 }}
            value={filtro.buscar ?? ''} onChange={e => cambiar({ buscar: e.target.value })}
            InputProps={{ startAdornment: <InputAdornment position="start"><Search fontSize="small" /></InputAdornment> }} />
          <TextField size="small" label="Ciudad" sx={{ width: 150 }} value={filtro.ciudad ?? ''}
            onChange={e => cambiar({ ciudad: e.target.value })} />
          <TextField size="small" label="Sector" sx={{ width: 150 }} value={filtro.sector ?? ''}
            onChange={e => cambiar({ sector: e.target.value })} />
          <TextField select size="small" label="Lote / búsqueda" sx={{ width: 210 }} value={filtro.lote ?? ''}
            onChange={e => cambiar({ lote: e.target.value })}>
            <MenuItem value="">Todos</MenuItem>
            {(r?.lotes ?? []).map(l => (
              <MenuItem key={`${l.lote}-${l.fuente}`} value={l.lote}>
                {l.lote} · {FUENTE[l.fuente] ?? l.fuente} ({l.abiertos}/{l.total})
              </MenuItem>
            ))}
          </TextField>
          <TextField select size="small" label="Asignado a" sx={{ width: 160 }} value={filtro.asignado ?? ''}
            onChange={e => cambiar({ asignado: e.target.value })}>
            <MenuItem value="">Todos</MenuItem>
            {(r?.asignados ?? []).map(a => <MenuItem key={a} value={a}>{a}</MenuItem>)}
          </TextField>
        </Stack>
      </Card>

      <Card sx={{ borderRadius: 3 }}>
        {lista.isFetching && <LinearProgress sx={{ height: 2 }} />}
        <Box sx={{ overflowX: 'auto' }}>
          <Table size="small">
            <TableHead>
              <TableRow>
                {['EMPRESA', 'CONTACTO', 'PRÓXIMA ACCIÓN', 'GESTIONES', 'ESTADO', 'FUENTE'].map(t => (
                  <TableCell key={t} sx={{ fontWeight: 700, fontSize: 11.5, color: PALETA.grafito }}>{t}</TableCell>
                ))}
              </TableRow>
            </TableHead>
            <TableBody>
              {lista.isLoading && [0, 1, 2, 3].map(i => (
                <TableRow key={i}><TableCell colSpan={6}><Skeleton height={30} /></TableCell></TableRow>
              ))}
              {(lista.data?.filas ?? []).map(p => (
                <TableRow key={p.id} hover onClick={() => setAbierto(p)} sx={{ cursor: 'pointer', verticalAlign: 'top' }}>
                  <TableCell sx={{ minWidth: 220 }}>
                    <Typography variant="body2" fontWeight={700}>{p.empresa}</Typography>
                    <Typography variant="caption" color="text.secondary" display="block">
                      {[p.nit && `NIT ${p.nit}`, p.sector, p.ciudad].filter(Boolean).join(' · ') || '—'}
                    </Typography>
                  </TableCell>
                  <TableCell sx={{ minWidth: 200 }}>
                    <Typography variant="body2">{p.contacto || '—'}{p.cargo ? ` · ${p.cargo}` : ''}</Typography>
                    <Typography variant="caption" color="text.secondary" display="block">
                      {[p.telefono, p.correo].filter(Boolean).join(' · ') || p.sitio_web || '—'}
                    </Typography>
                  </TableCell>
                  <TableCell sx={{ minWidth: 170 }}>
                    {p.proxima_accion_en || p.proxima_accion ? (
                      <>
                        <Typography variant="body2" fontWeight={vencida(p) ? 700 : 400}
                          color={vencida(p) ? ESTADO.peligro : undefined}>
                          {p.proxima_accion || 'Seguimiento'}
                        </Typography>
                        <Typography variant="caption" color={vencida(p) ? ESTADO.peligro : 'text.secondary'}>
                          {corta(p.proxima_accion_en)}{vencida(p) ? ' · vencida' : ''}
                        </Typography>
                      </>
                    ) : <Typography variant="caption" color="text.secondary">—</Typography>}
                  </TableCell>
                  <TableCell>
                    <Typography variant="body2">{p.gestiones}</Typography>
                    <Typography variant="caption" color="text.secondary">
                      {p.ultima_gestion_en ? corta(p.ultima_gestion_en) : 'Sin gestión'}
                    </Typography>
                  </TableCell>
                  <TableCell sx={{ minWidth: 130 }}>
                    <ChipEstado estado={p.estado} />
                    {p.motivo_rechazo && (
                      <Typography variant="caption" color="text.secondary" display="block" mt={0.4}>{p.motivo_rechazo}</Typography>
                    )}
                    {p.lead_codigo && (
                      <Typography variant="caption" color="text.secondary" display="block" mt={0.4}>Lead {p.lead_codigo}</Typography>
                    )}
                  </TableCell>
                  <TableCell>
                    <Typography variant="caption" display="block">{FUENTE[p.fuente] ?? p.fuente}</Typography>
                    {p.lote && <Typography variant="caption" color="text.secondary">{p.lote}</Typography>}
                  </TableCell>
                </TableRow>
              ))}
              {!lista.isLoading && !lista.data?.filas.length && (
                <TableRow>
                  <TableCell colSpan={6}>
                    <Box sx={{ textAlign: 'center', py: 6, color: PALETA.acero }}>
                      <EventBusy sx={{ fontSize: 40, opacity: 0.4 }} />
                      <Typography variant="body2" mt={1}>No hay prospectos con este filtro.</Typography>
                      <Typography variant="caption">Cárguelos desde un Excel o créelos a mano.</Typography>
                    </Box>
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </Box>
        <TablePagination component="div" count={lista.data?.total ?? 0} page={pagina} rowsPerPage={porPagina}
          onPageChange={(_, n) => setPagina(n)} rowsPerPageOptions={[25, 50, 100]}
          onRowsPerPageChange={e => { setPorPagina(Number(e.target.value)); setPagina(0) }}
          labelRowsPerPage="Por página" labelDisplayedRows={({ from, to, count }) => `${from}–${to} de ${count}`} />
      </Card>

      {abierto && (
        <Detalle prospecto={abierto} onCerrar={() => setAbierto(null)}
          onCambio={p => { setAbierto(p); refrescar() }} onEditar={() => setEditando(abierto)} />
      )}
      {editando && (
        <Formulario prospecto={editando === 'nuevo' ? null : editando} onCerrar={() => setEditando(null)}
          onListo={p => { setEditando(null); refrescar(); setAbierto(p) }} />
      )}
      {cargando && <Cargue onCerrar={() => setCargando(false)} onListo={() => { setCargando(false); refrescar() }} />}
      {conexion && <Conexion onCerrar={() => { setConexion(false); refrescar() }} />}
    </Box>
  )
}

/* ─── Detalle: datos, contacto rápido, gestión e historia ────────────────── */

function Detalle({ prospecto: p, onCerrar, onCambio, onEditar }: {
  prospecto: ProspectoBase; onCerrar: () => void; onCambio: (p: ProspectoBase) => void; onEditar: () => void
}) {
  const qc = useQueryClient()
  const historia = useQuery({ queryKey: ['prospeccion', 'gestiones', p.id], queryFn: () => prospeccionApi.gestiones(p.id) })
  const [g, setG] = useState({ tipo: 'LLAMADA', resultado: '', nota: '', proxima_accion: '', proxima_accion_en: '' })
  const [rechazo, setRechazo] = useState(false)
  const abierto = p.estado === 'NUEVO' || p.estado === 'EN_TRAMITE'

  const listo = (n: ProspectoBase, msg: string) => {
    toast.success(msg)
    onCambio(n)
    qc.invalidateQueries({ queryKey: ['prospeccion', 'gestiones', p.id] })
  }
  const gestionar = useMutation({
    mutationFn: () => prospeccionApi.gestionar(p.id, {
      tipo: g.tipo, resultado: g.resultado || null, nota: g.nota || null,
      proxima_accion: g.proxima_accion || null, proxima_accion_en: desdeLocal(g.proxima_accion_en),
    }),
    onSuccess: n => {
      setG({ tipo: g.tipo, resultado: '', nota: '', proxima_accion: '', proxima_accion_en: '' })
      listo(n, p.estado === 'NUEVO' ? 'Gestión registrada: quedó en trámite' : 'Gestión registrada')
    },
    onError: e => toast.error(mensajeDeError(e)),
  })
  const reabrir = useMutation({
    mutationFn: () => prospeccionApi.estado(p.id, 'EN_TRAMITE', undefined, 'Reabierto'),
    onSuccess: n => listo(n, 'Reabierto: quedó en trámite'),
    onError: e => toast.error(mensajeDeError(e)),
  })
  const alCrm = useMutation({
    mutationFn: () => prospeccionApi.alCrm(p.id),
    onSuccess: r => {
      listo(r.prospecto, r.ya_estaba ? `Ya era el lead ${r.lead_codigo}` : `Convertido en el lead ${r.lead_codigo}: sígalo en Leads`)
      qc.invalidateQueries({ queryKey: ['crm'] })
    },
    onError: e => toast.error(mensajeDeError(e)),
  })
  const borrar = useMutation({
    mutationFn: () => prospeccionApi.eliminar(p.id),
    onSuccess: () => { toast.success('Prospecto eliminado'); qc.invalidateQueries({ queryKey: ['prospeccion'] }); onCerrar() },
    onError: e => toast.error(mensajeDeError(e)),
  })

  const datos: [string, string | null | undefined][] = [
    ['NIT', p.nit], ['Sector', p.sector], ['Ciudad', [p.ciudad, p.departamento].filter(Boolean).join(', ')],
    ['Dirección', p.direccion], ['Tamaño', p.tamano], ['Sitio web', p.sitio_web], ['Cargo', p.cargo],
    ['Asignado a', p.asignado_a], ['Prioridad', p.prioridad.charAt(0) + p.prioridad.slice(1).toLowerCase()],
    ['Fuente', `${FUENTE[p.fuente] ?? p.fuente}${p.lote ? ` · ${p.lote}` : ''}`], ['Creado', corta(p.created_at)],
  ]

  return (
    <Drawer anchor="right" open onClose={onCerrar} PaperProps={{
      // El tema pinta los cajones como la barra lateral (oscuros); este es una ficha de trabajo.
      sx: { width: { xs: '100%', sm: 560 }, bgcolor: PALETA.lienzo, color: PALETA.tinta, backgroundImage: 'none' },
    }}>
      <Box sx={{ p: 2.5 }}>
        <Stack direction="row" alignItems="flex-start" spacing={1}>
          <Box sx={{ flex: 1 }}>
            <Typography variant="h6" fontWeight={800} lineHeight={1.2}>{p.empresa}</Typography>
            <Typography variant="body2" color="text.secondary">
              {p.contacto || 'Sin contacto'}{p.cargo ? ` · ${p.cargo}` : ''}
            </Typography>
            <Stack direction="row" spacing={0.75} mt={1} alignItems="center">
              <ChipEstado estado={p.estado} />
              {p.motivo_rechazo && <Typography variant="caption" color="text.secondary">{p.motivo_rechazo}</Typography>}
              {p.lead_codigo && <Typography variant="caption" color="text.secondary">Lead {p.lead_codigo}</Typography>}
            </Stack>
          </Box>
          <Tooltip title="Editar datos"><IconButton onClick={onEditar}><Edit /></IconButton></Tooltip>
          <IconButton onClick={onCerrar}><Close /></IconButton>
        </Stack>

        {/* Contacto en un clic */}
        <Stack direction="row" spacing={1} mt={2} flexWrap="wrap" useFlexGap>
          {p.telefono && <Button size="small" variant="outlined" startIcon={<Call />} href={`tel:${soloDigitos(p.telefono)}`}
            sx={{ textTransform: 'none' }}>{p.telefono}</Button>}
          {p.telefono && <Button size="small" variant="outlined" startIcon={<WhatsApp />} target="_blank"
            href={`https://wa.me/${whatsapp(p.telefono)}`} sx={{ textTransform: 'none' }}>WhatsApp</Button>}
          {p.correo && <Button size="small" variant="outlined" startIcon={<Email />} href={`mailto:${p.correo}`}
            sx={{ textTransform: 'none' }}>{p.correo}</Button>}
          {p.sitio_web && <Button size="small" variant="outlined" startIcon={<Language />} target="_blank"
            href={p.sitio_web.startsWith('http') ? p.sitio_web : `https://${p.sitio_web}`} sx={{ textTransform: 'none' }}>Sitio</Button>}
        </Stack>

        {/* Acciones de estado */}
        <Stack direction="row" spacing={1} mt={2}>
          {p.estado !== 'CONVERTIDO' && p.estado !== 'RECHAZADO' && (
            <Button variant="contained" color="success" startIcon={<Handshake />} disabled={alCrm.isPending}
              onClick={() => alCrm.mutate()} sx={{ textTransform: 'none', fontWeight: 700 }}>Convertir en lead</Button>
          )}
          {abierto && (
            <Button variant="outlined" color="inherit" startIcon={<ThumbDown />} onClick={() => setRechazo(true)}
              sx={{ textTransform: 'none' }}>Rechazar</Button>
          )}
          {p.estado === 'RECHAZADO' && (
            <Button variant="outlined" startIcon={<Replay />} disabled={reabrir.isPending} onClick={() => reabrir.mutate()}
              sx={{ textTransform: 'none' }}>Reabrir</Button>
          )}
          <Box sx={{ flex: 1 }} />
          {p.gestiones === 0 && (
            <Tooltip title="Solo para lo cargado por error: un prospecto trabajado se rechaza, no se borra">
              <IconButton color="error" onClick={() => { if (confirm(`¿Eliminar «${p.empresa}»?`)) borrar.mutate() }}>
                <DeleteOutline />
              </IconButton>
            </Tooltip>
          )}
        </Stack>

        {/* Registrar gestión */}
        {abierto && (
          <Card variant="outlined" sx={{ p: 1.75, mt: 2, borderRadius: 2.5 }}>
            <Typography variant="subtitle2" fontWeight={800} mb={1.25}>Registrar gestión</Typography>
            <Grid container spacing={1.25}>
              <Grid size={6}>
                <TextField select size="small" fullWidth label="Tipo" value={g.tipo}
                  onChange={e => setG({ ...g, tipo: e.target.value })}>
                  {['LLAMADA', 'WHATSAPP', 'CORREO', 'REUNION', 'VISITA', 'NOTA'].map(t => <MenuItem key={t} value={t}>{TIPO[t]}</MenuItem>)}
                </TextField>
              </Grid>
              <Grid size={6}>
                <TextField select size="small" fullWidth label="Resultado" value={g.resultado}
                  onChange={e => setG({ ...g, resultado: e.target.value })}>
                  <MenuItem value="">—</MenuItem>
                  {Object.entries(RESULTADO).map(([k, v]) => <MenuItem key={k} value={k}>{v}</MenuItem>)}
                </TextField>
              </Grid>
              <Grid size={12}>
                <TextField size="small" fullWidth multiline minRows={2} label="Qué pasó"
                  value={g.nota} onChange={e => setG({ ...g, nota: e.target.value })} />
              </Grid>
              <Grid size={7}>
                <TextField size="small" fullWidth label="Próxima acción" placeholder="Llamar de nuevo, enviar propuesta…"
                  value={g.proxima_accion} onChange={e => setG({ ...g, proxima_accion: e.target.value })} />
              </Grid>
              <Grid size={5}>
                <TextField size="small" fullWidth type="datetime-local" label="Cuándo" InputLabelProps={{ shrink: true }}
                  value={g.proxima_accion_en} onChange={e => setG({ ...g, proxima_accion_en: e.target.value })} />
              </Grid>
            </Grid>
            <Stack direction="row" justifyContent="flex-end" mt={1.25}>
              <Button variant="contained" disabled={gestionar.isPending || (!g.nota && !g.resultado)}
                onClick={() => gestionar.mutate()} sx={{ textTransform: 'none', fontWeight: 700 }}>Guardar gestión</Button>
            </Stack>
            {(p.proxima_accion || p.proxima_accion_en) && (
              <Typography variant="caption" color={vencida(p) ? ESTADO.peligro : 'text.secondary'} display="block" mt={1}>
                Pendiente: {p.proxima_accion || 'Seguimiento'} · {corta(p.proxima_accion_en)}{vencida(p) ? ' (vencida)' : ''}
              </Typography>
            )}
          </Card>
        )}

        {/* Datos */}
        <Typography variant="subtitle2" fontWeight={800} mt={2.5} mb={1}>Datos</Typography>
        <Grid container spacing={1}>
          {datos.filter(([, v]) => v).map(([k, v]) => (
            <Grid key={k} size={6}>
              <Typography variant="caption" color="text.secondary" display="block">{k}</Typography>
              <Typography variant="body2" sx={{ wordBreak: 'break-word' }}>{v}</Typography>
            </Grid>
          ))}
        </Grid>
        {p.notas && (
          <Alert severity="info" icon={false} sx={{ mt: 1.5, whiteSpace: 'pre-wrap' }}>{p.notas}</Alert>
        )}
        {p.datos_extra && Object.keys(p.datos_extra).length > 0 && (
          <Box mt={1.5}>
            <Typography variant="caption" color="text.secondary">Otros datos de la fuente</Typography>
            {Object.entries(p.datos_extra).map(([k, v]) => (
              <Typography key={k} variant="body2"><b>{k}:</b> {String(v)}</Typography>
            ))}
          </Box>
        )}

        {/* Historia */}
        <Divider sx={{ my: 2.5 }} />
        <Typography variant="subtitle2" fontWeight={800} mb={1}>Historia</Typography>
        {historia.isLoading && <Skeleton height={60} />}
        <Stack spacing={1.25}>
          {(historia.data ?? []).map((h: GestionProspecto) => (
            <Box key={h.id} sx={{ pl: 1.5, borderLeft: `3px solid ${h.tipo === 'CAMBIO_ESTADO' ? PALETA.niebla : ACENTO.base}` }}>
              <Typography variant="body2" fontWeight={700}>
                {TIPO[h.tipo] ?? h.tipo}
                {h.resultado ? ` · ${RESULTADO[h.resultado] ?? h.resultado}` : ''}
                {h.tipo === 'CAMBIO_ESTADO' && h.estado_despues
                  ? ` → ${DE_ESTADO[h.estado_despues as EstadoProspeccion]?.nombre ?? h.estado_despues}` : ''}
              </Typography>
              {h.nota && <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{h.nota}</Typography>}
              <Typography variant="caption" color="text.secondary">{corta(h.cuando)}{h.autor ? ` · ${h.autor}` : ''}</Typography>
            </Box>
          ))}
        </Stack>
      </Box>
      {rechazo && <Rechazo prospecto={p} onCerrar={() => setRechazo(false)} onListo={n => { setRechazo(false); listo(n, 'Rechazado') }} />}
    </Drawer>
  )
}

function Rechazo({ prospecto, onCerrar, onListo }: {
  prospecto: ProspectoBase; onCerrar: () => void; onListo: (p: ProspectoBase) => void
}) {
  const [motivo, setMotivo] = useState('')
  const [nota, setNota] = useState('')
  const m = useMutation({
    mutationFn: () => prospeccionApi.estado(prospecto.id, 'RECHAZADO', motivo, nota || undefined),
    onSuccess: onListo,
    onError: e => toast.error(mensajeDeError(e)),
  })
  return (
    <Dialog open onClose={onCerrar} maxWidth="xs" fullWidth>
      <DialogTitle>Rechazar «{prospecto.empresa}»</DialogTitle>
      <DialogContent>
        <Typography variant="body2" color="text.secondary" mb={2}>
          El motivo es obligatorio: es lo que dice, después, qué listados o sectores no sirven.
        </Typography>
        <TextField select fullWidth size="small" label="Motivo" value={motivo} onChange={e => setMotivo(e.target.value)}>
          {MOTIVOS_RECHAZO.map(x => <MenuItem key={x} value={x}>{x}</MenuItem>)}
        </TextField>
        <TextField fullWidth size="small" multiline minRows={2} label="Detalle (opcional)" sx={{ mt: 1.5 }}
          value={nota} onChange={e => setNota(e.target.value)} />
      </DialogContent>
      <DialogActions>
        <Button onClick={onCerrar} sx={{ textTransform: 'none' }}>Cancelar</Button>
        <Button variant="contained" color="error" disabled={!motivo || m.isPending} onClick={() => m.mutate()}
          sx={{ textTransform: 'none' }}>Rechazar</Button>
      </DialogActions>
    </Dialog>
  )
}

/* ─── Crear o editar ─────────────────────────────────────────────────────── */

const CAMPOS: { k: keyof ProspectoEditable; t: string; w: number; req?: boolean }[] = [
  { k: 'empresa', t: 'Empresa', w: 8, req: true }, { k: 'nit', t: 'NIT', w: 4 },
  { k: 'contacto', t: 'Contacto', w: 6 }, { k: 'cargo', t: 'Cargo', w: 6 },
  { k: 'telefono', t: 'Teléfono', w: 6 }, { k: 'correo', t: 'Correo', w: 6 },
  { k: 'ciudad', t: 'Ciudad', w: 4 }, { k: 'departamento', t: 'Departamento', w: 4 }, { k: 'sector', t: 'Sector', w: 4 },
  { k: 'sitio_web', t: 'Sitio web', w: 6 }, { k: 'tamano', t: 'Tamaño (flota, empleados)', w: 6 },
  { k: 'direccion', t: 'Dirección', w: 8 }, { k: 'asignado_a', t: 'Asignado a', w: 4 },
]

function Formulario({ prospecto, onCerrar, onListo }: {
  prospecto: ProspectoBase | null; onCerrar: () => void; onListo: (p: ProspectoBase) => void
}) {
  const [d, setD] = useState<ProspectoEditable>(() => prospecto ? { ...prospecto } : { prioridad: 'MEDIA' })
  const m = useMutation({
    mutationFn: () => {
      const cuerpo: ProspectoEditable = Object.fromEntries(Object.entries(d).filter(([k]) =>
        CAMPOS.some(c => c.k === k) || ['notas', 'prioridad', 'proxima_accion', 'proxima_accion_en', 'referencia_externa'].includes(k)))
      return prospecto ? prospeccionApi.editar(prospecto.id, cuerpo) : prospeccionApi.crear(cuerpo)
    },
    onSuccess: p => { toast.success(prospecto ? 'Datos guardados' : 'Prospecto creado'); onListo(p) },
    onError: e => toast.error(mensajeDeError(e)),
  })
  return (
    <Dialog open onClose={onCerrar} maxWidth="md" fullWidth>
      <DialogTitle>{prospecto ? `Editar «${prospecto.empresa}»` : 'Nuevo prospecto'}</DialogTitle>
      <DialogContent>
        <Grid container spacing={1.5} mt={0.5}>
          {CAMPOS.map(c => (
            <Grid key={c.k} size={{ xs: 12, sm: c.w }}>
              <TextField size="small" fullWidth label={c.t} required={c.req} value={(d[c.k] as string) ?? ''}
                onChange={e => setD({ ...d, [c.k]: e.target.value })} />
            </Grid>
          ))}
          <Grid size={{ xs: 12, sm: 4 }}>
            <TextField select size="small" fullWidth label="Prioridad" value={d.prioridad ?? 'MEDIA'}
              onChange={e => setD({ ...d, prioridad: e.target.value as ProspectoEditable['prioridad'] })}>
              <MenuItem value="ALTA">Alta</MenuItem><MenuItem value="MEDIA">Media</MenuItem><MenuItem value="BAJA">Baja</MenuItem>
            </TextField>
          </Grid>
          <Grid size={12}>
            <TextField size="small" fullWidth multiline minRows={2} label="Notas" value={d.notas ?? ''}
              onChange={e => setD({ ...d, notas: e.target.value })} />
          </Grid>
          {prospecto && (
            <>
              <Grid size={{ xs: 12, sm: 7 }}>
                <TextField size="small" fullWidth label="Próxima acción" value={d.proxima_accion ?? ''}
                  onChange={e => setD({ ...d, proxima_accion: e.target.value })} />
              </Grid>
              <Grid size={{ xs: 12, sm: 5 }}>
                <TextField size="small" fullWidth type="datetime-local" label="Cuándo" InputLabelProps={{ shrink: true }}
                  value={aLocal(d.proxima_accion_en)} onChange={e => setD({ ...d, proxima_accion_en: desdeLocal(e.target.value) })} />
              </Grid>
            </>
          )}
        </Grid>
      </DialogContent>
      <DialogActions>
        <Button onClick={onCerrar} sx={{ textTransform: 'none' }}>Cancelar</Button>
        <Button variant="contained" disabled={!d.empresa?.trim() || m.isPending} onClick={() => m.mutate()}
          sx={{ textTransform: 'none', fontWeight: 700 }}>Guardar</Button>
      </DialogActions>
    </Dialog>
  )
}

/* ─── Cargue de Excel: primero se revisa, después se carga ────────────────── */

function Cargue({ onCerrar, onListo }: { onCerrar: () => void; onListo: () => void }) {
  const entrada = useRef<HTMLInputElement>(null)
  const [archivo, setArchivo] = useState<File | null>(null)
  const [lote, setLote] = useState('')
  const [revision, setRevision] = useState<ResultadoCargue | null>(null)
  const revisar = useMutation({
    mutationFn: () => prospeccionApi.cargarArchivo(archivo!, lote, true),
    onSuccess: setRevision,
    onError: e => toast.error(mensajeDeError(e)),
  })
  const cargar = useMutation({
    mutationFn: () => prospeccionApi.cargarArchivo(archivo!, lote, false),
    onSuccess: r => { toast.success(`${r.creadas} prospecto(s) cargados`); onListo() },
    onError: e => toast.error(mensajeDeError(e)),
  })
  const problemas = useMemo(() => [...(revision?.duplicadas ?? []), ...(revision?.invalidas ?? [])]
    .sort((a, b) => a.fila - b.fila), [revision])

  return (
    <Dialog open onClose={onCerrar} maxWidth="md" fullWidth>
      <DialogTitle>Cargar prospectos desde Excel</DialogTitle>
      <DialogContent>
        <Typography variant="body2" color="text.secondary" mb={1.5}>
          Excel (.xlsx) o CSV con una fila por empresa. Se reconocen columnas como Empresa o Razón social, NIT,
          Contacto, Cargo, Teléfono o Celular, Correo o Email, Ciudad, Sector, Sitio web y Notas; lo demás se guarda
          aparte. No se cargan dos veces: si el NIT, el correo o el teléfono ya existen, la fila se salta.{' '}
          <Button size="small" sx={{ textTransform: 'none', p: 0, minWidth: 0 }}
            onClick={() => prospeccionApi.plantilla().catch(e => toast.error(mensajeDeError(e)))}>
            Descargar plantilla
          </Button>
        </Typography>
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5}>
          <input ref={entrada} type="file" hidden accept=".xlsx,.xlsm,.csv,.txt"
            onChange={e => { setArchivo(e.target.files?.[0] ?? null); setRevision(null) }} />
          <Button variant="outlined" startIcon={<FileUpload />} onClick={() => entrada.current?.click()}
            sx={{ textTransform: 'none', flexShrink: 0 }}>
            {archivo ? archivo.name : 'Escoger archivo'}
          </Button>
          <TextField size="small" fullWidth label="Nombre del lote (opcional)" placeholder="Feria Transporte 2026, directorio Fenalco…"
            value={lote} onChange={e => { setLote(e.target.value); setRevision(null) }} />
        </Stack>

        {revisar.isPending && <LinearProgress sx={{ mt: 2 }} />}
        {revision && (
          <Box mt={2}>
            <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
              <Chip color="success" label={`${revision.creadas} se cargarán`} />
              <Chip color="warning" variant="outlined" label={`${revision.duplicadas.length} repetidas`} />
              <Chip variant="outlined" label={`${revision.invalidas.length} sin datos suficientes`} />
              <Chip variant="outlined" label={`${revision.recibidas} filas leídas`} />
            </Stack>
            {!!revision.columnas_reconocidas?.length && (
              <Typography variant="caption" display="block" mt={1}>
                Columnas reconocidas: {revision.columnas_reconocidas.join(', ')}
                {revision.columnas_ignoradas?.length ? ` · guardadas aparte: ${revision.columnas_ignoradas.join(', ')}` : ''}
              </Typography>
            )}
            {revision.muestra.length > 0 && (
              <Table size="small" sx={{ mt: 1.5 }}>
                <TableHead><TableRow>{['Empresa', 'NIT', 'Contacto', 'Teléfono', 'Correo', 'Ciudad'].map(t =>
                  <TableCell key={t} sx={{ fontWeight: 700, fontSize: 11 }}>{t}</TableCell>)}</TableRow></TableHead>
                <TableBody>
                  {revision.muestra.slice(0, 8).map((f, i) => (
                    <TableRow key={i}>
                      {['empresa', 'nit', 'contacto', 'telefono', 'correo', 'ciudad'].map(k =>
                        <TableCell key={k} sx={{ fontSize: 12 }}>{f[k] ?? '—'}</TableCell>)}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
            {problemas.length > 0 && (
              <Alert severity="warning" sx={{ mt: 1.5, maxHeight: 180, overflow: 'auto' }}>
                {problemas.slice(0, 60).map((x, i) => (
                  <Typography key={i} variant="caption" display="block">
                    Fila {x.fila}{x.empresa ? ` · ${x.empresa}` : ''}: {x.motivo}
                    {'existente' in x && x.existente ? ` («${x.existente}»)` : ''}
                  </Typography>
                ))}
                {problemas.length > 60 && <Typography variant="caption">Y {problemas.length - 60} más.</Typography>}
              </Alert>
            )}
          </Box>
        )}
        <Alert severity="info" icon={false} sx={{ mt: 2, fontSize: 12 }}>
          El cargue automático (por ejemplo, desde una búsqueda con IA) usa la misma validación por la API:
          <code> POST /api/v1/prospeccion/importar</code> con <code>{'{ fuente: "IA", lote, filas: [...] }'}</code>.
        </Alert>
      </DialogContent>
      <DialogActions>
        <Button onClick={onCerrar} sx={{ textTransform: 'none' }}>Cancelar</Button>
        {!revision ? (
          <Button variant="contained" disabled={!archivo || revisar.isPending} onClick={() => revisar.mutate()}
            sx={{ textTransform: 'none', fontWeight: 700 }}>Revisar</Button>
        ) : (
          <Button variant="contained" disabled={!revision.creadas || cargar.isPending} onClick={() => cargar.mutate()}
            sx={{ textTransform: 'none', fontWeight: 700 }}>
            Cargar {revision.creadas} prospecto(s)
          </Button>
        )}
      </DialogActions>
    </Dialog>
  )
}

/* ─── Conexión por API: llaves para el cargue automático ─────────────────── */

// La consola vive en administrador.*; la API pública, en app.*.
const URL_ENTRADA = `${window.location.origin.replace('://administrador.', '://app.')}/api/v1/prospeccion/entrada`

function Conexion({ onCerrar }: { onCerrar: () => void }) {
  const qc = useQueryClient()
  const llaves = useQuery({ queryKey: ['prospeccion', 'llaves'], queryFn: prospeccionApi.llaves })
  const [nombre, setNombre] = useState('')
  const [nueva, setNueva] = useState<string | null>(null)
  const crear = useMutation({
    mutationFn: () => prospeccionApi.crearLlave(nombre.trim()),
    onSuccess: r => { setNueva(r.llave); setNombre(''); qc.invalidateQueries({ queryKey: ['prospeccion', 'llaves'] }) },
    onError: e => toast.error(mensajeDeError(e)),
  })
  const revocar = useMutation({
    mutationFn: (id: number) => prospeccionApi.revocarLlave(id),
    onSuccess: () => {
      toast.success('Llave revocada: deja de funcionar de inmediato')
      qc.invalidateQueries({ queryKey: ['prospeccion', 'llaves'] })
    },
    onError: e => toast.error(mensajeDeError(e)),
  })
  const copiar = (t: string) => navigator.clipboard.writeText(t).then(() => toast.success('Copiado'))
  const ejemplo = [
    `curl -X POST ${URL_ENTRADA} \\`,
    '  -H "Content-Type: application/json" \\',
    `  -H "X-Api-Key: ${nueva ?? 'twp_...'}" \\`,
    `  -d '{"fuente": "IA", "lote": "Transportadoras Antioquia", "simular": false,`,
    '       "filas": [{"empresa": "Transportes Andinos SAS", "nit": "900555111-2",',
    '                  "contacto": "Laura Gómez", "telefono": "3104445566",',
    `                  "correo": "laura@andinos.co", "ciudad": "Medellín"}]}'`,
  ].join('\n')

  return (
    <Dialog open onClose={onCerrar} maxWidth="md" fullWidth>
      <DialogTitle>Conexión por API</DialogTitle>
      <DialogContent>
        <Typography variant="body2" color="text.secondary" mb={2}>
          Para que un programa (por ejemplo, el buscador con IA) cargue prospectos solo, sin el usuario ni la clave de una
          persona. La llave únicamente sirve para <b>cargar</b> prospectos: no lee nada más de la consola. Si se filtra,
          revóquela y cree otra. Los prospectos llegan como «Nuevos», con el nombre de la llave como autor.
        </Typography>

        {nueva ? (
          <Alert severity="warning" sx={{ mb: 2 }}>
            <Typography variant="body2" fontWeight={700} mb={0.5}>Copie la llave ahora: no se vuelve a mostrar.</Typography>
            <Stack direction="row" alignItems="center" spacing={1}>
              <Box component="code" sx={{ fontSize: 13, wordBreak: 'break-all', bgcolor: PALETA.lienzo, px: 1, py: 0.5, borderRadius: 1 }}>
                {nueva}
              </Box>
              <IconButton size="small" onClick={() => copiar(nueva)}><ContentCopy fontSize="small" /></IconButton>
            </Stack>
          </Alert>
        ) : (
          <Stack direction="row" spacing={1.5} mb={2}>
            <TextField size="small" fullWidth label="Nombre de la llave" placeholder="Buscador IA, integración Zapier…"
              value={nombre} onChange={e => setNombre(e.target.value)} />
            <Button variant="contained" startIcon={<Key />} disabled={nombre.trim().length < 3 || crear.isPending}
              onClick={() => crear.mutate()} sx={{ textTransform: 'none', fontWeight: 700, flexShrink: 0 }}>Crear llave</Button>
          </Stack>
        )}

        <Table size="small">
          <TableHead>
            <TableRow>
              {['LLAVE', 'CREADA', 'ÚLTIMO USO', 'ENVÍOS', 'CARGADOS', ''].map(t =>
                <TableCell key={t} sx={{ fontWeight: 700, fontSize: 11, color: PALETA.grafito }}>{t}</TableCell>)}
            </TableRow>
          </TableHead>
          <TableBody>
            {(llaves.data ?? []).map((l: LlaveApi) => (
              <TableRow key={l.id} sx={{ opacity: l.activa ? 1 : 0.55 }}>
                <TableCell>
                  <Typography variant="body2" fontWeight={700}>{l.nombre}</Typography>
                  <Typography variant="caption" color="text.secondary" sx={{ fontFamily: 'monospace' }}>{l.prefijo}…</Typography>
                </TableCell>
                <TableCell><Typography variant="caption">{corta(l.created_at)}{l.creada_por ? ` · ${l.creada_por}` : ''}</Typography></TableCell>
                <TableCell><Typography variant="caption">{l.ultimo_uso ? corta(l.ultimo_uso) : 'Nunca'}</Typography></TableCell>
                <TableCell>{l.usos}</TableCell>
                <TableCell>{l.filas_cargadas}</TableCell>
                <TableCell align="right">
                  {l.activa ? (
                    <Button size="small" color="error" disabled={revocar.isPending} sx={{ textTransform: 'none' }}
                      onClick={() => { if (confirm(`¿Revocar «${l.nombre}»? Deja de funcionar de inmediato.`)) revocar.mutate(l.id) }}>
                      Revocar
                    </Button>
                  ) : <Typography variant="caption" color="text.secondary">Revocada {corta(l.revocada_en)}</Typography>}
                </TableCell>
              </TableRow>
            ))}
            {!llaves.isLoading && !llaves.data?.length && (
              <TableRow><TableCell colSpan={6}><Typography variant="caption" color="text.secondary">Todavía no hay llaves.</Typography></TableCell></TableRow>
            )}
          </TableBody>
        </Table>

        <Typography variant="subtitle2" fontWeight={800} mt={2.5} mb={0.75}>Cómo se usa</Typography>
        <Typography variant="body2" color="text.secondary" mb={1}>
          Un <code>POST</code> a <code>{URL_ENTRADA}</code> con la cabecera <code>X-Api-Key</code>. Hasta 5.000 filas por
          envío; los nombres de columna son flexibles (empresa o razon_social, telefono o celular, correo o email…) y lo que
          no se reconoce se guarda aparte. Con <code>"simular": true</code> responde qué pasaría sin guardar. No se
          duplica: NIT, correo o teléfono repetidos se saltan y se informan.
        </Typography>
        <Box sx={{ position: 'relative' }}>
          <Box component="pre" sx={{ m: 0, p: 1.5, bgcolor: PALETA.tinta, color: '#E5E5E5', borderRadius: 2, fontSize: 12, overflowX: 'auto' }}>
            {ejemplo}
          </Box>
          <IconButton size="small" onClick={() => copiar(ejemplo)} sx={{ position: 'absolute', top: 6, right: 6, color: '#E5E5E5' }}>
            <ContentCopy fontSize="small" />
          </IconButton>
        </Box>
      </DialogContent>
      <DialogActions>
        <Button onClick={onCerrar} sx={{ textTransform: 'none' }}>Cerrar</Button>
      </DialogActions>
    </Dialog>
  )
}
