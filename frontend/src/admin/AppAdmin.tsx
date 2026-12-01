/**
 * Descarga exclusiva de la APK TittanAdmin desde la Consola de Administración.
 *
 * Solo disponible dentro de `administrador.tittanware.com` para miembros
 * autenticados del equipo operador. Incluye código QR, descarga firmada de
 * 10 minutos y gestión/revocación de teléfonos vinculados.
 */
import { useEffect, useState } from 'react'
import {
  Alert, Box, Button, Chip, CircularProgress, Dialog, DialogContent, DialogTitle,
  Divider, IconButton, Stack, Typography,
} from '@mui/material'
import { Close, DeleteOutline, Download, PhoneAndroid, ShieldOutlined } from '@mui/icons-material'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import QRCode from 'qrcode'
import toast from 'react-hot-toast'
import { ACENTO, PALETA, SUPERFICIE } from '@/config/marca'
import { adminMovilApi, mensajeDeError } from './api'

const AGENTE = typeof navigator === 'undefined' ? '' : navigator.userAgent
const ES_IOS = /iPhone|iPad|iPod/i.test(AGENTE)
const EN_TELEFONO = ES_IOS || /Android/i.test(AGENTE)

const PASOS = [
  'Toque «Descargar APK» desde su teléfono Android (o escanee el código QR desde su computador).',
  'Al finalizar la descarga, abra el archivo TittanAdmin-*.apk desde las notificaciones o «Descargas».',
  'Si Android lo solicita, permita instalar aplicaciones desde el navegador y toque «Instalar».',
  'Abra TittanAdmin e ingrese con la empresa operadora, su usuario y su contraseña de consola.',
]

export default function AppAdminDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const qc = useQueryClient()
  const [qr, setQr] = useState<string | null>(null)
  const [descargando, setDescargando] = useState(false)
  const [iniciada, setIniciada] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const { data, isLoading, error: errorVersion } = useQuery({
    queryKey: ['admin-apk-version'],
    queryFn: adminMovilApi.version,
    enabled: open,
    retry: false,
  })

  const { data: dispositivos = [] } = useQuery({
    queryKey: ['admin-apk-dispositivos'],
    queryFn: adminMovilApi.dispositivos,
    enabled: open,
  })

  const mutRevocar = useMutation({
    mutationFn: adminMovilApi.revocarDispositivo,
    onSuccess: () => {
      toast.success('Dispositivo revocado')
      qc.invalidateQueries({ queryKey: ['admin-apk-dispositivos'] })
    },
    onError: e => toast.error(mensajeDeError(e)),
  })

  useEffect(() => {
    if (!open || EN_TELEFONO) return
    QRCode.toDataURL(`${window.location.origin}/?app=admin`, {
      margin: 1, width: 320, color: { dark: '#0E1013', light: '#FFFFFF' },
    }).then(setQr).catch(() => setQr(null))
  }, [open])

  const descargar = async () => {
    if (!data) return
    setDescargando(true)
    setError(null)
    try {
      const r = await adminMovilApi.enlaceDescarga()
      window.location.assign(new URL(r.url, window.location.origin).href)
      setIniciada(true)
    } catch (e) {
      setError(mensajeDeError(e, 'No se pudo descargar TittanAdmin'))
    } finally {
      setDescargando(false)
    }
  }

  const sinVersion = (errorVersion as { response?: { status?: number } } | null)?.response?.status === 404
  const etiqueta = ES_IOS
    ? 'Solo para Android'
    : isLoading
      ? 'Consultando versión…'
      : descargando
        ? 'Preparando descarga…'
        : data
          ? `Descargar APK · ${(data.tamano / 1e6).toFixed(1)} MB`
          : sinVersion
            ? 'APK aún no publicada en servidor'
            : 'Descarga no disponible'

  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth PaperProps={{ sx: { borderRadius: 4 } }}>
      <DialogTitle sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', pb: 1 }}>
        <Stack direction="row" spacing={1} alignItems="center">
          <PhoneAndroid color="primary" />
          <Typography fontWeight={800} fontSize={17}>TittanAdmin para Android</Typography>
          <Chip size="small" icon={<ShieldOutlined sx={{ fontSize: 14 }} />} label="EXCLUSIVA OPERADOR" color="primary" variant="outlined" />
        </Stack>
        <IconButton size="small" onClick={onClose}><Close /></IconButton>
      </DialogTitle>

      <DialogContent>
        <Stack spacing={2.5} pt={0.5}>
          <Box sx={{
            borderRadius: 3.5, p: 3, color: '#fff',
            '& .MuiTypography-root': { color: 'inherit' },
            background: `linear-gradient(135deg, ${SUPERFICIE.barra} 0%, ${ACENTO.profundo} 55%, ${ACENTO.base} 100%)`,
          }}>
            <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2.5} alignItems={{ xs: 'stretch', sm: 'center' }}>
              <Stack spacing={1.75} sx={{ flex: 1, minWidth: 0 }}>
                <Box>
                  <Typography fontWeight={800} fontSize={19} lineHeight={1.2}>
                    Consola móvil + Copiloto IA
                  </Typography>
                  <Typography variant="body2" sx={{ opacity: 0.85, mt: 0.5 }}>
                    {data
                      ? `Versión ${data.version} · publicada ${new Date(data.publicada).toLocaleDateString('es-CO', { dateStyle: 'medium' })}`
                      : 'App exclusiva para el equipo de administración de TittanWare.'}
                  </Typography>
                </Box>

                <Button
                  fullWidth variant="contained" size="large" onClick={descargar}
                  disabled={!data || descargando || ES_IOS}
                  startIcon={descargando || isLoading ? <CircularProgress size={18} color="inherit" /> : <Download />}
                  sx={{
                    minHeight: 50, borderRadius: 2.5, fontWeight: 800, textTransform: 'none',
                    bgcolor: '#fff', color: ACENTO.profundo,
                    '&:hover': { bgcolor: '#EEF4FF' },
                    '&.Mui-disabled': { bgcolor: 'rgba(255,255,255,0.22)', color: 'rgba(255,255,255,0.9)' },
                  }}
                >
                  {etiqueta}
                </Button>

                {iniciada && (
                  <Typography variant="caption" sx={{ bgcolor: 'rgba(255,255,255,0.16)', borderRadius: 2, px: 1.25, py: 0.75 }}>
                    Descarga iniciada. Ábrala desde las notificaciones o «Descargas» en su Android.
                  </Typography>
                )}
              </Stack>

              {qr && (
                <Stack alignItems="center" spacing={0.75} sx={{ flexShrink: 0 }}>
                  <Box component="img" src={qr} alt="QR TittanAdmin"
                    sx={{ width: 146, height: 146, borderRadius: 2.5, p: 0.75, bgcolor: '#fff' }} />
                  <Typography variant="caption" sx={{ opacity: 0.88, textAlign: 'center', maxWidth: 150 }}>
                    Escanee desde su Android
                  </Typography>
                </Stack>
              )}
            </Stack>
          </Box>

          {error && <Alert severity="error">{error}</Alert>}
          {sinVersion && (
            <Alert severity="info">
              Publique el APK compilado en el servidor ejecutando{' '}
              <code>python tools/publicar_apk.py TittanAdmin.apk --app admin --version 1.0.5 --codigo 6</code>{' '}
              o mediante el flujo de GitHub Actions «App móvil» (opción <b>admin</b>).
            </Alert>
          )}

          {data?.notas && (
            <Box>
              <Typography variant="subtitle2" fontWeight={700} gutterBottom>Novedades de esta versión</Typography>
              <Typography variant="body2" color="text.secondary">{data.notas}</Typography>
            </Box>
          )}

          <Box>
            <Typography variant="subtitle2" fontWeight={700} gutterBottom>Instalación en Android</Typography>
            <Stack component="ol" spacing={0.5} sx={{ m: 0, pl: 2.5 }}>
              {PASOS.map(p => <Typography key={p} component="li" variant="body2" color="text.secondary">{p}</Typography>)}
            </Stack>
          </Box>

          {dispositivos.length > 0 && (
            <>
              <Divider />
              <Box>
                <Typography variant="subtitle2" fontWeight={700} gutterBottom>
                  Teléfonos vinculados ({dispositivos.filter(d => !d.revocado_en).length} activos)
                </Typography>
                <Stack spacing={1}>
                  {dispositivos.slice(0, 6).map(d => (
                    <Stack key={d.id} direction="row" alignItems="center" justifyContent="space-between"
                      sx={{ px: 1.25, py: 0.75, borderRadius: 2, border: `1px solid ${PALETA.niebla}` }}>
                      <Box>
                        <Typography fontSize={13} fontWeight={700}>
                          {d.nombre} · <Box component="span" sx={{ fontWeight: 500, color: 'text.secondary' }}>{d.usuario}</Box>
                        </Typography>
                        <Typography variant="caption" color="text.secondary">
                          {d.modelo || 'Android'} · v{d.version_app || '?'} · último uso {new Date(d.ultimo_uso).toLocaleDateString('es-CO')}
                        </Typography>
                      </Box>
                      {d.revocado_en ? (
                        <Chip size="small" label="Revocado" />
                      ) : (
                        <IconButton size="small" color="error" title="Revocar acceso"
                          onClick={() => mutRevocar.mutate(d.id)}>
                          <DeleteOutline fontSize="small" />
                        </IconButton>
                      )}
                    </Stack>
                  ))}
                </Stack>
              </Box>
            </>
          )}
        </Stack>
      </DialogContent>
    </Dialog>
  )
}
