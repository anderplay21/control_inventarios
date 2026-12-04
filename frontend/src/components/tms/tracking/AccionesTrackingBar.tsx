import React, { useState } from 'react'
import {
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  MenuItem,
  Stack,
  TextField,
  Typography,
} from '@mui/material'
import { AddAlert, CameraAlt, CheckCircle, OpenInNew, Schedule } from '@mui/icons-material'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { tmsApi } from '@/api/tms'
import { usePanel360 } from '@/components/tms/vista360/usePanel360'
import { COLOR_MODULO } from '@/config/marca'

interface Props {
  viajeId: number
  viajeCodigo: string
  latActual?: number
  lngActual?: number
}

/**
 * Barra accionable para TMSTracking (Fase 5):
 * - Registrar novedad y evidencia (con foto y coordenadas actuales del mapa)
 * - Editar ETA comprometida con motivo obligatorio
 * - Cerrar entrega (completa, parcial o fallida con catálogo configurable de motivos)
 * - Abrir Vista 360 del viaje
 */
export const AccionesTrackingBar: React.FC<Props> = ({ viajeId, viajeCodigo, latActual, lngActual }) => {
  const qc = useQueryClient()
  const { abrir: abrir360 } = usePanel360()

  const [modal, setModal] = useState<'novedad' | 'eta' | 'cierre' | null>(null)
  const [tipoNovedad, setTipoNovedad] = useState('TRAFICO')
  const [descripcion, setDescripcion] = useState('')
  const [fotoBase64, setFotoBase64] = useState<string | null>(null)
  const [nuevaEta, setNuevaEta] = useState('')
  const [resultadoCierre, setResultadoCierre] = useState<'COMPLETA' | 'PARCIAL' | 'FALLIDA'>('COMPLETA')
  const [motivoId, setMotivoId] = useState('')

  const { data: tiposNovedad = [] } = useQuery({
    queryKey: ['tms-torre-tipos-novedad'],
    queryFn: () => tmsApi.tiposNovedadTorre(),
    enabled: modal === 'novedad',
    staleTime: 300_000,
  })

  const { data: motivos = [] } = useQuery({
    queryKey: ['tms-motivos-no-cumplimiento-activos'],
    queryFn: () => tmsApi.motivosNoCumplimiento(true),
    enabled: modal === 'cierre',
    staleTime: 300_000,
  })

  const refrescar = () => {
    qc.invalidateQueries({ queryKey: ['tms-tracking-viajes'] })
    qc.invalidateQueries({ queryKey: ['tms-tracking'] })
    qc.invalidateQueries({ queryKey: ['tms-eventos', viajeId] })
    qc.invalidateQueries({ queryKey: ['tms-paradas', viajeId] })
    qc.invalidateQueries({ queryKey: ['tms-360', 'viaje', viajeId] })
  }

  const mutNovedad = useMutation({
    mutationFn: () =>
      tmsApi.registrarNovedadTorre(viajeId, {
        tipo_codigo: tipoNovedad,
        descripcion: descripcion.trim(),
        foto_base64: fotoBase64,
        latitud: latActual && latActual !== 0 ? latActual : undefined,
        longitud: lngActual && lngActual !== 0 ? lngActual : undefined,
      }),
    onSuccess: () => {
      toast.success('Novedad y evidencia registradas en la línea de tiempo')
      setModal(null); setDescripcion(''); setFotoBase64(null)
      refrescar()
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || 'No se pudo registrar la novedad'),
  })

  const mutEta = useMutation({
    mutationFn: () =>
      tmsApi.cambiarEtaViaje360(viajeId, {
        nueva_eta: new Date(nuevaEta).toISOString(),
        motivo: descripcion.trim(),
      }),
    onSuccess: () => {
      toast.success('ETA comprometida actualizada')
      setModal(null); setDescripcion(''); setNuevaEta('')
      refrescar()
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || 'No se pudo actualizar la ETA'),
  })

  const mutCierre = useMutation({
    mutationFn: () =>
      tmsApi.cerrarEntregaViaje(viajeId, {
        resultado: resultadoCierre,
        motivo_id: resultadoCierre !== 'COMPLETA' && motivoId ? Number(motivoId) : undefined,
        observaciones: descripcion.trim() || undefined,
        foto_base64: fotoBase64,
      }),
    onSuccess: () => {
      toast.success('Cierre de entrega registrado')
      setModal(null); setDescripcion(''); setMotivoId(''); setFotoBase64(null)
      refrescar()
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || 'No se pudo cerrar la entrega'),
  })

  const onFoto = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    const reader = new FileReader()
    reader.onload = () => setFotoBase64(typeof reader.result === 'string' ? reader.result : null)
    reader.readAsDataURL(file)
  }

  const motivosFiltrados = motivos.filter(
    (m) => m.aplica_a === 'AMBAS' || m.aplica_a === resultadoCierre
  )

  return (
    <>
      <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
        <Button size="small" variant="contained" startIcon={<AddAlert fontSize="small" />} onClick={() => setModal('novedad')} sx={{ bgcolor: COLOR_MODULO }}>
          Registrar novedad / evidencia
        </Button>
        <Button size="small" variant="outlined" startIcon={<Schedule fontSize="small" />} onClick={() => setModal('eta')}>
          Editar ETA
        </Button>
        <Button size="small" variant="outlined" color="success" startIcon={<CheckCircle fontSize="small" />} onClick={() => setModal('cierre')}>
          Cerrar entrega
        </Button>
        <Button size="small" variant="outlined" startIcon={<OpenInNew fontSize="small" />} onClick={() => abrir360('viaje', viajeId)}>
          Vista 360
        </Button>
      </Stack>

      {/* Modal Novedad / Evidencia */}
      <Dialog open={modal === 'novedad'} onClose={() => setModal(null)} maxWidth="xs" fullWidth>
        <DialogTitle>Novedad / evidencia · {viajeCodigo}</DialogTitle>
        <DialogContent>
          <Stack spacing={1.5} sx={{ pt: 1 }}>
            <TextField select size="small" label="Tipo de novedad" fullWidth value={tipoNovedad} onChange={(e) => setTipoNovedad(e.target.value)}>
              {(tiposNovedad.length > 0
                ? tiposNovedad
                : [{ id: 1, codigo: 'TRAFICO', nombre: 'Congestión vial / tráfico', severidad: 'MEDIA', activo: true }]
              ).map((t) => (
                <MenuItem key={t.codigo} value={t.codigo}>{t.nombre}</MenuItem>
              ))}
            </TextField>
            <TextField
              size="small"
              label="Descripción"
              multiline
              minRows={3}
              fullWidth
              value={descripcion}
              onChange={(e) => setDescripcion(e.target.value)}
              placeholder="Ej: Novedad en ruta con soporte fotográfico..."
            />
            <Button component="label" size="small" variant="outlined" startIcon={<CameraAlt fontSize="small" />}>
              {fotoBase64 ? 'Evidencia adjuntada (cambiar)' : 'Adjuntar foto de evidencia'}
              <input type="file" hidden accept="image/*" onChange={onFoto} />
            </Button>
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setModal(null)}>Cancelar</Button>
          <Button variant="contained" disabled={descripcion.trim().length < 3 || mutNovedad.isPending} onClick={() => mutNovedad.mutate()} sx={{ bgcolor: COLOR_MODULO }}>
            Guardar novedad
          </Button>
        </DialogActions>
      </Dialog>

      {/* Modal Editar ETA */}
      <Dialog open={modal === 'eta'} onClose={() => setModal(null)} maxWidth="xs" fullWidth>
        <DialogTitle>Editar ETA comprometida · {viajeCodigo}</DialogTitle>
        <DialogContent>
          <Stack spacing={1.5} sx={{ pt: 1 }}>
            <TextField size="small" type="datetime-local" label="Nueva ETA comprometida" InputLabelProps={{ shrink: true }} value={nuevaEta} onChange={(e) => setNuevaEta(e.target.value)} fullWidth />
            <TextField size="small" label="Motivo del cambio (obligatorio)" multiline minRows={2} value={descripcion} onChange={(e) => setDescripcion(e.target.value)} fullWidth />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setModal(null)}>Cancelar</Button>
          <Button variant="contained" disabled={!nuevaEta || descripcion.trim().length < 3 || mutEta.isPending} onClick={() => mutEta.mutate()} sx={{ bgcolor: COLOR_MODULO }}>
            Actualizar ETA
          </Button>
        </DialogActions>
      </Dialog>

      {/* Modal Cerrar Entrega (con catálogo de motivos de no cumplimiento) */}
      <Dialog open={modal === 'cierre'} onClose={() => setModal(null)} maxWidth="xs" fullWidth>
        <DialogTitle>Cerrar entrega · {viajeCodigo}</DialogTitle>
        <DialogContent>
          <Stack spacing={1.5} sx={{ pt: 1 }}>
            <TextField select size="small" label="Resultado de la entrega" fullWidth value={resultadoCierre} onChange={(e) => setResultadoCierre(e.target.value as 'COMPLETA' | 'PARCIAL' | 'FALLIDA')}>
              <MenuItem value="COMPLETA">Entrega completa</MenuItem>
              <MenuItem value="PARCIAL">Entrega parcial (requiere motivo)</MenuItem>
              <MenuItem value="FALLIDA">Entrega fallida (requiere motivo)</MenuItem>
            </TextField>
            {resultadoCierre !== 'COMPLETA' && (
              <TextField select size="small" label="Motivo de no cumplimiento" fullWidth value={motivoId} onChange={(e) => setMotivoId(e.target.value)}>
                <MenuItem value="">— Selecciona un motivo —</MenuItem>
                {motivosFiltrados.map((m) => (
                  <MenuItem key={m.id} value={String(m.id)}>{m.nombre}</MenuItem>
                ))}
              </TextField>
            )}
            <TextField size="small" label="Observaciones / evidencia" multiline minRows={2} value={descripcion} onChange={(e) => setDescripcion(e.target.value)} fullWidth />
            <Typography variant="caption" color="text.secondary">
              El catálogo de motivos se configura en TMS → Configuración → Motivos de no cumplimiento.
            </Typography>
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setModal(null)}>Cancelar</Button>
          <Button
            variant="contained"
            disabled={(resultadoCierre !== 'COMPLETA' && !motivoId) || mutCierre.isPending}
            onClick={() => mutCierre.mutate()}
            sx={{ bgcolor: COLOR_MODULO }}
          >
            Confirmar cierre
          </Button>
        </DialogActions>
      </Dialog>
    </>
  )
}
