/**
 * Catálogos tributarios de la empresa:
 *
 * - Impuestos: los que gravan una línea (IVA, INC, ICUI, ICL…), con su tarifa,
 *   la marca de descontable y sus cuatro cuentas (ventas, compras y sus
 *   devoluciones). Las retenciones NO van acá.
 * - Retenciones: retención en la fuente por concepto, ReteIVA y ReteICA por
 *   municipio, con vigencia y tres cuentas (practicada, soportada y gasto por
 *   retención asumida). Una tarifa que cambia es una vigencia nueva: la
 *   anterior queda vigente hasta el día antes y no se edita.
 * - Configuración avanzada: varios impuestos por línea y retenciones asumidas.
 */
import React, { useState } from 'react'
import {
  Alert, Box, Button, Card, Chip, Dialog, DialogActions, DialogContent, DialogTitle,
  FormControl, FormControlLabel, InputLabel, MenuItem, Select, Skeleton, Stack, Switch,
  Table, TableBody, TableCell, TableHead, TableRow, TextField, Tooltip, Typography, alpha,
} from '@mui/material'
import { Add, Edit, History } from '@mui/icons-material'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { apiClient } from '@/api/client'
import { ERP_COLOR, mensajeDeError } from './nucleo'
import { CuentaPlan, SelectorCuenta, useCuentas } from './catalogo'

const hoy = () => new Date().toISOString().slice(0, 10)
const botonPrincipal = { textTransform: 'none', bgcolor: ERP_COLOR, '&:hover': { bgcolor: alpha(ERP_COLOR, 0.85) } }

// ─── Tipos ────────────────────────────────────────────────────────────────────

export interface ImpuestoCatalogo {
  id: number
  empresa_id?: number | null
  codigo: string
  nombre: string
  tipo?: string | null
  tipo_texto?: string | null
  porcentaje: number
  descontable: boolean
  cuenta_ventas_id?: number | null
  cuenta_compras_id?: number | null
  cuenta_dev_ventas_id?: number | null
  cuenta_dev_compras_id?: number | null
  codigo_dian?: string | null
  descripcion?: string | null
  activo: boolean
}

interface Retencion {
  id: number; impuesto: string; concepto: string; codigo_concepto?: string | null
  tarifa: number; por_mil: boolean; base_minima_uvt: number; base_minima_pesos: number
  vigente_desde: string; vigente_hasta?: string | null; codigo_municipio?: string | null
  excluye_autorretenedor: boolean; excluye_gran_contribuyente: boolean
  cuenta_practicada_id?: number | null; cuenta_practicada?: string | null
  cuenta_soportada_id?: number | null; cuenta_soportada?: string | null
  cuenta_asumida_id?: number | null; cuenta_asumida?: string | null
  descripcion?: string | null; activa: boolean
}

export const TIPOS_IMPUESTO = ['IVA', 'INC', 'ICUI', 'ICL', 'OTRO'] as const
const TIPOS_RETENCION = ['RETEFUENTE', 'RETEIVA', 'RETEICA'] as const
const NOMBRE_RETENCION: Record<string, string> = {
  RETEFUENTE: 'Retención en la fuente', RETEIVA: 'ReteIVA', RETEICA: 'ReteICA',
}
const COLOR_TIPO: Record<string, 'primary' | 'warning' | 'secondary' | 'info' | 'default'> = {
  IVA: 'primary', INC: 'warning', ICUI: 'secondary', ICL: 'info',
  RETEFUENTE: 'warning', RETEIVA: 'secondary', RETEICA: 'info',
}

/** El catálogo de impuestos de la empresa. */
export function useImpuestos(empresaId: number | null, incluirInactivos = false) {
  return useQuery<ImpuestoCatalogo[]>({
    queryKey: ['erp-tributacion-impuestos', empresaId, incluirInactivos],
    queryFn: () => apiClient.get('/erp/tributacion/impuestos', {
      params: { empresa_id: empresaId ?? undefined, incluir_inactivos: incluirInactivos },
    }).then(r => r.data),
  })
}

export interface ConfigTributaria {
  tributacion_multiples_impuestos: boolean
  tributacion_retenciones_asumidas: boolean
}

export function useConfigTributaria() {
  return useQuery<ConfigTributaria>({
    queryKey: ['erp-config-general'],
    queryFn: () => apiClient.get('/erp/config/general').then(r => r.data),
    staleTime: 60_000,
  })
}

const codigo = (cuentas: CuentaPlan[], id?: number | null) =>
  id ? (cuentas.find(c => c.id === id)?.codigo ?? `#${id}`) : '—'

/** La tarifa como se muestra: en ‰ para la ReteICA, en % para el resto. */
export const tarifaTexto = (tarifa: number, porMil?: boolean) =>
  porMil ? `${+(tarifa * 10).toFixed(4)} ‰` : `${+Number(tarifa).toFixed(4)} %`

// ─── Impuestos ────────────────────────────────────────────────────────────────

const VACIO_IMPUESTO = {
  codigo: '', nombre: '', tipo_texto: 'IVA', porcentaje: '', descontable: true,
  cuenta_ventas_id: null as number | null, cuenta_compras_id: null as number | null,
  cuenta_dev_ventas_id: null as number | null, cuenta_dev_compras_id: null as number | null,
  codigo_dian: '', activo: true,
}

export function PanelImpuestos({ empresaId }: { empresaId: number | null }) {
  const qc = useQueryClient()
  const cuentas = useCuentas(empresaId)
  const [verInactivos, setVerInactivos] = useState(false)
  const { data: impuestos = [], isLoading } = useImpuestos(empresaId, verInactivos)
  const [editando, setEditando] = useState<number | 'nuevo' | null>(null)
  const [f, setF] = useState({ ...VACIO_IMPUESTO })

  const guardar = useMutation({
    mutationFn: () => {
      const cuerpo = {
        nombre: f.nombre, porcentaje: Number(f.porcentaje), descontable: f.descontable,
        cuenta_ventas_id: f.cuenta_ventas_id, cuenta_compras_id: f.cuenta_compras_id,
        cuenta_dev_ventas_id: f.cuenta_dev_ventas_id, cuenta_dev_compras_id: f.cuenta_dev_compras_id,
        codigo_dian: f.codigo_dian || null,
      }
      return editando === 'nuevo'
        ? apiClient.post('/erp/tributacion/impuestos', {
            ...cuerpo, empresa_id: empresaId, codigo: f.codigo, tipo_texto: f.tipo_texto,
          })
        : apiClient.put(`/erp/tributacion/impuestos/${editando}`, { ...cuerpo, activo: f.activo })
    },
    onSuccess: () => {
      toast.success(editando === 'nuevo' ? 'Impuesto creado' : 'Impuesto actualizado')
      setEditando(null)
      qc.invalidateQueries({ queryKey: ['erp-tributacion-impuestos'] })
    },
    onError: (e: any) => toast.error(mensajeDeError(e)),
  })

  const abrir = (imp?: ImpuestoCatalogo) => {
    setF(imp ? {
      codigo: imp.codigo, nombre: imp.nombre, tipo_texto: imp.tipo_texto ?? 'IVA',
      porcentaje: String(imp.porcentaje), descontable: imp.descontable,
      cuenta_ventas_id: imp.cuenta_ventas_id ?? null, cuenta_compras_id: imp.cuenta_compras_id ?? null,
      cuenta_dev_ventas_id: imp.cuenta_dev_ventas_id ?? null,
      cuenta_dev_compras_id: imp.cuenta_dev_compras_id ?? null,
      codigo_dian: imp.codigo_dian ?? '', activo: imp.activo,
    } : { ...VACIO_IMPUESTO })
    setEditando(imp ? imp.id : 'nuevo')
  }

  if (empresaId == null) return null
  return (
    <>
      <Stack direction="row" spacing={2} alignItems="center" mb={2} flexWrap="wrap">
        <Typography variant="body2" color="text.secondary" sx={{ flex: 1, minWidth: 260 }}>
          Los impuestos que gravan las líneas de los documentos. Cada uno lleva sus
          cuentas: el asiento usa la de ventas, compras o devoluciones según el
          documento. Las retenciones se configuran en su propia pestaña.
        </Typography>
        <FormControlLabel
          control={<Switch size="small" checked={verInactivos}
                           onChange={e => setVerInactivos(e.target.checked)} />}
          label={<Typography variant="body2">Ver inactivos</Typography>} />
        <Button variant="contained" startIcon={<Add />} onClick={() => abrir()} sx={botonPrincipal}>
          Nuevo impuesto
        </Button>
      </Stack>

      <Card variant="outlined" sx={{ borderRadius: 2, overflowX: 'auto' }}>
        <Table size="small">
          <TableHead>
            <TableRow sx={{ bgcolor: alpha(ERP_COLOR, 0.04) }}>
              {['CÓDIGO', 'NOMBRE', 'TIPO', 'TARIFA', 'DESCONTABLE', 'VENTAS', 'COMPRAS',
                'DEV. VENTAS', 'DEV. COMPRAS', 'ESTADO', ''].map(t => (
                <TableCell key={t} sx={{ fontWeight: 700 }}
                           align={t === 'TARIFA' ? 'right' : 'left'}>{t}</TableCell>
              ))}
            </TableRow>
          </TableHead>
          <TableBody>
            {isLoading && [...Array(4)].map((_, i) => (
              <TableRow key={i}><TableCell colSpan={11}><Skeleton /></TableCell></TableRow>
            ))}
            {!isLoading && impuestos.length === 0 && (
              <TableRow><TableCell colSpan={11}>
                <Typography variant="body2" color="text.secondary" sx={{ py: 2 }}>
                  No hay impuestos. Créelos con «Nuevo impuesto».
                </Typography>
              </TableCell></TableRow>
            )}
            {impuestos.map(imp => (
              <TableRow key={imp.id} hover sx={{ opacity: imp.activo ? 1 : 0.55 }}>
                <TableCell sx={{ fontFamily: 'monospace', fontWeight: 700, color: ERP_COLOR }}>
                  {imp.codigo}
                </TableCell>
                <TableCell>{imp.nombre}</TableCell>
                <TableCell>
                  <Chip size="small" label={imp.tipo_texto ?? 'IVA'}
                        color={COLOR_TIPO[imp.tipo_texto ?? 'IVA'] ?? 'default'} />
                </TableCell>
                <TableCell align="right" sx={{ fontWeight: 700, fontVariantNumeric: 'tabular-nums' }}>
                  {tarifaTexto(imp.porcentaje)}
                </TableCell>
                <TableCell>{imp.descontable ? 'Sí' : 'No'}</TableCell>
                <TableCell sx={{ fontFamily: 'monospace' }}>{codigo(cuentas, imp.cuenta_ventas_id)}</TableCell>
                <TableCell sx={{ fontFamily: 'monospace' }}>{codigo(cuentas, imp.cuenta_compras_id)}</TableCell>
                <TableCell sx={{ fontFamily: 'monospace' }}>{codigo(cuentas, imp.cuenta_dev_ventas_id)}</TableCell>
                <TableCell sx={{ fontFamily: 'monospace' }}>{codigo(cuentas, imp.cuenta_dev_compras_id)}</TableCell>
                <TableCell>
                  <Chip size="small" label={imp.activo ? 'Activo' : 'Inactivo'}
                        color={imp.activo ? 'success' : 'default'} variant="outlined" />
                </TableCell>
                <TableCell align="right">
                  <Button size="small" startIcon={<Edit sx={{ fontSize: 14 }} />}
                          onClick={() => abrir(imp)} sx={{ textTransform: 'none' }}>
                    Editar
                  </Button>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>

      <Dialog open={editando != null} onClose={() => setEditando(null)} maxWidth="sm" fullWidth>
        <DialogTitle sx={{ fontWeight: 700 }}>
          {editando === 'nuevo' ? 'Nuevo impuesto' : `Editar impuesto ${f.codigo}`}
        </DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ pt: 1 }}>
            <Stack direction="row" spacing={2}>
              <TextField size="small" label="Código *" value={f.codigo} disabled={editando !== 'nuevo'}
                         onChange={e => setF({ ...f, codigo: e.target.value.toUpperCase() })}
                         sx={{ width: 160 }} inputProps={{ style: { fontFamily: 'monospace' } }} />
              <TextField size="small" fullWidth label="Nombre *" value={f.nombre}
                         onChange={e => setF({ ...f, nombre: e.target.value })} />
            </Stack>
            <Stack direction="row" spacing={2}>
              <FormControl size="small" sx={{ width: 160 }} disabled={editando !== 'nuevo'}>
                <InputLabel>Tipo *</InputLabel>
                <Select label="Tipo *" value={f.tipo_texto}
                        onChange={e => setF({ ...f, tipo_texto: String(e.target.value) })}>
                  {TIPOS_IMPUESTO.map(t => <MenuItem key={t} value={t}>{t}</MenuItem>)}
                </Select>
              </FormControl>
              <TextField size="small" type="number" label="Tarifa % *" value={f.porcentaje}
                         onChange={e => setF({ ...f, porcentaje: e.target.value })} sx={{ width: 140 }}
                         inputProps={{ min: 0, max: 100, step: 0.01 }} />
              <TextField size="small" label="Código DIAN" value={f.codigo_dian} sx={{ width: 140 }}
                         onChange={e => setF({ ...f, codigo_dian: e.target.value })}
                         helperText="01 IVA, 04 INC…" />
            </Stack>
            <FormControlLabel
              control={<Switch checked={f.descontable}
                               onChange={e => setF({ ...f, descontable: e.target.checked })} />}
              label={<Typography variant="body2">
                Descontable: en una compra va a su cuenta de impuesto descontable. Si no, se suma al
                costo o al gasto de la línea.
              </Typography>} />
            <Typography variant="subtitle2" sx={{ fontWeight: 700 }}>Cuentas</Typography>
            <Stack direction="row" spacing={2} flexWrap="wrap" useFlexGap>
              <SelectorCuenta cuentas={cuentas} valor={f.cuenta_ventas_id} label="Ventas"
                              cambiar={id => setF({ ...f, cuenta_ventas_id: id })} ancho={250} />
              <SelectorCuenta cuentas={cuentas} valor={f.cuenta_compras_id} label="Compras"
                              cambiar={id => setF({ ...f, cuenta_compras_id: id })} ancho={250} />
              <SelectorCuenta cuentas={cuentas} valor={f.cuenta_dev_ventas_id} label="Devoluciones en ventas"
                              cambiar={id => setF({ ...f, cuenta_dev_ventas_id: id })} ancho={250} />
              <SelectorCuenta cuentas={cuentas} valor={f.cuenta_dev_compras_id} label="Devoluciones en compras"
                              cambiar={id => setF({ ...f, cuenta_dev_compras_id: id })} ancho={250} />
            </Stack>
            {editando !== 'nuevo' && (
              <FormControlLabel
                control={<Switch checked={f.activo} onChange={e => setF({ ...f, activo: e.target.checked })} />}
                label={<Typography variant="body2">Activo</Typography>} />
            )}
            {editando !== 'nuevo' && (
              <Alert severity="info">
                Cambiar la tarifa no altera las facturas emitidas: cada una guarda su base, su tarifa y su valor.
              </Alert>
            )}
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setEditando(null)} sx={{ textTransform: 'none' }}>Cancelar</Button>
          <Button variant="contained" sx={botonPrincipal}
                  disabled={!f.codigo || !f.nombre || f.porcentaje === '' || guardar.isPending}
                  onClick={() => guardar.mutate()}>
            Guardar
          </Button>
        </DialogActions>
      </Dialog>
    </>
  )
}

// ─── Retenciones ──────────────────────────────────────────────────────────────

const VACIA_RETENCION = {
  impuesto: 'RETEFUENTE', concepto: '', codigo_concepto: '', tarifa: '', por_mil: false,
  base_minima_uvt: '0', vigente_desde: hoy(), codigo_municipio: '',
  excluye_autorretenedor: true, excluye_gran_contribuyente: false,
  cuenta_practicada_id: null as number | null, cuenta_soportada_id: null as number | null,
  cuenta_asumida_id: null as number | null,
}

export function PanelRetenciones({ empresaId }: { empresaId: number | null }) {
  const qc = useQueryClient()
  const cuentas = useCuentas(empresaId)
  const [historial, setHistorial] = useState(false)
  const [abierto, setAbierto] = useState<'nueva' | 'vigencia' | null>(null)
  const [f, setF] = useState({ ...VACIA_RETENCION })

  const { data: retenciones = [], isLoading } = useQuery<Retencion[]>({
    queryKey: ['erp-retenciones', empresaId, historial],
    queryFn: () => apiClient.get('/erp/tributacion/reglas', {
      params: { empresa_id: empresaId, vigentes: !historial, solo_retenciones: true },
    }).then(r => r.data),
    enabled: empresaId != null,
  })

  const crear = useMutation({
    mutationFn: () => apiClient.post('/erp/tributacion/reglas', {
      empresa_id: empresaId, impuesto: f.impuesto, concepto: f.concepto.trim(),
      codigo_concepto: f.codigo_concepto || null,
      // La ReteICA se digita en ‰; el cálculo usa %.
      tarifa: f.por_mil ? Number(f.tarifa) / 10 : Number(f.tarifa), por_mil: f.por_mil,
      base_minima_uvt: Number(f.base_minima_uvt || 0), vigente_desde: f.vigente_desde,
      codigo_municipio: f.codigo_municipio || null,
      excluye_autorretenedor: f.excluye_autorretenedor,
      excluye_gran_contribuyente: f.excluye_gran_contribuyente,
      cuenta_practicada_id: f.cuenta_practicada_id, cuenta_soportada_id: f.cuenta_soportada_id,
      cuenta_asumida_id: f.cuenta_asumida_id,
    }),
    onSuccess: (r: any) => {
      toast.success(r.data?.cerradas
        ? 'Vigencia creada. La anterior queda vigente hasta el día antes.'
        : 'Retención creada')
      setAbierto(null)
      qc.invalidateQueries({ queryKey: ['erp-retenciones'] })
      qc.invalidateQueries({ queryKey: ['erp-reglas-impuesto'] })
    },
    onError: (e: any) => toast.error(mensajeDeError(e)),
  })

  const nuevaVigencia = (r: Retencion) => {
    setF({
      impuesto: r.impuesto, concepto: r.concepto, codigo_concepto: r.codigo_concepto ?? '',
      tarifa: String(r.por_mil ? +(r.tarifa * 10).toFixed(4) : r.tarifa), por_mil: r.por_mil,
      base_minima_uvt: String(r.base_minima_uvt), vigente_desde: hoy(),
      codigo_municipio: r.codigo_municipio ?? '', excluye_autorretenedor: r.excluye_autorretenedor,
      excluye_gran_contribuyente: r.excluye_gran_contribuyente,
      cuenta_practicada_id: r.cuenta_practicada_id ?? null,
      cuenta_soportada_id: r.cuenta_soportada_id ?? null, cuenta_asumida_id: r.cuenta_asumida_id ?? null,
    })
    setAbierto('vigencia')
  }

  const esIca = f.impuesto === 'RETEICA'
  const valido = f.concepto.trim() && f.tarifa !== '' && f.vigente_desde && (!esIca || f.codigo_municipio)

  if (empresaId == null) return null
  return (
    <>
      <Stack direction="row" spacing={2} alignItems="center" mb={2} flexWrap="wrap">
        <Typography variant="body2" color="text.secondary" sx={{ flex: 1, minWidth: 260 }}>
          Retención en la fuente por concepto, ReteIVA y ReteICA por municipio. La
          cuenta <b>practicada</b> se usa cuando la empresa retiene (compras y pagos);
          la <b>soportada</b>, cuando a la empresa le retienen (ventas y recaudos).
          Cambiar una tarifa crea una vigencia nueva: la anterior no se edita.
        </Typography>
        <FormControlLabel
          control={<Switch size="small" checked={historial} onChange={e => setHistorial(e.target.checked)} />}
          label={<Typography variant="body2">Ver historial de vigencias</Typography>} />
        <Button variant="contained" startIcon={<Add />} sx={botonPrincipal}
                onClick={() => { setF({ ...VACIA_RETENCION, vigente_desde: hoy() }); setAbierto('nueva') }}>
          Nueva retención
        </Button>
      </Stack>

      <Card variant="outlined" sx={{ borderRadius: 2, overflowX: 'auto' }}>
        <Table size="small">
          <TableHead>
            <TableRow sx={{ bgcolor: alpha(ERP_COLOR, 0.04) }}>
              {['TIPO', 'CONCEPTO', 'TARIFA', 'BASE MÍNIMA', 'MUNICIPIO', 'VIGENCIA',
                'PRACTICADA', 'SOPORTADA', 'ASUMIDA', ''].map(t => (
                <TableCell key={t} sx={{ fontWeight: 700 }}
                           align={t === 'TARIFA' || t === 'BASE MÍNIMA' ? 'right' : 'left'}>{t}</TableCell>
              ))}
            </TableRow>
          </TableHead>
          <TableBody>
            {isLoading && [...Array(5)].map((_, i) => (
              <TableRow key={i}><TableCell colSpan={10}><Skeleton /></TableCell></TableRow>
            ))}
            {!isLoading && retenciones.length === 0 && (
              <TableRow><TableCell colSpan={10}>
                <Typography variant="body2" color="text.secondary" sx={{ py: 2 }}>
                  No hay retenciones configuradas.
                </Typography>
              </TableCell></TableRow>
            )}
            {retenciones.map(r => (
              <TableRow key={r.id} hover sx={{ opacity: r.activa && !r.vigente_hasta ? 1 : 0.6 }}>
                <TableCell>
                  <Chip size="small" label={NOMBRE_RETENCION[r.impuesto] ?? r.impuesto}
                        color={COLOR_TIPO[r.impuesto] ?? 'default'} />
                </TableCell>
                <TableCell>
                  <Tooltip title={r.descripcion ?? ''}>
                    <span>{r.concepto}</span>
                  </Tooltip>
                </TableCell>
                <TableCell align="right" sx={{ fontWeight: 700, fontVariantNumeric: 'tabular-nums' }}>
                  {tarifaTexto(r.tarifa, r.por_mil)}
                </TableCell>
                <TableCell align="right" sx={{ fontVariantNumeric: 'tabular-nums' }}>
                  {r.base_minima_uvt ? `${r.base_minima_uvt} UVT` : '—'}
                </TableCell>
                <TableCell>{r.codigo_municipio ?? '—'}</TableCell>
                <TableCell>
                  <Typography variant="caption">{r.vigente_desde} → {r.vigente_hasta ?? 'sin cierre'}</Typography>
                </TableCell>
                <TableCell sx={{ fontFamily: 'monospace' }}>{r.cuenta_practicada ?? '—'}</TableCell>
                <TableCell sx={{ fontFamily: 'monospace' }}>{r.cuenta_soportada ?? '—'}</TableCell>
                <TableCell sx={{ fontFamily: 'monospace' }}>{r.cuenta_asumida ?? '—'}</TableCell>
                <TableCell align="right">
                  {!r.vigente_hasta && (
                    <Button size="small" startIcon={<History sx={{ fontSize: 14 }} />}
                            onClick={() => nuevaVigencia(r)} sx={{ textTransform: 'none' }}>
                      Nueva vigencia
                    </Button>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>

      <Dialog open={abierto != null} onClose={() => setAbierto(null)} maxWidth="md" fullWidth>
        <DialogTitle sx={{ fontWeight: 700 }}>
          {abierto === 'vigencia' ? `Nueva vigencia · ${f.concepto}` : 'Nueva retención'}
        </DialogTitle>
        <DialogContent>
          {abierto === 'vigencia' && (
            <Alert severity="info" sx={{ mb: 2 }}>
              La vigencia actual queda hasta el día antes de la fecha que elija. Los documentos
              ya emitidos conservan la tarifa con que se calcularon.
            </Alert>
          )}
          <Stack spacing={2} sx={{ pt: 1 }}>
            <Stack direction="row" spacing={2}>
              <FormControl size="small" sx={{ width: 220 }} disabled={abierto === 'vigencia'}>
                <InputLabel>Tipo *</InputLabel>
                <Select label="Tipo *" value={f.impuesto}
                        onChange={e => {
                          const imp = String(e.target.value)
                          setF({ ...f, impuesto: imp, por_mil: imp === 'RETEICA' })
                        }}>
                  {TIPOS_RETENCION.map(t => <MenuItem key={t} value={t}>{NOMBRE_RETENCION[t]}</MenuItem>)}
                </Select>
              </FormControl>
              <TextField size="small" fullWidth label="Concepto *" value={f.concepto}
                         disabled={abierto === 'vigencia'}
                         onChange={e => setF({ ...f, concepto: e.target.value })} />
              <TextField size="small" label="Código F350" value={f.codigo_concepto} sx={{ width: 140 }}
                         onChange={e => setF({ ...f, codigo_concepto: e.target.value })} />
            </Stack>
            <Stack direction="row" spacing={2} alignItems="flex-start">
              <TextField size="small" type="number" label={`Tarifa ${f.por_mil ? '‰' : '%'} *`}
                         value={f.tarifa} sx={{ width: 150 }}
                         onChange={e => setF({ ...f, tarifa: e.target.value })}
                         helperText={f.por_mil && f.tarifa ? `= ${Number(f.tarifa) / 10} %` : ' '} />
              <TextField size="small" type="number" label="Base mínima (UVT)" value={f.base_minima_uvt}
                         sx={{ width: 170 }} onChange={e => setF({ ...f, base_minima_uvt: e.target.value })}
                         helperText="0 si no tiene mínimo" />
              <TextField size="small" type="date" label="Vigente desde *" InputLabelProps={{ shrink: true }}
                         value={f.vigente_desde} sx={{ width: 170 }}
                         onChange={e => setF({ ...f, vigente_desde: e.target.value })} />
              <TextField size="small" label={`Municipio${esIca ? ' *' : ''}`} value={f.codigo_municipio}
                         sx={{ width: 160 }} disabled={abierto === 'vigencia' && !!f.codigo_municipio}
                         onChange={e => setF({ ...f, codigo_municipio: e.target.value.replace(/\D/g, '') })}
                         helperText={esIca ? 'Código DANE, p. ej. 11001' : 'Solo ReteICA'} />
            </Stack>
            <Stack direction="row" spacing={2}>
              <FormControlLabel control={<Switch checked={f.por_mil}
                                                 onChange={e => setF({ ...f, por_mil: e.target.checked })} />}
                                label={<Typography variant="body2">Tarifa en por mil (‰)</Typography>} />
              <FormControlLabel control={<Switch checked={f.excluye_autorretenedor}
                                                 onChange={e => setF({ ...f, excluye_autorretenedor: e.target.checked })} />}
                                label={<Typography variant="body2">No aplicar a autorretenedores</Typography>} />
              <FormControlLabel control={<Switch checked={f.excluye_gran_contribuyente}
                                                 onChange={e => setF({ ...f, excluye_gran_contribuyente: e.target.checked })} />}
                                label={<Typography variant="body2">No aplicar a grandes contribuyentes</Typography>} />
            </Stack>
            <Typography variant="subtitle2" sx={{ fontWeight: 700 }}>Cuentas</Typography>
            <Stack direction="row" spacing={2} flexWrap="wrap" useFlexGap>
              <SelectorCuenta cuentas={cuentas} valor={f.cuenta_practicada_id} label="Practicada (pasivo)"
                              cambiar={id => setF({ ...f, cuenta_practicada_id: id })} ancho={260} />
              <SelectorCuenta cuentas={cuentas} valor={f.cuenta_soportada_id} label="Soportada (activo)"
                              cambiar={id => setF({ ...f, cuenta_soportada_id: id })} ancho={260} />
              <SelectorCuenta cuentas={cuentas} valor={f.cuenta_asumida_id} label="Gasto por retención asumida"
                              cambiar={id => setF({ ...f, cuenta_asumida_id: id })} ancho={260} />
            </Stack>
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setAbierto(null)} sx={{ textTransform: 'none' }}>Cancelar</Button>
          <Button variant="contained" sx={botonPrincipal} disabled={!valido || crear.isPending}
                  onClick={() => crear.mutate()}>
            {abierto === 'vigencia' ? 'Crear vigencia' : 'Crear retención'}
          </Button>
        </DialogActions>
      </Dialog>
    </>
  )
}

// ─── Configuración avanzada ───────────────────────────────────────────────────

export function PanelConfigAvanzada() {
  const qc = useQueryClient()
  const { data: cfg, isLoading } = useConfigTributaria()
  const cambiar = useMutation({
    mutationFn: (datos: Partial<ConfigTributaria>) => apiClient.put('/erp/config/general', datos),
    onSuccess: () => {
      toast.success('Configuración guardada')
      qc.invalidateQueries({ queryKey: ['erp-config-general'] })
    },
    onError: (e: any) => toast.error(mensajeDeError(e)),
  })
  if (isLoading || !cfg) return <Skeleton height={120} />
  return (
    <Stack spacing={2} sx={{ maxWidth: 720 }}>
      <Card variant="outlined" sx={{ p: 2, borderRadius: 2 }}>
        <FormControlLabel
          control={<Switch checked={!!cfg.tributacion_multiples_impuestos} disabled={cambiar.isPending}
                           onChange={e => cambiar.mutate({ tributacion_multiples_impuestos: e.target.checked })} />}
          label={<Box>
            <Typography sx={{ fontWeight: 700 }}>Varios impuestos por línea</Typography>
            <Typography variant="body2" color="text.secondary">
              Una línea de factura puede llevar más de un impuesto, por ejemplo IVA e ICUI en una
              bebida azucarada. Cada uno se calcula sobre la base de la línea y va a su cuenta.
            </Typography>
          </Box>} />
      </Card>
      <Card variant="outlined" sx={{ p: 2, borderRadius: 2 }}>
        <FormControlLabel
          control={<Switch checked={!!cfg.tributacion_retenciones_asumidas} disabled={cambiar.isPending}
                           onChange={e => cambiar.mutate({ tributacion_retenciones_asumidas: e.target.checked })} />}
          label={<Box>
            <Typography sx={{ fontWeight: 700 }}>Retenciones asumidas</Typography>
            <Typography variant="body2" color="text.secondary">
              En compras y pagos, una retención puede marcarse como asumida: la empresa la paga como
              gasto y no la descuenta al proveedor. Se reporta igual en el formulario 350 y en el
              certificado.
            </Typography>
          </Box>} />
      </Card>
    </Stack>
  )
}
