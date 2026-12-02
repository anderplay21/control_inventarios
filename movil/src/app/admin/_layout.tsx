/**
 * Navegación principal por pestañas inferiores de TittanAdmin.
 *
 * Incluye: Estatus, Empresas, Prospección (llamar a posibles clientes), Operación (Soporte/Fallos/Proyectos),
 * Automatizaciones (Telegram/WhatsApp) y Copiloto IA.
 */
import { Redirect, Tabs } from 'expo-router'
import { StyleSheet, View } from 'react-native'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import { Activity, BellRing, Building2, Contact, LifeBuoy, Sparkles } from 'lucide-react-native'
import { ESPACIO, FUENTE, RADIO, useTema } from '@/diseno'
import { useSesionAdmin } from '@/datos/adminSesion'

export default function AdminTabsLayout() {
  const { perfil, cargando } = useSesionAdmin()
  const { color } = useTema()
  const borde = useSafeAreaInsets()

  if (!cargando && !perfil) return <Redirect href="/ingreso" />

  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: color.acento,
        tabBarInactiveTintColor: color.textoTerciario,
        tabBarStyle: {
          backgroundColor: color.superficie,
          borderTopColor: color.borde,
          borderTopWidth: StyleSheet.hairlineWidth,
          height: 64 + Math.max(borde.bottom, 6),
          paddingTop: ESPACIO.e2,
          paddingBottom: Math.max(borde.bottom, 8),
        },
        tabBarLabelStyle: {
          fontFamily: FUENTE.seminegrita,
          fontSize: 11,
          marginTop: 2,
        },
      }}
    >
      <Tabs.Screen
        name="index"
        options={{
          title: 'Estatus',
          tabBarIcon: ({ color: c, size }) => <Activity size={size - 2} color={c} strokeWidth={2.2} />,
        }}
      />
      <Tabs.Screen
        name="empresas"
        options={{
          title: 'Empresas',
          tabBarIcon: ({ color: c, size }) => <Building2 size={size - 2} color={c} strokeWidth={2.2} />,
        }}
      />
      <Tabs.Screen
        name="prospeccion"
        options={{
          title: 'Prospección',
          tabBarIcon: ({ color: c, size }) => <Contact size={size - 2} color={c} strokeWidth={2.2} />,
        }}
      />
      <Tabs.Screen
        name="operacion"
        options={{
          title: 'Operación',
          tabBarIcon: ({ color: c, size }) => <LifeBuoy size={size - 2} color={c} strokeWidth={2.2} />,
        }}
      />
      <Tabs.Screen
        name="automatizaciones"
        options={{
          title: 'Alertas',
          tabBarIcon: ({ color: c, size }) => <BellRing size={size - 2} color={c} strokeWidth={2.2} />,
        }}
      />
      <Tabs.Screen
        name="chat"
        options={{
          title: 'Copiloto IA',
          tabBarIcon: ({ color: c, focused }) => (
            <View style={{
              width: 34, height: 28, borderRadius: RADIO.medio, alignItems: 'center', justifyContent: 'center',
              backgroundColor: focused ? color.acentoSuave : 'transparent',
            }}>
              <Sparkles size={20} color={focused ? color.acentoSobreSuave : c} strokeWidth={2.2} />
            </View>
          ),
        }}
      />
    </Tabs>
  )
}
