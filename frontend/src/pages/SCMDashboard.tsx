import React, { useEffect, useState } from 'react'
import {
  Box, Typography, Card, CardContent, Chip, CircularProgress, alpha, LinearProgress,
} from '@mui/material'
import Grid from '@mui/material/Grid2'
import { Grain, ShoppingCart, Pending, LocalShipping, Business, TrendingUp, Warning } from '@mui/icons-material'
import { Layout } from '@/components/layout/Layout'
import { getSCMDashboard, SCMDashboardData } from '@/api/scm'

import { COLOR_MODULO, VAR } from '@/config/marca'
const SCM_COLOR = COLOR_MODULO
const BORDER  = `rgba(12,77,140,0.25)`

const ESTADO_COLORS: Record<string, string> = {
  BORRADOR: '#64748b', PENDIENTE: '#f59e0b', APROBADA: '#22c55e', RECHAZADA: '#ef4444',
  CANCELADA: '#6b7280', ENVIADA: '#3b82f6', CONFIRMADA: '#8b5cf6',
  EN_TRANSITO: '#06b6d4', RECIBIDA_PARCIAL: '#f97316', RECIBIDA: '#10b981',
  CERRADA: '#475569', EN_PROCESO: '#3b82f6', COMPLETADA: '#22c55e',
}

interface KPIProps { label: string; value: string | number; icon: React.ReactNode; color: string; sub?: string }
function KPICard({ label, value, icon, color, sub }: KPIProps) {
  return (
    <Card sx={{ bgcolor: VAR.superficie, border: `1px solid ${alpha(color, 0.3)}`, borderRadius: 2 }}>
      <CardContent sx={{ p: '14px !important' }}>
        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
          <Box>
            <Typography sx={{ fontSize: 11, color: 'text.disabled', textTransform: 'uppercase', letterSpacing: 0.8, mb: 0.5 }}>{label}</Typography>
            <Typography className="text-gradient" sx={{ fontSize: 26, fontWeight: 800, color, lineHeight: 1, fontVariantNumeric: 'tabular-nums' }}>{value}</Typography>
            {sub && <Typography sx={{ fontSize: 11, color: 'text.disabled', mt: 0.5 }}>{sub}</Typography>}
          </Box>
          <Box sx={{ color: alpha(color, 0.45), '& svg': { fontSize: 26 } }}>{icon}</Box>
        </Box>
      </CardContent>
    </Card>
  )
}

function EstadoBar({ data, max }: { data: Record<string, number>; max: number }) {
  const entries = Object.entries(data)
  if (!entries.length) return <Typography sx={{ color: 'text.disabled', fontSize: 12 }}>Sin datos aún</Typography>
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
      {entries.map(([estado, cantidad]) => (
        <Box key={estado}>
          <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 0.5 }}>
            <Typography sx={{ fontSize: 12, color: 'text.secondary' }}>{estado.replace(/_/g, ' ')}</Typography>
            <Typography sx={{ fontSize: 12, fontWeight: 700, color: ESTADO_COLORS[estado] ?? '#94a3b8' }}>{cantidad}</Typography>
          </Box>
          <LinearProgress
            variant="determinate"
            value={Math.min(100, max > 0 ? (cantidad / max) * 100 : 0)}
            sx={{ height: 5, borderRadius: 2, bgcolor: '#E2E8F0', '& .MuiLinearProgress-bar': { bgcolor: ESTADO_COLORS[estado] ?? '#64748b' } }}
          />
        </Box>
      ))}
    </Box>
  )
}

export default function SCMDashboard() {
  const [data, setData]     = useState<SCMDashboardData | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    getSCMDashboard().then(setData).finally(() => setLoading(false))
  }, [])

  const kpis   = data?.kpis
  const maxOC  = data?.oc_por_estado  ? Math.max(...Object.values(data.oc_por_estado),  1) : 1
  const maxSol = data?.sol_por_estado ? Math.max(...Object.values(data.sol_por_estado), 1) : 1

  return (
    <Layout>
      <Box sx={{ p: 3, minHeight: '100vh' }}>

        {/* Header */}
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 3 }}>
          <Grain sx={{ color: SCM_COLOR, fontSize: 30 }} />
          <Box>
            <Typography variant="h5" sx={{ fontWeight: 800, color: 'text.primary', lineHeight: 1 }}>Torre de Control SCM</Typography>
            <Typography sx={{ fontSize: 12, color: 'text.disabled' }}>Supply Chain Management — visibilidad integral</Typography>
          </Box>
          <Chip label="SCM" size="small" sx={{ bgcolor: alpha(SCM_COLOR, 0.15), color: '#5B9BD5', fontWeight: 700, border: `1px solid ${alpha(SCM_COLOR, 0.35)}` }} />
        </Box>

        {loading ? (
          <Box sx={{ display: 'flex', justifyContent: 'center', py: 8 }}>
            <CircularProgress sx={{ color: SCM_COLOR }} />
          </Box>
        ) : (
          <>
            {/* KPIs */}
            <Grid container spacing={2} sx={{ mb: 3 }} className="anim-stagger">
              <Grid size={{ xs: 12, sm: 6, md: 4 }}>
                <KPICard label="Solicitudes pendientes" value={kpis?.solicitudes_pendientes ?? 0} icon={<Pending />} color="#f59e0b" sub={`de ${kpis?.total_solicitudes ?? 0} totales`} />
              </Grid>
              <Grid size={{ xs: 12, sm: 6, md: 4 }}>
                <KPICard label="Órdenes activas" value={kpis?.oc_abiertas ?? 0} icon={<ShoppingCart />} color={SCM_COLOR} sub="enviadas, confirmadas o en tránsito" />
              </Grid>
              <Grid size={{ xs: 12, sm: 6, md: 4 }}>
                <KPICard label="Proveedores activos" value={kpis?.proveedores_activos ?? 0} icon={<Business />} color="#22c55e" />
              </Grid>
              <Grid size={{ xs: 12, sm: 6, md: 4 }}>
                <KPICard
                  label="Valor OC en proceso"
                  value={`$${((kpis?.valor_oc_en_proceso ?? 0) / 1_000_000).toFixed(1)} M`}
                  icon={<TrendingUp />}
                  color="#8b5cf6"
                  sub="COP"
                />
              </Grid>
              <Grid size={{ xs: 12, sm: 6, md: 4 }}>
                <KPICard label="OC en tránsito" value={data?.oc_por_estado?.['EN_TRANSITO'] ?? 0} icon={<LocalShipping />} color="#06b6d4" />
              </Grid>
              <Grid size={{ xs: 12, sm: 6, md: 4 }}>
                <KPICard label="Total solicitudes" value={kpis?.total_solicitudes ?? 0} icon={<Warning />} color="#ef4444" sub="en todos los estados" />
              </Grid>
            </Grid>

            {/* Alertas: OC que el proveedor no confirma y proveedores sin evaluar,
                con los plazos de Configuración SCM. */}
            <Card sx={{ bgcolor: VAR.superficie, border: `1px solid ${BORDER}`, borderRadius: 2, mb: 3 }}>
              <CardContent>
                <Typography sx={{ fontWeight: 700, color: 'text.primary', fontSize: 14, mb: 0.5 }}>
                  Alertas ({data?.alertas?.length ?? 0})
                </Typography>
                <Typography sx={{ fontSize: 11.5, color: 'text.secondary', mb: 1.5 }}>
                  OC enviadas sin confirmar en {data?.parametros?.dias_oc_sin_confirmar ?? '—'} días · proveedores con compras sin evaluar en {data?.parametros?.dias_evaluacion_proveedor ?? '—'} días
                </Typography>
                {!data?.alertas?.length ? (
                  <Typography sx={{ fontSize: 13, color: 'text.disabled' }}>Sin alertas.</Typography>
                ) : data.alertas.slice(0, 12).map(a => (
                  <Box key={`${a.tipo}-${a.id}`} sx={{ display: 'flex', alignItems: 'center', gap: 1.5, py: 0.75, borderBottom: '1px solid #F1F5F9' }}>
                    <Chip size="small" label={a.tipo === 'OC_SIN_CONFIRMAR' ? 'OC' : 'Proveedor'}
                      sx={{ bgcolor: a.tipo === 'OC_SIN_CONFIRMAR' ? alpha('#f59e0b', 0.15) : alpha('#ef4444', 0.12), fontWeight: 700, fontSize: 11, height: 22 }} />
                    <Typography sx={{ fontSize: 13, fontWeight: 600, flex: 1 }}>{a.texto}</Typography>
                    <Typography sx={{ fontSize: 12, color: 'text.secondary' }}>{a.detalle}</Typography>
                  </Box>
                ))}
              </CardContent>
            </Card>

            {/* Estado charts */}
            <Grid container spacing={2}>
              <Grid size={{ xs: 12, md: 6 }}>
                <Card sx={{ bgcolor: VAR.superficie, border: `1px solid ${BORDER}`, borderRadius: 2 }}>
                  <CardContent>
                    <Typography sx={{ fontWeight: 700, color: 'text.primary', fontSize: 14, mb: 2 }}>Órdenes de Compra por Estado</Typography>
                    <EstadoBar data={data?.oc_por_estado ?? {}} max={maxOC} />
                  </CardContent>
                </Card>
              </Grid>
              <Grid size={{ xs: 12, md: 6 }}>
                <Card sx={{ bgcolor: VAR.superficie, border: `1px solid ${BORDER}`, borderRadius: 2 }}>
                  <CardContent>
                    <Typography sx={{ fontWeight: 700, color: 'text.primary', fontSize: 14, mb: 2 }}>Solicitudes por Estado</Typography>
                    <EstadoBar data={data?.sol_por_estado ?? {}} max={maxSol} />
                  </CardContent>
                </Card>
              </Grid>
            </Grid>
          </>
        )}
      </Box>
    </Layout>
  )
}
