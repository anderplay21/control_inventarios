/**
 * ERP · Gastos · Compras: lo común a «Facturas de compra» y «Documento soporte».
 *
 * Una factura de compra y un documento soporte son el mismo documento
 * (líneas a cuenta, inventario o recepción; retenciones por concepto; notas;
 * pagos). Cambia quién lo numera: la factura trae el número del proveedor y el
 * documento soporte lo numera la empresa con su resolución DIAN y lleva CUDS.
 * Las reglas viven en el servidor; aquí se muestran sus respuestas y motivos.
 */
import React, { useMemo, useState } from 'react'
import {
  Alert, Autocomplete, Box, Button, Card, Checkbox, Chip, Dialog, DialogActions, DialogContent, DialogTitle,
  Drawer, FormControl, FormControlLabel, Grid, IconButton, InputLabel, LinearProgress, MenuItem, Select, Stack,
  Table, TableBody, TableCell, TableHead, TablePagination, TableRow, TextField, Tooltip, Typography, alpha,
} from '@mui/material'
import { Add, Block, Close, Delete, FilterAltOff, PictureAsPdf, Print, Calculate } from '@mui/icons-material'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate, useSearchParams } from 'react-router-dom'
import toast from 'react-hot-toast'
import { apiClient } from '@/api/client'
import { SelectorCatalogo } from '@/components/catalogo/SelectorCatalogo'
import { COLOR_MODULO, VAR } from '@/config/marca'
import { mensajeDeError } from '@/utils/errorApi'

export const ERP_COLOR = COLOR_MODULO
const APOYO = '/erp/gastos/facturas-compra'
export type TipoDoc = 'FACTURA' | 'DOCUMENTO_SOPORTE'
export const API_DE: Record<TipoDoc, string> = {
  FACTURA: '/erp/gastos/facturas-compra', DOCUMENTO_SOPORTE: '/erp/gastos/documentos-soporte',
}
const hoyISO = () => new Date().toISOString().slice(0, 10)
const r2 = (v: number) => Math.round((v + Number.EPSILON) * 100) / 100
export const plata = (v: number | string | null | undefined, moneda = 'COP') =>
  new Intl.NumberFormat('es-CO', { style: 'currency', currency: moneda || 'COP', minimumFractionDigits: 2 })
    .format(Number(v ?? 0))

/** El motivo del servidor también cuando viene como objeto ({contabilidad} o {mensaje}). */
export function textoError(e: any, respaldo?: string): string {
  const d = e?.response?.data?.detail
  if (d && typeof d === 'object' && !Array.isArray(d)) {
    if (typeof d.contabilidad === 'string') return d.contabilidad
    if (typeof d.mensaje === 'string') return d.mensaje
  }
  return mensajeDeError(e, respaldo)
}

// ── Tipos ─────────────────────────────────────────────────────────────────────
type TipoLinea = 'CUENTA' | 'INVENTARIO' | 'RECEPCION'
type TipoRetencion = 'RETEFUENTE' | 'RETEIVA' | 'RETEICA'
export interface Fila {
  id: number; tipo_documento: TipoDoc; numero_proveedor: string; numero_interno?: string | null
  tercero_id?: number | null; proveedor_nombre: string; proveedor_nit?: string | null
  fecha: string; fecha_vencimiento: string; moneda: string; total: string; neto_pagar: string; saldo: string
  estado: string; vencida: boolean; origen: string; estado_dian?: string | null
}
interface Retencion { tipo: string; nombre: string; concepto?: string | null; base: string; porcentaje: string; valor: string; editada: boolean; asumida: boolean }
interface LineaDet {
  id: number; tipo_linea: TipoLinea; cuenta?: string | null; descripcion: string; cantidad: string
  precio_unitario: string; descuento_pct: string; impuesto?: string | null; impuesto_id?: number | null
  subtotal: string; valor_impuesto: string; total: string; concepto_retencion?: string | null; devuelto: string
}
interface Nota {
  id: number; tipo: 'CREDITO' | 'DEBITO' | 'AJUSTE_DS'; numero_proveedor?: string | null; concepto: string
  motivo?: string | null; fecha: string; total: string; valor_neto: string; valor_aplicado: string
  saldo_a_favor_egreso_id?: number | null; estado: string; cufe?: string | null; comprobante_numero?: string | null
}
interface Detalle extends Fila {
  subtotal: string; total_impuestos: string; retenciones_total: string; centro_costo?: string | null
  concepto?: string | null; notas?: string | null; cufe?: string | null; comprobante_numero?: string | null
  resolucion?: string | null; forma_pago?: string | null; medio_pago?: string | null
  no_obligado_confirmado_por?: string | null; anulada_motivo?: string | null; anulada_por?: string | null
  lineas: LineaDet[]; retenciones: Retencion[]; notas_compra: Nota[]
  pagos: { pago_id: number; fecha: string; monto: string; estado: string; origen: string; egreso_id?: number | null; egreso_numero?: string | null }[]
  adjuntos: { id: number; nombre: string }[]
}
interface Proveedor { id: number; numero_identificacion: string; digito_verificacion?: string | null; razon_social: string }
interface CuentaContable { id: number; codigo: string; nombre: string }
interface Impuesto { id: number; nombre: string; porcentaje: number; activo: boolean }
interface LineaForm {
  tipo_linea: TipoLinea; cuenta: CuentaContable | null; descripcion: string; cantidad: string; precio: string
  descuento: string; impuesto_id: number | ''; concepto: string; centro: number | ''; recepcion_ref: string
  orden_compra_linea_id?: number | null
}
interface RetForm { tipo: TipoRetencion; concepto: string; base: string; porcentaje: string; asumida: boolean; motivo?: string | null }

const LINEA_VACIA: LineaForm = { tipo_linea: 'CUENTA', cuenta: null, descripcion: '', cantidad: '1', precio: '', descuento: '0', impuesto_id: '', concepto: '', centro: '', recepcion_ref: '' }
const TIPOS_LINEA: Record<TipoLinea, string> = { CUENTA: 'Cuenta contable', INVENTARIO: 'Inventario', RECEPCION: 'Recepción por facturar' }
const NOMBRE_RETENCION: Record<TipoRetencion, string> = { RETEFUENTE: 'Retención en la fuente', RETEIVA: 'Retención de IVA', RETEICA: 'Retención de ICA' }
const NOMBRE_NOTA: Record<Nota['tipo'], string> = { CREDITO: 'Nota crédito', DEBITO: 'Nota débito', AJUSTE_DS: 'Nota de ajuste' }
const ESTADOS: Record<string, { texto: string; color: string }> = {
  BORRADOR: { texto: 'Borrador', color: '#64748B' }, EMITIDA: { texto: 'Por pagar', color: '#1D4ED8' },
  PARCIALMENTE_PAGADA: { texto: 'Pago parcial', color: '#B45309' }, PAGADA: { texto: 'Pagada', color: '#16A34A' },
  VENCIDA: { texto: 'Vencida', color: '#DC2626' }, ANULADA: { texto: 'Anulada', color: '#64748B' },
}
const MONEDAS = ['COP', 'USD', 'EUR']

export function ChipEstado({ estado, vencida }: { estado: string; vencida?: boolean }) {
  const e = vencida && estado !== 'PAGADA' && estado !== 'ANULADA' ? ESTADOS.VENCIDA : (ESTADOS[estado] ?? { texto: estado, color: '#64748B' })
  return <Chip size="small" label={e.texto} sx={{ bgcolor: alpha(e.color, 0.12), color: e.color, fontWeight: 600 }} />
}

function Seccion({ titulo, children, accion }: { titulo: string; children: React.ReactNode; accion?: React.ReactNode }) {
  return (
    <Box sx={{ mt: 3 }}>
      <Box sx={{ display: 'flex', alignItems: 'center', mb: 0.5 }}>
        <Typography variant="subtitle2" sx={{ fontWeight: 700 }}>{titulo}</Typography>
        <Box sx={{ ml: 'auto' }}>{accion}</Box>
      </Box>
      {children}
    </Box>
  )
}

// ── Datos de apoyo ────────────────────────────────────────────────────────────
export function usePermisos() {
  const q = useQuery({ queryKey: ['compras-permisos'], staleTime: 300_000,
    queryFn: () => apiClient.get(`${APOYO}/permisos`).then(r => r.data as { registrar: boolean; anular: boolean; asumidas: boolean; recepciones: boolean }) })
  return q.data ?? { registrar: false, anular: false, asumidas: false, recepciones: false }
}
function useApoyo() {
  const centros = useQuery({ queryKey: ['erp-centros-costo'], staleTime: 300_000,
    queryFn: () => apiClient.get('/erp/contabilidad/centros-costo').then(r => r.data as { id: number; codigo: string; nombre: string }[]) })
  const impuestos = useQuery({ queryKey: ['erp-impuestos'], staleTime: 300_000,
    queryFn: () => apiClient.get('/erp/tributacion/impuestos').then(r => (r.data as Impuesto[]).filter(i => i.activo)) })
  const conceptos = useQuery({ queryKey: ['compras-conceptos'], staleTime: 300_000,
    queryFn: () => apiClient.get(`${APOYO}/retenciones/conceptos`).then(r => r.data as { tipo: TipoRetencion; conceptos: string[] }[]) })
  return {
    centros: centros.data ?? [], impuestos: impuestos.data ?? [],
    conceptos: (t: TipoRetencion) => conceptos.data?.find(c => c.tipo === t)?.conceptos ?? [],
  }
}

async function abrirPdf(ruta: string, nombre: string, modo: 'descargar' | 'imprimir') {
  const r = await apiClient.get(ruta, { responseType: 'blob' })
  const url = URL.createObjectURL(new Blob([r.data], { type: 'application/pdf' }))
  if (modo === 'descargar') { const a = document.createElement('a'); a.href = url; a.download = `${nombre}.pdf`; a.click() }
  else { const w = window.open(url); w?.addEventListener('load', () => w.print()) }
  setTimeout(() => URL.revokeObjectURL(url), 60_000)
}

// ── Listado ───────────────────────────────────────────────────────────────────
const FILTROS_VACIOS = { proveedor: '', identificacion: '', numero: '', desde: '', hasta: '', estado: '', vencidas: '' }
type Filtros = typeof FILTROS_VACIOS

export function ListadoCompras({ tipo, onNuevo }: { tipo: TipoDoc; onNuevo?: React.ReactNode }) {
  const [params, setParams] = useSearchParams()
  const [pagina, setPagina] = useState(0)
  const [porPagina, setPorPagina] = useState(25)
  const API = API_DE[tipo]
  const filtros: Filtros = useMemo(() => {
    const f = { ...FILTROS_VACIOS }
    for (const k of Object.keys(f) as (keyof Filtros)[]) f[k] = params.get(k) ?? ''
    return f
  }, [params])
  const hayFiltros = Object.values(filtros).some(Boolean)
  const cambiar = (k: keyof Filtros, v: string) => {
    const p = new URLSearchParams(params); if (v) p.set(k, v); else p.delete(k)
    setParams(p, { replace: true }); setPagina(0)
  }
  const limpiar = () => {
    const p = new URLSearchParams(); if (params.get('doc')) p.set('doc', params.get('doc')!)
    setParams(p, { replace: true }); setPagina(0)
  }
  const detalleId = params.get('doc') ? Number(params.get('doc')) : null
  const abrir = (id: number | null) => {
    const p = new URLSearchParams(params); if (id) p.set('doc', String(id)); else p.delete('doc')
    setParams(p, { replace: true })
  }
  const lista = useQuery({
    queryKey: ['compras', tipo, filtros, pagina, porPagina],
    queryFn: () => apiClient.get(API, { params: {
      proveedor: filtros.proveedor || undefined, identificacion: filtros.identificacion || undefined,
      numero: filtros.numero || undefined, desde: filtros.desde || undefined, hasta: filtros.hasta || undefined,
      estado: filtros.estado || undefined, vencidas: filtros.vencidas === '1' || undefined,
      limite: porPagina, desplazamiento: pagina * porPagina,
    } }).then(r => ({ filas: r.data as Fila[], total: Number(r.headers['x-total-count'] ?? r.data.length) })),
  })
  return (
    <>
      <Card sx={{ borderRadius: '16px', border: '1px solid #E2E8F0', boxShadow: 'none' }}>
        <Grid container spacing={1.5} sx={{ p: 2 }} alignItems="center">
          <Grid item xs={12} sm={6} md={2.5}><TextField size="small" fullWidth label="Proveedor" value={filtros.proveedor} onChange={e => cambiar('proveedor', e.target.value)} /></Grid>
          <Grid item xs={12} sm={6} md={2}><TextField size="small" fullWidth label="Identificación" value={filtros.identificacion} onChange={e => cambiar('identificacion', e.target.value)} /></Grid>
          <Grid item xs={12} sm={6} md={1.5}><TextField size="small" fullWidth label="Número" value={filtros.numero} onChange={e => cambiar('numero', e.target.value)} /></Grid>
          <Grid item xs={6} md={1.5}><TextField size="small" fullWidth type="date" label="Desde" InputLabelProps={{ shrink: true }} value={filtros.desde} onChange={e => cambiar('desde', e.target.value)} /></Grid>
          <Grid item xs={6} md={1.5}><TextField size="small" fullWidth type="date" label="Hasta" InputLabelProps={{ shrink: true }} value={filtros.hasta} onChange={e => cambiar('hasta', e.target.value)} /></Grid>
          <Grid item xs={8} md={1.5}>
            <FormControl size="small" fullWidth>
              <InputLabel id={`f-estado-${tipo}`}>Estado</InputLabel>
              <Select labelId={`f-estado-${tipo}`} label="Estado" value={filtros.estado} onChange={e => cambiar('estado', String(e.target.value))}>
                <MenuItem value="">Todos</MenuItem>
                {['EMITIDA', 'PARCIALMENTE_PAGADA', 'PAGADA', 'ANULADA'].map(k => <MenuItem key={k} value={k}>{ESTADOS[k].texto}</MenuItem>)}
              </Select>
            </FormControl>
          </Grid>
          <Grid item xs={4} md={1}>
            <FormControlLabel label="Vencidas" control={<Checkbox size="small" checked={filtros.vencidas === '1'} onChange={e => cambiar('vencidas', e.target.checked ? '1' : '')} />} />
          </Grid>
          <Grid item xs={12} md="auto">
            <Button size="small" startIcon={<FilterAltOff />} disabled={!hayFiltros} onClick={limpiar}>Limpiar filtros</Button>
          </Grid>
          {onNuevo && <Grid item xs={12} md="auto" sx={{ ml: { md: 'auto' } }}>{onNuevo}</Grid>}
        </Grid>
        {lista.isFetching && <LinearProgress />}
        {lista.isError && <Alert severity="error" sx={{ mx: 2 }}>{textoError(lista.error, 'No se pudo cargar el listado')}</Alert>}
        <Box sx={{ overflowX: 'auto' }}>
          <Table size="small">
            <TableHead><TableRow>
              <TableCell>Número</TableCell><TableCell>Proveedor</TableCell><TableCell>Fecha</TableCell><TableCell>Vence</TableCell>
              <TableCell>Estado</TableCell><TableCell align="right">Total</TableCell><TableCell align="right">Saldo</TableCell>
            </TableRow></TableHead>
            <TableBody>
              {(lista.data?.filas ?? []).map(f => (
                <TableRow key={f.id} hover sx={{ cursor: 'pointer' }} onClick={() => abrir(f.id)} data-prueba="fila-compra">
                  <TableCell sx={{ fontWeight: 600 }}>{f.numero_proveedor}
                    {f.numero_interno && tipo === 'FACTURA' && <Typography variant="caption" sx={{ display: 'block', color: VAR.textoSecundario }}>{f.numero_interno}{f.origen === 'XML' ? ' · XML' : ''}</Typography>}
                  </TableCell>
                  <TableCell>{f.proveedor_nombre}{f.proveedor_nit && <Typography variant="caption" sx={{ display: 'block', color: VAR.textoSecundario }}>{f.proveedor_nit}</Typography>}</TableCell>
                  <TableCell>{f.fecha}</TableCell>
                  <TableCell sx={{ color: f.vencida ? '#DC2626' : undefined }}>{f.fecha_vencimiento}</TableCell>
                  <TableCell><ChipEstado estado={f.estado} vencida={f.vencida} /></TableCell>
                  <TableCell align="right">{plata(f.total, f.moneda)}</TableCell>
                  <TableCell align="right" sx={{ fontWeight: 600 }}>{plata(f.saldo, f.moneda)}</TableCell>
                </TableRow>
              ))}
              {lista.data && lista.data.filas.length === 0 && (
                <TableRow><TableCell colSpan={7} align="center" sx={{ color: VAR.textoSecundario, py: 4 }}>
                  {hayFiltros ? (<Stack alignItems="center" spacing={1}><span>No hay documentos con esos criterios.</span>
                    <Button size="small" startIcon={<FilterAltOff />} onClick={limpiar}>Limpiar filtros</Button></Stack>)
                    : (tipo === 'FACTURA' ? 'Todavía no hay facturas de compra.' : 'Todavía no hay documentos soporte.')}
                </TableCell></TableRow>
              )}
            </TableBody>
          </Table>
        </Box>
        <TablePagination component="div" count={lista.data?.total ?? 0} page={pagina} onPageChange={(_, p) => setPagina(p)}
          rowsPerPage={porPagina} onRowsPerPageChange={e => { setPorPagina(Number(e.target.value)); setPagina(0) }}
          rowsPerPageOptions={[25, 50, 100]} labelRowsPerPage="Por página" />
      </Card>
      {detalleId && <DetalleCompra id={detalleId} tipo={tipo} onClose={() => abrir(null)} />}
    </>
  )
}

// ── Detalle ───────────────────────────────────────────────────────────────────
export function DetalleCompra({ id, tipo, onClose }: { id: number; tipo: TipoDoc; onClose: () => void }) {
  const qc = useQueryClient()
  const navegar = useNavigate()
  const permisos = usePermisos()
  const API = API_DE[tipo]
  const [anular, setAnular] = useState(false)
  const [motivo, setMotivo] = useState('')
  const [nota, setNota] = useState<null | 'CREDITO' | 'DEBITO' | 'AJUSTE_DS'>(null)
  const [anularNota, setAnularNota] = useState<Nota | null>(null)
  const det = useQuery({ queryKey: ['compra', id], queryFn: () => apiClient.get(`${API}/${id}`).then(r => r.data as Detalle) })
  const d = det.data
  const refrescar = () => {
    qc.invalidateQueries({ queryKey: ['compra', id] }); qc.invalidateQueries({ queryKey: ['compras'] })
    qc.invalidateQueries({ queryKey: ['erp-cxp-facturas'] })
  }
  const accion = useMutation({
    mutationFn: ({ ruta, cuerpo }: { ruta: string; cuerpo: unknown }) => apiClient.post(ruta, cuerpo),
    onSuccess: () => { refrescar(); toast.success('Hecho'); setAnular(false); setAnularNota(null); setMotivo('') },
    onError: e => toast.error(textoError(e)),
  })
  const mon = d?.moneda ?? 'COP'
  const soporte = tipo === 'DOCUMENTO_SOPORTE'
  const vigente = d && d.estado !== 'ANULADA'
  const conMovimientos = !!d && (d.pagos.some(p => p.estado === 'PROCESADO') || d.notas_compra.some(n => n.estado === 'VIGENTE'))
  return (
    <Drawer anchor="right" open onClose={onClose} PaperProps={{ sx: { width: { xs: '100%', md: 720 }, bgcolor: VAR.superficie, color: 'text.primary', backgroundImage: 'none' } }}>
      {det.isError && <Alert severity="error" sx={{ m: 2 }}>{textoError(det.error, 'No se pudo cargar el documento')}</Alert>}
      {!d ? (!det.isError && <LinearProgress />) : (
        <Box sx={{ p: 3 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1 }}>
            <Typography variant="h6" sx={{ fontWeight: 700 }}>{soporte ? 'Documento soporte' : 'Factura'} {d.numero_proveedor}</Typography>
            <ChipEstado estado={d.estado} vencida={d.vencida} />
            {soporte && <Chip size="small" label="Por transmitir" variant="outlined" />}
            <IconButton sx={{ ml: 'auto' }} onClick={onClose} aria-label="Cerrar"><Close /></IconButton>
          </Box>
          <Typography variant="body2" sx={{ color: VAR.textoSecundario }}>
            {d.proveedor_nombre}{d.proveedor_nit ? ` · ${d.proveedor_nit}` : ''} · {d.fecha} · vence {d.fecha_vencimiento}
            {d.numero_interno ? ` · ${d.numero_interno}` : ''}{d.origen === 'XML' ? ' · importada de XML' : ''}
          </Typography>
          {d.estado === 'ANULADA' && <Alert severity="warning" sx={{ mt: 1 }}>Anulada por {d.anulada_por}: {d.anulada_motivo}</Alert>}
          {d.no_obligado_confirmado_por && <Alert severity="info" sx={{ mt: 1 }}>{d.no_obligado_confirmado_por} confirmó que el proveedor no está obligado a facturar.</Alert>}

          <Stack direction="row" spacing={1} useFlexGap flexWrap="wrap" sx={{ my: 2 }}>
            <Button size="small" variant="outlined" startIcon={<Print />} onClick={() => abrirPdf(`${API}/${id}/pdf`, d.numero_proveedor, 'imprimir')}>Imprimir</Button>
            <Button size="small" variant="outlined" startIcon={<PictureAsPdf />} onClick={() => abrirPdf(`${API}/${id}/pdf`, d.numero_proveedor, 'descargar')}>PDF</Button>
            {permisos.registrar && vigente && !soporte && <>
              <Button size="small" variant="outlined" onClick={() => setNota('CREDITO')} data-prueba="nota-credito">Nota crédito</Button>
              <Button size="small" variant="outlined" onClick={() => setNota('DEBITO')}>Nota débito</Button>
            </>}
            {permisos.registrar && vigente && soporte && <Button size="small" variant="outlined" onClick={() => setNota('AJUSTE_DS')}>Nota de ajuste</Button>}
            {permisos.anular && vigente && (
              <Tooltip title={conMovimientos ? 'Tiene pagos o notas vigentes: anúlelos primero.' : ''}><span>
                <Button size="small" variant="outlined" color="warning" startIcon={<Block />} disabled={conMovimientos} onClick={() => setAnular(true)}>Anular</Button>
              </span></Tooltip>
            )}
          </Stack>

          <Grid container spacing={1}>
            {([['Centro de costo', d.centro_costo], ['Forma de pago', d.forma_pago], ['Medio de pago', d.medio_pago],
              ['Comprobante contable', d.comprobante_numero], ['Resolución', d.resolucion],
              [soporte ? 'CUDS' : 'CUFE', d.cufe], ['Concepto', d.concepto]] as const).filter(([, v]) => v).map(([t, v]) => (
              <Grid item xs={t === 'CUDS' || t === 'CUFE' || t === 'Resolución' ? 12 : 6} key={t}>
                <Typography variant="caption" sx={{ color: VAR.textoSecundario }}>{t}</Typography>
                <Typography variant="body2" sx={{ wordBreak: 'break-all' }}>{v}</Typography>
              </Grid>
            ))}
          </Grid>

          <Seccion titulo="Líneas">
            <Box sx={{ overflowX: 'auto' }}><Table size="small">
              <TableHead><TableRow><TableCell>Descripción</TableCell><TableCell>Cuenta</TableCell><TableCell align="right">Cant.</TableCell>
                <TableCell align="right">Subtotal</TableCell><TableCell align="right">Impuesto</TableCell></TableRow></TableHead>
              <TableBody>{d.lineas.map(l => (
                <TableRow key={l.id}>
                  <TableCell>{l.descripcion}<Typography variant="caption" sx={{ display: 'block', color: VAR.textoSecundario }}>{TIPOS_LINEA[l.tipo_linea]}{l.concepto_retencion ? ` · ${l.concepto_retencion}` : ''}</Typography></TableCell>
                  <TableCell>{l.cuenta ?? '—'}</TableCell>
                  <TableCell align="right">{Number(l.cantidad)}{Number(l.devuelto) ? <Typography variant="caption" sx={{ display: 'block', color: VAR.alertaTexto }}>devuelto {Number(l.devuelto)}</Typography> : null}</TableCell>
                  <TableCell align="right">{plata(l.subtotal, mon)}</TableCell>
                  <TableCell align="right">{Number(l.valor_impuesto) ? plata(l.valor_impuesto, mon) : '—'}</TableCell>
                </TableRow>))}</TableBody>
            </Table></Box>
          </Seccion>
          {d.retenciones.length > 0 && <Seccion titulo="Retenciones">
            <Table size="small"><TableBody>{d.retenciones.map((r, i) => (
              <TableRow key={i}><TableCell>{r.nombre}{r.concepto ? ` · ${r.concepto}` : ''}{r.asumida && <Chip size="small" label="Asumida" sx={{ ml: 1 }} />}</TableCell>
                <TableCell align="right">{Number(r.porcentaje)} %</TableCell>
                <TableCell align="right">{plata(r.valor, mon)}{r.editada && <Typography variant="caption" color="warning.main"> (editada)</Typography>}</TableCell></TableRow>))}
            </TableBody></Table>
          </Seccion>}
          <Box sx={{ mt: 2, ml: 'auto', maxWidth: 340 }}>
            {([['Subtotal', d.subtotal], ['Impuestos', d.total_impuestos], ['Retenciones', -Number(d.retenciones_total)], ['Neto a pagar', d.neto_pagar], ['Saldo', d.saldo]] as const)
              .filter(([t, v]) => (t !== 'Impuestos' && t !== 'Retenciones') || Number(v) !== 0).map(([t, v]) => (
                <Box key={t} sx={{ display: 'flex', justifyContent: 'space-between', fontWeight: t === 'Saldo' ? 700 : 400 }}><span>{t}</span><span>{plata(v, mon)}</span></Box>))}
          </Box>

          {d.notas_compra.length > 0 && <Seccion titulo="Notas">
            <Table size="small"><TableBody>{d.notas_compra.map(n => (
              <TableRow key={n.id} sx={{ textDecoration: n.estado === 'ANULADA' ? 'line-through' : undefined }}>
                <TableCell>{NOMBRE_NOTA[n.tipo]} {n.numero_proveedor}<Typography variant="caption" sx={{ display: 'block', color: VAR.textoSecundario }}>{n.fecha} · {n.comprobante_numero}{n.motivo ? ` · ${n.motivo}` : ''}</Typography></TableCell>
                <TableCell align="right">{n.tipo === 'DEBITO' ? '+' : '−'}{plata(n.valor_neto, mon)}
                  {n.saldo_a_favor_egreso_id && <Typography variant="caption" sx={{ display: 'block', color: VAR.alertaTexto }}>saldo a favor {plata(Number(n.valor_neto) - Number(n.valor_aplicado), mon)}</Typography>}</TableCell>
                <TableCell>
                  {soporte && n.tipo === 'AJUSTE_DS' && <IconButton size="small" aria-label="PDF de la nota" onClick={() => abrirPdf(`${API}/${id}/pdf?nota_id=${n.id}`, n.numero_proveedor ?? 'nota', 'descargar')}><PictureAsPdf fontSize="small" /></IconButton>}
                  {permisos.registrar && n.estado === 'VIGENTE' && <Button size="small" color="warning" onClick={() => setAnularNota(n)}>Anular</Button>}
                </TableCell>
              </TableRow>))}</TableBody></Table>
          </Seccion>}
          <Seccion titulo="Pagos">
            {d.pagos.length === 0 ? <Typography variant="body2" sx={{ color: VAR.textoSecundario }}>Sin pagos. Se pagan desde Gastos · Pagos.</Typography> : (
              <Table size="small"><TableBody>{d.pagos.map(p => (
                <TableRow key={p.pago_id} sx={{ textDecoration: p.estado === 'ANULADO' ? 'line-through' : undefined }}>
                  <TableCell>{p.fecha}</TableCell>
                  <TableCell>{p.egreso_id ? <Box component="a" href={`/erp/gastos/pagos?egreso=${p.egreso_id}`} sx={{ color: ERP_COLOR, fontWeight: 600 }}
                    onClick={(e: React.MouseEvent) => { e.preventDefault(); navegar(`/erp/gastos/pagos?egreso=${p.egreso_id}`) }}>{p.egreso_numero}</Box> : p.egreso_numero}</TableCell>
                  <TableCell>{p.origen === 'ANTICIPO' ? 'Anticipo aplicado' : 'Egreso'}</TableCell>
                  <TableCell align="right">{plata(p.monto, mon)}</TableCell>
                </TableRow>))}</TableBody></Table>)}
          </Seccion>
          {d.adjuntos.length > 0 && <Seccion titulo="Adjuntos">
            {d.adjuntos.map(a => <Button key={a.id} size="small" onClick={async () => {
              const r = await apiClient.get(`${APOYO}/${id}/adjuntos/${a.id}`, { responseType: 'blob' })
              const url = URL.createObjectURL(r.data); const el = document.createElement('a'); el.href = url; el.download = a.nombre; el.click()
            }}>{a.nombre}</Button>)}
          </Seccion>}
          {d.notas && <Seccion titulo="Notas internas"><Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{d.notas}</Typography></Seccion>}
        </Box>
      )}

      {d && anular && (
        <Dialog open onClose={() => setAnular(false)} maxWidth="xs" fullWidth aria-labelledby="t-anular">
          <DialogTitle id="t-anular">Anular {soporte ? 'documento soporte' : 'factura'} {d.numero_proveedor}</DialogTitle>
          <DialogContent>
            <Alert severity="warning" sx={{ mb: 2 }}>Se reversa el asiento y se libera el número del proveedor. No se puede deshacer.</Alert>
            <TextField fullWidth multiline minRows={2} required label="Motivo" value={motivo} onChange={e => setMotivo(e.target.value)} />
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setAnular(false)}>Cancelar</Button>
            <Button variant="contained" color="warning" disabled={!motivo.trim() || accion.isPending}
              onClick={() => accion.mutate({ ruta: `${API}/${id}/anular`, cuerpo: { motivo: motivo.trim() } })}>Anular</Button>
          </DialogActions>
        </Dialog>
      )}
      {anularNota && (
        <Dialog open onClose={() => setAnularNota(null)} maxWidth="xs" fullWidth aria-labelledby="t-anular-nota">
          <DialogTitle id="t-anular-nota">Anular {NOMBRE_NOTA[anularNota.tipo].toLowerCase()} {anularNota.numero_proveedor}</DialogTitle>
          <DialogContent>
            <TextField fullWidth multiline minRows={2} required label="Motivo" value={motivo} onChange={e => setMotivo(e.target.value)} sx={{ mt: 1 }} />
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setAnularNota(null)}>Cancelar</Button>
            <Button variant="contained" color="warning" disabled={!motivo.trim() || accion.isPending}
              onClick={() => accion.mutate({ ruta: `${APOYO}/notas/${anularNota.id}/anular`, cuerpo: { motivo: motivo.trim() } })}>Anular</Button>
          </DialogActions>
        </Dialog>
      )}
      {d && nota && <DialogoNota detalle={d} tipo={nota} api={API} onClose={() => setNota(null)} onGuardado={() => { setNota(null); refrescar() }} />}
    </Drawer>
  )
}

function DialogoNota({ detalle, tipo, api, onClose, onGuardado }: {
  detalle: Detalle; tipo: 'CREDITO' | 'DEBITO' | 'AJUSTE_DS'; api: string; onClose: () => void; onGuardado: () => void
}) {
  const { impuestos } = useApoyo()
  const [numero, setNumero] = useState('')
  const [fecha, setFecha] = useState(hoyISO())
  const [concepto, setConcepto] = useState(tipo === 'DEBITO' ? 'AJUSTE_PRECIO' : 'DEVOLUCION')
  const [motivo, setMotivo] = useState('')
  const [cantidades, setCantidades] = useState<Record<number, string>>({})
  const [precios, setPrecios] = useState<Record<number, string>>({})
  const [extra, setExtra] = useState<LineaForm>({ ...LINEA_VACIA })
  const [buscarCuenta, setBuscarCuenta] = useState('')
  const [error, setError] = useState<string | null>(null)
  const cuentas = useQuery({ queryKey: ['compras-cuentas', buscarCuenta], staleTime: 60_000, enabled: tipo === 'DEBITO',
    queryFn: () => apiClient.get(`${APOYO}/cuentas-contables`, { params: { buscar: buscarCuenta } }).then(r => r.data as CuentaContable[]) })
  const credito = tipo !== 'DEBITO'
  const lineas = credito
    ? detalle.lineas.filter(l => Number(cantidades[l.id] || 0) > 0).map(l => ({
      linea_factura_id: l.id, cantidad: cantidades[l.id], precio_unitario: precios[l.id] || undefined }))
    : (extra.cuenta && Number(extra.precio) > 0 ? [{ cuenta_id: extra.cuenta.id, descripcion: extra.descripcion || null, cantidad: extra.cantidad || 1,
      precio_unitario: extra.precio, impuesto_id: extra.impuesto_id || null }] : [])
  const guardar = useMutation({
    mutationFn: () => { setError(null); return apiClient.post(tipo === 'AJUSTE_DS' ? `${api}/${detalle.id}/nota-ajuste` : `${api}/${detalle.id}/notas`, {
      tipo: tipo === 'AJUSTE_DS' ? 'CREDITO' : tipo, numero_proveedor: numero, concepto, motivo: motivo || null, fecha, lineas }) },
    onSuccess: () => { toast.success(`${NOMBRE_NOTA[tipo]} registrada`); onGuardado() },
    onError: e => setError(textoError(e, 'No se pudo registrar la nota')),
  })
  const listo = lineas.length > 0 && (tipo === 'AJUSTE_DS' ? !!motivo.trim() : !!numero.trim())
  return (
    <Dialog open onClose={onClose} maxWidth="md" fullWidth aria-labelledby="t-nota">
      <DialogTitle id="t-nota">{NOMBRE_NOTA[tipo]} {tipo === 'AJUSTE_DS' ? 'al documento soporte' : 'a la factura'} {detalle.numero_proveedor}</DialogTitle>
      <DialogContent dividers>
        <Grid container spacing={2} sx={{ mb: 2 }}>
          {tipo !== 'AJUSTE_DS' && <Grid item xs={12} md={4}><TextField fullWidth required label="Número de la nota del proveedor" value={numero} onChange={e => setNumero(e.target.value)} /></Grid>}
          <Grid item xs={6} md={3}><TextField fullWidth type="date" label="Fecha" InputLabelProps={{ shrink: true }} value={fecha} onChange={e => setFecha(e.target.value)} /></Grid>
          <Grid item xs={6} md={3}>
            <FormControl fullWidth><InputLabel id="nota-concepto">Concepto</InputLabel>
              <Select labelId="nota-concepto" label="Concepto" value={concepto} onChange={e => setConcepto(String(e.target.value))}>
                {[['DEVOLUCION', 'Devolución'], ['DESCUENTO', 'Descuento'], ['AJUSTE_PRECIO', 'Ajuste de precio'], ['OTRO', 'Otro']].map(([k, t]) => <MenuItem key={k} value={k}>{t}</MenuItem>)}
              </Select></FormControl>
          </Grid>
          <Grid item xs={12}><TextField fullWidth required={tipo === 'AJUSTE_DS'} label="Motivo" value={motivo} onChange={e => setMotivo(e.target.value)} /></Grid>
        </Grid>
        {credito ? (
          <Table size="small">
            <TableHead><TableRow><TableCell>Línea</TableCell><TableCell align="right">Facturado</TableCell><TableCell align="right">Devuelto</TableCell>
              <TableCell align="right" sx={{ minWidth: 120 }}>Cantidad</TableCell><TableCell align="right" sx={{ minWidth: 140 }}>Valor unit.</TableCell></TableRow></TableHead>
            <TableBody>{detalle.lineas.map(l => {
              const max = Number(l.cantidad) - Number(l.devuelto)
              const excede = Number(cantidades[l.id] || 0) > max
              return (
                <TableRow key={l.id}>
                  <TableCell>{l.descripcion}</TableCell><TableCell align="right">{Number(l.cantidad)}</TableCell><TableCell align="right">{Number(l.devuelto)}</TableCell>
                  <TableCell align="right"><TextField size="small" type="number" value={cantidades[l.id] ?? ''} error={excede} helperText={excede ? `Máximo ${max}` : ''}
                    onChange={e => setCantidades(p => ({ ...p, [l.id]: e.target.value }))} inputProps={{ min: 0 }} sx={{ width: 110 }} /></TableCell>
                  <TableCell align="right"><TextField size="small" type="number" placeholder={String(Number(l.precio_unitario))} value={precios[l.id] ?? ''}
                    onChange={e => setPrecios(p => ({ ...p, [l.id]: e.target.value }))} sx={{ width: 130 }} /></TableCell>
                </TableRow>)
            })}</TableBody>
          </Table>
        ) : (
          <Grid container spacing={1}>
            <Grid item xs={12} md={4}>
              <Autocomplete options={cuentas.data ?? []} value={extra.cuenta} onChange={(_, v) => setExtra(p => ({ ...p, cuenta: v }))}
                onInputChange={(_, v, m) => m === 'input' && setBuscarCuenta(v)} getOptionLabel={c => `${c.codigo} · ${c.nombre}`}
                isOptionEqualToValue={(a, b) => a.id === b.id} filterOptions={x => x}
                renderInput={p => <TextField {...p} size="small" required label="Cuenta contable" />} />
            </Grid>
            <Grid item xs={12} md={3}><TextField size="small" fullWidth label="Descripción" value={extra.descripcion} onChange={e => setExtra(p => ({ ...p, descripcion: e.target.value }))} /></Grid>
            <Grid item xs={6} md={2}><TextField size="small" fullWidth type="number" label="Valor" value={extra.precio} onChange={e => setExtra(p => ({ ...p, precio: e.target.value }))} /></Grid>
            <Grid item xs={6} md={3}>
              <FormControl size="small" fullWidth><InputLabel id="nd-iva">Impuesto</InputLabel>
                <Select labelId="nd-iva" label="Impuesto" value={extra.impuesto_id} onChange={e => setExtra(p => ({ ...p, impuesto_id: e.target.value as number | '' }))}>
                  <MenuItem value="">Sin impuesto</MenuItem>{impuestos.map(t => <MenuItem key={t.id} value={t.id}>{t.nombre}</MenuItem>)}
                </Select></FormControl>
            </Grid>
          </Grid>
        )}
        {credito && <Typography variant="caption" sx={{ color: VAR.textoSecundario, display: 'block', mt: 1 }}>
          Las retenciones de la factura se reversan en proporción. Si la factura ya está pagada, lo que exceda su saldo queda a favor del proveedor.</Typography>}
      </DialogContent>
      <DialogActions>
        {error && <Alert severity="error" sx={{ mr: 'auto', flex: 1 }} onClose={() => setError(null)}>{error}</Alert>}
        <Button onClick={onClose}>Cancelar</Button>
        <Button variant="contained" disabled={!listo || guardar.isPending} onClick={() => guardar.mutate()} sx={{ bgcolor: ERP_COLOR }}>Registrar</Button>
      </DialogActions>
    </Dialog>
  )
}

// ── Formulario ────────────────────────────────────────────────────────────────
export function FormularioCompra({ tipo, onClose, onGuardado }: { tipo: TipoDoc; onClose: () => void; onGuardado: (id: number) => void }) {
  const qc = useQueryClient()
  const permisos = usePermisos()
  const { centros, impuestos, conceptos } = useApoyo()
  const soporte = tipo === 'DOCUMENTO_SOPORTE'
  const [proveedor, setProveedor] = useState<Proveedor | null>(null)
  const [buscarProveedor, setBuscarProveedor] = useState('')
  const [numero, setNumero] = useState('')
  const [fecha, setFecha] = useState(hoyISO())
  const [vence, setVence] = useState('')
  const [moneda, setMoneda] = useState('COP')
  const [centro, setCentro] = useState<number | ''>('')
  const [oc, setOc] = useState<number | ''>('')
  const [forma, setForma] = useState('')
  const [medio, setMedio] = useState('')
  const [notas, setNotas] = useState('')
  const [lineas, setLineas] = useState<LineaForm[]>([{ ...LINEA_VACIA }])
  const [retenciones, setRetenciones] = useState<RetForm[] | null>(null)
  const [buscarCuenta, setBuscarCuenta] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [confirmar, setConfirmar] = useState<string | null>(null)

  const proveedores = useQuery({ queryKey: ['compras-proveedores', buscarProveedor], staleTime: 30_000,
    queryFn: () => apiClient.get(`${APOYO}/proveedores`, { params: { buscar: buscarProveedor } }).then(r => r.data as Proveedor[]) })
  const cuentas = useQuery({ queryKey: ['compras-cuentas', buscarCuenta], staleTime: 60_000,
    queryFn: () => apiClient.get(`${APOYO}/cuentas-contables`, { params: { buscar: buscarCuenta } }).then(r => r.data as CuentaContable[]) })
  const ordenes = useQuery({ queryKey: ['compras-ordenes', proveedor?.id], enabled: !!proveedor && !soporte,
    queryFn: () => apiClient.get(`${APOYO}/ordenes`, { params: { tercero_id: proveedor!.id } }).then(r => r.data as { id: number; numero: string; fecha: string; total: string }[]) })

  const tarifa = (id: number | '') => Number(impuestos.find(i => i.id === id)?.porcentaje ?? 0)
  const subtotalDe = (l: LineaForm) => r2(Number(l.cantidad || 0) * Number(l.precio || 0) * (1 - Number(l.descuento || 0) / 100))
  const subtotal = r2(lineas.reduce((s, l) => s + subtotalDe(l), 0))
  const impuesto = r2(lineas.reduce((s, l) => s + r2(subtotalDe(l) * tarifa(l.impuesto_id) / 100), 0))
  const valorRet = (r: RetForm) => r2(Number(r.base || 0) * Number(r.porcentaje || 0) / 100)
  const totalRet = r2((retenciones ?? []).filter(r => !r.asumida).reduce((s, r) => s + valorRet(r), 0))
  const neto = r2(subtotal + impuesto - totalRet)
  const cambiarLinea = (i: number, c: Partial<LineaForm>) => { setLineas(p => p.map((x, j) => j === i ? { ...x, ...c } : x)) }

  const cuerpoLineas = () => lineas.filter(l => l.cuenta || Number(l.precio) > 0 || l.recepcion_ref).map(l => ({
    tipo_linea: l.tipo_linea, cuenta_id: l.cuenta?.id ?? null, descripcion: l.descripcion, cantidad: l.cantidad || 1,
    precio_unitario: l.precio || 0, descuento_pct: l.descuento || 0, impuesto_id: l.impuesto_id || null,
    concepto_retencion: l.concepto || null, centro_costo_id: l.centro || null,
    recepcion_ref: l.tipo_linea === 'RECEPCION' && l.recepcion_ref ? Number(l.recepcion_ref) : null,
    orden_compra_linea_id: l.orden_compra_linea_id ?? null,
  }))
  const sugerir = async () => {
    try {
      const r = (await apiClient.post(`${APOYO}/retenciones/sugeridas`, { tercero_id: proveedor?.id, fecha, lineas: cuerpoLineas() })).data
      setRetenciones((r.retenciones as any[]).map(s => ({ tipo: s.tipo, concepto: s.concepto, base: s.base, porcentaje: String(Number(s.porcentaje)), asumida: false, motivo: s.motivo })))
    } catch (e) { toast.error(textoError(e)) }
  }
  const traerOrden = async (id: number) => {
    setOc(id)
    try {
      const r = (await apiClient.get(`${APOYO}/ordenes/${id}/pendiente`)).data
      setLineas((r.lineas as any[]).map(l => ({ ...LINEA_VACIA, tipo_linea: l.tipo_linea, descripcion: l.descripcion, cantidad: String(Number(l.cantidad)),
        precio: String(Number(l.precio_unitario)), descuento: String(Number(l.descuento_pct)), impuesto_id: l.impuesto_id ?? '',
        cuenta: null, orden_compra_linea_id: l.orden_compra_linea_id })))
      if (r.centro_costo_id) setCentro(r.centro_costo_id)
      toast('Revise la cuenta de cada línea antes de guardar.')
    } catch (e) { toast.error(textoError(e)) }
  }

  const guardar = useMutation({
    mutationFn: (confirmado: boolean) => {
      setError(null)
      const comun = { tercero_id: proveedor?.id ?? null, fecha, fecha_vencimiento: vence || null, moneda, centro_costo_id: centro || null,
        notas: notas || null, lineas: cuerpoLineas(),
        retenciones: retenciones === null ? null : retenciones.map(r => ({ tipo: r.tipo, concepto: r.concepto || null, base: r.base || null,
          porcentaje: r.porcentaje === '' ? null : r.porcentaje, asumida: r.asumida })) }
      return soporte
        ? apiClient.post(API_DE.DOCUMENTO_SOPORTE, { ...comun, forma_pago: forma || null, medio_pago: medio || null, confirmar_no_obligado: confirmado })
        : apiClient.post(API_DE.FACTURA, { ...comun, numero_proveedor: numero, orden_compra_id: oc || null })
    },
    onSuccess: r => {
      setConfirmar(null)
      toast.success(`${soporte ? 'Documento soporte' : 'Factura'} ${r.data.numero_proveedor} registrado`)
      qc.invalidateQueries({ queryKey: ['compras'] }); qc.invalidateQueries({ queryKey: ['erp-cxp-facturas'] })
      onGuardado(r.data.id)
    },
    onError: (e: any) => {
      const d = e?.response?.data?.detail
      if (e?.response?.status === 409 && d?.requiere_confirmacion) { setConfirmar(d.mensaje); return }
      setConfirmar(null); setError(textoError(e, 'No se pudo guardar'))
    },
  })
  const lineasInvalidas = lineas.some(l => (l.tipo_linea === 'CUENTA' && Number(l.precio) > 0 && !l.cuenta) || (l.tipo_linea === 'RECEPCION' && !l.recepcion_ref))
  const listo = !!proveedor && (soporte || !!numero.trim()) && !!fecha && subtotal > 0 && neto > 0 && !lineasInvalidas

  return (
    <Dialog open onClose={onClose} fullScreen aria-labelledby="t-compra">
      <DialogTitle id="t-compra" sx={{ display: 'flex', alignItems: 'center' }}>
        {soporte ? 'Nuevo documento soporte' : 'Nueva factura de compra'}
        <IconButton sx={{ ml: 'auto' }} onClick={onClose} aria-label="Cerrar"><Close /></IconButton>
      </DialogTitle>
      <DialogContent dividers>
        <Box sx={{ maxWidth: 1250, mx: 'auto' }}>
          {soporte && <Alert severity="info" sx={{ mb: 2 }}>Para compras a personas que no están obligadas a facturar. La empresa lo numera con su resolución DIAN y queda «Por transmitir».</Alert>}
          <Grid container spacing={2}>
            <Grid item xs={12} md={5}>
              <Autocomplete options={proveedores.data ?? []} value={proveedor} onChange={(_, v) => { setProveedor(v); setOc('') }}
                onInputChange={(_, v, m) => m === 'input' && setBuscarProveedor(v)}
                getOptionLabel={c => `${c.razon_social} · ${c.numero_identificacion}${c.digito_verificacion ? `-${c.digito_verificacion}` : ''}`}
                isOptionEqualToValue={(a, b) => a.id === b.id} filterOptions={x => x} noOptionsText="Sin coincidencias. Regístrelo en Terceros."
                renderInput={p => <TextField {...p} required label={soporte ? 'Vendedor (no obligado a facturar)' : 'Proveedor'} />} />
            </Grid>
            {!soporte && <Grid item xs={12} md={3}><TextField fullWidth required label="Número de la factura del proveedor" value={numero} onChange={e => setNumero(e.target.value)} /></Grid>}
            <Grid item xs={6} md={2}><TextField fullWidth required type="date" label="Fecha" InputLabelProps={{ shrink: true }} value={fecha} onChange={e => setFecha(e.target.value)} /></Grid>
            <Grid item xs={6} md={2}><TextField fullWidth type="date" label="Vence" InputLabelProps={{ shrink: true }} value={vence} onChange={e => setVence(e.target.value)} helperText="Vacío: días de crédito" /></Grid>
            <Grid item xs={6} md={2}>
              <FormControl fullWidth><InputLabel id="c-moneda">Moneda</InputLabel>
                <Select labelId="c-moneda" label="Moneda" value={moneda} onChange={e => setMoneda(String(e.target.value))}>{MONEDAS.map(m => <MenuItem key={m} value={m}>{m}</MenuItem>)}</Select></FormControl>
            </Grid>
            <Grid item xs={6} md={3}>
              <FormControl fullWidth><InputLabel id="c-centro">Centro de costo</InputLabel>
                <Select labelId="c-centro" label="Centro de costo" value={centro} onChange={e => setCentro(e.target.value as number)}>
                  <MenuItem value="">Ninguno</MenuItem>{centros.map(c => <MenuItem key={c.id} value={c.id}>{c.codigo} · {c.nombre}</MenuItem>)}</Select></FormControl>
            </Grid>
            {!soporte && proveedor && (ordenes.data ?? []).length > 0 && (
              <Grid item xs={12} md={4}>
                <FormControl fullWidth><InputLabel id="c-oc">Traer desde orden de compra</InputLabel>
                  <Select labelId="c-oc" label="Traer desde orden de compra" value={oc} onChange={e => traerOrden(Number(e.target.value))}>
                    {(ordenes.data ?? []).map(o => <MenuItem key={o.id} value={o.id}>{o.numero} · {o.fecha} · {plata(o.total)}</MenuItem>)}</Select></FormControl>
              </Grid>
            )}
            {soporte && <>
              <Grid item xs={12} md={3}><SelectorCatalogo modulo="ERP" tipo="FORMA_PAGO" label="Forma de pago" valor={forma} onChange={v => setForma(v)} /></Grid>
              <Grid item xs={12} md={3}><SelectorCatalogo modulo="ERP" tipo="MEDIO_PAGO" label="Medio de pago" valor={medio} onChange={v => setMedio(v)} /></Grid>
            </>}
          </Grid>

          <Seccion titulo="Líneas">
            {lineas.map((l, i) => (
              <Grid container spacing={1} key={i} sx={{ mb: 1 }} alignItems="center">
                <Grid item xs={6} md={1.5}>
                  <FormControl size="small" fullWidth><InputLabel id={`tl-${i}`}>Tipo</InputLabel>
                    <Select labelId={`tl-${i}`} label="Tipo" value={l.tipo_linea} onChange={e => cambiarLinea(i, { tipo_linea: e.target.value as TipoLinea })}>
                      {(Object.keys(TIPOS_LINEA) as TipoLinea[]).filter(t => t !== 'RECEPCION' || (permisos.recepciones && !soporte)).map(t => <MenuItem key={t} value={t}>{TIPOS_LINEA[t]}</MenuItem>)}
                    </Select></FormControl>
                </Grid>
                <Grid item xs={6} md={2.2}>
                  {l.tipo_linea === 'RECEPCION'
                    ? <TextField size="small" fullWidth required label="N.º de recepción (id)" value={l.recepcion_ref} onChange={e => cambiarLinea(i, { recepcion_ref: e.target.value })} />
                    : <Autocomplete options={cuentas.data ?? []} value={l.cuenta} onChange={(_, v) => cambiarLinea(i, { cuenta: v })}
                      onInputChange={(_, v, m) => m === 'input' && setBuscarCuenta(v)} getOptionLabel={c => `${c.codigo} · ${c.nombre}`}
                      isOptionEqualToValue={(a, b) => a.id === b.id} filterOptions={x => x}
                      renderInput={p => <TextField {...p} size="small" required={l.tipo_linea === 'CUENTA'} label={l.tipo_linea === 'INVENTARIO' ? 'Cuenta (vacía: inventario)' : 'Cuenta'} />} />}
                </Grid>
                <Grid item xs={12} md={2}><TextField size="small" fullWidth label="Descripción" value={l.descripcion} onChange={e => cambiarLinea(i, { descripcion: e.target.value })} /></Grid>
                <Grid item xs={3} md={0.8}><TextField size="small" fullWidth type="number" label="Cant." value={l.cantidad} onChange={e => cambiarLinea(i, { cantidad: e.target.value })} /></Grid>
                <Grid item xs={5} md={1.3}><TextField size="small" fullWidth type="number" label="Precio" value={l.precio} onChange={e => cambiarLinea(i, { precio: e.target.value })} /></Grid>
                <Grid item xs={4} md={0.8}><TextField size="small" fullWidth type="number" label="Desc.%" value={l.descuento} onChange={e => cambiarLinea(i, { descuento: e.target.value })} /></Grid>
                <Grid item xs={6} md={1.2}>
                  <FormControl size="small" fullWidth><InputLabel id={`im-${i}`}>Impuesto</InputLabel>
                    <Select labelId={`im-${i}`} label="Impuesto" value={l.impuesto_id} onChange={e => cambiarLinea(i, { impuesto_id: e.target.value as number | '' })}>
                      <MenuItem value="">Sin impuesto</MenuItem>{impuestos.map(t => <MenuItem key={t.id} value={t.id}>{t.nombre}</MenuItem>)}</Select></FormControl>
                </Grid>
                <Grid item xs={6} md={1.4}>
                  <FormControl size="small" fullWidth><InputLabel id={`cr-${i}`}>Concepto ReteFuente</InputLabel>
                    <Select labelId={`cr-${i}`} label="Concepto ReteFuente" value={l.concepto} onChange={e => cambiarLinea(i, { concepto: String(e.target.value) })}>
                      <MenuItem value="">Sin retención</MenuItem>{conceptos('RETEFUENTE').map(c => <MenuItem key={c} value={c}>{c}</MenuItem>)}</Select></FormControl>
                </Grid>
                <Grid item xs={10} md={0.5}>
                  <IconButton aria-label="Quitar línea" disabled={lineas.length === 1} onClick={() => setLineas(p => p.filter((_, j) => j !== i))}><Delete /></IconButton>
                </Grid>
              </Grid>
            ))}
            <Button size="small" startIcon={<Add />} onClick={() => setLineas(p => [...p, { ...LINEA_VACIA }])}>Agregar línea</Button>
          </Seccion>

          <Seccion titulo="Retenciones" accion={<Button size="small" startIcon={<Calculate />} disabled={!proveedor || subtotal <= 0} onClick={sugerir}>Calcular sugeridas</Button>}>
            {retenciones === null
              ? <Typography variant="body2" sx={{ color: VAR.textoSecundario }}>Se calculan al guardar con las reglas vigentes (por concepto de cada línea). Use «Calcular sugeridas» para verlas y editarlas.</Typography>
              : <>
                {retenciones.length === 0 && <Typography variant="body2" sx={{ color: VAR.textoSecundario }}>Sin retenciones.</Typography>}
                {retenciones.map((r, i) => (
                  <Grid container spacing={1} key={i} sx={{ mb: 1 }} alignItems="center">
                    <Grid item xs={12} md={2.5}>
                      <FormControl size="small" fullWidth><InputLabel id={`rt-${i}`}>Tipo</InputLabel>
                        <Select labelId={`rt-${i}`} label="Tipo" value={r.tipo} onChange={e => setRetenciones(p => p!.map((x, j) => j === i ? { ...x, tipo: e.target.value as TipoRetencion, concepto: '' } : x))}>
                          {(Object.keys(NOMBRE_RETENCION) as TipoRetencion[]).map(t => <MenuItem key={t} value={t}>{NOMBRE_RETENCION[t]}</MenuItem>)}</Select></FormControl>
                    </Grid>
                    <Grid item xs={12} md={3}>
                      <FormControl size="small" fullWidth><InputLabel id={`rc-${i}`}>Concepto</InputLabel>
                        <Select labelId={`rc-${i}`} label="Concepto" value={r.concepto} onChange={e => setRetenciones(p => p!.map((x, j) => j === i ? { ...x, concepto: String(e.target.value) } : x))}>
                          {conceptos(r.tipo).map(c => <MenuItem key={c} value={c}>{c}</MenuItem>)}</Select></FormControl>
                    </Grid>
                    <Grid item xs={4} md={1.5}><TextField size="small" fullWidth type="number" label="Base" value={r.base} onChange={e => setRetenciones(p => p!.map((x, j) => j === i ? { ...x, base: e.target.value } : x))} /></Grid>
                    <Grid item xs={4} md={1}><TextField size="small" fullWidth type="number" label="%" value={r.porcentaje} onChange={e => setRetenciones(p => p!.map((x, j) => j === i ? { ...x, porcentaje: e.target.value } : x))} /></Grid>
                    <Grid item xs={4} md={1.5}><Typography variant="body2" sx={{ textAlign: 'right' }}>{plata(valorRet(r), moneda)}</Typography></Grid>
                    <Grid item xs={8} md={1.5}>{permisos.asumidas && <FormControlLabel label="Asumida" control={<Checkbox size="small" checked={r.asumida} onChange={e => setRetenciones(p => p!.map((x, j) => j === i ? { ...x, asumida: e.target.checked } : x))} />} />}</Grid>
                    <Grid item xs={4} md={1}><IconButton aria-label="Quitar retención" onClick={() => setRetenciones(p => p!.filter((_, j) => j !== i))}><Delete /></IconButton></Grid>
                    {r.motivo && <Grid item xs={12}><Typography variant="caption" sx={{ color: VAR.textoSecundario }}>{r.motivo}</Typography></Grid>}
                  </Grid>
                ))}
                <Button size="small" startIcon={<Add />} onClick={() => setRetenciones(p => [...(p ?? []), { tipo: 'RETEFUENTE', concepto: '', base: String(subtotal), porcentaje: '', asumida: false }])}>Agregar retención</Button>
              </>}
          </Seccion>

          <Box sx={{ mt: 3, ml: 'auto', maxWidth: 360 }}>
            {([['Subtotal', subtotal], ['Impuestos', impuesto], ...(retenciones !== null ? [['Retenciones', -totalRet]] : []), ['Neto a pagar', neto]] as [string, number][]).map(([t, v]) => (
              <Box key={t} sx={{ display: 'flex', justifyContent: 'space-between', fontWeight: t === 'Neto a pagar' ? 700 : 400 }}><span>{t}</span><span>{plata(v, moneda)}</span></Box>))}
            {retenciones === null && <Typography variant="caption" sx={{ color: VAR.textoSecundario }}>Sin contar las retenciones sugeridas.</Typography>}
          </Box>
          <TextField fullWidth multiline minRows={2} label="Notas internas" value={notas} onChange={e => setNotas(e.target.value)} sx={{ mt: 2 }} />
        </Box>
      </DialogContent>
      <DialogActions>
        {error && <Alert severity="error" onClose={() => setError(null)} sx={{ mr: 'auto', flex: 1 }}>{error}</Alert>}
        <Button onClick={onClose}>Cancelar</Button>
        <Button variant="contained" disabled={!listo || guardar.isPending} onClick={() => guardar.mutate(false)} sx={{ bgcolor: ERP_COLOR }}>
          {soporte ? 'Emitir' : 'Guardar'}</Button>
      </DialogActions>
      {confirmar && (
        <Dialog open onClose={() => setConfirmar(null)} maxWidth="xs" fullWidth aria-labelledby="t-confirmar">
          <DialogTitle id="t-confirmar">¿El vendedor no está obligado a facturar?</DialogTitle>
          <DialogContent><Alert severity="warning">{confirmar}</Alert>
            <Typography variant="body2" sx={{ mt: 1 }}>Su confirmación queda registrada en el documento.</Typography></DialogContent>
          <DialogActions>
            <Button onClick={() => setConfirmar(null)}>Revisar</Button>
            <Button variant="contained" color="warning" disabled={guardar.isPending} onClick={() => guardar.mutate(true)}>Confirmo y emito</Button>
          </DialogActions>
        </Dialog>
      )}
    </Dialog>
  )
}

// ── Importar XML ──────────────────────────────────────────────────────────────
interface PreviaXML {
  numero: string; cufe?: string | null; fecha?: string | null; fecha_vencimiento?: string | null; moneda: string
  proveedor: { tercero_id?: number | null; razon_social: string; numero_identificacion: string; digito_verificacion?: string | null; nuevo: boolean }
  lineas: { indice: number; descripcion: string; cantidad: string; subtotal: string; valor_impuesto: string; cuenta_id?: number | null; centro_costo_id?: number | null; tipo_linea: string }[]
  retenciones: { tipo: string; valor: string }[]
  subtotal: string; impuestos: string; total: string; advertencias: string[]; xml_base64: string; nombre_archivo: string
}

export function ImportarXML({ onClose, onGuardado }: { onClose: () => void; onGuardado: (id: number) => void }) {
  const qc = useQueryClient()
  const { centros } = useApoyo()
  const [previa, setPrevia] = useState<PreviaXML | null>(null)
  const [cuentas, setCuentas] = useState<Record<number, CuentaContable | null>>({})
  const [centrosLinea, setCentrosLinea] = useState<Record<number, number | ''>>({})
  const [crear, setCrear] = useState(false)
  const [buscar, setBuscar] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [cargando, setCargando] = useState(false)
  const opciones = useQuery({ queryKey: ['compras-cuentas', buscar], staleTime: 60_000, enabled: !!previa,
    queryFn: () => apiClient.get(`${APOYO}/cuentas-contables`, { params: { buscar } }).then(r => r.data as CuentaContable[]) })
  // Las cuentas propuestas llegan como id: se buscan por código para mostrarlas.
  const todas = useQuery({ queryKey: ['compras-cuentas', ''], staleTime: 60_000, enabled: !!previa,
    queryFn: () => apiClient.get(`${APOYO}/cuentas-contables`).then(r => r.data as CuentaContable[]) })
  const cuentaDe = (l: PreviaXML['lineas'][number]): CuentaContable | null => {
    if (cuentas[l.indice] !== undefined) return cuentas[l.indice]
    if (!l.cuenta_id) return null
    return [...(todas.data ?? []), ...(opciones.data ?? [])].find(c => c.id === l.cuenta_id)
      ?? { id: l.cuenta_id, codigo: `#${l.cuenta_id}`, nombre: 'propuesta' }
  }

  const cargar = async (archivo: File) => {
    setError(null); setCargando(true)
    try {
      const fd = new FormData(); fd.append('archivo', archivo)
      const r = await apiClient.post('/erp/gastos/importar-xml/previsualizar', fd)
      setPrevia(r.data); setCuentas({}); setCentrosLinea({}); setCrear(false)
    } catch (e) { setPrevia(null); setError(textoError(e, 'No se pudo leer el XML')) }
    finally { setCargando(false) }
  }
  const faltan = (previa?.lineas ?? []).filter(l => !cuentaDe(l))
  const confirmar = useMutation({
    mutationFn: () => apiClient.post('/erp/gastos/importar-xml/confirmar', {
      xml_base64: previa!.xml_base64, nombre_archivo: previa!.nombre_archivo, crear_proveedor: crear,
      lineas: previa!.lineas.map(l => ({ indice: l.indice, tipo_linea: 'CUENTA', cuenta_id: cuentaDe(l)?.id ?? null,
        centro_costo_id: (centrosLinea[l.indice] ?? l.centro_costo_id) || null })) }),
    onSuccess: r => { toast.success(`Factura ${r.data.numero_proveedor} importada`); qc.invalidateQueries({ queryKey: ['compras'] }); onGuardado(r.data.id) },
    onError: e => setError(textoError(e, 'No se pudo importar')),
  })
  return (
    <Dialog open onClose={onClose} maxWidth="lg" fullWidth aria-labelledby="t-xml">
      <DialogTitle id="t-xml">Importar factura electrónica (XML)</DialogTitle>
      <DialogContent dividers>
        <Button variant="outlined" component="label" disabled={cargando}>
          {previa ? 'Cargar otro archivo' : 'Elegir XML o ZIP del proveedor'}
          <input hidden type="file" accept=".xml,.zip" data-prueba="archivo-xml" onChange={e => { const f = e.target.files?.[0]; if (f) cargar(f); e.target.value = '' }} />
        </Button>
        <Typography variant="caption" sx={{ ml: 1, color: VAR.textoSecundario }}>Hasta 5 MB. No se guarda nada hasta confirmar.</Typography>
        {cargando && <LinearProgress sx={{ mt: 2 }} />}
        {previa && (
          <Box sx={{ mt: 2 }}>
            {previa.advertencias.map((a, i) => <Alert key={i} severity="warning" sx={{ mb: 1 }}>{a}</Alert>)}
            <Grid container spacing={1} sx={{ mb: 2 }}>
              {([['Proveedor', `${previa.proveedor.razon_social} · ${previa.proveedor.numero_identificacion}`], ['Número', previa.numero],
                ['Fecha', previa.fecha], ['Vence', previa.fecha_vencimiento], ['Moneda', previa.moneda], ['CUFE', previa.cufe]] as const).map(([t, v]) => (
                <Grid item xs={t === 'CUFE' ? 12 : 6} md={t === 'CUFE' ? 12 : 4} key={t}>
                  <Typography variant="caption" sx={{ color: VAR.textoSecundario }}>{t}</Typography>
                  <Typography variant="body2" sx={{ wordBreak: 'break-all' }}>{v ?? '—'}</Typography>
                </Grid>))}
            </Grid>
            {previa.proveedor.nuevo && (
              <Alert severity="info" sx={{ mb: 2 }}>El proveedor no está registrado.
                <FormControlLabel sx={{ ml: 1 }} label="Crearlo como tercero con los datos del XML" control={<Checkbox checked={crear} onChange={e => setCrear(e.target.checked)} />} />
              </Alert>
            )}
            <Table size="small">
              <TableHead><TableRow><TableCell>Línea</TableCell><TableCell align="right">Cant.</TableCell><TableCell align="right">Subtotal</TableCell>
                <TableCell align="right">Impuesto</TableCell><TableCell sx={{ minWidth: 260 }}>Cuenta</TableCell><TableCell sx={{ minWidth: 140 }}>Centro de costo</TableCell></TableRow></TableHead>
              <TableBody>{previa.lineas.map(l => (
                <TableRow key={l.indice}>
                  <TableCell>{l.descripcion}</TableCell><TableCell align="right">{Number(l.cantidad)}</TableCell>
                  <TableCell align="right">{plata(l.subtotal, previa.moneda)}</TableCell><TableCell align="right">{plata(l.valor_impuesto, previa.moneda)}</TableCell>
                  <TableCell>
                    <Autocomplete size="small" options={opciones.data ?? []} value={cuentaDe(l)} onChange={(_, v) => setCuentas(p => ({ ...p, [l.indice]: v }))}
                      onInputChange={(_, v, m) => m === 'input' && setBuscar(v)} getOptionLabel={c => `${c.codigo} · ${c.nombre}`}
                      isOptionEqualToValue={(a, b) => a.id === b.id} filterOptions={x => x}
                      renderInput={p => <TextField {...p} required error={!cuentaDe(l)} label="Cuenta" />} />
                  </TableCell>
                  <TableCell>
                    <Select size="small" fullWidth displayEmpty value={centrosLinea[l.indice] ?? (l.centro_costo_id ?? '')} onChange={e => setCentrosLinea(p => ({ ...p, [l.indice]: e.target.value as number | '' }))}>
                      <MenuItem value="">—</MenuItem>{centros.map(c => <MenuItem key={c.id} value={c.id}>{c.codigo}</MenuItem>)}
                    </Select>
                  </TableCell>
                </TableRow>))}</TableBody>
            </Table>
            <Box sx={{ mt: 2, ml: 'auto', maxWidth: 340 }}>
              {([['Subtotal', previa.subtotal], ['Impuestos', previa.impuestos], ['Total', previa.total]] as const).map(([t, v]) => (
                <Box key={t} sx={{ display: 'flex', justifyContent: 'space-between', fontWeight: t === 'Total' ? 700 : 400 }}><span>{t}</span><span>{plata(v, previa.moneda)}</span></Box>))}
              {previa.retenciones.length > 0 && <Typography variant="caption" sx={{ color: VAR.textoSecundario }}>
                El XML trae {previa.retenciones.length} retención(es); se registran tal cual.</Typography>}
            </Box>
          </Box>
        )}
      </DialogContent>
      <DialogActions>
        {error && <Alert severity="error" sx={{ mr: 'auto', flex: 1 }} onClose={() => setError(null)}>{error}</Alert>}
        <Button onClick={onClose}>Cancelar</Button>
        <Tooltip title={faltan.length ? `Falta la cuenta de: ${faltan.map(l => l.descripcion).join(', ')}` : ''}><span>
          <Button variant="contained" sx={{ bgcolor: ERP_COLOR }} disabled={!previa || faltan.length > 0 || (previa.proveedor.nuevo && !crear) || confirmar.isPending}
            onClick={() => confirmar.mutate()}>Confirmar e importar</Button>
        </span></Tooltip>
      </DialogActions>
    </Dialog>
  )
}
