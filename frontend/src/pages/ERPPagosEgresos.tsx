/**
 * ERP · Gastos · Pagos.
 *
 * Todo el dinero que sale de la empresa, como comprobantes de egreso: pagos a
 * facturas de proveedor (totales o abonos, a una o varias), anticipos a
 * proveedores (un activo que después se aplica a sus facturas) y pagos directos
 * a cuentas contables con IVA descontable y retenciones practicadas o asumidas.
 * Las reglas viven en el servidor; esta pantalla muestra lo que él decide y,
 * cuando rechaza algo, su motivo.
 */
import React, { useMemo, useState } from 'react'
import {
  Box, Card, Typography, Button, Table, TableBody, TableCell, TableHead, TableRow, Chip,
  Dialog, DialogTitle, DialogContent, DialogActions, Grid, TextField, Select, MenuItem,
  FormControl, InputLabel, IconButton, Drawer, Alert, TablePagination, LinearProgress, Stack,
  Autocomplete, ToggleButton, ToggleButtonGroup, Tooltip, Checkbox, FormControlLabel, alpha,
} from '@mui/material'
import { Add, Close, Delete, PictureAsPdf, Print, Block, MoneyOff, FilterAltOff } from '@mui/icons-material'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate, useSearchParams } from 'react-router-dom'
import toast from 'react-hot-toast'
import { apiClient } from '@/api/client'
import { Layout } from '@/components/layout/Layout'
import { SelectorCatalogo } from '@/components/catalogo/SelectorCatalogo'
import { COLOR_MODULO, VAR } from '@/config/marca'
import { mensajeDeError } from '@/utils/errorApi'

const ERP_COLOR = COLOR_MODULO
const API = '/erp/gastos/pagos'
const hoyISO = () => new Date().toISOString().slice(0, 10)
const r2 = (v: number) => Math.round((v + Number.EPSILON) * 100) / 100
const plata = (v: number | string | null | undefined, moneda = 'COP') =>
  new Intl.NumberFormat('es-CO', { style: 'currency', currency: moneda || 'COP', minimumFractionDigits: 2 })
    .format(Number(v ?? 0))

/** El motivo del servidor también cuando viene como objeto: el período
 *  cerrado responde `{contabilidad: …}` y el sobregiro `{mensaje: …}`. */
function textoError(e: any, respaldo?: string): string {
  const d = e?.response?.data?.detail
  if (d && typeof d === 'object' && !Array.isArray(d)) {
    if (typeof d.contabilidad === 'string') return d.contabilidad
    if (typeof d.mensaje === 'string') return d.mensaje
  }
  return mensajeDeError(e, respaldo)
}

// ── Tipos ─────────────────────────────────────────────────────────────────────
type TipoEgreso = 'PAGO_FACTURA' | 'ANTICIPO' | 'CUENTAS'
type TipoRetencion = 'RETEFUENTE' | 'RETEIVA' | 'RETEICA'
type Estado = 'APLICADO' | 'POR_APLICAR' | 'ANULADO'

interface EgresoFila {
  id: number; numero: string; tipo_egreso: TipoEgreso; tercero_id?: number | null
  proveedor_nombre: string; proveedor_nit?: string | null; detalle: string; fecha: string
  cuenta_bancaria_id?: number | null; cuenta_bancaria?: string | null
  estado: Estado; moneda: string
  valor_bruto: string; valor_neto: string; saldo_por_aplicar: string; historico: boolean
}
interface EgresoDetalle extends EgresoFila {
  forma_pago?: string | null; medio_pago?: string | null; centro_costo?: string | null
  referencia?: string | null; notas_adicionales?: string | null
  total_retenciones: string; total_asumidas: string
  comprobante_numero?: string | null; creado_por?: string | null
  anulado_motivo?: string | null; anulado_por?: string | null; anulado_en?: string | null
  facturas: { pago_id: number; factura_id: number; factura_numero: string; monto: string; estado: string; retenciones_factura: string }[]
  lineas: { cuenta_codigo: string; cuenta_nombre: string; descripcion?: string | null; cantidad: string; valor_unitario: string; valor_impuesto: string; subtotal: string }[]
  retenciones: { tipo: string; nombre: string; concepto?: string | null; base: string; porcentaje: string; valor: string; editada: boolean; asumida: boolean }[]
  aplicaciones: { pago_id: number; factura_id: number; factura_numero: string; fecha: string; monto: string; estado: string }[]
  comentarios: { id: number; usuario?: string | null; texto: string; created_at: string }[]
  advertencias: string[]
}
interface Proveedor { id: number; numero_identificacion: string; digito_verificacion?: string | null; razon_social: string }
interface FacturaPorPagar {
  id: number; numero: string; fecha: string; fecha_vencimiento: string; total: string; retenciones: string
  neto_pagar: string; saldo: string; moneda: string; vencida: boolean
}
interface CuentaContable { id: number; codigo: string; nombre: string }
interface Impuesto { id: number; nombre: string; porcentaje: number; activo: boolean }
interface LineaCuenta {
  cuenta: CuentaContable | null; descripcion: string; cantidad: string; valor: string
  impuesto_id: number | ''; centro: number | ''
}
interface Retencion { tipo: TipoRetencion; concepto: string; base: string; porcentaje: string; asumida: boolean; motivo?: string | null }

const ESTADOS: Record<Estado, { texto: string; color: string }> = {
  APLICADO: { texto: 'Aplicado', color: '#16A34A' },
  POR_APLICAR: { texto: 'Pendiente por aplicar', color: '#B45309' },
  ANULADO: { texto: 'Anulado', color: '#64748B' },
}
const TIPOS: Record<TipoEgreso, string> = {
  PAGO_FACTURA: 'Pago a facturas de proveedor', ANTICIPO: 'Anticipo a proveedor', CUENTAS: 'Pago a cuentas contables',
}
const NOMBRE_RETENCION: Record<TipoRetencion, string> = {
  RETEFUENTE: 'Retención en la fuente', RETEIVA: 'Retención de IVA', RETEICA: 'Retención de ICA',
}
const MONEDAS = ['COP', 'USD', 'EUR']
const FILTROS_VACIOS = { identificacion: '', proveedor: '', desde: '', hasta: '', cuenta: '', tipo: '', estado: '', min: '', max: '' }
type Filtros = typeof FILTROS_VACIOS
const LINEA_VACIA: LineaCuenta = { cuenta: null, descripcion: '', cantidad: '1', valor: '', impuesto_id: '', centro: '' }

function ChipEstado({ estado }: { estado: Estado }) {
  const e = ESTADOS[estado]
  return <Chip size="small" label={e.texto} data-prueba="estado-egreso"
    sx={{ bgcolor: alpha(e.color, 0.12), color: e.color, fontWeight: 600 }} />
}

// ── Datos de apoyo ────────────────────────────────────────────────────────────
function useApoyo() {
  const cuentas = useQuery({ queryKey: ['erp-cuentas-bancarias'], staleTime: 300_000,
    queryFn: () => apiClient.get('/erp/tesoreria/cuentas').then(r => r.data as { id: number; numero: string; descripcion?: string; activo: boolean; moneda?: string; saldo_contable?: string | number }[]) })
  const centros = useQuery({ queryKey: ['erp-centros-costo'], staleTime: 300_000,
    queryFn: () => apiClient.get('/erp/contabilidad/centros-costo').then(r => r.data as { id: number; codigo: string; nombre: string }[]) })
  const permisos = useQuery({ queryKey: ['gastos-pagos-permisos'], staleTime: 300_000,
    queryFn: () => apiClient.get(`${API}/permisos`).then(r => r.data as { registrar: boolean; anular: boolean; asumidas: boolean }) })
  return {
    cuentas: (cuentas.data ?? []).filter(c => c.activo), centros: centros.data ?? [],
    permisos: permisos.data ?? { registrar: false, anular: false, asumidas: false },
  }
}

async function abrirPdf(id: number, numero: string, modo: 'descargar' | 'imprimir') {
  const r = await apiClient.get(`${API}/${id}/pdf`, { responseType: 'blob' })
  const url = URL.createObjectURL(new Blob([r.data], { type: 'application/pdf' }))
  if (modo === 'descargar') {
    const a = document.createElement('a')
    a.href = url; a.download = `${numero}.pdf`; a.click()
  } else {
    const w = window.open(url)
    w?.addEventListener('load', () => w.print())
  }
  setTimeout(() => URL.revokeObjectURL(url), 60_000)
}

// ── Página ────────────────────────────────────────────────────────────────────
export default function ERPPagosEgresos() {
  const [params, setParams] = useSearchParams()
  const { cuentas, permisos } = useApoyo()
  const [pagina, setPagina] = useState(0)
  const [porPagina, setPorPagina] = useState(25)
  const [nuevo, setNuevo] = useState(false)

  // Los filtros viven en la URL: se pueden compartir y sobreviven a recargar.
  const filtros: Filtros = useMemo(() => {
    const f = { ...FILTROS_VACIOS }
    for (const k of Object.keys(f) as (keyof Filtros)[]) f[k] = params.get(k) ?? ''
    return f
  }, [params])
  const hayFiltros = Object.values(filtros).some(Boolean)
  const cambiarFiltro = (k: keyof Filtros, v: string) => {
    const p = new URLSearchParams(params)
    if (v) p.set(k, v); else p.delete(k)
    setParams(p, { replace: true }); setPagina(0)
  }
  const limpiar = () => {
    const p = new URLSearchParams()
    if (params.get('egreso')) p.set('egreso', params.get('egreso')!)
    setParams(p, { replace: true }); setPagina(0)
  }
  const detalleId = params.get('egreso') ? Number(params.get('egreso')) : null
  const abrirDetalle = (id: number | null) => {
    const p = new URLSearchParams(params)
    if (id) p.set('egreso', String(id)); else p.delete('egreso')
    setParams(p, { replace: true })
  }

  const lista = useQuery({
    queryKey: ['gastos-pagos', filtros, pagina, porPagina],
    queryFn: () => apiClient.get(API, { params: {
      identificacion: filtros.identificacion || undefined, proveedor: filtros.proveedor || undefined,
      desde: filtros.desde || undefined, hasta: filtros.hasta || undefined,
      cuenta_bancaria_id: filtros.cuenta || undefined, tipo_egreso: filtros.tipo || undefined,
      estado: filtros.estado || undefined,
      monto_min: filtros.min || undefined, monto_max: filtros.max || undefined,
      limite: porPagina, desplazamiento: pagina * porPagina,
    } }).then(r => ({ filas: r.data as EgresoFila[], total: Number(r.headers['x-total-count'] ?? r.data.length) })),
  })

  return (
    <Layout title="ERP — Pagos">
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 3, flexWrap: 'wrap' }}>
        <Box sx={{ width: 36, height: 36, borderRadius: '10px', display: 'flex', alignItems: 'center',
          justifyContent: 'center', background: `linear-gradient(135deg, ${ERP_COLOR} 0%, #0D2347 100%)` }}>
          <MoneyOff sx={{ color: '#fff', fontSize: 18 }} />
        </Box>
        <Box>
          <Typography variant="h6" sx={{ fontWeight: 700, lineHeight: 1.2 }}>Pagos</Typography>
          <Typography variant="body2" sx={{ color: VAR.textoSecundario, fontSize: 12 }}>
            ERP · Gastos · Comprobantes de egreso, anticipos a proveedores y pagos a cuentas
          </Typography>
        </Box>
        {permisos.registrar && (
          <Button variant="contained" startIcon={<Add />} onClick={() => setNuevo(true)} data-prueba="nuevo-pago"
            sx={{ ml: 'auto', bgcolor: ERP_COLOR, '&:hover': { bgcolor: '#0D2347' } }}>
            Nuevo pago
          </Button>
        )}
      </Box>

      <Card sx={{ borderRadius: '16px', border: '1px solid #E2E8F0', boxShadow: 'none' }}>
        <Grid container spacing={1.5} sx={{ p: 2 }} alignItems="center">
          <Grid item xs={12} sm={6} md={2}>
            <TextField size="small" fullWidth label="Identificación (NIT/CC)" value={filtros.identificacion}
              onChange={e => cambiarFiltro('identificacion', e.target.value)} inputProps={{ 'data-prueba': 'filtro-identificacion' }} />
          </Grid>
          <Grid item xs={12} sm={6} md={2.5}>
            <TextField size="small" fullWidth label="Proveedor" value={filtros.proveedor}
              onChange={e => cambiarFiltro('proveedor', e.target.value)} />
          </Grid>
          <Grid item xs={6} md={1.5}>
            <TextField size="small" fullWidth type="date" label="Desde" InputLabelProps={{ shrink: true }}
              value={filtros.desde} onChange={e => cambiarFiltro('desde', e.target.value)} />
          </Grid>
          <Grid item xs={6} md={1.5}>
            <TextField size="small" fullWidth type="date" label="Hasta" InputLabelProps={{ shrink: true }}
              value={filtros.hasta} onChange={e => cambiarFiltro('hasta', e.target.value)} />
          </Grid>
          <Grid item xs={12} sm={6} md={2}>
            <FormControl size="small" fullWidth>
              <InputLabel id="filtro-cuenta">Cuenta bancaria</InputLabel>
              <Select labelId="filtro-cuenta" label="Cuenta bancaria" value={filtros.cuenta}
                onChange={e => cambiarFiltro('cuenta', String(e.target.value))}>
                <MenuItem value="">Todas</MenuItem>
                {cuentas.map(c => <MenuItem key={c.id} value={String(c.id)}>{c.numero}{c.descripcion ? ` · ${c.descripcion}` : ''}</MenuItem>)}
              </Select>
            </FormControl>
          </Grid>
          <Grid item xs={12} sm={6} md={2.5}>
            <FormControl size="small" fullWidth>
              <InputLabel id="filtro-tipo">Tipo</InputLabel>
              <Select labelId="filtro-tipo" label="Tipo" value={filtros.tipo}
                onChange={e => cambiarFiltro('tipo', String(e.target.value))}>
                <MenuItem value="">Todos</MenuItem>
                {(Object.keys(TIPOS) as TipoEgreso[]).map(k => <MenuItem key={k} value={k}>{TIPOS[k]}</MenuItem>)}
              </Select>
            </FormControl>
          </Grid>
          <Grid item xs={12} sm={6} md={2}>
            <FormControl size="small" fullWidth>
              <InputLabel id="filtro-estado">Estado</InputLabel>
              <Select labelId="filtro-estado" label="Estado" value={filtros.estado}
                onChange={e => cambiarFiltro('estado', String(e.target.value))}>
                <MenuItem value="">Todos</MenuItem>
                {(Object.keys(ESTADOS) as Estado[]).map(k => <MenuItem key={k} value={k}>{ESTADOS[k].texto}</MenuItem>)}
              </Select>
            </FormControl>
          </Grid>
          <Grid item xs={6} md={1.5}>
            <TextField size="small" fullWidth type="number" label="Monto mínimo" value={filtros.min}
              onChange={e => cambiarFiltro('min', e.target.value)} />
          </Grid>
          <Grid item xs={6} md={1.5}>
            <TextField size="small" fullWidth type="number" label="Monto máximo" value={filtros.max}
              onChange={e => cambiarFiltro('max', e.target.value)} />
          </Grid>
          <Grid item xs={12} md="auto">
            <Button size="small" startIcon={<FilterAltOff />} disabled={!hayFiltros} onClick={limpiar}
              data-prueba="limpiar-filtros">Limpiar filtros</Button>
          </Grid>
        </Grid>
        {lista.isFetching && <LinearProgress />}
        {lista.isError && <Alert severity="error" sx={{ mx: 2 }}>{textoError(lista.error, 'No se pudo cargar el listado')}</Alert>}
        <Box sx={{ overflowX: 'auto' }}>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Número</TableCell><TableCell>Proveedor</TableCell><TableCell>Tipo</TableCell>
                <TableCell>Detalles</TableCell><TableCell>Fecha</TableCell><TableCell>Cuenta bancaria</TableCell>
                <TableCell>Estado</TableCell><TableCell align="right">Valor neto</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {(lista.data?.filas ?? []).map(f => (
                <TableRow key={f.id} hover sx={{ cursor: 'pointer' }} onClick={() => abrirDetalle(f.id)} data-prueba="fila-egreso">
                  <TableCell sx={{ fontWeight: 600 }}>{f.numero}</TableCell>
                  <TableCell>
                    {f.proveedor_nombre}
                    {f.proveedor_nit && <Typography variant="caption" sx={{ display: 'block', color: VAR.textoSecundario }}>{f.proveedor_nit}</Typography>}
                  </TableCell>
                  <TableCell>{TIPOS[f.tipo_egreso]}</TableCell>
                  <TableCell sx={{ maxWidth: 240 }}>{f.detalle}</TableCell>
                  <TableCell>{f.fecha}</TableCell>
                  <TableCell>{f.cuenta_bancaria ?? '—'}</TableCell>
                  <TableCell><ChipEstado estado={f.estado} /></TableCell>
                  <TableCell align="right">{plata(f.valor_neto, f.moneda)}</TableCell>
                </TableRow>
              ))}
              {lista.data && lista.data.filas.length === 0 && (
                <TableRow><TableCell colSpan={8} align="center" sx={{ color: VAR.textoSecundario, py: 4 }} data-prueba="sin-resultados">
                  {hayFiltros ? (
                    <Stack alignItems="center" spacing={1}>
                      <span>No hay pagos con esos criterios.</span>
                      <Button size="small" startIcon={<FilterAltOff />} onClick={limpiar}>Limpiar filtros</Button>
                    </Stack>
                  ) : 'Todavía no hay pagos registrados.'}
                </TableCell></TableRow>
              )}
            </TableBody>
          </Table>
        </Box>
        <TablePagination component="div" count={lista.data?.total ?? 0} page={pagina}
          onPageChange={(_, p) => setPagina(p)} rowsPerPage={porPagina}
          onRowsPerPageChange={e => { setPorPagina(Number(e.target.value)); setPagina(0) }}
          rowsPerPageOptions={[25, 50, 100]} labelRowsPerPage="Por página" />
      </Card>

      {nuevo && <FormularioEgreso onClose={() => setNuevo(false)} onGuardado={id => { setNuevo(false); abrirDetalle(id) }} />}
      {detalleId && <DetalleEgreso id={detalleId} puedeAnular={permisos.anular} puedeComentar={permisos.registrar}
        onClose={() => abrirDetalle(null)} />}
    </Layout>
  )
}

// ── Detalle ───────────────────────────────────────────────────────────────────
function DetalleEgreso({ id, puedeAnular, puedeComentar, onClose }: {
  id: number; puedeAnular: boolean; puedeComentar: boolean; onClose: () => void
}) {
  const qc = useQueryClient()
  const navegar = useNavigate()
  const [anular, setAnular] = useState(false)
  const [motivo, setMotivo] = useState('')
  const [comentario, setComentario] = useState('')
  const det = useQuery({ queryKey: ['gastos-pago', id],
    queryFn: () => apiClient.get(`${API}/${id}`).then(r => r.data as EgresoDetalle) })
  const d = det.data
  const refrescar = () => {
    qc.invalidateQueries({ queryKey: ['gastos-pago', id] })
    qc.invalidateQueries({ queryKey: ['gastos-pagos'] })
    qc.invalidateQueries({ queryKey: ['erp-cxp-facturas'] })
  }
  const accion = useMutation({
    mutationFn: ({ ruta, cuerpo }: { ruta: string; cuerpo: unknown }) => apiClient.post(`${API}/${id}/${ruta}`, cuerpo),
    onSuccess: (_, v) => {
      refrescar()
      if (v.ruta === 'anular') { toast.success('Egreso anulado'); setAnular(false); setMotivo('') }
      else setComentario('')
    },
    onError: e => toast.error(textoError(e)),
  })
  const irAFactura = (facturaId: number) => navegar(`/erp/cxp?factura=${facturaId}`)
  const mon = d?.moneda ?? 'COP'
  const aplicado = !!d?.aplicaciones.some(a => a.estado === 'PROCESADO')

  return (
    <Drawer anchor="right" open onClose={onClose}
      PaperProps={{ sx: { width: { xs: '100%', md: 660 }, bgcolor: VAR.superficie, color: 'text.primary', backgroundImage: 'none' } }}>
      {det.isError && <Alert severity="error" sx={{ m: 2 }}>{textoError(det.error, 'No se pudo cargar el egreso')}</Alert>}
      {!d ? (!det.isError && <LinearProgress />) : (
        <Box sx={{ p: 3 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1 }}>
            <Typography variant="h6" sx={{ fontWeight: 700 }}>Egreso {d.numero}</Typography>
            <ChipEstado estado={d.estado} />
            <IconButton sx={{ ml: 'auto' }} onClick={onClose} aria-label="Cerrar"><Close /></IconButton>
          </Box>
          <Typography variant="body2" sx={{ color: VAR.textoSecundario }}>
            {TIPOS[d.tipo_egreso]} · {d.proveedor_nombre}{d.proveedor_nit ? ` · ${d.proveedor_nit}` : ''} · {d.fecha}
          </Typography>
          {d.historico && <Alert severity="info" sx={{ mt: 1 }}>Pago registrado antes de los comprobantes de egreso: conserva su número original.</Alert>}
          {d.estado === 'ANULADO' && (
            <Alert severity="warning" sx={{ mt: 1 }} data-prueba="egreso-anulado">
              Anulado por {d.anulado_por}{d.anulado_en ? ` el ${new Date(d.anulado_en).toLocaleString('es-CO')}` : ''}: {d.anulado_motivo}
            </Alert>
          )}

          <Stack direction="row" spacing={1} useFlexGap flexWrap="wrap" sx={{ my: 2 }}>
            <Button size="small" variant="outlined" startIcon={<Print />} onClick={() => abrirPdf(id, d.numero, 'imprimir')}>Imprimir</Button>
            <Button size="small" variant="outlined" startIcon={<PictureAsPdf />} onClick={() => abrirPdf(id, d.numero, 'descargar')}>Descargar PDF</Button>
            {puedeAnular && d.estado !== 'ANULADO' && (
              <Tooltip title={aplicado ? 'El anticipo ya se aplicó: desaplíquelo primero desde cada factura.' : ''}>
                <span>
                  <Button size="small" variant="outlined" color="warning" startIcon={<Block />} onClick={() => setAnular(true)}
                    disabled={aplicado} data-prueba="anular-egreso">Anular</Button>
                </span>
              </Tooltip>
            )}
          </Stack>

          <Grid container spacing={1} sx={{ mb: 2 }}>
            {([
              ['Cuenta bancaria', d.cuenta_bancaria], ['Forma de pago', d.forma_pago], ['Medio de pago', d.medio_pago],
              ['Moneda', d.moneda], ['Centro de costo', d.centro_costo], ['Referencia', d.referencia],
              ['Comprobante contable', d.comprobante_numero], ['Registrado por', d.creado_por],
            ] as const).filter(([, v]) => v).map(([t, v]) => (
              <Grid item xs={6} key={t}>
                <Typography variant="caption" sx={{ color: VAR.textoSecundario }}>{t}</Typography>
                <Typography variant="body2">{v}</Typography>
              </Grid>
            ))}
          </Grid>

          {d.facturas.length > 0 && <Seccion titulo="Facturas pagadas">
            <Table size="small"><TableBody>{d.facturas.map(f => (
              <TableRow key={f.pago_id}>
                <TableCell><Box component="a" href={`/erp/cxp?factura=${f.factura_id}`}
                  onClick={(e: React.MouseEvent) => { e.preventDefault(); irAFactura(f.factura_id) }}
                  sx={{ color: ERP_COLOR, fontWeight: 600 }}>{f.factura_numero}</Box></TableCell>
                <TableCell align="right">{plata(f.monto, mon)}</TableCell>
                <TableCell>{Number(f.retenciones_factura) ? `Retenciones de la factura: ${plata(f.retenciones_factura, mon)}` : ''}</TableCell>
                <TableCell>{f.estado === 'ANULADO' ? 'Anulado' : ''}</TableCell>
              </TableRow>))}</TableBody></Table>
          </Seccion>}
          {d.lineas.length > 0 && <Seccion titulo="Cuentas contables">
            <Table size="small">
              <TableHead><TableRow><TableCell>Cuenta</TableCell><TableCell>Descripción</TableCell>
                <TableCell align="right">Subtotal</TableCell><TableCell align="right">IVA</TableCell></TableRow></TableHead>
              <TableBody>{d.lineas.map((l, i) => (
                <TableRow key={i}><TableCell>{l.cuenta_codigo} {l.cuenta_nombre}</TableCell>
                  <TableCell>{l.descripcion}{Number(l.cantidad) !== 1 ? ` (${Number(l.cantidad)} × ${plata(l.valor_unitario, mon)})` : ''}</TableCell>
                  <TableCell align="right">{plata(l.subtotal, mon)}</TableCell>
                  <TableCell align="right">{Number(l.valor_impuesto) ? plata(l.valor_impuesto, mon) : '—'}</TableCell></TableRow>))}
              </TableBody></Table>
          </Seccion>}
          {d.retenciones.length > 0 && <Seccion titulo="Retenciones practicadas">
            <Table size="small"><TableBody>{d.retenciones.map((r, i) => (
              <TableRow key={i}><TableCell>{r.nombre}{r.concepto ? ` · ${r.concepto}` : ''}
                {r.asumida && <Chip size="small" label="Asumida" sx={{ ml: 1 }} />}</TableCell>
                <TableCell align="right">{Number(r.porcentaje)} %</TableCell>
                <TableCell align="right">{plata(r.valor, mon)}{r.editada && <Typography variant="caption" color="warning.main"> (editada)</Typography>}</TableCell></TableRow>))}
            </TableBody></Table>
          </Seccion>}
          {d.tipo_egreso === 'ANTICIPO' && <Seccion titulo="Aplicaciones del anticipo">
            {d.aplicaciones.length === 0 && <Typography variant="body2" sx={{ color: VAR.textoSecundario }}>Todavía no se ha aplicado a ninguna factura.</Typography>}
            {d.aplicaciones.map(a => (
              <Typography key={a.pago_id} variant="body2" sx={{ textDecoration: a.estado === 'ANULADO' ? 'line-through' : undefined }}>
                {a.fecha} · <Box component="a" href={`/erp/cxp?factura=${a.factura_id}`}
                  onClick={(e: React.MouseEvent) => { e.preventDefault(); irAFactura(a.factura_id) }}
                  sx={{ color: ERP_COLOR, fontWeight: 600 }}>{a.factura_numero}</Box> · {plata(a.monto, mon)}
                {a.estado === 'ANULADO' ? ' (desaplicada)' : ''}
              </Typography>))}
            <Typography variant="body2" sx={{ mt: 1, fontWeight: 600 }} data-prueba="saldo-por-aplicar">
              Saldo por legalizar: {plata(d.saldo_por_aplicar, mon)}
            </Typography>
          </Seccion>}

          <Box sx={{ mt: 2, ml: 'auto', maxWidth: 340 }}>
            {([['Valor bruto', d.valor_bruto], ['Retenciones', -Number(d.total_retenciones)],
              ['Retenciones asumidas (no se descuentan)', Number(d.total_asumidas)], ['Neto pagado', d.valor_neto]] as const)
              .filter(([t, v]) => !t.startsWith('Retenciones') || Number(v) !== 0).map(([t, v]) => (
                <Box key={t} sx={{ display: 'flex', justifyContent: 'space-between', fontWeight: t === 'Neto pagado' ? 700 : 400 }}>
                  <span>{t}</span><span>{plata(v, mon)}</span></Box>
              ))}
          </Box>

          {d.notas_adicionales && <Seccion titulo="Notas (se imprimen)">
            <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{d.notas_adicionales}</Typography></Seccion>}
          <Seccion titulo="Comentarios internos">
            {d.comentarios.map(c => (
              <Typography key={c.id} variant="body2">{new Date(c.created_at).toLocaleString('es-CO')} · {c.usuario} · {c.texto}</Typography>
            ))}
            {puedeComentar && (
              <Stack direction="row" spacing={1} sx={{ mt: 1 }}>
                <TextField size="small" fullWidth placeholder="Comentario interno" value={comentario} onChange={e => setComentario(e.target.value)} />
                <Button disabled={!comentario.trim() || accion.isPending}
                  onClick={() => accion.mutate({ ruta: 'comentarios', cuerpo: { texto: comentario } })}>Comentar</Button>
              </Stack>
            )}
          </Seccion>
        </Box>
      )}

      {d && anular && (
        <Dialog open onClose={() => setAnular(false)} maxWidth="xs" fullWidth aria-labelledby="titulo-anular">
          <DialogTitle id="titulo-anular">Anular egreso {d.numero}</DialogTitle>
          <DialogContent>
            <Alert severity="warning" sx={{ mb: 2 }}>
              Se reversa el asiento y el movimiento bancario, y cada factura recupera el saldo que se había pagado. No se puede deshacer.
            </Alert>
            <TextField fullWidth multiline minRows={2} required label="Motivo" value={motivo} onChange={e => setMotivo(e.target.value)}
              inputProps={{ 'data-prueba': 'motivo-anulacion' }} />
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setAnular(false)}>Cancelar</Button>
            <Button variant="contained" color="warning" disabled={accion.isPending || !motivo.trim()}
              onClick={() => accion.mutate({ ruta: 'anular', cuerpo: { motivo: motivo.trim() } })}>Anular</Button>
          </DialogActions>
        </Dialog>
      )}
    </Drawer>
  )
}

function Seccion({ titulo, children }: { titulo: string; children: React.ReactNode }) {
  return (
    <Box sx={{ mt: 3 }}>
      <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 0.5 }}>{titulo}</Typography>
      {children}
    </Box>
  )
}

// ── Nuevo pago ────────────────────────────────────────────────────────────────
function FormularioEgreso({ onClose, onGuardado }: { onClose: () => void; onGuardado: (id: number) => void }) {
  const qc = useQueryClient()
  const { cuentas, centros, permisos } = useApoyo()
  const [tipo, setTipo] = useState<TipoEgreso>('PAGO_FACTURA')
  const [proveedor, setProveedor] = useState<Proveedor | null>(null)
  const [buscarProveedor, setBuscarProveedor] = useState('')
  const [cuenta, setCuenta] = useState<number | ''>('')
  const [fecha, setFecha] = useState(hoyISO())
  const [forma, setForma] = useState('')
  const [medio, setMedio] = useState('')
  const [moneda, setMoneda] = useState('COP')
  const [centro, setCentro] = useState<number | ''>('')
  const [referencia, setReferencia] = useState('')
  const [notas, setNotas] = useState('')
  const [comentario, setComentario] = useState('')
  const [montos, setMontos] = useState<Record<number, string>>({})
  const [valorAnticipo, setValorAnticipo] = useState('')
  const [lineas, setLineas] = useState<LineaCuenta[]>([{ ...LINEA_VACIA }])
  const [retenciones, setRetenciones] = useState<Retencion[]>([])
  const [buscarCuenta, setBuscarCuenta] = useState('')
  const [errorServidor, setErrorServidor] = useState<string | null>(null)
  const [sobregiro, setSobregiro] = useState<string | null>(null)

  const proveedores = useQuery({ queryKey: ['gp-proveedores', buscarProveedor], staleTime: 30_000,
    queryFn: () => apiClient.get(`${API}/proveedores`, { params: { buscar: buscarProveedor } }).then(r => r.data as Proveedor[]) })
  const facturas = useQuery({ queryKey: ['gp-facturas', proveedor?.id, moneda], enabled: !!proveedor && tipo === 'PAGO_FACTURA',
    queryFn: () => apiClient.get(`${API}/facturas-por-pagar`, { params: { tercero_id: proveedor!.id, moneda } })
      .then(r => r.data as FacturaPorPagar[]) })
  const porLegalizar = useQuery({ queryKey: ['gp-por-legalizar', proveedor?.id], enabled: !!proveedor,
    queryFn: () => apiClient.get(`${API}/saldo-por-legalizar`, { params: { tercero_id: proveedor!.id } }).then(r => r.data as Record<string, string>) })
  const cuentasContables = useQuery({ queryKey: ['gp-cuentas-contables', buscarCuenta], staleTime: 60_000, enabled: tipo === 'CUENTAS',
    queryFn: () => apiClient.get(`${API}/cuentas-contables`, { params: { buscar: buscarCuenta } }).then(r => r.data as CuentaContable[]) })
  const impuestos = useQuery({ queryKey: ['erp-impuestos'], staleTime: 300_000, enabled: tipo === 'CUENTAS',
    queryFn: () => apiClient.get('/erp/tributacion/impuestos').then(r => (r.data as Impuesto[]).filter(i => i.activo)) })
  const conceptos = useQuery({ queryKey: ['gp-conceptos-retencion'], staleTime: 300_000, enabled: tipo !== 'PAGO_FACTURA',
    queryFn: () => apiClient.get(`${API}/retenciones/conceptos`).then(r => r.data as { tipo: TipoRetencion; nombre: string; conceptos: string[] }[]) })

  // Totales en vivo (el servidor los vuelve a calcular al guardar).
  const tarifa = (id: number | '') => Number((impuestos.data ?? []).find(i => i.id === id)?.porcentaje ?? 0)
  const subtotalLinea = (l: LineaCuenta) => r2(Number(l.cantidad || 0) * Number(l.valor || 0))
  const ivaLinea = (l: LineaCuenta) => l.impuesto_id === '' ? 0 : r2(subtotalLinea(l) * tarifa(l.impuesto_id) / 100)
  const subtotal = r2(tipo === 'PAGO_FACTURA'
    ? Object.values(montos).reduce((s, v) => s + Number(v || 0), 0)
    : tipo === 'ANTICIPO' ? Number(valorAnticipo || 0)
      : lineas.reduce((s, l) => s + subtotalLinea(l), 0))
  const iva = tipo === 'CUENTAS' ? r2(lineas.reduce((s, l) => s + ivaLinea(l), 0)) : 0
  const bruto = r2(subtotal + iva)
  // Base por omisión: el IVA para la ReteIVA, el subtotal para las demás.
  const basePorOmision = (t: TipoRetencion) => t === 'RETEIVA' ? iva : subtotal
  const valorRetencion = (r: Retencion) => r2(Number(r.base || basePorOmision(r.tipo)) * Number(r.porcentaje || 0) / 100)
  const conRetenciones = tipo !== 'PAGO_FACTURA'
  const totalRet = conRetenciones ? r2(retenciones.filter(r => !r.asumida).reduce((s, r) => s + valorRetencion(r), 0)) : 0
  const totalAsum = conRetenciones ? r2(retenciones.filter(r => r.asumida).reduce((s, r) => s + valorRetencion(r), 0)) : 0
  const neto = r2(bruto - totalRet)

  const sugerir = async (i: number, r: Retencion) => {
    try {
      const s = (await apiClient.get(`${API}/retenciones/sugerida`, { params: {
        tipo: r.tipo, base: r.base || basePorOmision(r.tipo) || 0, tercero_id: proveedor?.id,
        concepto: r.concepto || undefined, fecha } })).data
      // Si mientras llegaba la sugerencia la persona ya escribió el %, se respeta.
      setRetenciones(p => p.map((x, j) => j !== i ? x
        : x.porcentaje === r.porcentaje ? { ...x, porcentaje: String(Number(s.porcentaje)), motivo: s.motivo }
          : { ...x, motivo: s.motivo }))
    } catch { /* sin sugerencia: se digita a mano */ }
  }
  const cambiarRetencion = (i: number, cambio: Partial<Retencion>, recalcular = false) => {
    const nueva = { ...retenciones[i], ...cambio }
    setRetenciones(p => p.map((x, j) => j === i ? nueva : x))
    if (recalcular) sugerir(i, nueva)
  }
  const cambiarLinea = (i: number, cambio: Partial<LineaCuenta>) =>
    setLineas(p => p.map((x, j) => j === i ? { ...x, ...cambio } : x))

  const guardar = useMutation({
    mutationFn: (confirmar: boolean) => { setErrorServidor(null); return apiClient.post(API, {
      tipo_egreso: tipo, tercero_id: proveedor?.id ?? null, cuenta_bancaria_id: cuenta || null, fecha,
      forma_pago: forma || null, medio_pago: medio || null, moneda, centro_costo_id: centro || null,
      referencia: referencia || null, notas_adicionales: notas || null, comentario: comentario || null,
      confirmar_sobregiro: confirmar,
      facturas: tipo === 'PAGO_FACTURA'
        ? Object.entries(montos).filter(([, v]) => Number(v) !== 0 && v !== '').map(([id, v]) => ({ factura_id: Number(id), monto: v }))
        : [],
      valor: tipo === 'ANTICIPO' ? valorAnticipo || null : null,
      lineas: tipo === 'CUENTAS'
        ? lineas.filter(l => l.cuenta || l.valor).map(l => ({
          cuenta_id: l.cuenta?.id, descripcion: l.descripcion || null, cantidad: l.cantidad || 1,
          valor_unitario: l.valor || 0, impuesto_id: l.impuesto_id || null, centro_costo_id: l.centro || null }))
        : [],
      retenciones: conRetenciones ? retenciones.map(r => ({
        tipo: r.tipo, concepto: r.concepto || null, base: r.base || null,
        porcentaje: r.porcentaje === '' ? null : r.porcentaje, valor: valorRetencion(r), asumida: r.asumida })) : [],
    }) },
    onSuccess: r => {
      setSobregiro(null)
      toast.success(`Egreso ${r.data.numero} guardado`)
      for (const a of (r.data.advertencias ?? []) as string[]) toast(a, { icon: '⚠️' })
      qc.invalidateQueries({ queryKey: ['gastos-pagos'] })
      qc.invalidateQueries({ queryKey: ['erp-cxp-facturas'] })
      qc.invalidateQueries({ queryKey: ['erp-cuentas-bancarias'] })
      onGuardado(r.data.id)
    },
    onError: (e: any) => {
      // El servidor avisa el sobregiro y espera confirmación: no es un error.
      const d = e?.response?.data?.detail
      if (e?.response?.status === 409 && d?.requiere_confirmacion) { setSobregiro(d.mensaje); return }
      setSobregiro(null)
      // El error queda a la vista dentro del formulario, junto a Guardar.
      setErrorServidor(textoError(e, 'No se pudo guardar el pago'))
    },
  })

  const facturasFaltan = tipo === 'PAGO_FACTURA' && !Object.values(montos).some(v => Number(v) > 0)
  const cuentasFaltan = tipo === 'CUENTAS' && !lineas.some(l => l.cuenta && Number(l.valor) > 0)
  // Un monto que supera el saldo o no es positivo ya se marca en su campo; además impide guardar.
  const montosInvalidos = tipo === 'PAGO_FACTURA' && (facturas.data ?? []).some(f => {
    const v = montos[f.id]
    return v !== undefined && v !== '' && (Number(v) > Number(f.saldo) || Number(v) <= 0)
  })
  const listo = !!proveedor && !!cuenta && !!fecha && bruto > 0 && neto > 0 && !facturasFaltan && !cuentasFaltan && !montosInvalidos

  return (
    <Dialog open onClose={onClose} fullScreen aria-labelledby="titulo-egreso">
      <DialogTitle id="titulo-egreso" sx={{ display: 'flex', alignItems: 'center' }}>
        Nuevo pago
        <IconButton sx={{ ml: 'auto' }} onClick={onClose} aria-label="Cerrar"><Close /></IconButton>
      </DialogTitle>
      <DialogContent dividers>
        <Box sx={{ maxWidth: 1150, mx: 'auto' }}>
          <ToggleButtonGroup exclusive size="small" value={tipo} sx={{ mb: 2, flexWrap: 'wrap' }}
            onChange={(_, v) => v && setTipo(v)}>
            {(Object.keys(TIPOS) as TipoEgreso[]).map(t => (
              <ToggleButton key={t} value={t} data-prueba={`tipo-${t}`}>{TIPOS[t]}</ToggleButton>
            ))}
          </ToggleButtonGroup>
          <Typography variant="body2" sx={{ color: VAR.textoSecundario, mb: 2 }}>
            {tipo === 'PAGO_FACTURA' && 'Reparta el dinero entre las facturas por pagar del proveedor: el saldo completo o un abono.'}
            {tipo === 'ANTICIPO' && 'Dinero entregado antes de recibir la factura. Queda como activo (anticipos a proveedores) y se aplica después desde la factura de compra.'}
            {tipo === 'CUENTAS' && 'Un gasto sin factura causada (honorarios, arriendo, servicios). Elija la cuenta contable de cada valor.'}
          </Typography>

          <Grid container spacing={2}>
            <Grid item xs={12} md={6}>
              <Autocomplete options={proveedores.data ?? []} value={proveedor}
                onChange={(_, v) => { setProveedor(v); setMontos({}) }}
                onInputChange={(_, v, motivo) => motivo === 'input' && setBuscarProveedor(v)}
                getOptionLabel={c => `${c.razon_social} · ${c.numero_identificacion}${c.digito_verificacion ? `-${c.digito_verificacion}` : ''}`}
                isOptionEqualToValue={(a, b) => a.id === b.id} filterOptions={x => x}
                noOptionsText="Sin coincidencias. El proveedor debe estar registrado en Terceros."
                renderInput={p => <TextField {...p} required label="Proveedor" inputProps={{ ...p.inputProps, 'data-prueba': 'proveedor' }} />} />
              {proveedor && porLegalizar.data && Object.keys(porLegalizar.data).length > 0 && (
                <Typography variant="caption" sx={{ color: VAR.alertaTexto }}>
                  Anticipos por legalizar: {Object.entries(porLegalizar.data).map(([m, v]) => plata(v, m)).join(' · ')}
                </Typography>
              )}
            </Grid>
            <Grid item xs={12} md={3}>
              <FormControl fullWidth required>
                <InputLabel id="campo-cuenta">Cuenta bancaria o caja</InputLabel>
                <Select labelId="campo-cuenta" label="Cuenta bancaria o caja" value={cuenta} onChange={e => setCuenta(e.target.value as number)}
                  inputProps={{ 'data-prueba': 'cuenta' }}>
                  {cuentas.map(c => <MenuItem key={c.id} value={c.id}>{c.numero}{c.descripcion ? ` · ${c.descripcion}` : ''}</MenuItem>)}
                </Select>
              </FormControl>
            </Grid>
            <Grid item xs={12} md={3}>
              <TextField fullWidth required type="date" label="Fecha de pago" InputLabelProps={{ shrink: true }}
                value={fecha} onChange={e => setFecha(e.target.value)} />
            </Grid>
            <Grid item xs={12} md={3}>
              <SelectorCatalogo modulo="ERP" tipo="FORMA_PAGO" label="Forma de pago" valor={forma} onChange={v => setForma(v)} />
            </Grid>
            <Grid item xs={12} md={3}>
              <SelectorCatalogo modulo="ERP" tipo="MEDIO_PAGO" label="Medio de pago" valor={medio} onChange={v => setMedio(v)} />
            </Grid>
            <Grid item xs={6} md={2}>
              <FormControl fullWidth>
                <InputLabel id="campo-moneda">Moneda</InputLabel>
                <Select labelId="campo-moneda" label="Moneda" value={moneda} onChange={e => { setMoneda(String(e.target.value)); setMontos({}) }}>
                  {MONEDAS.map(m => <MenuItem key={m} value={m}>{m}</MenuItem>)}
                </Select>
              </FormControl>
            </Grid>
            <Grid item xs={6} md={2}>
              <FormControl fullWidth>
                <InputLabel id="campo-centro">Centro de costo</InputLabel>
                <Select labelId="campo-centro" label="Centro de costo" value={centro} onChange={e => setCentro(e.target.value as number)}>
                  <MenuItem value="">Ninguno</MenuItem>
                  {centros.map(c => <MenuItem key={c.id} value={c.id}>{c.codigo} · {c.nombre}</MenuItem>)}
                </Select>
              </FormControl>
            </Grid>
            <Grid item xs={12} md={2}>
              <TextField fullWidth label="Referencia" value={referencia} onChange={e => setReferencia(e.target.value)} />
            </Grid>
          </Grid>

          {/* Pago a facturas: facturas por pagar del proveedor */}
          {tipo === 'PAGO_FACTURA' && (
            <Seccion titulo="Facturas por pagar">
              {!proveedor ? <Typography variant="body2" sx={{ color: VAR.textoSecundario }}>Elija el proveedor para cargar sus facturas pendientes.</Typography>
                : facturas.isLoading ? <LinearProgress />
                  : (facturas.data ?? []).length === 0 ? <Typography variant="body2" sx={{ color: VAR.textoSecundario }}>El proveedor no tiene facturas por pagar en {moneda}.</Typography>
                    : (
                      <Box sx={{ overflowX: 'auto' }}>
                        <Table size="small">
                          <TableHead><TableRow>
                            <TableCell>Factura</TableCell><TableCell>Fecha</TableCell><TableCell>Vence</TableCell>
                            <TableCell align="right">Total</TableCell><TableCell align="right">Retenciones</TableCell>
                            <TableCell align="right">Saldo</TableCell><TableCell align="right" sx={{ minWidth: 170 }}>Monto a pagar</TableCell>
                          </TableRow></TableHead>
                          <TableBody>{(facturas.data ?? []).map(f => {
                            const monto = montos[f.id] ?? ''
                            const excede = Number(monto) > Number(f.saldo)
                            const negativo = monto !== '' && Number(monto) <= 0
                            return (
                              <TableRow key={f.id} data-prueba="fila-por-pagar">
                                <TableCell sx={{ fontWeight: 600 }}>{f.numero}</TableCell>
                                <TableCell>{f.fecha}</TableCell>
                                <TableCell sx={{ color: f.vencida ? '#DC2626' : undefined }}>{f.fecha_vencimiento}</TableCell>
                                <TableCell align="right">{plata(f.total, f.moneda)}</TableCell>
                                <TableCell align="right">{Number(f.retenciones) ? plata(f.retenciones, f.moneda) : '—'}</TableCell>
                                <TableCell align="right">{plata(f.saldo, f.moneda)}</TableCell>
                                <TableCell align="right">
                                  <Stack direction="row" spacing={0.5} alignItems="center" justifyContent="flex-end">
                                    <TextField size="small" type="number" value={monto} error={excede || negativo}
                                      helperText={excede ? 'Supera el saldo' : negativo ? 'Debe ser mayor que cero' : ''}
                                      onChange={e => setMontos(p => ({ ...p, [f.id]: e.target.value }))}
                                      inputProps={{ 'data-prueba': `monto-${f.numero}`, min: 0 }} sx={{ width: 140 }} />
                                    <Button size="small" onClick={() => setMontos(p => ({ ...p, [f.id]: String(Number(f.saldo)) }))}>Total</Button>
                                  </Stack>
                                </TableCell>
                              </TableRow>
                            )
                          })}</TableBody>
                        </Table>
                        <Typography variant="caption" sx={{ color: VAR.textoSecundario }}>
                          Las retenciones de cada factura se registran en la factura de compra; aquí solo se muestran.
                        </Typography>
                      </Box>
                    )}
            </Seccion>
          )}

          {tipo === 'ANTICIPO' && (
            <Seccion titulo="Valor del anticipo">
              <TextField type="number" required label="Valor entregado (antes de retenciones)" value={valorAnticipo}
                onChange={e => setValorAnticipo(e.target.value)} inputProps={{ 'data-prueba': 'valor-anticipo' }} sx={{ maxWidth: 320 }} fullWidth />
            </Seccion>
          )}

          {tipo === 'CUENTAS' && (
            <Seccion titulo="Cuentas contables">
              {lineas.map((l, i) => (
                <Grid container spacing={1} key={i} sx={{ mb: 1 }} alignItems="center">
                  <Grid item xs={12} md={3.5}>
                    <Autocomplete options={cuentasContables.data ?? []} value={l.cuenta}
                      onChange={(_, v) => cambiarLinea(i, { cuenta: v })}
                      onInputChange={(_, v, motivo) => motivo === 'input' && setBuscarCuenta(v)}
                      getOptionLabel={c => `${c.codigo} · ${c.nombre}`} isOptionEqualToValue={(a, b) => a.id === b.id}
                      filterOptions={x => x} noOptionsText="Escriba el código o el nombre de la cuenta"
                      renderInput={p => <TextField {...p} size="small" required label="Cuenta contable" />} />
                  </Grid>
                  <Grid item xs={12} md={2.5}>
                    <TextField size="small" fullWidth label="Descripción" value={l.descripcion}
                      onChange={e => cambiarLinea(i, { descripcion: e.target.value })} />
                  </Grid>
                  <Grid item xs={3} md={1}>
                    <TextField size="small" fullWidth type="number" label="Cant." value={l.cantidad}
                      onChange={e => cambiarLinea(i, { cantidad: e.target.value })} />
                  </Grid>
                  <Grid item xs={5} md={1.5}>
                    <TextField size="small" fullWidth type="number" label="Valor" value={l.valor}
                      onChange={e => cambiarLinea(i, { valor: e.target.value })} />
                  </Grid>
                  <Grid item xs={4} md={1.5}>
                    <FormControl size="small" fullWidth>
                      <InputLabel id={`linea-iva-${i}`}>IVA</InputLabel>
                      <Select labelId={`linea-iva-${i}`} label="IVA" value={l.impuesto_id}
                        onChange={e => cambiarLinea(i, { impuesto_id: e.target.value as number | '' })}>
                        <MenuItem value="">Sin IVA</MenuItem>
                        {(impuestos.data ?? []).map(t => <MenuItem key={t.id} value={t.id}>{t.nombre}</MenuItem>)}
                      </Select>
                    </FormControl>
                  </Grid>
                  <Grid item xs={9} md={1.5}>
                    <FormControl size="small" fullWidth>
                      <InputLabel id={`linea-cc-${i}`}>Centro de costo</InputLabel>
                      <Select labelId={`linea-cc-${i}`} label="Centro de costo" value={l.centro}
                        onChange={e => cambiarLinea(i, { centro: e.target.value as number | '' })}>
                        <MenuItem value="">—</MenuItem>
                        {centros.map(c => <MenuItem key={c.id} value={c.id}>{c.codigo}</MenuItem>)}
                      </Select>
                    </FormControl>
                  </Grid>
                  <Grid item xs={3} md={0.5}>
                    <IconButton aria-label="Quitar línea" disabled={lineas.length === 1}
                      onClick={() => setLineas(p => p.filter((_, j) => j !== i))}><Delete /></IconButton>
                  </Grid>
                </Grid>
              ))}
              <Button size="small" startIcon={<Add />} onClick={() => setLineas(p => [...p, { ...LINEA_VACIA }])}>
                Agregar cuenta
              </Button>
            </Seccion>
          )}

          {conRetenciones && (
            <Seccion titulo="Retenciones practicadas">
              {retenciones.map((r, i) => {
                const opciones = conceptos.data?.find(c => c.tipo === r.tipo)?.conceptos ?? []
                return (
                  <Grid container spacing={1} key={i} sx={{ mb: 1 }} alignItems="center">
                    <Grid item xs={12} md={2.5}>
                      <FormControl size="small" fullWidth>
                        <InputLabel id={`ret-tipo-${i}`}>Tipo de retención</InputLabel>
                        <Select labelId={`ret-tipo-${i}`} label="Tipo de retención" value={r.tipo}
                          onChange={e => cambiarRetencion(i, { tipo: e.target.value as TipoRetencion, concepto: '' }, true)}>
                          {(Object.keys(NOMBRE_RETENCION) as TipoRetencion[]).map(t => <MenuItem key={t} value={t}>{NOMBRE_RETENCION[t]}</MenuItem>)}
                        </Select>
                      </FormControl>
                    </Grid>
                    <Grid item xs={12} md={3}>
                      <FormControl size="small" fullWidth>
                        <InputLabel id={`ret-concepto-${i}`}>Concepto</InputLabel>
                        <Select labelId={`ret-concepto-${i}`} label="Concepto" value={r.concepto}
                          onChange={e => cambiarRetencion(i, { concepto: String(e.target.value) }, true)}>
                          {opciones.map(c => <MenuItem key={c} value={c}>{c}</MenuItem>)}
                        </Select>
                      </FormControl>
                    </Grid>
                    <Grid item xs={4} md={1.5}>
                      <TextField size="small" fullWidth type="number" label="Base" value={r.base}
                        placeholder={String(basePorOmision(r.tipo))}
                        onChange={e => cambiarRetencion(i, { base: e.target.value })} />
                    </Grid>
                    <Grid item xs={4} md={1}>
                      <TextField size="small" fullWidth type="number" label="%" value={r.porcentaje}
                        onChange={e => cambiarRetencion(i, { porcentaje: e.target.value })} />
                    </Grid>
                    <Grid item xs={4} md={1.5}>
                      <Typography variant="body2" sx={{ textAlign: 'right' }}>{plata(valorRetencion(r), moneda)}</Typography>
                    </Grid>
                    <Grid item xs={8} md={1.5}>
                      {permisos.asumidas && (
                        <Tooltip title="La empresa la paga como gasto y no la descuenta al proveedor.">
                          <FormControlLabel label="Asumida" control={
                            <Checkbox size="small" checked={r.asumida} data-prueba={`asumida-${i}`}
                              onChange={e => cambiarRetencion(i, { asumida: e.target.checked })} />} />
                        </Tooltip>
                      )}
                    </Grid>
                    <Grid item xs={4} md={1}>
                      <IconButton aria-label="Quitar retención" onClick={() => setRetenciones(p => p.filter((_, j) => j !== i))}><Delete /></IconButton>
                    </Grid>
                    {r.motivo && <Grid item xs={12}><Typography variant="caption" sx={{ color: VAR.textoSecundario }}>{r.motivo}</Typography></Grid>}
                  </Grid>
                )
              })}
              <Button size="small" startIcon={<Add />} data-prueba="agregar-retencion" onClick={() => {
                const nueva: Retencion = { tipo: 'RETEFUENTE', concepto: '', base: '', porcentaje: '', asumida: false }
                setRetenciones(p => [...p, nueva]); sugerir(retenciones.length, nueva)
              }}>Agregar retención</Button>
            </Seccion>
          )}

          <Box sx={{ mt: 3, ml: 'auto', maxWidth: 360 }}>
            {([
              ...(iva ? [['Subtotal', subtotal], ['IVA descontable', iva]] : []),
              ['Valor bruto', bruto],
              ...(totalRet ? [['Retenciones', -totalRet]] : []),
              ...(totalAsum ? [['Retenciones asumidas (no se descuentan)', totalAsum]] : []),
              ['Sale del banco', neto],
            ] as [string, number][]).map(([t, v]) => (
              <Box key={t} sx={{ display: 'flex', justifyContent: 'space-between', fontWeight: t === 'Sale del banco' ? 700 : 400 }}>
                <span>{t}</span><span data-prueba={`total-${t}`}>{plata(v, moneda)}</span></Box>
            ))}
          </Box>

          <Grid container spacing={2} sx={{ mt: 1 }}>
            <Grid item xs={12} md={6}>
              <TextField fullWidth multiline minRows={3} label="Notas para el proveedor" value={notas}
                onChange={e => setNotas(e.target.value)} helperText="Se imprimen en el PDF del egreso." />
            </Grid>
            <Grid item xs={12} md={6}>
              <TextField fullWidth multiline minRows={3} label="Comentario interno" value={comentario}
                onChange={e => setComentario(e.target.value)} helperText="Interno: no sale en el documento impreso." />
            </Grid>
          </Grid>
        </Box>
      </DialogContent>
      <DialogActions>
        {errorServidor && (
          <Alert severity="error" onClose={() => setErrorServidor(null)} sx={{ mr: 'auto', flex: 1 }} data-prueba="error-servidor">
            {errorServidor}
          </Alert>
        )}
        <Button onClick={onClose}>Cancelar</Button>
        <Button variant="contained" disabled={!listo || guardar.isPending} onClick={() => guardar.mutate(false)}
          data-prueba="guardar-egreso" sx={{ bgcolor: ERP_COLOR }}>Guardar</Button>
      </DialogActions>

      {sobregiro && (
        <Dialog open onClose={() => setSobregiro(null)} maxWidth="xs" fullWidth aria-labelledby="titulo-sobregiro">
          <DialogTitle id="titulo-sobregiro">La cuenta queda sobregirada</DialogTitle>
          <DialogContent>
            <Alert severity="warning">{sobregiro}</Alert>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setSobregiro(null)}>Revisar</Button>
            <Button variant="contained" color="warning" disabled={guardar.isPending} data-prueba="confirmar-sobregiro"
              onClick={() => guardar.mutate(true)}>Guardar de todas formas</Button>
          </DialogActions>
        </Dialog>
      )}
    </Dialog>
  )
}
