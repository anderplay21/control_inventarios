import React, { useEffect, useMemo, useRef, useState } from 'react'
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
  IconButton,
  MenuItem,
  Paper,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Tooltip,
  Typography,
  alpha,
} from '@mui/material'
import Grid from '@mui/material/Grid2'
import {
  AddAlert,
  CameraAlt,
  CheckCircle,
  DoneAll,
  Fullscreen,
  FullscreenExit,
  NotificationsActive,
  PlayArrow,
  Refresh,
  VolumeOff,
  VolumeUp,
  WarningAmber,
} from '@mui/icons-material'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { Layout } from '@/components/layout/Layout'
import { tmsApi, type ViajeTorreTMS } from '@/api/tms'
import { MapaSeguimiento } from '@/components/mapa/MapaSeguimiento'
import { EnlaceEntidad } from '@/components/tms/vista360/EnlaceEntidad'
import { usePanel360 } from '@/components/tms/vista360/usePanel360'
import { COLOR_MODULO, ESTADO, VAR } from '@/config/marca'

const fmtHora = (iso?: string | null) => {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleString('es-CO', { dateStyle: 'short', timeStyle: 'short' })
  } catch {
    return iso
  }
}

const colorSemaforo = (s: ViajeTorreTMS['semaforo']) =>
  s === 'CRITICO' ? ESTADO.peligro : s === 'ALERTA' ? ESTADO.alerta : ESTADO.exito

const colorNivel = (n: string) =>
  n === 'CRITICA' ? ESTADO.peligro : n === 'ALTA' ? ESTADO.alerta : COLOR_MODULO

/** Beep suave por Web Audio API cuando el usuario activó sonido y llega una nueva alerta crítica. */
function sonarAlertaCritica() {
  try {
    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
    if (!AudioCtx) return
    const ctx = new AudioCtx()
    const osc = ctx.createOscillator()
    const gain = ctx.createGain()
    osc.type = 'sine'
    osc.frequency.value = 880
    gain.gain.value = 0.08
    osc.connect(gain)
    gain.connect(ctx.destination)
    osc.start()
    osc.stop(ctx.currentTime + 0.18)
  } catch {
    // Respeta bloqueo de autoplay del navegador
  }
}

export default function TMSTorreControl() {
  const qc = useQueryClient()
  const { abrir: abrir360 } = usePanel360()

  const [modoSala, setModoSala] = useState(false)
  const [sonidoActivo, setSonidoActivo] = useState(false)
  const [filtroSemaforo, setFiltroSemaforo] = useState<'TODOS' | 'CRITICO' | 'ALERTA' | 'NORMAL'>('TODOS')
  const [viajeMapaId, setViajeMapaId] = useState<number | null>(null)
  const [novedadViaje, setNovedadViaje] = useState<ViajeTorreTMS | null>(null)
  const [tipoNovedad, setTipoNovedad] = useState('TRAFICO')
  const [descNovedad, setDescNovedad] = useState('')
  const [fotoBase64, setFotoBase64] = useState<string | null>(null)
  const prevCriticasRef = useRef<number | null>(null)

  const { data, isLoading, isFetching, refetch } = useQuery({
    queryKey: ['tms-torre-estado'],
    queryFn: () => tmsApi.torreEstado(),
    refetchInterval: modoSala ? 15_000 : 30_000,
    refetchOnWindowFocus: false,
  })

  const { data: tiposNovedad = [] } = useQuery({
    queryKey: ['tms-torre-tipos-novedad'],
    queryFn: () => tmsApi.tiposNovedadTorre(),
    staleTime: 300_000,
  })

  // Sonido opcional SOLO cuando está activado por el usuario y sube el contador de críticas
  useEffect(() => {
    const crit = data?.resumen?.alertas_criticas ?? 0
    if (sonidoActivo && prevCriticasRef.current !== null && crit > prevCriticasRef.current) {
      sonarAlertaCritica()
    }
    if (data) prevCriticasRef.current = crit
  }, [data?.resumen?.alertas_criticas, sonidoActivo])

  const toggleModoSala = () => {
    const next = !modoSala
    setModoSala(next)
    try {
      if (next && document.documentElement.requestFullscreen) {
        document.documentElement.requestFullscreen().catch(() => {})
      } else if (!next && document.fullscreenElement && document.exitFullscreen) {
        document.exitFullscreen().catch(() => {})
      }
    } catch {
      // Algunos navegadores/sandboxes deshabilitan fullscreen
    }
  }

  const mutAccionAlerta = useMutation({
    mutationFn: ({ id, accion }: { id: number; accion: 'reconocer' | 'cerrar' }) =>
      tmsApi.accionAlerta(id, { accion, texto: accion === 'cerrar' ? 'Cerrada desde Torre de Control' : undefined }),
    onSuccess: (_, v) => {
      toast.success(v.accion === 'reconocer' ? 'Alerta reconocida' : 'Alerta cerrada')
      qc.invalidateQueries({ queryKey: ['tms-torre-estado'] })
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || 'No se pudo actualizar la alerta'),
  })

  const mutNovedad = useMutation({
    mutationFn: () => {
      if (!novedadViaje) throw new Error('Sin viaje')
      return tmsApi.registrarNovedadTorre(novedadViaje.id, {
        tipo_codigo: tipoNovedad,
        descripcion: descNovedad.trim(),
        foto_base64: fotoBase64,
      })
    },
    onSuccess: () => {
      toast.success('Novedad registrada en línea de tiempo y bitácora')
      setNovedadViaje(null)
      setDescNovedad('')
      setFotoBase64(null)
      qc.invalidateQueries({ queryKey: ['tms-torre-estado'] })
      qc.invalidateQueries({ queryKey: ['tms-360'] })
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || 'No se pudo registrar la novedad'),
  })

  const viajes = data?.viajes ?? []
  const viajesFiltrados = useMemo(
    () => (filtroSemaforo === 'TODOS' ? viajes : viajes.filter((v) => v.semaforo === filtroSemaforo)),
    [viajes, filtroSemaforo]
  )

  const viajeActivoMapa = useMemo(() => {
    if (viajeMapaId) return viajes.find((v) => v.id === viajeMapaId) ?? null
    return viajes.find((v) => v.lat != null && v.lng != null) ?? viajes[0] ?? null
  }, [viajes, viajeMapaId])

  const onSeleccionarFoto = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    const reader = new FileReader()
    reader.onload = () => setFotoBase64(typeof reader.result === 'string' ? reader.result : null)
    reader.readAsDataURL(file)
  }

  const contenido = (
    <Box sx={{ p: modoSala ? 2 : 3, maxWidth: modoSala ? '100%' : 1680, mx: 'auto' }}>
      {/* Barra superior operable */}
      <Stack direction={{ xs: 'column', md: 'row' }} justifyContent="space-between" alignItems={{ md: 'center' }} spacing={1.5} mb={2}>
        <Box>
          <Stack direction="row" spacing={1} alignItems="center">
            <Typography variant="h5" fontWeight={800}>Torre de Control TMS</Typography>
            {modoSala && <Chip size="small" color="primary" label="SALA DE MONITOREO" />}
          </Stack>
          <Typography variant="caption" color="text.secondary">
            Viajes ordenados por riesgo · clic en cualquier viaje o camión abre su Vista 360 · actualizado {fmtHora(data?.actualizado_en)}
          </Typography>
        </Box>
        <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
          <Tooltip title={sonidoActivo ? 'Silenciar alertas críticas' : 'Activar sonido para nuevas alertas críticas'}>
            <Button
              size="small"
              variant={sonidoActivo ? 'contained' : 'outlined'}
              color={sonidoActivo ? 'warning' : 'inherit'}
              startIcon={sonidoActivo ? <VolumeUp fontSize="small" /> : <VolumeOff fontSize="small" />}
              onClick={() => setSonidoActivo((s) => !s)}
            >
              {sonidoActivo ? 'Sonido ON' : 'Sonido OFF'}
            </Button>
          </Tooltip>
          <Button
            size="small"
            variant={modoSala ? 'contained' : 'outlined'}
            startIcon={modoSala ? <FullscreenExit fontSize="small" /> : <Fullscreen fontSize="small" />}
            onClick={toggleModoSala}
            sx={modoSala ? { bgcolor: COLOR_MODULO } : undefined}
          >
            {modoSala ? 'Salir modo sala' : 'Modo sala de monitoreo'}
          </Button>
          <IconButton size="small" onClick={() => refetch()} disabled={isFetching} aria-label="Actualizar torre">
            <Refresh fontSize="small" />
          </IconButton>
        </Stack>
      </Stack>

      {/* Contadores de semáforo + carga sin atender por operador */}
      <Stack direction="row" spacing={1} mb={2} flexWrap="wrap" useFlexGap alignItems="center">
        <Chip
          label={`Todos (${data?.resumen?.total_en_curso ?? 0})`}
          variant={filtroSemaforo === 'TODOS' ? 'filled' : 'outlined'}
          onClick={() => setFiltroSemaforo('TODOS')}
        />
        <Chip
          label={`Críticos (${data?.resumen?.criticos ?? 0})`}
          onClick={() => setFiltroSemaforo('CRITICO')}
          sx={{
            fontWeight: 700,
            color: ESTADO.peligro,
            bgcolor: filtroSemaforo === 'CRITICO' ? alpha(ESTADO.peligro, 0.2) : alpha(ESTADO.peligro, 0.08),
          }}
        />
        <Chip
          label={`En alerta (${data?.resumen?.alerta ?? 0})`}
          onClick={() => setFiltroSemaforo('ALERTA')}
          sx={{
            fontWeight: 700,
            color: ESTADO.alerta,
            bgcolor: filtroSemaforo === 'ALERTA' ? alpha(ESTADO.alerta, 0.2) : alpha(ESTADO.alerta, 0.08),
          }}
        />
        <Chip
          label={`Normal (${data?.resumen?.normal ?? 0})`}
          onClick={() => setFiltroSemaforo('NORMAL')}
          sx={{
            fontWeight: 700,
            color: ESTADO.exito,
            bgcolor: filtroSemaforo === 'NORMAL' ? alpha(ESTADO.exito, 0.2) : alpha(ESTADO.exito, 0.08),
          }}
        />
        <Divider orientation="vertical" flexItem sx={{ mx: 0.5 }} />
        <Typography variant="caption" color="text.secondary" fontWeight={700}>Sin atender por operador:</Typography>
        {(data?.carga_operadores ?? []).length === 0 ? (
          <Chip size="small" label="Sin pendientes" color="success" variant="outlined" />
        ) : (
          (data?.carga_operadores ?? []).map((op) => (
            <Chip key={op.operador} size="small" variant="outlined" label={`${op.operador}: ${op.pendientes}`} />
          ))
        )}
      </Stack>

      {isLoading ? (
        <Box textAlign="center" py={8}><CircularProgress /></Box>
      ) : (
        <Grid container spacing={2}>
          {/* Columna izquierda: Mapa estable + Lista de viajes ordenada por riesgo */}
          <Grid size={{ xs: 12, lg: 8 }}>
            <Stack spacing={2}>
              <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2.5 }}>
                <Stack direction="row" justifyContent="space-between" alignItems="center" mb={1}>
                  <Typography variant="subtitle2" fontWeight={700}>
                    Mapa en vivo {viajeActivoMapa ? `· ${viajeActivoMapa.codigo} (${viajeActivoMapa.vehiculo_placa || '—'})` : ''}
                  </Typography>
                  {viajeActivoMapa && (
                    <Button size="small" onClick={() => abrir360('viaje', viajeActivoMapa.id)}>
                      Abrir Vista 360 del viaje
                    </Button>
                  )}
                </Stack>
                {viajeActivoMapa && viajeActivoMapa.lat != null && viajeActivoMapa.lng != null ? (
                  <Box onClick={() => abrir360('viaje', viajeActivoMapa.id)} sx={{ cursor: 'pointer' }}>
                    <MapaSeguimiento
                      actual={{
                        lat: viajeActivoMapa.lat,
                        lng: viajeActivoMapa.lng,
                        etiqueta: `${viajeActivoMapa.codigo} · ${viajeActivoMapa.vehiculo_placa || ''}`,
                      }}
                      claveAjuste={`torre-${viajeActivoMapa.id}`}
                      altura={modoSala ? 320 : 240}
                      mostrarLeyenda={false}
                    />
                  </Box>
                ) : (
                  <Alert severity="info">Sin posiciones GPS reportadas en los viajes activos.</Alert>
                )}
              </Paper>

              <Paper variant="outlined" sx={{ borderRadius: 2.5, overflow: 'hidden' }}>
                <Box sx={{ px: 2, py: 1.25, borderBottom: '1px solid', borderColor: 'divider' }}>
                  <Typography variant="subtitle2" fontWeight={700}>
                    Viajes en curso ordenados por riesgo ({viajesFiltrados.length})
                  </Typography>
                </Box>
                <TableContainer>
                  <Table size="small">
                    <TableHead>
                      <TableRow>
                        <TableCell>Semáforo</TableCell>
                        <TableCell>Viaje / Ruta</TableCell>
                        <TableCell>Vehículo / Conductor</TableCell>
                        <TableCell>Cumplimiento</TableCell>
                        <TableCell>ETA vs Comp.</TableCell>
                        <TableCell>Último GPS</TableCell>
                        <TableCell align="right">Acción</TableCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {viajesFiltrados.length === 0 ? (
                        <TableRow>
                          <TableCell colSpan={7} align="center" sx={{ py: 4 }}>
                            <Typography variant="body2" color="text.secondary">No hay viajes en curso con este filtro.</Typography>
                          </TableCell>
                        </TableRow>
                      ) : (
                        viajesFiltrados.map((v) => {
                          const col = colorSemaforo(v.semaforo)
                          return (
                            <TableRow
                              key={v.id}
                              hover
                              selected={viajeActivoMapa?.id === v.id}
                              sx={{ cursor: 'pointer' }}
                              onClick={() => {
                                setViajeMapaId(v.id)
                                abrir360('viaje', v.id)
                              }}
                            >
                              <TableCell>
                                <Chip
                                  size="small"
                                  label={`${v.semaforo} · ${v.riesgo_puntaje}`}
                                  sx={{ fontWeight: 700, fontSize: 11, color: col, bgcolor: alpha(col, 0.14) }}
                                />
                              </TableCell>
                              <TableCell>
                                <EnlaceEntidad tipo="viaje" id={v.id} etiqueta={v.codigo} />
                                <Typography variant="caption" color="text.secondary" display="block">
                                  {v.origen_ciudad || '—'} → {v.destino_ciudad || '—'}
                                </Typography>
                              </TableCell>
                              <TableCell>
                                <Typography variant="caption" display="block">
                                  {v.vehiculo_id ? <EnlaceEntidad tipo="vehiculo" id={v.vehiculo_id} etiqueta={v.vehiculo_placa || `#${v.vehiculo_id}`} negrita={false} /> : '—'}
                                </Typography>
                                <Typography variant="caption" color="text.secondary">
                                  {v.conductor_id ? <EnlaceEntidad tipo="conductor" id={v.conductor_id} etiqueta={v.conductor_nombre || `#${v.conductor_id}`} negrita={false} /> : '—'}
                                </Typography>
                              </TableCell>
                              <TableCell>
                                <Chip
                                  size="small"
                                  variant="outlined"
                                  color={v.cumplimiento_ruta === 'DESVIADO' ? 'error' : v.cumplimiento_ruta === 'EN_RUTA' ? 'success' : 'default'}
                                  label={v.cumplimiento_ruta.replace('_', ' ')}
                                />
                              </TableCell>
                              <TableCell>
                                <Typography variant="caption" fontWeight={700} color={v.retraso_min > 0 ? 'error' : 'text.primary'}>
                                  {v.retraso_min > 0 ? `+${Math.round(v.retraso_min)} min` : 'A tiempo'}
                                </Typography>
                              </TableCell>
                              <TableCell>
                                <Typography variant="caption" color={v.minutos_sin_gps != null && v.minutos_sin_gps >= 30 ? 'error' : 'text.secondary'}>
                                  {v.minutos_sin_gps != null ? `Hace ${Math.round(v.minutos_sin_gps)} min` : 'Sin GPS'}
                                </Typography>
                              </TableCell>
                              <TableCell align="right" onClick={(e) => e.stopPropagation()}>
                                <Button
                                  size="small"
                                  variant="outlined"
                                  startIcon={<AddAlert fontSize="small" />}
                                  onClick={() => setNovedadViaje(v)}
                                >
                                  Novedad
                                </Button>
                              </TableCell>
                            </TableRow>
                          )
                        })
                      )}
                    </TableBody>
                  </Table>
                </TableContainer>
              </Paper>
            </Stack>
          </Grid>

          {/* Columna derecha: Alertas en vivo operables + Bitácora de gestión */}
          <Grid size={{ xs: 12, lg: 4 }}>
            <Stack spacing={2}>
              <Paper variant="outlined" sx={{ p: 2, borderRadius: 2.5 }}>
                <Stack direction="row" justifyContent="space-between" alignItems="center" mb={1.5}>
                  <Stack direction="row" spacing={0.75} alignItems="center">
                    <NotificationsActive fontSize="small" color="warning" />
                    <Typography variant="subtitle2" fontWeight={700}>
                      Alertas en vivo ({data?.alertas?.length ?? 0})
                    </Typography>
                  </Stack>
                </Stack>
                <Stack spacing={1} sx={{ maxHeight: 360, overflowY: 'auto' }}>
                  {(data?.alertas ?? []).length === 0 ? (
                    <Stack direction="row" spacing={1} alignItems="center" py={2}>
                      <CheckCircle color="success" fontSize="small" />
                      <Typography variant="body2" color="text.secondary">Sin alertas abiertas en este momento.</Typography>
                    </Stack>
                  ) : (
                    (data?.alertas ?? []).map((a) => (
                      <Paper key={a.id} variant="outlined" sx={{ p: 1.25, borderRadius: 2 }}>
                        <Stack direction="row" justifyContent="space-between" alignItems="center" mb={0.5}>
                          <Stack direction="row" spacing={0.75} alignItems="center">
                            <Chip
                              size="small"
                              label={a.nivel}
                              sx={{ fontWeight: 700, fontSize: 10, color: colorNivel(a.nivel), bgcolor: alpha(colorNivel(a.nivel), 0.14) }}
                            />
                            <EnlaceEntidad tipo="alerta" id={a.id} etiqueta={`#${a.id} · ${a.tipo}`} />
                          </Stack>
                          {a.sla_vencido && <WarningAmber fontSize="small" color="error" />}
                        </Stack>
                        <Typography variant="caption" color="text.secondary" display="block" mb={0.75}>
                          {a.mensaje}
                        </Typography>
                        <Stack direction="row" justifyContent="space-between" alignItems="center">
                          <Typography variant="caption" color="text.secondary">
                            {a.viaje_id ? <EnlaceEntidad tipo="viaje" id={a.viaje_id} etiqueta={a.viaje_codigo || `Viaje #${a.viaje_id}`} negrita={false} /> : a.responsable_nombre}
                          </Typography>
                          <Stack direction="row" spacing={0.5}>
                            {a.estado === 'NUEVA' && (
                              <Button
                                size="small"
                                variant="outlined"
                                startIcon={<PlayArrow fontSize="small" />}
                                disabled={mutAccionAlerta.isPending}
                                onClick={() => mutAccionAlerta.mutate({ id: a.id, accion: 'reconocer' })}
                              >
                                Reconocer
                              </Button>
                            )}
                            <Button
                              size="small"
                              variant="contained"
                              color="success"
                              startIcon={<DoneAll fontSize="small" />}
                              disabled={mutAccionAlerta.isPending}
                              onClick={() => mutAccionAlerta.mutate({ id: a.id, accion: 'cerrar' })}
                            >
                              Cerrar
                            </Button>
                          </Stack>
                        </Stack>
                      </Paper>
                    ))
                  )}
                </Stack>
              </Paper>

              <Paper variant="outlined" sx={{ p: 2, borderRadius: 2.5 }}>
                <Typography variant="subtitle2" fontWeight={700} mb={1}>
                  Bitácora de gestión reciente
                </Typography>
                <Stack spacing={1} sx={{ maxHeight: 280, overflowY: 'auto' }}>
                  {(data?.bitacora ?? []).length === 0 ? (
                    <Typography variant="body2" color="text.secondary">Sin registros de gestión aún.</Typography>
                  ) : (
                    (data?.bitacora ?? []).map((b) => (
                      <Paper key={b.id} variant="outlined" sx={{ p: 1, borderRadius: 1.5 }}>
                        <Stack direction="row" justifyContent="space-between" alignItems="center">
                          <Typography variant="caption" fontWeight={700}>
                            {b.evento} · {b.usuario_nombre}
                          </Typography>
                          <Typography variant="caption" color="text.secondary">{fmtHora(b.creado_en)}</Typography>
                        </Stack>
                        {b.viaje_id && <EnlaceEntidad tipo="viaje" id={b.viaje_id} etiqueta={b.viaje_codigo || `Viaje #${b.viaje_id}`} negrita={false} />}
                        {b.detalle && <Typography variant="caption" color="text.secondary" display="block">{b.detalle}</Typography>}
                      </Paper>
                    ))
                  )}
                </Stack>
              </Paper>
            </Stack>
          </Grid>
        </Grid>
      )}

      {/* Diálogo Novedad Rápida con catálogo configurable y foto */}
      <Dialog open={Boolean(novedadViaje)} onClose={() => setNovedadViaje(null)} maxWidth="xs" fullWidth>
        <DialogTitle>Novedad rápida · {novedadViaje?.codigo}</DialogTitle>
        <DialogContent>
          <Stack spacing={1.5} sx={{ pt: 1 }}>
            <TextField
              select
              size="small"
              label="Tipo de novedad"
              fullWidth
              value={tipoNovedad}
              onChange={(e) => setTipoNovedad(e.target.value)}
            >
              {(tiposNovedad.length > 0
                ? tiposNovedad
                : [{ id: 1, codigo: 'TRAFICO', nombre: 'Congestión vial / tráfico', severidad: 'MEDIA', activo: true }]
              ).map((t) => (
                <MenuItem key={t.codigo} value={t.codigo}>{t.nombre}</MenuItem>
              ))}
            </TextField>
            <TextField
              size="small"
              label="Descripción"
              multiline
              minRows={3}
              fullWidth
              value={descNovedad}
              onChange={(e) => setDescNovedad(e.target.value)}
              placeholder="Ej: Retén policial en km 42, demora estimada 35 min..."
            />
            <Button component="label" size="small" variant="outlined" startIcon={<CameraAlt fontSize="small" />}>
              {fotoBase64 ? 'Foto adjuntada (cambiar)' : 'Adjuntar foto (opcional)'}
              <input type="file" hidden accept="image/*" onChange={onSeleccionarFoto} />
            </Button>
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setNovedadViaje(null)}>Cancelar</Button>
          <Button
            variant="contained"
            disabled={descNovedad.trim().length < 3 || mutNovedad.isPending}
            onClick={() => mutNovedad.mutate()}
            sx={{ bgcolor: COLOR_MODULO }}
          >
            Registrar novedad
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  )

  return modoSala ? (
    <Box sx={{ minHeight: '100vh', bgcolor: VAR.fondo, color: VAR.textoPrincipal }}>{contenido}</Box>
  ) : (
    <Layout>{contenido}</Layout>
  )
}
