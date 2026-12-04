import React, { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import {
  Box,
  Button,
  Chip,
  CircularProgress,
  Drawer,
  IconButton,
  Paper,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
  alpha,
} from '@mui/material'
import Grid from '@mui/material/Grid2'
import { Close, NotificationsActive, Refresh, TravelExplore } from '@mui/icons-material'
import { Layout } from '@/components/layout/Layout'
import { tmsApi, type ViajeResumenDashTMS } from '@/api/tms'
import { aFilas, agrupar, filtrar, filtrosQueNoAplican, sumar } from '@/components/graficos/cubo'
import { BarraFiltros, ProveedorFiltros, useFiltros } from '@/components/graficos/FiltroCruzado'
import { GraficoBarras } from '@/components/graficos/GraficoBarras'
import { Indicador } from '@/components/graficos/Indicador'
import { EnlaceEntidad } from '@/components/tms/vista360/EnlaceEntidad'
import { COLOR_MODULO, ESTADO, VAR } from '@/config/marca'

const NOMBRES_DIM: Record<string, string> = {
  dia: 'Día',
  semana: 'Semana',
  mes: 'Mes',
  estado: 'Estado',
  cliente: 'Cliente',
  ruta: 'Ruta',
  origen: 'Origen',
  destino: 'Destino',
  tipo_servicio: 'Tipo de servicio',
  vehiculo: 'Vehículo',
  conductor: 'Conductor',
  zona: 'Zona',
  causa: 'Causa OTIF',
  tipo_alerta: 'Tipo de alerta',
  estado_alerta: 'Estado de alerta',
}

type ModoLista = 'todos' | 'retrasados' | 'otif_fallido' | 'desvios' | 'en_transito'

const fmtNum = (v: number) => Math.round(v).toLocaleString('es-CO')
const fmtCop = (v: number) =>
  new Intl.NumberFormat('es-CO', { style: 'currency', currency: 'COP', maximumFractionDigits: 0 }).format(v || 0)

function deltaTexto(actual: number | null, anterior: number | null, unidad = '', menosEsMejor = false): { texto: string; alerta: boolean } {
  if (actual == null || anterior == null || anterior === 0) return { texto: 'Sin base anterior', alerta: false }
  const diff = ((actual - anterior) / Math.abs(anterior)) * 100
  const signo = diff > 0 ? '+' : ''
  const peor = menosEsMejor ? diff > 5 : diff < -5
  return { texto: `${signo}${diff.toFixed(1)}%${unidad} vs ant.`, alerta: peor }
}

function ContenidoTablero({
  periodo,
  setPeriodo,
  granularidad,
  setGranularidad,
}: {
  periodo: string
  setPeriodo: (p: string) => void
  granularidad: 'mes' | 'semana' | 'dia'
  setGranularidad: (g: 'mes' | 'semana' | 'dia') => void
}) {
  const nav = useNavigate()
  const { filtros } = useFiltros()
  const [listaAbierta, setListaAbierta] = useState<{ titulo: string; modo: ModoLista } | null>(null)

  const { data, isLoading, refetch, isFetching } = useQuery({
    queryKey: ['tms-dashboard-modelo', periodo],
    queryFn: () => tmsApi.dashboardModelo({ periodo }),
    staleTime: 60_000,
  })

  const filasViajes = useMemo(() => aFilas(data?.viajes), [data?.viajes])
  const filasCausas = useMemo(() => aFilas(data?.otif_causas), [data?.otif_causas])
  const filasAlertas = useMemo(() => aFilas(data?.alertas), [data?.alertas])

  const vFilt = useMemo(() => filtrar(filasViajes, filtros), [filasViajes, filtros])
  const aFilt = useMemo(() => filtrar(filasAlertas, filtros), [filasAlertas, filtros])

  // KPIs agregados en memoria tras filtro cruzado
  const totalViajes = sumar(vFilt, 'viajes')
  const otifEval = sumar(vFilt, 'otif_eval')
  const otifOk = sumar(vFilt, 'otif_ok')
  const otifPct = otifEval > 0 ? Math.round((1000 * otifOk) / otifEval) / 10 : null
  const retrasados = sumar(vFilt, 'retrasados')
  const minRetraso = sumar(vFilt, 'minutos_retraso')
  const kmCarga = sumar(vFilt, 'km_carga')
  const kmVacios = sumar(vFilt, 'km_vacios')
  const kmTotales = kmCarga + kmVacios
  const costoTotal = sumar(vFilt, 'costo_total')
  const costoPorKm = kmTotales > 0 ? costoTotal / kmTotales : null
  const totalDesvios = sumar(vFilt, 'desvios')

  const totalAlertas = sumar(aFilt, 'alertas')
  const recSum = sumar(aFilt, 'min_reconocer_sum')
  const recCnt = sumar(aFilt, 'reconocidas_cnt')
  const cerSum = sumar(aFilt, 'min_cerrar_sum')
  const cerCnt = sumar(aFilt, 'cerradas_cnt')
  const tMedRec = recCnt > 0 ? Math.round(recSum / recCnt) : null
  const tMedCer = cerCnt > 0 ? Math.round(cerSum / cerCnt) : null

  const prev = data?.periodo_anterior
  const dViajes = deltaTexto(totalViajes, prev?.viajes ?? null)
  const dOtif = deltaTexto(otifPct, prev?.otif_pct ?? null)
  const dRetrasos = deltaTexto(retrasados, prev?.retrasados ?? null, '', true)
  const dCostoKm = deltaTexto(costoPorKm, prev?.costo_por_km ?? null, '', true)
  const dAlertas = deltaTexto(totalAlertas, prev?.alertas ?? null, '', true)
  const dDesvios = deltaTexto(totalDesvios, prev?.desvios ?? null, '', true)

  // Grupos para cada gráfico (excluyendo su propia dimensión para mantener barras visibles)
  const gTiempo = useMemo(
    () => agrupar(filtrar(filasViajes, filtros, granularidad), granularidad, ['viajes', 'retrasados', 'km_carga'], 'viajes'),
    [filasViajes, filtros, granularidad]
  )
  const gEstado = useMemo(
    () => agrupar(filtrar(filasViajes, filtros, 'estado'), 'estado', ['viajes', 'retrasados'], 'viajes'),
    [filasViajes, filtros]
  )
  const gCausas = useMemo(
    () => agrupar(filtrar(filasCausas, filtros, 'causa'), 'causa', ['casos'], 'casos'),
    [filasCausas, filtros]
  )
  const gDesviosRuta = useMemo(
    () => agrupar(filtrar(filasViajes, filtros, 'ruta'), 'ruta', ['desvios', 'viajes'], 'desvios'),
    [filasViajes, filtros]
  )
  const gAlertasTipo = useMemo(
    () =>
      agrupar(
        filtrar(filasAlertas, filtros, 'tipo_alerta'),
        'tipo_alerta',
        ['alertas', 'min_reconocer_sum', 'reconocidas_cnt', 'min_cerrar_sum', 'cerradas_cnt'],
        'alertas'
      ),
    [filasAlertas, filtros]
  )
  const gClientes = useMemo(
    () => agrupar(filtrar(filasViajes, filtros, 'cliente'), 'cliente', ['viajes', 'otif_ok', 'otif_eval', 'costo_total'], 'viajes'),
    [filasViajes, filtros]
  )
  const gZonas = useMemo(
    () => agrupar(filtrar(filasViajes, filtros, 'zona'), 'zona', ['viajes', 'km_carga', 'km_vacios'], 'viajes'),
    [filasViajes, filtros]
  )
  const gVehiculos = useMemo(
    () => agrupar(filtrar(filasViajes, filtros, 'vehiculo'), 'vehiculo', ['viajes', 'km_carga', 'costo_total'], 'viajes'),
    [filasViajes, filtros]
  )

  // Lista filtrada para el panel lateral al hacer clic en cualquier KPI
  const viajesFiltradosLista = useMemo(() => {
    const base: ViajeResumenDashTMS[] = data?.viajes_lista ?? []
    const pasados = filtrar(base as unknown as Record<string, unknown>[], filtros) as unknown as ViajeResumenDashTMS[]
    if (!listaAbierta) return pasados
    if (listaAbierta.modo === 'retrasados') return pasados.filter((v) => v.retraso_min > 0)
    if (listaAbierta.modo === 'otif_fallido') return pasados.filter((v) => v.otif_ok === false)
    if (listaAbierta.modo === 'desvios') return pasados.filter((v) => v.desvios > 0)
    if (listaAbierta.modo === 'en_transito') return pasados.filter((v) => v.estado === 'EN_TRANSITO')
    return pasados
  }, [data?.viajes_lista, filtros, listaAbierta])

  const kpiCardSx = {
    p: 2,
    borderRadius: 2.5,
    cursor: 'pointer',
    transition: 'border-color 0.15s, background-color 0.15s',
    '&:hover': { borderColor: COLOR_MODULO, bgcolor: alpha(COLOR_MODULO, 0.04) },
  }

  return (
    <Box sx={{ p: 3, maxWidth: 1600, mx: 'auto' }}>
      {/* Encabezado + selector de periodo */}
      <Stack direction={{ xs: 'column', md: 'row' }} justifyContent="space-between" alignItems={{ md: 'center' }} spacing={2} mb={2}>
        <Box>
          <Typography variant="h5" fontWeight={800}>Tablero Operativo TMS</Typography>
          <Typography variant="body2" color="text.secondary">
            Filtro cruzado en tiempo real · haz clic en cualquier indicador o barra para explorar el detalle 360
          </Typography>
        </Box>
        <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
          <ToggleButtonGroup size="small" exclusive value={periodo} onChange={(_, v) => v && setPeriodo(v)}>
            <ToggleButton value="7d">7 días</ToggleButton>
            <ToggleButton value="30d">30 días</ToggleButton>
            <ToggleButton value="90d">90 días</ToggleButton>
            <ToggleButton value="12m">12 meses</ToggleButton>
            <ToggleButton value="todo">Todo</ToggleButton>
          </ToggleButtonGroup>
          <Button size="small" variant="outlined" startIcon={<NotificationsActive />} onClick={() => nav('/tms/alertas')}>
            Alertas
          </Button>
          <Button size="small" variant="outlined" startIcon={<TravelExplore />} onClick={() => nav('/tms/torre-control')}>
            Torre
          </Button>
          <IconButton size="small" onClick={() => refetch()} disabled={isFetching} aria-label="Actualizar tablero">
            <Refresh fontSize="small" />
          </IconButton>
        </Stack>
      </Stack>

      {/* Barra de filtros cruzados activos */}
      <Box mb={2}>
        <BarraFiltros />
      </Box>

      {isLoading ? (
        <Box textAlign="center" py={8}><CircularProgress /></Box>
      ) : (
        <>
          {/* 8 Indicadores clicables */}
          <Grid container spacing={1.5} mb={2.5}>
            <Grid size={{ xs: 12, sm: 6, md: 3 }}>
              <Paper variant="outlined" sx={kpiCardSx} onClick={() => setListaAbierta({ titulo: 'Viajes del periodo', modo: 'todos' })}>
                <Indicador
                  titulo="Viajes"
                  valor={fmtNum(totalViajes)}
                  pie={dViajes.texto}
                  alerta={dViajes.alerta}
                  color={COLOR_MODULO}
                  que="Cantidad de viajes en el periodo y filtros activos."
                  como="Conteo de viajes no eliminados agrupados por dimensiones."
                  lectura="Clic para abrir la lista filtrada y entrar a la vista 360."
                />
              </Paper>
            </Grid>
            <Grid size={{ xs: 12, sm: 6, md: 3 }}>
              <Paper variant="outlined" sx={kpiCardSx} onClick={() => setListaAbierta({ titulo: 'Viajes con incumplimiento OTIF', modo: 'otif_fallido' })}>
                <Indicador
                  titulo="OTIF"
                  valor={otifPct != null ? `${otifPct}%` : '—'}
                  pie={dOtif.texto}
                  alerta={dOtif.alerta}
                  color={otifPct != null && otifPct < 90 ? ESTADO.alerta : ESTADO.exito}
                  que="Entregas a tiempo y completas sobre viajes evaluados."
                  como={`${otifOk} cumplidos de ${otifEval} evaluados.`}
                  lectura="Meta operativa recomendada ≥ 95%."
                />
              </Paper>
            </Grid>
            <Grid size={{ xs: 12, sm: 6, md: 3 }}>
              <Paper variant="outlined" sx={kpiCardSx} onClick={() => setListaAbierta({ titulo: 'Viajes con retraso', modo: 'retrasados' })}>
                <Indicador
                  titulo="Retrasos"
                  valor={`${fmtNum(retrasados)} (${fmtNum(minRetraso)} min)`}
                  pie={dRetrasos.texto}
                  alerta={dRetrasos.alerta}
                  color={retrasados > 0 ? ESTADO.peligro : ESTADO.exito}
                  que="Viajes entregados o en curso fuera de su ventana comprometida."
                  como="Suma de minutos de retraso acumulados frente a la ETA."
                />
              </Paper>
            </Grid>
            <Grid size={{ xs: 12, sm: 6, md: 3 }}>
              <Paper variant="outlined" sx={kpiCardSx} onClick={() => setListaAbierta({ titulo: 'Viajes con costo por km', modo: 'todos' })}>
                <Indicador
                  titulo="Costo por km"
                  valor={costoPorKm != null ? fmtCop(costoPorKm) : '—'}
                  pie={dCostoKm.texto}
                  alerta={dCostoKm.alerta}
                  que="Costo operativo promedio por kilómetro recorrido."
                  como={`Costo total ${fmtCop(costoTotal)} / ${fmtNum(kmTotales)} km.`}
                />
              </Paper>
            </Grid>
            <Grid size={{ xs: 12, sm: 6, md: 3 }}>
              <Paper variant="outlined" sx={kpiCardSx} onClick={() => setListaAbierta({ titulo: 'Kilómetros recorridos', modo: 'todos' })}>
                <Indicador
                  titulo="Km carga / vacíos"
                  valor={`${fmtNum(kmCarga)} / ${fmtNum(kmVacios)} km`}
                  pie={kmTotales > 0 ? `${Math.round((100 * kmCarga) / kmTotales)}% con carga` : 'Sin distancia'}
                  que="Relación entre kilómetros productivos con carga y recorridos vacíos."
                />
              </Paper>
            </Grid>
            <Grid size={{ xs: 12, sm: 6, md: 3 }}>
              <Paper variant="outlined" sx={kpiCardSx} onClick={() => nav('/tms/alertas')}>
                <Indicador
                  titulo="Alertas (Rec. / Cierre)"
                  valor={fmtNum(totalAlertas)}
                  pie={`Rec: ${tMedRec != null ? `${tMedRec}m` : '—'} · Cierre: ${tMedCer != null ? `${tMedCer}m` : '—'} · ${dAlertas.texto}`}
                  alerta={dAlertas.alerta}
                  color={totalAlertas > 0 ? ESTADO.alerta : ESTADO.exito}
                  que="Alertas operativas del periodo con tiempos medios de reconocimiento y cierre."
                  noAfectan={filtrosQueNoAplican(filasAlertas, filtros)}
                />
              </Paper>
            </Grid>
            <Grid size={{ xs: 12, sm: 6, md: 3 }}>
              <Paper variant="outlined" sx={kpiCardSx} onClick={() => nav('/tms/vehiculos')}>
                <Indicador
                  titulo="Utilización de flota"
                  valor={`${data?.flota?.utilizacion_pct ?? 0}%`}
                  pie={`${data?.flota?.vehiculos_usados ?? 0} de ${data?.flota?.vehiculos_totales ?? 0} vehículos`}
                  color={COLOR_MODULO}
                  que="Porcentaje de vehículos activos de la flota con al menos un viaje en el periodo."
                />
              </Paper>
            </Grid>
            <Grid size={{ xs: 12, sm: 6, md: 3 }}>
              <Paper variant="outlined" sx={kpiCardSx} onClick={() => setListaAbierta({ titulo: 'Viajes con desvíos de ruta', modo: 'desvios' })}>
                <Indicador
                  titulo="Desvíos de ruta"
                  valor={fmtNum(totalDesvios)}
                  pie={dDesvios.texto}
                  alerta={dDesvios.alerta}
                  color={totalDesvios > 0 ? ESTADO.peligro : ESTADO.exito}
                  que="Alertas de desvío fuera de corredor aprobadas en el periodo."
                />
              </Paper>
            </Grid>
          </Grid>

          {/* Fila 1 de gráficos: Evolución temporal (arrastrable) + Viajes por estado */}
          <Grid container spacing={2} mb={2}>
            <Grid size={{ xs: 12, lg: 8 }}>
              <Box position="relative">
                <Box sx={{ position: 'absolute', top: 14, right: 16, zIndex: 2 }}>
                  <ToggleButtonGroup size="small" exclusive value={granularidad} onChange={(_, v) => v && setGranularidad(v)}>
                    <ToggleButton value="dia">Día</ToggleButton>
                    <ToggleButton value="semana">Semana</ToggleButton>
                    <ToggleButton value="mes">Mes</ToggleButton>
                  </ToggleButtonGroup>
                </Box>
                <GraficoBarras
                  dimension={granularidad}
                  titulo="Evolución de viajes"
                  subtitulo="Arrastra para elegir un tramo de fechas"
                  grupos={gTiempo}
                  nombreMedida="Viajes"
                  formato={fmtNum}
                  orientacion="vertical"
                  color={COLOR_MODULO}
                  detalle={(g) => [
                    { etiqueta: 'Con retraso', valor: fmtNum(g.sumas.retrasados ?? 0), tono: (g.sumas.retrasados ?? 0) > 0 ? 'alerta' : 'bien' },
                    { etiqueta: 'Km con carga', valor: `${fmtNum(g.sumas.km_carga ?? 0)} km` },
                  ]}
                />
              </Box>
            </Grid>
            <Grid size={{ xs: 12, lg: 4 }}>
              <GraficoBarras
                dimension="estado"
                titulo="Viajes por estado"
                grupos={gEstado}
                nombreMedida="Viajes"
                formato={fmtNum}
                color={COLOR_MODULO}
                detalle={(g) => [{ etiqueta: 'Retrasados', valor: fmtNum(g.sumas.retrasados ?? 0) }]}
              />
            </Grid>
          </Grid>

          {/* Fila 2: Causas OTIF + Desvíos por ruta + Alertas por tipo */}
          <Grid container spacing={2} mb={2}>
            <Grid size={{ xs: 12, md: 4 }}>
              <GraficoBarras
                dimension="causa"
                titulo="Causas de incumplimiento OTIF"
                grupos={gCausas}
                nombreMedida="Casos"
                formato={fmtNum}
                color={ESTADO.alerta}
                menosEsMejor
                vacio="Sin incumplimientos OTIF en este periodo"
              />
            </Grid>
            <Grid size={{ xs: 12, md: 4 }}>
              <GraficoBarras
                dimension="ruta"
                titulo="Desvíos por ruta"
                grupos={gDesviosRuta}
                nombreMedida="Desvíos"
                formato={fmtNum}
                color={ESTADO.peligro}
                menosEsMejor
                vacio="Sin desvíos registrados"
                detalle={(g) => [{ etiqueta: 'Viajes en la ruta', valor: fmtNum(g.sumas.viajes ?? 0) }]}
              />
            </Grid>
            <Grid size={{ xs: 12, md: 4 }}>
              <GraficoBarras
                dimension="tipo_alerta"
                titulo="Alertas por tipo"
                grupos={gAlertasTipo}
                nombreMedida="Alertas"
                formato={fmtNum}
                color={ESTADO.alerta}
                menosEsMejor
                vacio="Sin alertas en este periodo"
                detalle={(g) => [
                  {
                    etiqueta: 'T. medio reconocer',
                    valor: g.sumas.reconocidas_cnt > 0 ? `${Math.round(g.sumas.min_reconocer_sum / g.sumas.reconocidas_cnt)} min` : '—',
                  },
                  {
                    etiqueta: 'T. medio cierre',
                    valor: g.sumas.cerradas_cnt > 0 ? `${Math.round(g.sumas.min_cerrar_sum / g.sumas.cerradas_cnt)} min` : '—',
                  },
                ]}
              />
            </Grid>
          </Grid>

          {/* Fila 3: Clientes + Zonas + Vehículos */}
          <Grid container spacing={2}>
            <Grid size={{ xs: 12, md: 4 }}>
              <GraficoBarras
                dimension="cliente"
                titulo="Viajes por cliente / generador"
                grupos={gClientes}
                nombreMedida="Viajes"
                formato={fmtNum}
                color={COLOR_MODULO}
                detalle={(g) => [
                  {
                    etiqueta: 'OTIF',
                    valor: g.sumas.otif_eval > 0 ? `${Math.round((100 * g.sumas.otif_ok) / g.sumas.otif_eval)}%` : '—',
                  },
                  { etiqueta: 'Costo total', valor: fmtCop(g.sumas.costo_total ?? 0) },
                ]}
              />
            </Grid>
            <Grid size={{ xs: 12, md: 4 }}>
              <GraficoBarras
                dimension="zona"
                titulo="Viajes por zona"
                grupos={gZonas}
                nombreMedida="Viajes"
                formato={fmtNum}
                color={COLOR_MODULO}
                detalle={(g) => [
                  { etiqueta: 'Km carga', valor: `${fmtNum(g.sumas.km_carga ?? 0)} km` },
                  { etiqueta: 'Km vacíos', valor: `${fmtNum(g.sumas.km_vacios ?? 0)} km` },
                ]}
              />
            </Grid>
            <Grid size={{ xs: 12, md: 4 }}>
              <GraficoBarras
                dimension="vehiculo"
                titulo="Actividad por vehículo"
                grupos={gVehiculos}
                nombreMedida="Viajes"
                formato={fmtNum}
                color={COLOR_MODULO}
                detalle={(g) => [{ etiqueta: 'Km carga', valor: `${fmtNum(g.sumas.km_carga ?? 0)} km` }]}
              />
            </Grid>
          </Grid>
        </>
      )}

      {/* Drawer de lista filtrada (drill-down desde cualquier indicador -> Vista 360) */}
      <Drawer
        anchor="right"
        open={Boolean(listaAbierta)}
        onClose={() => setListaAbierta(null)}
        PaperProps={{ sx: { width: { xs: '100%', sm: 640 }, p: 2.5, bgcolor: VAR.superficie, color: VAR.textoPrincipal } }}
      >
        {listaAbierta && (
          <Stack spacing={2}>
            <Stack direction="row" justifyContent="space-between" alignItems="center">
              <Box>
                <Typography variant="h6" fontWeight={800}>{listaAbierta.titulo}</Typography>
                <Typography variant="caption" color="text.secondary">
                  {viajesFiltradosLista.length} viaje(s) · haz clic en un viaje, vehículo o conductor para abrir su vista 360
                </Typography>
              </Box>
              <IconButton size="small" onClick={() => setListaAbierta(null)} aria-label="Cerrar lista filtrada">
                <Close fontSize="small" />
              </IconButton>
            </Stack>
            <TableContainer component={Paper} variant="outlined">
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>Viaje</TableCell>
                    <TableCell>Ruta</TableCell>
                    <TableCell>Vehículo / Conductor</TableCell>
                    <TableCell>Estado</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {viajesFiltradosLista.length === 0 ? (
                    <TableRow>
                      <TableCell colSpan={4} align="center" sx={{ py: 4 }}>
                        <Typography variant="body2" color="text.secondary">Sin viajes que coincidan con los filtros activos.</Typography>
                      </TableCell>
                    </TableRow>
                  ) : (
                    viajesFiltradosLista.map((v) => (
                      <TableRow key={v.id} hover>
                        <TableCell>
                          <EnlaceEntidad tipo="viaje" id={v.id} etiqueta={v.codigo} />
                          {v.retraso_min > 0 && (
                            <Typography variant="caption" color="error" display="block">+{v.retraso_min} min</Typography>
                          )}
                        </TableCell>
                        <TableCell>
                          <Typography variant="caption" display="block">{v.origen} → {v.destino}</Typography>
                          <Typography variant="caption" color="text.secondary">{v.cliente}</Typography>
                        </TableCell>
                        <TableCell>
                          <Typography variant="caption" display="block">
                            {v.vehiculo_id ? <EnlaceEntidad tipo="vehiculo" id={v.vehiculo_id} etiqueta={v.vehiculo} negrita={false} /> : v.vehiculo}
                          </Typography>
                          <Typography variant="caption" color="text.secondary">
                            {v.conductor_id ? <EnlaceEntidad tipo="conductor" id={v.conductor_id} etiqueta={v.conductor} negrita={false} /> : v.conductor}
                          </Typography>
                        </TableCell>
                        <TableCell>
                          <Chip size="small" label={v.estado} />
                        </TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            </TableContainer>
          </Stack>
        )}
      </Drawer>
    </Box>
  )
}

export default function TMSDashboard() {
  const [periodo, setPeriodo] = useState('30d')
  const [granularidad, setGranularidad] = useState<'mes' | 'semana' | 'dia'>('mes')

  return (
    <Layout>
      <ProveedorFiltros nombres={NOMBRES_DIM}>
        <ContenidoTablero
          periodo={periodo}
          setPeriodo={setPeriodo}
          granularidad={granularidad}
          setGranularidad={setGranularidad}
        />
      </ProveedorFiltros>
    </Layout>
  )
}
