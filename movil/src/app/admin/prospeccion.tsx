/**
 * Prospección en TittanAdmin: llamar a los posibles clientes desde el celular.
 *
 * Es donde el teléfono más sirve: se toca «Llamar» o «WhatsApp», se habla, y al
 * volver a la app la ficha sigue abierta para anotar qué pasó y cuándo volver a
 * intentar. Usa la misma API de la consola (CRM → Prospección): la primera
 * gestión pasa el prospecto de Nuevo a En trámite, el rechazo exige motivo y
 * «Convertir en lead» lo deja en Leads del CRM.
 */
import { useCallback, useEffect, useState } from 'react'
import { Alert, Linking, Pressable, RefreshControl, ScrollView, View } from 'react-native'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import * as Haptics from 'expo-haptics'
import {
  Clock, Contact, Handshake, Mail, MessageCircle, Phone, RotateCcw, Search, ThumbsDown,
} from 'lucide-react-native'
import {
  Boton, Campo, Chip, ESPACIO, EstadoVacio, FondoMarca, HojaInferior, RADIO, Segmentado, Tarjeta, Texto,
  useTema, type TonoChip,
} from '@/diseno'
import { useSesionAdmin } from '@/datos/adminSesion'

type Estado = 'NUEVO' | 'EN_TRAMITE' | 'CONVERTIDO' | 'RECHAZADO'

interface Prospecto {
  id: number
  empresa: string
  nit?: string | null
  sector?: string | null
  ciudad?: string | null
  contacto?: string | null
  cargo?: string | null
  telefono?: string | null
  correo?: string | null
  sitio_web?: string | null
  tamano?: string | null
  notas?: string | null
  estado: Estado
  proxima_accion?: string | null
  proxima_accion_en?: string | null
  ultima_gestion_en?: string | null
  gestiones: number
  motivo_rechazo?: string | null
  lead_codigo?: string | null
  lote?: string | null
  fuente: string
}

interface Resumen {
  por_estado: Record<Estado, number>
  vencidos: number
}

const ESTADO: Record<Estado, { texto: string; tono: TonoChip }> = {
  NUEVO: { texto: 'Nuevo', tono: 'acento' },
  EN_TRAMITE: { texto: 'En trámite', tono: 'alerta' },
  CONVERTIDO: { texto: 'Lead', tono: 'exito' },
  RECHAZADO: { texto: 'Rechazado', tono: 'neutro' },
}
type Vista = 'NUEVO' | 'EN_TRAMITE' | 'VENCIDOS' | 'CONVERTIDO' | 'RECHAZADO'

const RESULTADOS: { valor: string; texto: string }[] = [
  { valor: 'CONTESTO', texto: 'Contestó' }, { valor: 'NO_CONTESTO', texto: 'No contestó' },
  { valor: 'BUZON', texto: 'Buzón' }, { valor: 'VOLVER_A_LLAMAR', texto: 'Volver a llamar' },
  { valor: 'INTERESADO', texto: 'Interesado' }, { valor: 'NO_INTERESADO', texto: 'No interesado' },
  { valor: 'ENVIO_INFORMACION', texto: 'Envié información' }, { valor: 'AGENDO_REUNION', texto: 'Agendó reunión' },
  { valor: 'NUMERO_ERRADO', texto: 'Número errado' },
]
const MOTIVOS = ['No le interesa', 'Sin presupuesto', 'Ya tiene proveedor', 'No es el perfil de cliente',
  'Datos errados o no se pudo contactar', 'Empresa cerrada o inactiva', 'Otro']
const CUANDO: { texto: string; dias: number }[] = [
  { texto: 'Mañana', dias: 1 }, { texto: 'En 3 días', dias: 3 }, { texto: 'En una semana', dias: 7 },
  { texto: 'En un mes', dias: 30 },
]

// El servidor guarda en UTC sin zona: se agrega la Z solo si falta.
const fecha = (iso?: string | null) => (iso ? new Date(/[zZ]|[+-]\d\d:\d\d$/.test(iso) ? iso : iso + 'Z') : null)
const corta = (iso?: string | null) => {
  const d = fecha(iso)
  return d ? d.toLocaleDateString('es-CO', { day: 'numeric', month: 'short' }) + ' ' +
    d.toLocaleTimeString('es-CO', { hour: 'numeric', minute: '2-digit' }) : ''
}
const vencida = (p: Prospecto) => {
  const d = fecha(p.proxima_accion_en)
  return !!d && d.getTime() <= Date.now() && (p.estado === 'NUEVO' || p.estado === 'EN_TRAMITE')
}
const digitos = (t?: string | null) => (t || '').replace(/\D/g, '')

export default function ProspeccionAdmin() {
  const { color } = useTema()
  const borde = useSafeAreaInsets()
  const { api, puede } = useSesionAdmin()
  const [vista, setVista] = useState<Vista>('NUEVO')
  const [buscar, setBuscar] = useState('')
  const [lista, setLista] = useState<Prospecto[]>([])
  const [total, setTotal] = useState(0)
  const [resumen, setResumen] = useState<Resumen | null>(null)
  const [cargando, setCargando] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [abierto, setAbierto] = useState<Prospecto | null>(null)

  const params = useCallback((desde: number) => ({
    ...(vista === 'VENCIDOS' ? { vencidos: true } : { estado: vista }),
    ...(buscar.trim() ? { buscar: buscar.trim() } : {}),
    limite: 40, desplazamiento: desde,
  }), [vista, buscar])

  const cargar = useCallback(async (desde = 0) => {
    try {
      const [pag, res] = await Promise.all([
        api<{ total: number; filas: Prospecto[] }>('/prospeccion', { params: params(desde) }),
        desde ? Promise.resolve(null) : api<Resumen>('/prospeccion/resumen'),
      ])
      setLista(v => (desde ? [...v, ...pag.filas] : pag.filas))
      setTotal(pag.total)
      if (res) setResumen(res)
      setError(null)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudieron cargar los prospectos')
    } finally {
      setCargando(false)
    }
  }, [api, params])

  useEffect(() => {
    const t = setTimeout(() => { cargar(0) }, buscar ? 350 : 0)
    return () => clearTimeout(t)
  }, [cargar, buscar])

  const actualizado = (p: Prospecto) => {
    setAbierto(p)
    cargar(0)
  }

  const r = resumen
  const opciones: { valor: Vista; texto: string }[] = [
    { valor: 'NUEVO', texto: `Nuevos${r ? ` ${r.por_estado.NUEVO}` : ''}` },
    { valor: 'EN_TRAMITE', texto: `Trámite${r ? ` ${r.por_estado.EN_TRAMITE}` : ''}` },
    { valor: 'VENCIDOS', texto: `Vencidos${r ? ` ${r.vencidos}` : ''}` },
  ]

  return (
    <View style={{ flex: 1, backgroundColor: color.fondo }}>
      <ScrollView
        contentContainerStyle={{ paddingBottom: ESPACIO.e8 }}
        refreshControl={<RefreshControl refreshing={cargando} onRefresh={() => { setCargando(true); cargar(0) }} tintColor={color.acento} />}
      >
        <View style={{ paddingTop: borde.top + ESPACIO.e4, paddingBottom: ESPACIO.e6, paddingHorizontal: ESPACIO.e5, gap: ESPACIO.e2 }}>
          <FondoMarca radio={28} />
          <Texto variante="titulo" style={{ color: color.sobreMarca }}>Prospección</Texto>
          <Texto variante="nota" style={{ color: color.sobreMarcaSuave }}>
            {r ? `${r.por_estado.NUEVO} nuevos · ${r.por_estado.EN_TRAMITE} en trámite · ${r.por_estado.CONVERTIDO} leads` : 'Posibles clientes por llamar'}
          </Texto>
        </View>

        <View style={{ paddingHorizontal: ESPACIO.e4, marginTop: ESPACIO.e4, gap: ESPACIO.e3 }}>
          {!puede('prospeccion.ver') && !puede('prospeccion.gestionar') && (
            <Tarjeta elevacion={1}>
              <Texto variante="nota" tono="secundario">
                Si no ve prospectos, salga y vuelva a entrar para cargar sus permisos, o pida el permiso de prospección.
              </Texto>
            </Tarjeta>
          )}
          <Segmentado opciones={opciones} valor={(['NUEVO', 'EN_TRAMITE', 'VENCIDOS'] as Vista[]).includes(vista) ? vista : 'NUEVO'}
            onCambio={v => { setCargando(true); setVista(v) }} />
          <View style={{ flexDirection: 'row', gap: ESPACIO.e2 }}>
            {(['CONVERTIDO', 'RECHAZADO'] as const).map(v => {
              const sel = vista === v
              return (
                <Pressable key={v} onPress={() => { Haptics.selectionAsync(); setCargando(true); setVista(v) }}
                  style={{ paddingHorizontal: ESPACIO.e3, paddingVertical: 8, borderRadius: RADIO.total,
                           backgroundColor: sel ? color.acento : color.superficie, borderWidth: 1,
                           borderColor: sel ? color.acento : color.borde }}>
                  <Texto variante="nota" style={{ color: sel ? color.textoSobreAcento : color.textoSecundario }}>
                    {v === 'CONVERTIDO' ? `Leads${r ? ` ${r.por_estado.CONVERTIDO}` : ''}` : `Rechazados${r ? ` ${r.por_estado.RECHAZADO}` : ''}`}
                  </Texto>
                </Pressable>
              )
            })}
          </View>
          <Campo etiqueta="Buscar" valor={buscar} onCambio={setBuscar} icono={Search} placeholder="Empresa, contacto, NIT o teléfono" />
          {error && <Texto variante="nota" tono="peligro">{error}</Texto>}

          {!cargando && !lista.length && !error && (
            <EstadoVacio icono={Contact} titulo="No hay prospectos aquí"
              detalle="Se cargan desde la consola (Excel o la conexión por API) y aparecen como Nuevos." />
          )}

          {lista.map(p => (
            <Tarjeta key={p.id} elevacion={1} onPress={() => setAbierto(p)} style={{ gap: ESPACIO.e2 }}>
              <View style={{ flexDirection: 'row', alignItems: 'flex-start', gap: ESPACIO.e2 }}>
                <View style={{ flex: 1 }}>
                  <Texto variante="cuerpoFuerte" lineas={1}>{p.empresa}</Texto>
                  <Texto variante="nota" tono="secundario" lineas={1}>
                    {[p.contacto, p.ciudad, p.sector].filter(Boolean).join(' · ') || p.telefono || '—'}
                  </Texto>
                </View>
                <Chip texto={ESTADO[p.estado].texto} tono={ESTADO[p.estado].tono} />
              </View>
              {(p.proxima_accion || p.proxima_accion_en) && (
                <View style={{ flexDirection: 'row', alignItems: 'center', gap: 6 }}>
                  <Clock size={14} color={vencida(p) ? color.peligro : color.textoTerciario} />
                  <Texto variante="nota" tono={vencida(p) ? 'peligro' : 'secundario'} lineas={1}>
                    {p.proxima_accion || 'Seguimiento'}{p.proxima_accion_en ? ` · ${corta(p.proxima_accion_en)}` : ''}
                  </Texto>
                </View>
              )}
              {p.motivo_rechazo && <Texto variante="nota" tono="terciario">{p.motivo_rechazo}</Texto>}
            </Tarjeta>
          ))}

          {lista.length < total && (
            <Boton titulo={`Ver más (${total - lista.length})`} variante="secundario" onPress={() => cargar(lista.length)} />
          )}
        </View>
      </ScrollView>

      {/* La key reinicia el formulario al abrir otro prospecto. */}
      <Ficha key={abierto?.id ?? 'ninguno'} prospecto={abierto} onCerrar={() => setAbierto(null)} onCambio={actualizado} />
    </View>
  )
}

function Ficha({ prospecto: p, onCerrar, onCambio }: {
  prospecto: Prospecto | null; onCerrar: () => void; onCambio: (p: Prospecto) => void
}) {
  const { color } = useTema()
  const { api } = useSesionAdmin()
  const [modo, setModo] = useState<'ficha' | 'rechazo'>('ficha')
  const [tipo, setTipo] = useState('LLAMADA')
  const [resultado, setResultado] = useState('')
  const [nota, setNota] = useState('')
  const [proxima, setProxima] = useState('')
  const [dias, setDias] = useState<number | null>(null)
  const [guardando, setGuardando] = useState(false)

  if (!p) return <HojaInferior visible={false} onCerrar={onCerrar}><View /></HojaInferior>
  const abierto = p.estado === 'NUEVO' || p.estado === 'EN_TRAMITE'
  const tel = digitos(p.telefono)

  const abrir = (url: string) => Linking.openURL(url).catch(() => Alert.alert('No se pudo abrir', url))

  const ejecutar = async (accion: () => Promise<Prospecto>, mensaje: string) => {
    setGuardando(true)
    try {
      const n = await accion()
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success)
      onCambio(n)
      Alert.alert('Listo', mensaje)
    } catch (e) {
      Alert.alert('No se pudo', e instanceof Error ? e.message : 'Intente de nuevo')
    } finally {
      setGuardando(false)
    }
  }

  const guardarGestion = () => {
    const cuando = dias ? new Date(Date.now() + dias * 86400000) : null
    if (cuando) cuando.setHours(9, 0, 0, 0)
    ejecutar(() => api<Prospecto>(`/prospeccion/${p.id}/gestiones`, {
      metodo: 'POST',
      cuerpo: {
        tipo, resultado: resultado || null, nota: nota.trim() || null,
        proxima_accion: proxima.trim() || (cuando ? 'Seguimiento' : null),
        proxima_accion_en: cuando ? cuando.toISOString() : null,
      },
    }), p.estado === 'NUEVO' ? 'Gestión guardada: quedó en trámite.' : 'Gestión guardada.')
    setResultado(''); setNota(''); setProxima(''); setDias(null)
  }

  const convertir = () => Alert.alert('Convertir en lead', `¿Pasar «${p.empresa}» a Leads del CRM?`, [
    { text: 'Cancelar', style: 'cancel' },
    {
      text: 'Convertir', onPress: () => ejecutar(async () => {
        const r = await api<{ prospecto: Prospecto; lead_codigo: string }>(`/prospeccion/${p.id}/crm`, { metodo: 'POST' })
        return r.prospecto
      }, 'Quedó en Leads del CRM.'),
    },
  ])

  const rechazar = (motivo: string) => ejecutar(() => api<Prospecto>(`/prospeccion/${p.id}/estado`, {
    metodo: 'POST', cuerpo: { estado: 'RECHAZADO', motivo },
  }), 'Rechazado.')

  const reabrir = () => ejecutar(() => api<Prospecto>(`/prospeccion/${p.id}/estado`, {
    metodo: 'POST', cuerpo: { estado: 'EN_TRAMITE', nota: 'Reabierto desde la app' },
  }), 'Reabierto: quedó en trámite.')

  return (
    <HojaInferior visible onCerrar={onCerrar} titulo={p.empresa}>
      <ScrollView style={{ maxHeight: 560 }} contentContainerStyle={{ gap: ESPACIO.e3, paddingBottom: ESPACIO.e2 }}
        keyboardShouldPersistTaps="handled">
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: ESPACIO.e2, flexWrap: 'wrap' }}>
          <Chip texto={ESTADO[p.estado].texto} tono={ESTADO[p.estado].tono} />
          <Texto variante="nota" tono="secundario">
            {[p.contacto, p.cargo].filter(Boolean).join(' · ') || 'Sin contacto'}
          </Texto>
        </View>
        <Texto variante="nota" tono="terciario">
          {[p.nit && `NIT ${p.nit}`, p.sector, p.ciudad, p.tamano].filter(Boolean).join(' · ')}
          {p.lead_codigo ? `  ·  Lead ${p.lead_codigo}` : ''}
        </Texto>
        {p.notas ? <Texto variante="nota">{p.notas}</Texto> : null}

        {modo === 'rechazo' ? (
          <View style={{ gap: ESPACIO.e2 }}>
            <Texto variante="cuerpoFuerte">¿Por qué se rechaza?</Texto>
            {MOTIVOS.map(m => (
              <Boton key={m} titulo={m} variante="secundario" ancho cargando={guardando} onPress={() => rechazar(m)} />
            ))}
            <Boton titulo="Volver" variante="fantasma" onPress={() => setModo('ficha')} />
          </View>
        ) : (
          <>
            {/* Contactar en un toque */}
            <View style={{ flexDirection: 'row', gap: ESPACIO.e2, flexWrap: 'wrap' }}>
              {tel.length >= 7 && <Boton titulo="Llamar" icono={Phone} onPress={() => abrir(`tel:${tel}`)} />}
              {tel.length >= 7 && (
                <Boton titulo="WhatsApp" icono={MessageCircle} variante="secundario"
                  onPress={() => abrir(`https://wa.me/${tel.length === 10 ? '57' + tel : tel}`)} />
              )}
              {p.correo && <Boton titulo="Correo" icono={Mail} variante="secundario" onPress={() => abrir(`mailto:${p.correo}`)} />}
            </View>

            {abierto && (
              <View style={{ gap: ESPACIO.e2, padding: ESPACIO.e3, borderRadius: RADIO.xl, borderWidth: 1, borderColor: color.borde }}>
                <Texto variante="cuerpoFuerte">¿Qué pasó?</Texto>
                <Segmentado opciones={[{ valor: 'LLAMADA', texto: 'Llamada' }, { valor: 'WHATSAPP', texto: 'WhatsApp' },
                  { valor: 'CORREO', texto: 'Correo' }, { valor: 'NOTA', texto: 'Nota' }]} valor={tipo} onCambio={setTipo} />
                <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: ESPACIO.e2 }}>
                  {RESULTADOS.map(x => {
                    const sel = resultado === x.valor
                    return (
                      <Pressable key={x.valor} onPress={() => { Haptics.selectionAsync(); setResultado(sel ? '' : x.valor) }}
                        style={{ paddingHorizontal: ESPACIO.e3, paddingVertical: 7, borderRadius: RADIO.total,
                                 backgroundColor: sel ? color.acento : color.superficie, borderWidth: 1,
                                 borderColor: sel ? color.acento : color.borde }}>
                        <Texto variante="nota" style={{ color: sel ? color.textoSobreAcento : color.textoSecundario }}>{x.texto}</Texto>
                      </Pressable>
                    )
                  })}
                </View>
                <Campo etiqueta="Nota" valor={nota} onCambio={setNota} multilinea placeholder="Con quién habló, qué pidió…" />
                <Campo etiqueta="Próxima acción" valor={proxima} onCambio={setProxima} placeholder="Llamar de nuevo, enviar propuesta…" />
                <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: ESPACIO.e2 }}>
                  {CUANDO.map(c => {
                    const sel = dias === c.dias
                    return (
                      <Pressable key={c.dias} onPress={() => { Haptics.selectionAsync(); setDias(sel ? null : c.dias) }}
                        style={{ paddingHorizontal: ESPACIO.e3, paddingVertical: 7, borderRadius: RADIO.total,
                                 backgroundColor: sel ? color.acento : color.superficie, borderWidth: 1,
                                 borderColor: sel ? color.acento : color.borde }}>
                        <Texto variante="nota" style={{ color: sel ? color.textoSobreAcento : color.textoSecundario }}>{c.texto}</Texto>
                      </Pressable>
                    )
                  })}
                </View>
                <Boton titulo="Guardar gestión" ancho cargando={guardando} deshabilitado={!nota.trim() && !resultado}
                  onPress={guardarGestion} />
              </View>
            )}

            {abierto && (
              <View style={{ flexDirection: 'row', gap: ESPACIO.e2 }}>
                <View style={{ flex: 1 }}><Boton titulo="Convertir en lead" icono={Handshake} ancho onPress={convertir} /></View>
                <View style={{ flex: 1 }}><Boton titulo="Rechazar" icono={ThumbsDown} variante="peligro" ancho onPress={() => setModo('rechazo')} /></View>
              </View>
            )}
            {p.estado === 'RECHAZADO' && (
              <Boton titulo="Reabrir" icono={RotateCcw} variante="secundario" ancho cargando={guardando} onPress={reabrir} />
            )}
            {p.gestiones > 0 && (
              <Texto variante="nota" tono="terciario">
                {p.gestiones} gestión(es){p.ultima_gestion_en ? ` · la última el ${corta(p.ultima_gestion_en)}` : ''}. La historia
                completa está en la consola.
              </Texto>
            )}
          </>
        )}
      </ScrollView>
    </HojaInferior>
  )
}
