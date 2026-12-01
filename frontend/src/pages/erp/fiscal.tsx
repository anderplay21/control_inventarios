/**
 * Reportes fiscales (`/erp/fiscal/*`): impuestos y retenciones del período,
 * borradores de los formularios 300 y 350, y la configuración de sus renglones.
 *
 * Los borradores no se presentan ante la DIAN: se revisan, se descargan y se
 * guardan como instantánea para comparar con lo presentado.
 */
import React, { useState } from 'react'
import {
  Alert, Box, Button, Card, Chip, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel,
  IconButton, MenuItem, Stack, Switch, Table, TableBody, TableCell, TableHead, TableRow, TextField,
  Typography, alpha,
} from '@mui/material'
import { Add, ContentCopy, DeleteOutline, Edit, Save } from '@mui/icons-material'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { apiClient } from '@/api/client'
import { BotonesExportar } from './exportar'
import { ERP_COLOR, mensajeDeError, pesos } from './nucleo'
import { Barra, Cargando, Fecha, Opciones, TablaReporte, VistaTabla } from './reportes'

const boton = { textTransform: 'none' as const }
const principal = { ...boton, bgcolor: ERP_COLOR, '&:hover': { bgcolor: alpha(ERP_COLOR, 0.85) } }

function mesActual(): [string, string] {
  const d = new Date()
  const ini = new Date(d.getFullYear(), d.getMonth(), 1)
  const fin = new Date(d.getFullYear(), d.getMonth() + 1, 0)
  const f = (x: Date) => `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}-${String(x.getDate()).padStart(2, '0')}`
  return [f(ini), f(fin)]
}

type Periodicidad = 'BIMESTRAL' | 'CUATRIMESTRAL' | 'ANUAL'

function useConfigFiscal(empresaId: number | null) {
  return useQuery<{ empresa_id: number; periodicidad_iva: Periodicidad }>({
    queryKey: ['erp-fiscal-config', empresaId],
    queryFn: () => apiClient.get('/erp/fiscal/configuracion', { params: { empresa_id: empresaId } }).then(r => r.data),
    enabled: empresaId != null,
  })
}

const MESES = ['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto', 'Septiembre', 'Octubre',
  'Noviembre', 'Diciembre']

function periodos(formulario: '300' | '350', periodicidad: Periodicidad): [number, string][] {
  if (formulario === '350') return MESES.map((m, i) => [i + 1, m])
  const n = periodicidad === 'BIMESTRAL' ? 2 : periodicidad === 'CUATRIMESTRAL' ? 4 : 12
  return Array.from({ length: 12 / n }, (_, i) => [i + 1,
    n === 12 ? 'Anual' : `${MESES[i * n]} – ${MESES[i * n + n - 1]}`])
}

// ─── Impuestos y retenciones ──────────────────────────────────────────────────

interface Impuestos { tabla: TablaReporte; tabla_conciliacion: TablaReporte; diferencia_total: number }

export function ReporteImpuestos({ empresaId }: { empresaId: number | null }) {
  const [ini, fin] = mesActual()
  const [desde, setDesde] = useState(ini)
  const [hasta, setHasta] = useState(fin)
  const params = { empresa_id: empresaId, desde, hasta }
  const { data, isLoading, error } = useQuery<Impuestos>({
    queryKey: ['erp-fiscal-impuestos', params],
    queryFn: () => apiClient.get('/erp/fiscal/impuestos-retenciones', { params }).then(r => r.data),
    enabled: empresaId != null && !!desde && !!hasta,
  })
  return (
    <Box>
      <Barra url="/erp/fiscal/impuestos-retenciones" params={params} listo={!!data}>
        <Fecha label="Desde" valor={desde} cambiar={setDesde} />
        <Fecha label="Hasta" valor={hasta} cambiar={setHasta} />
      </Barra>
      {error && <Alert severity="error" sx={{ mb: 2 }}>{mensajeDeError(error)}</Alert>}
      {isLoading ? <Cargando /> : data && (
        <>
          <VistaTabla tabla={data.tabla} />
          <Stack direction="row" alignItems="center" mt={3} mb={1}>
            <Typography variant="subtitle2" fontWeight={700} sx={{ flex: 1 }}>Conciliación con la contabilidad</Typography>
            <BotonesExportar url="/erp/fiscal/impuestos-retenciones" params={{ ...params, parte: 'conciliacion' }} />
          </Stack>
          {Math.abs(data.diferencia_total) > 0.005 ? (
            <Alert severity="warning" sx={{ mb: 1.5 }}>
              Hay movimiento en cuentas de impuestos sin base ni impuesto asociado (asientos manuales, por ejemplo):
              diferencia total de {pesos(data.diferencia_total)}. El formulario no lo ve si sus renglones salen de los impuestos.
            </Alert>
          ) : (
            <Alert severity="success" sx={{ mb: 1.5 }}>Todo el movimiento de las cuentas de impuestos tiene su base e impuesto.</Alert>
          )}
          <VistaTabla tabla={data.tabla_conciliacion} />
        </>
      )}
    </Box>
  )
}

// ─── Borradores de los formularios ────────────────────────────────────────────

interface Renglon {
  renglon: number; seccion: string | null; descripcion: string; tipo: string; valor: number
  sin_redondear: number; sin_configurar: boolean
}
interface Borrador {
  formulario: string; anio: number; periodo: number; desde: string; hasta: string; periodicidad: Periodicidad
  renglones: Renglon[]; tabla: TablaReporte
  comparacion: null | { borrador_id: number; usuario: string | null; nota: string | null; fecha: string
                        diferencias: Record<string, number> }
}

export function ReporteFormulario({ empresaId, formulario }: { empresaId: number | null; formulario: '300' | '350' }) {
  const qc = useQueryClient()
  const hoy = new Date()
  const { data: config } = useConfigFiscal(empresaId)
  const periodicidad = config?.periodicidad_iva ?? 'BIMESTRAL'
  const [anio, setAnio] = useState(hoy.getFullYear())
  const opciones = periodos(formulario, periodicidad)
  const [periodo, setPeriodo] = useState<number | null>(null)
  const meses = formulario === '350' ? 1 : periodicidad === 'BIMESTRAL' ? 2 : periodicidad === 'CUATRIMESTRAL' ? 4 : 12
  const elegido = periodo != null && periodo <= opciones.length ? periodo : Math.floor(hoy.getMonth() / meses) + 1
  const [detalle, setDetalle] = useState(false)
  const [nota, setNota] = useState<string | null>(null)
  const params = { empresa_id: empresaId, anio, periodo: elegido }
  const { data, isLoading, error } = useQuery<Borrador>({
    queryKey: ['erp-fiscal-formulario', formulario, params],
    queryFn: () => apiClient.get(`/erp/fiscal/formularios/${formulario}`, { params }).then(r => r.data),
    enabled: empresaId != null && config != null,
  })
  const guardar = useMutation({
    mutationFn: () => apiClient.post(`/erp/fiscal/formularios/${formulario}/borradores`,
                                     { empresa_id: empresaId, anio, periodo: elegido, nota: nota || null }),
    onSuccess: () => {
      toast.success('Instantánea guardada')
      setNota(null)
      qc.invalidateQueries({ queryKey: ['erp-fiscal-formulario', formulario] })
    },
    onError: e => toast.error(mensajeDeError(e)),
  })
  const tabla = data && (detalle ? data.tabla
    : { ...data.tabla, columnas: data.tabla.columnas.filter(c => c.clave !== 'sin_redondear') })
  const sinConfigurar = data?.renglones.filter(r => r.sin_configurar && r.valor === 0).length ?? 0
  const anios = Array.from({ length: 6 }, (_, i) => hoy.getFullYear() + 1 - i)
  return (
    <Box>
      <Barra url={`/erp/fiscal/formularios/${formulario}`} params={params} listo={!!data}>
        <Opciones label="Año" valor={anio} cambiar={setAnio} opciones={anios.map(a => [a, String(a)])} ancho={110} />
        <Opciones label={formulario === '350' ? 'Mes' : `Período (${periodicidad.toLowerCase()})`} valor={elegido}
                  cambiar={setPeriodo} opciones={opciones} ancho={230} />
        <FormControlLabel control={<Switch size="small" checked={detalle} onChange={e => setDetalle(e.target.checked)} />}
                          label={<Typography variant="body2">Ver sin redondear</Typography>} />
        <Button size="small" variant="contained" startIcon={<Save />} sx={principal} disabled={!data}
                onClick={() => setNota('')}>Guardar instantánea</Button>
      </Barra>
      <Alert severity="info" sx={{ mb: 1.5 }}>
        Borrador calculado desde la contabilidad, redondeado a miles como pide la DIAN. No reemplaza la declaración:
        revíselo antes de diligenciar el formulario oficial.
        {formulario === '300' && ' La periodicidad del IVA se cambia en Configuración → Formularios fiscales.'}
      </Alert>
      {error && <Alert severity="error" sx={{ mb: 2 }}>{mensajeDeError(error)}</Alert>}
      {isLoading ? <Cargando /> : data && tabla && (
        <>
          <Stack direction="row" spacing={1} mb={1.5} flexWrap="wrap" useFlexGap>
            <Chip size="small" label={`Del ${data.desde} al ${data.hasta}`} variant="outlined" />
            {sinConfigurar > 0 && (
              <Chip size="small" color="warning" variant="outlined"
                    label={`${sinConfigurar} renglones sin configurar (en cero)`} />)}
          </Stack>
          {data.comparacion && (
            Object.keys(data.comparacion.diferencias).length === 0 ? (
              <Alert severity="success" sx={{ mb: 1.5 }}>
                Igual a la instantánea guardada por {data.comparacion.usuario ?? '—'} el {data.comparacion.fecha.slice(0, 10)}
                {data.comparacion.nota ? ` («${data.comparacion.nota}»)` : ''}.
              </Alert>
            ) : (
              <Alert severity="warning" sx={{ mb: 1.5 }}>
                Cambió desde la instantánea del {data.comparacion.fecha.slice(0, 10)}
                {data.comparacion.nota ? ` («${data.comparacion.nota}»)` : ''}: renglones{' '}
                {Object.keys(data.comparacion.diferencias).join(', ')}. Revise si hay que corregir lo presentado.
              </Alert>
            )
          )}
          <VistaTabla tabla={tabla} />
        </>
      )}
      <Dialog open={nota != null} onClose={() => setNota(null)} maxWidth="xs" fullWidth>
        <DialogTitle>Guardar instantánea del {formulario}</DialogTitle>
        <DialogContent>
          <Typography variant="body2" color="text.secondary" mb={2}>
            Guarda los valores de hoy para compararlos con recálculos posteriores. No presenta la declaración.
          </Typography>
          <TextField fullWidth size="small" label="Nota (opcional)" placeholder="Presentado el …"
                     value={nota ?? ''} onChange={e => setNota(e.target.value)} inputProps={{ maxLength: 300 }} />
        </DialogContent>
        <DialogActions>
          <Button sx={boton} onClick={() => setNota(null)}>Cancelar</Button>
          <Button variant="contained" sx={principal} disabled={guardar.isPending} onClick={() => guardar.mutate()}>
            Guardar
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  )
}

// ─── Configuración de renglones ───────────────────────────────────────────────

interface Origen {
  tipo: 'impuesto' | 'retencion' | 'iva_tarifa' | 'cuenta'; id?: number; prefijo?: string; tarifa?: number
  lado?: 'ventas' | 'compras'; persona?: 'JURIDICA' | 'NATURAL'; devoluciones?: 'excluir' | 'solo'; signo?: 1 | -1
}
interface RenglonConf {
  id: number; formulario: string; anio: number; renglon: number; seccion: string | null; descripcion: string
  tipo: 'BASE' | 'VALOR' | 'FORMULA'; origen: Origen[]; formula: string | null
}

function describirOrigen(o: Origen): string {
  const que = o.tipo === 'cuenta' ? `cuenta ${o.prefijo}…` : o.tipo === 'iva_tarifa' ? `IVA ${o.tarifa} %`
    : o.tipo === 'impuesto' ? `impuesto #${o.id}` : `retención #${o.id}`
  const extras = [o.lado, o.persona?.toLowerCase(), o.devoluciones === 'solo' ? 'solo devoluciones'
    : o.devoluciones === 'excluir' ? 'sin devoluciones' : null].filter(Boolean)
  return `${o.signo === -1 ? '− ' : ''}${que}${extras.length ? ` (${extras.join(', ')})` : ''}`
}

function EditorOrigen({ origen, cambiar }: { origen: Origen[]; cambiar: (o: Origen[]) => void }) {
  const poner = (i: number, cambios: Partial<Origen>) => cambiar(origen.map((o, j) => j === i ? { ...o, ...cambios } : o))
  const vacio = (v: string) => (v === '' ? undefined : v)
  return (
    <Stack spacing={1}>
      {origen.map((o, i) => (
        <Stack key={i} direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
          <TextField select size="small" label="Fuente" value={o.tipo} sx={{ width: 140 }}
                     onChange={e => poner(i, { tipo: e.target.value as Origen['tipo'] })}>
            <MenuItem value="cuenta">Cuenta</MenuItem><MenuItem value="iva_tarifa">IVA por tarifa</MenuItem>
            <MenuItem value="impuesto">Impuesto (id)</MenuItem><MenuItem value="retencion">Retención (id)</MenuItem>
          </TextField>
          {o.tipo === 'cuenta' && <TextField size="small" label="Prefijo" value={o.prefijo ?? ''} sx={{ width: 110 }}
                                             onChange={e => poner(i, { prefijo: e.target.value.replace(/\D/g, '') })} />}
          {o.tipo === 'iva_tarifa' && <TextField size="small" type="number" label="Tarifa %" value={o.tarifa ?? ''}
                                                 sx={{ width: 100 }} onChange={e => poner(i, { tarifa: Number(e.target.value) })} />}
          {(o.tipo === 'impuesto' || o.tipo === 'retencion') && (
            <TextField size="small" type="number" label="Id" value={o.id ?? ''} sx={{ width: 90 }}
                       onChange={e => poner(i, { id: Number(e.target.value) })} />)}
          {o.tipo !== 'cuenta' && (
            <TextField select size="small" label="Lado" value={o.lado ?? ''} sx={{ width: 110 }}
                       onChange={e => poner(i, { lado: vacio(e.target.value) as Origen['lado'] })}>
              <MenuItem value="">Ambos</MenuItem><MenuItem value="ventas">Ventas</MenuItem>
              <MenuItem value="compras">Compras</MenuItem>
            </TextField>)}
          <TextField select size="small" label="Persona" value={o.persona ?? ''} sx={{ width: 120 }}
                     onChange={e => poner(i, { persona: vacio(e.target.value) as Origen['persona'] })}>
            <MenuItem value="">Todas</MenuItem><MenuItem value="JURIDICA">Jurídica</MenuItem>
            <MenuItem value="NATURAL">Natural</MenuItem>
          </TextField>
          <TextField select size="small" label="Devoluciones" value={o.devoluciones ?? ''} sx={{ width: 150 }}
                     onChange={e => poner(i, { devoluciones: vacio(e.target.value) as Origen['devoluciones'] })}>
            <MenuItem value="">Netas</MenuItem><MenuItem value="excluir">Sin devoluciones</MenuItem>
            <MenuItem value="solo">Solo devoluciones</MenuItem>
          </TextField>
          <TextField select size="small" label="Signo" value={o.signo ?? 1} sx={{ width: 80 }}
                     onChange={e => poner(i, { signo: Number(e.target.value) as 1 | -1 })}>
            <MenuItem value={1}>+</MenuItem><MenuItem value={-1}>−</MenuItem>
          </TextField>
          <IconButton size="small" onClick={() => cambiar(origen.filter((_, j) => j !== i))}><DeleteOutline fontSize="small" /></IconButton>
        </Stack>
      ))}
      <Box><Button size="small" startIcon={<Add />} sx={boton}
                   onClick={() => cambiar([...origen, { tipo: 'cuenta', prefijo: '', signo: 1 }])}>Agregar fuente</Button></Box>
    </Stack>
  )
}

function limpiarOrigen(origen: Origen[]): Origen[] {
  return origen.map(o => Object.fromEntries(Object.entries(o).filter(([, v]) => v !== undefined && v !== '')) as Origen)
}

function DialogoRenglon({ renglon, nuevo, cerrar, guardar, guardando }: {
  renglon: Partial<RenglonConf>; nuevo: boolean; cerrar: () => void; guardar: (r: Partial<RenglonConf>) => void
  guardando: boolean
}) {
  const [r, setR] = useState<Partial<RenglonConf>>(renglon)
  return (
    <Dialog open onClose={cerrar} maxWidth="md" fullWidth>
      <DialogTitle>{nuevo ? 'Nuevo renglón' : `Renglón ${r.renglon}`}</DialogTitle>
      <DialogContent>
        <Stack spacing={2} mt={1}>
          <Stack direction="row" spacing={1.5}>
            {nuevo && <TextField size="small" type="number" label="Renglón" value={r.renglon ?? ''} sx={{ width: 110 }}
                                 onChange={e => setR({ ...r, renglon: Number(e.target.value) })} />}
            <TextField size="small" label="Sección" value={r.seccion ?? ''} sx={{ flex: 1 }}
                       onChange={e => setR({ ...r, seccion: e.target.value })} />
            <TextField select size="small" label="Tipo" value={r.tipo ?? 'VALOR'} sx={{ width: 140 }}
                       onChange={e => setR({ ...r, tipo: e.target.value as RenglonConf['tipo'] })}>
              <MenuItem value="BASE">Base</MenuItem><MenuItem value="VALOR">Valor</MenuItem>
              <MenuItem value="FORMULA">Fórmula</MenuItem>
            </TextField>
          </Stack>
          <TextField size="small" label="Descripción" value={r.descripcion ?? ''}
                     onChange={e => setR({ ...r, descripcion: e.target.value })} />
          {r.tipo === 'FORMULA' ? (
            <TextField size="small" label="Fórmula" value={r.formula ?? ''} placeholder="max0(r67 - r81)"
                       helperText="Renglones como r58, números, + − *, paréntesis y max0(…) para «si es menor a cero escriba 0»."
                       onChange={e => setR({ ...r, formula: e.target.value })} sx={{ fontFamily: 'monospace' }} />
          ) : (
            <>
              <Typography variant="body2" color="text.secondary">
                Origen: se suman las fuentes. Un renglón «Base» toma la base gravable de esas líneas; uno «Valor», el
                impuesto o la retención. Sin fuentes, el renglón sale en cero marcado «sin configurar».
              </Typography>
              <EditorOrigen origen={r.origen ?? []} cambiar={origen => setR({ ...r, origen })} />
            </>
          )}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button sx={boton} onClick={cerrar}>Cancelar</Button>
        <Button variant="contained" sx={principal} disabled={guardando || !r.descripcion}
                onClick={() => guardar(r.tipo === 'FORMULA' ? { ...r, origen: [] }
                  : { ...r, formula: null, origen: limpiarOrigen(r.origen ?? []) })}>Guardar</Button>
      </DialogActions>
    </Dialog>
  )
}

export function PanelRenglones({ empresaId }: { empresaId: number | null }) {
  const qc = useQueryClient()
  const [formulario, setFormulario] = useState<'300' | '350'>('350')
  const [anio, setAnio] = useState(new Date().getFullYear())
  const [editando, setEditando] = useState<Partial<RenglonConf> | null>(null)
  const [copiarA, setCopiarA] = useState<number | null>(null)
  const { data: config } = useConfigFiscal(empresaId)
  const clave = ['erp-fiscal-renglones', empresaId, formulario, anio]
  const { data: renglones = [], isLoading, error } = useQuery<RenglonConf[]>({
    queryKey: clave,
    queryFn: () => apiClient.get(`/erp/fiscal/formularios/${formulario}/renglones`,
                                 { params: { empresa_id: empresaId, anio } }).then(r => r.data),
    enabled: empresaId != null,
  })
  const refrescar = () => {
    qc.invalidateQueries({ queryKey: ['erp-fiscal-renglones'] })
    qc.invalidateQueries({ queryKey: ['erp-fiscal-formulario'] })
  }
  const periodicidad = useMutation({
    mutationFn: (p: Periodicidad) => apiClient.put('/erp/fiscal/configuracion', { empresa_id: empresaId, periodicidad_iva: p }),
    onSuccess: () => { toast.success('Periodicidad guardada'); qc.invalidateQueries({ queryKey: ['erp-fiscal-config'] }); refrescar() },
    onError: e => toast.error(mensajeDeError(e)),
  })
  const guardar = useMutation({
    mutationFn: (r: Partial<RenglonConf>) => r.id
      ? apiClient.put(`/erp/fiscal/renglones/${r.id}`, { seccion: r.seccion || null, descripcion: r.descripcion,
                                                        tipo: r.tipo, origen: r.origen, formula: r.formula || null })
      : apiClient.post(`/erp/fiscal/formularios/${formulario}/renglones`, {
          empresa_id: empresaId, anio, renglon: r.renglon, seccion: r.seccion || null, descripcion: r.descripcion,
          tipo: r.tipo ?? 'VALOR', origen: r.origen ?? [], formula: r.formula || null }),
    onSuccess: () => { toast.success('Renglón guardado'); setEditando(null); refrescar() },
    onError: e => toast.error(mensajeDeError(e)),
  })
  const borrar = useMutation({
    mutationFn: (id: number) => apiClient.delete(`/erp/fiscal/renglones/${id}`),
    onSuccess: () => { toast.success('Renglón eliminado'); refrescar() },
    onError: e => toast.error(mensajeDeError(e)),
  })
  const copiar = useMutation({
    mutationFn: (hacia: number) => apiClient.post(`/erp/fiscal/formularios/${formulario}/copiar`,
                                                  { empresa_id: empresaId, desde_anio: anio, hacia_anio: hacia }),
    onSuccess: (_, hacia) => { toast.success(`Renglones copiados a ${hacia}`); setCopiarA(null); setAnio(hacia); refrescar() },
    onError: e => toast.error(mensajeDeError(e)),
  })
  const anios = Array.from({ length: 6 }, (_, i) => new Date().getFullYear() + 1 - i)
  return (
    <Box>
      <Stack direction="row" spacing={1.5} alignItems="center" flexWrap="wrap" useFlexGap mb={2}>
        <Opciones label="Formulario" valor={formulario} cambiar={setFormulario}
                  opciones={[['350', '350 · Retención en la fuente'], ['300', '300 · IVA']]} ancho={240} />
        <Opciones label="Año" valor={anio} cambiar={setAnio} opciones={anios.map(a => [a, String(a)])} ancho={110} />
        <Box sx={{ flex: 1 }} />
        <Opciones label="Periodicidad del IVA" valor={config?.periodicidad_iva ?? 'BIMESTRAL'}
                  cambiar={p => periodicidad.mutate(p)} ancho={200}
                  opciones={[['BIMESTRAL', 'Bimestral'], ['CUATRIMESTRAL', 'Cuatrimestral'], ['ANUAL', 'Anual (Régimen Simple)']]} />
        <Button size="small" startIcon={<ContentCopy />} sx={boton} disabled={!renglones.length}
                onClick={() => setCopiarA(anio + 1)}>Copiar a otro año</Button>
        <Button size="small" variant="contained" startIcon={<Add />} sx={principal}
                onClick={() => setEditando({ tipo: 'VALOR', origen: [] })}>Renglón</Button>
      </Stack>
      <Alert severity="info" sx={{ mb: 2 }}>
        La estructura de 2026 se transcribió de los formularios 300 y 350 que publica la DIAN. Para otro año, cópiela y
        revísela contra el formulario prescrito para ese año. Los orígenes son sugerencias: ajústelos a su plan de cuentas.
      </Alert>
      {error && <Alert severity="error" sx={{ mb: 2 }}>{mensajeDeError(error)}</Alert>}
      {!isLoading && !error && renglones.length === 0 && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          No hay renglones del {formulario} para {anio}. Elija un año configurado y use «Copiar a otro año».
        </Alert>
      )}
      {renglones.length > 0 && (
        <Card variant="outlined" sx={{ borderRadius: 2, overflowX: 'auto' }}>
          <Table size="small">
            <TableHead>
              <TableRow sx={{ bgcolor: alpha(ERP_COLOR, 0.05), '& th': { fontWeight: 700 } }}>
                <TableCell>Renglón</TableCell><TableCell>Descripción</TableCell><TableCell>Tipo</TableCell>
                <TableCell>Origen o fórmula</TableCell><TableCell />
              </TableRow>
            </TableHead>
            <TableBody>
              {renglones.map(r => (
                <TableRow key={r.id} hover>
                  <TableCell sx={{ fontFamily: 'monospace' }}>{r.renglon}</TableCell>
                  <TableCell>
                    <Typography variant="body2">{r.descripcion}</Typography>
                    {r.seccion && <Typography variant="caption" color="text.secondary">{r.seccion}</Typography>}
                  </TableCell>
                  <TableCell>{r.tipo}</TableCell>
                  <TableCell sx={{ maxWidth: 420 }}>
                    {r.tipo === 'FORMULA' ? <Typography variant="body2" sx={{ fontFamily: 'monospace', wordBreak: 'break-word' }}>{r.formula}</Typography>
                      : r.origen.length ? <Typography variant="body2">{r.origen.map(describirOrigen).join(' + ')}</Typography>
                        : <Chip size="small" color="warning" variant="outlined" label="Sin configurar" />}
                  </TableCell>
                  <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>
                    <IconButton size="small" onClick={() => setEditando(r)}><Edit fontSize="small" /></IconButton>
                    <IconButton size="small" onClick={() => {
                      if (window.confirm(`¿Eliminar el renglón ${r.renglon}?`)) borrar.mutate(r.id)
                    }}><DeleteOutline fontSize="small" /></IconButton>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Card>
      )}
      {editando && <DialogoRenglon renglon={editando} nuevo={!editando.id} cerrar={() => setEditando(null)}
                                   guardar={r => guardar.mutate(r)} guardando={guardar.isPending} />}
      <Dialog open={copiarA != null} onClose={() => setCopiarA(null)} maxWidth="xs" fullWidth>
        <DialogTitle>Copiar los renglones del {formulario} de {anio}</DialogTitle>
        <DialogContent>
          <TextField fullWidth size="small" type="number" label="Al año" value={copiarA ?? ''} sx={{ mt: 1 }}
                     onChange={e => setCopiarA(Number(e.target.value))} />
          <Typography variant="body2" color="text.secondary" mt={1.5}>
            Después revise cada renglón contra el formulario que prescriba la DIAN para ese año.
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button sx={boton} onClick={() => setCopiarA(null)}>Cancelar</Button>
          <Button variant="contained" sx={principal} disabled={!copiarA || copiar.isPending}
                  onClick={() => copiar.mutate(copiarA!)}>Copiar</Button>
        </DialogActions>
      </Dialog>
    </Box>
  )
}
