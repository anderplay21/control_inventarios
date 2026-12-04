import React, { useState } from 'react'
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
  MenuItem,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from '@mui/material'
import { CheckCircle, Link as LinkIcon, LinkOff } from '@mui/icons-material'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { tmsApi } from '@/api/tms'
import { COLOR_MODULO } from '@/config/marca'

interface Props {
  open: boolean
  onClose: () => void
}

/**
 * Emparejamiento asistido Vehículo TMS ↔ Activo GA (EAM).
 * Propone coincidencias por placa normalizada; NUNCA vincula automáticamente sin confirmación humana.
 */
export const EmparejamientoGADialog: React.FC<Props> = ({ open, onClose }) => {
  const qc = useQueryClient()
  const [seleccionManual, setSeleccionManual] = useState<Record<number, string>>({})

  const { data, isLoading } = useQuery({
    queryKey: ['tms-emparejamiento-ga'],
    queryFn: () => tmsApi.emparejamientoGA(),
    enabled: open,
  })

  const mutVincular = useMutation({
    mutationFn: ({ vehiculoId, activoId }: { vehiculoId: number; activoId: number | null }) =>
      tmsApi.vincularVehiculoGA(vehiculoId, activoId),
    onSuccess: (_, vars) => {
      toast.success(vars.activoId ? 'Vínculo confirmado con GA' : 'Vínculo con GA eliminado')
      qc.invalidateQueries({ queryKey: ['tms-emparejamiento-ga'] })
      qc.invalidateQueries({ queryKey: ['tms-360'] })
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || 'No se pudo actualizar el vínculo'),
  })

  const activos = data?.activos_disponibles ?? []
  const items = data?.items ?? []

  return (
    <Dialog open={open} onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>Emparejamiento asistido con GA (Mantenimiento / EAM)</DialogTitle>
      <DialogContent dividers>
        <Alert severity="info" sx={{ mb: 2 }}>
          El sistema propone coincidencias por placa normalizada entre <b>TMS</b> y <b>GA (EAM)</b>, pero
          <b> nunca empareja de forma automática</b>. Revisa y confirma cada vínculo manualmente.
        </Alert>

        {isLoading ? (
          <Box textAlign="center" py={4}><CircularProgress /></Box>
        ) : (
          <>
            <Stack direction="row" spacing={1} mb={2}>
              <Chip size="small" label={`Vehículos TMS: ${data?.total_vehiculos ?? 0}`} />
              <Chip size="small" color="success" label={`Vinculados: ${data?.vinculados ?? 0}`} />
              <Chip size="small" color="warning" label={`Con sugerencia por placa: ${data?.con_sugerencia ?? 0}`} />
            </Stack>

            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Vehículo TMS</TableCell>
                  <TableCell>Estado vínculo</TableCell>
                  <TableCell>Activo en GA (EAM)</TableCell>
                  <TableCell align="right">Acción</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {items.map((it) => {
                  const selId = seleccionManual[it.vehiculo_id] ?? (it.activo_sugerido ? String(it.activo_sugerido.id) : '')
                  return (
                    <TableRow key={it.vehiculo_id} hover>
                      <TableCell>
                        <Typography variant="body2" fontWeight={700}>{it.placa}</Typography>
                        <Typography variant="caption" color="text.secondary">
                          {[it.marca, it.modelo].filter(Boolean).join(' ') || it.tipo_vehiculo || '—'}
                        </Typography>
                      </TableCell>
                      <TableCell>
                        {it.activo_actual ? (
                          <Chip size="small" icon={<CheckCircle fontSize="small" />} color="success" label="Vinculado" />
                        ) : it.activo_sugerido ? (
                          <Chip size="small" color="warning" variant="outlined" label="Sugerido por placa" />
                        ) : (
                          <Chip size="small" variant="outlined" label="Sin vínculo" />
                        )}
                      </TableCell>
                      <TableCell>
                        {it.activo_actual ? (
                          <Typography variant="body2">
                            <b>{it.activo_actual.codigo}</b> · {it.activo_actual.nombre} ({it.activo_actual.placa || '—'})
                          </Typography>
                        ) : (
                          <TextField
                            select
                            size="small"
                            fullWidth
                            value={selId}
                            onChange={(e) => setSeleccionManual((p) => ({ ...p, [it.vehiculo_id]: e.target.value }))}
                            placeholder="Seleccionar activo GA"
                          >
                            <MenuItem value="">— Sin seleccionar —</MenuItem>
                            {activos.map((a) => (
                              <MenuItem key={a.id} value={String(a.id)}>
                                {a.placa ? `[${a.placa}] ` : ''}{a.codigo} · {a.nombre}
                              </MenuItem>
                            ))}
                          </TextField>
                        )}
                      </TableCell>
                      <TableCell align="right">
                        {it.activo_actual ? (
                          <Button
                            size="small"
                            color="inherit"
                            startIcon={<LinkOff fontSize="small" />}
                            disabled={mutVincular.isPending}
                            onClick={() => mutVincular.mutate({ vehiculoId: it.vehiculo_id, activoId: null })}
                          >
                            Desvincular
                          </Button>
                        ) : (
                          <Button
                            size="small"
                            variant="contained"
                            startIcon={<LinkIcon fontSize="small" />}
                            disabled={!selId || mutVincular.isPending}
                            onClick={() => mutVincular.mutate({ vehiculoId: it.vehiculo_id, activoId: Number(selId) })}
                            sx={{ bgcolor: COLOR_MODULO }}
                          >
                            Confirmar
                          </Button>
                        )}
                      </TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          </>
        )}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cerrar</Button>
      </DialogActions>
    </Dialog>
  )
}
