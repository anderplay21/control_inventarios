/**
 * Detalle de una factura de proveedor en Cuentas por pagar: sus pagos (cada uno
 * con su comprobante de egreso), las retenciones ya practicadas en anticipos
 * aplicados, y las acciones «Aplicar anticipo» y «Desaplicar».
 *
 * Las reglas (montos máximos, proveedor, moneda) las decide el servidor; aquí
 * solo se muestra lo que él responde y, si rechaza, su motivo.
 */
import React, { useState } from 'react'
import {
  Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, FormControl,
  InputLabel, LinearProgress, MenuItem, Select, Table, TableBody, TableCell, TableHead, TableRow,
  TextField, Typography,
} from '@mui/material'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import toast from 'react-hot-toast'
import { apiClient } from '@/api/client'
import { COLOR_MODULO, VAR } from '@/config/marca'
import { mensajeDeError } from '@/utils/errorApi'

const plata = (v: number | string | null | undefined, moneda = 'COP') =>
  new Intl.NumberFormat('es-CO', { style: 'currency', currency: moneda || 'COP', minimumFractionDigits: 2 })
    .format(Number(v ?? 0))
const hoyISO = () => new Date().toISOString().slice(0, 10)

interface PagoDeFactura {
  pago_id: number; fecha: string; monto: string; estado: string; origen: string
  egreso_id?: number | null; egreso_numero?: string | null; cuenta_bancaria?: string | null
}
interface Detalle {
  id: number; numero_proveedor: string; proveedor_nombre: string; proveedor_nit?: string | null
  fecha: string; fecha_vencimiento: string; total: string; retenciones: string; neto_pagar: string
  saldo: string; moneda: string; estado: string; concepto?: string | null
  pagos: PagoDeFactura[]
  retenciones_anticipo: { egreso_numero: string; tipo: string; concepto?: string | null; valor: string; asumida: boolean }[]
  saldo_por_legalizar: Record<string, string>
  anticipos_por_aplicar: { egreso_id: number; numero: string; fecha: string; saldo_por_aplicar: string }[]
}

const NOMBRE_RETENCION: Record<string, string> = {
  RETEFUENTE: 'Retención en la fuente', RETEIVA: 'Retención de IVA', RETEICA: 'Retención de ICA',
}
const ORIGEN: Record<string, string> = { EGRESO: 'Egreso', ANTICIPO: 'Anticipo aplicado', RECIBO: 'Pago' }

export function DetalleFacturaProveedor({ id, onClose }: { id: number; onClose: () => void }) {
  const qc = useQueryClient()
  const navegar = useNavigate()
  const [aplicar, setAplicar] = useState(false)
  const [anticipo, setAnticipo] = useState<number | ''>('')
  const [monto, setMonto] = useState('')
  const [fecha, setFecha] = useState(hoyISO())
  const [desaplicar, setDesaplicar] = useState<PagoDeFactura | null>(null)
  const [motivo, setMotivo] = useState('')

  const det = useQuery({ queryKey: ['erp-cxp-factura', id],
    queryFn: () => apiClient.get(`/erp/cxp/facturas/${id}`).then(r => r.data as Detalle) })
  const d = det.data
  const mon = d?.moneda ?? 'COP'
  const refrescar = () => {
    qc.invalidateQueries({ queryKey: ['erp-cxp-factura', id] })
    qc.invalidateQueries({ queryKey: ['erp-cxp-facturas'] })
    qc.invalidateQueries({ queryKey: ['erp-cxp-resumen'] })
    qc.invalidateQueries({ queryKey: ['gastos-pagos'] })
  }
  const mutAplicar = useMutation({
    mutationFn: () => apiClient.post(`/erp/cxp/facturas/${id}/anticipos`, { egreso_id: anticipo, monto, fecha }),
    onSuccess: () => { toast.success('Anticipo aplicado'); setAplicar(false); setAnticipo(''); setMonto(''); refrescar() },
    onError: e => toast.error(mensajeDeError(e, 'No se pudo aplicar el anticipo')),
  })
  const mutDesaplicar = useMutation({
    mutationFn: (pagoId: number) => apiClient.post(`/erp/cxp/facturas/${id}/anticipos/${pagoId}/desaplicar`, { motivo }),
    onSuccess: () => { toast.success('Anticipo desaplicado'); setDesaplicar(null); setMotivo(''); refrescar() },
    onError: e => toast.error(mensajeDeError(e, 'No se pudo desaplicar el anticipo')),
  })

  const elegido = d?.anticipos_por_aplicar.find(a => a.egreso_id === anticipo)
  const maximo = elegido ? Math.min(Number(elegido.saldo_por_aplicar), Number(d?.saldo ?? 0)) : 0
  const conSaldo = !!d && Number(d.saldo) > 0 && !['ANULADA', 'CASTIGADA'].includes(d.estado)
  const irAEgreso = (egresoId: number) => navegar(`/erp/gastos/pagos?egreso=${egresoId}`)

  return (
    <Dialog open onClose={onClose} maxWidth="md" fullWidth aria-labelledby="titulo-factura-proveedor">
      <DialogTitle id="titulo-factura-proveedor" sx={{ fontWeight: 700, color: COLOR_MODULO }}>
        Factura {d?.numero_proveedor ?? ''}
      </DialogTitle>
      <DialogContent dividers>
        {det.isError && <Alert severity="error">{mensajeDeError(det.error, 'No se pudo cargar la factura')}</Alert>}
        {!d ? (!det.isError && <LinearProgress />) : (
          <Box>
            <Typography variant="body2" sx={{ color: VAR.textoSecundario, mb: 2 }}>
              {d.proveedor_nombre}{d.proveedor_nit ? ` · ${d.proveedor_nit}` : ''} · {d.fecha} · vence {d.fecha_vencimiento}
            </Typography>
            <Box sx={{ display: 'flex', gap: 3, flexWrap: 'wrap', mb: 2 }}>
              {([['Total', d.total], ['Retenciones', d.retenciones], ['Neto a pagar', d.neto_pagar], ['Saldo', d.saldo]] as const).map(([t, v]) => (
                <Box key={t}><Typography variant="caption" sx={{ color: VAR.textoSecundario }}>{t}</Typography>
                  <Typography variant="body2" sx={{ fontWeight: t === 'Saldo' ? 700 : 400 }}>{plata(v, mon)}</Typography></Box>
              ))}
            </Box>

            {Object.keys(d.saldo_por_legalizar).length > 0 && (
              <Alert severity="info" sx={{ mb: 2 }} action={conSaldo && d.anticipos_por_aplicar.length > 0 && (
                <Button size="small" onClick={() => setAplicar(true)} data-prueba="aplicar-anticipo">Aplicar anticipo</Button>)}>
                El proveedor tiene anticipos por legalizar: {Object.entries(d.saldo_por_legalizar).map(([m, v]) => plata(v, m)).join(' · ')}
              </Alert>
            )}

            <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 0.5 }}>Pagos</Typography>
            {d.pagos.length === 0 ? <Typography variant="body2" sx={{ color: VAR.textoSecundario }}>Sin pagos.</Typography> : (
              <Table size="small">
                <TableHead><TableRow>
                  <TableCell>Fecha</TableCell><TableCell>Comprobante</TableCell><TableCell>Origen</TableCell>
                  <TableCell>Cuenta</TableCell><TableCell align="right">Monto</TableCell><TableCell />
                </TableRow></TableHead>
                <TableBody>{d.pagos.map(p => (
                  <TableRow key={p.pago_id} sx={{ textDecoration: p.estado === 'ANULADO' ? 'line-through' : undefined }}>
                    <TableCell>{p.fecha}</TableCell>
                    <TableCell>{p.egreso_id ? (
                      <Box component="a" href={`/erp/gastos/pagos?egreso=${p.egreso_id}`} sx={{ color: COLOR_MODULO, fontWeight: 600 }}
                        onClick={(e: React.MouseEvent) => { e.preventDefault(); irAEgreso(p.egreso_id!) }}>{p.egreso_numero}</Box>
                    ) : p.egreso_numero}</TableCell>
                    <TableCell>{ORIGEN[p.origen] ?? p.origen}{p.estado === 'ANULADO' ? ' (anulado)' : ''}</TableCell>
                    <TableCell>{p.cuenta_bancaria ?? '—'}</TableCell>
                    <TableCell align="right">{plata(p.monto, mon)}</TableCell>
                    <TableCell>{p.origen === 'ANTICIPO' && p.estado === 'PROCESADO' && !['ANULADA', 'CASTIGADA'].includes(d.estado) && (
                      <Button size="small" color="warning" onClick={() => setDesaplicar(p)}>Desaplicar</Button>)}</TableCell>
                  </TableRow>))}
                </TableBody>
              </Table>
            )}

            {d.retenciones_anticipo.length > 0 && (
              <Box sx={{ mt: 2 }}>
                <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 0.5 }}>Retenciones practicadas en anticipos</Typography>
                <Typography variant="caption" sx={{ color: VAR.textoSecundario, display: 'block', mb: 0.5 }}>
                  Ya se contabilizaron al entregar el anticipo: no se deben practicar otra vez al causar la factura.
                </Typography>
                {d.retenciones_anticipo.map((r, i) => (
                  <Typography key={i} variant="body2">
                    {r.egreso_numero} · {NOMBRE_RETENCION[r.tipo] ?? r.tipo}{r.concepto ? ` · ${r.concepto}` : ''} · {plata(r.valor, mon)}
                    {r.asumida && <Chip size="small" label="Asumida" sx={{ ml: 1 }} />}
                  </Typography>
                ))}
              </Box>
            )}
          </Box>
        )}
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Cerrar</Button></DialogActions>

      {d && aplicar && (
        <Dialog open onClose={() => setAplicar(false)} maxWidth="xs" fullWidth aria-labelledby="titulo-aplicar">
          <DialogTitle id="titulo-aplicar">Aplicar anticipo a {d.numero_proveedor}</DialogTitle>
          <DialogContent>
            <FormControl fullWidth size="small" sx={{ mt: 1, mb: 2 }}>
              <InputLabel id="campo-anticipo">Anticipo</InputLabel>
              <Select labelId="campo-anticipo" label="Anticipo" value={anticipo}
                onChange={e => { const v = e.target.value as number; setAnticipo(v)
                  const a = d.anticipos_por_aplicar.find(x => x.egreso_id === v)
                  if (a) setMonto(String(Math.min(Number(a.saldo_por_aplicar), Number(d.saldo)))) }}>
                {d.anticipos_por_aplicar.map(a => (
                  <MenuItem key={a.egreso_id} value={a.egreso_id}>{a.numero} · {a.fecha} · {plata(a.saldo_por_aplicar, mon)}</MenuItem>
                ))}
              </Select>
            </FormControl>
            <TextField fullWidth size="small" type="number" label="Valor a aplicar" value={monto} sx={{ mb: 2 }}
              onChange={e => setMonto(e.target.value)} error={!!elegido && Number(monto) > maximo}
              helperText={elegido ? `Máximo ${plata(maximo, mon)}` : ''} inputProps={{ 'data-prueba': 'monto-anticipo' }} />
            <TextField fullWidth size="small" type="date" label="Fecha" InputLabelProps={{ shrink: true }}
              value={fecha} onChange={e => setFecha(e.target.value)} />
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setAplicar(false)}>Cancelar</Button>
            <Button variant="contained" disabled={!anticipo || !(Number(monto) > 0) || Number(monto) > maximo || mutAplicar.isPending}
              onClick={() => mutAplicar.mutate()}>Aplicar</Button>
          </DialogActions>
        </Dialog>
      )}

      {desaplicar && (
        <Dialog open onClose={() => setDesaplicar(null)} maxWidth="xs" fullWidth aria-labelledby="titulo-desaplicar">
          <DialogTitle id="titulo-desaplicar">Desaplicar el anticipo {desaplicar.egreso_numero}</DialogTitle>
          <DialogContent>
            <Alert severity="warning" sx={{ mb: 2 }}>
              Se reversa el asiento de la aplicación y {plata(desaplicar.monto, mon)} vuelven al anticipo y al saldo de la factura.
            </Alert>
            <TextField fullWidth multiline minRows={2} required label="Motivo" value={motivo} onChange={e => setMotivo(e.target.value)} />
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setDesaplicar(null)}>Cancelar</Button>
            <Button variant="contained" color="warning" disabled={!motivo.trim() || mutDesaplicar.isPending}
              onClick={() => mutDesaplicar.mutate(desaplicar.pago_id)}>Desaplicar</Button>
          </DialogActions>
        </Dialog>
      )}
    </Dialog>
  )
}
