/**
 * Plan de cuentas, saldos iniciales y cuentas por defecto.
 *
 * - Acciones del catálogo: precargar el PUC completo, importar un catálogo
 *   propio (con vista previa: nada se escribe hasta aplicar) y exportarlo.
 * - Saldos iniciales: la carga de apertura a una fecha de corte.
 * - Cuentas por defecto: desde cuándo mandan las cuentas propias de ítems y
 *   terceros, las cuentas por ítem y la recontabilización de periodos abiertos.
 */
import React, { useMemo, useRef, useState } from 'react'
import {
  Alert, Autocomplete, Box, Button, Card, Chip, Dialog, DialogActions, DialogContent,
  DialogTitle, IconButton, Stack, Table, TableBody, TableCell, TableHead, TableRow,
  TextField, Tooltip, Typography, alpha,
} from '@mui/material'
import {
  Add, CloudDownload, CloudUpload, Delete, LibraryAdd, PlaylistAddCheck, Refresh,
} from '@mui/icons-material'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { apiClient } from '@/api/client'
import {
  ERP_COLOR, EmpresaERP, SelectorTercero, TerceroERP, mensajeDeError, pesos,
} from './nucleo'

// ─── Tipos y ayudantes ────────────────────────────────────────────────────────

export interface CuentaPlan {
  id: number
  codigo: string
  nombre: string
  empresa_id?: number | null
  acepta_movimientos?: boolean
  exige_tercero?: boolean
  activo?: boolean
}

export function useCuentas(empresaId: number | null) {
  const { data = [] } = useQuery<CuentaPlan[]>({
    queryKey: ['erp-cuentas'],
    queryFn: () => apiClient.get('/erp/contabilidad/cuentas').then(r => r.data),
  })
  return useMemo(() => data.filter(c => c.empresa_id == null || c.empresa_id === empresaId),
                 [data, empresaId])
}

/** Selector de cuentas de movimiento por código o nombre. */
export function SelectorCuenta({ cuentas, valor, cambiar, label, ancho }: {
  cuentas: CuentaPlan[]
  valor: number | null | undefined
  cambiar: (id: number | null) => void
  label?: string
  ancho?: number
}) {
  const opciones = cuentas.filter(c => c.acepta_movimientos !== false && c.activo !== false)
  return (
    <Autocomplete
      size="small"
      sx={{ width: ancho ?? 260 }}
      options={opciones}
      value={opciones.find(c => c.id === valor) ?? null}
      getOptionLabel={c => `${c.codigo} · ${c.nombre}`}
      isOptionEqualToValue={(a, b) => a.id === b.id}
      onChange={(_, c) => cambiar(c?.id ?? null)}
      renderInput={params => <TextField {...params} label={label} placeholder="Código o nombre" />}
    />
  )
}

async function descargar(url: string, params: object, nombre: string) {
  const r = await apiClient.get(url, { params, responseType: 'blob' })
  const enlace = document.createElement('a')
  enlace.href = URL.createObjectURL(r.data)
  enlace.download = nombre
  enlace.click()
  URL.revokeObjectURL(enlace.href)
}

const ACCION_COLOR: Record<string, 'success' | 'info' | 'default'> = {
  CREAR: 'success', ACTUALIZAR: 'info', SIN_CAMBIO: 'default',
}

// ─── Acciones del catálogo ────────────────────────────────────────────────────

interface FilaPrevia { fila: number; codigo: string; nombre: string; accion: string | null; errores: string[] }
interface Previa { filas: FilaPrevia[]; errores: number; crear: number; actualizar: number; sin_cambio: number }

export function AccionesCatalogo({ empresaId }: { empresaId: number | null }) {
  const qc = useQueryClient()
  const archivoRef = useRef<HTMLInputElement>(null)
  const [archivo, setArchivo] = useState<File | null>(null)
  const [previa, setPrevia] = useState<Previa | null>(null)

  const enviar = (modo: 'previa' | 'aplicar', f: File) => {
    const datos = new FormData()
    datos.append('archivo', f)
    return apiClient.post('/erp/contabilidad/catalogo/importar', datos, {
      params: { empresa_id: empresaId, modo },
      headers: { 'Content-Type': 'multipart/form-data' },
    }).then(r => r.data)
  }

  const verPrevia = useMutation({
    mutationFn: (f: File) => enviar('previa', f),
    onSuccess: (r: Previa) => setPrevia(r),
    onError: (e: any) => { toast.error(mensajeDeError(e, 'No se pudo leer el archivo')) },
  })
  const aplicar = useMutation({
    mutationFn: () => enviar('aplicar', archivo!),
    onSuccess: (r: Previa) => {
      toast.success(`Catálogo importado: ${r.crear} cuentas nuevas, ${r.actualizar} actualizadas`)
      qc.invalidateQueries({ queryKey: ['erp-cuentas'] })
      cerrar()
    },
    onError: (e: any) => {
      const d = e?.response?.data?.detail
      if (d?.filas) setPrevia(d)
      toast.error('El archivo tiene errores: no se aplicó ninguna fila')
    },
  })
  const precargar = useMutation({
    mutationFn: () => apiClient.post('/erp/contabilidad/sembrar', null,
                                     { params: { empresa_id: empresaId, nivel: 'completo' } }),
    onSuccess: (r: any) => {
      toast.success(`PUC completo: ${r.data.cuentas} cuentas agregadas`)
      qc.invalidateQueries({ queryKey: ['erp-cuentas'] })
    },
    onError: (e: any) => { toast.error(mensajeDeError(e, 'No se pudo precargar el PUC')) },
  })

  const cerrar = () => { setArchivo(null); setPrevia(null); if (archivoRef.current) archivoRef.current.value = '' }

  return (
    <>
      <Stack direction="row" spacing={1}>
        <Tooltip title="Agrega clases, grupos y cuentas de 4 dígitos del PUC (Decreto 2650). No modifica las cuentas existentes.">
          <span>
            <Button size="small" variant="outlined" startIcon={<LibraryAdd />}
                    disabled={!empresaId || precargar.isPending} onClick={() => precargar.mutate()}
                    sx={{ textTransform: 'none' }}>
              Precargar PUC completo
            </Button>
          </span>
        </Tooltip>
        <Button size="small" variant="outlined" startIcon={<CloudUpload />} disabled={!empresaId}
                onClick={() => archivoRef.current?.click()} sx={{ textTransform: 'none' }}>
          Importar
        </Button>
        <Button size="small" variant="outlined" startIcon={<CloudDownload />} disabled={!empresaId}
                onClick={() => descargar('/erp/contabilidad/catalogo/exportar', { empresa_id: empresaId },
                                         'plan_de_cuentas.xlsx').catch(e => toast.error(mensajeDeError(e)))}
                sx={{ textTransform: 'none' }}>
          Exportar
        </Button>
        <input ref={archivoRef} type="file" hidden accept=".csv,.xlsx"
               onChange={e => {
                 const f = e.target.files?.[0]
                 if (f) { setArchivo(f); verPrevia.mutate(f) }
               }} />
      </Stack>

      <Dialog open={!!previa} onClose={cerrar} maxWidth="lg" fullWidth>
        <DialogTitle sx={{ fontWeight: 700 }}>Importar catálogo · {archivo?.name}</DialogTitle>
        <DialogContent>
          {previa && (
            <>
              <Stack direction="row" spacing={1} sx={{ mb: 2 }}>
                <Chip color="success" label={`${previa.crear} nuevas`} />
                <Chip color="info" label={`${previa.actualizar} actualizadas`} />
                <Chip label={`${previa.sin_cambio} sin cambio`} />
                {previa.errores > 0 && <Chip color="error" label={`${previa.errores} con error`} />}
              </Stack>
              {previa.errores > 0 && (
                <Alert severity="error" sx={{ mb: 2 }}>
                  Corrija las filas marcadas y vuelva a cargar el archivo. Mientras haya un error
                  no se aplica ninguna fila.
                </Alert>
              )}
              <Box sx={{ maxHeight: 480, overflow: 'auto' }}>
                <Table size="small" stickyHeader>
                  <TableHead>
                    <TableRow>
                      <TableCell>FILA</TableCell><TableCell>CÓDIGO</TableCell>
                      <TableCell>NOMBRE</TableCell><TableCell>ACCIÓN</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {[...previa.filas].sort((a, b) => b.errores.length - a.errores.length || a.fila - b.fila)
                      .map(f => (
                        <TableRow key={f.fila}
                                  sx={{ bgcolor: f.errores.length ? alpha('#ef4444', 0.08) : undefined }}>
                          <TableCell>{f.fila}</TableCell>
                          <TableCell sx={{ fontVariantNumeric: 'tabular-nums' }}>{f.codigo}</TableCell>
                          <TableCell>{f.nombre}</TableCell>
                          <TableCell>
                            {f.errores.length
                              ? <Typography variant="caption" color="error">{f.errores.join(' ')}</Typography>
                              : <Chip size="small" label={f.accion} color={ACCION_COLOR[f.accion ?? ''] ?? 'default'} />}
                          </TableCell>
                        </TableRow>
                      ))}
                  </TableBody>
                </Table>
              </Box>
            </>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={cerrar} sx={{ textTransform: 'none' }}>Cancelar</Button>
          <Button variant="contained" disabled={!previa || previa.errores > 0 || aplicar.isPending}
                  onClick={() => aplicar.mutate()} sx={{ textTransform: 'none', bgcolor: ERP_COLOR }}>
            Aplicar
          </Button>
        </DialogActions>
      </Dialog>
    </>
  )
}

// ─── Saldos iniciales ─────────────────────────────────────────────────────────

interface LineaSaldo { cuenta_id: number | null; tercero: TerceroERP | null; debito: string; credito: string }
interface LineaPrevia { linea: number; cuenta: string; debito: number; credito: number; errores: string[] }
interface PreviaSaldos {
  lineas: LineaPrevia[]; total_debito: number; total_credito: number; diferencia: number
  errores: number; advertencias: string[]
}

const lineaSaldo = (): LineaSaldo => ({ cuenta_id: null, tercero: null, debito: '', credito: '' })

export function AsistenteSaldosIniciales({ empresaId }: { empresaId: number | null }) {
  const qc = useQueryClient()
  const cuentas = useCuentas(empresaId)
  const [corte, setCorte] = useState('')
  const [lineas, setLineas] = useState<LineaSaldo[]>([lineaSaldo(), lineaSaldo()])
  const [previa, setPrevia] = useState<PreviaSaldos | null>(null)
  const archivoRef = useRef<HTMLInputElement>(null)

  const { data: vigente } = useQuery<{ comprobante: any; lineas: any[] }>({
    queryKey: ['erp-saldos-iniciales', empresaId],
    queryFn: () => apiClient.get('/erp/contabilidad/saldos-iniciales', { params: { empresa_id: empresaId } })
      .then(r => r.data),
    enabled: empresaId != null,
  })

  const cuerpo = () => ({
    empresa_id: empresaId, fecha_corte: corte,
    lineas: lineas.filter(l => l.cuenta_id).map(l => ({
      cuenta_id: l.cuenta_id, tercero_id: l.tercero?.id ?? null,
      debito: l.debito || '0', credito: l.credito || '0',
    })),
  })
  const porGrilla = useMutation({
    mutationFn: (modo: 'previa' | 'aplicar') => apiClient
      .post('/erp/contabilidad/saldos-iniciales', cuerpo(), { params: { modo } }).then(r => ({ modo, r: r.data })),
    onSuccess: ({ modo, r }) => terminado(modo, r),
    onError: fallo,
  })
  const porArchivo = useMutation({
    mutationFn: ({ f, modo }: { f: File; modo: 'previa' | 'aplicar' }) => {
      const datos = new FormData()
      datos.append('archivo', f)
      return apiClient.post('/erp/contabilidad/saldos-iniciales/archivo', datos, {
        params: { empresa_id: empresaId, fecha_corte: corte, modo },
        headers: { 'Content-Type': 'multipart/form-data' },
      }).then(r => ({ modo, r: r.data }))
    },
    onSuccess: ({ modo, r }) => terminado(modo, r),
    onError: fallo,
  })
  const [archivo, setArchivo] = useState<File | null>(null)

  function terminado(modo: string, r: any) {
    setPrevia(r)
    if (modo === 'aplicar') {
      toast.success(`Saldos iniciales cargados: comprobante ${r.numero}`)
      qc.invalidateQueries({ queryKey: ['erp-saldos-iniciales'] })
      qc.invalidateQueries({ queryKey: ['erp-balance'] })
    }
  }
  function fallo(e: any) {
    const d = e?.response?.data?.detail
    if (d?.lineas) setPrevia(d)
    toast.error(mensajeDeError(e, 'No se pudo procesar la carga'))
  }

  const actualizar = (i: number, cambios: Partial<LineaSaldo>) =>
    setLineas(ls => ls.map((l, j) => (j === i ? { ...l, ...cambios } : l)))
  const errorDe = (i: number) => previa?.lineas.find(p => p.linea === i + 1)?.errores.join(' ')
  const procesar = (modo: 'previa' | 'aplicar') =>
    archivo ? porArchivo.mutate({ f: archivo, modo }) : porGrilla.mutate(modo)
  const ocupado = porGrilla.isPending || porArchivo.isPending

  return (
    <>
      {vigente?.comprobante && (
        <Alert severity="info" sx={{ mb: 2 }}>
          Saldos iniciales vigentes: comprobante {vigente.comprobante.numero} al {vigente.comprobante.fecha_corte},
          por {pesos(vigente.comprobante.total_debito)}. Una nueva carga los reemplaza mientras no haya
          comprobantes contabilizados después del corte.
        </Alert>
      )}
      <Stack direction="row" spacing={2} alignItems="center" sx={{ mb: 2 }} flexWrap="wrap">
        <TextField size="small" type="date" label="Fecha de corte *" value={corte}
                   onChange={e => setCorte(e.target.value)} InputLabelProps={{ shrink: true }}
                   helperText="Último día antes de operar en el sistema" />
        <Button size="small" variant="outlined" startIcon={<CloudUpload />}
                onClick={() => archivoRef.current?.click()} sx={{ textTransform: 'none' }}>
          {archivo ? archivo.name : 'Cargar desde archivo'}
        </Button>
        {archivo && <Button size="small" onClick={() => { setArchivo(null); setPrevia(null) }}
                            sx={{ textTransform: 'none' }}>Usar la grilla</Button>}
        <input ref={archivoRef} type="file" hidden accept=".csv,.xlsx"
               onChange={e => { const f = e.target.files?.[0]; if (f) { setArchivo(f); setPrevia(null) } }} />
        <Typography variant="caption" color="text.secondary">
          Columnas del archivo: cuenta, tercero, centro_costo, debito, credito
        </Typography>
      </Stack>

      {!archivo && (
        <Card variant="outlined" sx={{ borderRadius: 2, mb: 2, overflowX: 'auto' }}>
          <Table size="small">
            <TableHead>
              <TableRow sx={{ bgcolor: alpha(ERP_COLOR, 0.04) }}>
                <TableCell>CUENTA</TableCell><TableCell>TERCERO</TableCell>
                <TableCell align="right">DÉBITO</TableCell><TableCell align="right">CRÉDITO</TableCell>
                <TableCell />
              </TableRow>
            </TableHead>
            <TableBody>
              {lineas.map((l, i) => {
                const cuenta = cuentas.find(c => c.id === l.cuenta_id)
                return (
                  <TableRow key={i}>
                    <TableCell sx={{ verticalAlign: 'top' }}>
                      <SelectorCuenta cuentas={cuentas} valor={l.cuenta_id}
                                      cambiar={id => actualizar(i, { cuenta_id: id })} />
                      {errorDe(i) && <Typography variant="caption" color="error" display="block">{errorDe(i)}</Typography>}
                    </TableCell>
                    <TableCell sx={{ verticalAlign: 'top' }}>
                      <SelectorTercero empresaId={empresaId} valor={l.tercero} ancho={240}
                                       requerido={!!cuenta?.exige_tercero}
                                       cambiar={t => actualizar(i, { tercero: t })} />
                    </TableCell>
                    <TableCell align="right" sx={{ verticalAlign: 'top' }}>
                      <TextField size="small" type="number" value={l.debito} sx={{ width: 150 }}
                                 onChange={e => actualizar(i, { debito: e.target.value })} />
                    </TableCell>
                    <TableCell align="right" sx={{ verticalAlign: 'top' }}>
                      <TextField size="small" type="number" value={l.credito} sx={{ width: 150 }}
                                 onChange={e => actualizar(i, { credito: e.target.value })} />
                    </TableCell>
                    <TableCell sx={{ verticalAlign: 'top' }}>
                      <IconButton size="small" onClick={() => setLineas(ls => ls.filter((_, j) => j !== i))}>
                        <Delete fontSize="small" />
                      </IconButton>
                    </TableCell>
                  </TableRow>
                )
              })}
              <TableRow>
                <TableCell colSpan={5}>
                  <Button size="small" startIcon={<Add />} onClick={() => setLineas(ls => [...ls, lineaSaldo()])}
                          sx={{ textTransform: 'none', color: ERP_COLOR }}>
                    Agregar línea
                  </Button>
                </TableCell>
              </TableRow>
            </TableBody>
          </Table>
        </Card>
      )}

      {previa && (
        <Box sx={{ mb: 2 }}>
          <Stack direction="row" spacing={3} sx={{ mb: 1 }}>
            <Typography variant="body2">Débitos: <b>{pesos(previa.total_debito)}</b></Typography>
            <Typography variant="body2">Créditos: <b>{pesos(previa.total_credito)}</b></Typography>
            <Typography variant="body2">Diferencia: <b>{pesos(Math.abs(previa.diferencia))}</b></Typography>
          </Stack>
          {previa.advertencias.map(a => <Alert key={a} severity="warning" sx={{ mb: 1 }}>{a}</Alert>)}
          {previa.errores > 0 && (
            <Alert severity="error">
              {previa.errores} línea(s) con error. {archivo
                ? previa.lineas.filter(l => l.errores.length).map(l => `Línea ${l.linea}: ${l.errores.join(' ')}`).join(' · ')
                : 'Están marcadas en la grilla.'}
            </Alert>
          )}
        </Box>
      )}

      <Stack direction="row" spacing={1}>
        <Button variant="outlined" startIcon={<PlaylistAddCheck />} disabled={!corte || ocupado}
                onClick={() => procesar('previa')} sx={{ textTransform: 'none' }}>
          Vista previa
        </Button>
        <Button variant="contained" disabled={!corte || ocupado || !previa || previa.errores > 0}
                onClick={() => procesar('aplicar')} sx={{ textTransform: 'none', bgcolor: ERP_COLOR }}>
          {vigente?.comprobante ? 'Recargar saldos' : 'Aplicar'}
        </Button>
      </Stack>
    </>
  )
}

// ─── Cuentas por defecto ──────────────────────────────────────────────────────

interface CuentaItem {
  id: number; modulo: string; referencia: string; descripcion?: string | null
  cuenta_ingreso_id?: number | null; cuenta_inventario_id?: number | null
  cuenta_costo_id?: number | null; cuenta_devolucion_id?: number | null
}
interface Cambio {
  comprobante_id: number; numero: string; fecha: string; papel: string
  cuenta_anterior: string; cuenta_nueva: string; origen: string; debito: number; credito: number
}
interface Recontabilizacion {
  cambios: Cambio[]; periodos_omitidos: string[]; comprobantes_revisados: number
  comprobantes_cambiados: number
}

const COLUMNAS_ITEM: [keyof CuentaItem, string][] = [
  ['cuenta_ingreso_id', 'Ingreso'], ['cuenta_inventario_id', 'Inventario'],
  ['cuenta_costo_id', 'Costo de venta'], ['cuenta_devolucion_id', 'Devolución'],
]

export function PanelCuentasPorDefecto({ empresaId, empresas }: {
  empresaId: number | null; empresas: (EmpresaERP & Record<string, any>)[]
}) {
  const qc = useQueryClient()
  const cuentas = useCuentas(empresaId)
  const empresa = empresas.find(e => e.id === empresaId)
  const [vigencia, setVigencia] = useState<string | null>(null)
  const valorVigencia = vigencia ?? empresa?.jerarquia_cuentas_desde ?? ''
  const [nuevo, setNuevo] = useState<Partial<CuentaItem>>({ modulo: 'ERP', referencia: '' })
  const [desde, setDesde] = useState('')
  const [recon, setRecon] = useState<Recontabilizacion | null>(null)

  const { data: items = [] } = useQuery<CuentaItem[]>({
    queryKey: ['erp-cuentas-item', empresaId],
    queryFn: () => apiClient.get('/erp/contabilidad/cuentas-item', { params: { empresa_id: empresaId } })
      .then(r => r.data),
    enabled: empresaId != null,
  })
  const codigo = (id?: number | null) => cuentas.find(c => c.id === id)?.codigo ?? '—'

  const guardarVigencia = useMutation({
    mutationFn: () => {
      const { id, activo, ...datos } = empresa as any
      return apiClient.put(`/erp/empresas/${empresaId}`,
                           { ...datos, jerarquia_cuentas_desde: valorVigencia || null })
    },
    onSuccess: () => {
      toast.success('Vigencia guardada')
      setVigencia(null)
      qc.invalidateQueries({ queryKey: ['erp-empresas'] })
    },
    onError: (e: any) => { toast.error(mensajeDeError(e)) },
  })
  const guardarItem = useMutation({
    mutationFn: () => apiClient.put('/erp/contabilidad/cuentas-item', { ...nuevo, empresa_id: empresaId }),
    onSuccess: () => {
      toast.success('Cuentas del ítem guardadas')
      setNuevo({ modulo: 'ERP', referencia: '' })
      qc.invalidateQueries({ queryKey: ['erp-cuentas-item'] })
    },
    onError: (e: any) => { toast.error(mensajeDeError(e)) },
  })
  const borrarItem = useMutation({
    mutationFn: (id: number) => apiClient.delete(`/erp/contabilidad/cuentas-item/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['erp-cuentas-item'] }),
  })
  const recontabilizar = useMutation({
    mutationFn: (modo: 'previa' | 'aplicar') => apiClient
      .post('/erp/contabilidad/recontabilizar', { empresa_id: empresaId, desde }, { params: { modo } })
      .then(r => ({ modo, r: r.data as Recontabilizacion })),
    onSuccess: ({ modo, r }) => {
      setRecon(r)
      if (modo === 'aplicar') {
        toast.success(`${r.comprobantes_cambiados} comprobantes recontabilizados`)
        qc.invalidateQueries({ queryKey: ['erp-balance'] })
      }
    },
    onError: (e: any) => { toast.error(mensajeDeError(e)) },
  })

  return (
    <Stack spacing={3}>
      <Card variant="outlined" sx={{ p: 2, borderRadius: 2 }}>
        <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 1 }}>Vigencia de las cuentas propias</Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
          Desde esta fecha, el motor usa primero la cuenta del ítem y la del tercero (CxC/CxP de su
          ficha) y solo después la parametrización general. Vacía: solo la parametrización.
        </Typography>
        <Stack direction="row" spacing={1} alignItems="center">
          <TextField size="small" type="date" label="Desde" value={valorVigencia}
                     onChange={e => setVigencia(e.target.value)} InputLabelProps={{ shrink: true }} />
          <Button variant="contained" disabled={!empresa || guardarVigencia.isPending}
                  onClick={() => guardarVigencia.mutate()} sx={{ textTransform: 'none', bgcolor: ERP_COLOR }}>
            Guardar
          </Button>
          {valorVigencia && (
            <Button onClick={() => setVigencia('')} sx={{ textTransform: 'none' }}>Quitar</Button>
          )}
        </Stack>
      </Card>

      <Card variant="outlined" sx={{ p: 2, borderRadius: 2 }}>
        <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 1 }}>Cuentas por ítem</Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
          Por módulo y referencia: «ERP» para la referencia de la factura de venta, «WMS» para el SKU.
        </Typography>
        <Box sx={{ overflowX: 'auto' }}>
          <Table size="small">
            <TableHead>
              <TableRow sx={{ bgcolor: alpha(ERP_COLOR, 0.04) }}>
                <TableCell>MÓDULO</TableCell><TableCell>REFERENCIA</TableCell>
                {COLUMNAS_ITEM.map(([, n]) => <TableCell key={n}>{n.toUpperCase()}</TableCell>)}
                <TableCell />
              </TableRow>
            </TableHead>
            <TableBody>
              {items.map(i => (
                <TableRow key={i.id} hover>
                  <TableCell>{i.modulo}</TableCell><TableCell>{i.referencia}</TableCell>
                  {COLUMNAS_ITEM.map(([k]) => <TableCell key={k}>{codigo(i[k] as number)}</TableCell>)}
                  <TableCell>
                    <IconButton size="small" onClick={() => borrarItem.mutate(i.id)}><Delete fontSize="small" /></IconButton>
                  </TableCell>
                </TableRow>
              ))}
              <TableRow>
                <TableCell>
                  <TextField size="small" sx={{ width: 90 }} value={nuevo.modulo ?? ''}
                             onChange={e => setNuevo({ ...nuevo, modulo: e.target.value.toUpperCase() })} />
                </TableCell>
                <TableCell>
                  <TextField size="small" sx={{ width: 150 }} placeholder="Referencia" value={nuevo.referencia ?? ''}
                             onChange={e => setNuevo({ ...nuevo, referencia: e.target.value })} />
                </TableCell>
                {COLUMNAS_ITEM.map(([k, n]) => (
                  <TableCell key={k}>
                    <SelectorCuenta cuentas={cuentas} valor={nuevo[k] as number | null} label={n} ancho={190}
                                    cambiar={id => setNuevo({ ...nuevo, [k]: id })} />
                  </TableCell>
                ))}
                <TableCell>
                  <Button size="small" variant="contained" disabled={!nuevo.modulo || !nuevo.referencia || guardarItem.isPending}
                          onClick={() => guardarItem.mutate()} sx={{ textTransform: 'none', bgcolor: ERP_COLOR }}>
                    Guardar
                  </Button>
                </TableCell>
              </TableRow>
            </TableBody>
          </Table>
        </Box>
      </Card>

      <Card variant="outlined" sx={{ p: 2, borderRadius: 2 }}>
        <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 1 }}>Recontabilizar periodos abiertos</Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
          Vuelve a elegir la cuenta de los asientos automáticos según la configuración actual. Solo
          periodos abiertos; los importes no cambian y las cuentas elegidas a mano no se tocan.
        </Typography>
        <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 2 }}>
          <TextField size="small" type="date" label="Desde" value={desde}
                     onChange={e => { setDesde(e.target.value); setRecon(null) }} InputLabelProps={{ shrink: true }} />
          <Button variant="outlined" startIcon={<Refresh />} disabled={!desde || recontabilizar.isPending}
                  onClick={() => recontabilizar.mutate('previa')} sx={{ textTransform: 'none' }}>
            Vista previa
          </Button>
          <Button variant="contained" disabled={!recon || !recon.cambios.length || recontabilizar.isPending}
                  onClick={() => recontabilizar.mutate('aplicar')} sx={{ textTransform: 'none', bgcolor: ERP_COLOR }}>
            Aplicar
          </Button>
        </Stack>
        {recon && (
          <>
            {recon.periodos_omitidos.length > 0 && (
              <Alert severity="info" sx={{ mb: 1 }}>
                Periodos cerrados omitidos: {recon.periodos_omitidos.join(', ')}
              </Alert>
            )}
            <Typography variant="body2" sx={{ mb: 1 }}>
              {recon.comprobantes_revisados} comprobantes revisados · {recon.cambios.length} líneas cambian
            </Typography>
            {recon.cambios.length > 0 && (
              <Box sx={{ maxHeight: 360, overflow: 'auto' }}>
                <Table size="small" stickyHeader>
                  <TableHead>
                    <TableRow>
                      <TableCell>COMPROBANTE</TableCell><TableCell>FECHA</TableCell><TableCell>PAPEL</TableCell>
                      <TableCell>CUENTA ANTERIOR</TableCell><TableCell>CUENTA NUEVA</TableCell>
                      <TableCell align="right">IMPORTE</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {recon.cambios.map((c, i) => (
                      <TableRow key={i}>
                        <TableCell>{c.numero}</TableCell><TableCell>{c.fecha}</TableCell><TableCell>{c.papel}</TableCell>
                        <TableCell>{c.cuenta_anterior}</TableCell>
                        <TableCell><b>{c.cuenta_nueva}</b> <Chip size="small" label={c.origen} /></TableCell>
                        <TableCell align="right">{pesos(c.debito || c.credito)}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </Box>
            )}
          </>
        )}
      </Card>
    </Stack>
  )
}
