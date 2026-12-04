/**
 * Pestaña «Reglas de alertas» dentro de TMS → Configuración (`TMSConfig.tsx`).
 *
 * Permite:
 *  - Crear, editar, activar y desactivar reglas por tipo (umbral, horario, SLA, silencio, canales).
 *  - Simular 7 días antes de activar («¿Cuántas alertas habría generado?» + ejemplos).
 *  - Administrar causas de cierre.
 *  - Ver y editar los parámetros de geocercas (`geocerca_*`).
 */
import { useState } from 'react'
import {
  Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent,
  DialogTitle, Divider, FormControlLabel, IconButton, MenuItem, Paper, Stack, Switch,
  Table, TableBody, TableCell, TableHead, TableRow, TextField, Tooltip, Typography, alpha,
} from '@mui/material'
import { Add, Edit, PlayArrow, Save, Science } from '@mui/icons-material'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { ReglaAlertaTMS, SimulacionReglaTMS, tmsApi } from '@/api/tms'
import { COLOR_MODULO, ESTADO, VAR } from '@/config/marca'

const TMS_COLOR = COLOR_MODULO

const TIPOS_REGLA = [
  ['RETRASO_VIAJE', 'Retraso de viaje'],
  ['SIN_GPS', 'Sin señal GPS (unificado)'],
  ['VELOCIDAD_EXCESIVA', 'Velocidad excesiva'],
  ['VENCIMIENTO_DOCUMENTO', 'Vencimiento de documento'],
  ['VEHICULO_FUERA_SERVICIO', 'Vehículo fuera de servicio / OT GA'],
  ['CONDUCTOR_SIN_DESCANSO', 'Conductor sin descanso'],
  ['DETENCION_PROLONGADA', 'Detención prolongada'],
  ['SIN_POD', 'Entregado sin POD'],
  ['DOCUMENTOS_INCOMPLETOS', 'Documentos incompletos'],
]

export function ReglasAlertasTab() {
  const qc = useQueryClient()
  const { data: reglas = [], isLoading } = useQuery({
    queryKey: ['tms-alertas-reglas'],
    queryFn: () => tmsApi.reglasAlertas(),
  })
  const { data: causas = [] } = useQuery({
    queryKey: ['tms-alertas-causas'],
    queryFn: () => tmsApi.causasCierreAlertas(),
  })
  const { data: paramsGeo = [] } = useQuery({
    queryKey: ['tms-alertas-params-geo'],
    queryFn: () => tmsApi.parametrosGeocerca(),
  })

  const [editando, setEditando] = useState<Partial<ReglaAlertaTMS> | null>(null)
  const [simulacion, setSimulacion] = useState<{ regla: ReglaAlertaTMS; res: SimulacionReglaTMS } | null>(null)
  const [nuevaCausa, setNuevaCausa] = useState({ codigo: '', nombre: '' })
  const [geoEdits, setGeoEdits] = useState<Record<string, string>>({})

  const mutToggle = useMutation({
    mutationFn: ({ id, activa }: { id: number; activa: boolean }) => tmsApi.editarReglaAlerta(id, { activa }),
    onSuccess: () => {
      toast.success('Estado de regla actualizado')
      qc.invalidateQueries({ queryKey: ['tms-alertas-reglas'] })
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || 'No se pudo actualizar'),
  })

  const mutGuardarRegla = useMutation({
    mutationFn: (r: Partial<ReglaAlertaTMS>) =>
      r.id ? tmsApi.editarReglaAlerta(r.id, r) : tmsApi.crearReglaAlerta(r),
    onSuccess: () => {
      toast.success('Regla guardada')
      setEditando(null)
      qc.invalidateQueries({ queryKey: ['tms-alertas-reglas'] })
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || 'No se pudo guardar la regla'),
  })

  const mutSimular = useMutation({
    mutationFn: (r: ReglaAlertaTMS) => tmsApi.simularReglaAlerta(r.id, 7).then(res => ({ regla: r, res })),
    onSuccess: (data) => setSimulacion(data),
    onError: (e: any) => toast.error(e?.response?.data?.detail || 'No se pudo simular'),
  })

  const mutEvaluar = useMutation({
    mutationFn: () => tmsApi.evaluarReglasAhora(),
    onSuccess: (res: any) => {
      toast.success(`Evaluación ejecutada: ${res.reglas_evaluadas ?? 0} regla(s) activas, ${res.escaladas ?? 0} escalada(s)`)
      qc.invalidateQueries({ queryKey: ['tms-alertas-bandeja'] })
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || 'No se pudo ejecutar el evaluador'),
  })

  const mutCrearCausa = useMutation({
    mutationFn: () => tmsApi.crearCausaCierre({ codigo: nuevaCausa.codigo, nombre: nuevaCausa.nombre }),
    onSuccess: () => {
      toast.success('Causa de cierre agregada')
      setNuevaCausa({ codigo: '', nombre: '' })
      qc.invalidateQueries({ queryKey: ['tms-alertas-causas'] })
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || 'No se pudo crear la causa'),
  })

  const mutGuardarGeo = useMutation({
    mutationFn: () => {
      const payload: Record<string, number> = {}
      paramsGeo.forEach(p => {
        payload[p.clave] = Number(geoEdits[p.clave] ?? p.valor)
      })
      return tmsApi.guardarParametrosGeocerca(payload)
    },
    onSuccess: () => {
      toast.success('Parámetros de geocercas guardados')
      setGeoEdits({})
      qc.invalidateQueries({ queryKey: ['tms-alertas-params-geo'] })
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || 'No se pudieron guardar los parámetros'),
  })

  const abrirNueva = () => setEditando({
    tipo: 'RETRASO_VIAJE',
    nombre: '',
    activa: false,
    severidad: 'ALTA',
    umbral: { tolerancia_min: 30 },
    horario: {},
    silencio_min: 60,
    sla_reconocer_min: 20,
    sla_cerrar_min: 120,
    canales: { app: true, correo: false, telegram: false, whatsapp: false },
  })

  return (
    <Box sx={{ p: 3 }}>
      <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" alignItems={{ sm: 'center' }} spacing={1.5} mb={2}>
        <Box>
          <Typography variant="subtitle1" fontWeight={700}>Reglas automáticas de alertas</Typography>
          <Typography variant="caption" color="text.secondary">
            Simula cada regla con datos de los últimos 7 días antes de activarla en producción.
          </Typography>
        </Box>
        <Stack direction="row" spacing={1}>
          <Button size="small" variant="outlined" startIcon={<PlayArrow />} disabled={mutEvaluar.isPending} onClick={() => mutEvaluar.mutate()}>
            Evaluar ahora
          </Button>
          <Button size="small" variant="contained" startIcon={<Add />} onClick={abrirNueva} sx={{ bgcolor: TMS_COLOR }}>
            Nueva regla
          </Button>
        </Stack>
      </Stack>

      <Paper variant="outlined" sx={{ borderRadius: 2, mb: 3 }}>
        <Table size="small">
          <TableHead>
            <TableRow sx={{ bgcolor: alpha(TMS_COLOR, 0.06) }}>
              <TableCell sx={{ fontWeight: 700 }}>Activa</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>Regla / Tipo</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>Severidad</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>Umbral</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>SLA (rec / cierre)</TableCell>
              <TableCell sx={{ fontWeight: 700 }} align="right">Acciones</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {isLoading ? (
              <TableRow><TableCell colSpan={6} align="center" sx={{ py: 3 }}><CircularProgress size={22} /></TableCell></TableRow>
            ) : reglas.map(r => (
              <TableRow key={r.id}>
                <TableCell>
                  <Switch
                    size="small"
                    checked={r.activa}
                    onChange={(_, c) => mutToggle.mutate({ id: r.id, activa: c })}
                  />
                </TableCell>
                <TableCell>
                  <Typography variant="body2" fontWeight={700}>{r.nombre}</Typography>
                  <Typography variant="caption" color="text.secondary">{r.tipo}</Typography>
                  {r.nota_disponibilidad && (
                    <Typography variant="caption" sx={{ color: ESTADO.alerta, display: 'block' }}>
                      {r.nota_disponibilidad}
                    </Typography>
                  )}
                </TableCell>
                <TableCell>
                  <Chip size="small" label={r.severidad} variant="outlined" />
                </TableCell>
                <TableCell>
                  <Typography variant="caption" sx={{ fontFamily: 'monospace' }}>
                    {JSON.stringify(r.umbral)}
                  </Typography>
                </TableCell>
                <TableCell>
                  <Typography variant="caption">{r.sla_reconocer_min}m / {r.sla_cerrar_min}m</Typography>
                </TableCell>
                <TableCell align="right">
                  <Tooltip title="Simular últimos 7 días">
                    <IconButton size="small" onClick={() => mutSimular.mutate(r)} disabled={mutSimular.isPending}>
                      <Science fontSize="small" />
                    </IconButton>
                  </Tooltip>
                  <Tooltip title="Editar regla">
                    <IconButton size="small" onClick={() => setEditando({ ...r })}>
                      <Edit fontSize="small" />
                    </IconButton>
                  </Tooltip>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Paper>

      <Divider sx={{ my: 3 }} />

      {/* Parámetros de geocercas unificados */}
      <Typography variant="subtitle1" fontWeight={700} mb={1}>Parámetros de geocercas en corredor</Typography>
      <Paper variant="outlined" sx={{ p: 2, borderRadius: 2, mb: 3 }}>
        <Stack direction="row" spacing={2} flexWrap="wrap" useFlexGap mb={2}>
          {paramsGeo.map(p => (
            <TextField
              key={p.clave}
              size="small"
              type="number"
              label={p.etiqueta}
              value={geoEdits[p.clave] ?? String(p.valor)}
              onChange={e => setGeoEdits(prev => ({ ...prev, [p.clave]: e.target.value }))}
              helperText={`Rango ${p.min}–${p.max} ${p.unidad}`}
              sx={{ width: 250 }}
            />
          ))}
        </Stack>
        <Button size="small" variant="contained" startIcon={<Save />} onClick={() => mutGuardarGeo.mutate()} disabled={mutGuardarGeo.isPending} sx={{ bgcolor: TMS_COLOR }}>
          Guardar parámetros de geocercas
        </Button>
      </Paper>

      {/* Causas de cierre */}
      <Typography variant="subtitle1" fontWeight={700} mb={1}>Catálogo de causas de cierre ({causas.length})</Typography>
      <Paper variant="outlined" sx={{ p: 2, borderRadius: 2 }}>
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1} mb={2}>
          <TextField size="small" label="Código" value={nuevaCausa.codigo} onChange={e => setNuevaCausa(p => ({ ...p, codigo: e.target.value }))} />
          <TextField size="small" label="Nombre de la causa" sx={{ flex: 1 }} value={nuevaCausa.nombre} onChange={e => setNuevaCausa(p => ({ ...p, nombre: e.target.value }))} />
          <Button size="small" variant="outlined" disabled={!nuevaCausa.codigo.trim() || !nuevaCausa.nombre.trim()} onClick={() => mutCrearCausa.mutate()}>
            Agregar causa
          </Button>
        </Stack>
        <Stack direction="row" spacing={0.75} flexWrap="wrap" useFlexGap>
          {causas.map(c => (
            <Chip key={c.id} size="small" variant="outlined" label={`${c.nombre}${c.tipo_alerta ? ` (${c.tipo_alerta})` : ''}`} />
          ))}
        </Stack>
      </Paper>

      {/* Modal edición/creación de regla */}
      <Dialog open={!!editando} onClose={() => setEditando(null)} maxWidth="sm" fullWidth>
        <DialogTitle>{editando?.id ? 'Editar regla de alerta' : 'Nueva regla de alerta'}</DialogTitle>
        <DialogContent>
          {editando && (
            <Stack spacing={1.5} sx={{ pt: 1 }}>
              <TextField
                select size="small" label="Tipo" fullWidth disabled={Boolean(editando.id)}
                value={editando.tipo ?? 'RETRASO_VIAJE'}
                onChange={e => setEditando(p => p && { ...p, tipo: e.target.value })}
              >
                {TIPOS_REGLA.map(([v, l]) => <MenuItem key={v} value={v}>{l}</MenuItem>)}
              </TextField>
              <TextField
                size="small" label="Nombre de la regla" fullWidth
                value={editando.nombre ?? ''}
                onChange={e => setEditando(p => p && { ...p, nombre: e.target.value })}
              />
              <Stack direction="row" spacing={1.5}>
                <TextField
                  select size="small" label="Severidad" fullWidth
                  value={editando.severidad ?? 'MEDIA'}
                  onChange={e => setEditando(p => p && { ...p, severidad: e.target.value as ReglaAlertaTMS['severidad'] })}
                >
                  {['CRITICA', 'ALTA', 'MEDIA', 'BAJA', 'INFO'].map(s => <MenuItem key={s} value={s}>{s}</MenuItem>)}
                </TextField>
                <TextField
                  size="small" type="number" label="Silencio (min)" fullWidth
                  value={editando.silencio_min ?? 30}
                  onChange={e => setEditando(p => p && { ...p, silencio_min: Number(e.target.value) })}
                />
              </Stack>
              <Stack direction="row" spacing={1.5}>
                <TextField
                  size="small" type="number" label="SLA reconocer (min)" fullWidth
                  value={editando.sla_reconocer_min ?? 20}
                  onChange={e => setEditando(p => p && { ...p, sla_reconocer_min: Number(e.target.value) })}
                />
                <TextField
                  size="small" type="number" label="SLA cerrar (min)" fullWidth
                  value={editando.sla_cerrar_min ?? 120}
                  onChange={e => setEditando(p => p && { ...p, sla_cerrar_min: Number(e.target.value) })}
                />
              </Stack>
              <TextField
                size="small" label="Umbral (JSON)" fullWidth
                value={typeof editando.umbral === 'string' ? editando.umbral : JSON.stringify(editando.umbral ?? {})}
                onChange={e => {
                  try { setEditando(p => p && { ...p, umbral: JSON.parse(e.target.value) }) } catch { /* permite teclear */ }
                }}
                helperText="Ej: {&quot;tolerancia_min&quot;: 30} o {&quot;minutos_sin_senal&quot;: 30}"
              />
              <Stack direction="row" spacing={1.5} flexWrap="wrap">
                {(['app', 'correo', 'telegram', 'whatsapp'] as const).map(ch => (
                  <FormControlLabel
                    key={ch}
                    control={
                      <Switch
                        size="small"
                        checked={Boolean((editando.canales as Record<string, boolean> | undefined)?.[ch])}
                        onChange={(_, c) => setEditando(p => p && { ...p, canales: { ...(p.canales ?? {}), [ch]: c } })}
                      />
                    }
                    label={<Typography variant="caption" sx={{ textTransform: 'capitalize' }}>{ch}</Typography>}
                  />
                ))}
              </Stack>
            </Stack>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setEditando(null)}>Cancelar</Button>
          <Button
            variant="contained"
            disabled={!editando?.nombre?.trim() || mutGuardarRegla.isPending}
            onClick={() => editando && mutGuardarRegla.mutate(editando)}
            sx={{ bgcolor: TMS_COLOR }}
          >
            Guardar
          </Button>
        </DialogActions>
      </Dialog>

      {/* Modal resultado de simulación 7 días */}
      <Dialog open={!!simulacion} onClose={() => setSimulacion(null)} maxWidth="sm" fullWidth>
        <DialogTitle>Simulación (últimos {simulacion?.res.dias ?? 7} días) — {simulacion?.regla.nombre}</DialogTitle>
        <DialogContent dividers>
          {simulacion && (
            <Stack spacing={1.5}>
              <Alert severity={simulacion.res.total > 20 ? 'warning' : 'info'}>
                Esta regla habría generado <b>{simulacion.res.total}</b> alerta(s) en los últimos {simulacion.res.dias} días.
              </Alert>
              {simulacion.res.ejemplos.length === 0 ? (
                <Typography variant="body2" color="text.secondary">No se encontraron casos que cumplieran la condición.</Typography>
              ) : (
                <Stack spacing={0.75} sx={{ maxHeight: 300, overflowY: 'auto' }}>
                  {simulacion.res.ejemplos.map((ej, i) => (
                    <Paper key={i} variant="outlined" sx={{ p: 1, borderColor: VAR.borde }}>
                      <Typography variant="caption" fontWeight={700} display="block">{ej.mensaje}</Typography>
                      <Typography variant="caption" color="text.secondary">{ej.clave_dedup}</Typography>
                    </Paper>
                  ))}
                </Stack>
              )}
            </Stack>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setSimulacion(null)}>Cerrar</Button>
        </DialogActions>
      </Dialog>
    </Box>
  )
}
