/**
 * Copiloto IA nativo de TittanAdmin.
 *
 * Ofrece la misma potencia que el bot de la consola web: opera con los permisos
 * exactos del usuario logueado, soporta Google Gemini y Anthropic Claude,
 * historial de conversaciones y tarjetas nativas de Confirmar / Cancelar.
 */
import { useCallback, useEffect, useMemo, useRef, useState, type ComponentRef } from 'react'
import {
  ActivityIndicator, KeyboardAvoidingView, Modal, Platform, Pressable,
  ScrollView, StyleSheet, TextInput, View,
} from 'react-native'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import * as Haptics from 'expo-haptics'
import {
  Check, History, PlusCircle, Send, ShieldCheck, Sparkles, X,
} from 'lucide-react-native'
import {
  Boton, Chip, ESPACIO, FondoMarca, FUENTE, RADIO, Tarjeta, Texto, TIPO, useTema,
} from '@/diseno'
import { useSesionAdmin } from '@/datos/adminSesion'

interface AccionPendiente {
  herramienta: string
  resumen: string
}

interface MensajeItem {
  rol: 'usuario' | 'asistente'
  texto: string
  accion?: AccionPendiente
  resuelta?: 'si' | 'no'
  error?: boolean
}

interface EstadoBot {
  activo: boolean
  proveedor?: string | null
  modelo?: string | null
  detalle?: string
}

interface ConvResumen {
  id: number
  titulo: string
  canal: string
  ultimo_en: string
}

export default function ChatAdminMovil() {
  const { color } = useTema()
  const borde = useSafeAreaInsets()
  const { perfil, api, puede } = useSesionAdmin()
  const [estado, setEstado] = useState<EstadoBot | null>(null)
  const [conversacionId, setConversacionId] = useState<number | null>(null)
  const [conversaciones, setConversaciones] = useState<ConvResumen[]>([])
  const [verHistorial, setVerHistorial] = useState(false)
  const [mensajes, setMensajes] = useState<MensajeItem[]>([])
  const [entrada, setEntrada] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const scrollRef = useRef<ComponentRef<typeof ScrollView>>(null)

  const sugerencias = useMemo(() => {
    const arr = ['Dame el estatus completo de la plataforma hoy']
    if (puede('contabilidad.ver')) arr.push('¿Qué empresas están en mora?')
    if (puede('soporte.ver')) arr.push('Resumen de tickets críticos sin responder')
    arr.push('Envía el estatus por Telegram a los destinatarios activos')
    return arr
  }, [puede])

  const cargarMeta = useCallback(async () => {
    try {
      const [est, convs] = await Promise.all([
        api<EstadoBot>('/plataforma/bot/estado'),
        api<ConvResumen[]>('/plataforma/bot/conversaciones'),
      ])
      setEstado(est)
      setConversaciones(convs)
    } catch {
      // ignora si sin red
    }
  }, [api])

  useEffect(() => { cargarMeta() }, [cargarMeta])

  useEffect(() => {
    setTimeout(() => scrollRef.current?.scrollToEnd({ animated: true }), 80)
  }, [mensajes, ocupado])

  const nuevaConversacion = () => {
    Haptics.selectionAsync()
    setConversacionId(null)
    setMensajes([])
    setVerHistorial(false)
  }

  const abrirConversacion = async (cid: number) => {
    setOcupado(true)
    setVerHistorial(false)
    try {
      const d = await api<{
        id: number
        pendiente?: AccionPendiente | null
        mensajes: { rol: 'usuario' | 'asistente'; texto: string }[]
      }>(`/plataforma/bot/conversaciones/${cid}`)
      setConversacionId(d.id)
      const lista: MensajeItem[] = d.mensajes.map(m => ({ rol: m.rol, texto: m.texto }))
      if (d.pendiente && lista.length > 0 && lista[lista.length - 1]!.rol === 'asistente') {
        lista[lista.length - 1]!.accion = d.pendiente
      }
      setMensajes(lista)
    } catch (e) {
      setMensajes([{ rol: 'asistente', texto: e instanceof Error ? e.message : 'Error cargando chat', error: true }])
    } finally {
      setOcupado(false)
    }
  }

  const enviar = async (textoDirecto?: string) => {
    const msg = (textoDirecto ?? entrada).trim()
    if (!msg || ocupado) return
    Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light)
    setEntrada('')
    setMensajes(prev => [
      ...prev.map(m => (m.accion && !m.resuelta ? { ...m, resuelta: 'no' as const } : m)),
      { rol: 'usuario', texto: msg },
    ])
    setOcupado(true)
    try {
      const r = await api<{ conversacion_id: number; texto: string; accion?: AccionPendiente }>(
        '/plataforma/bot/mensaje',
        { metodo: 'POST', cuerpo: { mensaje: msg, conversacion_id: conversacionId, canal: 'APP' } },
      )
      setConversacionId(r.conversacion_id)
      setMensajes(prev => [...prev, { rol: 'asistente', texto: r.texto, accion: r.accion }])
      cargarMeta()
    } catch (e) {
      setMensajes(prev => [
        ...prev,
        { rol: 'asistente', texto: e instanceof Error ? e.message : 'No se pudo obtener respuesta', error: true },
      ])
    } finally {
      setOcupado(false)
    }
  }

  const confirmar = async (idx: number, aceptar: boolean) => {
    if (!conversacionId || ocupado) return
    Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Medium)
    setOcupado(true)
    setMensajes(prev => prev.map((m, i) => (i === idx ? { ...m, resuelta: aceptar ? 'si' : 'no' } : m)))
    try {
      const r = await api<{ texto: string; exito: boolean }>(
        '/plataforma/bot/confirmar',
        { metodo: 'POST', cuerpo: { conversacion_id: conversacionId, aceptar, canal: 'APP' } },
      )
      setMensajes(prev => [...prev, { rol: 'asistente', texto: r.texto, error: aceptar && !r.exito }])
    } catch (e) {
      setMensajes(prev => [
        ...prev,
        { rol: 'asistente', texto: e instanceof Error ? e.message : 'Error confirmando acción', error: true },
      ])
    } finally {
      setOcupado(false)
    }
  }

  return (
    <KeyboardAvoidingView
      style={{ flex: 1, backgroundColor: color.fondo }}
      behavior={Platform.OS === 'ios' ? 'padding' : 'height'}
    >
      {/* Cabecera */}
      <View style={{
        paddingTop: borde.top + ESPACIO.e3,
        paddingBottom: ESPACIO.e4,
        paddingHorizontal: ESPACIO.e4,
        gap: ESPACIO.e2,
      }}>
        <FondoMarca radio={24} />
        <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' }}>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: ESPACIO.e2, flex: 1 }}>
            <View style={{
              width: 38, height: 38, borderRadius: RADIO.medio, backgroundColor: color.cristal,
              alignItems: 'center', justifyContent: 'center',
            }}>
              <Sparkles size={20} color={color.sobreMarca} />
            </View>
            <View style={{ flex: 1 }}>
              <Texto variante="subtitulo" style={{ color: color.sobreMarca }}>Copiloto IA</Texto>
              <Texto variante="nota" style={{ color: color.sobreMarcaSuave }} lineas={1}>
                {estado?.activo
                  ? `${estado.proveedor === 'gemini' ? 'Gemini' : 'Claude'} · ${estado.modelo}`
                  : 'Pendiente de API Key en servidor'}
              </Texto>
            </View>
          </View>
          <View style={{ flexDirection: 'row', gap: ESPACIO.e2 }}>
            <Pressable
              accessibilityLabel="Historial"
              onPress={() => setVerHistorial(true)}
              style={{
                width: 38, height: 38, borderRadius: RADIO.total, backgroundColor: color.cristal,
                alignItems: 'center', justifyContent: 'center',
              }}
            >
              <History size={18} color={color.sobreMarca} />
            </Pressable>
            <Pressable
              accessibilityLabel="Nueva conversación"
              onPress={nuevaConversacion}
              style={{
                width: 38, height: 38, borderRadius: RADIO.total, backgroundColor: color.cristal,
                alignItems: 'center', justifyContent: 'center',
              }}
            >
              <PlusCircle size={18} color={color.sobreMarca} />
            </Pressable>
          </View>
        </View>

        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 6 }}>
          <ShieldCheck size={13} color={color.exitoSobreMarca} />
          <Texto variante="mini" style={{ color: color.sobreMarcaSuave }}>
            ACTUANDO CON ROL {perfil?.rol ?? 'OPERADOR'} ({perfil?.permisos.length ?? 0} PERMISOS)
          </Texto>
        </View>
      </View>

      {/* Mensajes */}
      <ScrollView
        ref={scrollRef}
        style={{ flex: 1 }}
        contentContainerStyle={{ padding: ESPACIO.e4, gap: ESPACIO.e3, flexGrow: 1 }}
        keyboardShouldPersistTaps="handled"
      >
        {estado && !estado.activo && (
          <Tarjeta elevacion={1} style={{ borderLeftWidth: 4, borderLeftColor: color.alerta }}>
            <Texto variante="nota" tono="alerta">
              {estado.detalle || 'Configure GEMINI_API_KEY o TITTANBOT_API_KEY en el servidor.'}
            </Texto>
          </Tarjeta>
        )}

        {mensajes.length === 0 && (
          <View style={{ flex: 1, justifyContent: 'center', gap: ESPACIO.e3, paddingVertical: ESPACIO.e4 }}>
            <Texto variante="subtitulo">¿Qué necesita consultar o automatizar?</Texto>
            <Texto variante="nota" tono="secundario">
              Puedo consultar empresas, cartera, soporte, fallos, enviar estatus por Telegram o WhatsApp y programar alertas respetando sus permisos.
            </Texto>
            <View style={{ gap: ESPACIO.e2 }}>
              {sugerencias.map(s => (
                <Pressable
                  key={s}
                  disabled={ocupado || (estado !== null && !estado.activo)}
                  onPress={() => enviar(s)}
                  style={({ pressed }) => ({
                    padding: ESPACIO.e3, borderRadius: RADIO.grande,
                    backgroundColor: pressed ? color.hundida : color.superficie,
                    borderWidth: 1, borderColor: color.borde,
                  })}
                >
                  <Texto variante="nota">{s}</Texto>
                </Pressable>
              ))}
            </View>
          </View>
        )}

        {mensajes.map((m, idx) => {
          const mio = m.rol === 'usuario'
          return (
            <View key={idx} style={{ alignItems: mio ? 'flex-end' : 'flex-start' }}>
              <View style={{
                maxWidth: '88%', paddingHorizontal: ESPACIO.e4, paddingVertical: ESPACIO.e3,
                borderRadius: RADIO.grande,
                borderBottomRightRadius: mio ? 6 : RADIO.grande,
                borderBottomLeftRadius: mio ? RADIO.grande : 6,
                backgroundColor: mio ? color.acento : m.error ? color.peligroSuave : color.superficie,
                borderWidth: mio ? 0 : StyleSheet.hairlineWidth,
                borderColor: color.borde,
                gap: ESPACIO.e2,
              }}>
                <Texto style={{ color: mio ? color.textoSobreAcento : m.error ? color.peligro : color.texto }}>
                  {m.texto.replace(/\*\*/g, '')}
                </Texto>

                {m.accion && (
                  <View style={{
                    marginTop: 4, padding: ESPACIO.e3, borderRadius: RADIO.medio,
                    backgroundColor: color.fondo, borderWidth: 1, borderColor: color.acento, gap: ESPACIO.e2,
                  }}>
                    <Texto variante="mini" tono="acento">CONFIRMAR ACCIÓN</Texto>
                    <Texto variante="nota">{m.accion.resumen}</Texto>
                    {!m.resuelta ? (
                      <View style={{ flexDirection: 'row', gap: ESPACIO.e2, marginTop: 4 }}>
                        <Boton titulo="Confirmar" icono={Check} deshabilitado={ocupado} onPress={() => confirmar(idx, true)} />
                        <Boton titulo="Cancelar" variante="fantasma" deshabilitado={ocupado} onPress={() => confirmar(idx, false)} />
                      </View>
                    ) : (
                      <Chip texto={m.resuelta === 'si' ? 'Confirmada' : 'Cancelada'} tono={m.resuelta === 'si' ? 'exito' : 'neutro'} />
                    )}
                  </View>
                )}
              </View>
            </View>
          )
        })}

        {ocupado && (
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: ESPACIO.e2, paddingHorizontal: ESPACIO.e2 }}>
            <ActivityIndicator size="small" color={color.acento} />
            <Texto variante="nota" tono="secundario">Consultando la plataforma…</Texto>
          </View>
        )}
      </ScrollView>

      {/* Entrada de mensaje */}
      <View style={{
        flexDirection: 'row', alignItems: 'flex-end', gap: ESPACIO.e2,
        paddingHorizontal: ESPACIO.e3, paddingVertical: ESPACIO.e2,
        backgroundColor: color.superficie, borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: color.borde,
      }}>
        <TextInput
          value={entrada}
          onChangeText={setEntrada}
          placeholder="Escriba su consulta o petición…"
          placeholderTextColor={color.textoTerciario}
          multiline
          editable={!ocupado && (estado === null || estado.activo)}
          style={[TIPO.cuerpo, {
            flex: 1, maxHeight: 110, minHeight: 44, paddingHorizontal: ESPACIO.e3, paddingVertical: 10,
            borderRadius: RADIO.grande, backgroundColor: color.fondo, color: color.texto,
            borderWidth: 1, borderColor: color.borde, fontFamily: FUENTE.regular,
          }]}
        />
        <Pressable
          accessibilityLabel="Enviar mensaje"
          disabled={ocupado || !entrada.trim() || (estado !== null && !estado.activo)}
          onPress={() => enviar()}
          style={{
            width: 46, height: 46, borderRadius: RADIO.total, alignItems: 'center', justifyContent: 'center',
            backgroundColor: !entrada.trim() || ocupado ? color.hundida : color.acento,
          }}
        >
          <Send size={19} color={!entrada.trim() || ocupado ? color.textoTerciario : color.textoSobreAcento} />
        </Pressable>
      </View>

      {/* Modal de historial */}
      <Modal visible={verHistorial} transparent animationType="slide" onRequestClose={() => setVerHistorial(false)}>
        <View style={{ flex: 1, justifyContent: 'flex-end', backgroundColor: color.velo }}>
          <View style={{
            maxHeight: '70%', backgroundColor: color.superficie,
            borderTopLeftRadius: RADIO.xl, borderTopRightRadius: RADIO.xl,
            padding: ESPACIO.e5, paddingBottom: borde.bottom + ESPACIO.e4, gap: ESPACIO.e3,
          }}>
            <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
              <Texto variante="subtitulo">Conversaciones recientes</Texto>
              <Pressable onPress={() => setVerHistorial(false)} hitSlop={10}>
                <X size={22} color={color.textoSecundario} />
              </Pressable>
            </View>
            <ScrollView contentContainerStyle={{ gap: ESPACIO.e2 }}>
              {conversaciones.length === 0 ? (
                <Texto variante="nota" tono="secundario">Sin conversaciones previas.</Texto>
              ) : conversaciones.map(c => (
                <Tarjeta key={c.id} elevacion={1} onPress={() => abrirConversacion(c.id)} style={{ gap: 4 }}>
                  <Texto variante="cuerpoFuerte" lineas={1}>{c.titulo || `Chat #${c.id}`}</Texto>
                  <Texto variante="nota" tono="terciario">{c.canal} · {new Date(c.ultimo_en).toLocaleDateString('es-CO')}</Texto>
                </Tarjeta>
              ))}
            </ScrollView>
          </View>
        </View>
      </Modal>
    </KeyboardAvoidingView>
  )
}
