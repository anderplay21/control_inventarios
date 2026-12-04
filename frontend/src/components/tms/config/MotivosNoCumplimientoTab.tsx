import React, { useState } from 'react'
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  MenuItem,
  Paper,
  Stack,
  Switch,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from '@mui/material'
import { Add } from '@mui/icons-material'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { tmsApi, type MotivoNoCumplimientoTMS } from '@/api/tms'
import { COLOR_MODULO } from '@/config/marca'

/**
 * Catálogo configurable de motivos de no cumplimiento (Fase 5).
 * Se usa al cerrar entregas parciales o fallidas desde Seguimiento o Vista 360.
 */
export const MotivosNoCumplimientoTab: React.FC = () => {
  const qc = useQueryClient()
  const [codigo, setCodigo] = useState('')
  const [nombre, setNombre] = useState('')
  const [aplicaA, setAplicaA] = useState<'PARCIAL' | 'FALLIDA' | 'AMBAS'>('AMBAS')

  const { data: motivos = [], isLoading } = useQuery({
    queryKey: ['tms-motivos-no-cumplimiento'],
    queryFn: () => tmsApi.motivosNoCumplimiento(false),
  })

  const mutCrear = useMutation({
    mutationFn: () => tmsApi.crearMotivoNoCumplimiento({ codigo: codigo.trim(), nombre: nombre.trim(), aplica_a: aplicaA, activo: true }),
    onSuccess: () => {
      toast.success('Motivo de no cumplimiento guardado')
      setCodigo('')
      setNombre('')
      qc.invalidateQueries({ queryKey: ['tms-motivos-no-cumplimiento'] })
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || 'No se pudo guardar el motivo'),
  })

  const mutToggle = useMutation({
    mutationFn: (m: MotivoNoCumplimientoTMS) => tmsApi.actualizarMotivoNoCumplimiento(m.id, { activo: !m.activo }),
    onSuccess: () => {
      toast.success('Estado del motivo actualizado')
      qc.invalidateQueries({ queryKey: ['tms-motivos-no-cumplimiento'] })
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || 'No se pudo actualizar'),
  })

  return (
    <Box sx={{ p: 3 }}>
      <Alert severity="info" sx={{ mb: 2 }}>
        Estos motivos se exigen al registrar una <b>entrega parcial</b> o <b>fallida</b> y alimentan el análisis de causas OTIF en el Tablero TMS.
      </Alert>

      <Paper variant="outlined" sx={{ p: 2, borderRadius: 2, mb: 2.5 }}>
        <Typography variant="subtitle2" fontWeight={700} mb={1.5}>Agregar motivo de no cumplimiento</Typography>
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5}>
          <TextField size="small" label="Código" placeholder="EJ: MUELLE_OCUPADO" value={codigo} onChange={(e) => setCodigo(e.target.value)} />
          <TextField size="small" label="Descripción del motivo" sx={{ flex: 1 }} value={nombre} onChange={(e) => setNombre(e.target.value)} />
          <TextField select size="small" label="Aplica a" value={aplicaA} onChange={(e) => setAplicaA(e.target.value as 'PARCIAL' | 'FALLIDA' | 'AMBAS')} sx={{ minWidth: 140 }}>
            <MenuItem value="AMBAS">Ambas</MenuItem>
            <MenuItem value="PARCIAL">Solo parcial</MenuItem>
            <MenuItem value="FALLIDA">Solo fallida</MenuItem>
          </TextField>
          <Button
            variant="contained"
            startIcon={<Add />}
            disabled={!codigo.trim() || !nombre.trim() || mutCrear.isPending}
            onClick={() => mutCrear.mutate()}
            sx={{ bgcolor: COLOR_MODULO }}
          >
            Agregar
          </Button>
        </Stack>
      </Paper>

      {isLoading ? (
        <Box textAlign="center" py={4}><CircularProgress /></Box>
      ) : (
        <Paper variant="outlined" sx={{ borderRadius: 2, overflow: 'hidden' }}>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Activo</TableCell>
                <TableCell>Código</TableCell>
                <TableCell>Motivo</TableCell>
                <TableCell>Aplica a</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {motivos.map((m) => (
                <TableRow key={m.id} hover>
                  <TableCell width={70}>
                    <Switch size="small" checked={m.activo} onChange={() => mutToggle.mutate(m)} />
                  </TableCell>
                  <TableCell>
                    <Typography variant="caption" sx={{ fontFamily: 'monospace', fontWeight: 700 }}>{m.codigo}</Typography>
                  </TableCell>
                  <TableCell>
                    <Typography variant="body2">{m.nombre}</Typography>
                  </TableCell>
                  <TableCell>
                    <Chip size="small" variant="outlined" label={m.aplica_a} />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Paper>
      )}
    </Box>
  )
}
