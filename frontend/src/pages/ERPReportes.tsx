import React, { useState } from 'react'
import {
  Box, Card, Chip, Grid, Skeleton, Stack, Tab, Tabs, Typography, alpha,
} from '@mui/material'
import { AccountBalance, Assessment, TrendingDown, TrendingUp } from '@mui/icons-material'
import { useQuery } from '@tanstack/react-query'
import { apiClient } from '@/api/client'
import { Layout } from '@/components/layout/Layout'
import { COLOR_MODULO, VAR } from '@/config/marca'
import { PanelLibros, SelectorEmpresa, useEmpresaERP } from './erp/nucleo'
import { ReporteFormulario, ReporteImpuestos } from './erp/fiscal'
import { ReporteCertificados, ReporteExogena } from './erp/exogena'
import {
  ReporteAuxiliarTercero, ReporteBalanceTercero, ReporteEstadoResultados, ReporteFlujo,
  ReporteMovimientosTercero, ReporteSituacion,
} from './erp/reportes'

const ERP_COLOR = COLOR_MODULO

interface KPIFinanciero { nombre: string; valor: number; unidad: string; variacion: number; benchmark: string }

const fmtPct = (v: number) => `${v >= 0 ? '+' : ''}${v.toFixed(1)}%`

function KPIs() {
  // Todavía sale de la ruta antigua `/erp/reportes/kpis`.
  const { data: kpis = [], isLoading } = useQuery<KPIFinanciero[]>({
    queryKey: ['erp-kpis-financieros'],
    queryFn: () => apiClient.get('/erp/reportes/kpis').then(r => r.data),
  })
  return (
    <Grid container spacing={2}>
      {isLoading ? Array.from({ length: 6 }).map((_, i) => (
        <Grid item xs={12} sm={6} md={4} key={i}><Skeleton height={100} sx={{ borderRadius: '14px' }} /></Grid>
      )) : kpis.length === 0 ? (
        <Grid item xs={12}><Box sx={{ textAlign: 'center', py: 6 }}>
          <AccountBalance sx={{ fontSize: 40, color: '#CBD5E1', mb: 1 }} />
          <Typography sx={{ color: VAR.textoTerciario }}>No hay KPIs disponibles</Typography></Box></Grid>
      ) : kpis.map(kpi => (
        <Grid item xs={12} sm={6} md={4} key={kpi.nombre}>
          <Card sx={{ p: 2.5, borderRadius: '14px', border: `1px solid ${alpha(ERP_COLOR, 0.1)}` }}>
            <Typography sx={{ fontSize: '0.68rem', fontWeight: 700, textTransform: 'uppercase', color: VAR.textoTerciario, mb: 0.5 }}>
              {kpi.nombre}</Typography>
            <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 0.5, mb: 0.5 }}>
              <Typography sx={{ fontSize: '1.5rem', fontWeight: 800, color: ERP_COLOR, fontFamily: 'monospace' }}>
                {kpi.valor.toFixed(1)}</Typography>
              <Typography sx={{ fontSize: '0.85rem', color: VAR.textoTerciario }}>{kpi.unidad}</Typography>
            </Box>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
              {kpi.variacion >= 0 ? <TrendingUp sx={{ fontSize: 14, color: VAR.exito }} />
                : <TrendingDown sx={{ fontSize: 14, color: VAR.peligro }} />}
              <Typography sx={{ fontSize: '0.72rem', color: kpi.variacion >= 0 ? '#16A34A' : '#DC2626' }}>
                {fmtPct(kpi.variacion)} vs período anterior</Typography>
            </Box>
            <Typography sx={{ fontSize: '0.68rem', color: VAR.textoTerciario, mt: 0.5 }}>Benchmark: {kpi.benchmark}</Typography>
          </Card>
        </Grid>
      ))}
    </Grid>
  )
}

type Reporte = { clave: string; titulo: string; ver: (empresaId: number | null) => React.ReactNode }

const CATEGORIAS: { titulo: string; reportes: Reporte[] }[] = [
  { titulo: 'Contables', reportes: [
    { clave: 'balance', titulo: 'Balance de prueba y mayor', ver: e => <PanelLibros empresaId={e} /> },
    { clave: 'balance-tercero', titulo: 'Balance por tercero', ver: e => <ReporteBalanceTercero empresaId={e} /> },
    { clave: 'auxiliar', titulo: 'Auxiliar por tercero', ver: e => <ReporteAuxiliarTercero empresaId={e} /> },
    { clave: 'movimientos', titulo: 'Movimientos por cuenta y tercero',
      ver: e => <ReporteMovimientosTercero empresaId={e} /> },
  ] },
  { titulo: 'Financieros', reportes: [
    { clave: 'er', titulo: 'Estado de resultados', ver: e => <ReporteEstadoResultados empresaId={e} /> },
    { clave: 'esf', titulo: 'Estado de situación financiera', ver: e => <ReporteSituacion empresaId={e} /> },
    { clave: 'flujo', titulo: 'Flujo de efectivo', ver: e => <ReporteFlujo empresaId={e} /> },
    { clave: 'kpis', titulo: 'Indicadores', ver: () => <KPIs /> },
  ] },
  { titulo: 'Fiscales', reportes: [
    { clave: 'impuestos', titulo: 'Impuestos y retenciones', ver: e => <ReporteImpuestos empresaId={e} /> },
    { clave: 'f300', titulo: 'Formulario 300 · IVA (borrador)', ver: e => <ReporteFormulario empresaId={e} formulario="300" /> },
    { clave: 'f350', titulo: 'Formulario 350 · Retención en la fuente (borrador)',
      ver: e => <ReporteFormulario empresaId={e} formulario="350" /> },
  ] },
  { titulo: 'Exógena', reportes: [
    { clave: 'exogena', titulo: 'Información exógena (1001 a 2276)', ver: e => <ReporteExogena empresaId={e} /> },
    { clave: 'certificados', titulo: 'Certificados de retención', ver: e => <ReporteCertificados empresaId={e} /> },
  ] },
]

export default function ERPReportes() {
  const { empresas, empresaId, elegir } = useEmpresaERP()
  const [categoria, setCategoria] = useState(1)
  const [elegidos, setElegidos] = useState<Record<number, string>>({})
  const cat = CATEGORIAS[categoria]
  const actual = cat.reportes.find(r => r.clave === elegidos[categoria]) ?? cat.reportes[0]

  return (
    <Layout title="ERP — Reportes">
      <Box sx={{ mb: 3, display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
        <Box sx={{ width: 36, height: 36, borderRadius: '10px', background: `linear-gradient(135deg, ${ERP_COLOR} 0%, #0D2347 100%)`,
                   display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
          <Assessment sx={{ color: '#fff', fontSize: 18 }} />
        </Box>
        <Box sx={{ flex: 1 }}>
          <Typography variant="h6" sx={{ fontWeight: 700, lineHeight: 1.2, color: VAR.textoPrincipal }}>Reportes</Typography>
          <Typography variant="body2" sx={{ color: VAR.textoSecundario, fontSize: 12 }}>
            Calculados desde los comprobantes contables · descarga en Excel y PDF</Typography>
        </Box>
        <SelectorEmpresa empresas={empresas} empresaId={empresaId} elegir={elegir} />
      </Box>

      <Card sx={{ borderRadius: '16px', border: '1px solid #E2E8F0', boxShadow: '0 1px 4px rgba(0,0,0,0.05)', overflow: 'hidden' }}>
        <Box sx={{ borderBottom: '1px solid #F1F5F9', px: 2, pt: 1 }}>
          <Tabs value={categoria} onChange={(_, v) => setCategoria(v)}
                sx={{ '& .MuiTab-root': { fontSize: '0.85rem', fontWeight: 600, textTransform: 'none', color: VAR.textoSecundario, minHeight: 44 },
                      '& .Mui-selected': { color: ERP_COLOR }, '& .MuiTabs-indicator': { bgcolor: ERP_COLOR, height: 2 } }}>
            {CATEGORIAS.map(c => <Tab key={c.titulo} label={c.titulo} />)}
          </Tabs>
        </Box>
        <Box sx={{ p: 2.5 }}>
          {cat.reportes.length > 1 && (
            <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap mb={2.5}>
              {cat.reportes.map(r => (
                <Chip key={r.clave} label={r.titulo} clickable
                      onClick={() => setElegidos(e => ({ ...e, [categoria]: r.clave }))}
                      sx={r.clave === actual.clave
                        ? { bgcolor: ERP_COLOR, color: '#fff', fontWeight: 600, '&:hover': { bgcolor: alpha(ERP_COLOR, 0.85) } }
                        : { fontWeight: 500 }} />
              ))}
            </Stack>
          )}
          {actual.ver(empresaId)}
        </Box>
      </Card>
    </Layout>
  )
}
