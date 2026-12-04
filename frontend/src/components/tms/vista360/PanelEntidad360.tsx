import React, { useEffect, useState } from 'react'
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Divider,
  Drawer,
  IconButton,
  Paper,
  Stack,
  Tab,
  Tabs,
  TextField,
  Tooltip,
  Typography,
} from '@mui/material'
import {
  ArrowBack,
  Block,
  Build,
  Business,
  CheckCircle,
  Close,
  ContentCopy,
  DirectionsCar,
  LocalShipping,
  OpenInNew,
  Person,
  Phone,
  Route,
  Schedule,
  SwapHoriz,
  WarningAmber,
  WhatsApp,
} from '@mui/icons-material'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import toast from 'react-hot-toast'
import { tmsApi, type Entidad360TMS } from '@/api/tms'
import { COLOR_MODULO, ESTADO, VAR } from '@/config/marca'
import { MapaSeguimiento } from '@/components/mapa/MapaSeguimiento'
import { EnlaceEntidad } from './EnlaceEntidad'
import { EmparejamientoGADialog } from './EmparejamientoGADialog'
import { usePanel360 } from './usePanel360'

const fmtFecha = (iso?: string | null) => {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleString('es-CO', { dateStyle: 'short', timeStyle: 'short' })
  } catch {
    return iso
  }
}

const fmtMoneda = (v?: number | null) =>
  v == null ? '—' : new Intl.NumberFormat('es-CO', { style: 'currency', currency: 'COP', maximumFractionDigits: 0 }).format(v)

const enlaceWaMe = (tel?: string | null, texto = '') => {
  if (!tel) return null
  const dig = tel.replace(/\D/g, '')
  if (!dig) return null
  const num = dig.length === 10 ? `57${dig}` : dig
  return `https://wa.me/${num}${texto ? `?text=${encodeURIComponent(texto)}` : ''}`
}

const TITULO_ENTIDAD: Record<Entidad360TMS, { nombre: string; icono: React.ReactElement }> = {
  viaje: { nombre: 'Vista 360 · Viaje', icono: <LocalShipping fontSize="small" /> },
  vehiculo: { nombre: 'Vista 360 · Vehículo', icono: <DirectionsCar fontSize="small" /> },
  conductor: { nombre: 'Vista 360 · Conductor', icono: <Person fontSize="small" /> },
  ruta: { nombre: 'Vista 360 · Ruta', icono: <Route fontSize="small" /> },
  cliente: { nombre: 'Vista 360 · Cliente / Generador', icono: <Business fontSize="small" /> },
}

// ─── Vista 360: VIAJE ────────────────────────────────────────────────────────
const ContenidoViaje360: React.FC<{ id: number }> = ({ id }) => {
  const qc = useQueryClient()
  const [tab, setTab] = useState<'resumen' | 'linea_tiempo' | 'mapa' | 'costos' | 'documentos'>('resumen')
  const [accionModal, setAccionModal] = useState<'novedad' | 'eta' | 'llegada' | 'reasignar' | null>(null)
  const [texto, setTexto] = useState('')
  const [nuevaEta, setNuevaEta] = useState('')
  const [nuevoVehId, setNuevoVehId] = useState('')
  const [nuevoCondId, setNuevoCondId] = useState('')

  const { data: base, isLoading } = useQuery({
    queryKey: ['tms-360', 'viaje', id, 'resumen'],
    queryFn: () => tmsApi.vista360('viaje', id, 'resumen'),
  })

  const { data: seccionData, isFetching: cargandoSec } = useQuery({
    queryKey: ['tms-360', 'viaje', id, tab],
    queryFn: () => tmsApi.vista360('viaje', id, tab),
    enabled: tab !== 'resumen',
  })

  const mutNovedad = useMutation({
    mutationFn: () => tmsApi.registrarNovedadViaje360(id, { tipo: 'NOVEDAD', descripcion: texto.trim() }),
    onSuccess: () => {
      toast.success('Novedad registrada en línea de tiempo')
      setAccionModal(null); setTexto('')
      qc.invalidateQueries({ queryKey: ['tms-360', 'viaje', id] })
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || 'No se pudo registrar la novedad'),
  })

  const mutEta = useMutation({
    mutationFn: () => tmsApi.cambiarEtaViaje360(id, { nueva_eta: new Date(nuevaEta).toISOString(), motivo: texto.trim() }),
    onSuccess: () => {
      toast.success('ETA comprometida actualizada')
      setAccionModal(null); setTexto(''); setNuevaEta('')
      qc.invalidateQueries({ queryKey: ['tms-360', 'viaje', id] })
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || 'No se pudo actualizar la ETA'),
  })

  const mutLlegada = useMutation({
    mutationFn: () => tmsApi.marcarLlegadaManual360(id, { evidencia: texto.trim() }),
    onSuccess: () => {
      toast.success('Llegada manual registrada')
      setAccionModal(null); setTexto('')
      qc.invalidateQueries({ queryKey: ['tms-360', 'viaje', id] })
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || 'No se pudo marcar la llegada'),
  })

  const mutReasignar = useMutation({
    mutationFn: () =>
      tmsApi.reasignarViaje360(id, {
        vehiculo_id: nuevoVehId ? Number(nuevoVehId) : undefined,
        conductor_hcm_id: nuevoCondId ? Number(nuevoCondId) : undefined,
        motivo: texto.trim(),
      }),
    onSuccess: () => {
      toast.success('Viaje reasignado')
      setAccionModal(null); setTexto(''); setNuevoVehId(''); setNuevoCondId('')
      qc.invalidateQueries({ queryKey: ['tms-360', 'viaje', id] })
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || 'No se pudo reasignar'),
  })

  if (isLoading || !base?.resumen) return <Box textAlign="center" py={6}><CircularProgress /></Box>
  const r = base.resumen

  return (
    <Stack spacing={2}>
      <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
        <Typography variant="h6" fontWeight={800}>{r.codigo}</Typography>
        <Chip size="small" label={r.estado} color={r.estado === 'ENTREGADO' ? 'success' : 'primary'} />
        {r.alertas_abiertas > 0 && <Chip size="small" color="error" icon={<WarningAmber fontSize="small" />} label={`${r.alertas_abiertas} alerta(s)`} />}
      </Stack>

      <Typography variant="body2" color="text.secondary">
        {r.origen_ciudad || '—'} → {r.destino_ciudad || '—'} {r.distancia_km ? `· ${r.distancia_km} km` : ''}
      </Typography>

      {/* Enlaces encadenados a entidades relacionadas */}
      <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2 }}>
        <Stack spacing={0.75}>
          <Stack direction="row" justifyContent="space-between">
            <Typography variant="caption" color="text.secondary">Vehículo</Typography>
            <Typography variant="body2">
              {r.vehiculo ? <EnlaceEntidad tipo="vehiculo" id={r.vehiculo.id} etiqueta={r.vehiculo.placa || `#${r.vehiculo.id}`} mostrarIcono /> : '—'}
            </Typography>
          </Stack>
          <Stack direction="row" justifyContent="space-between">
            <Typography variant="caption" color="text.secondary">Conductor</Typography>
            <Typography variant="body2">
              {r.conductor ? <EnlaceEntidad tipo="conductor" id={r.conductor.id} etiqueta={r.conductor.nombre} mostrarIcono /> : '—'}
            </Typography>
          </Stack>
          <Stack direction="row" justifyContent="space-between">
            <Typography variant="caption" color="text.secondary">Ruta</Typography>
            <Typography variant="body2">
              {r.ruta ? <EnlaceEntidad tipo="ruta" id={r.ruta.id} etiqueta={r.ruta.nombre} mostrarIcono /> : '—'}
            </Typography>
          </Stack>
          <Stack direction="row" justifyContent="space-between">
            <Typography variant="caption" color="text.secondary">Cliente / Generador</Typography>
            <Typography variant="body2">
              {r.cliente ? <EnlaceEntidad tipo="cliente" id={r.cliente.id} etiqueta={r.cliente.nombre} mostrarIcono /> : '—'}
            </Typography>
          </Stack>
        </Stack>
      </Paper>

      {/* Acciones rápidas */}
      <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
        <Button size="small" variant="contained" onClick={() => setAccionModal('novedad')} sx={{ bgcolor: COLOR_MODULO }}>
          Registrar novedad
        </Button>
        <Button size="small" variant="outlined" startIcon={<Schedule fontSize="small" />} onClick={() => setAccionModal('eta')}>
          Cambiar ETA
        </Button>
        <Button size="small" variant="outlined" color="success" startIcon={<CheckCircle fontSize="small" />} onClick={() => setAccionModal('llegada')}>
          Llegada manual
        </Button>
        <Button size="small" variant="outlined" startIcon={<SwapHoriz fontSize="small" />} onClick={() => setAccionModal('reasignar')}>
          Reasignar
        </Button>
      </Stack>

      <Tabs value={tab} onChange={(_, v) => setTab(v)} variant="scrollable" scrollButtons="auto">
        <Tab value="resumen" label="Resumen & OTIF" />
        <Tab value="linea_tiempo" label="Línea de tiempo" />
        <Tab value="mapa" label="Mapa" />
        <Tab value="costos" label="Costos" />
        <Tab value="documentos" label="Docs & POD" />
      </Tabs>

      {tab === 'resumen' && (
        <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2 }}>
          <Stack spacing={0.75}>
            <Typography variant="caption" color="text.secondary">ETA comprometida: <b>{fmtFecha(r.fecha_programada_entrega)}</b></Typography>
            <Typography variant="caption" color="text.secondary">Entrega real: <b>{fmtFecha(r.fecha_real_entrega)}</b></Typography>
            <Typography variant="caption" color="text.secondary">Valor flete: <b>{fmtMoneda(r.valor_flete)}</b></Typography>
            <Stack direction="row" spacing={1} pt={0.5}>
              <Chip size="small" label={`On Time: ${r.otif?.on_time === null ? 'N/D' : r.otif?.on_time ? 'Sí' : 'No'}`} color={r.otif?.on_time ? 'success' : 'default'} />
              <Chip size="small" label={`In Full: ${r.otif?.in_full === null ? 'N/D' : r.otif?.in_full ? 'Sí' : 'No'}`} color={r.otif?.in_full ? 'success' : 'default'} />
            </Stack>
            {r.otif?.motivo && <Alert severity="warning">Motivo OTIF: {r.otif.motivo}</Alert>}
          </Stack>
        </Paper>
      )}

      {tab !== 'resumen' && cargandoSec && <Box textAlign="center" py={3}><CircularProgress size={24} /></Box>}

      {tab === 'linea_tiempo' && !cargandoSec && (
        <Stack spacing={1}>
          {(seccionData?.linea_tiempo ?? []).length === 0 ? (
            <Typography variant="body2" color="text.secondary">Sin eventos registrados.</Typography>
          ) : (
            (seccionData?.linea_tiempo ?? []).map((ev: any, idx: number) => (
              <Paper key={`${ev.origen}-${ev.id}-${idx}`} variant="outlined" sx={{ p: 1.25, borderRadius: 1.5 }}>
                <Stack direction="row" justifyContent="space-between">
                  <Typography variant="caption" fontWeight={700}>{ev.titulo}</Typography>
                  <Typography variant="caption" color="text.secondary">{fmtFecha(ev.fecha)}</Typography>
                </Stack>
                {ev.descripcion && <Typography variant="caption" color="text.secondary">{ev.descripcion}</Typography>}
              </Paper>
            ))
          )}
        </Stack>
      )}

      {tab === 'mapa' && !cargandoSec && (
        seccionData?.mapa?.ultima_posicion || seccionData?.mapa?.origen ? (
          <MapaSeguimiento
            origen={seccionData.mapa.origen ? { lat: seccionData.mapa.origen.lat, lng: seccionData.mapa.origen.lng, etiqueta: seccionData.mapa.origen.ciudad || 'Origen' } : undefined}
            destino={seccionData.mapa.destino ? { lat: seccionData.mapa.destino.lat, lng: seccionData.mapa.destino.lng, etiqueta: seccionData.mapa.destino.ciudad || 'Destino' } : undefined}
            actual={seccionData.mapa.ultima_posicion ? { lat: seccionData.mapa.ultima_posicion.lat, lng: seccionData.mapa.ultima_posicion.lng, etiqueta: r.codigo } : undefined}
            recorrido={(seccionData.mapa.recorrido ?? []).map((p: any) => ({ lat: p.lat, lng: p.lng }))}
            claveAjuste={`viaje360-${id}`}
            altura={260}
            mostrarLeyenda={false}
          />
        ) : (
          <Alert severity="info">Este viaje no tiene coordenadas GPS registradas todavía.</Alert>
        )
      )}

      {tab === 'costos' && !cargandoSec && (
        <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2 }}>
          <Typography variant="subtitle2" fontWeight={700} mb={1}>Costos del viaje</Typography>
          {seccionData?.costos?.costo ? (
            <Stack spacing={0.5}>
              <Typography variant="caption">Combustible: <b>{fmtMoneda(seccionData.costos.costo.combustible)}</b></Typography>
              <Typography variant="caption">Peajes: <b>{fmtMoneda(seccionData.costos.costo.peajes)}</b></Typography>
              <Typography variant="caption">Total costos: <b>{fmtMoneda(seccionData.costos.costo.total_costos)}</b></Typography>
              <Typography variant="caption">Margen: <b>{fmtMoneda(seccionData.costos.costo.margen)}</b></Typography>
            </Stack>
          ) : (
            <Typography variant="body2" color="text.secondary">Sin estructura de costos registrada.</Typography>
          )}
          <Divider sx={{ my: 1.5 }} />
          <Typography variant="subtitle2" fontWeight={700} mb={0.5}>Liquidación</Typography>
          {seccionData?.costos?.liquidacion ? (
            <Typography variant="caption">
              Estado: <b>{seccionData.costos.liquidacion.estado}</b> · Total pagar: <b>{fmtMoneda(seccionData.costos.liquidacion.total_pagar)}</b>
            </Typography>
          ) : (
            <Typography variant="body2" color="text.secondary">Sin liquidación generada.</Typography>
          )}
        </Paper>
      )}

      {tab === 'documentos' && !cargandoSec && (
        <Stack spacing={1.5}>
          <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2 }}>
            <Typography variant="subtitle2" fontWeight={700} mb={0.5}>Prueba de entrega (POD)</Typography>
            {seccionData?.documentos?.pod ? (
              <Typography variant="caption">
                Recibió: <b>{seccionData.documentos.pod.nombre_receptor || '—'}</b> · {fmtFecha(seccionData.documentos.pod.fecha_entrega)}
              </Typography>
            ) : (
              <Typography variant="body2" color="text.secondary">Sin POD registrado.</Typography>
            )}
          </Paper>
          <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2 }}>
            <Typography variant="subtitle2" fontWeight={700} mb={0.75}>Documentos ({seccionData?.documentos?.documentos?.length ?? 0})</Typography>
            {(seccionData?.documentos?.documentos ?? []).map((d: any) => (
              <Typography key={d.id} variant="caption" display="block">
                • {d.tipo} {d.numero_documento || ''} ({d.estado})
              </Typography>
            ))}
          </Paper>
        </Stack>
      )}

      {/* Diálogo acciones rápidas */}
      <Dialog open={!!accionModal} onClose={() => setAccionModal(null)} maxWidth="xs" fullWidth>
        <DialogTitle>
          {accionModal === 'novedad' && 'Registrar novedad en el viaje'}
          {accionModal === 'eta' && 'Cambiar ETA comprometida'}
          {accionModal === 'llegada' && 'Marcar llegada manual con evidencia'}
          {accionModal === 'reasignar' && 'Reasignar vehículo / conductor'}
        </DialogTitle>
        <DialogContent>
          <Stack spacing={1.5} sx={{ pt: 1 }}>
            {accionModal === 'eta' && (
              <TextField size="small" type="datetime-local" label="Nueva ETA" InputLabelProps={{ shrink: true }} value={nuevaEta} onChange={(e) => setNuevaEta(e.target.value)} fullWidth />
            )}
            {accionModal === 'reasignar' && (
              <>
                <TextField size="small" type="number" label="ID Vehículo (opcional)" value={nuevoVehId} onChange={(e) => setNuevoVehId(e.target.value)} fullWidth />
                <TextField size="small" type="number" label="ID Conductor (opcional)" value={nuevoCondId} onChange={(e) => setNuevoCondId(e.target.value)} fullWidth />
              </>
            )}
            <TextField
              size="small"
              multiline
              minRows={3}
              fullWidth
              label={accionModal === 'llegada' ? 'Evidencia de llegada' : accionModal === 'novedad' ? 'Descripción de la novedad' : 'Motivo del cambio'}
              value={texto}
              onChange={(e) => setTexto(e.target.value)}
            />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setAccionModal(null)}>Cancelar</Button>
          <Button
            variant="contained"
            disabled={texto.trim().length < 3 || (accionModal === 'eta' && !nuevaEta)}
            sx={{ bgcolor: COLOR_MODULO }}
            onClick={() => {
              if (accionModal === 'novedad') mutNovedad.mutate()
              if (accionModal === 'eta') mutEta.mutate()
              if (accionModal === 'llegada') mutLlegada.mutate()
              if (accionModal === 'reasignar') mutReasignar.mutate()
            }}
          >
            Guardar
          </Button>
        </DialogActions>
      </Dialog>
    </Stack>
  )
}

// ─── Vista 360: VEHÍCULO (con GA/EAM) ────────────────────────────────────────
const ContenidoVehiculo360: React.FC<{ id: number }> = ({ id }) => {
  const nav = useNavigate()
  const qc = useQueryClient()
  const [tab, setTab] = useState<'resumen' | 'viajes' | 'ga' | 'combustible' | 'documentos'>('resumen')
  const [abrirEmpGA, setAbrirEmpGA] = useState(false)

  const { data: base, isLoading } = useQuery({
    queryKey: ['tms-360', 'vehiculo', id, 'resumen'],
    queryFn: () => tmsApi.vista360('vehiculo', id, 'resumen'),
  })

  const { data: secData, isFetching: cargandoSec } = useQuery({
    queryKey: ['tms-360', 'vehiculo', id, tab],
    queryFn: () => tmsApi.vista360('vehiculo', id, tab),
    enabled: tab !== 'resumen',
  })

  const mutBloquear = useMutation({
    mutationFn: (bloquear: boolean) =>
      tmsApi.bloquearVehiculoDespacho360(id, { bloquear, motivo: bloquear ? 'Bloqueado desde Vista 360' : 'Habilitado desde Vista 360' }),
    onSuccess: (res) => {
      toast.success(`Estado actualizado a ${res.estado_operativo}`)
      qc.invalidateQueries({ queryKey: ['tms-360', 'vehiculo', id] })
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || 'No se pudo actualizar estado'),
  })

  if (isLoading || !base?.resumen) return <Box textAlign="center" py={6}><CircularProgress /></Box>
  const r = base.resumen
  const bloqueado = r.estado_operativo === 'EN_MANTENIMIENTO'

  return (
    <Stack spacing={2}>
      <Stack direction="row" spacing={1} alignItems="center">
        <Typography variant="h6" fontWeight={800}>{r.placa}</Typography>
        <Chip size="small" label={r.estado_operativo} color={bloqueado ? 'warning' : 'success'} />
      </Stack>
      <Typography variant="body2" color="text.secondary">
        {[r.marca, r.modelo, r.anio].filter(Boolean).join(' ')} · {r.tipo_vehiculo}
      </Typography>

      <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
        <Button size="small" variant="outlined" startIcon={<Build fontSize="small" />} onClick={() => nav('/eam/ordenes-trabajo')}>
          Abrir GA / OTs
        </Button>
        <Button
          size="small"
          variant="outlined"
          color={bloqueado ? 'success' : 'warning'}
          startIcon={<Block fontSize="small" />}
          onClick={() => mutBloquear.mutate(!bloqueado)}
        >
          {bloqueado ? 'Habilitar para despacho' : 'Bloquear para despacho'}
        </Button>
        {!r.activo_ga && (
          <Button size="small" variant="contained" onClick={() => setAbrirEmpGA(true)} sx={{ bgcolor: COLOR_MODULO }}>
            Vincular con GA
          </Button>
        )}
      </Stack>

      <Tabs value={tab} onChange={(_, v) => setTab(v)} variant="scrollable" scrollButtons="auto">
        <Tab value="resumen" label="Resumen" />
        <Tab value="ga" label="GA (Mantenimiento)" />
        <Tab value="viajes" label="Viajes & Alertas" />
        <Tab value="combustible" label="Combustible" />
        <Tab value="documentos" label="Documentos" />
      </Tabs>

      {tab === 'resumen' && (
        <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2 }}>
          <Stack spacing={0.75}>
            <Typography variant="caption">Viajes totales: <b>{r.total_viajes}</b> ({r.viajes_activos} activos)</Typography>
            <Typography variant="caption">Kilómetros acumulados: <b>{r.km_totales} km</b></Typography>
            <Typography variant="caption">Costo por km: <b>{r.costo_por_km != null ? fmtMoneda(r.costo_por_km) : '—'}</b></Typography>
            <Typography variant="caption">Alertas abiertas: <b>{r.alertas_abiertas}</b></Typography>
            <Typography variant="caption">
              Activo en GA: <b>{r.activo_ga ? `${r.activo_ga.codigo} · ${r.activo_ga.nombre}` : 'Sin vincular'}</b>
            </Typography>
          </Stack>
        </Paper>
      )}

      {tab !== 'resumen' && cargandoSec && <Box textAlign="center" py={3}><CircularProgress size={24} /></Box>}

      {tab === 'ga' && !cargandoSec && (
        !secData?.ga?.vinculado ? (
          <Alert
            severity="info"
            action={<Button size="small" onClick={() => setAbrirEmpGA(true)}>Vincular</Button>}
          >
            Este vehículo aún no está vinculado con un activo de GA (EAM).
          </Alert>
        ) : (
          <Stack spacing={1.5}>
            <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2 }}>
              <Typography variant="subtitle2" fontWeight={700} mb={0.75}>
                OTs abiertas ({secData.ga.ordenes_abiertas.length})
              </Typography>
              {secData.ga.ordenes_abiertas.length === 0 ? (
                <Typography variant="caption" color="text.secondary">Sin órdenes abiertas en GA.</Typography>
              ) : (
                secData.ga.ordenes_abiertas.map((ot: any) => (
                  <Typography key={ot.id} variant="caption" display="block">
                    • <b>{ot.numero}</b> ({ot.prioridad} · {ot.estado}): {ot.descripcion}
                  </Typography>
                ))
              )}
            </Paper>
            <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2 }}>
              <Typography variant="subtitle2" fontWeight={700}>Próximo preventivo</Typography>
              <Typography variant="caption" color="text.secondary">
                {secData.ga.proximo_preventivo
                  ? `${secData.ga.proximo_preventivo.nombre} · ${fmtFecha(secData.ga.proximo_preventivo.proxima_fecha)}`
                  : 'Sin plan preventivo próximo'}
              </Typography>
            </Paper>
            <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2 }}>
              <Typography variant="subtitle2" fontWeight={700}>Llantas montadas ({secData.ga.llantas.length})</Typography>
              {secData.ga.llantas.slice(0, 6).map((ll: any) => (
                <Typography key={ll.id} variant="caption" display="block">
                  • Pos {ll.posicion || '—'} · {ll.codigo}: {ll.profundidad_actual ?? '—'} mm
                </Typography>
              ))}
            </Paper>
            <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2 }}>
              <Typography variant="subtitle2" fontWeight={700}>Último análisis de aceite</Typography>
              <Typography variant="caption" color="text.secondary">
                {secData.ga.ultimo_aceite
                  ? `${secData.ga.ultimo_aceite.estado || '—'} (${fmtFecha(secData.ga.ultimo_aceite.fecha_muestra)}) — ${secData.ga.ultimo_aceite.diagnostico || ''}`
                  : 'Sin análisis de aceite registrado'}
              </Typography>
            </Paper>
          </Stack>
        )
      )}

      {tab === 'viajes' && !cargandoSec && (
        <Stack spacing={1}>
          {(secData?.viajes?.items ?? []).map((v: any) => (
            <Paper key={v.id} variant="outlined" sx={{ p: 1, borderRadius: 1.5 }}>
              <Stack direction="row" justifyContent="space-between">
                <EnlaceEntidad tipo="viaje" id={v.id} etiqueta={v.codigo} />
                <Chip size="small" label={v.estado} />
              </Stack>
              <Typography variant="caption" color="text.secondary">
                {v.origen_ciudad || '—'} → {v.destino_ciudad || '—'}
              </Typography>
            </Paper>
          ))}
        </Stack>
      )}

      {tab === 'combustible' && !cargandoSec && (
        <Stack spacing={1}>
          {(secData?.combustible?.items ?? []).length === 0 ? (
            <Typography variant="body2" color="text.secondary">Sin registros de combustible.</Typography>
          ) : (
            (secData?.combustible?.items ?? []).map((c: any) => (
              <Paper key={c.id} variant="outlined" sx={{ p: 1 }}>
                <Typography variant="caption">{fmtFecha(c.fecha)} · {c.galones} gal · {fmtMoneda(c.costo_total)}</Typography>
              </Paper>
            ))
          )}
        </Stack>
      )}

      {tab === 'documentos' && !cargandoSec && (
        <Stack spacing={1}>
          {(secData?.documentos?.items ?? []).length === 0 ? (
            <Typography variant="body2" color="text.secondary">Sin documentos asociados en GA.</Typography>
          ) : (
            (secData?.documentos?.items ?? []).map((d: any) => (
              <Paper key={d.id} variant="outlined" sx={{ p: 1 }}>
                <Typography variant="caption"><b>{d.tipo}</b> {d.numero || ''} · Vence: {fmtFecha(d.fecha_vencimiento)}</Typography>
              </Paper>
            ))
          )}
        </Stack>
      )}

      <EmparejamientoGADialog open={abrirEmpGA} onClose={() => setAbrirEmpGA(false)} />
    </Stack>
  )
}

// ─── Vista 360: CONDUCTOR ────────────────────────────────────────────────────
const ContenidoConductor360: React.FC<{ id: number }> = ({ id }) => {
  const nav = useNavigate()
  const [tab, setTab] = useState<'resumen' | 'viajes' | 'documentos' | 'liquidaciones'>('resumen')

  const { data: base, isLoading } = useQuery({
    queryKey: ['tms-360', 'conductor', id, 'resumen'],
    queryFn: () => tmsApi.vista360('conductor', id, 'resumen'),
  })
  const { data: secData, isFetching: cargandoSec } = useQuery({
    queryKey: ['tms-360', 'conductor', id, tab],
    queryFn: () => tmsApi.vista360('conductor', id, tab),
    enabled: tab !== 'resumen',
  })

  if (isLoading || !base?.resumen) return <Box textAlign="center" py={6}><CircularProgress /></Box>
  const r = base.resumen

  return (
    <Stack spacing={2}>
      <Typography variant="h6" fontWeight={800}>{r.nombre_completo || `Conductor #${id}`}</Typography>
      <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
        {r.telefono && (
          <>
            <Button size="small" variant="outlined" startIcon={<Phone fontSize="small" />} component="a" href={`tel:${r.telefono}`}>
              Llamar
            </Button>
            <Button
              size="small"
              variant="outlined"
              startIcon={<WhatsApp fontSize="small" />}
              component="a"
              target="_blank"
              rel="noopener noreferrer"
              href={enlaceWaMe(r.telefono, `Hola ${r.nombre_completo}, contacto desde Torre de Control TMS`) ?? '#'}
              sx={{ color: ESTADO.exito, borderColor: ESTADO.exito }}
            >
              WhatsApp
            </Button>
          </>
        )}
        <Button size="small" variant="outlined" startIcon={<OpenInNew fontSize="small" />} onClick={() => nav('/tms/liquidaciones')}>
          Ver liquidaciones
        </Button>
      </Stack>

      <Tabs value={tab} onChange={(_, v) => setTab(v)} variant="scrollable" scrollButtons="auto">
        <Tab value="resumen" label="Resumen & OTIF" />
        <Tab value="viajes" label="Viajes" />
        <Tab value="documentos" label="Licencia & Docs" />
        <Tab value="liquidaciones" label="Liquidaciones" />
      </Tabs>

      {tab === 'resumen' && (
        <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2 }}>
          <Stack spacing={0.75}>
            <Typography variant="caption">Licencia: <b>{r.num_licencia || '—'}</b> ({r.categoria_licencia || '—'})</Typography>
            <Typography variant="caption">Vencimiento licencia: <b>{fmtFecha(r.fecha_vencimiento_licencia)}</b></Typography>
            <Typography variant="caption">Puntualidad OTIF: <b>{r.otif_pct != null ? `${r.otif_pct}%` : '—'}</b></Typography>
            <Typography variant="caption">Viajes: <b>{r.total_viajes}</b> ({r.viajes_activos} activos)</Typography>
            <Typography variant="caption">Alertas abiertas: <b>{r.alertas_abiertas}</b></Typography>
          </Stack>
        </Paper>
      )}

      {tab !== 'resumen' && cargandoSec && <Box textAlign="center" py={3}><CircularProgress size={24} /></Box>}

      {tab === 'viajes' && !cargandoSec && (
        <Stack spacing={1}>
          {(secData?.viajes?.items ?? []).map((v: any) => (
            <Paper key={v.id} variant="outlined" sx={{ p: 1 }}>
              <Stack direction="row" justifyContent="space-between">
                <EnlaceEntidad tipo="viaje" id={v.id} etiqueta={v.codigo} />
                {v.vehiculo_id && <EnlaceEntidad tipo="vehiculo" id={v.vehiculo_id} etiqueta={v.vehiculo_placa || ''} />}
              </Stack>
              <Typography variant="caption" color="text.secondary">{v.origen_ciudad || '—'} → {v.destino_ciudad || '—'} · {v.estado}</Typography>
            </Paper>
          ))}
        </Stack>
      )}

      {tab === 'documentos' && !cargandoSec && (
        <Stack spacing={1}>
          {(secData?.documentos?.items ?? []).length === 0 ? (
            <Typography variant="body2" color="text.secondary">Sin documentos adicionales registrados.</Typography>
          ) : (
            (secData?.documentos?.items ?? []).map((d: any) => (
              <Paper key={d.id} variant="outlined" sx={{ p: 1 }}>
                <Typography variant="caption"><b>{d.tipo_documento}</b> · Vence: {fmtFecha(d.fecha_vencimiento)}</Typography>
              </Paper>
            ))
          )}
        </Stack>
      )}

      {tab === 'liquidaciones' && !cargandoSec && (
        <Stack spacing={1}>
          {(secData?.liquidaciones?.items ?? []).length === 0 ? (
            <Typography variant="body2" color="text.secondary">Sin liquidaciones registradas.</Typography>
          ) : (
            (secData?.liquidaciones?.items ?? []).map((l: any) => (
              <Paper key={l.id} variant="outlined" sx={{ p: 1 }}>
                <Stack direction="row" justifyContent="space-between">
                  <EnlaceEntidad tipo="viaje" id={l.viaje_id} etiqueta={l.viaje_codigo} />
                  <Typography variant="caption" fontWeight={700}>{fmtMoneda(l.total_pagar)}</Typography>
                </Stack>
                <Typography variant="caption" color="text.secondary">{l.estado}</Typography>
              </Paper>
            ))
          )}
        </Stack>
      )}
    </Stack>
  )
}

// ─── Vista 360: RUTA ─────────────────────────────────────────────────────────
const ContenidoRuta360: React.FC<{ id: number }> = ({ id }) => {
  const nav = useNavigate()
  const [tab, setTab] = useState<'resumen' | 'viajes' | 'desvios' | 'geocerca'>('resumen')

  const { data: base, isLoading } = useQuery({
    queryKey: ['tms-360', 'ruta', id, 'resumen'],
    queryFn: () => tmsApi.vista360('ruta', id, 'resumen'),
  })
  const { data: secData, isFetching: cargandoSec } = useQuery({
    queryKey: ['tms-360', 'ruta', id, tab],
    queryFn: () => tmsApi.vista360('ruta', id, tab),
    enabled: tab !== 'resumen',
  })

  if (isLoading || !base?.resumen) return <Box textAlign="center" py={6}><CircularProgress /></Box>
  const r = base.resumen

  return (
    <Stack spacing={2}>
      <Typography variant="h6" fontWeight={800}>{r.nombre}</Typography>
      <Typography variant="body2" color="text.secondary">
        {r.origen_ciudad || '—'} → {r.destino_ciudad || '—'} · {r.distancia_km ?? '—'} km
      </Typography>
      <Button size="small" variant="outlined" startIcon={<OpenInNew fontSize="small" />} onClick={() => nav('/tms/rutas')} sx={{ alignSelf: 'flex-start' }}>
        Gestionar trazado / geocerca
      </Button>

      <Tabs value={tab} onChange={(_, v) => setTab(v)} variant="scrollable" scrollButtons="auto">
        <Tab value="resumen" label="Resumen" />
        <Tab value="viajes" label="Viajes" />
        <Tab value="desvios" label="Desvíos" />
        <Tab value="geocerca" label="Geocerca" />
      </Tabs>

      {tab === 'resumen' && (
        <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2 }}>
          <Stack spacing={0.75}>
            <Typography variant="caption">Viajes en esta ruta: <b>{r.total_viajes}</b></Typography>
            <Typography variant="caption">Tiempo estimado: <b>{r.tiempo_estimado_min ?? '—'} min</b></Typography>
            <Typography variant="caption">Tiempo real promedio: <b>{r.tiempo_real_prom_min ?? '—'} min</b></Typography>
            <Typography variant="caption">Costo promedio: <b>{fmtMoneda(r.costo_promedio)}</b></Typography>
          </Stack>
        </Paper>
      )}

      {tab !== 'resumen' && cargandoSec && <Box textAlign="center" py={3}><CircularProgress size={24} /></Box>}

      {tab === 'viajes' && !cargandoSec && (
        <Stack spacing={1}>
          {(secData?.viajes?.items ?? []).map((v: any) => (
            <Paper key={v.id} variant="outlined" sx={{ p: 1 }}>
              <Stack direction="row" justifyContent="space-between">
                <EnlaceEntidad tipo="viaje" id={v.id} etiqueta={v.codigo} />
                <Chip size="small" label={v.estado} />
              </Stack>
            </Paper>
          ))}
        </Stack>
      )}

      {tab === 'desvios' && !cargandoSec && (
        <Stack spacing={1}>
          {(secData?.desvios?.items ?? []).length === 0 ? (
            <Typography variant="body2" color="text.secondary">Sin desvíos registrados en esta ruta.</Typography>
          ) : (
            (secData?.desvios?.items ?? []).map((d: any) => (
              <Paper key={d.id} variant="outlined" sx={{ p: 1 }}>
                <EnlaceEntidad tipo="viaje" id={d.viaje_id} etiqueta={d.viaje_codigo} />
                <Typography variant="caption" color="text.secondary" display="block">{d.mensaje}</Typography>
              </Paper>
            ))
          )}
        </Stack>
      )}

      {tab === 'geocerca' && !cargandoSec && (
        <Stack spacing={1}>
          {(secData?.geocerca?.versiones ?? []).length === 0 ? (
            <Typography variant="body2" color="text.secondary">Sin versiones de trazado registradas.</Typography>
          ) : (
            (secData?.geocerca?.versiones ?? []).map((t: any) => (
              <Paper key={t.id} variant="outlined" sx={{ p: 1 }}>
                <Typography variant="caption"><b>v{t.version}</b> · {t.estado} · {t.ancho_corredor_m} m</Typography>
              </Paper>
            ))
          )}
        </Stack>
      )}
    </Stack>
  )
}

// ─── Vista 360: CLIENTE / GENERADOR ──────────────────────────────────────────
const ContenidoCliente360: React.FC<{ id: number }> = ({ id }) => {
  const nav = useNavigate()
  const [tab, setTab] = useState<'resumen' | 'viajes' | 'retrasos' | 'facturacion'>('resumen')

  const { data: base, isLoading } = useQuery({
    queryKey: ['tms-360', 'cliente', id, 'resumen'],
    queryFn: () => tmsApi.vista360('cliente', id, 'resumen'),
  })
  const { data: secData, isFetching: cargandoSec } = useQuery({
    queryKey: ['tms-360', 'cliente', id, tab],
    queryFn: () => tmsApi.vista360('cliente', id, tab),
    enabled: tab !== 'resumen',
  })

  if (isLoading || !base?.resumen) return <Box textAlign="center" py={6}><CircularProgress /></Box>
  const r = base.resumen

  return (
    <Stack spacing={2}>
      <Typography variant="h6" fontWeight={800}>{r.nombre}</Typography>
      <Typography variant="body2" color="text.secondary">{r.nit ? `NIT ${r.nit}` : ''} {r.ciudad ? `· ${r.ciudad}` : ''}</Typography>
      <Button size="small" variant="outlined" startIcon={<OpenInNew fontSize="small" />} onClick={() => nav(`/tms?cliente=${id}`)} sx={{ alignSelf: 'flex-start' }}>
        Filtrar tablero por este cliente
      </Button>

      <Tabs value={tab} onChange={(_, v) => setTab(v)} variant="scrollable" scrollButtons="auto">
        <Tab value="resumen" label="Resumen" />
        <Tab value="viajes" label="Viajes" />
        <Tab value="retrasos" label="Retrasos" />
        <Tab value="facturacion" label="Costos & Flete" />
      </Tabs>

      {tab === 'resumen' && (
        <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2 }}>
          <Stack spacing={0.75}>
            <Typography variant="caption">Total viajes: <b>{r.total_viajes}</b></Typography>
            <Typography variant="caption">OTIF: <b>{r.otif_pct != null ? `${r.otif_pct}%` : '—'}</b></Typography>
            <Typography variant="caption">Valor flete acumulado: <b>{fmtMoneda(r.valor_flete_total)}</b></Typography>
          </Stack>
        </Paper>
      )}

      {tab !== 'resumen' && cargandoSec && <Box textAlign="center" py={3}><CircularProgress size={24} /></Box>}

      {tab === 'viajes' && !cargandoSec && (
        <Stack spacing={1}>
          {(secData?.viajes?.items ?? []).map((v: any) => (
            <Paper key={v.id} variant="outlined" sx={{ p: 1 }}>
              <Stack direction="row" justifyContent="space-between">
                <EnlaceEntidad tipo="viaje" id={v.id} etiqueta={v.codigo} />
                <Chip size="small" label={v.estado} />
              </Stack>
              <Typography variant="caption" color="text.secondary">{v.origen_ciudad || '—'} → {v.destino_ciudad || '—'}</Typography>
            </Paper>
          ))}
        </Stack>
      )}

      {tab === 'retrasos' && !cargandoSec && (
        <Stack spacing={1}>
          {(secData?.retrasos?.causas ?? []).length === 0 ? (
            <Typography variant="body2" color="text.secondary">Sin incumplimientos registrados.</Typography>
          ) : (
            (secData?.retrasos?.causas ?? []).map((c: any, idx: number) => (
              <Paper key={idx} variant="outlined" sx={{ p: 1 }}>
                <Stack direction="row" justifyContent="space-between">
                  <Typography variant="caption">{c.motivo}</Typography>
                  <Chip size="small" label={c.cantidad} />
                </Stack>
              </Paper>
            ))
          )}
        </Stack>
      )}

      {tab === 'facturacion' && !cargandoSec && secData?.facturacion && (
        <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2 }}>
          <Stack spacing={0.75}>
            <Typography variant="caption">Flete facturable: <b>{fmtMoneda(secData.facturacion.flete_facturable)}</b></Typography>
            <Typography variant="caption">Costos asociados: <b>{fmtMoneda(secData.facturacion.costos_asociados)}</b></Typography>
            <Typography variant="caption">Margen estimado: <b>{fmtMoneda(secData.facturacion.margen_estimado)}</b></Typography>
          </Stack>
        </Paper>
      )}
    </Stack>
  )
}

// ─── Contenedor Drawer global 360 ────────────────────────────────────────────
export const PanelEntidad360: React.FC = () => {
  const { activa, cerrar, atras } = usePanel360()
  const [historialProfundidad, setHistorialProfundidad] = useState(0)

  useEffect(() => {
    if (activa) {
      setHistorialProfundidad((n) => n + 1)
    } else {
      setHistorialProfundidad(0)
    }
  }, [activa?.entidad, activa?.id])

  const copiarUrl = () => {
    try {
      navigator.clipboard?.writeText(window.location.href)
      toast.success('Enlace 360 copiado')
    } catch {
      toast.error('No se pudo copiar el enlace')
    }
  }

  return (
    <Drawer
      anchor="right"
      open={Boolean(activa)}
      onClose={cerrar}
      PaperProps={{ sx: { width: { xs: '100%', sm: 540 }, p: 2.5, bgcolor: VAR.superficie, color: VAR.textoPrincipal } }}
    >
      {activa && (
        <Box>
          <Stack direction="row" justifyContent="space-between" alignItems="center" mb={1.5}>
            <Stack direction="row" spacing={1} alignItems="center">
              {historialProfundidad > 1 && (
                <Tooltip title="Volver al panel anterior">
                  <IconButton size="small" aria-label="Volver al panel anterior" onClick={atras}>
                    <ArrowBack fontSize="small" />
                  </IconButton>
                </Tooltip>
              )}
              {TITULO_ENTIDAD[activa.entidad].icono}
              <Typography variant="subtitle1" fontWeight={700}>
                {TITULO_ENTIDAD[activa.entidad].nombre}
              </Typography>
            </Stack>
            <Stack direction="row" spacing={0.5}>
              <Tooltip title="Copiar enlace directo">
                <IconButton size="small" onClick={copiarUrl}>
                  <ContentCopy fontSize="small" />
                </IconButton>
              </Tooltip>
              <IconButton size="small" aria-label="Cerrar panel 360" onClick={cerrar}>
                <Close fontSize="small" />
              </IconButton>
            </Stack>
          </Stack>
          <Divider sx={{ mb: 2 }} />

          {activa.entidad === 'viaje' && <ContenidoViaje360 id={activa.id} />}
          {activa.entidad === 'vehiculo' && <ContenidoVehiculo360 id={activa.id} />}
          {activa.entidad === 'conductor' && <ContenidoConductor360 id={activa.id} />}
          {activa.entidad === 'ruta' && <ContenidoRuta360 id={activa.id} />}
          {activa.entidad === 'cliente' && <ContenidoCliente360 id={activa.id} />}
        </Box>
      )}
    </Drawer>
  )
}
