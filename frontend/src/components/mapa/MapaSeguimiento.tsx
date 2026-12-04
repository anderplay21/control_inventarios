import React, { useEffect, useRef } from 'react'
import { Box, Typography } from '@mui/material'
import { cargarLeaflet, TESELAS, ATRIBUCION } from './leaflet'
import { ACENTO, ESTADO, VAR } from '@/config/marca'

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
  origen?: PuntoMapa | null
  destino?: PuntoMapa | null
  /** El rastro recorrido, en orden. Se dibuja como línea continua. */
  recorrido?: PuntoMapa[]
  /** Dónde está ahora. Es el punto que se resalta. */
  actual?: PuntoMapa | null
  /** Capas opcionales de geocerca en corredor (TMS · Fase 6). */
  trazadoGeoJSON?: Record<string, unknown> | null
  corredorGeoJSON?: Record<string, unknown> | null
  zonasGeoJSON?: { nombre: string; tipo: string; geojson: Record<string, unknown> }[]
  /** Clave estable (ej. viaje_id) para ajustar zoom solo al cambiar de viaje y no robar pan/zoom. */
  claveAjuste?: string | number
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

export function MapaSeguimiento({
  origen, destino, recorrido = [], actual,
  trazadoGeoJSON, corredorGeoJSON, zonasGeoJSON = [], claveAjuste,
  altura = 340, color = ACENTO.base,
  marcaActual = 'punto', avancePct,
}: Props) {
  const contenedor = useRef<HTMLDivElement>(null)
  const mapa = useRef<any>(null)
  const capa = useRef<any>(null)
  const claveAjustada = useRef<string | number | null>(null)
  const [error, setError] = React.useState(false)

  const puntos = [
    ...(origen ? [origen] : []),
    ...recorrido,
    ...(actual ? [actual] : []),
    ...(destino ? [destino] : []),
  ].filter(p => Number.isFinite(p.lat) && Number.isFinite(p.lng))
  const tieneAlgo = puntos.length > 0 || Boolean(trazadoGeoJSON) || Boolean(corredorGeoJSON)

  useEffect(() => {
    let cancelado = false
    if (!tieneAlgo) return

    cargarLeaflet().then((L) => {
      if (cancelado || !contenedor.current) return

      if (!mapa.current) {
        mapa.current = L.map(contenedor.current, {
          scrollWheelZoom: false,
          zoomControl: true,
        }).setView([4.6, -74.08], 5)
        L.tileLayer(TESELAS, { attribution: ATRIBUCION, maxZoom: 19 })
          .addTo(mapa.current)
      }
      const m = mapa.current
      if (capa.current) { m.removeLayer(capa.current); capa.current = null }

      const grupo = L.layerGroup()
      let boundsLayer: any = null

      if (corredorGeoJSON) {
        const poly = L.geoJSON(corredorGeoJSON, {
          style: { color: ACENTO.base, weight: 1.5, fillColor: ACENTO.base, fillOpacity: 0.14 },
        })
        grupo.addLayer(poly)
        boundsLayer = poly
      }
      if (trazadoGeoJSON) {
        const line = L.geoJSON(trazadoGeoJSON, {
          style: { color: ACENTO.claro, weight: 3, opacity: 0.85, dashArray: '6 5' },
        })
        grupo.addLayer(line)
        if (!boundsLayer) boundsLayer = line
      }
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

      const trazo = [...(origen ? [origen] : []), ...recorrido,
                     ...(actual ? [actual] : [])]
        .filter(p => Number.isFinite(p.lat) && Number.isFinite(p.lng))
        .map(p => [p.lat, p.lng])
      if (trazo.length > 1) {
        grupo.addLayer(L.polyline(trazo, {
          color, weight: 4, opacity: 0.85,
        }))
      }
      if (actual && destino && !trazadoGeoJSON) {
        grupo.addLayer(L.polyline([[actual.lat, actual.lng],
                                   [destino.lat, destino.lng]], {
          color, weight: 3, opacity: 0.35, dashArray: '6 8',
        }))
      }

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
        grupo.addLayer(marca.bindPopup(
          actual.etiqueta ?? 'Última posición reportada'))
      }

      grupo.addTo(m)
      capa.current = grupo

      const claveActual = claveAjuste ?? 'default'
      if (claveAjustada.current !== claveActual) {
        claveAjustada.current = claveActual
        try {
          if (puntos.length >= 2) {
            m.fitBounds(puntos.map(p => [p.lat, p.lng]), { padding: [34, 34] })
          } else if (boundsLayer && typeof boundsLayer.getBounds === 'function') {
            m.fitBounds(boundsLayer.getBounds(), { padding: [34, 34] })
          }
        } catch { /* un solo punto: se queda con la vista por omisión */ }
      }
      setTimeout(() => m.invalidateSize(), 140)
    }).catch(() => { if (!cancelado) setError(true) })

    return () => { cancelado = true }
  }, [JSON.stringify(puntos), Boolean(corredorGeoJSON), Boolean(trazadoGeoJSON), zonasGeoJSON.length, color, marcaActual, claveAjuste])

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
            : 'Este viaje todavía no tiene posiciones reportadas.'}
        </Typography>
      </Box>
    )
  }

  return (
    <Box>
      <Box ref={contenedor} sx={{
        height: altura, width: '100%',
        borderRadius: avancePct == null ? '12px' : '12px 12px 0 0',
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

      {avancePct != null && (
        <Box sx={{
          border: `1px solid ${VAR.borde}`, borderTop: 'none',
          borderRadius: '0 0 12px 12px', px: 2, py: 1.5,
          bgcolor: VAR.fondoSutil,
        }}>
          <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: .75 }}>
            <Typography sx={{ fontSize: 12, color: VAR.textoTerciario }}>
              {origen?.etiqueta ?? 'Origen'}
            </Typography>
            <Typography sx={{ fontSize: 12.5, fontWeight: 800, color }}>
              {Math.round(avancePct)}% del trayecto
            </Typography>
            <Typography sx={{ fontSize: 12, color: VAR.textoTerciario }}>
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
        </Box>
      )}
    </Box>
  )
}
