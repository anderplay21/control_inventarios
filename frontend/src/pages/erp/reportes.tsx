/**
 * Reportes contables y financieros del núcleo (`/erp/contabilidad/*`).
 *
 * Cada reporte del backend trae una `tabla` (columnas, filas, nivel, totales):
 * la misma que alimenta el Excel y el PDF. La pantalla la pinta tal cual con
 * `VistaTabla`, así que lo que se ve y lo que se descarga no pueden diferir.
 */
import React, { useState } from 'react'
import {
  Alert, Autocomplete, Box, Button, Card, Chip, Dialog, DialogActions, DialogContent, DialogTitle,
  FormControl, IconButton, InputLabel, MenuItem, Select, Skeleton, Stack, Switch, Table, TableBody,
  TableCell, TableHead, TableRow, TextField, Typography, alpha,
} from '@mui/material'
import {
  Add, ChevronLeft, ChevronRight, DeleteOutline, Description, Edit,
} from '@mui/icons-material'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { apiClient } from '@/api/client'
import { BotonesExportar } from './exportar'
import { ERP_COLOR, SelectorTercero, TerceroERP, mensajeDeError, pesos } from './nucleo'
import { VAR } from '@/config/marca'

const hoy = () => new Date().toISOString().slice(0, 10)
const inicioAnio = () => `${new Date().getFullYear()}-01-01`
const boton = { textTransform: 'none' as const }
const principal = { ...boton, bgcolor: ERP_COLOR, '&:hover': { bgcolor: alpha(ERP_COLOR, 0.85) } }

// ─── La tabla de reporte ──────────────────────────────────────────────────────

export interface ColumnaReporte { clave: string; titulo: string; tipo: 'texto' | 'moneda' | 'porcentaje' }
export interface FilaReporte {
  nombre: string; codigo: string | null; nivel: number; es_total: boolean; es_titulo: boolean
  cuenta_id: number | null; valores: Record<string, number | string | null>
}
export interface TablaReporte {
  titulo: string; empresa: { razon_social: string; nit: string }; filtros: string[]
  titulo_concepto: string; columnas: ColumnaReporte[]; filas: FilaReporte[]
}

const porcentaje = (v: number) => `${v.toLocaleString('es-CO', { minimumFractionDigits: 1, maximumFractionDigits: 1 })} %`

function celda(v: number | string | null | undefined, tipo: ColumnaReporte['tipo']) {
  if (v == null || v === '') return ''
  if (tipo === 'texto') return String(v)
  const n = Number(v)
  return tipo === 'porcentaje' ? porcentaje(n) : pesos(n)
}

export function VistaTabla({ tabla, alElegirCuenta }: {
  tabla: TablaReporte; alElegirCuenta?: (cuentaId: number) => void
}) {
  return (
    <Card variant="outlined" sx={{ borderRadius: 2, overflowX: 'auto' }}>
      <Table size="small">
        <TableHead>
          <TableRow sx={{ bgcolor: alpha(ERP_COLOR, 0.05), '& th': { fontWeight: 700, whiteSpace: 'nowrap' } }}>
            <TableCell>{tabla.titulo_concepto}</TableCell>
            {tabla.columnas.map(c => (
              <TableCell key={c.clave} align={c.tipo === 'texto' ? 'left' : 'right'}>{c.titulo}</TableCell>))}
          </TableRow>
        </TableHead>
        <TableBody>
          {tabla.filas.length === 0 && (
            <TableRow><TableCell colSpan={tabla.columnas.length + 1}>
              <Typography variant="body2" color="text.secondary" sx={{ py: 2 }}>Sin movimiento con estos filtros.</Typography>
            </TableCell></TableRow>
          )}
          {tabla.filas.map((f, i) => {
            const negrita = f.es_total || f.es_titulo
            const clic = alElegirCuenta && f.cuenta_id && !negrita
            return (
              <TableRow key={i} hover={!!clic} onClick={clic ? () => alElegirCuenta!(f.cuenta_id!) : undefined}
                        sx={{ cursor: clic ? 'pointer' : 'default',
                              bgcolor: f.nivel < 0 ? alpha(ERP_COLOR, 0.08) : f.es_titulo ? '#F8FAFC' : undefined,
                              '& td': { fontWeight: negrita ? 700 : 400, fontVariantNumeric: 'tabular-nums' } }}>
                <TableCell sx={{ pl: 2 + Math.max(f.nivel, 0) * 2.5, whiteSpace: 'nowrap' }}>
                  {f.codigo && <Typography component="span" sx={{ fontFamily: 'monospace', mr: 1, fontSize: 'inherit',
                                                                  fontWeight: 'inherit' }}>{f.codigo}</Typography>}
                  {f.nombre}
                </TableCell>
                {tabla.columnas.map(c => {
                  const v = f.valores[c.clave]
                  const negativo = c.tipo !== 'texto' && v != null && Number(v) < 0
                  return (
                    <TableCell key={c.clave} align={c.tipo === 'texto' ? 'left' : 'right'}
                               sx={{ whiteSpace: 'nowrap', color: negativo ? '#B91C1C' : undefined }}>
                      {celda(v, c.tipo)}
                    </TableCell>
                  )
                })}
              </TableRow>
            )
          })}
        </TableBody>
      </Table>
    </Card>
  )
}

// ─── Filtros comunes ──────────────────────────────────────────────────────────

interface CentroCosto { id: number; codigo: string; nombre: string }
interface CuentaSimple { id: number; codigo: string; nombre: string; empresa_id?: number | null; acepta_movimientos?: boolean }

function useCentros() {
  return useQuery<CentroCosto[]>({
    queryKey: ['erp-centros-costo'],
    queryFn: () => apiClient.get('/erp/contabilidad/centros-costo').then(r => r.data),
    staleTime: 5 * 60 * 1000,
  })
}

export function Fecha({ label, valor, cambiar }: { label: string; valor: string; cambiar: (v: string) => void }) {
  return <TextField size="small" type="date" label={label} value={valor} InputLabelProps={{ shrink: true }}
                    onChange={e => cambiar(e.target.value)} sx={{ width: 160 }} />
}

export function Opciones<T extends string | number>({ label, valor, cambiar, opciones, ancho = 190 }: {
  label: string; valor: T; cambiar: (v: T) => void; opciones: [T, string][]; ancho?: number
}) {
  // El id une la etiqueta con el selector: sin él, el lector de pantalla no lo nombra.
  const id = React.useId()
  return (
    <FormControl size="small" sx={{ minWidth: ancho }}>
      <InputLabel id={id}>{label}</InputLabel>
      <Select labelId={id} label={label} value={valor} onChange={e => cambiar(e.target.value as T)}>
        {opciones.map(([v, t]) => <MenuItem key={String(v)} value={v}>{t}</MenuItem>)}
      </Select>
    </FormControl>
  )
}

function SelectorCentro({ valor, cambiar }: { valor: number | ''; cambiar: (v: number | '') => void }) {
  const { data: centros = [] } = useCentros()
  return (
    <FormControl size="small" sx={{ minWidth: 190 }}>
      <InputLabel>Centro de costo</InputLabel>
      <Select label="Centro de costo" value={valor}
              onChange={e => cambiar(e.target.value === '' ? '' : Number(e.target.value))}>
        <MenuItem value="">Todos</MenuItem>
        {centros.map(c => <MenuItem key={c.id} value={c.id}>{c.codigo} · {c.nombre}</MenuItem>)}
      </Select>
    </FormControl>
  )
}

const COMPARAR: ['anio_anterior' | 'periodo_anterior' | 'ninguno', string][] = [
  ['anio_anterior', 'Mismo período del año anterior'], ['periodo_anterior', 'Período anterior'], ['ninguno', 'Sin comparar'],
]
const NIVELES: [number, string][] = [[1, 'Clase'], [2, 'Grupo'], [4, 'Cuenta (4 dígitos)'], [6, 'Subcuenta (6 dígitos)'],
  [0, 'Detallado']]

export function Barra({ children, url, params, listo }: {
  children: React.ReactNode; url: string; params: Record<string, unknown>; listo: boolean
}) {
  return (
    <Stack direction="row" spacing={1.5} alignItems="center" flexWrap="wrap" useFlexGap mb={2}>
      {children}
      <Box sx={{ flex: 1 }} />
      <BotonesExportar url={url} params={params} deshabilitado={!listo} />
    </Stack>
  )
}

export function Cargando() {
  return <Skeleton variant="rounded" height={320} />
}

// ─── Estado de resultados ─────────────────────────────────────────────────────

export function ReporteEstadoResultados({ empresaId }: { empresaId: number | null }) {
  const [desde, setDesde] = useState(inicioAnio())
  const [hasta, setHasta] = useState(hoy())
  const [comparar, setComparar] = useState<typeof COMPARAR[number][0]>('anio_anterior')
  const [nivel, setNivel] = useState(4)
  const [centro, setCentro] = useState<number | ''>('')
  const params = { empresa_id: empresaId, desde, hasta, comparar, nivel, centro_costo_id: centro || undefined }
  const { data, isLoading, error } = useQuery<{ tabla: TablaReporte; utilidad_neta: number; utilidad_operacional: number }>({
    queryKey: ['erp-er', params],
    queryFn: () => apiClient.get('/erp/contabilidad/estado-resultados', { params }).then(r => r.data),
    enabled: empresaId != null && !!desde && !!hasta,
  })
  return (
    <Box>
      <Barra url="/erp/contabilidad/estado-resultados" params={params} listo={!!data}>
        <Fecha label="Desde" valor={desde} cambiar={setDesde} />
        <Fecha label="Hasta" valor={hasta} cambiar={setHasta} />
        <Opciones label="Comparar con" valor={comparar} cambiar={setComparar} opciones={COMPARAR} ancho={240} />
        <Opciones label="Vista" valor={nivel} cambiar={setNivel} opciones={NIVELES} />
        <SelectorCentro valor={centro} cambiar={setCentro} />
      </Barra>
      {error && <Alert severity="error" sx={{ mb: 2 }}>{mensajeDeError(error)}</Alert>}
      {isLoading ? <Cargando /> : data && (
        <>
          <Stack direction="row" spacing={1} mb={1.5}>
            <Chip label={`Utilidad operacional ${pesos(data.utilidad_operacional)}`} variant="outlined" />
            <Chip label={`Utilidad neta ${pesos(data.utilidad_neta)}`}
                  color={data.utilidad_neta >= 0 ? 'success' : 'error'} />
          </Stack>
          <VistaTabla tabla={data.tabla} />
        </>
      )}
    </Box>
  )
}

// ─── Estado de situación financiera ───────────────────────────────────────────

export function ReporteSituacion({ empresaId }: { empresaId: number | null }) {
  const [hasta, setHasta] = useState(hoy())
  const [comparar, setComparar] = useState<typeof COMPARAR[number][0]>('anio_anterior')
  const [nivel, setNivel] = useState(4)
  const [centro, setCentro] = useState<number | ''>('')
  const params = { empresa_id: empresaId, hasta, comparar, nivel, centro_costo_id: centro || undefined }
  const { data, isLoading, error } = useQuery<{ tabla: TablaReporte; actual: { cuadra: boolean; diferencia: number } }>({
    queryKey: ['erp-esf', params],
    queryFn: () => apiClient.get('/erp/contabilidad/estado-situacion', { params }).then(r => r.data),
    enabled: empresaId != null && !!hasta,
  })
  return (
    <Box>
      <Barra url="/erp/contabilidad/estado-situacion" params={params} listo={!!data}>
        <Fecha label="Corte" valor={hasta} cambiar={setHasta} />
        <Opciones label="Comparar con" valor={comparar} cambiar={setComparar} ancho={240}
                  opciones={[['anio_anterior', 'Corte del año anterior'], ['periodo_anterior', 'Fin del mes anterior'],
                             ['ninguno', 'Sin comparar']]} />
        <Opciones label="Vista" valor={nivel} cambiar={setNivel} opciones={NIVELES} />
        <SelectorCentro valor={centro} cambiar={setCentro} />
      </Barra>
      {error && <Alert severity="error" sx={{ mb: 2 }}>{mensajeDeError(error)}</Alert>}
      {isLoading ? <Cargando /> : data && (
        <>
          {!data.actual.cuadra && (
            <Alert severity="warning" sx={{ mb: 1.5 }}>
              El balance no cuadra: diferencia de {pesos(data.actual.diferencia)} entre el activo y el pasivo más el patrimonio.
            </Alert>
          )}
          <VistaTabla tabla={data.tabla} />
        </>
      )}
    </Box>
  )
}

// ─── Flujo de efectivo ────────────────────────────────────────────────────────

interface Flujo {
  tabla: TablaReporte; cuadra: boolean; diferencia: number
  sin_mapear: { cuenta_id: number; codigo: string; nombre: string; variacion: number }[]
}

export function ReporteFlujo({ empresaId }: { empresaId: number | null }) {
  const [desde, setDesde] = useState(inicioAnio())
  const [hasta, setHasta] = useState(hoy())
  const [comparar, setComparar] = useState<typeof COMPARAR[number][0]>('ninguno')
  const params = { empresa_id: empresaId, desde, hasta, comparar }
  const { data, isLoading, error } = useQuery<Flujo>({
    queryKey: ['erp-flujo', params],
    queryFn: () => apiClient.get('/erp/contabilidad/flujo-efectivo', { params }).then(r => r.data),
    enabled: empresaId != null && !!desde && !!hasta,
  })
  return (
    <Box>
      <Barra url="/erp/contabilidad/flujo-efectivo" params={params} listo={!!data}>
        <Fecha label="Desde" valor={desde} cambiar={setDesde} />
        <Fecha label="Hasta" valor={hasta} cambiar={setHasta} />
        <Opciones label="Comparar con" valor={comparar} cambiar={setComparar} opciones={COMPARAR} ancho={240} />
      </Barra>
      {error && <Alert severity="error" sx={{ mb: 2 }}>{mensajeDeError(error)}</Alert>}
      {isLoading ? <Cargando /> : data && (
        <>
          {data.cuadra ? (
            <Alert severity="success" sx={{ mb: 1.5 }}>El flujo explica toda la variación del disponible (clase 11).</Alert>
          ) : (
            <Alert severity="warning" sx={{ mb: 1.5 }}>
              <Typography variant="body2" fontWeight={700}>
                Diferencia sin explicar: {pesos(data.diferencia)}
              </Typography>
              {data.sin_mapear.length > 0 ? (
                <>
                  <Typography variant="body2" mt={0.5}>Cuentas de balance con movimiento que no están en ningún concepto
                    (agréguelas en Configuración → Flujo de efectivo):</Typography>
                  {data.sin_mapear.map(c => (
                    <Typography key={c.cuenta_id} variant="body2">• {c.codigo} {c.nombre}: {pesos(c.variacion)}</Typography>))}
                </>
              ) : (
                <Typography variant="body2" mt={0.5}>Todas las cuentas están mapeadas; revise asientos que muevan la 36.</Typography>
              )}
            </Alert>
          )}
          <VistaTabla tabla={data.tabla} />
        </>
      )}
    </Box>
  )
}

// ─── Configuración de conceptos del flujo ─────────────────────────────────────

interface ConceptoFlujo { id: number; seccion: string; nombre: string; orden: number; prefijos: string[]; activo: boolean }

const SECCIONES: [string, string][] = [
  ['AJUSTE', 'Ajustes que no mueven efectivo'], ['CAPITAL_TRABAJO', 'Capital de trabajo'],
  ['INVERSION', 'Inversión'], ['FINANCIACION', 'Financiación'],
]
const nombreSeccion = Object.fromEntries(SECCIONES)

export function PanelConceptosFlujo({ empresaId }: { empresaId: number | null }) {
  const qc = useQueryClient()
  const [editando, setEditando] = useState<(Partial<ConceptoFlujo> & { texto?: string }) | null>(null)
  const { data: conceptos = [], isLoading } = useQuery<ConceptoFlujo[]>({
    queryKey: ['erp-flujo-conceptos', empresaId],
    queryFn: () => apiClient.get('/erp/contabilidad/flujo-conceptos', { params: { empresa_id: empresaId } })
      .then(r => r.data),
    enabled: empresaId != null,
  })
  const refrescar = () => {
    qc.invalidateQueries({ queryKey: ['erp-flujo-conceptos'] })
    qc.invalidateQueries({ queryKey: ['erp-flujo'] })
  }
  const guardar = useMutation({
    mutationFn: (c: Partial<ConceptoFlujo> & { texto?: string }) => {
      const datos = { seccion: c.seccion, nombre: c.nombre, orden: c.orden ?? 0,
                      prefijos: (c.texto ?? '').split(/[\s,;]+/).filter(Boolean) }
      return c.id ? apiClient.put(`/erp/contabilidad/flujo-conceptos/${c.id}`, datos)
        : apiClient.post('/erp/contabilidad/flujo-conceptos', { ...datos, empresa_id: empresaId })
    },
    onSuccess: () => { toast.success('Concepto guardado'); setEditando(null); refrescar() },
    onError: (e: any) => toast.error(mensajeDeError(e)),
  })
  const cambiar = useMutation({
    mutationFn: (c: ConceptoFlujo) => apiClient.put(`/erp/contabilidad/flujo-conceptos/${c.id}`, { activo: !c.activo }),
    onSuccess: refrescar,
    onError: (e: any) => toast.error(mensajeDeError(e)),
  })
  const borrar = useMutation({
    mutationFn: (c: ConceptoFlujo) => apiClient.delete(`/erp/contabilidad/flujo-conceptos/${c.id}`),
    onSuccess: refrescar,
    onError: (e: any) => toast.error(mensajeDeError(e)),
  })

  if (empresaId == null) return null
  return (
    <Box>
      <Stack direction="row" alignItems="center" mb={1.5}>
        <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>
          Cada cuenta cae en el concepto con el prefijo más largo que la contenga (la 159205 va en «Depreciación»
          aunque «Propiedad, planta y equipo» tenga la 15). El disponible (11) y la 36 no se mapean.
        </Typography>
        <Button variant="contained" startIcon={<Add />} sx={principal}
                onClick={() => setEditando({ seccion: 'CAPITAL_TRABAJO', texto: '', orden: (conceptos.length + 1) * 10 })}>
          Nuevo concepto</Button>
      </Stack>
      <Card variant="outlined" sx={{ borderRadius: 2, overflowX: 'auto' }}>
        <Table size="small">
          <TableHead><TableRow sx={{ bgcolor: alpha(ERP_COLOR, 0.04), '& th': { fontWeight: 700 } }}>
            <TableCell>SECCIÓN</TableCell><TableCell>CONCEPTO</TableCell><TableCell>PREFIJOS</TableCell>
            <TableCell>ACTIVO</TableCell><TableCell />
          </TableRow></TableHead>
          <TableBody>
            {isLoading && <TableRow><TableCell colSpan={5}><Skeleton /></TableCell></TableRow>}
            {conceptos.map(c => (
              <TableRow key={c.id} hover sx={{ opacity: c.activo ? 1 : 0.55 }}>
                <TableCell sx={{ color: VAR.textoSecundario }}>{nombreSeccion[c.seccion] ?? c.seccion}</TableCell>
                <TableCell>{c.nombre}</TableCell>
                <TableCell>
                  <Stack direction="row" spacing={0.5} flexWrap="wrap" useFlexGap>
                    {c.prefijos.map(p => <Chip key={p} size="small" label={p} sx={{ fontFamily: 'monospace', height: 20 }} />)}
                  </Stack>
                </TableCell>
                <TableCell><Switch size="small" checked={c.activo} onChange={() => cambiar.mutate(c)} /></TableCell>
                <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>
                  <IconButton size="small" onClick={() => setEditando({ ...c, texto: c.prefijos.join(', ') })}>
                    <Edit fontSize="small" /></IconButton>
                  <IconButton size="small" onClick={() => borrar.mutate(c)}><DeleteOutline fontSize="small" /></IconButton>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>
      <Dialog open={!!editando} onClose={() => setEditando(null)} maxWidth="sm" fullWidth>
        <DialogTitle sx={{ fontWeight: 700 }}>{editando?.id ? 'Editar concepto' : 'Nuevo concepto del flujo'}</DialogTitle>
        <DialogContent>
          <Stack spacing={2} mt={1}>
            <Opciones label="Sección" valor={editando?.seccion ?? 'CAPITAL_TRABAJO'} opciones={SECCIONES}
                      cambiar={v => setEditando({ ...editando, seccion: v })} />
            <TextField size="small" label="Nombre *" value={editando?.nombre ?? ''}
                       onChange={e => setEditando({ ...editando, nombre: e.target.value })} />
            <TextField size="small" label="Prefijos de cuenta *" value={editando?.texto ?? ''}
                       helperText="Separados por coma: 1305, 1330"
                       onChange={e => setEditando({ ...editando, texto: e.target.value })} />
            <TextField size="small" type="number" label="Orden" value={editando?.orden ?? 0}
                       onChange={e => setEditando({ ...editando, orden: Number(e.target.value) })} />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button sx={boton} onClick={() => setEditando(null)}>Cancelar</Button>
          <Button variant="contained" sx={principal}
                  disabled={guardar.isPending || !editando?.nombre?.trim() || !editando?.texto?.trim()}
                  onClick={() => editando && guardar.mutate(editando)}>Guardar</Button>
        </DialogActions>
      </Dialog>
    </Box>
  )
}

// ─── Reportes por tercero ─────────────────────────────────────────────────────

function RangoCuentas({ desde, hasta, cambiarDesde, cambiarHasta }: {
  desde: string; hasta: string; cambiarDesde: (v: string) => void; cambiarHasta: (v: string) => void
}) {
  return (
    <>
      <TextField size="small" label="Cuenta desde" value={desde} sx={{ width: 120 }} placeholder="13"
                 onChange={e => cambiarDesde(e.target.value.replace(/\D/g, ''))} />
      <TextField size="small" label="Cuenta hasta" value={hasta} sx={{ width: 120 }} placeholder="14"
                 onChange={e => cambiarHasta(e.target.value.replace(/\D/g, ''))} />
    </>
  )
}

const POR_PAGINA = 500

export function ReporteAuxiliarTercero({ empresaId }: { empresaId: number | null }) {
  const [tercero, setTercero] = useState<TerceroERP | null>(null)
  const [desde, setDesde] = useState(inicioAnio())
  const [hasta, setHasta] = useState(hoy())
  const [cDesde, setCDesde] = useState('')
  const [cHasta, setCHasta] = useState('')
  const [pagina, setPagina] = useState(0)
  const params = { empresa_id: empresaId, tercero_id: tercero?.id, desde, hasta, cuenta_desde: cDesde || undefined,
                   cuenta_hasta: cHasta || undefined }
  const { data, isLoading, error } = useQuery<{ tabla: TablaReporte; total_lineas: number }>({
    queryKey: ['erp-auxiliar-tercero', params, pagina],
    queryFn: () => apiClient.get('/erp/contabilidad/auxiliar-tercero', {
      params: { ...params, limite: POR_PAGINA, desplazamiento: pagina * POR_PAGINA } }).then(r => r.data),
    enabled: empresaId != null && !!tercero,
  })
  const paginas = data ? Math.max(1, Math.ceil(data.total_lineas / POR_PAGINA)) : 1
  return (
    <Box>
      <Barra url="/erp/contabilidad/auxiliar-tercero" params={params} listo={!!data}>
        <SelectorTercero empresaId={empresaId} valor={tercero} requerido ancho={300}
                         cambiar={t => { setTercero(t); setPagina(0) }} />
        <Fecha label="Desde" valor={desde} cambiar={setDesde} />
        <Fecha label="Hasta" valor={hasta} cambiar={setHasta} />
        <RangoCuentas desde={cDesde} hasta={cHasta} cambiarDesde={setCDesde} cambiarHasta={setCHasta} />
      </Barra>
      {!tercero && <Alert severity="info">Elija el tercero: el auxiliar se genera por tercero.</Alert>}
      {error && <Alert severity="error" sx={{ mb: 2 }}>{mensajeDeError(error)}</Alert>}
      {tercero && (isLoading ? <Cargando /> : data && (
        <>
          <VistaTabla tabla={data.tabla} />
          {data.total_lineas > POR_PAGINA && (
            <Stack direction="row" alignItems="center" justifyContent="flex-end" spacing={1} mt={1}>
              <Typography variant="caption" color="text.secondary">
                {data.total_lineas.toLocaleString('es-CO')} movimientos · página {pagina + 1} de {paginas}</Typography>
              <IconButton size="small" disabled={pagina === 0} onClick={() => setPagina(p => p - 1)}><ChevronLeft /></IconButton>
              <IconButton size="small" disabled={pagina + 1 >= paginas} onClick={() => setPagina(p => p + 1)}><ChevronRight /></IconButton>
            </Stack>
          )}
        </>
      ))}
    </Box>
  )
}

export function ReporteBalanceTercero({ empresaId }: { empresaId: number | null }) {
  const [desde, setDesde] = useState(inicioAnio())
  const [hasta, setHasta] = useState(hoy())
  const [cDesde, setCDesde] = useState('')
  const [cHasta, setCHasta] = useState('')
  const [centro, setCentro] = useState<number | ''>('')
  const params = { empresa_id: empresaId, desde, hasta, cuenta_desde: cDesde || undefined,
                   cuenta_hasta: cHasta || undefined, centro_costo_id: centro || undefined }
  const { data, isLoading, error } = useQuery<{ tabla: TablaReporte }>({
    queryKey: ['erp-balance-tercero', params],
    queryFn: () => apiClient.get('/erp/contabilidad/balance-tercero', { params }).then(r => r.data),
    enabled: empresaId != null && !!hasta,
  })
  return (
    <Box>
      <Barra url="/erp/contabilidad/balance-tercero" params={params} listo={!!data}>
        <Fecha label="Desde" valor={desde} cambiar={setDesde} />
        <Fecha label="Hasta" valor={hasta} cambiar={setHasta} />
        <RangoCuentas desde={cDesde} hasta={cHasta} cambiarDesde={setCDesde} cambiarHasta={setCHasta} />
        <SelectorCentro valor={centro} cambiar={setCentro} />
      </Barra>
      {error && <Alert severity="error" sx={{ mb: 2 }}>{mensajeDeError(error)}</Alert>}
      {isLoading ? <Cargando /> : data && <VistaTabla tabla={data.tabla} />}
    </Box>
  )
}

export function ReporteMovimientosTercero({ empresaId }: { empresaId: number | null }) {
  const [cuenta, setCuenta] = useState<CuentaSimple | null>(null)
  const [desde, setDesde] = useState(inicioAnio())
  const [hasta, setHasta] = useState(hoy())
  const { data: cuentas = [] } = useQuery<CuentaSimple[]>({
    queryKey: ['erp-cuentas'],
    queryFn: () => apiClient.get('/erp/contabilidad/cuentas').then(r => r.data),
    staleTime: 5 * 60 * 1000,
  })
  const deMovimiento = cuentas.filter(c => c.acepta_movimientos !== false
    && (c.empresa_id == null || c.empresa_id === empresaId))
  const params = { empresa_id: empresaId, cuenta_id: cuenta?.id, desde, hasta }
  const { data, isLoading, error } = useQuery<{ tabla: TablaReporte }>({
    queryKey: ['erp-movimientos-tercero', params],
    queryFn: () => apiClient.get('/erp/contabilidad/movimientos-tercero', { params }).then(r => r.data),
    enabled: empresaId != null && !!cuenta,
  })
  return (
    <Box>
      <Barra url="/erp/contabilidad/movimientos-tercero" params={params} listo={!!data}>
        <Autocomplete size="small" sx={{ width: 320 }} options={deMovimiento} value={cuenta}
                      getOptionLabel={c => `${c.codigo} · ${c.nombre}`} isOptionEqualToValue={(a, b) => a.id === b.id}
                      onChange={(_, c) => setCuenta(c)}
                      renderInput={p => <TextField {...p} label="Cuenta *" placeholder="Código o nombre" />} />
        <Fecha label="Desde" valor={desde} cambiar={setDesde} />
        <Fecha label="Hasta" valor={hasta} cambiar={setHasta} />
      </Barra>
      {!cuenta && <Alert severity="info">Elija la cuenta: los movimientos se agrupan por tercero dentro de una cuenta.</Alert>}
      {error && <Alert severity="error" sx={{ mb: 2 }}>{mensajeDeError(error)}</Alert>}
      {cuenta && (isLoading ? <Cargando /> : data && <VistaTabla tabla={data.tabla} />)}
    </Box>
  )
}

// ─── Pendiente ────────────────────────────────────────────────────────────────

export function ReportePendiente({ titulo, detalle }: { titulo: string; detalle: string }) {
  return (
    <Box sx={{ py: 6, textAlign: 'center' }}>
      <Description sx={{ fontSize: 40, color: '#CBD5E1', mb: 1 }} />
      <Typography fontWeight={700} color="text.secondary">{titulo}</Typography>
      <Typography variant="body2" color="text.secondary">{detalle}</Typography>
    </Box>
  )
}
