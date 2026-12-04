import React, { useEffect, useRef } from 'react'
import { Box, Chip, Stack, Typography, alpha } from '@mui/material'
import { cargarLeaflet, TESELAS, ATRIBUCION } from './leaflet'
import { ACENTO, ESTADO, VAR } from '@/config/marca'
import type { TipoTrazadoVialTMS } from '@/api/tms'

export interface PuntoMapa {
  lat: number
  lng: number
  etiqueta?: string
}

interface Props {
  /** Qué se dibuja en la posición actual. Un vehículo cuando se sigue un viaje. */
  marcaActual?: 'punto' | 'camion'
  /** Cuánto lleva recorrido, de 0 a 100. Se pinta sobre el mapa. */
  avancePct?: number
  /** Nota explicativa del avance (p. ej. "Avance medido sobre la ruta por carretera"). */
  notaAvance?: string
  origen?: PuntoMapa | null
  destino?: PuntoMapa | null
  /** El rastro recorrido, en orden. Se dibuja como línea continua. */
  recorrido?: PuntoMapa[]
  /** Dónde está ahora. Es el punto que se resalta. */
  actual?: PuntoMapa | null
  /** Tipo de trazado vial devuelto por `/tms/viajes/{id}/trazado-vial`. */
  tipoTrazado?: TipoTrazadoVialTMS
  /** Motivo cuando `tipoTrazado === 'LINEA_RECTA'`. */
  motivoLineaRecta?: string | null
  /** Trazado oficial o referencial por carretera (GeoJSON LineString). */
  trazadoGeoJSON?: Record<string, unknown> | null
  /** Corredor de geocerca aprobada (solo rutas autorizadas). */
  corredorGeoJSON?: Record<string, unknown> | null
  /** Tramo restante por carretera desde la última posición hasta el destino. */
  restanteGeoJSON?: Record<string, unknown> | null
  /** Zonas especiales del corredor (paradas autorizadas, peajes, zonas prohibidas). */
  zonasGeoJSON?: { nombre: string; tipo: string; geojson: Record<string, unknown> }[]
  /** Clave estable (ej. viaje_id) para ajustar zoom solo al cambiar de viaje y no robar pan/zoom. */
  claveAjuste?: string | number
  /** Mostrar leyenda de capas visibles debajo del mapa. */
  mostrarLeyenda?: boolean
  altura?: number | string
  color?: string
}

const CAMION = (color: string) => `
<div style="position:relative;width:42px;height:42px">
  <div style="position:absolute;inset:0;border-radius:50%;
              background:${color};opacity:.22;animation:latido 2s infinite"></div>
  <div style="position:absolute;inset:5px;border-radius:50%;background:${color};
              border:3px solid #fff;box-shadow:0 2px 8px rgba(15,23,42,.45);
              display:grid;place-items:center">
    <svg width="18" height="18" viewBox="0 0 24 24" fill="#fff">
      <path d="M3 6a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v2h2.6a1 1 0 0 1 .8.4l2.4 3.2
               a1 1 0 0 1 .2.6V16a1 1 0 0 1-1 1h-1.2a2.8 2.8 0 0 0-5.6 0H9.8
               a2.8 2.8 0 0 0-5.6 0H4a1 1 0 0 1-1-1V6Zm12 4v2.5h4.4L17.4 10H15Z"/>
      <circle cx="7" cy="17.5" r="1.8"/><circle cx="17" cy="17.5" r="1.8"/>
    </svg>
  </div>
</div>`

/**
 * Mapa de seguimiento de viaje con capas diferenciadas e incrementales:
 *  - `capaBase`: trazado vial (autorizado o referencial), corredor, zonas, origen y destino.
 *    Solo se redibuja cuando cambia el trazado del viaje.
 *  - `capaViva`: recorrido real reportado, tramo restante por carretera y marcador del camión.
 *    Se actualiza sin destruir la capa base ni robar el pan/zoom al operador.
 */
export function MapaSeguimiento({
  origen, destino, recorrido = [], actual,
  tipoTrazado, motivoLineaRecta,
  trazadoGeoJSON, corredorGeoJSON, restanteGeoJSON, zonasGeoJSON = [],
  claveAjuste, mostrarLeyenda = true, notaAvance,
  altura = 340, color = ACENTO.base,
  marcaActual = 'punto', avancePct,
}: Props) {
  const contenedor = useRef<HTMLDivElement>(null)
  const mapa = useRef<any>(null)
  const capaBase = useRef<any>(null)
  const capaViva = useRef<any>(null)
  const claveAjustada = useRef<string | number | null>(null)
  const [error, setError] = React.useState(false)

  const esAutorizada = tipoTrazado === 'AUTORIZADA' || tipoTrazado === 'AUTORIZADA_SUGERIDA'
  const esReferencial = tipoTrazado === 'REFERENCIAL'
  const esLineaRecta = tipoTrazado === 'LINEA_RECTA'

  const puntos = [
    ...(origen ? [origen] : []),
    ...recorrido,
    ...(actual ? [actual] : []),
    ...(destino ? [destino] : []),
  ].filter(p => Number.isFinite(p.lat) && Number.isFinite(p.lng))
  const tieneAlgo = puntos.length > 0 || Boolean(trazadoGeoJSON) || Boolean(corredorGeoJSON)

  // Inicializar mapa + capa base (trazado, corredor, zonas, origen/destino)
  const firmaBase = JSON.stringify({
    tipoTrazado,
    origen: origen ? [origen.lat, origen.lng] : null,
    destino: destino ? [destino.lat, destino.lng] : null,
    tieneTrazado: Boolean(trazadoGeoJSON),
    tieneCorredor: Boolean(corredorGeoJSON),
    nZonas: zonasGeoJSON.length,
    claveAjuste,
  })

  useEffect(() => {
    let cancelado = false
    if (!tieneAlgo) {
      if (mapa.current) {
        mapa.current.remove()
        mapa.current = null
        capaBase.current = null
        capaViva.current = null
        claveAjustada.current = null
      }
      return
    }

    cargarLeaflet().then((L) => {
      if (cancelado || !contenedor.current) return

      if (mapa.current && mapa.current.getContainer() !== contenedor.current) {
        mapa.current.remove()
        mapa.current = null
        capaBase.current = null
        capaViva.current = null
        claveAjustada.current = null
      }

      if (!mapa.current) {
        mapa.current = L.map(contenedor.current, {
          scrollWheelZoom: false,
          zoomControl: true,
        }).setView([4.6, -74.08], 5)
        L.tileLayer(TESELAS, { attribution: ATRIBUCION, maxZoom: 19 })
          .addTo(mapa.current)
      }
      const m = mapa.current
      if (capaBase.current) { m.removeLayer(capaBase.current); capaBase.current = null }

      const grupo = L.layerGroup()
      let boundsLayer: any = null

      // 1. Corredor de geocerca aprobada (solo rutas autorizadas) en ESTADO.exito semitransparente
      if (corredorGeoJSON && esAutorizada) {
        const poly = L.geoJSON(corredorGeoJSON, {
          style: { color: ESTADO.exito, weight: 1.5, fillColor: ESTADO.exito, fillOpacity: 0.16 },
        })
        grupo.addLayer(poly)
        boundsLayer = poly
      }

      // 2. Trazado vial (autorizado continuo, referencial punteado, o línea recta explícita)
      if (trazadoGeoJSON) {
        const estilo = esAutorizada
          ? { color: ACENTO.base, weight: 4, opacity: 0.9 }
          : esReferencial
            ? { color: ACENTO.claro, weight: 3.5, opacity: 0.9, dashArray: '8 6' }
            : { color: ESTADO.alerta, weight: 2.5, opacity: 0.65, dashArray: '4 8' }
        const line = L.geoJSON(trazadoGeoJSON, { style: estilo })
        grupo.addLayer(line)
        if (!boundsLayer) boundsLayer = line
      }

      // 3. Zonas especiales
      zonasGeoJSON.forEach((z) => {
        const col = z.tipo === 'ZONA_PROHIBIDA'
          ? ESTADO.peligro
          : z.tipo === 'PARADA_AUTORIZADA'
            ? ESTADO.exito
            : ESTADO.alerta
        grupo.addLayer(
          L.geoJSON(z.geojson, {
            style: { color: col, weight: 2, fillColor: col, fillOpacity: 0.22 },
          }).bindPopup(`<b>${z.nombre}</b><br/>${z.tipo.replace(/_/g, ' ')}`),
        )
      })

      if (origen) {
        grupo.addLayer(L.circleMarker([origen.lat, origen.lng], {
          radius: 7, color: VAR.superficie, weight: 2,
          fillColor: ESTADO.exito, fillOpacity: 1,
        }).bindPopup(`Origen: ${origen.etiqueta ?? ''}`))
      }
      if (destino) {
        grupo.addLayer(L.circleMarker([destino.lat, destino.lng], {
          radius: 7, color: VAR.superficie, weight: 2,
          fillColor: ESTADO.peligro, fillOpacity: 1,
        }).bindPopup(`Destino: ${destino.etiqueta ?? ''}`))
      }

      grupo.addTo(m)
      capaBase.current = grupo

      const claveActual = claveAjuste ?? 'default'
      if (claveAjustada.current !== claveActual) {
        claveAjustada.current = claveActual
        try {
          if (boundsLayer && typeof boundsLayer.getBounds === 'function') {
            m.fitBounds(boundsLayer.getBounds(), { padding: [34, 34] })
          } else if (puntos.length >= 2) {
            m.fitBounds(puntos.map(p => [p.lat, p.lng]), { padding: [34, 34] })
          }
        } catch { /* vista por omisión */ }
      }
      setTimeout(() => m.invalidateSize(), 140)
    }).catch(() => { if (!cancelado) setError(true) })

    return () => { cancelado = true }
  }, [firmaBase, tieneAlgo])

  // Capa viva incremental: recorrido real + tramo restante por carretera + camión
  const firmaViva = JSON.stringify({
    recorrido: recorrido.map(p => [p.lat, p.lng]),
    actual: actual ? [actual.lat, actual.lng, actual.etiqueta] : null,
    tieneRestante: Boolean(restanteGeoJSON),
    esLineaRecta,
    color,
    marcaActual,
  })

  useEffect(() => {
    let cancelado = false
    if (!tieneAlgo) return

    cargarLeaflet().then((L) => {
      if (cancelado || !mapa.current) return
      const m = mapa.current
      if (capaViva.current) { m.removeLayer(capaViva.current); capaViva.current = null }

      const grupo = L.layerGroup()

      // Recorrido real reportado por el vehículo
      const trazo = [...recorrido, ...(actual ? [actual] : [])]
        .filter(p => Number.isFinite(p.lat) && Number.isFinite(p.lng))
        .map(p => [p.lat, p.lng])
      if (trazo.length > 1) {
        grupo.addLayer(L.polyline(trazo, { color, weight: 4, opacity: 0.92 }))
      }

      // Tramo restante por carretera (Valhalla)
      if (restanteGeoJSON) {
        grupo.addLayer(L.geoJSON(restanteGeoJSON, {
          style: { color: ESTADO.alerta, weight: 3.5, opacity: 0.85, dashArray: '5 6' },
        }))
      } else if (esLineaRecta && actual && destino && !trazadoGeoJSON) {
        // Línea recta solo cuando el backend indicó explícitamente LINEA_RECTA
        grupo.addLayer(L.polyline([[actual.lat, actual.lng], [destino.lat, destino.lng]], {
          color: ESTADO.alerta, weight: 2.5, opacity: 0.6, dashArray: '4 8',
        }))
      }

      if (actual) {
        const marca = marcaActual === 'camion'
          ? L.marker([actual.lat, actual.lng], {
              icon: L.divIcon({
                html: CAMION(color), className: 'marca-vehiculo',
                iconSize: [42, 42], iconAnchor: [21, 21],
              }),
              zIndexOffset: 1000,
            })
          : L.circleMarker([actual.lat, actual.lng], {
              radius: 10, color: VAR.superficie, weight: 3,
              fillColor: color, fillOpacity: 1,
            })
        grupo.addLayer(marca.bindPopup(actual.etiqueta ?? 'Última posición reportada'))
      }

      grupo.addTo(m)
      capaViva.current = grupo
    })

    return () => { cancelado = true }
  }, [firmaViva, tieneAlgo])

  useEffect(() => () => {
    if (mapa.current) { mapa.current.remove(); mapa.current = null }
  }, [])

  if (!tieneAlgo || error) {
    return (
      <Box sx={{
        height: altura, borderRadius: '12px', display: 'grid',
        placeItems: 'center', bgcolor: VAR.fondoSutil, color: VAR.textoTerciario,
        border: `1px solid ${VAR.borde}`, px: 3, textAlign: 'center',
      }}>
        <Typography sx={{ fontSize: 13 }}>
          {error
            ? 'No se pudo cargar el mapa. Revise la conexión.'
            : 'Este viaje todavía no tiene posiciones ni ruta trazada.'}
        </Typography>
      </Box>
    )
  }

  // Elementos visibles para la leyenda del mapa
  const itemsLeyenda: { etiqueta: string; color: string; tipo: 'linea' | 'punteada' | 'poligono' }[] = []
  if (esAutorizada && trazadoGeoJSON) {
    itemsLeyenda.push({ etiqueta: 'Ruta autorizada', color: ACENTO.base, tipo: 'linea' })
  }
  if (esAutorizada && corredorGeoJSON) {
    itemsLeyenda.push({ etiqueta: 'Corredor aprobado', color: ESTADO.exito, tipo: 'poligono' })
  }
  if (esReferencial && trazadoGeoJSON) {
    itemsLeyenda.push({ etiqueta: 'Ruta referencial (carretera)', color: ACENTO.claro, tipo: 'punteada' })
  }
  if (recorrido.length > 0) {
    itemsLeyenda.push({ etiqueta: 'Recorrido real', color, tipo: 'linea' })
  }
  if (restanteGeoJSON) {
    itemsLeyenda.push({ etiqueta: 'Tramo restante vial', color: ESTADO.alerta, tipo: 'punteada' })
  }
  if (esLineaRecta) {
    itemsLeyenda.push({ etiqueta: 'Línea recta (sin ruta vial)', color: ESTADO.alerta, tipo: 'punteada' })
  }

  const hayFooter = avancePct != null || (mostrarLeyenda && itemsLeyenda.length > 0)

  return (
    <Box>
      {/* Rótulo de tipo de trazado cuando es referencial o línea recta */}
      {esReferencial && (
        <Box sx={{ mb: 1 }}>
          <Chip
            size="small"
            label="Ruta por carretera (referencial, sin geocerca aprobada)"
            sx={{
              fontSize: 11.5,
              fontWeight: 600,
              color: ACENTO.base,
              bgcolor: alpha(ACENTO.base, 0.12),
            }}
          />
        </Box>
      )}
      {esLineaRecta && (
        <Box sx={{ mb: 1 }}>
          <Chip
            size="small"
            label={`Sin ruta por carretera: ${motivoLineaRecta || 'servicio de rutas no disponible'}`}
            sx={{
              fontSize: 11.5,
              fontWeight: 600,
              color: ESTADO.alerta,
              bgcolor: alpha(ESTADO.alerta, 0.14),
            }}
          />
        </Box>
      )}

      <Box ref={contenedor} sx={{
        height: altura, width: '100%',
        borderRadius: hayFooter ? '12px 12px 0 0' : '12px',
        overflow: 'hidden', border: `1px solid ${VAR.borde}`,
        bgcolor: VAR.fondoSutil,
        '& .leaflet-pane, & .leaflet-control': { zIndex: 1 },
        '& .marca-vehiculo': { background: 'none', border: 'none' },
        '@keyframes latido': {
          '0%':   { transform: 'scale(.85)', opacity: .35 },
          '70%':  { transform: 'scale(1.5)', opacity: 0 },
          '100%': { transform: 'scale(.85)', opacity: 0 },
        },
      }} />

      {hayFooter && (
        <Box sx={{
          border: `1px solid ${VAR.borde}`, borderTop: 'none',
          borderRadius: '0 0 12px 12px', px: 2, py: 1.25,
          bgcolor: VAR.superficie,
        }}>
          {avancePct != null && (
            <Box mb={mostrarLeyenda && itemsLeyenda.length > 0 ? 1.25 : 0}>
              <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 0.6 }}>
                <Typography sx={{ fontSize: 12, color: VAR.textoSecundario }}>
                  {origen?.etiqueta ?? 'Origen'}
                </Typography>
                <Typography sx={{ fontSize: 12.5, fontWeight: 800, color }}>
                  {Math.round(avancePct)}% del trayecto
                </Typography>
                <Typography sx={{ fontSize: 12, color: VAR.textoSecundario }}>
                  {destino?.etiqueta ?? 'Destino'}
                </Typography>
              </Box>
              <Box sx={{ position: 'relative', height: 8, borderRadius: 4, bgcolor: VAR.borde }}>
                <Box sx={{
                  height: '100%', borderRadius: 4, bgcolor: color,
                  width: `${Math.max(0, Math.min(100, avancePct))}%`,
                  transition: 'width .4s ease',
                }} />
              </Box>
              {notaAvance && (
                <Typography sx={{ fontSize: 11, color: VAR.textoTerciario, mt: 0.5 }}>
                  {notaAvance}
                </Typography>
              )}
            </Box>
          )}

          {mostrarLeyenda && itemsLeyenda.length > 0 && (
            <Stack direction="row" spacing={1.5} flexWrap="wrap" useFlexGap alignItems="center">
              {itemsLeyenda.map((it) => (
                <Stack key={it.etiqueta} direction="row" spacing={0.6} alignItems="center">
                  {it.tipo === 'poligono' ? (
                    <Box sx={{
                      width: 12, height: 10, borderRadius: 0.5,
                      bgcolor: alpha(it.color, 0.25),
                      border: `1.5px solid ${it.color}`,
                    }} />
                  ) : (
                    <Box sx={{
                      width: 16, height: 0,
                      borderTop: `3px ${it.tipo === 'punteada' ? 'dashed' : 'solid'} ${it.color}`,
                    }} />
                  )}
                  <Typography sx={{ fontSize: 11, color: VAR.textoSecundario }}>
                    {it.etiqueta}
                  </Typography>
                </Stack>
              ))}
            </Stack>
          )}
        </Box>
      )}
    </Box>
  )
}
