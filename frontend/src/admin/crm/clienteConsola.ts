/**
 * El `apiClient` del portal, versión consola.
 *
 * Las pantallas del CRM se reutilizan tal cual desde `src/pages`; ellas (y
 * `src/api/*`) piden `apiClient` a `src/api/client.ts`, que toma el token del
 * portal. En la compilación de la consola `vite.config.admin.ts` desvía ese
 * módulo hacia este, que usa la sesión de la consola. Las respuestas son las
 * mismas: el servidor sabe por el token que la empresa es la operadora, y el
 * CRM que se ve es el suyo.
 *
 * No importa `../api` (la sesión de la consola) para no cerrar un ciclo de
 * módulos: `../api` importa `@/api/auth`, que importa este archivo.
 */
import axios, { AxiosInstance, InternalAxiosRequestConfig } from 'axios'
import { mensajeDeError } from '@/utils/errorApi'
import { anotarMotivoSalida, segundosInactivo } from '@/utils/inactividad'

/** La misma clave que `sesion` en `../api` (tw_admin_sesion). */
const CLAVE_SESION = 'tw_admin_sesion'

const token = (): string | null => {
  try {
    const crudo = localStorage.getItem(CLAVE_SESION)
    return crudo ? (JSON.parse(crudo).token ?? null) : null
  } catch {
    return null
  }
}

export const apiClient: AxiosInstance = axios.create({
  baseURL: import.meta.env.VITE_API_URL || '/api/v1',
  timeout: 30000,
  headers: {},
  paramsSerializer: { indexes: null },
})

apiClient.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  const t = token()
  if (t) {
    config.headers.Authorization = `Bearer ${t}`
    config.headers['X-Inactividad'] = String(segundosInactivo())
  }
  return config
})

export const sinCerrarSesion = { headers: { 'X-Sesion-Propia': '1' } }

apiClient.interceptors.response.use(
  r => r,
  async (error) => {
    const datos = error.response?.data
    if (datos && Array.isArray(datos.detail)) {
      datos.detalle_campos = datos.detail
      datos.detail = mensajeDeError(error)
    }
    const propia = error.config?.headers?.['X-Sesion-Propia'] === '1'
    // Igual que la consola: 401 es sesión vencida y se vuelve al ingreso; 403
    // (p. ej. el perfil no incluye el CRM) se muestra donde ocurrió.
    if (error.response?.status === 401 && !propia) {
      if (token() && typeof datos?.detail === 'string') anotarMotivoSalida(datos.detail)
      try { localStorage.removeItem(CLAVE_SESION) } catch { /* nada */ }
      location.reload()
    }
    return Promise.reject(error)
  },
)
