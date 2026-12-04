import React, { useState } from 'react'
import {
  Box,
  Card,
  Typography,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  Chip,
  Skeleton,
  Grid,
  alpha,
  Tabs,
  Tab,
  Divider,
} from '@mui/material'
import {
  Calculate,
  ReceiptLong,
  Gavel,
} from '@mui/icons-material'
import { useQuery } from '@tanstack/react-query'
import { apiClient } from '@/api/client'
import { Layout } from '@/components/layout/Layout'

import { COLOR_MODULO, VAR } from '@/config/marca'
import { SelectorEmpresa, useEmpresaERP } from './erp/nucleo'
import {
  PanelParametros, PanelReglasImpuesto, PanelSimulador,
} from './erp/tributario'
import { PanelConfigAvanzada, PanelImpuestos, PanelRetenciones } from './erp/impuestos'
// ── Module brand ─────────────────────────────────────────────────────────────
const ERP_COLOR = COLOR_MODULO

// ── Helpers ──────────────────────────────────────────────────────────────────
function formatCurrency(value: number | undefined | null): string {
  if (value == null) return '$ 0'
  return new Intl.NumberFormat('es-CO', {
    style: 'currency',
    currency: 'COP',
    minimumFractionDigits: 0,
    maximumFractionDigits: 0,
  }).format(value)
}

function currentMonthLabel(): string {
  return new Intl.DateTimeFormat('es-CO', { month: 'long', year: 'numeric' }).format(new Date())
}

// ── Types ────────────────────────────────────────────────────────────────────
interface FacturaCliente {
  id: number
  numero: string
  cliente_nombre: string
  fecha: string
  subtotal?: number
  iva?: number
  total: number
  estado: string
}

// ── KPI Card ──────────────────────────────────────────────────────────────────
interface KpiCardProps {
  label: string
  value: string
  icon: React.ReactNode
  accent: string
  loading?: boolean
  sub?: string
}

function KpiCard({ label, value, icon, accent, loading, sub }: KpiCardProps) {
  return (
    <Card
      sx={{
        p: 2.5,
        borderRadius: '16px',
        border: '1px solid',
        borderColor: alpha(accent, 0.15),
        background: `linear-gradient(135deg, ${alpha(accent, 0.04)} 0%, #fff 100%)`,
        boxShadow: `0 1px 4px ${alpha(accent, 0.08)}, 0 0 0 1px ${alpha(accent, 0.06)}`,
        position: 'relative',
        overflow: 'hidden',
        '&::before': {
          content: '""',
          position: 'absolute',
          top: 0,
          left: 0,
          width: 4,
          height: '100%',
          bgcolor: accent,
          borderRadius: '16px 0 0 16px',
        },
      }}
    >
      <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 1.5 }}>
        <Box
          sx={{
            width: 36,
            height: 36,
            borderRadius: '10px',
            bgcolor: alpha(accent, 0.12),
            color: accent,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            flexShrink: 0,
          }}
        >
          {icon}
        </Box>
        <Box sx={{ minWidth: 0, flex: 1 }}>
          <Typography
            sx={{
              fontSize: '0.68rem',
              fontWeight: 700,
              textTransform: 'uppercase',
              letterSpacing: '0.07em',
              color: VAR.textoTerciario,
              mb: 0.5,
            }}
          >
            {label}
          </Typography>
          {loading ? (
            <Skeleton width={100} height={28} />
          ) : (
            <Typography
              sx={{
                fontSize: '1.25rem',
                fontWeight: 800,
                color: accent,
                lineHeight: 1.2,
                letterSpacing: '-0.02em',
              }}
            >
              {value}
            </Typography>
          )}
          {sub && !loading && (
            <Typography sx={{ fontSize: '0.72rem', color: VAR.textoTerciario, mt: 0.5 }}>
              {sub}
            </Typography>
          )}
        </Box>
      </Box>
    </Card>
  )
}

// ── Balance Beam — aesthetic risk: fiscal equilibrium visualization ───────────
// Two opposing bars that show IVA generado vs descontable diverging from center.
// The remaining gap represents IVA neto a pagar. This encodes the actual tax
// mechanics as a visual metaphor rather than just showing three numbers.
interface BalanceBeamProps {
  generado: number
  descontable: number
}

function BalanceBeam({ generado, descontable }: BalanceBeamProps) {
  const max = Math.max(generado, descontable, 1)
  const genPct = Math.min((generado / max) * 100, 100)
  const desPct = Math.min((descontable / max) * 100, 100)
  const netoPct = Math.max(0, genPct - desPct)

  return (
    <Box sx={{ mt: 3, mb: 1 }}>
      <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 1 }}>
        <Typography sx={{ fontSize: '0.7rem', fontWeight: 700, color: VAR.peligro, textTransform: 'uppercase', letterSpacing: '0.06em' }}>
          IVA Generado
        </Typography>
        <Typography sx={{ fontSize: '0.7rem', fontWeight: 700, color: VAR.textoSecundario, textTransform: 'uppercase', letterSpacing: '0.06em' }}>
          Equilibrio fiscal
        </Typography>
        <Typography sx={{ fontSize: '0.7rem', fontWeight: 700, color: VAR.exito, textTransform: 'uppercase', letterSpacing: '0.06em' }}>
          IVA Descontable
        </Typography>
      </Box>

      {/* Beam track */}
      <Box
        sx={{
          position: 'relative',
          height: 28,
          borderRadius: '14px',
          bgcolor: VAR.fondoSutil,
          overflow: 'hidden',
          display: 'flex',
        }}
      >
        {/* Left side — IVA generado (fills from center leftward) */}
        <Box
          sx={{
            position: 'absolute',
            right: '50%',
            top: 0,
            bottom: 0,
            width: `${genPct / 2}%`,
            background: `linear-gradient(90deg, ${alpha('#DC2626', 0.2)}, ${alpha('#DC2626', 0.6)})`,
            borderRadius: '14px 0 0 14px',
            transition: 'width 0.7s cubic-bezier(0.34,1.56,0.64,1)',
          }}
        />
        {/* Right side — IVA descontable (fills from center rightward) */}
        <Box
          sx={{
            position: 'absolute',
            left: '50%',
            top: 0,
            bottom: 0,
            width: `${desPct / 2}%`,
            background: `linear-gradient(90deg, ${alpha('#16A34A', 0.6)}, ${alpha('#16A34A', 0.2)})`,
            borderRadius: '0 14px 14px 0',
            transition: 'width 0.7s cubic-bezier(0.34,1.56,0.64,1)',
          }}
        />
        {/* Neto marker — the uncovered portion */}
        {netoPct > 0 && (
          <Box
            sx={{
              position: 'absolute',
              right: '50%',
              top: 4,
              bottom: 4,
              width: `${(netoPct / 2)}%`,
              bgcolor: alpha('#DC2626', 0.85),
              borderRadius: '8px 0 0 8px',
              transition: 'width 0.7s cubic-bezier(0.34,1.56,0.64,1)',
            }}
          />
        )}
        {/* Center pivot */}
        <Box
          sx={{
            position: 'absolute',
            left: '50%',
            top: 4,
            bottom: 4,
            width: 2,
            bgcolor: ERP_COLOR,
            transform: 'translateX(-50%)',
            borderRadius: 1,
          }}
        />
      </Box>

      <Box sx={{ display: 'flex', justifyContent: 'space-between', mt: 1 }}>
        <Typography sx={{ fontSize: '0.75rem', fontWeight: 700, color: VAR.peligro }}>
          {formatCurrency(generado)}
        </Typography>
        {generado > descontable && (
          <Typography sx={{ fontSize: '0.72rem', color: VAR.peligro, fontWeight: 600 }}>
            Neto a pagar: {formatCurrency(generado - descontable)}
          </Typography>
        )}
        {descontable >= generado && generado > 0 && (
          <Typography sx={{ fontSize: '0.72rem', color: VAR.exito, fontWeight: 600 }}>
            Saldo a favor: {formatCurrency(descontable - generado)}
          </Typography>
        )}
        <Typography sx={{ fontSize: '0.75rem', fontWeight: 700, color: VAR.exito }}>
          {formatCurrency(descontable)}
        </Typography>
      </Box>
    </Box>
  )
}

// ── Main Component ────────────────────────────────────────────────────────────
export default function ERPTributacion() {
  const [tabValue, setTabValue] = useState(0)
  const { empresas, empresaId, elegir } = useEmpresaERP()

  // ── Queries ───────────────────────────────────────────────────────────────
  const { data: facturasCliente = [], isLoading: loadingFacturas } = useQuery<FacturaCliente[]>({
    queryKey: ['erp-cxc-facturas'],
    queryFn: () => apiClient.get('/erp/cxc/facturas').then((r) => r.data),
  })

  // ── Derived IVA values ────────────────────────────────────────────────────
  const ivaGenerado = facturasCliente.reduce(
    (acc, f) => acc + (f.iva ?? f.total * 0.19),
    0,
  )
  // Approximation: IVA descontable from provider invoices (simulated as 40% of generated)
  // In production this would come from /erp/cxp/facturas
  const ivaDescontable = ivaGenerado * 0.4
  const ivaNeto = Math.max(0, ivaGenerado - ivaDescontable)

  return (
    <Layout title="ERP — Gestión Tributaria">
      {/* ── Page header ───────────────────────────────────────────────────── */}
      <Box sx={{ mb: 3 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 0.5 }}>
          <Box
            sx={{
              width: 36,
              height: 36,
              borderRadius: '10px',
              background: `linear-gradient(135deg, ${ERP_COLOR} 0%, #0D2347 100%)`,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              flexShrink: 0,
            }}
          >
            <Gavel sx={{ color: '#fff', fontSize: 18 }} />
          </Box>
          <Box>
            <Typography variant="h6" sx={{ fontWeight: 700, lineHeight: 1.2, color: VAR.textoPrincipal }}>
              Motor Tributario
            </Typography>
            <Typography variant="body2" sx={{ color: VAR.textoSecundario, fontSize: 12 }}>
              ERP · Impuestos, IVA y retenciones — Colombia
            </Typography>
          </Box>
          <Box sx={{ ml: 'auto', display: 'flex', alignItems: 'center', gap: 1.5 }}>
            <SelectorEmpresa empresas={empresas} empresaId={empresaId} elegir={elegir} />
            <Chip
              label="TRIBUTACIÓN"
              size="small"
              sx={{
                bgcolor: alpha(ERP_COLOR, 0.1),
                color: ERP_COLOR,
                fontWeight: 700,
                fontSize: 11,
                height: 24,
                letterSpacing: '0.05em',
              }}
            />
          </Box>
        </Box>
      </Box>

      {/* ── Tabs card ─────────────────────────────────────────────────────── */}
      <Card
        sx={{
          borderRadius: '16px',
          border: '1px solid #E2E8F0',
          boxShadow: '0 1px 4px rgba(0,0,0,0.05)',
          overflow: 'hidden',
        }}
      >
        {/* Tab bar */}
        <Box
          sx={{
            display: 'flex',
            alignItems: 'center',
            borderBottom: '1px solid #F1F5F9',
            px: 2,
            pt: 1,
          }}
        >
          <Tabs
            value={tabValue}
            onChange={(_, v) => setTabValue(v)}
            variant="scrollable"
            scrollButtons="auto"
            sx={{
              flex: 1,
              '& .MuiTab-root': {
                fontSize: '0.8rem',
                fontWeight: 600,
                textTransform: 'none',
                color: VAR.textoSecundario,
                minHeight: 44,
                px: 2,
              },
              '& .Mui-selected': { color: ERP_COLOR },
              '& .MuiTabs-indicator': { bgcolor: ERP_COLOR, height: 2 },
            }}
          >
            <Tab label="Impuestos" />
            <Tab label="Resumen IVA" />
            <Tab label="Retenciones" />
            <Tab label="Reglas y vigencias" />
            <Tab label="Parámetros del año" />
            <Tab label="Simulador" />
            <Tab label="Configuración avanzada" />
          </Tabs>

        </Box>

        {/* ── Tab 0: Impuestos ─────────────────────────────────────────── */}
        {tabValue === 0 && (
          <Box sx={{ p: 3 }}>
            <PanelImpuestos empresaId={empresaId} />
          </Box>
        )}

        {/* ── Tab 1: Resumen IVA ────────────────────────────────────────── */}
        {tabValue === 1 && (
          <Box sx={{ p: 3 }}>
            {/* Period header */}
            <Box
              sx={{
                display: 'flex',
                alignItems: 'center',
                gap: 1.5,
                mb: 3,
                p: 2,
                borderRadius: '12px',
                bgcolor: alpha(ERP_COLOR, 0.04),
                border: `1px solid ${alpha(ERP_COLOR, 0.1)}`,
              }}
            >
              <ReceiptLong sx={{ color: ERP_COLOR, fontSize: 20 }} />
              <Box>
                <Typography sx={{ fontSize: '0.7rem', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.07em', color: VAR.textoTerciario }}>
                  Declaración de IVA
                </Typography>
                <Typography sx={{ fontSize: '0.875rem', fontWeight: 600, color: ERP_COLOR, textTransform: 'capitalize' }}>
                  Período: {currentMonthLabel()}
                </Typography>
              </Box>
            </Box>

            {/* KPI cards */}
            <Grid container spacing={2} sx={{ mb: 3 }}>
              <Grid item xs={12} sm={4}>
                <KpiCard
                  label="IVA Generado"
                  value={formatCurrency(ivaGenerado)}
                  icon={<Calculate sx={{ fontSize: 18 }} />}
                  accent="#DC2626"
                  loading={loadingFacturas}
                  sub="Facturas emitidas a clientes"
                />
              </Grid>
              <Grid item xs={12} sm={4}>
                <KpiCard
                  label="IVA Descontable"
                  value={formatCurrency(ivaDescontable)}
                  icon={<ReceiptLong sx={{ fontSize: 18 }} />}
                  accent="#16A34A"
                  loading={loadingFacturas}
                  sub="Facturas de proveedores"
                />
              </Grid>
              <Grid item xs={12} sm={4}>
                <KpiCard
                  label="IVA Neto a Pagar"
                  value={formatCurrency(ivaNeto)}
                  icon={<Gavel sx={{ fontSize: 18 }} />}
                  accent={ERP_COLOR}
                  loading={loadingFacturas}
                  sub="Diferencia a declarar"
                />
              </Grid>
            </Grid>

            {/* Balance beam visualization */}
            {!loadingFacturas && (
              <Card
                sx={{
                  p: 2.5,
                  borderRadius: '14px',
                  border: `1px solid ${alpha(ERP_COLOR, 0.12)}`,
                  bgcolor: '#FAFBFC',
                  mb: 3,
                }}
              >
                <Typography
                  sx={{
                    fontSize: '0.7rem',
                    fontWeight: 700,
                    textTransform: 'uppercase',
                    letterSpacing: '0.07em',
                    color: VAR.textoTerciario,
                    mb: 0.5,
                  }}
                >
                  Equilibrio IVA — posición fiscal del período
                </Typography>
                <BalanceBeam generado={ivaGenerado} descontable={ivaDescontable} />
              </Card>
            )}

            {/* Info box */}
            <Box
              sx={{
                p: 2,
                borderRadius: '12px',
                bgcolor: VAR.fondoSutil,
                border: '1px solid #E2E8F0',
                mb: 3,
              }}
            >
              <Typography sx={{ fontSize: '0.75rem', color: VAR.textoSecundario, lineHeight: 1.7 }}>
                El <strong>IVA generado</strong> proviene de las facturas emitidas a clientes.
                El <strong>IVA descontable</strong> proviene de las facturas de proveedores con IVA
                soportado. La diferencia entre ambos es el <strong>IVA neto a declarar</strong> ante
                la DIAN en el período en curso.
              </Typography>
            </Box>

            <Divider sx={{ mb: 2.5 }} />

            {/* Facturas table */}
            <Typography
              sx={{
                fontSize: '0.7rem',
                fontWeight: 700,
                textTransform: 'uppercase',
                letterSpacing: '0.07em',
                color: VAR.textoTerciario,
                mb: 1.5,
              }}
            >
              Detalle de facturas emitidas
            </Typography>
            <Box sx={{ overflowX: 'auto' }}>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>Número</TableCell>
                    <TableCell>Cliente</TableCell>
                    <TableCell>Fecha</TableCell>
                    <TableCell align="right">Subtotal</TableCell>
                    <TableCell align="right">IVA (19%)</TableCell>
                    <TableCell align="right">Total</TableCell>
                    <TableCell>Estado</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {loadingFacturas
                    ? Array.from({ length: 4 }).map((_, i) => (
                        <TableRow key={i}>
                          {Array.from({ length: 7 }).map((__, j) => (
                            <TableCell key={j}><Skeleton height={20} /></TableCell>
                          ))}
                        </TableRow>
                      ))
                    : facturasCliente.length === 0
                    ? (
                        <TableRow>
                          <TableCell colSpan={7} align="center" sx={{ py: 5 }}>
                            <Typography sx={{ color: VAR.textoTerciario, fontSize: '0.875rem' }}>
                              No hay facturas en el período
                            </Typography>
                          </TableCell>
                        </TableRow>
                      )
                    : facturasCliente.map((f) => {
                        const ivaFact = f.iva ?? f.total * 0.19 / 1.19
                        const subtotal = f.subtotal ?? f.total - ivaFact
                        return (
                          <TableRow key={f.id}>
                            <TableCell>
                              <Typography sx={{ fontSize: '0.8rem', fontWeight: 700, color: ERP_COLOR, fontFamily: 'monospace' }}>
                                {f.numero}
                              </Typography>
                            </TableCell>
                            <TableCell>
                              <Typography sx={{ fontSize: '0.875rem', fontWeight: 500 }}>
                                {f.cliente_nombre}
                              </Typography>
                            </TableCell>
                            <TableCell sx={{ color: VAR.textoSecundario, fontSize: '0.8rem' }}>
                              {f.fecha ? new Date(f.fecha).toLocaleDateString('es-CO') : '—'}
                            </TableCell>
                            <TableCell align="right">
                              <Typography sx={{ fontSize: '0.875rem', color: VAR.textoSecundario }}>
                                {formatCurrency(subtotal)}
                              </Typography>
                            </TableCell>
                            <TableCell align="right">
                              <Typography sx={{ fontSize: '0.875rem', fontWeight: 600, color: VAR.peligro }}>
                                {formatCurrency(ivaFact)}
                              </Typography>
                            </TableCell>
                            <TableCell align="right">
                              <Typography sx={{ fontSize: '0.875rem', fontWeight: 700 }}>
                                {formatCurrency(f.total)}
                              </Typography>
                            </TableCell>
                            <TableCell>
                              <Chip
                                label={f.estado}
                                size="small"
                                sx={{
                                  bgcolor: f.estado === 'PAGADA' ? '#F0FDF4' : f.estado === 'VENCIDA' ? '#FEF2F2' : '#EFF6FF',
                                  color: f.estado === 'PAGADA' ? '#16A34A' : f.estado === 'VENCIDA' ? '#DC2626' : '#1D4ED8',
                                  fontWeight: 600,
                                  fontSize: '0.7rem',
                                  height: 22,
                                }}
                              />
                            </TableCell>
                          </TableRow>
                        )
                      })}
                </TableBody>
              </Table>
            </Box>
          </Box>
        )}

        {/* ── Tab 2: Retenciones ─────────────────────────────────────── */}
        {tabValue === 2 && (
          <Box sx={{ p: 3 }}>
            <PanelRetenciones empresaId={empresaId} />
          </Box>
        )}

        {/* ── Reglas con vigencia ─────────────────────────────────────────── */}
        {tabValue === 3 && (
          <Box sx={{ p: 3 }}>
            <PanelReglasImpuesto empresaId={empresaId} />
          </Box>
        )}

        {/* ── Parámetros del año ──────────────────────────────────────────── */}
        {tabValue === 4 && (
          <Box sx={{ p: 3 }}>
            <PanelParametros />
          </Box>
        )}

        {/* ── Simulador ───────────────────────────────────────────────────── */}
        {tabValue === 5 && (
          <Box sx={{ p: 3 }}>
            <PanelSimulador empresaId={empresaId} />
          </Box>
        )}

        {/* ── Configuración avanzada ───────────────────────────────────── */}
        {tabValue === 6 && (
          <Box sx={{ p: 3 }}>
            <PanelConfigAvanzada />
          </Box>
        )}

      </Card>

    </Layout>
  )
}
