/**
 * Tipos de comprobante, numeraciones contables, comprobante manual y cierre
 * contable del año.
 *
 * El número de un comprobante lo pone siempre la numeración de su tipo: el
 * formulario manual ya no pide número. El cierre del año corre en el período
 * 13 (el «Año») y deja las cuentas de resultado en cero contra la utilidad o la
 * pérdida del ejercicio.
 */
import React, { useMemo, useState } from 'react'
import {
  Alert, Autocomplete, Box, Button, Card, Checkbox, Chip, Dialog, DialogActions, DialogContent,
  DialogTitle, FormControl, FormControlLabel, Grid, IconButton, InputLabel, MenuItem, Select, Skeleton,
  Stack, Switch, Table, TableBody, TableCell, TableHead, TableRow, TextField, Tooltip, Typography, alpha,
} from '@mui/material'
import {
  Add, DeleteOutline, Edit, EventRepeat, Lock, LockOpen, Receipt, Star, StarBorder, WarningAmber,
} from '@mui/icons-material'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { apiClient } from '@/api/client'
import { ERP_COLOR, SelectorTercero, TerceroERP, mensajeDeError, pesos } from './nucleo'
import { VAR } from '@/config/marca'

const hoy = () => new Date().toISOString().slice(0, 10)
const boton = { textTransform: 'none' as const }
const principal = { ...boton, bgcolor: ERP_COLOR, '&:hover': { bgcolor: alpha(ERP_COLOR, 0.85) } }
const encabezado = { bgcolor: alpha(ERP_COLOR, 0.04), '& th': { fontWeight: 700 } }

// ─── Tipos de comprobante ─────────────────────────────────────────────────────

export interface TipoComprobanteCat {
  id: number; codigo: string; nombre: string; tipo_base: string; es_sistema: boolean
  activo: boolean; descripcion?: string | null; prefijo?: string | null
  numeracion_id?: number | null; comprobantes: number; solo_asistente: boolean
}

export interface NumeracionContable {
  id: number; tipo_comprobante_id: number; tipo_codigo: string; tipo_nombre: string
  nombre: string; prefijo: string; preferida: boolean; activa: boolean; siguiente: number; emitio: boolean
}

const TIPOS_BASE = ['DIARIO', 'INGRESO', 'EGRESO', 'AJUSTE', 'APERTURA', 'CIERRE', 'TRASLADO']

function useTipos(empresaId: number | null, soloManual = false) {
  return useQuery<TipoComprobanteCat[]>({
    queryKey: ['erp-tipos-comprobante', empresaId, soloManual],
    queryFn: () => apiClient.get('/erp/contabilidad/tipos-comprobante',
      { params: { empresa_id: empresaId, solo_manual: soloManual || undefined } }).then(r => r.data),
    enabled: empresaId != null,
  })
}

function useNumeraciones(empresaId: number | null) {
  return useQuery<NumeracionContable[]>({
    queryKey: ['erp-numeraciones-contables', empresaId],
    queryFn: () => apiClient.get('/erp/contabilidad/numeraciones', { params: { empresa_id: empresaId } })
      .then(r => r.data),
    enabled: empresaId != null,
  })
}

/** Los tipos de comprobante de la empresa: los de sistema solo cambian de
 * nombre o se desactivan; los propios se borran mientras no tengan uso. */
export function PanelTiposComprobante({ empresaId }: { empresaId: number | null }) {
  const qc = useQueryClient()
  const { data: tipos = [], isLoading } = useTipos(empresaId)
  const [editando, setEditando] = useState<Partial<TipoComprobanteCat> | null>(null)

  const refrescar = () => {
    qc.invalidateQueries({ queryKey: ['erp-tipos-comprobante'] })
    qc.invalidateQueries({ queryKey: ['erp-numeraciones-contables'] })
  }
  const guardar = useMutation({
    mutationFn: (t: Partial<TipoComprobanteCat>) => t.id
      ? apiClient.put(`/erp/contabilidad/tipos-comprobante/${t.id}`,
          { nombre: t.nombre, descripcion: t.descripcion || null, ...(t.es_sistema ? {} : { codigo: t.codigo }) })
      : apiClient.post('/erp/contabilidad/tipos-comprobante', {
          empresa_id: empresaId, codigo: t.codigo, nombre: t.nombre, tipo_base: t.tipo_base || 'DIARIO',
          descripcion: t.descripcion || null }),
    onSuccess: () => { toast.success('Tipo de comprobante guardado'); setEditando(null); refrescar() },
    onError: (e: any) => toast.error(mensajeDeError(e)),
  })
  const activar = useMutation({
    mutationFn: (t: TipoComprobanteCat) =>
      apiClient.put(`/erp/contabilidad/tipos-comprobante/${t.id}`, { activo: !t.activo }),
    onSuccess: refrescar,
    onError: (e: any) => toast.error(mensajeDeError(e)),
  })
  const borrar = useMutation({
    mutationFn: (t: TipoComprobanteCat) => apiClient.delete(`/erp/contabilidad/tipos-comprobante/${t.id}`),
    onSuccess: () => { toast.success('Tipo borrado'); refrescar() },
    onError: (e: any) => toast.error(mensajeDeError(e)),
  })

  if (empresaId == null) return null
  return (
    <Box>
      <Stack direction="row" alignItems="center" mb={1.5}>
        <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>
          Cada comprobante contable lleva un tipo. Los de sistema no se borran: se les puede cambiar el
          nombre o desactivarlos.
        </Typography>
        <Button variant="contained" startIcon={<Add />} sx={principal}
                onClick={() => setEditando({ tipo_base: 'DIARIO' })}>Nuevo tipo</Button>
      </Stack>
      <Card variant="outlined" sx={{ borderRadius: 2, overflowX: 'auto' }}>
        <Table size="small">
          <TableHead><TableRow sx={encabezado}>
            <TableCell>CÓDIGO</TableCell><TableCell>NOMBRE</TableCell><TableCell>PREFIJO</TableCell>
            <TableCell align="right">COMPROBANTES</TableCell><TableCell>ACTIVO</TableCell><TableCell />
          </TableRow></TableHead>
          <TableBody>
            {isLoading && [...Array(5)].map((_, i) => (
              <TableRow key={i}><TableCell colSpan={6}><Skeleton /></TableCell></TableRow>))}
            {tipos.map(t => (
              <TableRow key={t.id} hover sx={{ opacity: t.activo ? 1 : 0.55 }}>
                <TableCell><Typography sx={{ fontFamily: 'monospace', fontWeight: 700, color: ERP_COLOR }}>
                  {t.codigo}</Typography></TableCell>
                <TableCell>
                  {t.nombre}
                  {t.es_sistema && <Chip size="small" label="Sistema" sx={{ ml: 1, height: 20 }} />}
                  {t.solo_asistente && <Chip size="small" label="Lo genera su asistente" sx={{ ml: 1, height: 20 }} />}
                </TableCell>
                <TableCell sx={{ fontFamily: 'monospace' }}>{t.prefijo ?? '—'}</TableCell>
                <TableCell align="right">{t.comprobantes}</TableCell>
                <TableCell>
                  <Switch size="small" checked={t.activo} disabled={activar.isPending}
                          onChange={() => activar.mutate(t)} />
                </TableCell>
                <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>
                  <IconButton size="small" onClick={() => setEditando(t)}><Edit fontSize="small" /></IconButton>
                  {!t.es_sistema && (
                    <Tooltip title={t.comprobantes ? 'Tiene comprobantes: desactívelo' : 'Borrar'}>
                      <span><IconButton size="small" disabled={!!t.comprobantes || borrar.isPending}
                                        onClick={() => borrar.mutate(t)}>
                        <DeleteOutline fontSize="small" /></IconButton></span>
                    </Tooltip>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>

      <Dialog open={!!editando} onClose={() => setEditando(null)} maxWidth="sm" fullWidth>
        <DialogTitle sx={{ fontWeight: 700 }}>{editando?.id ? 'Editar tipo' : 'Nuevo tipo de comprobante'}</DialogTitle>
        <DialogContent>
          <Stack spacing={2} mt={1}>
            <TextField size="small" label="Código *" value={editando?.codigo ?? ''}
                       disabled={!!editando?.es_sistema}
                       helperText={editando?.es_sistema ? 'El código de un tipo de sistema no cambia' : 'Letras y números, hasta 8'}
                       onChange={e => setEditando({ ...editando, codigo: e.target.value.toUpperCase() })} />
            <TextField size="small" label="Nombre *" value={editando?.nombre ?? ''}
                       onChange={e => setEditando({ ...editando, nombre: e.target.value })} />
            {!editando?.id && (
              <FormControl size="small">
                <InputLabel>Clase</InputLabel>
                <Select label="Clase" value={editando?.tipo_base ?? 'DIARIO'}
                        onChange={e => setEditando({ ...editando, tipo_base: e.target.value })}>
                  {TIPOS_BASE.map(b => <MenuItem key={b} value={b}>{b}</MenuItem>)}
                </Select>
              </FormControl>
            )}
            <TextField size="small" label="Descripción" multiline rows={2} value={editando?.descripcion ?? ''}
                       onChange={e => setEditando({ ...editando, descripcion: e.target.value })} />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button sx={boton} onClick={() => setEditando(null)}>Cancelar</Button>
          <Button variant="contained" sx={principal}
                  disabled={guardar.isPending || !editando?.codigo?.trim() || !editando?.nombre?.trim()}
                  onClick={() => editando && guardar.mutate(editando)}>Guardar</Button>
        </DialogActions>
      </Dialog>
    </Box>
  )
}

// ─── Numeraciones contables ───────────────────────────────────────────────────

/** Las numeraciones de cada tipo. La preferida es la que usa el sistema; el
 * siguiente número solo sube, y el prefijo no cambia después de emitir. */
export function PanelNumeracionesContables({ empresaId }: { empresaId: number | null }) {
  const qc = useQueryClient()
  const { data: nums = [], isLoading } = useNumeraciones(empresaId)
  const { data: tipos = [] } = useTipos(empresaId)
  const [editando, setEditando] = useState<(Partial<NumeracionContable> & { siguienteTexto?: string }) | null>(null)

  const refrescar = () => {
    qc.invalidateQueries({ queryKey: ['erp-numeraciones-contables'] })
    qc.invalidateQueries({ queryKey: ['erp-tipos-comprobante'] })
    qc.invalidateQueries({ queryKey: ['erp-numeraciones'] })
  }
  const cambiar = useMutation({
    mutationFn: ({ id, ...datos }: { id: number } & Record<string, unknown>) =>
      apiClient.put(`/erp/contabilidad/numeraciones/${id}`, datos),
    onSuccess: refrescar,
    onError: (e: any) => toast.error(mensajeDeError(e)),
  })
  const guardar = useMutation({
    mutationFn: (n: Partial<NumeracionContable> & { siguienteTexto?: string }) => {
      const siguiente = n.siguienteTexto ? Number(n.siguienteTexto) : undefined
      if (n.id) {
        const original = nums.find(x => x.id === n.id)
        return apiClient.put(`/erp/contabilidad/numeraciones/${n.id}`, {
          nombre: n.nombre,
          ...(original && n.prefijo !== original.prefijo ? { prefijo: n.prefijo } : {}),
          ...(original && siguiente && siguiente !== original.siguiente ? { siguiente } : {}),
        })
      }
      return apiClient.post('/erp/contabilidad/numeraciones', {
        empresa_id: empresaId, tipo_comprobante_id: n.tipo_comprobante_id, nombre: n.nombre,
        prefijo: n.prefijo, preferida: !!n.preferida, siguiente,
      })
    },
    onSuccess: () => { toast.success('Numeración guardada'); setEditando(null); refrescar() },
    onError: (e: any) => toast.error(mensajeDeError(e)),
  })

  if (empresaId == null) return null
  return (
    <Box>
      <Stack direction="row" alignItems="center" mb={1.5}>
        <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>
          El consecutivo se reinicia cada año. La numeración con estrella es la que usa el sistema para su tipo.
        </Typography>
        <Button variant="contained" startIcon={<Add />} sx={principal}
                onClick={() => setEditando({ preferida: false })}>Nueva numeración</Button>
      </Stack>
      <Card variant="outlined" sx={{ borderRadius: 2, overflowX: 'auto' }}>
        <Table size="small">
          <TableHead><TableRow sx={encabezado}>
            <TableCell>TIPO</TableCell><TableCell>NOMBRE</TableCell><TableCell>PREFIJO</TableCell>
            <TableCell>SIGUIENTE</TableCell><TableCell>PREFERIDA</TableCell><TableCell>ACTIVA</TableCell><TableCell />
          </TableRow></TableHead>
          <TableBody>
            {isLoading && [...Array(5)].map((_, i) => (
              <TableRow key={i}><TableCell colSpan={7}><Skeleton /></TableCell></TableRow>))}
            {nums.map(n => (
              <TableRow key={n.id} hover sx={{ opacity: n.activa ? 1 : 0.55 }}>
                <TableCell>{n.tipo_nombre} <Typography component="span" variant="caption" color="text.secondary">
                  ({n.tipo_codigo})</Typography></TableCell>
                <TableCell>{n.nombre}</TableCell>
                <TableCell><Typography sx={{ fontFamily: 'monospace', fontWeight: 700, color: ERP_COLOR }}>
                  {n.prefijo}</Typography></TableCell>
                <TableCell sx={{ fontFamily: 'monospace', fontSize: '0.8rem', color: VAR.textoSecundario }}>
                  {`${n.prefijo}-${new Date().getFullYear()}-${String(n.siguiente).padStart(6, '0')}`}
                </TableCell>
                <TableCell>
                  <IconButton size="small" disabled={n.preferida || !n.activa || cambiar.isPending}
                              onClick={() => cambiar.mutate({ id: n.id, preferida: true })}>
                    {n.preferida ? <Star fontSize="small" sx={{ color: VAR.alerta }} /> : <StarBorder fontSize="small" />}
                  </IconButton>
                </TableCell>
                <TableCell>
                  <Switch size="small" checked={n.activa} disabled={cambiar.isPending || (n.preferida && n.activa)}
                          onChange={() => cambiar.mutate({ id: n.id, activa: !n.activa })} />
                </TableCell>
                <TableCell align="right">
                  <IconButton size="small" onClick={() => setEditando({ ...n, siguienteTexto: String(n.siguiente) })}>
                    <Edit fontSize="small" /></IconButton>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>

      <Dialog open={!!editando} onClose={() => setEditando(null)} maxWidth="sm" fullWidth>
        <DialogTitle sx={{ fontWeight: 700 }}>{editando?.id ? 'Editar numeración' : 'Nueva numeración'}</DialogTitle>
        <DialogContent>
          <Stack spacing={2} mt={1}>
            <FormControl size="small" disabled={!!editando?.id}>
              <InputLabel>Tipo de comprobante *</InputLabel>
              <Select label="Tipo de comprobante *" value={editando?.tipo_comprobante_id ?? ''}
                      onChange={e => setEditando({ ...editando, tipo_comprobante_id: Number(e.target.value) })}>
                {tipos.filter(t => t.activo).map(t => (
                  <MenuItem key={t.id} value={t.id}>{t.codigo} · {t.nombre}</MenuItem>))}
              </Select>
            </FormControl>
            <TextField size="small" label="Nombre *" value={editando?.nombre ?? ''}
                       onChange={e => setEditando({ ...editando, nombre: e.target.value })} />
            <TextField size="small" label="Prefijo *" value={editando?.prefijo ?? ''} disabled={!!editando?.emitio}
                       helperText={editando?.emitio ? 'Ya emitió comprobantes: el prefijo no cambia' : 'Letras y números, hasta 8'}
                       onChange={e => setEditando({ ...editando, prefijo: e.target.value.toUpperCase() })} />
            <TextField size="small" type="number" label="Siguiente número" value={editando?.siguienteTexto ?? ''}
                       helperText="Solo puede subir: los números ya emitidos no se repiten"
                       onChange={e => setEditando({ ...editando, siguienteTexto: e.target.value })} />
            {!editando?.id && (
              <FormControlLabel label="Usarla como preferida de su tipo" control={
                <Checkbox checked={!!editando?.preferida}
                          onChange={e => setEditando({ ...editando, preferida: e.target.checked })} />} />
            )}
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button sx={boton} onClick={() => setEditando(null)}>Cancelar</Button>
          <Button variant="contained" sx={principal}
                  disabled={guardar.isPending || !editando?.tipo_comprobante_id || !editando?.nombre?.trim()
                    || !editando?.prefijo?.trim()}
                  onClick={() => editando && guardar.mutate(editando)}>Guardar</Button>
        </DialogActions>
      </Dialog>
    </Box>
  )
}

// ─── Comprobante contable manual ──────────────────────────────────────────────

interface CuentaManual { id: number; codigo: string; nombre: string; acepta_movimientos?: boolean
  activo?: boolean; exige_tercero?: boolean }
interface CentroCostoManual { id: number; codigo: string; nombre: string }

interface LineaManual {
  cuenta: CuentaManual | null; tercero: TerceroERP | null; centro: number | ''
  documento: string; descripcion: string; debito: string; credito: string
}
const lineaVacia = (): LineaManual =>
  ({ cuenta: null, tercero: null, centro: '', documento: '', descripcion: '', debito: '', credito: '' })

/** Comprobante escrito a mano: tipo y numeración del catálogo, líneas con
 * tercero, centro de costo, documento y descripción. Queda contabilizado. */
export function DialogoComprobanteManual({ open, onClose, cuentas, empresaId }: {
  open: boolean; onClose: () => void; cuentas: CuentaManual[]; empresaId: number | null
}) {
  const qc = useQueryClient()
  const { data: tipos = [] } = useTipos(empresaId, true)
  const { data: nums = [] } = useNumeraciones(empresaId)
  const { data: centros = [] } = useQuery<CentroCostoManual[]>({
    queryKey: ['erp-centros-costo'],
    queryFn: () => apiClient.get('/erp/contabilidad/centros-costo').then(r => r.data),
    enabled: open,
  })
  const vacio = { tipo: '' as number | '', numeracion: '' as number | '', fecha: hoy(), concepto: '', observaciones: '' }
  const [form, setForm] = useState(vacio)
  const [lineas, setLineas] = useState<LineaManual[]>([lineaVacia(), lineaVacia()])
  const [errores, setErrores] = useState<Record<number, string>>({})
  const [otro, setOtro] = useState(false)

  const deMovimiento = useMemo(
    () => cuentas.filter(c => c.acepta_movimientos !== false && c.activo !== false), [cuentas])
  const delTipo = nums.filter(n => n.tipo_comprobante_id === form.tipo && n.activa)
  const totalD = lineas.reduce((s, l) => s + (parseFloat(l.debito) || 0), 0)
  const totalC = lineas.reduce((s, l) => s + (parseFloat(l.credito) || 0), 0)
  const diferencia = Math.abs(totalD - totalC)
  const cuadra = diferencia < 0.01 && totalD > 0

  const reiniciar = () => { setForm(f => ({ ...vacio, tipo: f.tipo, numeracion: f.numeracion, fecha: f.fecha }))
    setLineas([lineaVacia(), lineaVacia()]); setErrores({}) }
  const cerrar = () => { setForm(vacio); setLineas([lineaVacia(), lineaVacia()]); setErrores({}); onClose() }

  const crear = useMutation({
    mutationFn: ({ posiciones: _p, ...datos }: any) => apiClient.post('/erp/contabilidad/comprobantes/v2', datos),
    onSuccess: r => {
      toast.success(`Comprobante ${r.data.numero} contabilizado`)
      qc.invalidateQueries({ queryKey: ['erp-comprobantes'] })
      qc.invalidateQueries({ queryKey: ['erp-numeraciones-contables'] })
      if (otro) reiniciar(); else cerrar()
    },
    onError: (e: any, datos: any) => {
      const d = e?.response?.data?.detail
      if (d?.linea && datos?.posiciones) {
        const idx = datos.posiciones[d.linea - 1]
        if (idx != null) setErrores({ [idx]: d.contabilidad ?? 'Revise esta línea' })
      }
      toast.error(mensajeDeError(e, 'No se pudo guardar el comprobante'))
    },
  })

  const cambiarLinea = (i: number, cambios: Partial<LineaManual>) => {
    setLineas(prev => prev.map((l, j) => (j === i ? { ...l, ...cambios } : l)))
    setErrores(prev => { const { [i]: _, ...resto } = prev; return resto })
  }

  const enviar = (yOtro: boolean) => {
    if (!form.tipo || !form.fecha || !form.concepto.trim()) { toast.error('Elija el tipo, la fecha y el concepto'); return }
    const faltan: Record<number, string> = {}
    lineas.forEach((l, i) => {
      if (l.cuenta?.exige_tercero && !l.tercero) faltan[i] = `La cuenta ${l.cuenta.codigo} exige tercero`
      if (l.cuenta && (parseFloat(l.debito) > 0) === (parseFloat(l.credito) > 0))
        faltan[i] = 'Débito o crédito, no los dos ni ninguno'
    })
    if (Object.keys(faltan).length) { setErrores(faltan); toast.error('Revise las líneas marcadas'); return }
    const posiciones = lineas.map((l, i) => (l.cuenta ? i : -1)).filter(i => i >= 0)
    setOtro(yOtro)
    crear.mutate({
      empresa_id: empresaId ?? undefined, tipo_comprobante_id: form.tipo,
      numeracion_id: form.numeracion || undefined, fecha: form.fecha, concepto: form.concepto.trim(),
      observaciones: form.observaciones.trim() || undefined,
      lineas: posiciones.map(i => ({
        cuenta_id: lineas[i].cuenta!.id, tercero_id: lineas[i].tercero?.id ?? null,
        centro_costo_id: lineas[i].centro || null, documento: lineas[i].documento.trim() || null,
        descripcion: lineas[i].descripcion.trim() || null,
        debito: parseFloat(lineas[i].debito) || 0, credito: parseFloat(lineas[i].credito) || 0,
      })),
      posiciones,
    })
  }

  return (
    <Dialog open={open} onClose={cerrar} maxWidth="xl" fullWidth>
      <DialogTitle sx={{ bgcolor: ERP_COLOR, color: '#fff', display: 'flex', alignItems: 'center', gap: 1 }}>
        <Receipt fontSize="small" /> Nuevo comprobante contable
      </DialogTitle>
      <DialogContent sx={{ pt: 3 }}>
        <Grid container spacing={2} sx={{ mb: 2, mt: 0 }}>
          <Grid item xs={12} md={3}>
            <FormControl fullWidth size="small">
              <InputLabel>Tipo *</InputLabel>
              <Select label="Tipo *" value={form.tipo}
                      onChange={e => {
                        const tipo = Number(e.target.value)
                        const pref = nums.find(n => n.tipo_comprobante_id === tipo && n.preferida)
                        setForm({ ...form, tipo, numeracion: pref?.id ?? '' })
                      }}>
                {tipos.map(t => <MenuItem key={t.id} value={t.id}>{t.codigo} · {t.nombre}</MenuItem>)}
              </Select>
            </FormControl>
          </Grid>
          <Grid item xs={12} md={2}>
            <FormControl fullWidth size="small" disabled={!form.tipo}>
              <InputLabel>Numeración</InputLabel>
              <Select label="Numeración" value={form.numeracion}
                      onChange={e => setForm({ ...form, numeracion: Number(e.target.value) })}>
                {delTipo.map(n => (
                  <MenuItem key={n.id} value={n.id}>{n.prefijo} · siguiente {n.siguiente}</MenuItem>))}
              </Select>
            </FormControl>
          </Grid>
          <Grid item xs={12} md={2}>
            <TextField label="Fecha *" fullWidth size="small" type="date" InputLabelProps={{ shrink: true }}
                       value={form.fecha} onChange={e => setForm({ ...form, fecha: e.target.value })} />
          </Grid>
          <Grid item xs={12} md={5}>
            <TextField label="Concepto *" fullWidth size="small" value={form.concepto}
                       onChange={e => setForm({ ...form, concepto: e.target.value })} />
          </Grid>
        </Grid>

        <Box sx={{ overflowX: 'auto' }}>
          <Table size="small">
            <TableHead><TableRow sx={{ bgcolor: alpha(ERP_COLOR, 0.06) }}>
              <TableCell>Cuenta</TableCell><TableCell>Tercero</TableCell><TableCell>Centro de costo</TableCell>
              <TableCell>Documento</TableCell><TableCell>Descripción</TableCell>
              <TableCell align="right">Débito</TableCell><TableCell align="right">Crédito</TableCell><TableCell />
            </TableRow></TableHead>
            <TableBody>
              {lineas.map((l, i) => (
                <TableRow key={i}>
                  <TableCell sx={{ verticalAlign: 'top' }}>
                    <Autocomplete size="small" sx={{ width: 240 }} options={deMovimiento} value={l.cuenta}
                                  getOptionLabel={c => `${c.codigo} · ${c.nombre}`}
                                  isOptionEqualToValue={(a, b) => a.id === b.id}
                                  onChange={(_, c) => cambiarLinea(i, { cuenta: c })}
                                  renderInput={p => <TextField {...p} placeholder="Código o nombre"
                                                               error={!!errores[i] && !l.cuenta?.exige_tercero}
                                                               helperText={!l.cuenta?.exige_tercero ? errores[i] : undefined} />} />
                  </TableCell>
                  <TableCell sx={{ verticalAlign: 'top' }}>
                    <SelectorTercero empresaId={empresaId} valor={l.tercero} ancho={220}
                                     cambiar={t => cambiarLinea(i, { tercero: t })}
                                     requerido={!!l.cuenta?.exige_tercero}
                                     error={l.cuenta?.exige_tercero ? errores[i] : undefined} />
                  </TableCell>
                  <TableCell sx={{ verticalAlign: 'top' }}>
                    <Select size="small" displayEmpty value={l.centro} sx={{ width: 150 }}
                            onChange={e => cambiarLinea(i, { centro: e.target.value === '' ? '' : Number(e.target.value) })}>
                      <MenuItem value=""><em>Ninguno</em></MenuItem>
                      {centros.map(c => <MenuItem key={c.id} value={c.id}>{c.codigo} · {c.nombre}</MenuItem>)}
                    </Select>
                  </TableCell>
                  <TableCell sx={{ verticalAlign: 'top' }}>
                    <TextField size="small" sx={{ width: 110 }} value={l.documento}
                               onChange={e => cambiarLinea(i, { documento: e.target.value })} />
                  </TableCell>
                  <TableCell sx={{ verticalAlign: 'top' }}>
                    <TextField size="small" sx={{ width: 180 }} value={l.descripcion}
                               onChange={e => cambiarLinea(i, { descripcion: e.target.value })} />
                  </TableCell>
                  <TableCell align="right" sx={{ verticalAlign: 'top' }}>
                    <TextField size="small" type="number" placeholder="0" sx={{ width: 130 }} value={l.debito}
                               inputProps={{ style: { textAlign: 'right' } }}
                               onChange={e => cambiarLinea(i, { debito: e.target.value })} />
                  </TableCell>
                  <TableCell align="right" sx={{ verticalAlign: 'top' }}>
                    <TextField size="small" type="number" placeholder="0" sx={{ width: 130 }} value={l.credito}
                               inputProps={{ style: { textAlign: 'right' } }}
                               onChange={e => cambiarLinea(i, { credito: e.target.value })} />
                  </TableCell>
                  <TableCell sx={{ verticalAlign: 'top' }}>
                    <IconButton size="small" disabled={lineas.length <= 2}
                                onClick={() => setLineas(prev => prev.filter((_, j) => j !== i))}>
                      <DeleteOutline fontSize="small" /></IconButton>
                  </TableCell>
                </TableRow>
              ))}
              <TableRow>
                <TableCell colSpan={5}>
                  <Button size="small" startIcon={<Add />} sx={{ ...boton, color: ERP_COLOR }}
                          onClick={() => setLineas(prev => [...prev, lineaVacia()])}>Agregar línea</Button>
                </TableCell>
                <TableCell align="right"><Typography variant="body2" fontWeight={700}>{pesos(totalD)}</Typography></TableCell>
                <TableCell align="right"><Typography variant="body2" fontWeight={700}>{pesos(totalC)}</Typography></TableCell>
                <TableCell />
              </TableRow>
            </TableBody>
          </Table>
        </Box>

        <Alert severity={cuadra ? 'success' : 'warning'} sx={{ mt: 1.5 }}>
          {cuadra ? 'El comprobante cuadra: débitos = créditos'
            : totalD === 0 && totalC === 0 ? 'Escriba los valores de las líneas'
              : `Diferencia de ${pesos(diferencia)}: el comprobante debe cuadrar antes de guardar`}
        </Alert>
        <TextField label="Observaciones" fullWidth size="small" multiline rows={2} sx={{ mt: 2 }}
                   value={form.observaciones} onChange={e => setForm({ ...form, observaciones: e.target.value })} />
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2 }}>
        <Button onClick={cerrar} color="inherit" sx={boton}>Cancelar</Button>
        <Button variant="outlined" sx={{ ...boton, borderColor: ERP_COLOR, color: ERP_COLOR }}
                disabled={crear.isPending || !cuadra} onClick={() => enviar(true)}>Guardar y crear otro</Button>
        <Button variant="contained" sx={principal} disabled={crear.isPending || !cuadra}
                onClick={() => enviar(false)}>{crear.isPending ? 'Guardando…' : 'Guardar'}</Button>
      </DialogActions>
    </Dialog>
  )
}

// ─── Cierre contable ──────────────────────────────────────────────────────────

interface FilaCierre {
  mes: number; nombre: string | null; estado: string; cerrado_por?: string | null; cerrado_en?: string | null
  reabierto_por?: string | null; reabierto_en?: string | null; motivo_reapertura?: string | null
}
interface EstadoCierre {
  anio: number; filas: FilaCierre[]
  cierre: { comprobante_id: number; numero: string } | null
  traslado: { comprobante_id: number; numero: string } | null
  puede_cerrar: boolean; puede_reabrir: boolean; puede_bloquear: boolean; puede_trasladar: boolean
}
interface FilaTercero {
  cuenta_id: number; codigo: string; nombre: string; naturaleza: string; saldo_total: string
  suma_terceros: string; sin_tercero: string; contrarios: { tercero_id: number; tercero: string; saldo: string }[]
}

const MESES = ['', 'Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto',
  'Septiembre', 'Octubre', 'Noviembre', 'Diciembre', 'Año (cierre)']
const colorEstado: Record<string, 'success' | 'default' | 'error'> = {
  ABIERTO: 'success', CERRADO: 'default', BLOQUEADO: 'error' }
const fechaHora = (v?: string | null) => (v ? new Date(v).toLocaleString('es-CO') : '')

type Accion = 'cerrar' | 'reabrir' | 'bloquear' | 'trasladar'

/** Los 13 períodos del año y el asistente de cierre: cerrar, reabrir con
 * motivo, bloquear definitivamente y trasladar el resultado. Debajo, la
 * verificación de saldos por tercero. */
export function PanelCierreContable({ empresaId }: { empresaId: number | null }) {
  const qc = useQueryClient()
  const [anio, setAnio] = useState(new Date().getFullYear() - 1)
  const [accion, setAccion] = useState<Accion | null>(null)
  const [motivo, setMotivo] = useState('')
  const [confirmar, setConfirmar] = useState(false)
  const [fecha, setFecha] = useState('')
  const [motivosFallo, setMotivosFallo] = useState<{ mes: number; motivo: string }[] | null>(null)
  const [reclasificando, setReclasificando] = useState<FilaTercero | null>(null)
  const [tercero, setTercero] = useState<TerceroERP | null>(null)
  const [fechaReclas, setFechaReclas] = useState(hoy())

  const { data: estado, isLoading } = useQuery<EstadoCierre>({
    queryKey: ['erp-cierre', empresaId, anio],
    queryFn: () => apiClient.get(`/erp/contabilidad/cierre/${anio}`, { params: { empresa_id: empresaId } })
      .then(r => r.data),
    enabled: empresaId != null && anio > 1900,
  })
  const { data: terceros = [], isLoading: cargandoTerceros } = useQuery<FilaTercero[]>({
    queryKey: ['erp-cierre-terceros', empresaId, anio],
    queryFn: () => apiClient.get(`/erp/contabilidad/cierre/${anio}/terceros`, { params: { empresa_id: empresaId } })
      .then(r => r.data),
    enabled: empresaId != null && anio > 1900,
  })
  const conProblema = terceros.filter(t => Number(t.sin_tercero) !== 0 || t.contrarios.length > 0)

  const refrescar = () => {
    qc.invalidateQueries({ queryKey: ['erp-cierre'] })
    qc.invalidateQueries({ queryKey: ['erp-cierre-terceros'] })
    qc.invalidateQueries({ queryKey: ['erp-periodos'] })
    qc.invalidateQueries({ queryKey: ['erp-comprobantes'] })
  }
  const abrir = (a: Accion) => {
    setAccion(a); setMotivo(''); setConfirmar(false); setMotivosFallo(null)
    setFecha(a === 'trasladar' ? `${anio + 1}-01-01` : '')
  }
  const ejecutar = useMutation({
    mutationFn: (a: Accion) => apiClient.post(`/erp/contabilidad/cierre/${anio}/${a}`, {
      empresa_id: empresaId, motivo: motivo.trim() || undefined, confirmar, fecha: fecha || undefined,
    }),
    onSuccess: (r, a) => {
      const textos: Record<Accion, string> = {
        cerrar: `Año ${anio} cerrado con ${r.data.numero}`, reabrir: `Año ${anio} reabierto (reverso ${r.data.reverso})`,
        bloquear: `Año ${anio} bloqueado`, trasladar: `Resultado trasladado con ${r.data.numero}`,
      }
      toast.success(textos[a]); setAccion(null); refrescar()
    },
    onError: (e: any) => {
      const d = e?.response?.data?.detail
      if (d?.meses) { setMotivosFallo(d.meses); return }
      toast.error(mensajeDeError(e))
    },
  })
  const reclasificar = useMutation({
    mutationFn: () => apiClient.post(`/erp/contabilidad/cierre/${anio}/reclasificar-tercero`, {
      empresa_id: empresaId, cuenta_id: reclasificando!.cuenta_id, tercero_id: tercero!.id, fecha: fechaReclas }),
    onSuccess: r => { toast.success(`Reclasificado con ${r.data.numero}`); setReclasificando(null); refrescar() },
    onError: (e: any) => toast.error(mensajeDeError(e)),
  })

  if (empresaId == null) return null
  const titulos: Record<Accion, string> = {
    cerrar: `Cerrar el año ${anio}`, reabrir: `Reabrir el año ${anio}`,
    bloquear: `Bloquear el año ${anio}`, trasladar: `Trasladar el resultado de ${anio}`,
  }

  return (
    <Box>
      <Stack direction={{ xs: 'column', md: 'row' }} spacing={1.5} alignItems={{ md: 'center' }} mb={2}>
        <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>
          El cierre lleva las cuentas de resultado (clases 4 a 7) a cero contra la utilidad o la pérdida del
          ejercicio, con un comprobante CA en el período 13, y cierra los 13 períodos del año.
        </Typography>
        <TextField size="small" type="number" label="Año" value={anio} sx={{ width: 110 }}
                   onChange={e => setAnio(Number(e.target.value))} />
      </Stack>

      <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap mb={2} alignItems="center">
        <Button variant="contained" sx={principal} startIcon={<Lock />} disabled={!estado?.puede_cerrar}
                onClick={() => abrir('cerrar')}>Cerrar año</Button>
        <Button variant="outlined" sx={boton} startIcon={<LockOpen />} disabled={!estado?.puede_reabrir}
                onClick={() => abrir('reabrir')}>Reabrir año</Button>
        <Button variant="outlined" sx={boton} startIcon={<EventRepeat />} disabled={!estado?.puede_trasladar}
                onClick={() => abrir('trasladar')}>Trasladar resultado</Button>
        <Button variant="outlined" color="error" sx={boton} disabled={!estado?.puede_bloquear}
                onClick={() => abrir('bloquear')}>Bloquear definitivamente</Button>
        {estado?.cierre && <Chip label={`Cierre: ${estado.cierre.numero}`} color="primary" variant="outlined" />}
        {estado?.traslado && <Chip label={`Traslado: ${estado.traslado.numero}`} variant="outlined" />}
      </Stack>

      <Card variant="outlined" sx={{ borderRadius: 2, overflowX: 'auto', mb: 3 }}>
        <Table size="small">
          <TableHead><TableRow sx={encabezado}>
            <TableCell>PERÍODO</TableCell><TableCell>ESTADO</TableCell><TableCell>CERRADO POR</TableCell>
            <TableCell>REAPERTURA</TableCell>
          </TableRow></TableHead>
          <TableBody>
            {isLoading && [...Array(6)].map((_, i) => (
              <TableRow key={i}><TableCell colSpan={4}><Skeleton /></TableCell></TableRow>))}
            {estado?.filas.map(f => (
              <TableRow key={f.mes} hover sx={f.mes === 13 ? { bgcolor: alpha(ERP_COLOR, 0.03) } : undefined}>
                <TableCell sx={{ fontWeight: f.mes === 13 ? 700 : 600 }}>{MESES[f.mes]}</TableCell>
                <TableCell><Chip size="small" label={f.estado} color={colorEstado[f.estado] ?? 'default'} /></TableCell>
                <TableCell><Typography variant="caption" color="text.secondary">
                  {f.cerrado_por ? `${f.cerrado_por} · ${fechaHora(f.cerrado_en)}` : '—'}</Typography></TableCell>
                <TableCell><Typography variant="caption" color="text.secondary">
                  {f.motivo_reapertura ? `${f.reabierto_por ?? ''}: ${f.motivo_reapertura}` : '—'}</Typography></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>

      <Typography variant="subtitle2" fontWeight={700} mb={1}>Verificación por tercero</Typography>
      <Typography variant="body2" color="text.secondary" mb={1.5}>
        Cuentas que exigen tercero con saldo sin tercero o con terceros de saldo contrario a la naturaleza de la
        cuenta. Reclasificar crea un ajuste contable (AC) que pasa el saldo sin tercero al tercero elegido.
      </Typography>
      <Card variant="outlined" sx={{ borderRadius: 2, overflowX: 'auto' }}>
        <Table size="small">
          <TableHead><TableRow sx={encabezado}>
            <TableCell>CUENTA</TableCell><TableCell align="right">SALDO</TableCell>
            <TableCell align="right">CON TERCERO</TableCell><TableCell align="right">SIN TERCERO</TableCell>
            <TableCell>SALDO CONTRARIO</TableCell><TableCell />
          </TableRow></TableHead>
          <TableBody>
            {cargandoTerceros && <TableRow><TableCell colSpan={6}><Skeleton /></TableCell></TableRow>}
            {!cargandoTerceros && conProblema.length === 0 && (
              <TableRow><TableCell colSpan={6}><Typography variant="body2" color="text.secondary" sx={{ py: 1 }}>
                Todas las cuentas que exigen tercero tienen su saldo asignado.</Typography></TableCell></TableRow>
            )}
            {conProblema.map(f => (
              <TableRow key={f.cuenta_id} hover>
                <TableCell><b>{f.codigo}</b> · {f.nombre}</TableCell>
                <TableCell align="right">{pesos(Number(f.saldo_total))}</TableCell>
                <TableCell align="right">{pesos(Number(f.suma_terceros))}</TableCell>
                <TableCell align="right" sx={{ color: Number(f.sin_tercero) ? '#DC2626' : undefined, fontWeight: 600 }}>
                  {pesos(Number(f.sin_tercero))}</TableCell>
                <TableCell>
                  {f.contrarios.map(c => (
                    <Stack key={c.tercero_id} direction="row" spacing={0.5} alignItems="center">
                      <WarningAmber fontSize="inherit" color="warning" />
                      <Typography variant="caption">{c.tercero}: {pesos(Number(c.saldo))}</Typography>
                    </Stack>
                  ))}
                </TableCell>
                <TableCell align="right">
                  {Number(f.sin_tercero) !== 0 && (
                    <Button size="small" sx={boton}
                            onClick={() => { setReclasificando(f); setTercero(null); setFechaReclas(hoy()) }}>
                      Reclasificar</Button>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>

      <Dialog open={!!accion} onClose={() => setAccion(null)} maxWidth="sm" fullWidth>
        <DialogTitle sx={{ fontWeight: 700 }}>{accion && titulos[accion]}</DialogTitle>
        <DialogContent>
          {accion === 'cerrar' && (
            <Typography variant="body2" color="text.secondary">
              Se crea el comprobante de cierre el 31 de diciembre en el período 13 y se cierran los 13 períodos.
              Después no se podrá contabilizar nada con fecha de {anio} sin reabrir el año.
            </Typography>
          )}
          {accion === 'reabrir' && (
            <>
              <Typography variant="body2" color="text.secondary" mb={2}>
                Se reversa el comprobante de cierre y se abre el período 13. Los meses siguen cerrados: para
                corregir uno, reábralo desde Períodos. Diga por qué.
              </Typography>
              <TextField fullWidth multiline rows={2} autoFocus label="Motivo *" value={motivo}
                         onChange={e => setMotivo(e.target.value)} />
            </>
          )}
          {accion === 'bloquear' && (
            <>
              <Alert severity="error" sx={{ mb: 2 }}>
                Un año bloqueado no se puede reabrir nunca más. Los ajustes posteriores van en un período abierto.
              </Alert>
              <FormControlLabel label={`Entiendo que ${anio} queda bloqueado para siempre`}
                                control={<Checkbox checked={confirmar} onChange={e => setConfirmar(e.target.checked)} />} />
            </>
          )}
          {accion === 'trasladar' && (
            <>
              <Typography variant="body2" color="text.secondary" mb={2}>
                Pasa la utilidad (o la pérdida) del ejercicio a resultados de ejercicios anteriores.
              </Typography>
              <TextField size="small" type="date" label="Fecha del traslado" InputLabelProps={{ shrink: true }}
                         value={fecha} onChange={e => setFecha(e.target.value)} />
            </>
          )}
          {motivosFallo && (
            <Alert severity="warning" sx={{ mt: 2 }}>
              <Typography variant="body2" fontWeight={700} mb={0.5}>No se puede cerrar todavía:</Typography>
              {motivosFallo.map((m, i) => (
                <Typography key={i} variant="body2">• {MESES[m.mes]}: {m.motivo}</Typography>))}
            </Alert>
          )}
        </DialogContent>
        <DialogActions>
          <Button sx={boton} onClick={() => setAccion(null)}>Cancelar</Button>
          <Button variant="contained" color={accion === 'bloquear' ? 'error' : 'primary'}
                  sx={accion === 'bloquear' ? boton : principal}
                  disabled={ejecutar.isPending || (accion === 'reabrir' && !motivo.trim())
                    || (accion === 'bloquear' && !confirmar)}
                  onClick={() => accion && ejecutar.mutate(accion)}>
            {accion && titulos[accion].split(' el ')[0]}
          </Button>
        </DialogActions>
      </Dialog>

      <Dialog open={!!reclasificando} onClose={() => setReclasificando(null)} maxWidth="sm" fullWidth>
        <DialogTitle sx={{ fontWeight: 700 }}>Reclasificar {reclasificando?.codigo}</DialogTitle>
        <DialogContent>
          <Typography variant="body2" color="text.secondary" mb={2}>
            Pasa {pesos(Number(reclasificando?.sin_tercero ?? 0))} sin tercero de la cuenta {reclasificando?.codigo}
            {' '}al tercero que elija.
          </Typography>
          <Stack spacing={2}>
            <SelectorTercero empresaId={empresaId} valor={tercero} cambiar={setTercero} requerido ancho="100%" />
            <TextField size="small" type="date" label="Fecha" InputLabelProps={{ shrink: true }}
                       value={fechaReclas} onChange={e => setFechaReclas(e.target.value)} />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button sx={boton} onClick={() => setReclasificando(null)}>Cancelar</Button>
          <Button variant="contained" sx={principal} disabled={!tercero || reclasificar.isPending}
                  onClick={() => reclasificar.mutate()}>Reclasificar</Button>
        </DialogActions>
      </Dialog>
    </Box>
  )
}
