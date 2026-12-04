/**
 * Editor interactivo de trazado de carretera y geocerca en corredor (TMS · Fase 3).
 *
 * Permite:
 *  - Buscar origen, destino y puntos de paso con el catálogo DIVIPOLA o clic en el mapa.
 *  - Arrastrar marcadores de puntos de paso para ajustar el trazado.
 *  - Calcular rutas reales para camión vía Valhalla (eligiendo entre alternativas)
 *    o trazar manualmente si Valhalla no está encendido.
 *  - Ajustar el ancho del corredor (30–2000 m), editar tramos individuales por
 *    viewport (`bbox`), y marcar zonas (origen, destino, paradas autorizadas,
 *    zonas prohibidas, peajes).
 *  - Versionar (`BORRADOR` -> `APROBADA` -> `ARCHIVADA`), duplicar versiones
 *    aprobadas sin afectar viajes en curso, y exportar a GeoJSON o KML.
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Accordion, AccordionDetails, AccordionSummary, Alert, Autocomplete, Box, Button,
  Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Divider,
  FormControlLabel, IconButton, MenuItem, Paper, Slider, Stack, Switch, Tab, Tabs,
  TextField, Tooltip, Typography, alpha,
} from '@mui/material'
import {
  AddLocationAlt, CheckCircle, Close, ContentCopy, DeleteOutline, Download,
  ExpandMore, Layers, LocalShipping, Map as MapIcon, MyLocation, Route, Save, Tune,
} from '@mui/icons-material'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import {
  AlternativaTrazadoTMS, MunicipioDivipola, PerfilCamionTMS, TramoCorredorTMS,
  TrazadoDetalleTMS, ZonaRutaInputTMS, tmsApi,
} from '@/api/tms'
import { ATRIBUCION_OSM, TESELAS_OSM, cargarLeaflet } from '@/components/mapa/leaflet'
import { ACENTO, COLOR_MODULO, ESTADO, VAR } from '@/config/marca'
import { useAuthStore } from '@/store/authStore'

const TMS_COLOR = COLOR_MODULO
const CENTRO_COLOMBIA: [number, number] = [4.711, -74.0721]

export interface RutaParaGeocerca {
  id: number
  nombre: string
  codigo?: string | null
  origen: string
  destino: string
  origenLat?: number | null
  origenLng?: number | null
  destinoLat?: number | null
  destinoLng?: number | null
  trazadoActivoId?: number | null
}

interface WaypointUI {
  lat: number
  lng: number
  etiqueta: string
  tipo: 'break' | 'via'
}

const TIPOS_ZONA_OPCIONES: { value: ZonaRutaInputTMS['tipo']; label: string }[] = [
  { value: 'ORIGEN', label: 'Zona de origen' },
  { value: 'DESTINO', label: 'Zona de destino' },
  { value: 'PARADA_AUTORIZADA', label: 'Parada autorizada' },
  { value: 'ZONA_PROHIBIDA', label: 'Zona prohibida' },
  { value: 'PEAJE', label: 'Peaje / control' },
]

const TIPOS_TRAMO = ['CARRETERA', 'URBANO', 'PEAJE', 'CRITICO', 'PARADA_AUTORIZADA']

function fmtMinutos(seg: number): string {
  const min = Math.max(1, Math.round(seg / 60))
  const h = Math.floor(min / 60)
  const m = min % 60
  return h > 0 ? `${h}h ${m}m` : `${m} min`
}

function colorEstado(estado: string): string {
  if (estado === 'APROBADA') return ESTADO.exito
  if (estado === 'BORRADOR') return ESTADO.alerta
  return ESTADO.informacion
}

function colorZona(tipo: string): string {
  if (tipo === 'ZONA_PROHIBIDA') return ESTADO.peligro
  if (tipo === 'PARADA_AUTORIZADA') return ESTADO.exito
  if (tipo === 'PEAJE') return ESTADO.alerta
  return ACENTO.base
}

export function EditorGeocercaRutaDialog({
  open,
  ruta,
  onClose,
}: {
  open: boolean
  ruta: RutaParaGeocerca | null
  onClose: () => void
}) {
  const qc = useQueryClient()
  const user = useAuthStore(s => s.user)
  const puedeAprobar = useMemo(() => {
    if (!user) return false
    const rol = String((user as any).rol ?? '').toUpperCase()
    if (rol === 'ADMINISTRADOR' || rol === 'ADMIN') return true
    const permisos = (user as any).permisos as Record<string, boolean> | undefined
    return Boolean(permisos?.tms_aprobar_geocerca)
  }, [user])

  // ── Consultas base ──
  const { data: estadoMotor } = useQuery({
    queryKey: ['tms-valhalla-estado'],
    queryFn: () => tmsApi.valhallaEstado(),
    enabled: open,
    staleTime: 60_000,
  })

  const { data: versiones = [], refetch: refetchVersiones } = useQuery({
    queryKey: ['tms-ruta-trazados', ruta?.id],
    queryFn: () => tmsApi.trazadosRuta(ruta!.id),
    enabled: open && !!ruta,
  })

  const [trazadoSelId, setTrazadoSelId] = useState<number | null>(null)

  useEffect(() => {
    if (!open || !ruta) {
      setTrazadoSelId(null)
      return
    }
    if (versiones.length > 0 && trazadoSelId === null) {
      const activo = versiones.find(v => v.id === ruta.trazadoActivoId) ?? versiones[0]
      setTrazadoSelId(activo.id)
    }
  }, [open, ruta, versiones, trazadoSelId])

  const { data: detalle, isFetching: cargandoDetalle } = useQuery({
    queryKey: ['tms-trazado-detalle', trazadoSelId],
    queryFn: () => tmsApi.trazadoDetalle(trazadoSelId!),
    enabled: open && trazadoSelId !== null,
  })

  // ── Estado del editor ──
  const [panelTab, setPanelTab] = useState(0) // 0: Trazado, 1: Corredor y tramos, 2: Zonas
  const [waypoints, setWaypoints] = useState<WaypointUI[]>([])
  const [alternativas, setAlternativas] = useState<AlternativaTrazadoTMS[]>([])
  const [altIdx, setAltIdx] = useState(0)
  const [anchoDefecto, setAnchoDefecto] = useState<number>(150)
  const [notas, setNotas] = useState('')
  const [zonas, setZonas] = useState<ZonaRutaInputTMS[]>([])
  const [perfil, setPerfil] = useState<PerfilCamionTMS>({
    altura_m: 4.1, ancho_m: 2.6, largo_m: 16.5, peso_t: 35, peso_eje_t: 11,
    hazmat: false, evitar_peajes: false, evitar_autopistas: false,
  })
  const [modoClicMapa, setModoClicMapa] = useState<'ninguno' | 'punto' | 'zona'>('ninguno')
  const [nuevaZonaTipo, setNuevaZonaTipo] = useState<ZonaRutaInputTMS['tipo']>('PARADA_AUTORIZADA')
  const [nuevaZonaRadio, setNuevaZonaRadio] = useState<number>(250)
  const [nuevaZonaNombre, setNuevaZonaNombre] = useState('')
  const [mostrarTramos, setMostrarTramos] = useState(false)
  const [tramosViewport, setTramosViewport] = useState<TramoCorredorTMS[]>([])
  const [tramoSel, setTramoSel] = useState<TramoCorredorTMS | null>(null)
  const [busqDivipola, setBusqDivipola] = useState('')

  const { data: opcionesDivipola = [] } = useQuery({
    queryKey: ['tms-divipola', busqDivipola],
    queryFn: () => tmsApi.divipola(busqDivipola, 25),
    enabled: open,
    staleTime: 300_000,
  })

  // Sincronizar editor al cambiar el detalle cargado
  useEffect(() => {
    if (!open || !ruta) return
    if (detalle) {
      setAnchoDefecto(detalle.corredor?.ancho_defecto_m ?? 150)
      setNotas(detalle.notas ?? '')
      setZonas((detalle.corredor?.zonas ?? []).map(z => ({
        id: z.id,
        nombre: z.nombre,
        tipo: z.tipo,
        radio_m: z.radio_m,
        permanencia_max_min: z.permanencia_max_min,
        geojson: z.geojson,
      })))
      if (detalle.waypoints?.length >= 2) {
        setWaypoints(detalle.waypoints.map((w, i) => ({
          lat: Number(w.lat),
          lng: Number(w.lng),
          etiqueta: w.etiqueta || (i === 0 ? ruta.origen : i === detalle.waypoints.length - 1 ? ruta.destino : `Paso ${i}`),
          tipo: w.tipo === 'via' ? 'via' : 'break',
        })))
      }
      setAlternativas([])
      setTramoSel(null)
    } else if (versiones.length === 0) {
      // Ruta nueva sin trazados previos: inicializar con coordenadas si las tiene
      const init: WaypointUI[] = []
      if (ruta.origenLat != null && ruta.origenLng != null) {
        init.push({ lat: ruta.origenLat, lng: ruta.origenLng, etiqueta: ruta.origen, tipo: 'break' })
      }
      if (ruta.destinoLat != null && ruta.destinoLng != null) {
        init.push({ lat: ruta.destinoLat, lng: ruta.destinoLng, etiqueta: ruta.destino, tipo: 'break' })
      }
      setWaypoints(init)
      setAnchoDefecto(150)
      setZonas([])
      setNotas('')
    }
  }, [open, ruta, detalle, versiones.length])

  const esSoloLectura = detalle ? detalle.estado !== 'BORRADOR' : false

  // ── Mutaciones ──
  const mutGenerar = useMutation({
    mutationFn: () => tmsApi.generarTrazado(ruta!.id, {
      puntos: waypoints.map(w => ({ lat: w.lat, lng: w.lng, tipo: w.tipo, etiqueta: w.etiqueta })),
      perfil,
      alternativas: 2,
    }),
    onSuccess: (res) => {
      setAlternativas(res.alternativas)
      setAltIdx(0)
      toast.success(`${res.alternativas.length} trazado(s) calculados para camión`)
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || 'No se pudo calcular el trazado'),
  })

  const mutGuardarNuevo = useMutation({
    mutationFn: async () => {
      const alt = alternativas[altIdx]
      const geojsonLinea = alt
        ? alt.geojson_linea
        : {
            type: 'LineString' as const,
            coordinates: waypoints.map(w => [w.lng, w.lat] as [number, number]),
          }
      return tmsApi.guardarTrazado(ruta!.id, {
        geojson_linea: geojsonLinea,
        distancia_m: alt?.distancia_m,
        duracion_s: alt?.duracion_s,
        perfil_vehiculo: perfil as Record<string, unknown>,
        waypoints: waypoints.map(w => ({ ...w })),
        ancho_defecto_m: anchoDefecto,
        fuente: alt ? 'VALHALLA' : 'MANUAL',
        notas: notas || undefined,
        zonas,
      })
    },
    onSuccess: (creado) => {
      toast.success(`Borrador v${creado.version} guardado con corredor`)
      setAlternativas([])
      setTrazadoSelId(creado.id)
      refetchVersiones()
      qc.invalidateQueries({ queryKey: ['tms-trazado-detalle', creado.id] })
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || 'Error al guardar el borrador'),
  })

  const mutActualizarCorredor = useMutation({
    mutationFn: (extra?: { tramos?: { secuencia: number; ancho_m?: number; velocidad_max_kmh?: number | null; tipo_zona?: string }[] }) =>
      tmsApi.actualizarCorredor(detalle!.id, {
        ancho_defecto_m: anchoDefecto,
        zonas,
        notas,
        ...(extra?.tramos ? { tramos: extra.tramos } : {}),
      }),
    onSuccess: (act) => {
      toast.success('Corredor actualizado')
      qc.setQueryData(['tms-trazado-detalle', act.id], act)
      refetchVersiones()
      if (mostrarTramos) cargarTramosActuales()
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || 'Error al actualizar corredor'),
  })

  const mutAprobar = useMutation({
    mutationFn: () => tmsApi.aprobarTrazado(detalle!.id),
    onSuccess: (aprob) => {
      toast.success(`Geocerca v${aprob.version} aprobada y activada para la ruta`)
      qc.setQueryData(['tms-trazado-detalle', aprob.id], aprob)
      refetchVersiones()
      qc.invalidateQueries({ queryKey: ['tms-rutas'] })
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || 'No se pudo aprobar la geocerca'),
  })

  const mutDuplicar = useMutation({
    mutationFn: () => tmsApi.duplicarTrazado(detalle!.id),
    onSuccess: (dup) => {
      toast.success(`Versión v${dup.version} creada en borrador para edición`)
      setTrazadoSelId(dup.id)
      refetchVersiones()
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || 'No se pudo duplicar'),
  })

  const descargarExportacion = async (formato: 'geojson' | 'kml') => {
    if (!detalle) return
    try {
      const blob = await tmsApi.exportarTrazado(detalle.id, formato)
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `ruta_${ruta?.codigo || ruta?.id}_v${detalle.version}.${formato}`
      a.click()
      URL.revokeObjectURL(url)
    } catch {
      toast.error(`No se pudo exportar en formato ${formato.toUpperCase()}`)
    }
  }

  // ── Mapa Leaflet ──
  const mapDivRef = useRef<HTMLDivElement>(null)
  const mapRef = useRef<any>(null)
  const capasRef = useRef<any>(null)
  const modoClicRef = useRef(modoClicMapa)
  modoClicRef.current = modoClicMapa
  const nuevaZonaRef = useRef({ tipo: nuevaZonaTipo, radio: nuevaZonaRadio, nombre: nuevaZonaNombre })
  nuevaZonaRef.current = { tipo: nuevaZonaTipo, radio: nuevaZonaRadio, nombre: nuevaZonaNombre }

  const cargarTramosActuales = useCallback(async () => {
    if (!detalle || !mapRef.current) return
    const b = mapRef.current.getBounds()
    const bbox = `${b.getWest().toFixed(5)},${b.getSouth().toFixed(5)},${b.getEast().toFixed(5)},${b.getNorth().toFixed(5)}`
    try {
      const lista = await tmsApi.tramosTrazado(detalle.id, { bbox, limit: 150 })
      setTramosViewport(lista)
    } catch {
      // Silencioso en pan rápido
    }
  }, [detalle])

  // Inicializar mapa cuando abre el diálogo
  useEffect(() => {
    if (!open) return
    let cancelado = false
    cargarLeaflet().then((L) => {
      if (cancelado || !mapDivRef.current) return
      if (!mapRef.current) {
        const m = L.map(mapDivRef.current, { zoomControl: true }).setView(CENTRO_COLOMBIA, 6)
        L.tileLayer(TESELAS_OSM, { attribution: ATRIBUCION_OSM, maxZoom: 18 }).addTo(m)
        m.on('click', (ev: any) => {
          const { lat, lng } = ev.latlng
          if (modoClicRef.current === 'punto') {
            setWaypoints(prev => [
              ...prev,
              {
                lat: Number(lat.toFixed(6)),
                lng: Number(lng.toFixed(6)),
                etiqueta: `Punto ${prev.length + 1} (${lat.toFixed(3)}, ${lng.toFixed(3)})`,
                tipo: 'break',
              },
            ])
          } else if (modoClicRef.current === 'zona') {
            const nz = nuevaZonaRef.current
            const nombre = nz.nombre.trim() || `${nz.tipo.replace(/_/g, ' ')} (${lat.toFixed(3)}, ${lng.toFixed(3)})`
            setZonas(prev => [
              ...prev,
              { nombre, tipo: nz.tipo, lat: Number(lat.toFixed(6)), lng: Number(lng.toFixed(6)), radio_m: nz.radio },
            ])
            setModoClicMapa('ninguno')
            toast.success(`Zona «${nombre}» agregada (recuerda guardar cambios)`)
          }
        })
        mapRef.current = m
        setTimeout(() => m.invalidateSize(), 180)
      }
    })
    return () => {
      cancelado = true
    }
  }, [open])

  // Limpiar instancia del mapa al cerrar diálogo
  useEffect(() => {
    if (!open && mapRef.current) {
      mapRef.current.remove()
      mapRef.current = null
      capasRef.current = null
    }
  }, [open])

  // Escuchar `moveend` cuando está activa la capa de tramos
  useEffect(() => {
    const m = mapRef.current
    if (!m || !mostrarTramos || !detalle) {
      setTramosViewport([])
      return
    }
    cargarTramosActuales()
    m.on('moveend', cargarTramosActuales)
    return () => { m.off('moveend', cargarTramosActuales) }
  }, [mostrarTramos, detalle, cargarTramosActuales])

  // Renderizar capas vectoriales (corredor, trazado, alternativas, tramos, zonas, marcadores)
  useEffect(() => {
    if (!open || !mapRef.current) return
    let cancelado = false
    cargarLeaflet().then((L) => {
      if (cancelado || !mapRef.current) return
      const m = mapRef.current
      if (capasRef.current) capasRef.current.remove()
      const grupo = L.layerGroup()
      const boundsCoords: [number, number][] = []

      // 1. Corredor unificado guardado
      if (detalle?.corredor?.geojson_corredor && alternativas.length === 0) {
        const poly = L.geoJSON(detalle.corredor.geojson_corredor, {
          style: {
            color: TMS_COLOR,
            weight: 1.5,
            fillColor: TMS_COLOR,
            fillOpacity: 0.16,
          },
        })
        grupo.addLayer(poly)
      }

      // 2. Tramos individuales por viewport (si está activado)
      if (mostrarTramos && tramosViewport.length > 0) {
        tramosViewport.forEach((tr) => {
          const seleccionado = tramoSel?.secuencia === tr.secuencia
          const layer = L.geoJSON(tr.geojson_poligono, {
            style: {
              color: seleccionado ? ESTADO.alerta : ACENTO.base,
              weight: seleccionado ? 3 : 1,
              fillColor: seleccionado ? ESTADO.alerta : ACENTO.base,
              fillOpacity: seleccionado ? 0.34 : 0.12,
            },
          })
          layer.on('click', () => setTramoSel(tr))
          layer.bindTooltip(`Tramo #${tr.secuencia} · km ${tr.km_inicio}–${tr.km_fin} · ${tr.ancho_m} m`)
          grupo.addLayer(layer)
        })
      }

      // 3. Línea oficial guardada o alternativas de Valhalla
      if (alternativas.length > 0) {
        alternativas.forEach((alt, i) => {
          const activa = i === altIdx
          const coords = alt.geojson_linea.coordinates.map(([lng, lat]) => [lat, lng] as [number, number])
          coords.forEach(c => boundsCoords.push(c))
          const line = L.polyline(coords, {
            color: activa ? TMS_COLOR : ACENTO.claro,
            weight: activa ? 5 : 3,
            opacity: activa ? 0.95 : 0.55,
            dashArray: activa ? undefined : '6 6',
          })
          line.on('click', () => setAltIdx(i))
          line.bindTooltip(`Alternativa ${i + 1}: ${alt.resumen}`)
          grupo.addLayer(line)
        })
      } else if (detalle?.geojson_linea?.coordinates?.length) {
        const coords = detalle.geojson_linea.coordinates.map(([lng, lat]) => [lat, lng] as [number, number])
        coords.forEach(c => boundsCoords.push(c))
        grupo.addLayer(L.polyline(coords, { color: TMS_COLOR, weight: 4, opacity: 0.92 }))
      } else if (waypoints.length >= 2) {
        const coords = waypoints.map(w => [w.lat, w.lng] as [number, number])
        coords.forEach(c => boundsCoords.push(c))
        grupo.addLayer(L.polyline(coords, { color: TMS_COLOR, weight: 2.5, dashArray: '6 6', opacity: 0.7 }))
      }

      // 4. Zonas especiales
      zonas.forEach((z) => {
        const col = colorZona(z.tipo)
        if (z.geojson) {
          grupo.addLayer(
            L.geoJSON(z.geojson, {
              style: { color: col, weight: 2, fillColor: col, fillOpacity: 0.25 },
            }).bindPopup(`<b>${z.nombre}</b><br/>${z.tipo.replace(/_/g, ' ')}`),
          )
        } else if (z.lat != null && z.lng != null) {
          grupo.addLayer(
            L.circle([z.lat, z.lng], {
              radius: z.radio_m ?? 200,
              color: col,
              weight: 2,
              fillColor: col,
              fillOpacity: 0.25,
            }).bindPopup(`<b>${z.nombre}</b><br/>${z.tipo.replace(/_/g, ' ')} (${z.radio_m ?? 200} m)`),
          )
        }
      })

      // 5. Marcadores de puntos de paso (arrastrables si es borrador/nuevo)
      waypoints.forEach((wp, idx) => {
        boundsCoords.push([wp.lat, wp.lng])
        const marker = L.marker([wp.lat, wp.lng], { draggable: !esSoloLectura })
        marker.bindTooltip(`${idx + 1}. ${wp.etiqueta}`)
        if (!esSoloLectura) {
          marker.on('dragend', (ev: any) => {
            const p = ev.target.getLatLng()
            setWaypoints(prev => prev.map((item, i) =>
              i === idx ? { ...item, lat: Number(p.lat.toFixed(6)), lng: Number(p.lng.toFixed(6)) } : item,
            ))
          })
        }
        grupo.addLayer(marker)
      })

      grupo.addTo(m)
      capasRef.current = grupo

      if (boundsCoords.length >= 2 && !mostrarTramos) {
        try {
          m.fitBounds(boundsCoords, { padding: [36, 36] })
        } catch { /* ignorar */ }
      }
    })
    return () => { cancelado = true }
  }, [open, detalle, alternativas, altIdx, waypoints, zonas, mostrarTramos, tramosViewport, tramoSel, esSoloLectura])

  if (!ruta) return null

  const agregarMunicipio = (mun: MunicipioDivipola | null) => {
    if (!mun) return
    setWaypoints(prev => [...prev, { lat: mun.lat, lng: mun.lng, etiqueta: mun.etiqueta, tipo: 'break' }])
  }

  return (
    <Dialog open={open} onClose={onClose} maxWidth="xl" fullWidth>
      <DialogTitle sx={{ pb: 1 }}>
        <Stack direction="row" alignItems="center" justifyContent="space-between" spacing={2}>
          <Stack direction="row" alignItems="center" spacing={1.5}>
            <MapIcon sx={{ color: TMS_COLOR }} />
            <Box>
              <Typography variant="h6" fontWeight={800}>
                Trazado y geocerca en corredor — {ruta.nombre}
              </Typography>
              <Typography variant="caption" color="text.secondary">
                {ruta.origen} → {ruta.destino} {ruta.codigo ? `· ${ruta.codigo}` : ''}
              </Typography>
            </Box>
          </Stack>
          <Stack direction="row" alignItems="center" spacing={1}>
            {detalle && (
              <Chip
                size="small"
                label={`v${detalle.version} · ${detalle.estado}`}
                sx={{
                  fontWeight: 700,
                  color: colorEstado(detalle.estado),
                  bgcolor: alpha(colorEstado(detalle.estado), 0.14),
                }}
              />
            )}
            <IconButton size="small" onClick={onClose} aria-label="Cerrar editor de geocerca">
              <Close fontSize="small" />
            </IconButton>
          </Stack>
        </Stack>
      </DialogTitle>

      <DialogContent dividers sx={{ p: 0 }}>
        {estadoMotor && !estadoMotor.postgis_disponible && (
          <Alert severity="warning" sx={{ borderRadius: 0 }}>
            PostGIS no está activado aún en el servidor PostgreSQL. Consulte <b>deploy/POSTGIS.md</b> para habilitar el almacenamiento de geocercas.
          </Alert>
        )}
        {estadoMotor && estadoMotor.postgis_disponible && !estadoMotor.disponible && (
          <Alert severity="info" sx={{ borderRadius: 0 }}>
            Valhalla no está disponible en este momento: puede trazar puntos manualmente en el mapa y generar el corredor en PostGIS.
          </Alert>
        )}

        <Box sx={{ display: 'flex', flexDirection: { xs: 'column', md: 'row' }, minHeight: 580 }}>
          {/* Panel lateral de configuración */}
          <Box
            sx={{
              width: { xs: '100%', md: 410 },
              flexShrink: 0,
              borderRight: { md: `1px solid ${VAR.borde}` },
              display: 'flex',
              flexDirection: 'column',
              maxHeight: { md: 640 },
              overflowY: 'auto',
              p: 2,
              gap: 2,
            }}
          >
            {/* Selector de versión */}
            {versiones.length > 0 && (
              <Stack direction="row" spacing={1} alignItems="center">
                <TextField
                  select
                  size="small"
                  label="Versión"
                  fullWidth
                  value={trazadoSelId ?? ''}
                  onChange={e => setTrazadoSelId(Number(e.target.value))}
                >
                  {versiones.map(v => (
                    <MenuItem key={v.id} value={v.id}>
                      v{v.version} — {v.estado} ({(v.distancia_m / 1000).toFixed(1)} km · {v.ancho_defecto_m} m)
                    </MenuItem>
                  ))}
                </TextField>
                {detalle && (
                  <Tooltip title="Duplicar a nuevo borrador editable">
                    <IconButton onClick={() => mutDuplicar.mutate()} disabled={mutDuplicar.isPending}>
                      <ContentCopy fontSize="small" />
                    </IconButton>
                  </Tooltip>
                )}
              </Stack>
            )}

            {esSoloLectura && (
              <Alert severity="info" sx={{ py: 0.5 }}>
                Esta versión está <b>{detalle?.estado}</b> y es inmutable. Duplíquela para crear un borrador editable sin afectar viajes en curso.
              </Alert>
            )}

            <Tabs
              value={panelTab}
              onChange={(_, v) => setPanelTab(v)}
              variant="fullWidth"
              sx={{ minHeight: 36, '& .MuiTab-root': { minHeight: 36, textTransform: 'none', fontWeight: 600, fontSize: 12.5 } }}
            >
              <Tab icon={<Route fontSize="small" />} iconPosition="start" label="Trazado" />
              <Tab icon={<Tune fontSize="small" />} iconPosition="start" label="Corredor" />
              <Tab icon={<Layers fontSize="small" />} iconPosition="start" label={`Zonas (${zonas.length})`} />
            </Tabs>

            {/* TAB 0: TRAZADO */}
            {panelTab === 0 && (
              <Stack spacing={1.5}>
                <Autocomplete
                  size="small"
                  options={opcionesDivipola}
                  getOptionLabel={o => `${o.etiqueta} (${o.codigo})`}
                  onInputChange={(_, val) => setBusqDivipola(val)}
                  onChange={(_, val) => agregarMunicipio(val)}
                  disabled={esSoloLectura}
                  renderInput={(params) => (
                    <TextField {...params} label="Agregar ciudad (DIVIPOLA)" placeholder="Ej. Bogotá, Honda, Medellín..." />
                  )}
                />

                <Stack direction="row" spacing={1}>
                  <Button
                    size="small"
                    variant={modoClicMapa === 'punto' ? 'contained' : 'outlined'}
                    startIcon={<AddLocationAlt />}
                    disabled={esSoloLectura}
                    onClick={() => setModoClicMapa(m => (m === 'punto' ? 'ninguno' : 'punto'))}
                    fullWidth
                  >
                    {modoClicMapa === 'punto' ? 'Haciendo clic en mapa...' : 'Marcar en mapa'}
                  </Button>
                  {waypoints.length > 0 && !esSoloLectura && (
                    <Button size="small" color="inherit" onClick={() => { setWaypoints([]); setAlternativas([]) }}>
                      Limpiar
                    </Button>
                  )}
                </Stack>

                <Paper variant="outlined" sx={{ p: 1, maxHeight: 160, overflowY: 'auto' }}>
                  {waypoints.length === 0 ? (
                    <Typography variant="caption" color="text.secondary">
                      Agrega al menos origen y destino (por DIVIPOLA o clic en el mapa).
                    </Typography>
                  ) : (
                    <Stack spacing={0.5}>
                      {waypoints.map((w, idx) => (
                        <Stack key={`${w.lat}-${w.lng}-${idx}`} direction="row" alignItems="center" spacing={0.75}>
                          <Chip label={idx + 1} size="small" sx={{ width: 24, height: 22, fontSize: 11, fontWeight: 700 }} />
                          <Typography variant="caption" sx={{ flex: 1 }} noWrap>{w.etiqueta}</Typography>
                          {!esSoloLectura && (
                            <IconButton size="small" onClick={() => setWaypoints(prev => prev.filter((_, i) => i !== idx))}>
                              <DeleteOutline fontSize="inherit" />
                            </IconButton>
                          )}
                        </Stack>
                      ))}
                    </Stack>
                  )}
                </Paper>

                <Accordion disableGutters elevation={0} sx={{ border: `1px solid ${VAR.borde}`, borderRadius: 1 }}>
                  <AccordionSummary expandIcon={<ExpandMore />}>
                    <Stack direction="row" spacing={1} alignItems="center">
                      <LocalShipping fontSize="small" sx={{ color: TMS_COLOR }} />
                      <Typography variant="caption" fontWeight={700}>Perfil camión (Valhalla)</Typography>
                    </Stack>
                  </AccordionSummary>
                  <AccordionDetails>
                    <Stack spacing={1}>
                      <Stack direction="row" spacing={1}>
                        <TextField size="small" label="Peso (t)" type="number" value={perfil.peso_t} onChange={e => setPerfil(p => ({ ...p, peso_t: Number(e.target.value) }))} />
                        <TextField size="small" label="Altura (m)" type="number" value={perfil.altura_m} onChange={e => setPerfil(p => ({ ...p, altura_m: Number(e.target.value) }))} />
                      </Stack>
                      <Stack direction="row" spacing={1}>
                        <TextField size="small" label="Largo (m)" type="number" value={perfil.largo_m} onChange={e => setPerfil(p => ({ ...p, largo_m: Number(e.target.value) }))} />
                        <TextField size="small" label="Eje (t)" type="number" value={perfil.peso_eje_t} onChange={e => setPerfil(p => ({ ...p, peso_eje_t: Number(e.target.value) }))} />
                      </Stack>
                      <FormControlLabel
                        control={<Switch size="small" checked={Boolean(perfil.evitar_peajes)} onChange={(_, c) => setPerfil(p => ({ ...p, evitar_peajes: c }))} />}
                        label={<Typography variant="caption">Evitar peajes</Typography>}
                      />
                      <FormControlLabel
                        control={<Switch size="small" checked={Boolean(perfil.hazmat)} onChange={(_, c) => setPerfil(p => ({ ...p, hazmat: c }))} />}
                        label={<Typography variant="caption">Carga peligrosa (HAZMAT)</Typography>}
                      />
                    </Stack>
                  </AccordionDetails>
                </Accordion>

                <Button
                  variant="contained"
                  startIcon={mutGenerar.isPending ? <CircularProgress size={16} color="inherit" /> : <Route />}
                  disabled={waypoints.length < 2 || mutGenerar.isPending || esSoloLectura}
                  onClick={() => mutGenerar.mutate()}
                  sx={{ bgcolor: TMS_COLOR, fontWeight: 700 }}
                >
                  Calcular trazado por carretera
                </Button>

                {alternativas.length > 0 && (
                  <Stack spacing={0.75}>
                    <Typography variant="caption" fontWeight={700}>Alternativas encontradas:</Typography>
                    {alternativas.map((a, i) => (
                      <Paper
                        key={a.indice}
                        variant="outlined"
                        onClick={() => setAltIdx(i)}
                        sx={{
                          p: 1,
                          cursor: 'pointer',
                          borderColor: i === altIdx ? TMS_COLOR : VAR.borde,
                          bgcolor: i === altIdx ? alpha(TMS_COLOR, 0.08) : 'transparent',
                        }}
                      >
                        <Stack direction="row" justifyContent="space-between" alignItems="center">
                          <Typography variant="caption" fontWeight={700}>
                            Opción {i + 1}: {(a.distancia_m / 1000).toFixed(1)} km · {fmtMinutos(a.duracion_s)}
                          </Typography>
                          {a.tiene_peajes && <Chip size="small" label="Peajes" sx={{ height: 18, fontSize: 10 }} />}
                        </Stack>
                      </Paper>
                    ))}
                  </Stack>
                )}

                {detalle && (
                  <Paper variant="outlined" sx={{ p: 1.25 }}>
                    <Typography variant="caption" color="text.secondary" display="block">Resumen versión actual</Typography>
                    <Typography variant="body2" fontWeight={700}>
                      {(detalle.distancia_m / 1000).toFixed(1)} km · {fmtMinutos(detalle.duracion_s)} · Área {detalle.corredor?.area_km2?.toFixed(2) ?? 0} km²
                    </Typography>
                  </Paper>
                )}
              </Stack>
            )}

            {/* TAB 1: CORREDOR Y TRAMOS */}
            {panelTab === 1 && (
              <Stack spacing={2}>
                <Box>
                  <Stack direction="row" justifyContent="space-between">
                    <Typography variant="caption" fontWeight={700}>Ancho por defecto del corredor</Typography>
                    <Typography variant="caption" fontWeight={800} sx={{ color: TMS_COLOR }}>{anchoDefecto} m</Typography>
                  </Stack>
                  <Slider
                    min={30}
                    max={2000}
                    step={10}
                    value={anchoDefecto}
                    disabled={esSoloLectura}
                    onChange={(_, v) => setAnchoDefecto(v as number)}
                    valueLabelDisplay="auto"
                    valueLabelFormat={v => `${v} m`}
                  />
                  <Typography variant="caption" color="text.secondary">
                    Radio a cada lado del eje de la carretera (calculado en EPSG:9377).
                  </Typography>
                </Box>

                <Divider />

                <FormControlLabel
                  control={
                    <Switch
                      checked={mostrarTramos}
                      onChange={(_, c) => setMostrarTramos(c)}
                      disabled={!detalle}
                    />
                  }
                  label={<Typography variant="body2" fontWeight={600}>Editar tramos en el mapa (por viewport)</Typography>}
                />

                {tramoSel && (
                  <Paper variant="outlined" sx={{ p: 1.5 }}>
                    <Typography variant="subtitle2" fontWeight={700} mb={1}>
                      Tramo #{tramoSel.secuencia} (km {tramoSel.km_inicio} – {tramoSel.km_fin})
                    </Typography>
                    <Stack spacing={1.25}>
                      <TextField
                        size="small"
                        label="Ancho tramo (m)"
                        type="number"
                        disabled={esSoloLectura}
                        value={tramoSel.ancho_m}
                        onChange={e => setTramoSel(t => t && { ...t, ancho_m: Number(e.target.value) })}
                      />
                      <TextField
                        size="small"
                        label="Velocidad máx. (km/h)"
                        type="number"
                        disabled={esSoloLectura}
                        value={tramoSel.velocidad_max_kmh ?? ''}
                        onChange={e => setTramoSel(t => t && { ...t, velocidad_max_kmh: e.target.value ? Number(e.target.value) : null })}
                      />
                      <TextField
                        select
                        size="small"
                        label="Tipo de zona"
                        disabled={esSoloLectura}
                        value={tramoSel.tipo_zona}
                        onChange={e => setTramoSel(t => t && { ...t, tipo_zona: e.target.value })}
                      >
                        {TIPOS_TRAMO.map(tz => <MenuItem key={tz} value={tz}>{tz}</MenuItem>)}
                      </TextField>
                      {!esSoloLectura && (
                        <Button
                          size="small"
                          variant="contained"
                          onClick={() => mutActualizarCorredor.mutate({
                            tramos: [{
                              secuencia: tramoSel.secuencia,
                              ancho_m: tramoSel.ancho_m,
                              velocidad_max_kmh: tramoSel.velocidad_max_kmh,
                              tipo_zona: tramoSel.tipo_zona,
                            }],
                          })}
                          disabled={mutActualizarCorredor.isPending}
                        >
                          Aplicar al tramo #{tramoSel.secuencia}
                        </Button>
                      )}
                    </Stack>
                  </Paper>
                )}

                <TextField
                  size="small"
                  label="Notas de esta versión"
                  multiline
                  rows={2}
                  disabled={esSoloLectura}
                  value={notas}
                  onChange={e => setNotas(e.target.value)}
                />
              </Stack>
            )}

            {/* TAB 2: ZONAS ESPECIALES */}
            {panelTab === 2 && (
              <Stack spacing={1.5}>
                {!esSoloLectura && (
                  <Paper variant="outlined" sx={{ p: 1.25 }}>
                    <Stack spacing={1}>
                      <TextField
                        size="small"
                        label="Nombre de la zona"
                        value={nuevaZonaNombre}
                        onChange={e => setNuevaZonaNombre(e.target.value)}
                        placeholder="Ej. Parada Villeta / Zona restringida"
                      />
                      <Stack direction="row" spacing={1}>
                        <TextField
                          select
                          size="small"
                          label="Tipo"
                          fullWidth
                          value={nuevaZonaTipo}
                          onChange={e => setNuevaZonaTipo(e.target.value as ZonaRutaInputTMS['tipo'])}
                        >
                          {TIPOS_ZONA_OPCIONES.map(o => <MenuItem key={o.value} value={o.value}>{o.label}</MenuItem>)}
                        </TextField>
                        <TextField
                          size="small"
                          label="Radio (m)"
                          type="number"
                          sx={{ width: 120 }}
                          value={nuevaZonaRadio}
                          onChange={e => setNuevaZonaRadio(Number(e.target.value))}
                        />
                      </Stack>
                      <Button
                        size="small"
                        variant={modoClicMapa === 'zona' ? 'contained' : 'outlined'}
                        startIcon={<MyLocation />}
                        onClick={() => setModoClicMapa(m => (m === 'zona' ? 'ninguno' : 'zona'))}
                      >
                        {modoClicMapa === 'zona' ? 'Haz clic en el mapa para ubicarla...' : 'Ubicar zona en el mapa'}
                      </Button>
                    </Stack>
                  </Paper>
                )}

                {zonas.length === 0 ? (
                  <Typography variant="caption" color="text.secondary">
                    Sin zonas adicionales marcadas (paradas autorizadas, peajes o zonas prohibidas).
                  </Typography>
                ) : (
                  <Stack spacing={0.75}>
                    {zonas.map((z, idx) => (
                      <Paper key={`${z.nombre}-${idx}`} variant="outlined" sx={{ p: 1 }}>
                        <Stack direction="row" alignItems="center" spacing={1}>
                          <Box sx={{ width: 10, height: 10, borderRadius: '50%', bgcolor: colorZona(z.tipo), flexShrink: 0 }} />
                          <Box sx={{ flex: 1, minWidth: 0 }}>
                            <Typography variant="caption" fontWeight={700} display="block" noWrap>{z.nombre}</Typography>
                            <Typography variant="caption" color="text.secondary">
                              {z.tipo.replace(/_/g, ' ')}{z.radio_m ? ` · ${z.radio_m} m` : ''}
                            </Typography>
                          </Box>
                          {!esSoloLectura && (
                            <IconButton size="small" onClick={() => setZonas(prev => prev.filter((_, i) => i !== idx))}>
                              <DeleteOutline fontSize="small" />
                            </IconButton>
                          )}
                        </Stack>
                      </Paper>
                    ))}
                  </Stack>
                )}
              </Stack>
            )}
          </Box>

          {/* Mapa principal Leaflet */}
          <Box sx={{ flex: 1, position: 'relative', minHeight: 520, bgcolor: VAR.fondoSutil }}>
            {cargandoDetalle && (
              <Box sx={{ position: 'absolute', top: 12, right: 12, zIndex: 5, bgcolor: VAR.superficie, p: 1, borderRadius: 2 }}>
                <CircularProgress size={20} />
              </Box>
            )}
            <Box
              ref={mapDivRef}
              sx={{
                width: '100%',
                height: '100%',
                minHeight: 520,
                '& .leaflet-pane, & .leaflet-control': { zIndex: 1 },
              }}
            />
          </Box>
        </Box>
      </DialogContent>

      <DialogActions sx={{ px: 2.5, py: 1.5, flexWrap: 'wrap', gap: 1 }}>
        {detalle && (
          <Stack direction="row" spacing={1}>
            <Button size="small" startIcon={<Download />} onClick={() => descargarExportacion('geojson')}>
              GeoJSON
            </Button>
            <Button size="small" startIcon={<Download />} onClick={() => descargarExportacion('kml')}>
              KML
            </Button>
          </Stack>
        )}
        <Box sx={{ flex: 1 }} />
        <Button onClick={onClose} color="inherit">Cerrar</Button>

        {(!detalle || alternativas.length > 0) && !esSoloLectura && (
          <Button
            variant="contained"
            startIcon={<Save />}
            disabled={(waypoints.length < 2 && alternativas.length === 0) || mutGuardarNuevo.isPending}
            onClick={() => mutGuardarNuevo.mutate()}
            sx={{ bgcolor: TMS_COLOR, fontWeight: 700 }}
          >
            {mutGuardarNuevo.isPending ? 'Guardando...' : 'Guardar borrador y corredor'}
          </Button>
        )}

        {detalle && detalle.estado === 'BORRADOR' && alternativas.length === 0 && (
          <Button
            variant="outlined"
            startIcon={<Save />}
            disabled={mutActualizarCorredor.isPending}
            onClick={() => mutActualizarCorredor.mutate(undefined)}
          >
            Guardar ajustes del corredor
          </Button>
        )}

        {detalle && detalle.estado === 'BORRADOR' && (
          <Tooltip title={puedeAprobar ? 'Activa esta geocerca para los nuevos viajes de la ruta' : 'Requiere permiso tms_aprobar_geocerca'}>
            <span>
              <Button
                variant="contained"
                color="success"
                startIcon={<CheckCircle />}
                disabled={!puedeAprobar || mutAprobar.isPending}
                onClick={() => mutAprobar.mutate()}
                sx={{ fontWeight: 700 }}
              >
                {mutAprobar.isPending ? 'Aprobando...' : 'Aprobar geocerca'}
              </Button>
            </span>
          </Tooltip>
        )}
      </DialogActions>
    </Dialog>
  )
}
