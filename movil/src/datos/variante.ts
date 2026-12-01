/** Qué app es esta: TittanWare (CMMS), TittanLite (llantas) o TittanAdmin (consola operador). Ver app.config.ts. */
import Constants from 'expo-constants'

export type VarianteApp = 'cmms' | 'lite' | 'admin'

const cruda = Constants.expoConfig?.extra?.variante
export const VARIANTE: VarianteApp = cruda === 'admin' ? 'admin' : cruda === 'lite' ? 'lite' : 'cmms'
export const ES_LITE = VARIANTE === 'lite'
export const ES_ADMIN = VARIANTE === 'admin'
export const NOMBRE_APP = ES_ADMIN ? 'TittanAdmin' : ES_LITE ? 'TittanLite' : 'TittanWare'
/** A dónde entra la app con la sesión abierta. */
export const RUTA_INICIO: '/admin' | '/lite' | '/ordenes' = ES_ADMIN ? '/admin' : ES_LITE ? '/lite' : '/ordenes'
