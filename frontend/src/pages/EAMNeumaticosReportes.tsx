import { useState } from 'react'
import {
  Box, Typography, Stack, Button, TextField, MenuItem, Card, CardContent, Chip,
  Alert, Table, TableHead, TableBody, TableRow, TableCell, Divider, alpha, Paper,
} from '@mui/material'
import Grid from '@mui/material/Grid2'
import {
  ArrowBack as BackIcon, PictureAsPdf, Download, DirectionsCar,
  Straighten, PieChart as PieIcon, Dashboard as DashboardIcon, AttachMoney, Speed,
  Height, ListAlt, Assessment, PhoneAndroid, EventRepeat, Insights, FileDownload, Recycling,
} from '@mui/icons-material'
import { useQuery } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import toast from 'react-hot-toast'
import { Layout } from '@/components/layout/Layout'
import { apiClient as api } from '@/api/client'
import { exportarExcel } from '@/utils/exportar'
import { FILTROS_VACIOS, FiltrosLlantasBarra, hayFiltros, type FiltrosLlantas } from '@/components/eam/FiltrosLlantas'
import { TableroRendimiento, InformeMetrica, DetalleVidas, BotonInformePDF } from '@/components/eam/RendimientoLlantas'
import { EstadoLlantasPiso } from '@/components/eam/EstadoLlantasPiso'
import { InformeTittanLite } from '@/components/eam/InformeTittanLite'
import { ExportarTittanLite, TableroDesechoLite, TableroTittanLite } from '@/components/eam/TableroTittanLite'
import { PlanRecambio } from '@/components/eam/PlanRecambio'
import { BotonesEnviar } from '@/components/mensajeria/Mensajeria'

import { COLOR_MODULO, VAR } from '@/config/marca'
const EAM_COLOR = COLOR_MODULO
const EAM_DARK = COLOR_MODULO

interface Vehiculo { id: number; codigo: string; placa?: string | null; nombre: string }
interface PosicionReporte {
  posicion: string; numero?: number | null; codigo?: string | null; marca?: string | null; referencia?: string | null
  medida?: string | null; vida?: string | null; profundidad_min?: number | null; presion_psi?: number | null
  fecha_inspeccion?: string | null; observaciones?: string | null; alerta?: string | null
}
interface VehiculoReporte {
  activo_id: number; codigo: string; placa?: string | null; nombre?: string | null; odometro?: number | null
  posiciones: PosicionReporte[]; observaciones: string[]; total_posiciones: number; posiciones_ocupadas: number; criticas: number
}
interface TrabajoInforme { trabajo_id: number; estado: 'PENDIENTE' | 'LISTO' | 'FALLIDO'; vehiculos: number; error?: string | null }

const TIPOS_VEHICULO: [string, string][] = [
  ['VEHICULO', 'Vehículo'], ['REMOLQUE', 'Remolque'], ['MONTACARGAS', 'Montacargas'],
  ['MOTOCICLETA', 'Motocicleta'], ['EQUIPO_PATIO', 'Equipo de patio'], ['EQUIPO_LOGISTICO', 'Equipo logístico'],
]

function descargarBlob(blob: Blob, nombre: string) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = nombre
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 10_000)
}
interface ComposicionItem { grupo: string; valor: string; cantidad: number; porcentaje: number }
interface ConfigNeu { profundidad_minima: number }
interface InspeccionHistorial {
  id: number; codigo: string; vehiculo?: string | null; posicion?: string | null
  vida?: string | null; fecha?: string | null; profundidad_min?: number | null
  presion_psi?: number | null; km_odometro?: number | null
  estado_visual?: string | null; observaciones?: string | null; tecnico?: string | null
}

type TipoInforme = 'TABLERO' | 'CPK' | 'KM' | 'KM_MM' | 'VIDAS' | 'ESTADO_FLOTA' | 'COMPOSICION' | 'HISTORIAL' | 'TITTANLITE' | 'RECAMBIO'
  | 'LITE_TABLERO' | 'LITE_DESECHO' | 'LITE_EXPORTAR'

// Los de rendimiento traen sus propios filtros y descargas; la página solo les
// pasa el periodo.
const DE_RENDIMIENTO: TipoInforme[] = ['TABLERO', 'CPK', 'KM', 'KM_MM', 'VIDAS']

const GRUPOS_INFORME = ['Rendimiento y costos', 'Estado e inspecciones', 'TittanLite'] as const
// Los de TittanLite traen sus propias descargas; la página solo les pasa el periodo.
const DE_LITE: TipoInforme[] = ['TITTANLITE', 'LITE_TABLERO', 'LITE_DESECHO', 'LITE_EXPORTAR']

const INFORMES: { id: TipoInforme; grupo: typeof GRUPOS_INFORME[number]; titulo: string; descripcion: string; icono: JSX.Element }[] = [
  {
    id: 'TABLERO', grupo: 'Rendimiento y costos',
    titulo: 'Tablero de rendimiento',
    descripcion: 'CPK, km por vida y km/mm de la flota, comparados por marca, medida, vida, banda, vehículo y más.',
    icono: <DashboardIcon />,
  },
  {
    id: 'CPK', grupo: 'Rendimiento y costos',
    titulo: 'Costo por kilómetro',
    descripcion: 'Clasificación de cada categoría por su CPK, de la más económica a la más costosa.',
    icono: <AttachMoney />,
  },
  {
    id: 'KM', grupo: 'Rendimiento y costos',
    titulo: 'Rendimiento en kilómetros',
    descripcion: 'Kilómetros que recorre cada vida de llanta, por categoría.',
    icono: <Speed />,
  },
  {
    id: 'KM_MM', grupo: 'Rendimiento y costos',
    titulo: 'Kilómetros por milímetro',
    descripcion: 'Cuántos km rinde cada milímetro de labrado: el desgaste, sin el efecto del precio.',
    icono: <Height />,
  },
  {
    id: 'VIDAS', grupo: 'Rendimiento y costos',
    titulo: 'Detalle por vida',
    descripcion: 'Una fila por vida de cada llanta con su km, desgaste, costo, CPK y km/mm.',
    icono: <ListAlt />,
  },
  {
    id: 'ESTADO_FLOTA', grupo: 'Estado e inspecciones',
    titulo: 'Estado actual de la flota',
    descripcion: 'Informe PDF con resumen ejecutivo de la última inspección y, por vehículo, su esquema de llantas, las profundidades por posición, las novedades y las sugerencias.',
    icono: <DirectionsCar />,
  },
  {
    id: 'COMPOSICION', grupo: 'Estado e inspecciones',
    titulo: 'Composición de llantas a piso',
    descripcion: 'Cómo se reparte el parque montado por marca, medida, referencia, vida, estado y tipo de uso.',
    icono: <PieIcon />,
  },
  {
    id: 'HISTORIAL', grupo: 'Estado e inspecciones',
    titulo: 'Historial de inspecciones',
    descripcion: 'Todas las inspecciones del periodo con sus medidas, técnico y observaciones.',
    icono: <Straighten />,
  },
  {
    id: 'LITE_TABLERO', grupo: 'TittanLite',
    titulo: 'Tablero TittanLite',
    descripcion: 'Resultado de las inspecciones de la app: llantas a piso por estado, profundidad, vida y reencauches, marca y medida; inspecciones por mes e inspector y pila de desecho. Clic en una barra filtra todo.',
    icono: <Insights />,
  },
  {
    id: 'LITE_DESECHO', grupo: 'TittanLite',
    titulo: 'Pila de desecho TittanLite',
    descripcion: 'Por qué se desechan las llantas en campo: daño, causa, avería, responsable, marca, medida, vida, profundidad remanente y mm desperdiciados.',
    icono: <Recycling />,
  },
  {
    id: 'TITTANLITE', grupo: 'TittanLite',
    titulo: 'Informe TittanLite por vehículo',
    descripcion: 'Informe PDF y Excel con el esquema de llantas de cada vehículo, novedades, observaciones y la sincronización con TittanWare.',
    icono: <PhoneAndroid />,
  },
  {
    id: 'LITE_EXPORTAR', grupo: 'TittanLite',
    titulo: 'Exportar datos de TittanLite',
    descripcion: 'Excel masivos: todas las inspecciones tomadas (una fila por llanta) y la pila de desecho con su daño y causa.',
    icono: <FileDownload />,
  },
  {
    id: 'RECAMBIO', grupo: 'Rendimiento y costos',
    titulo: 'Plan de recambio',
    descripcion: 'Cuándo se acaba cada llanta (km/mm × mm útiles) y cuántas direccionales, de tracción y libres cambiar por mes y dimensión.',
    icono: <EventRepeat />,
  },
]

export default function EAMNeumaticosReportes() {
  const navigate = useNavigate()
  const [tipo, setTipo] = useState<TipoInforme>('TABLERO')
  const [desde, setDesde] = useState('')
  const [hasta, setHasta] = useState('')
  const [vehId, setVehId] = useState('')
  const [generando, setGenerando] = useState(false)
  // Alcance del informe PDF de flota: tipo de vehículo y filtros de llantas.
  const [tipoVeh, setTipoVeh] = useState('')
  const [filtrosInforme, setFiltrosInforme] = useState<FiltrosLlantas>(FILTROS_VACIOS)
  const [trabajo, setTrabajo] = useState<TrabajoInforme | null>(null)

  const params = {
    desde: desde ? new Date(`${desde}T00:00:00`).toISOString() : undefined,
    hasta: hasta ? new Date(`${hasta}T23:59:59`).toISOString() : undefined,
  }

  const { data: vehiculos = [] } = useQuery<Vehiculo[]>({
    queryKey: ['eam-activos'],
    queryFn: () => api.get('/eam/activos').then(r => r.data),
  })
  const { data: cfg } = useQuery<ConfigNeu>({
    queryKey: ['eam-cfg-neu'],
    queryFn: () => api.get('/eam/neumaticos/config').then(r => r.data),
  })
  const { data: flota = [], isFetching: cargandoFlota } = useQuery<VehiculoReporte[]>({
    queryKey: ['rep-estado-flota', desde, hasta, vehId],
    queryFn: () => api.get('/eam/neumaticos/reportes/estado-flota', {
      params: { ...params, activo_id: vehId || undefined },
    }).then(r => r.data),
    enabled: tipo === 'ESTADO_FLOTA',
  })
  const { data: composicion = [], isFetching: cargandoComp } = useQuery<ComposicionItem[]>({
    queryKey: ['rep-composicion'],
    queryFn: () => api.get('/eam/neumaticos/reportes/composicion', { params: { solo_montadas: true } }).then(r => r.data),
    enabled: tipo === 'COMPOSICION',
  })
  const { data: historial = [], isFetching: cargandoHist } = useQuery<InspeccionHistorial[]>({
    queryKey: ['rep-historial', desde, hasta, vehId],
    queryFn: () => api.get('/eam/neumaticos/inspecciones', {
      params: { ...params, activo_id: vehId || undefined },
    }).then(r => r.data),
    enabled: tipo === 'HISTORIAL',
  })

  useQuery<TrabajoInforme>({
    queryKey: ['rep-informe-trabajo', trabajo?.trabajo_id],
    queryFn: async () => {
      const t: TrabajoInforme = (await api.get(`/eam/neumaticos/reportes/informe-flota/trabajos/${trabajo!.trabajo_id}`)).data
      if (t.estado === 'LISTO') {
        const r = await api.get(`/eam/neumaticos/reportes/informe-flota/trabajos/${t.trabajo_id}/archivo`, { responseType: 'blob', timeout: 300_000 })
        descargarBlob(r.data, `estado-llantas-flota-${t.trabajo_id}.pdf`)
        toast.success(`Informe de ${t.vehiculos.toLocaleString('es-CO')} vehículos descargado`)
        setTrabajo(null)
      } else if (t.estado === 'FALLIDO') {
        toast.error(`No se pudo preparar el informe: ${t.error ?? 'error desconocido'}`)
        setTrabajo(null)
      }
      return t
    },
    enabled: !!trabajo,
    refetchInterval: 4000,
  })

  const cargando = cargandoFlota || cargandoComp || cargandoHist
  const profMin = cfg?.profundidad_minima ?? 3

  const rangoRapido = (etiqueta: string, dias: number) => (
    <Button key={etiqueta} size="small" onClick={() => {
      const hoy = new Date()
      const ini = new Date(hoy.getTime() - dias * 86400000)
      setDesde(ini.toISOString().slice(0, 10))
      setHasta(hoy.toISOString().slice(0, 10))
    }} sx={{ textTransform: 'none', fontSize: 12, minWidth: 0, color: EAM_DARK }}>{etiqueta}</Button>
  )

  const generarPDF = async () => {
    setGenerando(true)
    try {
      const r = await api.post('/eam/neumaticos/reportes/informe-flota', {
        activo_ids: vehId ? [Number(vehId)] : null,
        tipos_vehiculo: tipoVeh ? [tipoVeh] : null,
        desde: desde || null, hasta: hasta || null,
        ...filtrosInforme,
      }, { responseType: 'blob', timeout: 120_000 })
      if (r.status === 202) {
        // Flota grande: el servidor lo prepara en segundo plano.
        const t: TrabajoInforme = JSON.parse(await (r.data as Blob).text())
        setTrabajo(t)
        toast(`Preparando el informe de ${t.vehiculos.toLocaleString('es-CO')} vehículos. Se descargará solo cuando esté listo.`, { icon: '⏳', duration: 6000 })
      } else {
        descargarBlob(r.data, `estado-llantas-flota-${new Date().toISOString().slice(0, 10)}.pdf`)
        toast.success('Informe PDF descargado')
      }
    } catch (e: any) {
      let msg = 'No se pudo generar el informe'
      try { msg = JSON.parse(await (e?.response?.data as Blob).text()).detail ?? msg } catch { /* sin detalle */ }
      toast.error(msg)
    } finally {
      setGenerando(false)
    }
  }

  const generarExcel = () => {
    if (tipo === 'ESTADO_FLOTA') {
      const filas = flota.flatMap(v => v.posiciones.map(p => ({
        vehiculo: v.placa || v.codigo,
        posicion: p.numero != null ? `Pos. ${p.numero}` : 'Repuesto',
        posicion_codigo: p.posicion,
        llanta: p.codigo ?? '',
        marca: p.marca ?? '',
        referencia: p.referencia ?? '',
        medida: p.medida ?? '',
        vida: p.vida ?? '',
        profundidad_min: p.profundidad_min ?? '',
        presion: p.presion_psi ?? '',
        ultima_inspeccion: p.fecha_inspeccion ? new Date(p.fecha_inspeccion).toLocaleDateString('es-CO') : '',
        alerta: p.alerta ?? '',
        observaciones: p.observaciones ?? '',
      })))
      if (!filas.length) { toast.error('No hay datos para exportar'); return }
      exportarExcel({
        archivo: 'estado-flota-neumaticos', titulo: 'Estado actual de la flota · Neumáticos',
        columnas: [
          { key: 'vehiculo', header: 'Vehículo' }, { key: 'posicion', header: 'Posición' },
          { key: 'posicion_codigo', header: 'Código posición' }, { key: 'llanta', header: 'Llanta' },
          { key: 'marca', header: 'Marca' }, { key: 'referencia', header: 'Referencia' },
          { key: 'medida', header: 'Medida' }, { key: 'vida', header: 'Vida' },
          { key: 'profundidad_min', header: 'Prof. mín (mm)' }, { key: 'presion', header: 'Presión (psi)' },
          { key: 'ultima_inspeccion', header: 'Últ. inspección' }, { key: 'alerta', header: 'Alerta' },
          { key: 'observaciones', header: 'Observaciones' },
        ],
        filas, color: EAM_COLOR,
      })
      toast.success('Excel generado')
      return
    }
    if (tipo === 'COMPOSICION') {
      if (!composicion.length) { toast.error('No hay datos para exportar'); return }
      exportarExcel({
        archivo: 'composicion-llantas', titulo: 'Composición de llantas a piso',
        columnas: [
          { key: 'grupo', header: 'Agrupación' }, { key: 'valor', header: 'Valor' },
          { key: 'cantidad', header: 'Cantidad' }, { key: 'porcentaje', header: '% del total' },
        ],
        filas: composicion, color: EAM_COLOR,
      })
      toast.success('Excel generado')
      return
    }
    if (!historial.length) { toast.error('No hay inspecciones en el periodo'); return }
    exportarExcel({
      archivo: 'historial-inspecciones', titulo: 'Historial de inspecciones',
      columnas: [
        { key: 'fecha', header: 'Fecha' }, { key: 'codigo', header: 'Llanta' },
        { key: 'vehiculo', header: 'Vehículo' }, { key: 'posicion', header: 'Posición' },
        { key: 'vida', header: 'Vida' }, { key: 'profundidad_min', header: 'Prof. mín (mm)' },
        { key: 'presion_psi', header: 'Presión (psi)' }, { key: 'km_odometro', header: 'Odómetro' },
        { key: 'estado_visual', header: 'Estado visual' }, { key: 'tecnico', header: 'Técnico' },
        { key: 'observaciones', header: 'Observaciones' },
      ],
      filas: historial.map(r => ({ ...r, fecha: r.fecha ? new Date(r.fecha).toLocaleString('es-CO') : '' })),
      color: EAM_COLOR,
    })
    toast.success('Excel generado')
  }

  const criticasTotales = flota.reduce((s, v) => s + v.criticas, 0)

  return (
    <Layout>
      <Box sx={{ p: { xs: 2, md: 3 } }}>
        <Stack direction="row" alignItems="center" spacing={1.5} mb={3}>
          <Button onClick={() => navigate('/eam/neumaticos')} startIcon={<BackIcon />} size="small"
            sx={{ color: VAR.textoSecundario, textTransform: 'none', minWidth: 0 }}>Neumáticos</Button>
          <Divider orientation="vertical" flexItem sx={{ borderColor: VAR.divisor }} />
          <Assessment sx={{ color: EAM_COLOR }} />
          <Box>
            <Typography variant="h5" fontWeight={800} color={EAM_DARK}>Informes de neumáticos</Typography>
            <Typography fontSize={12.5} color="text.secondary">
              Elige el informe y el periodo, revisa la vista previa y descárgalo en Excel o PDF
            </Typography>
          </Box>
        </Stack>

        {/* Tipo de informe */}
        {GRUPOS_INFORME.map(grupo => (
        <Box key={grupo} mb={2}>
        <Typography fontSize={12} fontWeight={700} color="#94A3B8" letterSpacing="0.06em" mb={1}>{grupo.toUpperCase()}</Typography>
        <Grid container spacing={2}>
          {INFORMES.filter(inf => inf.grupo === grupo).map(inf => {
            const activo = tipo === inf.id
            return (
              <Grid key={inf.id} size={{ xs: 12, sm: 6, md: inf.grupo === 'Rendimiento y costos' ? 2.4 : inf.grupo === 'TittanLite' ? 3 : 4 }}>
                <Card
                  onClick={() => setTipo(inf.id)}
                  sx={{
                    cursor: 'pointer', height: '100%', bgcolor: VAR.superficie,
                    border: activo ? `2px solid ${EAM_COLOR}` : '1px solid #E5E7EB',
                    boxShadow: activo ? `0 6px 20px ${alpha(EAM_COLOR, 0.2)}` : undefined,
                    transition: 'border-color .15s, box-shadow .15s',
                  }}
                >
                  <CardContent>
                    <Stack direction="row" alignItems="center" gap={1} mb={0.75}>
                      <Box sx={{ color: activo ? EAM_COLOR : '#94A3B8' }}>{inf.icono}</Box>
                      <Typography fontWeight={700} fontSize={14}>{inf.titulo}</Typography>
                    </Stack>
                    <Typography fontSize={12} color="text.secondary">{inf.descripcion}</Typography>
                  </CardContent>
                </Card>
              </Grid>
            )
          })}
        </Grid>
        </Box>
        ))}

        {/* Periodo y filtros */}
        <Card sx={{ bgcolor: VAR.superficie, mb: 2 }}>
          <CardContent sx={{ py: 2, '&:last-child': { pb: 2 } }}>
            <Stack direction={{ xs: 'column', lg: 'row' }} spacing={1.5} alignItems={{ lg: 'center' }} flexWrap="wrap" useFlexGap>
              <TextField size="small" type="date" label="Desde" value={desde}
                onChange={e => setDesde(e.target.value)} InputLabelProps={{ shrink: true }} sx={{ minWidth: 155 }} />
              <TextField size="small" type="date" label="Hasta" value={hasta}
                onChange={e => setHasta(e.target.value)} InputLabelProps={{ shrink: true }} sx={{ minWidth: 155 }} />
              <Stack direction="row" alignItems="center">
                {rangoRapido('7 días', 7)}{rangoRapido('30 días', 30)}{rangoRapido('90 días', 90)}
              </Stack>
              {tipo !== 'COMPOSICION' && !DE_LITE.includes(tipo) && tipo !== 'RECAMBIO' && !DE_RENDIMIENTO.includes(tipo) && (
                <TextField select size="small" label="Vehículo" value={vehId}
                  onChange={e => setVehId(e.target.value)} sx={{ minWidth: 220 }}>
                  <MenuItem value="">Toda la flota</MenuItem>
                  {vehiculos.map(v => (
                    <MenuItem key={v.id} value={String(v.id)}>{v.placa || v.codigo} — {v.nombre}</MenuItem>
                  ))}
                </TextField>
              )}
              {tipo === 'ESTADO_FLOTA' && (
                <BotonesEnviar informe={{ tipo: 'llantas_flota_pdf', desde: desde || undefined, hasta: hasta || undefined,
                  tipo_vehiculo: tipoVeh || undefined }} />
              )}
              {tipo === 'ESTADO_FLOTA' && (
                <TextField select size="small" label="Tipo de vehículo" value={tipoVeh}
                  onChange={e => setTipoVeh(e.target.value)} sx={{ minWidth: 170 }}>
                  <MenuItem value="">Todos los tipos</MenuItem>
                  {TIPOS_VEHICULO.map(([v, et]) => <MenuItem key={v} value={v}>{et}</MenuItem>)}
                </TextField>
              )}
              {(desde || hasta || vehId) && (
                <Button size="small" onClick={() => { setDesde(''); setHasta(''); setVehId('') }}
                  sx={{ textTransform: 'none', color: VAR.textoSecundario }}>Limpiar</Button>
              )}
              <Box flex={1} />
              {tipo === 'ESTADO_FLOTA' && (
                <Button variant="contained" startIcon={<PictureAsPdf />} disabled={generando || !!trabajo}
                  onClick={generarPDF}
                  sx={{ bgcolor: '#DC2626', '&:hover': { bgcolor: '#B91C1C' }, textTransform: 'none', fontWeight: 700 }}>
                  {generando ? 'Generando…' : trabajo ? 'Preparando informe…' : 'Informe PDF'}
                </Button>
              )}
              {tipo === 'COMPOSICION' && <BotonInformePDF tipo="COMPOSICION" disabled={cargando || !composicion.length} />}
              {!DE_LITE.includes(tipo) && tipo !== 'RECAMBIO' && !DE_RENDIMIENTO.includes(tipo) && (
                <Button variant="contained" startIcon={<Download />} disabled={cargando}
                  onClick={generarExcel}
                  sx={{ bgcolor: EAM_COLOR, '&:hover': { bgcolor: EAM_DARK }, textTransform: 'none', fontWeight: 700 }}>
                  Descargar Excel
                </Button>
              )}
            </Stack>
            {tipo === 'ESTADO_FLOTA' && (
              <Box mt={1.5}>
                <Typography fontSize={11.5} color="text.secondary" mb={1}>
                  Llantas del informe{hayFiltros(filtrosInforme) ? '' : ' (todas las montadas)'}: los vehículos sin ninguna llanta del filtro no entran.
                  Con más de 200 vehículos el informe se prepara en segundo plano y se descarga solo al terminar.
                </Typography>
                <FiltrosLlantasBarra alcance="MONTADAS" valor={filtrosInforme} onChange={setFiltrosInforme} />
              </Box>
            )}
            {DE_RENDIMIENTO.includes(tipo) ? (
              <Typography fontSize={11.5} color="text.secondary" mt={1.5}>
                Entran las vidas de llanta que rodaron en algún momento del periodo, con todos sus kilómetros y su costo.
                {!desde && !hasta && ' Sin fechas se toma todo el histórico.'}
              </Typography>
            ) : !desde && !hasta && (
              <Typography fontSize={11.5} color="text.secondary" mt={1.5}>
                Sin fechas se toma todo el histórico.
              </Typography>
            )}
          </CardContent>
        </Card>

        {/* Vista previa */}
        {tipo === 'TABLERO' && <TableroRendimiento desde={desde} hasta={hasta} />}
        {tipo === 'CPK' && <InformeMetrica key="cpk" metrica="cpk" desde={desde} hasta={hasta} />}
        {tipo === 'KM' && <InformeMetrica key="km" metrica="km" desde={desde} hasta={hasta} />}
        {tipo === 'KM_MM' && <InformeMetrica key="km_mm" metrica="km_mm" desde={desde} hasta={hasta} />}
        {tipo === 'VIDAS' && <DetalleVidas desde={desde} hasta={hasta} />}
        {tipo === 'TITTANLITE' && <InformeTittanLite desde={desde} hasta={hasta} />}
        {tipo === 'LITE_TABLERO' && <TableroTittanLite desde={desde} hasta={hasta} />}
        {tipo === 'LITE_DESECHO' && <TableroDesechoLite desde={desde} hasta={hasta} />}
        {tipo === 'LITE_EXPORTAR' && <ExportarTittanLite desde={desde} hasta={hasta} />}
        {tipo === 'RECAMBIO' && <PlanRecambio />}

        {tipo === 'ESTADO_FLOTA' && (
          <Stack spacing={2}>
            <EstadoLlantasPiso desde={desde} hasta={hasta} activoId={vehId} />
            {criticasTotales > 0 && (
              <Alert severity="error" sx={{ py: 0.5 }}>
                {criticasTotales} llanta(s) en o bajo la profundidad mínima ({profMin} mm) en el periodo seleccionado.
              </Alert>
            )}
            {flota.length === 0 && !cargando && (
              <Alert severity="info">
                No hay vehículos con esquema de ejes configurado. Asígnales una categoría en
                <b> Neumáticos → Configuración → Ejes y llantas por vehículo</b>.
              </Alert>
            )}
            {flota.map(v => (
              <Card key={v.activo_id} sx={{ bgcolor: VAR.superficie }}>
                <CardContent>
                  <Stack direction="row" alignItems="center" justifyContent="space-between" flexWrap="wrap" gap={1} mb={1.5}>
                    <Box>
                      <Typography fontWeight={800} fontSize={15}>{v.placa || v.codigo}</Typography>
                      <Typography fontSize={11.5} color="text.secondary">
                        {v.codigo}{v.nombre ? ` · ${v.nombre}` : ''}
                        {v.odometro != null ? ` · ${v.odometro.toLocaleString('es-CO')} km` : ''}
                      </Typography>
                    </Box>
                    <Stack direction="row" gap={0.75}>
                      <Chip size="small" label={`${v.posiciones_ocupadas}/${v.total_posiciones} posiciones`} sx={{ fontSize: 11 }} />
                      {v.criticas > 0 && <Chip size="small" color="error" label={`${v.criticas} crítica(s)`} sx={{ fontSize: 11 }} />}
                    </Stack>
                  </Stack>
                  <Grid container spacing={2}>
                    <Grid size={{ xs: 12, md: 7 }}>
                      <Box sx={{ overflowX: 'auto' }}>
                        <Table size="small">
                          <TableHead>
                            <TableRow sx={{ bgcolor: alpha(EAM_COLOR, 0.08) }}>
                              {['Pos.', 'Llanta', 'Vida', 'Prof. mín.', 'Últ. inspección'].map(h => (
                                <TableCell key={h} sx={{ fontWeight: 700, fontSize: 11 }}>{h}</TableCell>
                              ))}
                            </TableRow>
                          </TableHead>
                          <TableBody>
                            {v.posiciones.map(p => (
                              <TableRow key={p.posicion} hover>
                                <TableCell sx={{ fontSize: 12 }}>{p.numero != null ? `Pos. ${p.numero}` : 'Repuesto'}</TableCell>
                                <TableCell sx={{ fontSize: 12 }}>
                                  {p.codigo ?? <Typography component="span" fontSize={11.5} color="text.disabled">vacía</Typography>}
                                </TableCell>
                                <TableCell sx={{ fontSize: 12 }}>{p.vida ?? '—'}</TableCell>
                                <TableCell sx={{
                                  fontSize: 12, fontWeight: 700,
                                  color: p.profundidad_min == null ? 'inherit'
                                    : p.profundidad_min <= profMin ? '#DC2626'
                                    : p.profundidad_min <= profMin * 1.5 ? '#D97706' : '#16A34A',
                                }}>
                                  {p.profundidad_min != null ? `${p.profundidad_min} mm` : '—'}
                                </TableCell>
                                <TableCell sx={{ fontSize: 11.5 }}>
                                  {p.fecha_inspeccion ? new Date(p.fecha_inspeccion).toLocaleDateString('es-CO') : '—'}
                                </TableCell>
                              </TableRow>
                            ))}
                          </TableBody>
                        </Table>
                      </Box>
                    </Grid>
                    <Grid size={{ xs: 12, md: 5 }}>
                      <Typography fontSize={12} fontWeight={700} color="#94A3B8" letterSpacing="0.06em" mb={0.75}>OBSERVACIONES</Typography>
                      {v.observaciones.length === 0 ? (
                        <Typography fontSize={12} color="text.secondary">Sin observaciones ni alertas en el periodo.</Typography>
                      ) : (
                        <Stack spacing={0.5}>
                          {v.observaciones.map((o, i) => (
                            <Paper key={i} elevation={0} sx={{ p: 1, bgcolor: /mínimo|minimo/i.test(o) ? '#FEF2F2' : '#F8FAFC', borderRadius: 1.5 }}>
                              <Typography fontSize={11.5} color={/mínimo|minimo/i.test(o) ? '#B91C1C' : '#475569'}>{o}</Typography>
                            </Paper>
                          ))}
                        </Stack>
                      )}
                    </Grid>
                  </Grid>
                </CardContent>
              </Card>
            ))}
          </Stack>
        )}

        {tipo === 'COMPOSICION' && (
          <Grid container spacing={2}>
            {Array.from(new Set(composicion.map(c => c.grupo))).map(grupo => (
              <Grid key={grupo} size={{ xs: 12, md: 6 }}>
                <Card sx={{ bgcolor: VAR.superficie, height: '100%' }}>
                  <CardContent>
                    <Typography fontWeight={700} mb={1}>{grupo}</Typography>
                    <Stack spacing={0.75}>
                      {composicion.filter(c => c.grupo === grupo).map(c => (
                        <Box key={`${grupo}-${c.valor}`}>
                          <Stack direction="row" justifyContent="space-between" mb={0.25}>
                            <Typography fontSize={12.5}>{c.valor}</Typography>
                            <Typography fontSize={12} fontWeight={700} color={EAM_DARK}>{c.cantidad} · {c.porcentaje}%</Typography>
                          </Stack>
                          <Box sx={{ height: 6, bgcolor: VAR.fondoSutil, borderRadius: 3, overflow: 'hidden' }}>
                            <Box sx={{ width: `${c.porcentaje}%`, height: '100%', bgcolor: EAM_COLOR }} />
                          </Box>
                        </Box>
                      ))}
                    </Stack>
                  </CardContent>
                </Card>
              </Grid>
            ))}
            {composicion.length === 0 && !cargando && (
              <Grid size={{ xs: 12 }}><Alert severity="info">No hay llantas montadas para calcular la composición.</Alert></Grid>
            )}
          </Grid>
        )}

        {tipo === 'HISTORIAL' && (
          <Card sx={{ bgcolor: VAR.superficie }}>
            <Box sx={{ overflowX: 'auto' }}>
              <Table size="small">
                <TableHead>
                  <TableRow sx={{ bgcolor: alpha(EAM_COLOR, 0.08) }}>
                    {['Fecha', 'Llanta', 'Vehículo', 'Posición', 'Vida', 'Prof. mín.', 'Presión', 'Técnico', 'Observaciones'].map(h => (
                      <TableCell key={h} sx={{ fontWeight: 700, fontSize: 11, whiteSpace: 'nowrap' }}>{h}</TableCell>
                    ))}
                  </TableRow>
                </TableHead>
                <TableBody>
                  {historial.map(r => (
                    <TableRow key={r.id} hover>
                      <TableCell sx={{ fontSize: 12, whiteSpace: 'nowrap' }}>{r.fecha ? new Date(r.fecha).toLocaleString('es-CO') : '—'}</TableCell>
                      <TableCell sx={{ fontSize: 12, fontWeight: 700 }}>{r.codigo}</TableCell>
                      <TableCell sx={{ fontSize: 12 }}>{r.vehiculo ?? '—'}</TableCell>
                      <TableCell sx={{ fontSize: 12 }}>{r.posicion ?? '—'}</TableCell>
                      <TableCell sx={{ fontSize: 12 }}>{r.vida ?? '—'}</TableCell>
                      <TableCell sx={{
                        fontSize: 12, fontWeight: 700,
                        color: r.profundidad_min == null ? 'inherit' : r.profundidad_min <= profMin ? '#DC2626' : 'inherit',
                      }}>{r.profundidad_min != null ? `${r.profundidad_min} mm` : '—'}</TableCell>
                      <TableCell sx={{ fontSize: 12 }}>{r.presion_psi != null ? `${r.presion_psi} psi` : '—'}</TableCell>
                      <TableCell sx={{ fontSize: 12 }}>{r.tecnico ?? '—'}</TableCell>
                      <TableCell sx={{ fontSize: 12 }}>{r.observaciones ?? '—'}</TableCell>
                    </TableRow>
                  ))}
                  {historial.length === 0 && (
                    <TableRow><TableCell colSpan={9} align="center">
                      <Typography color="text.secondary" py={3} fontSize={13}>
                        No hay inspecciones registradas en el periodo seleccionado.
                      </Typography>
                    </TableCell></TableRow>
                  )}
                </TableBody>
              </Table>
            </Box>
          </Card>
        )}
      </Box>
    </Layout>
  )
}
