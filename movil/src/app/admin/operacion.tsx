/**
 * Operación diaria en TittanAdmin: Soporte (tickets + respuesta rápida),
 * Prospectos de landing (pasar a CRM), Fallos UI (convertir a incidencia)
 * y Proyectos.
 */
import { useCallback, useEffect, useState } from 'react'
import { Alert, Modal, Pressable, RefreshControl, ScrollView, View } from 'react-native'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import * as Haptics from 'expo-haptics'
import { AlertTriangle, FolderKanban, LifeBuoy, Send, UserPlus, X } from 'lucide-react-native'
import {
  Boton, Campo, Chip, ESPACIO, FondoMarca, RADIO, Seccion, Tarjeta, Texto, useTema,
} from '@/diseno'
import { useSesionAdmin } from '@/datos/adminSesion'

type Vista = 'SOPORTE' | 'PROSPECTOS' | 'FALLOS' | 'PROYECTOS'

interface TicketItem {
  id: number
  numero: string
  asunto: string
  estado: string
  criticidad: string
  cliente_codigo: string
  asignado_a?: string | null
  mensajes: number
}

interface ProspectoItem {
  id: number
  nombre: string
  correo: string
  empresa?: string | null
  mensaje: string
  estado: string
}

interface FalloItem {
  firma: string
  mensaje: string
  veces?: number
  cantidad?: number
  empresa?: string | null
}

interface ProyectoItem {
  id: number
  clave: string
  nombre: string
  abiertas: number
  total: number
}

export default function OperacionAdmin() {
  const { color } = useTema()
  const borde = useSafeAreaInsets()
  const { api, puede } = useSesionAdmin()
  const [vista, setVista] = useState<Vista>('SOPORTE')
  const [tickets, setTickets] = useState<TicketItem[]>([])
  const [prospectos, setProspectos] = useState<ProspectoItem[]>([])
  const [fallos, setFallos] = useState<FalloItem[]>([])
  const [proyectos, setProyectos] = useState<ProyectoItem[]>([])
  const [cargando, setCargando] = useState(true)
  const [ticketActivo, setTicketActivo] = useState<TicketItem | null>(null)
  const [respuesta, setRespuesta] = useState('')
  const [interno, setInterno] = useState(false)
  const [enviando, setEnviando] = useState(false)

  const cargar = useCallback(async (mostrarSpinner = false) => {
    if (mostrarSpinner) setCargando(true)
    try {
      if (vista === 'SOPORTE' && puede('soporte.ver')) {
        setTickets(await api<TicketItem[]>('/soporte/cola'))
      } else if (vista === 'PROSPECTOS' && (puede('soporte.ver') || puede('comercial.ver'))) {
        setProspectos(await api<ProspectoItem[]>('/soporte/prospectos'))
      } else if (vista === 'FALLOS' && (puede('empresas.ver') || puede('soporte.ver'))) {
        setFallos(await api<FalloItem[]>('/plataforma/fallos', { params: { dias: 14, incluir_atendidos: false } }))
      } else if (vista === 'PROYECTOS' && puede('gestion.ver')) {
        setProyectos(await api<ProyectoItem[]>('/gestion/proyectos'))
      }
    } catch {
      // mantiene el estado anterior
    } finally {
      setCargando(false)
    }
  }, [api, puede, vista])

  useEffect(() => {
    let vivo = true
    const tarea = vista === 'SOPORTE' && puede('soporte.ver')
      ? api<TicketItem[]>('/soporte/cola').then(d => { if (vivo) setTickets(d) })
      : vista === 'PROSPECTOS' && (puede('soporte.ver') || puede('comercial.ver'))
        ? api<ProspectoItem[]>('/soporte/prospectos').then(d => { if (vivo) setProspectos(d) })
        : vista === 'FALLOS' && (puede('empresas.ver') || puede('soporte.ver'))
          ? api<FalloItem[]>('/plataforma/fallos', { params: { dias: 14, incluir_atendidos: false } }).then(d => { if (vivo) setFallos(d) })
          : vista === 'PROYECTOS' && puede('gestion.ver')
            ? api<ProyectoItem[]>('/gestion/proyectos').then(d => { if (vivo) setProyectos(d) })
            : Promise.resolve()
    tarea.catch(() => {}).finally(() => { if (vivo) setCargando(false) })
    return () => { vivo = false }
  }, [api, puede, vista])

  const responderTicket = async () => {
    if (!ticketActivo || !respuesta.trim() || enviando) return
    setEnviando(true)
    try {
      await api(`/soporte/cola/${ticketActivo.id}/mensajes`, {
        metodo: 'POST',
        cuerpo: { cuerpo: respuesta.trim(), interno },
      })
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success)
      setRespuesta('')
      setTicketActivo(null)
      cargar()
    } catch (e) {
      Alert.alert('Error', e instanceof Error ? e.message : 'No se pudo enviar la respuesta')
    } finally {
      setEnviando(false)
    }
  }

  const pasarCrm = async (p: ProspectoItem) => {
    try {
      const r = await api<{ lead_codigo: string }>(`/soporte/prospectos/${p.id}/crm`, { metodo: 'POST' })
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success)
      Alert.alert('Listo', `Prospecto pasado al CRM (${r.lead_codigo}).`)
      cargar()
    } catch (e) {
      Alert.alert('Error', e instanceof Error ? e.message : 'No se pudo convertir')
    }
  }

  const falloAIncidencia = async (f: FalloItem) => {
    try {
      await api('/plataforma/fallos/incidencia', { metodo: 'POST', cuerpo: { firma: f.firma } })
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success)
      Alert.alert('Incidencia creada', 'El fallo quedó registrado en Gestión de Proyectos.')
      cargar()
    } catch (e) {
      Alert.alert('Error', e instanceof Error ? e.message : 'No se pudo crear la incidencia')
    }
  }

  return (
    <View style={{ flex: 1, backgroundColor: color.fondo }}>
      <ScrollView
        contentContainerStyle={{ paddingBottom: ESPACIO.e8 }}
        refreshControl={<RefreshControl refreshing={cargando} onRefresh={() => cargar(true)} tintColor={color.acento} />}
      >
        <View style={{ paddingTop: borde.top + ESPACIO.e4, paddingBottom: ESPACIO.e5, paddingHorizontal: ESPACIO.e5, gap: ESPACIO.e3 }}>
          <FondoMarca radio={28} />
          <Texto variante="titulo" style={{ color: color.sobreMarca }}>Operación</Texto>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: ESPACIO.e2 }}>
            {([
              ['SOPORTE', 'Soporte'],
              ['PROSPECTOS', 'Prospectos'],
              ['FALLOS', 'Fallos UI'],
              ['PROYECTOS', 'Proyectos'],
            ] as const).map(([k, lbl]) => {
              const sel = vista === k
              return (
                <Pressable
                  key={k}
                  onPress={() => { Haptics.selectionAsync(); setVista(k) }}
                  style={{
                    paddingHorizontal: ESPACIO.e3, paddingVertical: 7, borderRadius: RADIO.total,
                    backgroundColor: sel ? color.acento : color.cristal,
                    borderWidth: 1, borderColor: sel ? color.acento : color.cristalBorde,
                  }}
                >
                  <Texto variante="nota" style={{ color: color.sobreMarca }}>{lbl}</Texto>
                </Pressable>
              )
            })}
          </View>
        </View>

        <View style={{ paddingHorizontal: ESPACIO.e4, marginTop: ESPACIO.e4, gap: ESPACIO.e3 }}>
          {vista === 'SOPORTE' && (
            <Seccion titulo={`COLA DE SOPORTE (${tickets.length})`}>
              <View style={{ gap: ESPACIO.e3 }}>
                {tickets.map(t => (
                  <Tarjeta
                    key={t.id}
                    elevacion={1}
                    onPress={puede('soporte.atender') ? () => { setTicketActivo(t); setRespuesta(''); setInterno(false) } : undefined}
                    style={{ gap: ESPACIO.e2 }}
                  >
                    <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
                      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 6 }}>
                        <LifeBuoy size={16} color={color.acento} />
                        <Texto variante="nota" tono="acento">{t.numero} · {t.cliente_codigo}</Texto>
                      </View>
                      <Chip
                        texto={t.criticidad}
                        tono={t.criticidad === 'CRITICA' ? 'peligro' : t.criticidad === 'ALTA' ? 'alerta' : 'neutro'}
                      />
                    </View>
                    <Texto variante="cuerpoFuerte">{t.asunto}</Texto>
                    <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
                      <Chip texto={t.estado} tono="acento" punto={false} />
                      <Texto variante="nota" tono="terciario">{t.mensajes} msj · {t.asignado_a || 'Sin asignar'}</Texto>
                    </View>
                  </Tarjeta>
                ))}
                {!cargando && tickets.length === 0 && (
                  <Tarjeta elevacion={1}><Texto variante="nota" tono="secundario">Sin tickets en la cola.</Texto></Tarjeta>
                )}
              </View>
            </Seccion>
          )}

          {vista === 'PROSPECTOS' && (
            <Seccion titulo={`PROSPECTOS LANDING (${prospectos.length})`}>
              <View style={{ gap: ESPACIO.e3 }}>
                {prospectos.map(p => (
                  <Tarjeta key={p.id} elevacion={1} style={{ gap: ESPACIO.e2 }}>
                    <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
                      <Texto variante="cuerpoFuerte">{p.nombre}</Texto>
                      <Chip texto={p.estado} tono={p.estado === 'NUEVO' ? 'acento' : 'exito'} />
                    </View>
                    <Texto variante="nota" tono="secundario">{p.empresa ? `${p.empresa} · ` : ''}{p.correo}</Texto>
                    <Texto variante="nota" lineas={3}>{p.mensaje}</Texto>
                    {p.estado !== 'EN_CRM' && (puede('soporte.atender') || puede('comercial.editar')) && (
                      <Boton titulo="Pasar al CRM" variante="secundario" icono={UserPlus} onPress={() => pasarCrm(p)} />
                    )}
                  </Tarjeta>
                ))}
                {!cargando && prospectos.length === 0 && (
                  <Tarjeta elevacion={1}><Texto variante="nota" tono="secundario">Sin prospectos registrados.</Texto></Tarjeta>
                )}
              </View>
            </Seccion>
          )}

          {vista === 'FALLOS' && (
            <Seccion titulo={`FALLOS DE NAVEGADOR (${fallos.length})`}>
              <View style={{ gap: ESPACIO.e3 }}>
                {fallos.map(f => (
                  <Tarjeta key={f.firma} elevacion={1} style={{ gap: ESPACIO.e2 }}>
                    <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
                      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 6 }}>
                        <AlertTriangle size={16} color={color.alerta} />
                        <Texto variante="nota" tono="secundario">{f.empresa || 'Portal'}</Texto>
                      </View>
                      <Chip texto={`${f.veces ?? f.cantidad ?? 1}x`} tono="alerta" punto={false} />
                    </View>
                    <Texto variante="cuerpoFuerte" lineas={3}>{f.mensaje}</Texto>
                    {puede('gestion.trabajar') && (
                      <Boton titulo="Crear incidencia" variante="secundario" onPress={() => falloAIncidencia(f)} />
                    )}
                  </Tarjeta>
                ))}
                {!cargando && fallos.length === 0 && (
                  <Tarjeta elevacion={1}><Texto variante="nota" tono="exito">Sin fallos abiertos en los últimos 14 días.</Texto></Tarjeta>
                )}
              </View>
            </Seccion>
          )}

          {vista === 'PROYECTOS' && (
            <Seccion titulo={`PROYECTOS INTERNOS (${proyectos.length})`}>
              <View style={{ gap: ESPACIO.e3 }}>
                {proyectos.map(pr => (
                  <Tarjeta key={pr.id} elevacion={1} style={{ gap: ESPACIO.e2 }}>
                    <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
                      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
                        <FolderKanban size={18} color={color.acento} />
                        <Texto variante="cuerpoFuerte">{pr.nombre}</Texto>
                      </View>
                      <Chip texto={pr.clave} tono="acento" punto={false} />
                    </View>
                    <Texto variante="nota" tono="secundario">{pr.abiertas} incidencia(s) abierta(s) de {pr.total}</Texto>
                  </Tarjeta>
                ))}
              </View>
            </Seccion>
          )}
        </View>
      </ScrollView>

      {/* Modal de respuesta rápida de ticket */}
      <Modal visible={!!ticketActivo} transparent animationType="slide" onRequestClose={() => setTicketActivo(null)}>
        <View style={{ flex: 1, justifyContent: 'flex-end', backgroundColor: color.velo }}>
          <View style={{
            backgroundColor: color.superficie, borderTopLeftRadius: RADIO.xl, borderTopRightRadius: RADIO.xl,
            padding: ESPACIO.e5, paddingBottom: borde.bottom + ESPACIO.e5, gap: ESPACIO.e4,
          }}>
            <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
              <Texto variante="subtitulo">Responder {ticketActivo?.numero}</Texto>
              <Pressable onPress={() => setTicketActivo(null)} hitSlop={10}>
                <X size={22} color={color.textoSecundario} />
              </Pressable>
            </View>
            <Texto variante="nota" tono="secundario">{ticketActivo?.asunto}</Texto>
            <Campo etiqueta="Mensaje" valor={respuesta} onCambio={setRespuesta} multilinea placeholder="Escriba su respuesta o nota interna…" />
            <Pressable
              onPress={() => setInterno(v => !v)}
              style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingVertical: 4 }}
            >
              <Texto variante="nota">Guardar como nota interna (el cliente no la ve)</Texto>
              <Chip texto={interno ? 'Interna' : 'Pública'} tono={interno ? 'alerta' : 'exito'} />
            </Pressable>
            <Boton titulo="Enviar respuesta" icono={Send} ancho cargando={enviando} deshabilitado={!respuesta.trim()} onPress={responderTicket} />
          </View>
        </View>
      </Modal>
    </View>
  )
}
