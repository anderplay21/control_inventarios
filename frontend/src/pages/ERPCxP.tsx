import React, { useState } from 'react'
import {
  Box,
  Card,
  Typography,
  Button,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  Chip,
  Skeleton,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  TextField,
  Select,
  MenuItem,
  FormControl,
  InputLabel,
  alpha,
  Tabs,
  Tab,
  Alert,
} from '@mui/material'
import Grid from '@mui/material/Grid2'
import AddIcon from '@mui/icons-material/Add'
import PaymentIcon from '@mui/icons-material/Payment'
import WarningIcon from '@mui/icons-material/Warning'
import ScheduleIcon from '@mui/icons-material/Schedule'
import BusinessIcon from '@mui/icons-material/Business'
import MoneyOffIcon from '@mui/icons-material/MoneyOff'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { mensajeDeError } from '@/utils/errorApi'
import { apiClient as api } from '@/api/client'
import { Layout } from '@/components/layout/Layout'
import toast from 'react-hot-toast'
import { format } from 'date-fns'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { DetalleFacturaProveedor } from './erp/DetalleFacturaProveedor'

import { COLOR_MODULO } from '@/config/marca'
// ─── Constants ────────────────────────────────────────────────────────────────

const ERP_COLOR = COLOR_MODULO

// ─── Interfaces ───────────────────────────────────────────────────────────────

interface FacturaProveedor {
  id: number
  numero_proveedor: string
  proveedor_nombre: string
  proveedor_nit?: string
  fecha: string
  fecha_vencimiento: string
  subtotal: number
  retenciones?: number
  total: number
  neto_pagar: number
  saldo: number
  moneda?: string
  concepto?: string
  estado: 'BORRADOR' | 'EMITIDA' | 'PARCIALMENTE_PAGADA' | 'PENDIENTE' | 'PARCIAL' | 'PAGADA' | 'VENCIDA' | 'ANULADA'
}

interface Pago {
  id: number
  numero?: string
  fecha: string
  factura_proveedor_id?: number
  monto: number
  metodo_pago: 'TRANSFERENCIA' | 'CHEQUE' | 'EFECTIVO' | 'PSE'
  referencia?: string
  cuenta_bancaria_id?: number
  estado: string
  // El comprobante de egreso al que pertenece el pago.
  egreso_id?: number | null
  // joined from factura
  proveedor_nombre?: string
}

// ─── Empty forms ──────────────────────────────────────────────────────────────

const EMPTY_FACTURA = {
  numero_proveedor: '',
  proveedor_nombre: '',
  proveedor_nit: '',
  fecha: '',
  fecha_vencimiento: '',
  subtotal: '',
  total_impuestos: '',
  retenciones: '',
  total: '',
  moneda: 'COP',
  concepto: '',
  // Recepción del WMS que la factura cubre: salda la mercancía recibida por facturar.
  recepcion_wms_id: '',
}

interface RecepcionPorFacturar {
  id: number; numero: string; fecha: string; orden_compra: string | null
  proveedor: string | null; proveedor_nit: string | null; valor: number
}

// ─── Helpers ──────────────────────────────────────────────────────────────────

const formatCurrency = (v: number, moneda = 'COP') =>
  new Intl.NumberFormat('es-CO', {
    style: 'currency',
    currency: moneda,
    maximumFractionDigits: 0,
  }).format(v)

const formatDate = (d: string) => {
  try {
    return format(new Date(d), 'dd/MM/yyyy')
  } catch {
    return d
  }
}

const isVencida = (fecha_vencimiento: string, saldo: number): boolean => {
  if (saldo <= 0) return false
  try {
    return new Date(fecha_vencimiento) < new Date()
  } catch {
    return false
  }
}

const isPorVencer = (fecha_vencimiento: string, saldo: number): boolean => {
  if (saldo <= 0) return false
  try {
    const diff = new Date(fecha_vencimiento).getTime() - Date.now()
    return diff >= 0 && diff < 7 * 24 * 60 * 60 * 1000
  } catch {
    return false
  }
}

interface EstadoChipProps {
  estado: FacturaProveedor['estado']
}

const ESTADO_FACTURA: Record<
  FacturaProveedor['estado'],
  { bg: string; color: string; label: string }
> = {
  BORRADOR: { bg: '#F8FAFC', color: '#64748B', label: 'Borrador' },
  EMITIDA: { bg: '#EFF6FF', color: '#1D4ED8', label: 'Pendiente' },
  PARCIALMENTE_PAGADA: { bg: '#FFFBEB', color: '#B45309', label: 'Pago Parcial' },
  PENDIENTE: { bg: '#EFF6FF', color: '#1D4ED8', label: 'Pendiente' },
  PARCIAL: { bg: '#FFFBEB', color: '#B45309', label: 'Pago Parcial' },
  PAGADA: { bg: '#F0FDF4', color: '#15803D', label: 'Pagada' },
  VENCIDA: { bg: '#FEF2F2', color: '#DC2626', label: 'Vencida' },
  ANULADA: { bg: '#F8FAFC', color: '#64748B', label: 'Anulada' },
}

function EstadoChip({ estado }: EstadoChipProps) {
  const cfg = ESTADO_FACTURA[estado] ?? { bg: '#F1F5F9', color: '#64748B', label: estado }
  return (
    <Chip
      label={cfg.label}
      size="small"
      sx={{ bgcolor: cfg.bg, color: cfg.color, fontWeight: 700, fontSize: '0.72rem' }}
    />
  )
}

const METODO_PAGO_LABEL: Record<string, string> = {
  TRANSFERENCIA: 'Transferencia',
  CHEQUE: 'Cheque',
  EFECTIVO: 'Efectivo',
  PSE: 'PSE',
}

// ─── KPI Card ─────────────────────────────────────────────────────────────────

interface KpiCardProps {
  icon: React.ReactNode
  label: string
  value: string
  sub?: string
  accentColor: string
}

function KpiCard({ icon, label, value, sub, accentColor }: KpiCardProps) {
  return (
    <Card
      sx={{
        p: 2.5,
        display: 'flex',
        alignItems: 'flex-start',
        gap: 2,
        borderLeft: `4px solid ${accentColor}`,
        borderRadius: '12px',
        boxShadow: '0 1px 4px rgba(0,0,0,0.06), 0 0 0 1px rgba(0,0,0,0.04)',
      }}
    >
      <Box
        sx={{
          width: 44,
          height: 44,
          borderRadius: '10px',
          bgcolor: alpha(accentColor, 0.1),
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          flexShrink: 0,
          color: accentColor,
        }}
      >
        {icon}
      </Box>
      <Box>
        <Typography variant="caption" color="text.secondary" sx={{ textTransform: 'uppercase', letterSpacing: '0.06em', fontWeight: 600 }}>
          {label}
        </Typography>
        <Typography variant="h6" fontWeight={800} sx={{ color: accentColor, lineHeight: 1.2, mt: 0.25 }}>
          {value}
        </Typography>
        {sub && (
          <Typography variant="caption" color="text.secondary">
            {sub}
          </Typography>
        )}
      </Box>
    </Card>
  )
}

// ─── Main Component ───────────────────────────────────────────────────────────

export default function ERPCxP() {
  const queryClient = useQueryClient()

  // ── State ────────────────────────────────────────────────────────────────────
  const [tabValue, setTabValue] = useState(0)
  const [openNew, setOpenNew] = useState(false)
  const [filtroEstado, setFiltroEstado] = useState('')
  const [searchProv, setSearchProv] = useState('')

  const [facturaForm, setFacturaForm] = useState({ ...EMPTY_FACTURA })
  const navegar = useNavigate()
  // La factura abierta vive en la URL: el egreso enlaza aquí con ?factura=.
  const [params, setParams] = useSearchParams()
  const facturaAbierta = params.get('factura') ? Number(params.get('factura')) : null
  const abrirFactura = (id: number | null) => {
    const p = new URLSearchParams(params)
    if (id) p.set('factura', String(id)); else p.delete('factura')
    setParams(p, { replace: true })
  }

  // ── Queries ──────────────────────────────────────────────────────────────────

  const facturasQuery = useQuery<FacturaProveedor[]>({
    queryKey: ['erp-cxp-facturas'],
    queryFn: async () => {
      const res = await api.get('/erp/cxp/facturas')
      return res.data
    },
  })

  const porFacturarQuery = useQuery<RecepcionPorFacturar[]>({
    queryKey: ['erp-recepciones-por-facturar'],
    enabled: openNew,
    queryFn: async () => (await api.get('/erp/cxp/recepciones-por-facturar')).data,
  })
  const recepcionElegida = (porFacturarQuery.data ?? []).find((r) => String(r.id) === String(facturaForm.recepcion_wms_id))

  const pagosQuery = useQuery<Pago[]>({
    queryKey: ['erp-pagos'],
    queryFn: async () => {
      const res = await api.get('/erp/pagos', { params: { tipo: 'PAGO' } })
      return res.data
    },
  })

  // ── Mutations ────────────────────────────────────────────────────────────────

  const mutCrearFactura = useMutation({
    mutationFn: (data: typeof EMPTY_FACTURA) => api.post('/erp/cxp/facturas', {
      ...data, fecha_vencimiento: data.fecha_vencimiento || null,
      // Los campos vacíos van como 0: enviados como '' la API los rechazaba.
      subtotal: Number(data.subtotal) || 0,
      retenciones: Number(data.retenciones) || 0,
      total: Number(data.total) || 0,
      total_impuestos: Number(data.total_impuestos) || 0,
      recepcion_wms_id: data.recepcion_wms_id ? Number(data.recepcion_wms_id) : null,
    }),
    onSuccess: () => {
      toast.success('Factura registrada')
      queryClient.invalidateQueries({ queryKey: ['erp-recepciones-por-facturar'] })
      setOpenNew(false)
      setFacturaForm({ ...EMPTY_FACTURA })
      queryClient.invalidateQueries({ queryKey: ['erp-cxp-facturas'] })
    },
    onError: (err: any) => {
      toast.error(mensajeDeError(err, 'Error al registrar la factura'))
    },
  })

  // ── Derived data ─────────────────────────────────────────────────────────────

  const facturas = facturasQuery.data ?? []
  const pagos = pagosQuery.data ?? []

  const today = new Date()
  const thisMonthStart = new Date(today.getFullYear(), today.getMonth(), 1)

  // Igual que en cartera: los totales los suma la base. Calcularlos sobre la
  // lista obligaba a traerla entera y, con la lista ya paginada, darían mal.
  const { data: resumen } = useQuery<{
    facturas: number; por_pagar: number; con_saldo: number
    vencido: number; facturas_vencidas: number; vencen_en_ocho_dias: number
  }>({
    queryKey: ['erp-cxp-resumen'],
    queryFn: () => api.get('/erp/cxp/resumen').then((r) => r.data),
  })

  const totalPorPagar = resumen?.por_pagar ?? 0
  const countVencidas = resumen?.facturas_vencidas ?? 0
  const countPorVencer = resumen?.vencen_en_ocho_dias ?? 0
  const pagadasEsteMes = pagos.filter((p) => {
    try { return new Date(p.fecha) >= thisMonthStart } catch { return false }
  }).length

  const facturasFiltradas = facturas.filter((f) => {
    const matchEstado = !filtroEstado || f.estado === filtroEstado
    const matchProv = !searchProv || f.proveedor_nombre.toLowerCase().includes(searchProv.toLowerCase())
    return matchEstado && matchProv
  })

  // ── Render ───────────────────────────────────────────────────────────────────

  return (
    <Layout title="ERP — Cuentas por Pagar">
      <Box sx={{ p: { xs: 2, sm: 3 }, bgcolor: '#F0F2F5', minHeight: '100vh' }}>

        {/* ── Header ─────────────────────────────────────────────────────────── */}
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, mb: 3 }}>
          <Box
            sx={{
              width: 44,
              height: 44,
              borderRadius: '10px',
              bgcolor: ERP_COLOR,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
            }}
          >
            <PaymentIcon sx={{ color: '#fff', fontSize: 24 }} />
          </Box>
          <Box>
            <Typography variant="h5" fontWeight={800} sx={{ color: ERP_COLOR, letterSpacing: '-0.01em' }}>
              Cuentas por Pagar
            </Typography>
            <Typography variant="body2" color="text.secondary">
              Gestión de facturas y pagos a proveedores
            </Typography>
          </Box>
        </Box>

        {/* ── KPI Cards ──────────────────────────────────────────────────────── */}
        <Grid container spacing={2} sx={{ mb: 3 }}>
          <Grid size={{ xs: 12, sm: 6, md: 3 }}>
            <KpiCard
              icon={<BusinessIcon />}
              label="Total por Pagar"
              value={formatCurrency(totalPorPagar)}
              sub={`${resumen?.con_saldo ?? 0} facturas activas`}
              accentColor="#EA580C"
            />
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 3 }}>
            <KpiCard
              icon={<WarningIcon />}
              label="Vencidas"
              value={String(countVencidas)}
              sub="saldo pendiente expirado"
              accentColor="#DC2626"
            />
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 3 }}>
            <KpiCard
              icon={<ScheduleIcon />}
              label="Por Vencer"
              value={String(countPorVencer)}
              sub="vencen en menos de 7 días"
              accentColor="#D97706"
            />
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 3 }}>
            <KpiCard
              icon={<MoneyOffIcon />}
              label="Pagadas este mes"
              value={String(pagadasEsteMes)}
              sub="transacciones confirmadas"
              accentColor="#16A34A"
            />
          </Grid>
        </Grid>

        {/* ── Tabs ───────────────────────────────────────────────────────────── */}
        <Tabs
          value={tabValue}
          onChange={(_, v) => setTabValue(v)}
          sx={{
            mb: 3,
            borderBottom: 1,
            borderColor: 'divider',
            '& .MuiTabs-indicator': { bgcolor: ERP_COLOR },
          }}
        >
          {['Facturas de Proveedor', 'Programar Pagos'].map((label) => (
            <Tab
              key={label}
              label={label}
              sx={{
                textTransform: 'none',
                fontWeight: 600,
                fontSize: '0.875rem',
                '&.Mui-selected': { color: ERP_COLOR },
              }}
            />
          ))}
        </Tabs>

        {/* ════════════════════════════════════════════════════════════════════ */}
        {/* TAB 0 — Facturas de Proveedor                                       */}
        {/* ════════════════════════════════════════════════════════════════════ */}
        {tabValue === 0 && (
          <Box>
            {/* Filter / action bar */}
            <Card sx={{ mb: 2, p: 2 }}>
              <Grid container spacing={2} alignItems="center">
                <Grid size={{ xs: 12, md: 4 }}>
                  <TextField
                    fullWidth
                    size="small"
                    label="Buscar proveedor"
                    value={searchProv}
                    onChange={(e) => setSearchProv(e.target.value)}
                  />
                </Grid>
                <Grid size={{ xs: 12, md: 3 }}>
                  <FormControl fullWidth size="small">
                    <InputLabel>Estado</InputLabel>
                    <Select
                      label="Estado"
                      value={filtroEstado}
                      onChange={(e) => setFiltroEstado(e.target.value)}
                    >
                      <MenuItem value="">Todos</MenuItem>
                      {Object.entries(ESTADO_FACTURA).map(([k, v]) => (
                        <MenuItem key={k} value={k}>{v.label}</MenuItem>
                      ))}
                    </Select>
                  </FormControl>
                </Grid>
                <Grid size={{ xs: 12, md: 5 }} sx={{ display: 'flex', justifyContent: { md: 'flex-end' } }}>
                  <Button
                    variant="contained"
                    startIcon={<AddIcon />}
                    onClick={() => setOpenNew(true)}
                    sx={{ bgcolor: ERP_COLOR, '&:hover': { bgcolor: '#142D54' } }}
                  >
                    Registrar Factura
                  </Button>
                </Grid>
              </Grid>
            </Card>

            <Card>
              <Box sx={{ overflowX: 'auto' }}>
                <Table size="small">
                  <TableHead>
                    <TableRow>
                      {[
                        'Número Prov.',
                        'Proveedor',
                        'NIT',
                        'Fecha',
                        'Vencimiento',
                        'Total',
                        'Neto Pagar',
                        'Saldo',
                        'Estado',
                      ].map((h) => (
                        <TableCell key={h}>{h}</TableCell>
                      ))}
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {facturasQuery.isLoading
                      ? Array.from({ length: 6 }).map((_, i) => (
                          <TableRow key={i}>
                            {Array.from({ length: 9 }).map((__, ci) => (
                              <TableCell key={ci}>
                                <Skeleton variant="text" />
                              </TableCell>
                            ))}
                          </TableRow>
                        ))
                      : facturasFiltradas.map((f) => {
                          const vencida = isVencida(f.fecha_vencimiento, f.saldo)
                          return (
                            <TableRow
                              key={f.id}
                              hover
                              onClick={() => abrirFactura(f.id)}
                              data-prueba="fila-factura-proveedor"
                              sx={{
                                cursor: 'pointer',
                                bgcolor: vencida ? alpha('#DC2626', 0.04) : undefined,
                                '&:hover': {
                                  bgcolor: vencida ? alpha('#DC2626', 0.07) : undefined,
                                },
                              }}
                            >
                              <TableCell sx={{ fontWeight: 600, fontFamily: 'monospace', fontSize: '0.8rem' }}>
                                {f.numero_proveedor}
                              </TableCell>
                              <TableCell sx={{ fontWeight: 500 }}>{f.proveedor_nombre}</TableCell>
                              <TableCell sx={{ color: 'text.secondary', fontSize: '0.8rem' }}>
                                {f.proveedor_nit ?? '—'}
                              </TableCell>
                              <TableCell sx={{ whiteSpace: 'nowrap' }}>{formatDate(f.fecha)}</TableCell>
                              <TableCell
                                sx={{
                                  whiteSpace: 'nowrap',
                                  color: vencida ? '#DC2626' : undefined,
                                  fontWeight: vencida ? 700 : undefined,
                                }}
                              >
                                {formatDate(f.fecha_vencimiento)}
                              </TableCell>
                              <TableCell sx={{ whiteSpace: 'nowrap' }}>
                                {formatCurrency(f.total, f.moneda)}
                              </TableCell>
                              <TableCell sx={{ whiteSpace: 'nowrap' }}>
                                {formatCurrency(f.neto_pagar, f.moneda)}
                              </TableCell>
                              <TableCell
                                sx={{
                                  whiteSpace: 'nowrap',
                                  fontWeight: 700,
                                  color: f.saldo > 0 ? ERP_COLOR : '#16A34A',
                                }}
                              >
                                {formatCurrency(f.saldo, f.moneda)}
                              </TableCell>
                              <TableCell>
                                <EstadoChip estado={f.estado} />
                              </TableCell>
                            </TableRow>
                          )
                        })}
                    {!facturasQuery.isLoading && facturasFiltradas.length === 0 && (
                      <TableRow>
                        <TableCell colSpan={9} align="center">
                          <Typography color="text.secondary" py={3} variant="body2">
                            Sin facturas que coincidan con los filtros
                          </Typography>
                        </TableCell>
                      </TableRow>
                    )}
                  </TableBody>
                </Table>
              </Box>
            </Card>
          </Box>
        )}

        {/* ════════════════════════════════════════════════════════════════════ */}
        {/* TAB 1 — Pagos Realizados                                            */}
        {/* ════════════════════════════════════════════════════════════════════ */}
        {tabValue === 1 && (
          <Box>
            <Box sx={{ display: 'flex', justifyContent: 'flex-end', mb: 2 }}>
              <Button
                variant="contained"
                startIcon={<PaymentIcon />}
                onClick={() => navegar('/erp/gastos/pagos')}
                sx={{ bgcolor: ERP_COLOR, '&:hover': { bgcolor: '#142D54' } }}
              >
                Registrar pago en Gastos · Pagos
              </Button>
            </Box>

            <Card>
              <Box sx={{ overflowX: 'auto' }}>
                <Table size="small">
                  <TableHead>
                    <TableRow>
                      {[
                        'Número',
                        'Fecha',
                        'Proveedor',
                        'Monto',
                        'Método',
                        'Referencia',
                        'Estado',
                      ].map((h) => (
                        <TableCell key={h}>{h}</TableCell>
                      ))}
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {pagosQuery.isLoading
                      ? Array.from({ length: 6 }).map((_, i) => (
                          <TableRow key={i}>
                            {Array.from({ length: 7 }).map((__, ci) => (
                              <TableCell key={ci}>
                                <Skeleton variant="text" />
                              </TableCell>
                            ))}
                          </TableRow>
                        ))
                      : pagos.map((p) => {
                          const facturaRef = facturas.find((f) => f.id === p.factura_proveedor_id)
                          return (
                            <TableRow key={p.id} hover>
                              <TableCell sx={{ fontFamily: 'monospace', fontSize: '0.8rem', fontWeight: 600 }}>
                                {p.egreso_id ? (
                                  <Box component="a" href={`/erp/gastos/pagos?egreso=${p.egreso_id}`}
                                    onClick={(e: React.MouseEvent) => { e.preventDefault(); navegar(`/erp/gastos/pagos?egreso=${p.egreso_id}`) }}
                                    sx={{ color: ERP_COLOR }}>{p.numero ?? `#${p.id}`}</Box>
                                ) : (p.numero ?? `#${p.id}`)}
                              </TableCell>
                              <TableCell sx={{ whiteSpace: 'nowrap' }}>{formatDate(p.fecha)}</TableCell>
                              <TableCell>
                                {p.proveedor_nombre ?? facturaRef?.proveedor_nombre ?? '—'}
                              </TableCell>
                              <TableCell sx={{ fontWeight: 700, whiteSpace: 'nowrap', color: ERP_COLOR }}>
                                {formatCurrency(p.monto)}
                              </TableCell>
                              <TableCell>
                                <Chip
                                  label={METODO_PAGO_LABEL[p.metodo_pago] ?? p.metodo_pago}
                                  size="small"
                                  variant="outlined"
                                  sx={{ fontWeight: 600, fontSize: '0.72rem' }}
                                />
                              </TableCell>
                              <TableCell sx={{ color: 'text.secondary', fontSize: '0.8rem' }}>
                                {p.referencia ?? '—'}
                              </TableCell>
                              <TableCell>
                                <Chip
                                  label={p.estado}
                                  size="small"
                                  sx={{
                                    bgcolor: p.estado === 'CONFIRMADO' ? '#F0FDF4' : alpha(ERP_COLOR, 0.08),
                                    color: p.estado === 'CONFIRMADO' ? '#15803D' : ERP_COLOR,
                                    fontWeight: 700,
                                    fontSize: '0.72rem',
                                  }}
                                />
                              </TableCell>
                            </TableRow>
                          )
                        })}
                    {!pagosQuery.isLoading && pagos.length === 0 && (
                      <TableRow>
                        <TableCell colSpan={7} align="center">
                          <Typography color="text.secondary" py={3} variant="body2">
                            Sin pagos registrados
                          </Typography>
                        </TableCell>
                      </TableRow>
                    )}
                  </TableBody>
                </Table>
              </Box>
            </Card>
          </Box>
        )}

        {/* ════════════════════════════════════════════════════════════════════ */}
        {/* Dialog — Registrar Factura                                          */}
        {/* ════════════════════════════════════════════════════════════════════ */}
        <Dialog
          open={openNew}
          onClose={() => { setOpenNew(false); setFacturaForm({ ...EMPTY_FACTURA }) }}
          maxWidth="md"
          fullWidth
        >
          <DialogTitle sx={{ fontWeight: 700, color: ERP_COLOR }}>
            Registrar Factura de Proveedor
          </DialogTitle>
          <DialogContent dividers>
            <Grid container spacing={2} sx={{ pt: 1 }}>
              <Grid size={{ xs: 12 }}>
                <TextField
                  select fullWidth size="small" label="Mercancía recibida en el WMS (opcional)"
                  value={facturaForm.recepcion_wms_id}
                  helperText={(porFacturarQuery.data ?? []).length
                    ? 'Si la factura es de mercancía que entró a la bodega, elija la recepción: así no se carga a gasto.'
                    : 'No hay recepciones del WMS pendientes de factura.'}
                  onChange={(e) => {
                    const r = (porFacturarQuery.data ?? []).find((x) => String(x.id) === e.target.value)
                    setFacturaForm((f) => r ? {
                      ...f, recepcion_wms_id: String(r.id), proveedor_nombre: r.proveedor ?? f.proveedor_nombre,
                      proveedor_nit: r.proveedor_nit ?? f.proveedor_nit, subtotal: String(r.valor),
                      concepto: `Mercancía de la recepción ${r.numero}${r.orden_compra ? ` (OC ${r.orden_compra})` : ''}`,
                    } : { ...f, recepcion_wms_id: '' })
                  }}
                >
                  <MenuItem value="">Ninguna: es un gasto o servicio</MenuItem>
                  {(porFacturarQuery.data ?? []).map((r) => (
                    <MenuItem key={r.id} value={String(r.id)}>
                      {r.numero} · {r.proveedor ?? 'sin proveedor'} · {r.fecha} · {formatCurrency(r.valor, 'COP')}
                    </MenuItem>
                  ))}
                </TextField>
                {recepcionElegida && (
                  <Alert severity="info" sx={{ mt: 1 }}>
                    Salda {formatCurrency(recepcionElegida.valor, 'COP')} de «mercancía recibida por facturar» (220510).
                    Si el subtotal de la factura es distinto, la diferencia de precio va a gasto.
                  </Alert>
                )}
              </Grid>
              <Grid size={{ xs: 12, md: 6 }}>
                <TextField
                  fullWidth size="small" label="Número Proveedor *"
                  value={facturaForm.numero_proveedor}
                  onChange={(e) => setFacturaForm((f) => ({ ...f, numero_proveedor: e.target.value }))}
                />
              </Grid>
              <Grid size={{ xs: 12, md: 6 }}>
                <TextField
                  fullWidth size="small" label="Nombre Proveedor *"
                  value={facturaForm.proveedor_nombre}
                  onChange={(e) => setFacturaForm((f) => ({ ...f, proveedor_nombre: e.target.value }))}
                />
              </Grid>
              <Grid size={{ xs: 12, md: 4 }}>
                <TextField
                  fullWidth size="small" label="NIT Proveedor"
                  value={facturaForm.proveedor_nit}
                  onChange={(e) => setFacturaForm((f) => ({ ...f, proveedor_nit: e.target.value }))}
                />
              </Grid>
              <Grid size={{ xs: 12, md: 4 }}>
                <TextField
                  fullWidth size="small" label="Fecha *" type="date"
                  InputLabelProps={{ shrink: true }}
                  value={facturaForm.fecha}
                  onChange={(e) => setFacturaForm((f) => ({ ...f, fecha: e.target.value }))}
                />
              </Grid>
              <Grid size={{ xs: 12, md: 4 }}>
                <TextField
                  fullWidth size="small" label="Fecha Vencimiento" type="date"
                  helperText="Vacío: según los días de crédito de Configuración"
                  InputLabelProps={{ shrink: true }}
                  value={facturaForm.fecha_vencimiento}
                  onChange={(e) => setFacturaForm((f) => ({ ...f, fecha_vencimiento: e.target.value }))}
                />
              </Grid>
              <Grid size={{ xs: 12, md: 4 }}>
                <TextField
                  fullWidth size="small" label="Subtotal *" type="number"
                  value={facturaForm.subtotal}
                  onChange={(e) => setFacturaForm((f) => ({ ...f, subtotal: e.target.value }))}
                />
              </Grid>
              <Grid size={{ xs: 12, md: 4 }}>
                <TextField
                  fullWidth size="small" label="IVA" type="number"
                  value={facturaForm.total_impuestos}
                  onChange={(e) => setFacturaForm((f) => ({ ...f, total_impuestos: e.target.value }))}
                />
              </Grid>
              <Grid size={{ xs: 12, md: 4 }}>
                <TextField
                  fullWidth size="small" label="Retenciones" type="number"
                  value={facturaForm.retenciones}
                  onChange={(e) => setFacturaForm((f) => ({ ...f, retenciones: e.target.value }))}
                />
              </Grid>
              <Grid size={{ xs: 12, md: 4 }}>
                <TextField
                  fullWidth size="small" label="Total *" type="number"
                  value={facturaForm.total}
                  onChange={(e) => setFacturaForm((f) => ({ ...f, total: e.target.value }))}
                />
              </Grid>
              <Grid size={{ xs: 12, md: 4 }}>
                <FormControl fullWidth size="small">
                  <InputLabel>Moneda</InputLabel>
                  <Select
                    label="Moneda"
                    value={facturaForm.moneda}
                    onChange={(e) => setFacturaForm((f) => ({ ...f, moneda: e.target.value }))}
                  >
                    <MenuItem value="COP">COP</MenuItem>
                    <MenuItem value="USD">USD</MenuItem>
                    <MenuItem value="EUR">EUR</MenuItem>
                  </Select>
                </FormControl>
              </Grid>
              <Grid size={{ xs: 12, md: 8 }}>
                <TextField
                  fullWidth size="small" label="Concepto"
                  value={facturaForm.concepto}
                  onChange={(e) => setFacturaForm((f) => ({ ...f, concepto: e.target.value }))}
                />
              </Grid>
            </Grid>
          </DialogContent>
          <DialogActions sx={{ px: 3, pb: 2 }}>
            <Button onClick={() => { setOpenNew(false); setFacturaForm({ ...EMPTY_FACTURA }) }}>
              Cancelar
            </Button>
            <Button
              variant="contained"
              disabled={mutCrearFactura.isPending}
              onClick={() => mutCrearFactura.mutate(facturaForm)}
              sx={{ bgcolor: ERP_COLOR, '&:hover': { bgcolor: '#142D54' } }}
            >
              {mutCrearFactura.isPending ? 'Guardando...' : 'Registrar Factura'}
            </Button>
          </DialogActions>
        </Dialog>

        {facturaAbierta && <DetalleFacturaProveedor id={facturaAbierta} onClose={() => abrirFactura(null)} />}

      </Box>
    </Layout>
  )
}
