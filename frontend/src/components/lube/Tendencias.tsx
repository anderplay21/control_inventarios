/**
 * Tendencias: una gráfica de líneas por variable del análisis de aceite.
 *
 * Eje Y: el valor de la variable (conteo de partículas, ppm de hierro, TBN…).
 * Eje X: lo que mide el equipo —kilómetros, horas o días—, o la fecha si se
 * prefiere. Una línea por equipo escogido y, detrás, la mediana de la flota con
 * su rango típico (P25–P75) por tramo de recorrido, para ver si un equipo se
 * sale de lo que hacen los demás a la misma altura. Si todo el segmento es de
 * una misma familia de compartimento, también se dibujan los límites de
 * precaución y condena del criterio vigente.
 *
 * Los filtros categóricos (grupo, marca, línea, motor, componente…) son los de
 * la barra de flota de la página; acá solo se escoge el eje y los equipos.
 */
import { useMemo, useState } from 'react'
import {
  Alert, Autocomplete, Box, Button, Chip, MenuItem, Stack, TextField, ToggleButton,
  ToggleButtonGroup, Typography, alpha,
} from '@mui/material'
import Grid from '@mui/material/Grid2'
import {
  Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer,
  Tooltip as RTooltip, XAxis, YAxis,
} from 'recharts'
import { useMutation, useQuery } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { PictureAsPdf } from '@mui/icons-material'
import { informesLubeApi } from '@/api/lube'
import { mensajeDeError } from '@/utils/errorApi'
import {
  COLOR_ESTADO, COLOR_GRUPO, ETIQUETA_GRUPO, interpretacionApi,
  type EjeTendencia, type FiltroFlota, type ParametroTendencia,
  type SerieTendencia, type Tendencias as DatosTendencias, type UnidadTendencia,
} from '@/api/lubeInterpretacion'
import { BORDE, Estado, Panel } from '@/components/datos/vista'
import { VAR } from '@/config/marca'

/** Ocho colores en orden fijo (validados para daltonismo). El color sigue al
 * equipo por su posición en la selección, no por su ranking. */
const COLORES = ['#B45309', '#1D4ED8', '#059669', '#B91C1C', '#7C3AED',
  '#0891B2', '#CA8A04', '#DB2777']
const MAX_SERIES = 8
const FLOTA = '#94A3B8'

const NOMBRE_UNIDAD: Record<UnidadTendencia, string> = {
  KM: 'Kilómetros', HORAS: 'Horas', DIAS: 'Días',
}
const SUFIJO: Record<UnidadTendencia, string> = { KM: 'km', HORAS: 'h', DIAS: 'd' }

const PERIODOS = [
  { v: 365, t: 'Último año' }, { v: 730, t: 'Últimos 2 años' },
  { v: 1460, t: 'Últimos 4 años' }, { v: 3650, t: 'Últimos 10 años' },
]

const n0 = (v: number) => v.toLocaleString('es-CO', { maximumFractionDigits: 0 })
const n2 = (v: number) => v.toLocaleString('es-CO', { maximumFractionDigits: 2 })

function formatoX(eje: EjeTendencia, unidad: UnidadTendencia | null) {
  if (eje === 'fecha') {
    return (v: number) => new Date(v).toLocaleDateString('es-CO', { month: 'short', year: '2-digit' })
  }
  if (unidad === 'KM') return (v: number) => (Math.abs(v) >= 1000 ? `${n0(v / 1000)}k` : n0(v))
  return (v: number) => n0(v)
}

function etiquetaX(eje: EjeTendencia, unidad: UnidadTendencia | null, v: number) {
  if (eje === 'fecha') return new Date(v).toLocaleDateString('es-CO')
  if (unidad === 'DIAS') return `día ${n0(v)} desde la primera muestra`
  return `${n0(v)} ${unidad ? SUFIJO[unidad] : ''}`
}

export function Tendencias({ f }: { f: FiltroFlota }) {
  const [dias, setDias] = useState(1460)
  const [eje, setEje] = useState<EjeTendencia>('medidor')
  const [unidad, setUnidad] = useState<UnidadTendencia | null>(null)
  const [elegidas, setElegidas] = useState<number[] | null>(null)
  const [grupo, setGrupo] = useState('Todos')

  // Cambiar el filtro de flota cambia los equipos posibles: se vuelve a la
  // selección automática (los de más muestras).
  const claveFiltro = JSON.stringify(f)
  const [filtroVisto, setFiltroVisto] = useState(claveFiltro)
  if (filtroVisto !== claveFiltro) {
    setFiltroVisto(claveFiltro)
    setElegidas(null)
    setUnidad(null)
  }

  const q = useQuery({
    queryKey: ['lube', 'tendencias', claveFiltro, dias, eje, unidad, elegidas],
    queryFn: () => interpretacionApi.tendencias(f, { dias, eje, unidad, series: elegidas ?? undefined }),
    placeholderData: prev => prev,
  })
  const d = q.data

  // El PDF se arma en el servidor con lo mismo que se ve: filtros, eje y equipos.
  const pdf = useMutation({
    mutationFn: () => informesLubeApi.tendenciasPdf(Object.fromEntries(Object.entries({
      ...f, dias, eje, unidad: d?.unidad ?? unidad,
      series: (d?.series ?? []).map(s => s.id).join(','),
    }).filter(([, v]) => v))),
    onSuccess: () => toast.success('Informe descargado'),
    onError: (e: unknown) => toast.error(mensajeDeError(e)),
  })

  const colorDe = useMemo(() => {
    const m = new Map<number, string>()
    d?.series.forEach((s, i) => m.set(s.id, COLORES[i % COLORES.length]))
    return m
  }, [d?.series])

  const parametros = (d?.parametros ?? []).filter(p => grupo === 'Todos' || p.grupo === grupo)
  // El eje se ajusta a los equipos dibujados (el mismo en todas las gráficas,
  // para poder compararlas); la franja de la flota se recorta a ese tramo.
  const dominio = useMemo<[number, number] | null>(() => {
    let lo = Infinity, hi = -Infinity
    for (const p of d?.parametros ?? []) for (const l of p.lineas) for (const pt of l.puntos) {
      if (pt.x < lo) lo = pt.x
      if (pt.x > hi) hi = pt.x
    }
    if (!isFinite(lo)) return null
    const margen = (hi - lo) * 0.04 || Math.max(Math.abs(hi) * 0.02, 1)
    return [lo - margen, hi + margen]
  }, [d?.parametros])
  const unidades = Object.entries(d?.unidades ?? {}) as [UnidadTendencia, number][]
  const opciones = d?.disponibles ?? []
  const seleccion = (d?.series ?? []).map(s => opciones.find(o => o.id === s.id)
    ?? { id: s.id, etiqueta: `${s.equipo} · ${s.compartimento}`, muestras: s.muestras })

  return (
    <>
      <Alert severity="info" sx={{ mb: 2, fontSize: 12.5 }}>
        Una gráfica por variable: cada línea es un equipo y la franja gris es lo
        que hace la mitad central de la flota filtrada a esa misma altura
        (P25–P75, con su mediana punteada). El eje horizontal es lo que mide cada
        equipo —kilómetros, horas o días—; como no se pueden mezclar en un mismo
        eje, se grafica una unidad a la vez. Use la barra de arriba para filtrar
        por grupo, marca, línea, motor o componente.
      </Alert>

      <Panel sx={{ p: 2, mb: 2 }}>
        <Stack direction="row" spacing={1.5} alignItems="center" flexWrap="wrap" useFlexGap>
          <TextField select size="small" label="Período" sx={{ width: 170 }}
            value={dias} onChange={e => setDias(Number(e.target.value))}>
            {PERIODOS.map(p => <MenuItem key={p.v} value={p.v}>{p.t}</MenuItem>)}
          </TextField>
          <ToggleButtonGroup size="small" exclusive value={eje}
            onChange={(_, v) => v && setEje(v)} aria-label="Eje horizontal">
            <ToggleButton value="medidor" sx={{ textTransform: 'none', px: 1.5 }}>Recorrido del equipo</ToggleButton>
            <ToggleButton value="fecha" sx={{ textTransform: 'none', px: 1.5 }}>Fecha</ToggleButton>
          </ToggleButtonGroup>
          {eje === 'medidor' && unidades.length > 0 && (
            <TextField select size="small" label="Medición" sx={{ width: 240 }}
              value={d?.unidad ?? ''} onChange={e => setUnidad(e.target.value as UnidadTendencia)}>
              {unidades.map(([u, n]) => (
                <MenuItem key={u} value={u}>{NOMBRE_UNIDAD[u]} ({n0(n)} muestras)</MenuItem>
              ))}
            </TextField>
          )}
          <TextField select size="small" label="Tipo de variable" sx={{ width: 175 }}
            value={grupo} onChange={e => setGrupo(e.target.value)}>
            <MenuItem value="Todos">Todas</MenuItem>
            {Object.entries(ETIQUETA_GRUPO).map(([k, v]) => <MenuItem key={k} value={k}>{v}</MenuItem>)}
          </TextField>
          <Button variant="outlined" startIcon={<PictureAsPdf />} disabled={pdf.isPending || !d?.parametros.length}
            onClick={() => pdf.mutate()} sx={{ textTransform: 'none', fontWeight: 700, ml: 'auto' }}>
            {pdf.isPending ? 'Armando PDF…' : 'Informe PDF'}
          </Button>
          <Autocomplete multiple size="small" sx={{ flexBasis: '100%' }}
            options={opciones} value={seleccion}
            getOptionLabel={o => o.etiqueta}
            isOptionEqualToValue={(a, b) => a.id === b.id}
            getOptionDisabled={o => seleccion.length >= MAX_SERIES && !seleccion.some(s => s.id === o.id)}
            onChange={(_, v) => setElegidas(v.map(o => o.id))}
            renderOption={(props, o) => (
              <li {...props} key={o.id}>
                <Typography variant="body2" sx={{ flex: 1 }}>{o.etiqueta}</Typography>
                <Typography variant="caption" color="text.secondary">{o.muestras} muestras</Typography>
              </li>
            )}
            renderTags={(v, getTagProps) => v.map((o, i) => {
              const { key, ...props } = getTagProps({ index: i })
              return (
                <Chip key={key} {...props} size="small" label={o.etiqueta}
                  icon={<Box component="span" sx={{ width: 10, height: 10, borderRadius: '50%',
                    bgcolor: colorDe.get(o.id) ?? FLOTA, ml: '6px !important' }} />} />
              )
            })}
            renderInput={p => <TextField {...p} label={`Equipos a dibujar (máx. ${MAX_SERIES})`}
              placeholder={seleccion.length ? '' : 'Los de más muestras'} />}
          />
        </Stack>
        <Resumen d={d} />
      </Panel>

      <Estado cargando={q.isLoading} error={q.error} vacio={!parametros.length}
        mensajeVacio="No hay muestras con lectura del equipo en este segmento"
        hint="Pruebe con la fecha en el eje, otro período o quitando filtros.">
        <Grid container spacing={2}>
          {parametros.map(p => (
            <Grid key={p.codigo} size={{ xs: 12, md: 6, xl: 4 }}>
              <PanelVariable p={p} d={d!} colorDe={colorDe} dominio={dominio} />
            </Grid>
          ))}
        </Grid>
      </Estado>
    </>
  )
}

function Resumen({ d }: { d?: DatosTendencias }) {
  if (!d) return null
  const partes = [`${n0(d.muestras)} muestra(s) en el eje`]
  if (d.fuera_de_unidad) partes.push(`${n0(d.fuera_de_unidad)} de equipos que se miden en otra unidad (cámbiela en «Medición»)`)
  if (d.sin_medidor) partes.push(`${n0(d.sin_medidor)} sin lectura del equipo, excluidas`)
  if (d.familias.length > 1) partes.push('varios componentes mezclados: filtre por uno para ver sus límites')
  const atipicas = d.lecturas_atipicas ?? []
  if (atipicas.length) {
    partes.push(`${atipicas.length} lectura(s) del equipo fuera de toda proporción, no dibujadas (`
      + atipicas.slice(0, 3).map(a => `${a.equipo} muestra ${a.numero}: ${n0(a.x)}`).join('; ')
      + (atipicas.length > 3 ? '…' : '') + '): revise el dato')
  }
  return (
    <Typography sx={{ fontSize: 11.5, color: 'text.secondary', mt: 1.25 }}>
      {partes.join(' · ')}
    </Typography>
  )
}

type Fila = { x: number; banda?: [number, number]; mediana?: number; nBanda?: number } & Record<string, unknown>

function PanelVariable({ p, d, colorDe, dominio }: {
  p: ParametroTendencia; d: DatosTendencias; colorDe: Map<number, string>
  dominio: [number, number] | null
}) {
  const col = COLOR_GRUPO[p.grupo ?? ''] ?? '#334155'
  const fx = formatoX(d.eje, d.unidad)

  // Una sola tabla por X: así el cursor muestra, en el punto que se toca, el
  // equipo y lo que hace la flota a esa altura.
  const filas = useMemo(() => {
    const m = new Map<number, Fila>()
    const fila = (x: number) => {
      let r = m.get(x)
      if (!r) { r = { x }; m.set(x, r) }
      return r
    }
    for (const b of p.banda) {
      if (dominio && (b.x < dominio[0] || b.x > dominio[1])) continue
      const r = fila(b.x)
      r.banda = [b.p25, b.p75]; r.mediana = b.p50; r.nBanda = b.n
    }
    for (const l of p.lineas) {
      for (const pt of l.puntos) {
        const r = fila(pt.x)
        r[`s${l.id}`] = pt.y
        r[`e${l.id}`] = pt.estado
        r[`n${l.id}`] = pt.numero
      }
    }
    return [...m.values()].sort((a, b) => a.x - b.x)
  }, [p, dominio])

  const series = d.series.filter(s => p.lineas.some(l => l.id === s.id))
  const lim = p.limite
  const fuera = p.lineas.reduce((s, l) => s + l.puntos.filter(x => x.estado === 'MARGINAL' || x.estado === 'CRITICO').length, 0)

  return (
    <Box sx={{ p: 1.75, border: `1px solid ${BORDE}`, borderRadius: 2, height: '100%', bgcolor: 'background.paper' }}>
      <Stack direction="row" alignItems="baseline" spacing={1} mb={0.25}>
        <Typography sx={{ fontSize: 13, fontWeight: 700, flex: 1 }}>{p.nombre}</Typography>
        <Typography sx={{ fontSize: 10.5, color: 'text.secondary' }}>{p.unidad}</Typography>
      </Stack>
      <Stack direction="row" spacing={0.5} mb={1} flexWrap="wrap" useFlexGap>
        <Chip label={ETIQUETA_GRUPO[p.grupo ?? ''] ?? p.grupo} size="small"
          sx={{ height: 17, fontSize: 9, fontWeight: 700, bgcolor: alpha(col, 0.13), color: col }} />
        {lim && (
          <Chip size="small" label={`Límites: ${lim.criterio ?? 'criterio vigente'}`}
            sx={{ height: 17, fontSize: 9, bgcolor: VAR.fondoSutil, color: '#334155' }} />
        )}
        {fuera > 0 && (
          <Chip label={`${fuera} fuera de rango`} size="small"
            sx={{ height: 17, fontSize: 9, fontWeight: 700, bgcolor: alpha('#EF4444', 0.12), color: VAR.peligroTexto }} />
        )}
      </Stack>

      <Box sx={{ width: '100%', height: 210 }}>
        <ResponsiveContainer>
          <ComposedChart data={filas} margin={{ top: 6, right: 10, bottom: 2, left: -12 }}>
            <CartesianGrid stroke="#EEF2F6" vertical={false} />
            <XAxis type="number" dataKey="x" allowDataOverflow
              domain={dominio ?? ['dataMin', 'dataMax']} tick={{ fontSize: 10 }}
              tickFormatter={fx} stroke={VAR.borde} />
            <YAxis tick={{ fontSize: 10 }} stroke={VAR.borde} width={46} />
            <RTooltip content={<TooltipTendencia p={p} d={d} series={series} colorDe={colorDe} />}
              cursor={{ stroke: '#64748B', strokeDasharray: '3 3' }} />
            <Area dataKey="banda" stroke="none" fill={FLOTA} fillOpacity={0.22}
              connectNulls isAnimationActive={false} activeDot={false} />
            <Line dataKey="mediana" stroke={FLOTA} strokeWidth={1.5} strokeDasharray="4 3"
              dot={false} activeDot={false} connectNulls isAnimationActive={false} />
            {lim?.precaucion != null && (
              <ReferenceLine y={lim.precaucion} stroke={COLOR_ESTADO.MARGINAL} strokeDasharray="6 3"
                ifOverflow="extendDomain" label={{ value: 'Precaución', position: 'insideTopRight', fontSize: 9, fill: '#92400E' }} />
            )}
            {lim?.condena != null && (
              <ReferenceLine y={lim.condena} stroke={COLOR_ESTADO.CRITICO} strokeDasharray="6 3"
                ifOverflow="extendDomain" label={{ value: 'Condena', position: 'insideTopRight', fontSize: 9, fill: '#B91C1C' }} />
            )}
            {series.map(s => (
              <Line key={s.id} dataKey={`s${s.id}`} name={s.equipo} stroke={colorDe.get(s.id)}
                strokeWidth={2} connectNulls isAnimationActive={false}
                dot={<Punto color={colorDe.get(s.id) ?? '#334155'} campo={`e${s.id}`} />}
                activeDot={{ r: 5, strokeWidth: 2, stroke: '#fff' }} />
            ))}
          </ComposedChart>
        </ResponsiveContainer>
      </Box>

      <Typography sx={{ fontSize: 10.5, color: 'text.secondary', mt: 0.5 }}>
        Franja: {n0(p.valores_flota)} valor(es) de la flota en {p.banda.length} tramo(s)
        {p.origen_probable ? ` · Origen probable: ${p.origen_probable}` : ''}
      </Typography>
    </Box>
  )
}

/** Un punto de la línea; si la muestra salió de rango se marca con su estado. */
function Punto(props: any) {
  const { cx, cy, payload, color, campo } = props
  if (cx == null || cy == null || payload?.[campo.replace('e', 's')] == null) return null
  const estado = payload[campo]
  const malo = estado === 'MARGINAL' || estado === 'CRITICO'
  return (
    <circle cx={cx} cy={cy} r={malo ? 4.5 : 3}
      fill={malo ? COLOR_ESTADO[estado] : color} stroke="#fff" strokeWidth={malo ? 1.5 : 1} />
  )
}

function TooltipTendencia({ active, payload, label, p, d, series, colorDe }: any) {
  if (!active || !payload?.length) return null
  const fila: Fila = payload[0].payload
  const presentes = (series as SerieTendencia[]).filter(s => fila[`s${s.id}`] != null)
  return (
    <Box sx={{ bgcolor: 'background.paper', border: `1px solid ${BORDE}`, borderRadius: 1.5,
               p: 1, fontSize: 11.5, boxShadow: 3, maxWidth: 280 }}>
      <Typography sx={{ fontSize: 11, color: 'text.secondary', mb: 0.5 }}>
        {etiquetaX(d.eje, d.unidad, Number(label))}
      </Typography>
      {presentes.map(s => {
        const estado = fila[`e${s.id}`] as string
        return (
          <Stack key={s.id} direction="row" spacing={0.75} alignItems="center">
            <Box sx={{ width: 9, height: 9, borderRadius: '50%', bgcolor: colorDe.get(s.id) }} />
            <Typography sx={{ fontSize: 11.5, flex: 1 }}>
              {s.equipo} <Box component="span" sx={{ color: 'text.secondary' }}>· {String(fila[`n${s.id}`] ?? '')}</Box>
            </Typography>
            <Typography sx={{ fontSize: 11.5, fontWeight: 700 }}>
              {n2(fila[`s${s.id}`] as number)} {p.unidad}
            </Typography>
            {estado && estado !== 'NORMAL' && (
              <Box component="span" sx={{ fontSize: 9.5, fontWeight: 700, color: COLOR_ESTADO[estado] ?? '#64748B' }}>
                {estado === 'CRITICO' ? 'Crítico' : estado === 'MARGINAL' ? 'Marginal' : estado}
              </Box>
            )}
          </Stack>
        )
      })}
      {fila.banda && (
        <Typography sx={{ fontSize: 11, color: 'text.secondary', mt: presentes.length ? 0.5 : 0 }}>
          Flota a esta altura: mediana {n2(fila.mediana!)} · P25–P75 {n2(fila.banda[0])}–{n2(fila.banda[1])} ({fila.nBanda} valores)
        </Typography>
      )}
    </Box>
  )
}
