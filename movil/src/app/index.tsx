/** Entrada: con el teléfono vinculado, a su inicio (TittanAdmin, TittanLite u órdenes); si no, al ingreso. */
import { ActivityIndicator, View } from 'react-native'
import { Redirect } from 'expo-router'
import { useTema } from '@/diseno'
import { useSesion } from '@/datos/sesion'
import { useSesionAdmin } from '@/datos/adminSesion'
import { ES_ADMIN, RUTA_INICIO } from '@/datos/variante'

function InicioAdmin() {
  const { cargando, perfil } = useSesionAdmin()
  const { color } = useTema()
  if (cargando) {
    return (
      <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', backgroundColor: color.fondo }}>
        <ActivityIndicator size="large" color={color.acento} />
      </View>
    )
  }
  return <Redirect href={perfil ? '/admin' : '/ingreso'} />
}

function InicioOperativo() {
  const { cargando, usuario } = useSesion()
  const { color } = useTema()
  if (cargando) {
    return (
      <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', backgroundColor: color.fondo }}>
        <ActivityIndicator size="large" color={color.acento} />
      </View>
    )
  }
  return <Redirect href={usuario ? RUTA_INICIO : '/ingreso'} />
}

export default function Inicio() {
  return ES_ADMIN ? <InicioAdmin /> : <InicioOperativo />
}
