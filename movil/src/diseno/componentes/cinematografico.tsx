/**
 * Componentes cinematográficos nativos («luz azul sobre acero oscuro») para la
 * app móvil: cabecera iluminada, tarjeta «Tu siguiente trabajo», barra de
 * pestañas flotante tipo isla con píldora activa, transiciones Reanimated 4 y
 * haptics. Todos los colores salen de `useTema()` y `tokens.ts`.
 */
import { useEffect, useState, type ReactNode } from 'react'
import { AccessibilityInfo, Pressable, StyleSheet, View } from 'react-native'
import Animated, {
  Easing, useAnimatedStyle, useSharedValue, withTiming,
} from 'react-native-reanimated'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import * as Haptics from 'expo-haptics'
import type { LucideIcon } from 'lucide-react-native'
import { useTema, type PreferenciaModo } from '../tema'
import { ESPACIO, RADIO } from '../tokens'
import { Texto } from './base'
import { FondoMarca } from './marca'

const CURVA = Easing.bezier(0.22, 1, 0.36, 1)

/** Respeta `AccessibilityInfo.isReduceMotionEnabled` en toda la app móvil. */
export function useMovimientoReducidoMovil(): boolean {
  const [reducido, setReducido] = useState(false)

  useEffect(() => {
    let vivo = true
    AccessibilityInfo.isReduceMotionEnabled()
      .then(v => { if (vivo) setReducido(v) })
      .catch(() => {})

    const sub = AccessibilityInfo.addEventListener('reduceMotionChanged', v => {
      if (vivo) setReducido(v)
    })
    return () => {
      vivo = false
      sub?.remove?.()
    }
  }, [])

  return reducido
}

/** Vibración háptica al completar una tarea. */
export function vibrarTareaCompletada() {
  Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success).catch(() => {})
}

/** Vibración háptica suave para selección de pestaña o tarjeta. */
export function vibrarSeleccion() {
  Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light).catch(() => {})
}

/** Transición de entrada con fundido + escala (Reanimated 4) para cambios de jerarquía. */
export function EntradaJerarquia({ children }: { children: ReactNode }) {
  const reducido = useMovimientoReducidoMovil()
  const opacidad = useSharedValue(reducido ? 1 : 0)
  const escala = useSharedValue(reducido ? 1 : 0.96)

  useEffect(() => {
    if (reducido) {
      opacidad.value = 1
      escala.value = 1
      return
    }
    opacidad.value = withTiming(1, { duration: 220, easing: CURVA })
    escala.value = withTiming(1, { duration: 220, easing: CURVA })
  }, [escala, opacidad, reducido])

  const estilo = useAnimatedStyle(() => ({
    opacity: opacidad.value,
    transform: [{ scale: escala.value }],
  }))

  return <Animated.View style={estilo}>{children}</Animated.View>
}

/** Cabecera oscura iluminada con el resplandor del acento azul. */
export function CabeceraIluminada({
  sobretitulo,
  titulo,
  derecha,
  children,
}: {
  sobretitulo?: string
  titulo: string
  derecha?: ReactNode
  children?: ReactNode
}) {
  const { color } = useTema()
  const insets = useSafeAreaInsets()

  return (
    <View style={[estilos.cabecera, { paddingTop: insets.top + ESPACIO.e4 }]}>
      <FondoMarca />
      <View style={estilos.cabeceraFila}>
        <View style={{ flex: 1, gap: 4 }}>
          {sobretitulo && (
            <Texto variante="nota" style={{ color: color.sobreMarcaSuave, letterSpacing: 1.4, textTransform: 'uppercase' }}>
              {sobretitulo}
            </Texto>
          )}
          <Texto variante="titulo" accessibilityRole="header" style={{ color: color.sobreMarca }}>
            {titulo}
          </Texto>
        </View>
        {derecha}
      </View>
      {children}
    </View>
  )
}

/** Tarjeta destacada «Tu siguiente trabajo» con haptics al completar/abrir. */
export function TarjetaSiguienteTrabajo({
  etiqueta = 'Tu siguiente trabajo',
  titulo,
  detalle,
  onAbrir,
  completada = false,
}: {
  etiqueta?: string
  titulo: string
  detalle?: string
  onAbrir: () => void
  completada?: boolean
}) {
  const { color } = useTema()

  const manejarPresion = () => {
    if (completada) vibrarTareaCompletada()
    else vibrarSeleccion()
    onAbrir()
  }

  return (
    <EntradaJerarquia>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={`${etiqueta}: ${titulo}`}
        onPress={manejarPresion}
        style={({ pressed }) => [
          estilos.tarjetaTrabajo,
          {
            backgroundColor: color.elevada,
            borderColor: color.acento,
            opacity: pressed ? 0.92 : 1,
          },
        ]}
      >
        <View style={[estilos.pildoraTrabajo, { backgroundColor: color.acentoSuave }]}>
          <Texto variante="nota" style={{ color: color.acentoSobreSuave, fontWeight: '700' }}>
            {etiqueta}
          </Texto>
        </View>
        <Texto variante="subtitulo" style={{ color: color.texto, marginTop: ESPACIO.e2 }}>
          {titulo}
        </Texto>
        {detalle && (
          <Texto variante="nota" tono="secundario" style={{ marginTop: 4 }}>
            {detalle}
          </Texto>
        )}
      </Pressable>
    </EntradaJerarquia>
  )
}

export interface PestanaIsla {
  id: string
  etiqueta: string
  icono: LucideIcon
}

/** Barra de pestañas flotante tipo isla con píldora activa animada. */
export function BarraIslaFlotante({
  pestanas,
  activa,
  onCambiar,
}: {
  pestanas: PestanaIsla[]
  activa: string
  onCambiar: (id: string) => void
}) {
  const { color } = useTema()
  const insets = useSafeAreaInsets()

  return (
    <View style={[estilos.islaContenedor, { paddingBottom: Math.max(insets.bottom, ESPACIO.e3) }]}>
      <View style={[estilos.isla, { backgroundColor: color.marca[0], borderColor: color.cristalBorde }]}>
        {pestanas.map(p => {
          const esActiva = p.id === activa
          const Icono = p.icono
          return (
            <Pressable
              key={p.id}
              accessibilityRole="tab"
              accessibilityState={{ selected: esActiva }}
              onPress={() => {
                if (!esActiva) {
                  vibrarSeleccion()
                  onCambiar(p.id)
                }
              }}
              style={[
                estilos.islaItem,
                esActiva && { backgroundColor: color.acento },
              ]}
            >
              <Icono size={18} color={esActiva ? color.textoSobreAcento : color.sobreMarcaSuave} strokeWidth={2.2} />
              {esActiva && (
                <Texto variante="nota" style={{ color: color.textoSobreAcento, fontWeight: '700' }}>
                  {p.etiqueta}
                </Texto>
              )}
            </Pressable>
          )
        })}
      </View>
    </View>
  )
}

/** Selector compacto de apariencia para el perfil móvil (Sistema / Claro / Oscuro). */
export function SelectorModoMovil() {
  const { color, preferencia, setPreferencia } = useTema()
  const opciones: { id: PreferenciaModo; label: string }[] = [
    { id: 'sistema', label: 'Auto' },
    { id: 'claro', label: 'Claro' },
    { id: 'oscuro', label: 'Oscuro' },
  ]
  return (
    <View style={[estilos.selectorModo, { backgroundColor: color.hundida, borderColor: color.borde }]}>
      {opciones.map(op => {
        const activo = preferencia === op.id
        return (
          <Pressable
            key={op.id}
            accessibilityRole="radio"
            accessibilityState={{ checked: activo }}
            onPress={() => {
              vibrarSeleccion()
              setPreferencia(op.id)
            }}
            style={[
              estilos.selectorOpcion,
              activo && { backgroundColor: color.acento },
            ]}
          >
            <Texto
              variante="nota"
              style={{
                color: activo ? color.textoSobreAcento : color.textoSecundario,
                fontWeight: activo ? '700' : '500',
              }}
            >
              {op.label}
            </Texto>
          </Pressable>
        )
      })}
    </View>
  )
}

const estilos = StyleSheet.create({
  selectorModo: {
    flexDirection: 'row',
    padding: 4,
    borderRadius: RADIO.grande,
    borderWidth: 1,
    gap: 4,
  },
  selectorOpcion: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    paddingVertical: 8,
    borderRadius: RADIO.medio,
  },
  cabecera: {
    paddingHorizontal: ESPACIO.e4,
    paddingBottom: ESPACIO.e6,
    gap: ESPACIO.e4,
    overflow: 'hidden',
  },
  cabeceraFila: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: ESPACIO.e3,
  },
  tarjetaTrabajo: {
    borderRadius: RADIO.xl,
    borderWidth: 1.5,
    padding: ESPACIO.e4,
  },
  pildoraTrabajo: {
    alignSelf: 'flex-start',
    paddingHorizontal: ESPACIO.e3,
    paddingVertical: 4,
    borderRadius: 999,
  },
  islaContenedor: {
    position: 'absolute',
    left: ESPACIO.e4,
    right: ESPACIO.e4,
    bottom: 0,
    alignItems: 'center',
  },
  isla: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: ESPACIO.e2,
    padding: 6,
    borderRadius: 999,
    borderWidth: 1,
  },
  islaItem: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    paddingHorizontal: ESPACIO.e4,
    paddingVertical: 10,
    borderRadius: 999,
  },
})
