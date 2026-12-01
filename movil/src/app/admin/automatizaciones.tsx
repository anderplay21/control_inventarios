/**
 * Automatizaciones y difusión por Telegram y WhatsApp en TittanAdmin.
 *
 * Permite disparar el reporte de estatus inmediatamente, ver canales/operadores
 * vinculados y ejecutar o pausar reglas programadas.
 */
import { useCallback, useEffect, useState } from 'react'
import { Alert, Pressable, RefreshControl, ScrollView, View } from 'react-native'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import * as Haptics from 'expo-haptics'
import { BellRing, Play, Radio, Send, Users } from 'lucide-react-native'
import {
  Boton, Campo, Chip, ESPACIO, FondoMarca, RADIO, Seccion, Tarjeta, Texto, useTema,
} from '@/diseno'
import { useSesionAdmin } from '@/datos/adminSesion'

interface EstadoMsg {
  canales: { TELEGRAM: boolean; WHATSAPP: boolean }
  bot_telegram?: string | null
  puede_gestionar: boolean
  ia_admin: { activo: boolean; proveedor?: string | null; modelo?: string | null }
}

interface CanalItem {
  id: number
  alias: string
  tipo: string
  usuario_consola?: string | null
  telefono?: string | null
  telegram_vinculado: boolean
  permite_peticiones: boolean
  activo: boolean
}

interface AutoItem {
  id: number
  nombre: string
  tipo: string
  canal: string
  frecuencia: string
  hora_colombia: string
  activo: boolean
  ultimo_estado?: string | null
}

export default function AutomatizacionesAdminMovil() {
  const { color } = useTema()
  const borde = useSafeAreaInsets()
  const { api } = useSesionAdmin()
  const [estado, setEstado] = useState<EstadoMsg | null>(null)
  const [canales, setCanales] = useState<CanalItem[]>([])
  const [autos, setAutos] = useState<AutoItem[]>([])
  const [canalEnvio, setCanalEnvio] = useState<'TELEGRAM' | 'WHATSAPP' | 'AMBOS'>('TELEGRAM')
  const [nota, setNota] = useState('')
  const [cargando, setCargando] = useState(true)
  const [enviando, setEnviando] = useState(false)

  const cargar = useCallback(async (mostrarSpinner = false) => {
    if (mostrarSpinner) setCargando(true)
    try {
      const [est, chs, rules] = await Promise.all([
        api<EstadoMsg>('/plataforma/mensajeria/estado'),
        api<CanalItem[]>('/plataforma/mensajeria/canales'),
        api<AutoItem[]>('/plataforma/mensajeria/automatizaciones'),
      ])
      setEstado(est)
      setCanales(chs)
      setAutos(rules)
    } catch {
      // mantiene datos actuales
    } finally {
      setCargando(false)
    }
  }, [api])

  useEffect(() => {
    let vivo = true
    Promise.all([
      api<EstadoMsg>('/plataforma/mensajeria/estado'),
      api<CanalItem[]>('/plataforma/mensajeria/canales'),
      api<AutoItem[]>('/plataforma/mensajeria/automatizaciones'),
    ])
      .then(([est, chs, rules]) => {
        if (!vivo) return
        setEstado(est)
        setCanales(chs)
        setAutos(rules)
      })
      .catch(() => {})
      .finally(() => { if (vivo) setCargando(false) })
    return () => { vivo = false }
  }, [api])

  const enviarAhora = async () => {
    setEnviando(true)
    try {
      const r = await api<{ enviados: number; errores: number; detalles: string[] }>(
        '/plataforma/mensajeria/enviar-estatus',
        {
          metodo: 'POST',
          cuerpo: { canal: canalEnvio, destinatario_ids: [], mensaje: nota.trim() || undefined, incluir_estatus: true },
        },
      )
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success)
      setNota('')
      Alert.alert(
        r.enviados > 0 ? 'Estatus enviado' : 'Revisar envío',
        `${r.enviados} envío(s) exitoso(s), ${r.errores} error(es).\n${r.detalles.slice(0, 3).join('\n')}`,
      )
    } catch (e) {
      Alert.alert('Error', e instanceof Error ? e.message : 'No se pudo enviar')
    } finally {
      setEnviando(false)
    }
  }

  const ejecutarRegla = async (a: AutoItem) => {
    try {
      const r = await api<{ estado: string; enviados?: number }>(`/plataforma/mensajeria/automatizaciones/${a.id}/ejecutar`, {
        metodo: 'POST',
      })
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success)
      Alert.alert(a.nombre, `Resultado: ${r.estado} (${r.enviados ?? 0} envío(s)).`)
      cargar()
    } catch (e) {
      Alert.alert('Error', e instanceof Error ? e.message : 'No se pudo ejecutar')
    }
  }

  return (
    <ScrollView
      style={{ flex: 1, backgroundColor: color.fondo }}
      contentContainerStyle={{ paddingBottom: ESPACIO.e8 }}
      refreshControl={<RefreshControl refreshing={cargando} onRefresh={() => cargar(true)} tintColor={color.acento} />}
    >
      <View style={{ paddingTop: borde.top + ESPACIO.e4, paddingBottom: ESPACIO.e5, paddingHorizontal: ESPACIO.e5, gap: ESPACIO.e2 }}>
        <FondoMarca radio={28} />
        <Texto variante="titulo" style={{ color: color.sobreMarca }}>Telegram y WhatsApp</Texto>
        <Texto variante="nota" style={{ color: color.sobreMarcaSuave }}>
          Alertas programadas, estatus inmediato y peticiones bidireccionales
        </Texto>
      </View>

      <View style={{ paddingHorizontal: ESPACIO.e4, marginTop: ESPACIO.e4, gap: ESPACIO.e5 }}>
        {/* Estado de canales */}
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: ESPACIO.e2 }}>
          <Chip
            texto={estado?.canales.TELEGRAM ? `TG @${estado.bot_telegram ?? 'bot'}` : 'TG sin configurar'}
            tono={estado?.canales.TELEGRAM ? 'exito' : 'neutro'}
          />
          <Chip
            texto={estado?.canales.WHATSAPP ? 'WhatsApp activo' : 'WA sin configurar'}
            tono={estado?.canales.WHATSAPP ? 'exito' : 'neutro'}
          />
          <Chip
            texto={estado?.ia_admin.activo ? `IA ${estado.ia_admin.proveedor}` : 'IA sin clave'}
            tono={estado?.ia_admin.activo ? 'acento' : 'alerta'}
          />
        </View>

        {/* Envío inmediato */}
        <Tarjeta elevacion={2} style={{ gap: ESPACIO.e3 }}>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: ESPACIO.e2 }}>
            <Radio size={18} color={color.acento} />
            <Texto variante="cuerpoFuerte">Difundir estatus de plataforma ahora</Texto>
          </View>

          <View style={{ flexDirection: 'row', gap: ESPACIO.e2 }}>
            {(['TELEGRAM', 'WHATSAPP', 'AMBOS'] as const).map(ch => {
              const sel = canalEnvio === ch
              return (
                <Pressable
                  key={ch}
                  onPress={() => { Haptics.selectionAsync(); setCanalEnvio(ch) }}
                  style={{
                    flex: 1, alignItems: 'center', paddingVertical: 10, borderRadius: RADIO.medio,
                    backgroundColor: sel ? color.acento : color.hundida,
                  }}
                >
                  <Texto variante="nota" style={{ color: sel ? color.textoSobreAcento : color.textoSecundario }}>
                    {ch === 'AMBOS' ? 'Ambos' : ch === 'TELEGRAM' ? 'Telegram' : 'WhatsApp'}
                  </Texto>
                </Pressable>
              )
            })}
          </View>

          <Campo etiqueta="Nota opcional" valor={nota} onCambio={setNota} placeholder="Ej. Cierre operativo del día" />

          <Boton
            titulo="Enviar estatus ahora"
            icono={Send}
            ancho
            cargando={enviando}
            deshabilitado={canales.filter(c => c.activo).length === 0}
            onPress={enviarAhora}
          />
        </Tarjeta>

        {/* Reglas programadas */}
        <Seccion titulo={`AUTOMATIZACIONES (${autos.length})`}>
          <View style={{ gap: ESPACIO.e3 }}>
            {autos.map(a => (
              <Tarjeta key={a.id} elevacion={1} style={{ gap: ESPACIO.e2 }}>
                <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: ESPACIO.e2 }}>
                  <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8, flex: 1 }}>
                    <BellRing size={17} color={color.acento} />
                    <Texto variante="cuerpoFuerte" lineas={1}>{a.nombre}</Texto>
                  </View>
                  <Chip texto={a.activo ? 'Activa' : 'Pausada'} tono={a.activo ? 'exito' : 'neutro'} />
                </View>
                <Texto variante="nota" tono="secundario">
                  {a.tipo} · {a.canal} · {a.frecuencia} ({a.hora_colombia})
                </Texto>
                {estado?.puede_gestionar && (
                  <Boton titulo="Ejecutar ahora" variante="secundario" icono={Play} onPress={() => ejecutarRegla(a)} />
                )}
              </Tarjeta>
            ))}
            {!cargando && autos.length === 0 && (
              <Tarjeta elevacion={1}>
                <Texto variante="nota" tono="secundario">
                  Aún no hay reglas. Puede crear una desde el Copiloto IA (ej. «Programa un resumen diario a las 8am por Telegram»).
                </Texto>
              </Tarjeta>
            )}
          </View>
        </Seccion>

        {/* Destinatarios vinculados */}
        <Seccion titulo={`DESTINATARIOS Y OPERADORES (${canales.length})`}>
          <View style={{ gap: ESPACIO.e2 }}>
            {canales.map(c => (
              <Tarjeta key={c.id} elevacion={1} style={{ gap: 6 }}>
                <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
                  <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
                    <Users size={16} color={color.acento} />
                    <Texto variante="cuerpoFuerte">{c.alias}</Texto>
                  </View>
                  <Chip texto={c.telegram_vinculado ? 'TG listo' : 'Sin TG'} tono={c.telegram_vinculado ? 'exito' : 'neutro'} />
                </View>
                <Texto variante="nota" tono="secundario">
                  {[
                    c.usuario_consola && c.permite_peticiones ? `Bot: ${c.usuario_consola}` : null,
                    c.telefono ? `WA: ${c.telefono}` : null,
                    c.tipo === 'GRUPO_TELEGRAM' ? 'Grupo Telegram' : null,
                  ].filter(Boolean).join(' · ') || 'Destinatario configurado'}
                </Texto>
              </Tarjeta>
            ))}
          </View>
        </Seccion>
      </View>
    </ScrollView>
  )
}
