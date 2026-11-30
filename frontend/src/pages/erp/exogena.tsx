/**
 * Información exógena y certificados de retención (`/erp/fiscal/exogena/*`,
 * `/erp/fiscal/certificados/*`).
 *
 * Exógena: generación por formato y año con sus errores, Excel siempre y XML
 * solo sin errores y con la plantilla de la versión DIAN cargada. La
 * configuración (conceptos, tope, plantilla y XSD) va en `PanelExogena`.
 */
import React, { useState } from 'react'
import {
  Alert, Box, Button, Card, Checkbox, Chip, Dialog, DialogActions, DialogContent, DialogTitle, IconButton,
  MenuItem, Stack, Switch, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography, alpha,
} from '@mui/material'
import { Add, ContentCopy, DeleteOutline, Download, Edit, Email, FolderZip, PictureAsPdf, Upload } from '@mui/icons-material'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { apiClient } from '@/api/client'
import { BotonesExportar, descargarArchivo } from './exportar'
import { ERP_COLOR, mensajeDeError, pesos } from './nucleo'
import { Cargando, Fecha, Opciones, TablaReporte, VistaTabla } from './reportes'

const boton = { textTransform: 'none' as const }
const principal = { ...boton, bgcolor: ERP_COLOR, '&:hover': { bgcolor: alpha(ERP_COLOR, 0.85) } }
const CODIGOS = ['1001', '1003', '1005', '1006', '1007', '1008', '1009', '2276'] as const
type Codigo = typeof CODIGOS[number]
const anioAnterior = () => new Date().getFullYear() - 1
const anios = () => Array.from({ length: 6 }, (_, i) => new Date().getFullYear() + 1 - i)

interface Formato {
  id: number; anio: number; formato: Codigo; nombre: string; version: number | null; concepto_envio: number
  tope_cuantia_menor: number; columnas: { clave: string; titulo: string }[]; plantilla: Record<string, unknown> | null
  tiene_xsd: boolean; conceptos: number
}

function useFormatos(empresaId: number | null, anio: number) {
  return useQuery<Formato[]>({
    queryKey: ['erp-exogena-formatos', empresaId, anio],
    queryFn: () => apiClient.get('/erp/fiscal/exogena/formatos', { params: { empresa_id: empresaId, anio } })
      .then(r => r.data),
    enabled: empresaId != null,
  })
}

// ─── Generación ───────────────────────────────────────────────────────────────

interface Generado {
  nombre: string; tabla: TablaReporte; filas_con_error: number; puede_xml: boolean; tiene_plantilla: boolean
  advertencias: string[]; errores: { cuenta: string; valor: number; mensaje: string }[]
}
interface Envio { id: number; anio: number; formato: string; numero_envio: number; nombre_archivo: string
  cantidad: number; valor_total: number; usuario: string | null }

export function ReporteExogena({ empresaId }: { empresaId: number | null }) {
  const qc = useQueryClient()
  const [anio, setAnio] = useState(anioAnterior())
  const [codigo, setCodigo] = useState<Codigo>('1001')
  const { data: formatos = [] } = useFormatos(empresaId, anio)
  const params = { empresa_id: empresaId, anio }
  const { data, isLoading, error } = useQuery<Generado>({
    queryKey: ['erp-exogena', codigo, params],
    queryFn: () => apiClient.get(`/erp/fiscal/exogena/generar/${codigo}`, { params }).then(r => r.data),
    enabled: empresaId != null,
  })
  const { data: envios = [] } = useQuery<Envio[]>({
    queryKey: ['erp-exogena-envios', params],
    queryFn: () => apiClient.get('/erp/fiscal/exogena/envios', { params }).then(r => r.data),
    enabled: empresaId != null,
  })
  const xml = useMutation({
    mutationFn: () => apiClient.post(`/erp/fiscal/exogena/generar/${codigo}/xml`, params).then(r => r.data as Envio),
    onSuccess: e => {
      toast.success(`Envío ${e.numero_envio} generado`)
      qc.invalidateQueries({ queryKey: ['erp-exogena-envios'] })
      descargarArchivo(() => apiClient.get(`/erp/fiscal/exogena/envios/${e.id}/archivo`, { responseType: 'blob' }),
                       e.nombre_archivo)
    },
    onError: e => toast.error(mensajeDeError(e)),
  })
  return (
    <Box>
      <Stack direction="row" spacing={1.5} alignItems="center" flexWrap="wrap" useFlexGap mb={2}>
        <Opciones label="Año gravable" valor={anio} cambiar={setAnio} opciones={anios().map(a => [a, String(a)])} ancho={130} />
        <Opciones label="Formato" valor={codigo} cambiar={setCodigo} ancho={330}
                  opciones={CODIGOS.map(c => [c, `${c} · ${formatos.find(f => f.formato === c)?.nombre ?? ''}`])} />
        <Box sx={{ flex: 1 }} />
        <BotonesExportar url={`/erp/fiscal/exogena/generar/${codigo}`} params={params} deshabilitado={!data} />
        <Button size="small" variant="contained" sx={principal} startIcon={<Download />}
                disabled={!data?.puede_xml || !data?.tiene_plantilla || xml.isPending} onClick={() => xml.mutate()}>
          Generar XML
        </Button>
      </Stack>
      {error && <Alert severity="error" sx={{ mb: 2 }}>{mensajeDeError(error)}</Alert>}
      {isLoading ? <Cargando /> : data && (
        <>
          {data.advertencias.map((a, i) => <Alert key={i} severity="info" sx={{ mb: 1 }}>{a}</Alert>)}
          {!data.tiene_plantilla && (
            <Alert severity="info" sx={{ mb: 1 }}>
              Para el XML cargue la plantilla y el XSD de la versión vigente del formato en Configuración → Exógena.
              El Excel no los necesita.
            </Alert>)}
          {(data.errores.length > 0 || data.filas_con_error > 0) && (
            <Alert severity="warning" sx={{ mb: 1.5 }}>
              <Typography variant="body2" fontWeight={700}>El XML no se genera hasta corregir:</Typography>
              {data.errores.map((e, i) => <Typography key={i} variant="body2">• {e.mensaje}: {pesos(e.valor)}</Typography>)}
              {data.filas_con_error > 0 && (
                <Typography variant="body2">• {data.filas_con_error} filas con datos del tercero incompletos (columna «Errores»).</Typography>)}
            </Alert>)}
          <VistaTabla tabla={data.tabla} />
        </>
      )}
      {envios.length > 0 && (
        <Box mt={3}>
          <Typography variant="subtitle2" fontWeight={700} mb={1}>Envíos de {anio}</Typography>
          <Card variant="outlined" sx={{ borderRadius: 2 }}>
            <Table size="small">
              <TableHead><TableRow sx={{ '& th': { fontWeight: 700 } }}>
                <TableCell>Envío</TableCell><TableCell>Formato</TableCell><TableCell>Archivo</TableCell>
                <TableCell align="right">Registros</TableCell><TableCell align="right">Valor total</TableCell>
                <TableCell>Usuario</TableCell><TableCell />
              </TableRow></TableHead>
              <TableBody>
                {envios.map(e => (
                  <TableRow key={e.id}>
                    <TableCell>{e.numero_envio}</TableCell><TableCell>{e.formato}</TableCell>
                    <TableCell sx={{ fontFamily: 'monospace', fontSize: 12 }}>{e.nombre_archivo}</TableCell>
                    <TableCell align="right">{e.cantidad}</TableCell>
                    <TableCell align="right">{pesos(e.valor_total)}</TableCell>
                    <TableCell>{e.usuario}</TableCell>
                    <TableCell align="right">
                      <IconButton size="small" onClick={() => descargarArchivo(() => apiClient.get(
                        `/erp/fiscal/exogena/envios/${e.id}/archivo`, { responseType: 'blob' }), e.nombre_archivo)}>
                        <Download fontSize="small" /></IconButton>
                    </TableCell>
                  </TableRow>))}
              </TableBody>
            </Table>
          </Card>
        </Box>
      )}
    </Box>
  )
}

// ─── Certificados ─────────────────────────────────────────────────────────────

type TipoCert = 'RETEFUENTE' | 'RETEIVA' | 'RETEICA'
interface Certificable {
  tercero_id: number; nombre: string; identificacion: string; email: string | null; total: number
  ultimo_envio: null | { estado: string; email: string | null; fecha: string; error: string | null }
}
interface Resumen { enviados: number; sin_correo: number; errores: number
  detalle: { tercero_id: number; nombre: string; estado: string; error: string | null }[] }

export function ReporteCertificados({ empresaId }: { empresaId: number | null }) {
  const qc = useQueryClient()
  const [tipo, setTipo] = useState<TipoCert>('RETEFUENTE')
  const [desde, setDesde] = useState(`${anioAnterior()}-01-01`)
  const [hasta, setHasta] = useState(`${anioAnterior()}-12-31`)
  const [elegidos, setElegidos] = useState<number[]>([])
  const [resumen, setResumen] = useState<Resumen | null>(null)
  const params = { empresa_id: empresaId, tipo, desde, hasta }
  const { data: lista = [], isLoading, error } = useQuery<Certificable[]>({
    queryKey: ['erp-certificados', params],
    queryFn: () => apiClient.get('/erp/fiscal/certificados/terceros', { params }).then(r => r.data),
    enabled: empresaId != null && !!desde && !!hasta,
  })
  const lote = { ...params, terceros: elegidos }
  const enviar = useMutation({
    mutationFn: () => apiClient.post('/erp/fiscal/certificados/enviar', lote).then(r => r.data as Resumen),
    onSuccess: r => { setResumen(r); qc.invalidateQueries({ queryKey: ['erp-certificados'] }) },
    onError: e => toast.error(mensajeDeError(e)),
  })
  const todos = lista.length > 0 && elegidos.length === lista.length
  const alternar = (id: number) => setElegidos(e => e.includes(id) ? e.filter(x => x !== id) : [...e, id])
  return (
    <Box>
      <Stack direction="row" spacing={1.5} alignItems="center" flexWrap="wrap" useFlexGap mb={2}>
        <Opciones label="Certificado" valor={tipo} cambiar={v => { setTipo(v); setElegidos([]) }} ancho={230}
                  opciones={[['RETEFUENTE', 'Retención en la fuente'], ['RETEIVA', 'Retención de IVA'],
                             ['RETEICA', 'Retención de ICA']]} />
        <Fecha label="Desde" valor={desde} cambiar={setDesde} />
        <Fecha label="Hasta" valor={hasta} cambiar={setHasta} />
        <Box sx={{ flex: 1 }} />
        <Button size="small" variant="outlined" startIcon={<FolderZip />} sx={boton} disabled={!elegidos.length}
                onClick={() => descargarArchivo(() => apiClient.post('/erp/fiscal/certificados/zip', lote,
                                                                     { responseType: 'blob' }), 'certificados.zip')}>
          ZIP ({elegidos.length})</Button>
        <Button size="small" variant="contained" startIcon={<Email />} sx={principal}
                disabled={!elegidos.length || enviar.isPending} onClick={() => enviar.mutate()}>
          {enviar.isPending ? 'Enviando…' : `Enviar por correo (${elegidos.length})`}</Button>
      </Stack>
      {error && <Alert severity="error" sx={{ mb: 2 }}>{mensajeDeError(error)}</Alert>}
      {resumen && (
        <Alert severity={resumen.sin_correo || resumen.errores ? 'warning' : 'success'} sx={{ mb: 1.5 }}
               onClose={() => setResumen(null)}>
          {resumen.enviados} enviados · {resumen.sin_correo} sin correo · {resumen.errores} con error.
          {resumen.detalle.filter(d => d.estado !== 'ENVIADO').map(d => (
            <Typography key={d.tercero_id} variant="body2">• {d.nombre}: {d.error}</Typography>))}
        </Alert>)}
      {isLoading ? <Cargando /> : (
        <Card variant="outlined" sx={{ borderRadius: 2 }}>
          <Table size="small">
            <TableHead><TableRow sx={{ bgcolor: alpha(ERP_COLOR, 0.05), '& th': { fontWeight: 700 } }}>
              <TableCell padding="checkbox">
                <Checkbox size="small" checked={todos} indeterminate={!todos && elegidos.length > 0}
                          onChange={() => setElegidos(todos ? [] : lista.map(x => x.tercero_id))} />
              </TableCell>
              <TableCell>Tercero</TableCell><TableCell>Correo</TableCell>
              <TableCell align="right">Retenido</TableCell><TableCell>Último envío</TableCell><TableCell />
            </TableRow></TableHead>
            <TableBody>
              {lista.length === 0 && (
                <TableRow><TableCell colSpan={6}><Typography variant="body2" color="text.secondary" sx={{ py: 2 }}>
                  Ningún tercero tiene retenciones practicadas de este tipo en el período.</Typography></TableCell></TableRow>)}
              {lista.map(x => (
                <TableRow key={x.tercero_id} hover>
                  <TableCell padding="checkbox">
                    <Checkbox size="small" checked={elegidos.includes(x.tercero_id)} onChange={() => alternar(x.tercero_id)} />
                  </TableCell>
                  <TableCell>
                    <Typography variant="body2">{x.nombre}</Typography>
                    <Typography variant="caption" color="text.secondary">{x.identificacion}</Typography>
                  </TableCell>
                  <TableCell>{x.email ?? <Chip size="small" color="warning" variant="outlined" label="Sin correo" />}</TableCell>
                  <TableCell align="right">{pesos(x.total)}</TableCell>
                  <TableCell>
                    {x.ultimo_envio ? (
                      <Chip size="small" variant="outlined"
                            color={x.ultimo_envio.estado === 'ENVIADO' ? 'success' : 'warning'}
                            label={`${x.ultimo_envio.estado === 'ENVIADO' ? 'Enviado' : x.ultimo_envio.estado === 'SIN_CORREO'
                              ? 'Sin enviar' : 'Error'} · ${x.ultimo_envio.fecha.slice(0, 10)}`} />
                    ) : '—'}
                  </TableCell>
                  <TableCell align="right">
                    <IconButton size="small" title="Descargar PDF" onClick={() => descargarArchivo(() => apiClient.get(
                      '/erp/fiscal/certificados/pdf', { params: { ...params, tercero_id: x.tercero_id }, responseType: 'blob' }),
                      `certificado_${x.identificacion}.pdf`)}><PictureAsPdf fontSize="small" /></IconButton>
                  </TableCell>
                </TableRow>))}
            </TableBody>
          </Table>
        </Card>
      )}
    </Box>
  )
}

// ─── Configuración de exógena ─────────────────────────────────────────────────

interface Concepto { id: number; anio: number; formato: string; concepto: string; columna: string; prefijos: string[]
  fuente: string; activo: boolean }
const FUENTES: [string, string][] = [['DEBITOS', 'Débitos'], ['CREDITOS', 'Créditos'],
  ['MOVIMIENTO_NETO', 'Movimiento neto'], ['SALDO_FINAL', 'Saldo a 31-dic']]

function DialogoConcepto({ inicial, columnas, cerrar, guardar, guardando }: {
  inicial: Partial<Concepto>; columnas: { clave: string; titulo: string }[]; cerrar: () => void
  guardar: (c: Partial<Concepto>) => void; guardando: boolean
}) {
  const [c, setC] = useState<Partial<Concepto>>({ fuente: 'DEBITOS', prefijos: [], activo: true, ...inicial })
  const [prefijos, setPrefijos] = useState((inicial.prefijos ?? []).join(', '))
  return (
    <Dialog open onClose={cerrar} maxWidth="sm" fullWidth>
      <DialogTitle>{c.id ? `Concepto ${c.concepto}` : 'Nuevo concepto'}</DialogTitle>
      <DialogContent>
        <Stack spacing={2} mt={1}>
          <TextField size="small" label="Código DIAN del concepto" value={c.concepto ?? ''} placeholder="5002"
                     onChange={e => setC({ ...c, concepto: e.target.value.trim() })} />
          <TextField select size="small" label="Columna del formato" value={c.columna ?? ''}
                     onChange={e => setC({ ...c, columna: e.target.value })}>
            {columnas.map(x => <MenuItem key={x.clave} value={x.clave}>{x.titulo}</MenuItem>)}
          </TextField>
          <TextField size="small" label="Prefijos de cuenta" value={prefijos} placeholder="5110, 5135"
                     helperText="Separados por coma." onChange={e => setPrefijos(e.target.value)} />
          <TextField select size="small" label="Fuente del valor" value={c.fuente}
                     onChange={e => setC({ ...c, fuente: e.target.value })}>
            {FUENTES.map(([v, t]) => <MenuItem key={v} value={v}>{t}</MenuItem>)}
          </TextField>
          <Stack direction="row" alignItems="center"><Switch checked={!!c.activo}
                  onChange={e => setC({ ...c, activo: e.target.checked })} /><Typography variant="body2">Activo</Typography></Stack>
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button sx={boton} onClick={cerrar}>Cancelar</Button>
        <Button variant="contained" sx={principal} disabled={guardando || !c.columna || !prefijos.trim()}
                onClick={() => guardar({ ...c, prefijos: prefijos.split(/[,\s]+/).filter(Boolean) })}>Guardar</Button>
      </DialogActions>
    </Dialog>
  )
}

function DialogoFormato({ f, cerrar }: { f: Formato; cerrar: () => void }) {
  const qc = useQueryClient()
  const [version, setVersion] = useState(f.version ?? '')
  const [tope, setTope] = useState(String(f.tope_cuantia_menor ?? 0))
  const [envio, setEnvio] = useState(f.concepto_envio)
  const [plantilla, setPlantilla] = useState(f.plantilla ? JSON.stringify(f.plantilla, null, 2) : '')
  const [xsd, setXsd] = useState<string | null>(null)
  const guardar = useMutation({
    mutationFn: () => {
      const cuerpo: Record<string, unknown> = { version: version === '' ? null : Number(version),
        tope_cuantia_menor: Number(tope) || 0, concepto_envio: envio }
      if (plantilla.trim()) cuerpo.plantilla = JSON.parse(plantilla)
      if (xsd != null) cuerpo.xsd = xsd
      return apiClient.put(`/erp/fiscal/exogena/formatos/${f.id}`, cuerpo)
    },
    onSuccess: () => { toast.success('Formato guardado'); qc.invalidateQueries({ queryKey: ['erp-exogena-formatos'] }); cerrar() },
    onError: e => toast.error(e instanceof SyntaxError ? 'La plantilla no es un JSON válido' : mensajeDeError(e)),
  })
  return (
    <Dialog open onClose={cerrar} maxWidth="md" fullWidth>
      <DialogTitle>Formato {f.formato} · {f.anio}</DialogTitle>
      <DialogContent>
        <Stack spacing={2} mt={1}>
          <Stack direction="row" spacing={1.5}>
            <TextField size="small" type="number" label="Versión del formato" value={version} sx={{ width: 170 }}
                       onChange={e => setVersion(e.target.value)} />
            <TextField size="small" type="number" label="Tope de cuantías menores" value={tope} sx={{ width: 220 }}
                       onChange={e => setTope(e.target.value)} />
            <TextField select size="small" label="Concepto del envío" value={envio} sx={{ width: 180 }}
                       onChange={e => setEnvio(Number(e.target.value))}>
              <MenuItem value={1}>1 · Inserción</MenuItem><MenuItem value={2}>2 · Reemplazo</MenuItem>
            </TextField>
          </Stack>
          <TextField multiline minRows={8} size="small" label="Plantilla XML (JSON)" value={plantilla}
                     onChange={e => setPlantilla(e.target.value)} InputProps={{ sx: { fontFamily: 'monospace', fontSize: 12 } }}
                     helperText={'{"raiz": "mas", "cabecera": {"Ano": "{anio}", "NumEnvio": "{numero_envio}", …}, "elemento": "…", '
                       + '"atributos": {"cpt": "concepto", "nid": "nid", "pago": "col:pago_deducible", …}}. Tómela del anexo '
                       + 'técnico de la DIAN para la versión del año.'} />
          <Stack direction="row" spacing={1.5} alignItems="center">
            <Button component="label" size="small" variant="outlined" startIcon={<Upload />} sx={boton}>
              Cargar XSD
              <input hidden type="file" accept=".xsd,.xml" onChange={async e => {
                const archivo = e.target.files?.[0]
                if (archivo) setXsd(await archivo.text())
              }} />
            </Button>
            <Typography variant="body2" color="text.secondary">
              {xsd != null ? 'XSD nuevo listo para guardar' : f.tiene_xsd ? 'Tiene XSD cargado' : 'Sin XSD: el XML no se valida'}
            </Typography>
          </Stack>
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button sx={boton} onClick={cerrar}>Cancelar</Button>
        <Button variant="contained" sx={principal} disabled={guardar.isPending} onClick={() => guardar.mutate()}>Guardar</Button>
      </DialogActions>
    </Dialog>
  )
}

export function PanelExogena({ empresaId }: { empresaId: number | null }) {
  const qc = useQueryClient()
  const [anio, setAnio] = useState(anioAnterior())
  const [codigo, setCodigo] = useState<Codigo>('1001')
  const [editando, setEditando] = useState<Partial<Concepto> | null>(null)
  const [formato, setFormato] = useState<Formato | null>(null)
  const [copiarA, setCopiarA] = useState<number | null>(null)
  const { data: formatos = [] } = useFormatos(empresaId, anio)
  const actual = formatos.find(f => f.formato === codigo)
  const { data: lista = [] } = useQuery<Concepto[]>({
    queryKey: ['erp-exogena-conceptos', empresaId, anio, codigo],
    queryFn: () => apiClient.get('/erp/fiscal/exogena/conceptos', { params: { empresa_id: empresaId, anio, formato: codigo } })
      .then(r => r.data),
    enabled: empresaId != null,
  })
  const refrescar = () => {
    qc.invalidateQueries({ queryKey: ['erp-exogena-conceptos'] })
    qc.invalidateQueries({ queryKey: ['erp-exogena-formatos'] })
    qc.invalidateQueries({ queryKey: ['erp-exogena'] })
  }
  const guardar = useMutation({
    mutationFn: (c: Partial<Concepto>) => c.id
      ? apiClient.put(`/erp/fiscal/exogena/conceptos/${c.id}`, { concepto: c.concepto ?? '', columna: c.columna,
                                                                 prefijos: c.prefijos, fuente: c.fuente, activo: c.activo })
      : apiClient.post('/erp/fiscal/exogena/conceptos', { empresa_id: empresaId, anio, formato: codigo,
          concepto: c.concepto ?? '', columna: c.columna, prefijos: c.prefijos, fuente: c.fuente, activo: c.activo }),
    onSuccess: () => { toast.success('Concepto guardado'); setEditando(null); refrescar() },
    onError: e => toast.error(mensajeDeError(e)),
  })
  const borrar = useMutation({
    mutationFn: (id: number) => apiClient.delete(`/erp/fiscal/exogena/conceptos/${id}`),
    onSuccess: refrescar, onError: e => toast.error(mensajeDeError(e)),
  })
  const copiar = useMutation({
    mutationFn: (hacia: number) => apiClient.post('/erp/fiscal/exogena/copiar',
                                                  { empresa_id: empresaId, desde_anio: anio, hacia_anio: hacia }).then(r => r.data),
    onSuccess: (r, hacia) => {
      toast.success(`Copiados ${r.formatos} formatos y ${r.conceptos} conceptos a ${hacia}`)
      setCopiarA(null); setAnio(hacia); refrescar()
    },
    onError: e => toast.error(mensajeDeError(e)),
  })
  const titulo = (clave: string) => actual?.columnas.find(c => c.clave === clave)?.titulo ?? clave
  return (
    <Box>
      <Stack direction="row" spacing={1.5} alignItems="center" flexWrap="wrap" useFlexGap mb={2}>
        <Opciones label="Año gravable" valor={anio} cambiar={setAnio} opciones={anios().map(a => [a, String(a)])} ancho={130} />
        <Opciones label="Formato" valor={codigo} cambiar={setCodigo} ancho={330}
                  opciones={CODIGOS.map(c => [c, `${c} · ${formatos.find(f => f.formato === c)?.nombre ?? ''}`])} />
        <Box sx={{ flex: 1 }} />
        <Button size="small" startIcon={<ContentCopy />} sx={boton} onClick={() => setCopiarA(anio + 1)}>
          Copiar al año siguiente</Button>
        <Button size="small" variant="outlined" startIcon={<Edit />} sx={boton} disabled={!actual}
                onClick={() => setFormato(actual!)}>Formato, tope y plantilla</Button>
        <Button size="small" variant="contained" startIcon={<Add />} sx={principal} disabled={!actual}
                onClick={() => setEditando({})}>Concepto</Button>
      </Stack>
      {actual && (
        <Stack direction="row" spacing={1} mb={1.5} flexWrap="wrap" useFlexGap>
          <Chip size="small" variant="outlined" label={`Versión ${actual.version ?? 'sin definir'}`} />
          <Chip size="small" variant="outlined" label={`Tope cuantías menores ${pesos(actual.tope_cuantia_menor)}`} />
          <Chip size="small" variant="outlined" color={actual.plantilla ? 'success' : 'warning'}
                label={actual.plantilla ? 'Plantilla XML cargada' : 'Sin plantilla XML'} />
          <Chip size="small" variant="outlined" color={actual.tiene_xsd ? 'success' : 'default'}
                label={actual.tiene_xsd ? 'XSD cargado' : 'Sin XSD'} />
        </Stack>)}
      <Alert severity="info" sx={{ mb: 2 }}>
        Los conceptos, topes y la estructura XML cambian con la resolución de cada año: configúrelos desde el anexo técnico
        vigente de la DIAN. Cada concepto suma, por tercero, las cuentas que empiezan por los prefijos indicados.
      </Alert>
      <Card variant="outlined" sx={{ borderRadius: 2 }}>
        <Table size="small">
          <TableHead><TableRow sx={{ bgcolor: alpha(ERP_COLOR, 0.05), '& th': { fontWeight: 700 } }}>
            <TableCell>Concepto</TableCell><TableCell>Columna</TableCell><TableCell>Cuentas</TableCell>
            <TableCell>Fuente</TableCell><TableCell>Estado</TableCell><TableCell />
          </TableRow></TableHead>
          <TableBody>
            {lista.length === 0 && (
              <TableRow><TableCell colSpan={6}><Typography variant="body2" color="text.secondary" sx={{ py: 2 }}>
                Sin conceptos para el {codigo} de {anio}.</Typography></TableCell></TableRow>)}
            {lista.map(c => (
              <TableRow key={c.id} hover>
                <TableCell sx={{ fontFamily: 'monospace' }}>{c.concepto || '—'}</TableCell>
                <TableCell>{titulo(c.columna)}</TableCell>
                <TableCell sx={{ fontFamily: 'monospace' }}>{c.prefijos.join(', ')}</TableCell>
                <TableCell>{FUENTES.find(([v]) => v === c.fuente)?.[1]}</TableCell>
                <TableCell>{c.activo ? 'Activo' : 'Inactivo'}</TableCell>
                <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>
                  <IconButton size="small" onClick={() => setEditando(c)}><Edit fontSize="small" /></IconButton>
                  <IconButton size="small" onClick={() => { if (window.confirm('¿Eliminar el concepto?')) borrar.mutate(c.id) }}>
                    <DeleteOutline fontSize="small" /></IconButton>
                </TableCell>
              </TableRow>))}
          </TableBody>
        </Table>
      </Card>
      {editando && actual && <DialogoConcepto inicial={editando} columnas={actual.columnas} cerrar={() => setEditando(null)}
                                              guardar={c => guardar.mutate(c)} guardando={guardar.isPending} />}
      {formato && <DialogoFormato f={formato} cerrar={() => setFormato(null)} />}
      <Dialog open={copiarA != null} onClose={() => setCopiarA(null)} maxWidth="xs" fullWidth>
        <DialogTitle>Copiar la configuración de {anio}</DialogTitle>
        <DialogContent>
          <TextField fullWidth size="small" type="number" label="Al año" value={copiarA ?? ''} sx={{ mt: 1 }}
                     onChange={e => setCopiarA(Number(e.target.value))} />
          <Typography variant="body2" color="text.secondary" mt={1.5}>
            Copia formatos (versión, tope, plantilla y XSD) y conceptos. Lo que ya exista en el destino no se toca.
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button sx={boton} onClick={() => setCopiarA(null)}>Cancelar</Button>
          <Button variant="contained" sx={principal} disabled={!copiarA || copiar.isPending}
                  onClick={() => copiar.mutate(copiarA!)}>Copiar</Button>
        </DialogActions>
      </Dialog>
    </Box>
  )
}
