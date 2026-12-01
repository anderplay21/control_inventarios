/**
 * Automatizaciones y Mensajería Telegram / WhatsApp de la Consola de Administración.
 *
 * Permite:
 *  1. Vincular operadores y grupos de Telegram/WhatsApp (para recibir estatus
 *     y hacer peticiones bidireccionales al Copiloto IA con sus permisos).
 *  2. Enviar reportes inmediatos del estatus de la plataforma.
 *  3. Programar reglas automáticas diarias/semanales/por hora o por eventos.
 *  4. Revisar el historial de envíos y estado de los canales del servidor.
 */
import { useState } from 'react'
import {
  Alert, Box, Button, Card, CardContent, Checkbox, Chip, Dialog, DialogActions,
  DialogContent, DialogTitle, FormControl, FormControlLabel, Grid, IconButton,
  InputLabel, MenuItem, Select, Stack, Switch, Table, TableBody, TableCell,
  TableHead, TableRow, TextField, Tooltip, Typography,
} from '@mui/material'
import {
  Add, CheckCircleOutline, ContentCopy, DeleteOutline, EditOutlined,
  NotificationsActive, PlayArrow, Refresh, Send, SmartToy, Telegram, WhatsApp,
} from '@mui/icons-material'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { ACENTO, PALETA } from '@/config/marca'
import {
  adminMensajeriaApi, mensajeDeError,
  type AutomatizacionAdmin, type CanalMensajeriaAdmin,
} from './api'

const DIAS = [
  { v: 0, l: 'Lun' }, { v: 1, l: 'Mar' }, { v: 2, l: 'Mié' },
  { v: 3, l: 'Jue' }, { v: 4, l: 'Vie' }, { v: 5, l: 'Sáb' }, { v: 6, l: 'Dom' },
]

const TIPOS_AUTO = [
  { v: 'RESUMEN_PLATAFORMA', l: 'Resumen ejecutivo de plataforma' },
  { v: 'ALERTA_FALLOS', l: 'Alerta de fallos UI recientes' },
  { v: 'ALERTA_SOPORTE', l: 'Alerta de tickets críticos / sin responder' },
  { v: 'ALERTA_CARTERA', l: 'Alerta de empresas en mora' },
  { v: 'PROMPT_IA', l: 'Reporte personalizado con IA' },
]

const FRECUENCIAS = [
  { v: 'DIARIA', l: 'Diaria (hora Colombia)' },
  { v: 'SEMANAL', l: 'Semanal (días y hora)' },
  { v: 'CADA_HORA', l: 'Cada hora' },
  { v: 'CADA_4_HORAS', l: 'Cada 4 horas' },
  { v: 'ALERTA_EVENTO', l: 'Vigilancia cada 30 min' },
]

export default function Automatizaciones() {
  const qc = useQueryClient()
  const { data: estado } = useQuery({
    queryKey: ['admin-msg-estado'],
    queryFn: adminMensajeriaApi.estado,
  })
  const { data: canales = [] } = useQuery({
    queryKey: ['admin-msg-canales'],
    queryFn: adminMensajeriaApi.canales,
  })
  const { data: autos = [] } = useQuery({
    queryKey: ['admin-msg-autos'],
    queryFn: adminMensajeriaApi.automatizaciones,
  })
  const { data: logs = [] } = useQuery({
    queryKey: ['admin-msg-logs'],
    queryFn: () => adminMensajeriaApi.logs(40),
  })
  const { data: preview, refetch: refetchPreview, isFetching: cargandoPreview } = useQuery({
    queryKey: ['admin-msg-preview'],
    queryFn: adminMensajeriaApi.preview,
  })

  // Envío inmediato
  const [canalEnvio, setCanalEnvio] = useState<'TELEGRAM' | 'WHATSAPP' | 'AMBOS'>('TELEGRAM')
  const [destsEnvio, setDestsEnvio] = useState<number[]>([])
  const [mensajeExtra, setMensajeExtra] = useState('')
  const [incluirEstatus, setIncluirEstatus] = useState(true)

  // Diálogo de destinatario/canal
  const [dlgCanal, setDlgCanal] = useState(false)
  const [editCanal, setEditCanal] = useState<CanalMensajeriaAdmin | null>(null)
  const [fCanal, setFCanal] = useState({
    alias: '', tipo: 'PERSONA' as 'PERSONA' | 'GRUPO_TELEGRAM',
    usuario_consola: '', telefono: '', telegram_usuario: '',
    permite_peticiones: true, activo: true,
  })

  // Diálogo de automatización
  const [dlgAuto, setDlgAuto] = useState(false)
  const [editAuto, setEditAuto] = useState<AutomatizacionAdmin | null>(null)
  const [fAuto, setFAuto] = useState({
    nombre: '', descripcion: '', tipo: 'RESUMEN_PLATAFORMA',
    canal: 'TELEGRAM', destinatario_ids: [] as number[],
    frecuencia: 'DIARIA', hora_colombia: '08:00',
    dias_semana: [0, 1, 2, 3, 4], prompt_personalizado: '',
    solo_si_hay_novedades: false, activo: true,
  })

  const mutRevisarTg = useMutation({
    mutationFn: adminMensajeriaApi.revisarTelegram,
    onSuccess: r => {
      toast.success(r.vinculados ? `${r.vinculados} nuevo(s) chat(s) vinculado(s)` : 'Sin nuevos vínculos en Telegram')
      qc.invalidateQueries({ queryKey: ['admin-msg-canales'] })
    },
    onError: e => toast.error(mensajeDeError(e)),
  })

  const mutEnviar = useMutation({
    mutationFn: () => adminMensajeriaApi.enviarEstatus({
      canal: canalEnvio, destinatario_ids: destsEnvio, mensaje: mensajeExtra, incluir_estatus: incluirEstatus,
    }),
    onSuccess: r => {
      if (r.enviados > 0) toast.success(`Enviado a ${r.enviados} destinatario(s)`)
      if (r.errores > 0) toast.error(r.detalles.join(' · '))
      setMensajeExtra('')
      qc.invalidateQueries({ queryKey: ['admin-msg-logs'] })
    },
    onError: e => toast.error(mensajeDeError(e)),
  })

  const mutGuardarCanal = useMutation({
    mutationFn: () => (editCanal
      ? adminMensajeriaApi.editarCanal(editCanal.id, fCanal)
      : adminMensajeriaApi.crearCanal(fCanal)),
    onSuccess: () => {
      toast.success(editCanal ? 'Destinatario actualizado' : 'Destinatario creado')
      setDlgCanal(false)
      qc.invalidateQueries({ queryKey: ['admin-msg-canales'] })
    },
    onError: e => toast.error(mensajeDeError(e)),
  })

  const mutBorrarCanal = useMutation({
    mutationFn: adminMensajeriaApi.borrarCanal,
    onSuccess: () => {
      toast.success('Destinatario eliminado')
      qc.invalidateQueries({ queryKey: ['admin-msg-canales'] })
    },
    onError: e => toast.error(mensajeDeError(e)),
  })

  const mutGuardarAuto = useMutation({
    mutationFn: () => (editAuto
      ? adminMensajeriaApi.editarAutomatizacion(editAuto.id, fAuto)
      : adminMensajeriaApi.crearAutomatizacion(fAuto)),
    onSuccess: () => {
      toast.success(editAuto ? 'Automatización actualizada' : 'Automatización creada')
      setDlgAuto(false)
      qc.invalidateQueries({ queryKey: ['admin-msg-autos'] })
    },
    onError: e => toast.error(mensajeDeError(e)),
  })

  const mutBorrarAuto = useMutation({
    mutationFn: adminMensajeriaApi.borrarAutomatizacion,
    onSuccess: () => {
      toast.success('Automatización eliminada')
      qc.invalidateQueries({ queryKey: ['admin-msg-autos'] })
    },
    onError: e => toast.error(mensajeDeError(e)),
  })

  const mutEjecutarAuto = useMutation({
    mutationFn: adminMensajeriaApi.ejecutarAutomatizacion,
    onSuccess: r => {
      if (r.estado === 'ENVIADO') toast.success(`Ejecutada: ${r.enviados} envío(s)`)
      else if (r.estado === 'OMITIDO') toast('Omitida: sin novedades')
      else toast.error(r.detalles?.join(' · ') || 'Error al ejecutar')
      qc.invalidateQueries({ queryKey: ['admin-msg-autos'] })
      qc.invalidateQueries({ queryKey: ['admin-msg-logs'] })
    },
    onError: e => toast.error(mensajeDeError(e)),
  })

  const abrirNuevoCanal = () => {
    setEditCanal(null)
    setFCanal({
      alias: '', tipo: 'PERSONA', usuario_consola: '', telefono: '',
      telegram_usuario: '', permite_peticiones: true, activo: true,
    })
    setDlgCanal(true)
  }

  const abrirEditarCanal = (c: CanalMensajeriaAdmin) => {
    setEditCanal(c)
    setFCanal({
      alias: c.alias, tipo: c.tipo, usuario_consola: c.usuario_consola || '',
      telefono: c.telefono || '', telegram_usuario: c.telegram_usuario || '',
      permite_peticiones: c.permite_peticiones, activo: c.activo,
    })
    setDlgCanal(true)
  }

  const abrirNuevaAuto = () => {
    setEditAuto(null)
    setFAuto({
      nombre: '', descripcion: '', tipo: 'RESUMEN_PLATAFORMA', canal: 'TELEGRAM',
      destinatario_ids: [], frecuencia: 'DIARIA', hora_colombia: '08:00',
      dias_semana: [0, 1, 2, 3, 4], prompt_personalizado: '',
      solo_si_hay_novedades: false, activo: true,
    })
    setDlgAuto(true)
  }

  const abrirEditarAuto = (a: AutomatizacionAdmin) => {
    setEditAuto(a)
    setFAuto({
      nombre: a.nombre, descripcion: a.descripcion || '', tipo: a.tipo, canal: a.canal,
      destinatario_ids: a.destinatario_ids || [], frecuencia: a.frecuencia,
      hora_colombia: a.hora_colombia || '08:00', dias_semana: a.dias_semana || [0, 1, 2, 3, 4],
      prompt_personalizado: a.prompt_personalizado || '',
      solo_si_hay_novedades: a.solo_si_hay_novedades, activo: a.activo,
    })
    setDlgAuto(true)
  }

  const copiar = (txt: string, label: string) => {
    navigator.clipboard.writeText(txt).then(() => toast.success(`${label} copiado`)).catch(() => {})
  }

  const webhookUrl = `${window.location.origin}/api/v1/plataforma/mensajeria/whatsapp/webhook`
  const puedeGestionar = estado?.puede_gestionar ?? false

  return (
    <Stack spacing={3}>
      {/* Estado de integraciones */}
      <Stack direction="row" spacing={1.5} flexWrap="wrap" alignItems="center">
        <Chip
          icon={<Telegram />}
          color={estado?.canales.TELEGRAM ? 'success' : 'default'}
          label={estado?.canales.TELEGRAM
            ? `Telegram activo (${estado.bot_telegram ? '@' + estado.bot_telegram : 'conectado'})`
            : 'Telegram sin configurar (TELEGRAM_BOT_TOKEN)'}
        />
        <Chip
          icon={<WhatsApp />}
          color={estado?.canales.WHATSAPP ? 'success' : 'default'}
          label={estado?.canales.WHATSAPP
            ? 'WhatsApp Cloud API activo'
            : 'WhatsApp sin configurar (WHATSAPP_TOKEN / WHATSAPP_NUMERO_ID)'}
        />
        <Chip
          icon={<SmartToy />}
          color={estado?.ia_admin.activo ? 'primary' : 'warning'}
          label={estado?.ia_admin.activo
            ? `IA Admin: ${estado.ia_admin.proveedor === 'gemini' ? 'Google Gemini' : 'Anthropic'} (${estado.ia_admin.modelo})`
            : 'IA Admin sin clave (GEMINI_API_KEY o TITTANBOT_API_KEY)'}
        />
        <Box sx={{ flex: 1 }} />
        <Tooltip title="Copiar URL del webhook para recibir peticiones bidireccionales por WhatsApp">
          <Button size="small" variant="outlined" startIcon={<ContentCopy />}
            onClick={() => copiar(webhookUrl, 'URL de webhook WhatsApp')}
            sx={{ textTransform: 'none', borderRadius: 2 }}>
            Webhook WhatsApp
          </Button>
        </Tooltip>
      </Stack>

      <Grid container spacing={2.5}>
        {/* Envío inmediato de estatus */}
        <Grid item xs={12} md={6}>
          <Card sx={{ borderRadius: 3, height: '100%' }}>
            <CardContent>
              <Stack direction="row" alignItems="center" justifyContent="space-between" mb={1.5}>
                <Typography fontWeight={800} fontSize={16}>Enviar estatus ahora</Typography>
                <Button size="small" startIcon={<Refresh />} onClick={() => refetchPreview()} disabled={cargandoPreview}
                  sx={{ textTransform: 'none' }}>
                  Actualizar vista previa
                </Button>
              </Stack>

              <Box sx={{
                p: 1.5, mb: 2, borderRadius: 2, bgcolor: '#F8FAFC', border: `1px solid ${PALETA.niebla}`,
                fontFamily: 'monospace', fontSize: 12, whiteSpace: 'pre-wrap', maxHeight: 190, overflowY: 'auto',
              }}>
                {preview?.texto || 'Cargando resumen de la plataforma…'}
              </Box>

              <Stack spacing={1.5}>
                <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5}>
                  <FormControl size="small" sx={{ minWidth: 150 }}>
                    <InputLabel>Canal</InputLabel>
                    <Select label="Canal" value={canalEnvio} onChange={e => setCanalEnvio(e.target.value as any)}>
                      <MenuItem value="TELEGRAM">Telegram</MenuItem>
                      <MenuItem value="WHATSAPP">WhatsApp</MenuItem>
                      <MenuItem value="AMBOS">Telegram + WhatsApp</MenuItem>
                    </Select>
                  </FormControl>
                  <FormControl size="small" fullWidth>
                    <InputLabel>Destinatarios (vacío = todos activos)</InputLabel>
                    <Select
                      multiple
                      label="Destinatarios (vacío = todos activos)"
                      value={destsEnvio}
                      onChange={e => setDestsEnvio(e.target.value as number[])}
                      renderValue={sel => (sel.length === 0 ? 'Todos los activos'
                        : canales.filter(c => sel.includes(c.id)).map(c => c.alias).join(', '))}
                    >
                      {canales.filter(c => c.activo).map(c => (
                        <MenuItem key={c.id} value={c.id}>
                          <Checkbox checked={destsEnvio.includes(c.id)} size="small" />
                          {c.alias} ({c.tipo === 'GRUPO_TELEGRAM' ? 'Grupo TG' : 'Persona'})
                        </MenuItem>
                      ))}
                    </Select>
                  </FormControl>
                </Stack>

                <TextField
                  size="small" multiline minRows={2}
                  label="Nota o mensaje adicional (opcional)"
                  value={mensajeExtra}
                  onChange={e => setMensajeExtra(e.target.value)}
                />

                <Stack direction="row" alignItems="center" justifyContent="space-between">
                  <FormControlLabel
                    control={<Switch checked={incluirEstatus} onChange={(_, v) => setIncluirEstatus(v)} size="small" />}
                    label={<Typography variant="body2">Incluir estatus de la plataforma</Typography>}
                  />
                  <Button
                    variant="contained" startIcon={<Send />}
                    disabled={mutEnviar.isPending || canales.length === 0}
                    onClick={() => mutEnviar.mutate()}
                    sx={{ textTransform: 'none', fontWeight: 700, borderRadius: 2, bgcolor: ACENTO.base }}
                  >
                    Enviar ahora
                  </Button>
                </Stack>
              </Stack>
            </CardContent>
          </Card>
        </Grid>

        {/* Destinatarios y chats bidireccionales */}
        <Grid item xs={12} md={6}>
          <Card sx={{ borderRadius: 3, height: '100%' }}>
            <CardContent>
              <Stack direction="row" alignItems="center" justifyContent="space-between" mb={1.5}>
                <Box>
                  <Typography fontWeight={800} fontSize={16}>Destinatarios y Operadores</Typography>
                  <Typography variant="caption" color="text.secondary">
                    Vincule un usuario de consola para permitir consultas y peticiones al bot desde Telegram o WhatsApp.
                  </Typography>
                </Box>
                <Stack direction="row" spacing={1}>
                  <Button size="small" variant="outlined" startIcon={<Refresh />}
                    disabled={mutRevisarTg.isPending} onClick={() => mutRevisarTg.mutate()}
                    sx={{ textTransform: 'none' }}>
                    Verificar TG
                  </Button>
                  {puedeGestionar && (
                    <Button size="small" variant="contained" startIcon={<Add />} onClick={abrirNuevoCanal}
                      sx={{ textTransform: 'none', bgcolor: ACENTO.base }}>
                      Agregar
                    </Button>
                  )}
                </Stack>
              </Stack>

              {canales.length === 0 ? (
                <Alert severity="info" sx={{ borderRadius: 2 }}>
                  Agregue personas o grupos de Telegram/WhatsApp para automatizar alertas y habilitar peticiones remotas.
                </Alert>
              ) : (
                <Stack spacing={1.25} sx={{ maxHeight: 310, overflowY: 'auto' }}>
                  {canales.map(c => (
                    <Box key={c.id} sx={{
                      p: 1.25, borderRadius: 2, border: `1px solid ${PALETA.niebla}`,
                      bgcolor: c.activo ? '#fff' : '#F8FAFC', opacity: c.activo ? 1 : 0.7,
                    }}>
                      <Stack direction="row" alignItems="center" spacing={1}>
                        <Box sx={{ flex: 1, minWidth: 0 }}>
                          <Stack direction="row" spacing={0.75} alignItems="center" flexWrap="wrap">
                            <Typography fontWeight={700} fontSize={13.5}>{c.alias}</Typography>
                            <Chip size="small" label={c.tipo === 'GRUPO_TELEGRAM' ? 'Grupo TG' : 'Persona'} sx={{ height: 20, fontSize: 10.5 }} />
                            {c.telegram_vinculado && (
                              <Chip size="small" color="success" icon={<CheckCircleOutline />} label="TG vinculado" sx={{ height: 20, fontSize: 10.5 }} />
                            )}
                            {c.usuario_consola && c.permite_peticiones && (
                              <Chip size="small" color="primary" variant="outlined" label={`Bot: ${c.usuario_consola}`} sx={{ height: 20, fontSize: 10.5 }} />
                            )}
                          </Stack>
                          <Typography variant="caption" color="text.secondary">
                            {[c.telefono && `WA: ${c.telefono}`, c.telegram_titulo && `Grupo: ${c.telegram_titulo}`].filter(Boolean).join(' · ') || 'Pendiente de vincular'}
                          </Typography>
                        </Box>
                        {c.enlace_telegram && (
                          <Tooltip title="Copiar enlace de vinculación de Telegram">
                            <IconButton size="small" onClick={() => copiar(c.enlace_telegram!, 'Enlace Telegram')}>
                              <Telegram fontSize="small" color="primary" />
                            </IconButton>
                          </Tooltip>
                        )}
                        {puedeGestionar && (
                          <>
                            <IconButton size="small" onClick={() => abrirEditarCanal(c)}>
                              <EditOutlined fontSize="small" />
                            </IconButton>
                            <IconButton size="small" color="error" onClick={() => mutBorrarCanal.mutate(c.id)}>
                              <DeleteOutline fontSize="small" />
                            </IconButton>
                          </>
                        )}
                      </Stack>
                    </Box>
                  ))}
                </Stack>
              )}
            </CardContent>
          </Card>
        </Grid>
      </Grid>

      {/* Reglas programadas */}
      <Card sx={{ borderRadius: 3 }}>
        <CardContent>
          <Stack direction="row" alignItems="center" justifyContent="space-between" mb={2}>
            <Stack direction="row" spacing={1} alignItems="center">
              <NotificationsActive color="primary" />
              <Box>
                <Typography fontWeight={800} fontSize={16}>Automatizaciones Programadas</Typography>
                <Typography variant="caption" color="text.secondary">
                  También puede crear o pausar estas reglas hablando con el Copiloto IA.
                </Typography>
              </Box>
            </Stack>
            {puedeGestionar && (
              <Button variant="contained" size="small" startIcon={<Add />} onClick={abrirNuevaAuto}
                sx={{ textTransform: 'none', fontWeight: 700, borderRadius: 2, bgcolor: ACENTO.base }}>
                Nueva automatización
              </Button>
            )}
          </Stack>

          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Regla</TableCell>
                <TableCell>Tipo</TableCell>
                <TableCell>Canal</TableCell>
                <TableCell>Programación</TableCell>
                <TableCell>Última ejecución</TableCell>
                <TableCell>Estado</TableCell>
                <TableCell align="right">Acciones</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {autos.length === 0 ? (
                <TableRow>
                  <TableCell colSpan={7} align="center" sx={{ py: 3, color: 'text.secondary' }}>
                    Sin automatizaciones creadas todavía.
                  </TableCell>
                </TableRow>
              ) : autos.map(a => (
                <TableRow key={a.id} hover>
                  <TableCell>
                    <Typography fontWeight={700} fontSize={13.5}>{a.nombre}</Typography>
                    {a.descripcion && <Typography variant="caption" color="text.secondary">{a.descripcion}</Typography>}
                  </TableCell>
                  <TableCell><Chip size="small" label={a.tipo} sx={{ fontSize: 11 }} /></TableCell>
                  <TableCell>{a.canal}</TableCell>
                  <TableCell>
                    <Typography fontSize={12.5}>{a.frecuencia} · {a.hora_colombia}</Typography>
                    {a.solo_si_hay_novedades && <Typography variant="caption" color="text.secondary">Solo si hay novedades</Typography>}
                  </TableCell>
                  <TableCell>
                    {a.ultima_ejecucion ? (
                      <Stack spacing={0.25}>
                        <Typography fontSize={12}>{new Date(a.ultima_ejecucion).toLocaleString('es-CO')}</Typography>
                        <Chip
                          size="small"
                          label={a.ultimo_estado || 'OK'}
                          color={a.ultimo_estado === 'ENVIADO' ? 'success' : a.ultimo_estado === 'ERROR' ? 'error' : 'default'}
                          sx={{ height: 18, fontSize: 10, width: 'fit-content' }}
                        />
                      </Stack>
                    ) : 'Nunca'}
                  </TableCell>
                  <TableCell>
                    <Chip size="small" label={a.activo ? 'Activa' : 'Pausada'} color={a.activo ? 'success' : 'default'} />
                  </TableCell>
                  <TableCell align="right">
                    {puedeGestionar && (
                      <Stack direction="row" spacing={0.5} justifyContent="flex-end">
                        <Tooltip title="Ejecutar ahora">
                          <IconButton size="small" color="primary" disabled={mutEjecutarAuto.isPending}
                            onClick={() => mutEjecutarAuto.mutate(a.id)}>
                            <PlayArrow fontSize="small" />
                          </IconButton>
                        </Tooltip>
                        <IconButton size="small" onClick={() => abrirEditarAuto(a)}>
                          <EditOutlined fontSize="small" />
                        </IconButton>
                        <IconButton size="small" color="error" onClick={() => mutBorrarAuto.mutate(a.id)}>
                          <DeleteOutline fontSize="small" />
                        </IconButton>
                      </Stack>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      {/* Historial de envíos */}
      <Card sx={{ borderRadius: 3 }}>
        <CardContent>
          <Typography fontWeight={800} fontSize={15} mb={1.5}>Últimos envíos registrados</Typography>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Fecha</TableCell>
                <TableCell>Canal</TableCell>
                <TableCell>Destinatario</TableCell>
                <TableCell>Tipo</TableCell>
                <TableCell>Estado</TableCell>
                <TableCell>Detalle</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {logs.length === 0 ? (
                <TableRow>
                  <TableCell colSpan={6} align="center" sx={{ py: 2, color: 'text.secondary' }}>
                    Sin envíos recientes.
                  </TableCell>
                </TableRow>
              ) : logs.map(l => (
                <TableRow key={l.id}>
                  <TableCell sx={{ fontSize: 12 }}>{new Date(l.fecha).toLocaleString('es-CO')}</TableCell>
                  <TableCell sx={{ fontSize: 12 }}>{l.canal}</TableCell>
                  <TableCell sx={{ fontSize: 12.5, fontWeight: 600 }}>{l.destinatario_alias}</TableCell>
                  <TableCell sx={{ fontSize: 12 }}>{l.tipo}</TableCell>
                  <TableCell>
                    <Chip size="small" label={l.estado}
                      color={l.estado === 'ENVIADO' ? 'success' : l.estado === 'ERROR' ? 'error' : 'default'}
                      sx={{ height: 20, fontSize: 10.5 }} />
                  </TableCell>
                  <TableCell sx={{ fontSize: 12, color: l.error ? 'error.main' : 'text.secondary', maxWidth: 320, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {l.error || l.resumen || '—'}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      {/* Modal Canal/Destinatario */}
      <Dialog open={dlgCanal} onClose={() => setDlgCanal(false)} maxWidth="sm" fullWidth>
        <DialogTitle>{editCanal ? 'Editar destinatario' : 'Nuevo destinatario / grupo'}</DialogTitle>
        <DialogContent>
          <Stack spacing={2} mt={1}>
            <TextField label="Alias o nombre" value={fCanal.alias} onChange={e => setFCanal({ ...fCanal, alias: e.target.value })} fullWidth required />
            <FormControl fullWidth size="small">
              <InputLabel>Tipo</InputLabel>
              <Select label="Tipo" value={fCanal.tipo} onChange={e => setFCanal({ ...fCanal, tipo: e.target.value as any })}>
                <MenuItem value="PERSONA">Persona (Telegram y/o WhatsApp)</MenuItem>
                <MenuItem value="GRUPO_TELEGRAM">Grupo de Telegram</MenuItem>
              </Select>
            </FormControl>
            {fCanal.tipo === 'PERSONA' && (
              <>
                <TextField
                  label="Usuario de la consola (para peticiones al bot)"
                  helperText="Username exacto del equipo de la consola. Heredará sus mismos permisos en Telegram y WhatsApp."
                  value={fCanal.usuario_consola}
                  onChange={e => setFCanal({ ...fCanal, usuario_consola: e.target.value })}
                  fullWidth
                />
                <TextField
                  label="Teléfono WhatsApp (ej. 3001234567 o 573001234567)"
                  value={fCanal.telefono}
                  onChange={e => setFCanal({ ...fCanal, telefono: e.target.value })}
                  fullWidth
                />
                <TextField
                  label="Usuario Telegram (opcional, ej. @usuario)"
                  value={fCanal.telegram_usuario}
                  onChange={e => setFCanal({ ...fCanal, telegram_usuario: e.target.value })}
                  fullWidth
                />
                <FormControlLabel
                  control={<Switch checked={fCanal.permite_peticiones} onChange={(_, v) => setFCanal({ ...fCanal, permite_peticiones: v })} />}
                  label="Permitir chat y peticiones bidireccionales con el Bot IA"
                />
              </>
            )}
            <FormControlLabel
              control={<Switch checked={fCanal.activo} onChange={(_, v) => setFCanal({ ...fCanal, activo: v })} />}
              label="Activo"
            />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDlgCanal(false)}>Cancelar</Button>
          <Button variant="contained" onClick={() => mutGuardarCanal.mutate()} disabled={!fCanal.alias.trim() || mutGuardarCanal.isPending}>
            Guardar
          </Button>
        </DialogActions>
      </Dialog>

      {/* Modal Automatización */}
      <Dialog open={dlgAuto} onClose={() => setDlgAuto(false)} maxWidth="sm" fullWidth>
        <DialogTitle>{editAuto ? 'Editar automatización' : 'Nueva automatización'}</DialogTitle>
        <DialogContent>
          <Stack spacing={2} mt={1}>
            <TextField label="Nombre" value={fAuto.nombre} onChange={e => setFAuto({ ...fAuto, nombre: e.target.value })} fullWidth required />
            <TextField label="Descripción (opcional)" value={fAuto.descripcion} onChange={e => setFAuto({ ...fAuto, descripcion: e.target.value })} fullWidth />
            <Stack direction="row" spacing={1.5}>
              <FormControl fullWidth size="small">
                <InputLabel>Tipo de reporte</InputLabel>
                <Select label="Tipo de reporte" value={fAuto.tipo} onChange={e => setFAuto({ ...fAuto, tipo: e.target.value })}>
                  {TIPOS_AUTO.map(t => <MenuItem key={t.v} value={t.v}>{t.l}</MenuItem>)}
                </Select>
              </FormControl>
              <FormControl fullWidth size="small">
                <InputLabel>Canal</InputLabel>
                <Select label="Canal" value={fAuto.canal} onChange={e => setFAuto({ ...fAuto, canal: e.target.value })}>
                  <MenuItem value="TELEGRAM">Telegram</MenuItem>
                  <MenuItem value="WHATSAPP">WhatsApp</MenuItem>
                  <MenuItem value="AMBOS">Ambos</MenuItem>
                </Select>
              </FormControl>
            </Stack>

            <FormControl fullWidth size="small">
              <InputLabel>Destinatarios (vacío = todos activos)</InputLabel>
              <Select
                multiple
                label="Destinatarios (vacío = todos activos)"
                value={fAuto.destinatario_ids}
                onChange={e => setFAuto({ ...fAuto, destinatario_ids: e.target.value as number[] })}
                renderValue={sel => (sel.length === 0 ? 'Todos los activos'
                  : canales.filter(c => sel.includes(c.id)).map(c => c.alias).join(', '))}
              >
                {canales.map(c => (
                  <MenuItem key={c.id} value={c.id}>
                    <Checkbox checked={fAuto.destinatario_ids.includes(c.id)} size="small" />
                    {c.alias}
                  </MenuItem>
                ))}
              </Select>
            </FormControl>

            <Stack direction="row" spacing={1.5}>
              <FormControl fullWidth size="small">
                <InputLabel>Frecuencia</InputLabel>
                <Select label="Frecuencia" value={fAuto.frecuencia} onChange={e => setFAuto({ ...fAuto, frecuencia: e.target.value })}>
                  {FRECUENCIAS.map(f => <MenuItem key={f.v} value={f.v}>{f.l}</MenuItem>)}
                </Select>
              </FormControl>
              {(fAuto.frecuencia === 'DIARIA' || fAuto.frecuencia === 'SEMANAL') && (
                <TextField
                  size="small" type="time" label="Hora Colombia"
                  value={fAuto.hora_colombia}
                  onChange={e => setFAuto({ ...fAuto, hora_colombia: e.target.value })}
                  InputLabelProps={{ shrink: true }}
                  sx={{ minWidth: 140 }}
                />
              )}
            </Stack>

            {(fAuto.frecuencia === 'DIARIA' || fAuto.frecuencia === 'SEMANAL') && (
              <Stack direction="row" spacing={0.5} flexWrap="wrap">
                {DIAS.map(d => {
                  const sel = fAuto.dias_semana.includes(d.v)
                  return (
                    <Chip
                      key={d.v}
                      label={d.l}
                      size="small"
                      color={sel ? 'primary' : 'default'}
                      variant={sel ? 'filled' : 'outlined'}
                      onClick={() => setFAuto({
                        ...fAuto,
                        dias_semana: sel ? fAuto.dias_semana.filter(x => x !== d.v) : [...fAuto.dias_semana, d.v].sort(),
                      })}
                    />
                  )
                })}
              </Stack>
            )}

            <TextField
              label={fAuto.tipo === 'PROMPT_IA' ? 'Prompt para la IA' : 'Nota adicional (opcional)'}
              multiline minRows={2}
              value={fAuto.prompt_personalizado}
              onChange={e => setFAuto({ ...fAuto, prompt_personalizado: e.target.value })}
              fullWidth
            />

            <FormControlLabel
              control={<Switch checked={fAuto.solo_si_hay_novedades} onChange={(_, v) => setFAuto({ ...fAuto, solo_si_hay_novedades: v })} />}
              label="Enviar solo si hay novedades o alertas críticas"
            />
            <FormControlLabel
              control={<Switch checked={fAuto.activo} onChange={(_, v) => setFAuto({ ...fAuto, activo: v })} />}
              label="Activa"
            />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDlgAuto(false)}>Cancelar</Button>
          <Button variant="contained" onClick={() => mutGuardarAuto.mutate()} disabled={!fAuto.nombre.trim() || mutGuardarAuto.isPending}>
            Guardar
          </Button>
        </DialogActions>
      </Dialog>
    </Stack>
  )
}
