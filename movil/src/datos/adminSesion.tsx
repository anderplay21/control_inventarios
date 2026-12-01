/**
 * Sesión exclusiva de TittanAdmin (Consola del Operador).
 *
 * Solo permite el ingreso a usuarios activos de la empresa operadora que hagan
 * parte del equipo de la consola (`PlataformaMiembro`). Guarda el secreto de
 * renovación cifrado en el dispositivo (30 días) y expone `puede(permiso)` +
 * `api(ruta, opciones)` con renovación automática ante 401.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { Platform } from 'react-native'
import Constants from 'expo-constants'
import { API_BASE, VERSION_APP } from './config'
import { guardar, leer } from './almacen'

export interface PerfilAdmin {
  usuario: string
  nombre: string
  email?: string | null
  empresaCodigo: string
  empresaNombre: string
  rol: string
  permisos: string[]
  implicito: boolean
}

interface RespuestaSesionAdmin {
  access_token: string
  renovacion: string
  dispositivo_id: number
  vence: string
  usuario: string
  nombre: string
  email?: string | null
  empresa_codigo: string
  empresa_nombre: string
  rol: string
  permisos: string[]
  implicito: boolean
}

const K_EMPRESA = 'twa.empresa'
const K_RENOVACION = 'twa.renovacion'
const K_PERFIL = 'twa.perfil'

interface EstadoAdmin {
  cargando: boolean
  perfil: PerfilAdmin | null
  empresaRecordada: string | null
  aviso: string | null
}

interface ApiSesionAdmin extends EstadoAdmin {
  ingresar: (empresa: string, usuario: string, clave: string) => Promise<void>
  salir: (motivo?: string) => Promise<void>
  puede: (permiso: string) => boolean
  api: <T = any>(ruta: string, opciones?: { metodo?: string; cuerpo?: unknown; params?: Record<string, unknown> }) => Promise<T>
}

const ContextoAdmin = createContext<ApiSesionAdmin | null>(null)
const cred = { token: null as string | null, empresa: null as string | null }
let renovando: Promise<boolean> | null = null

function datosDispositivo() {
  const nombre = Constants.deviceName ?? (Platform.OS === 'web' ? 'Navegador' : 'Android TittanAdmin')
  return { nombre, modelo: `${Platform.OS} ${Platform.Version ?? ''}`.trim(), version_app: VERSION_APP }
}

function construirUrl(ruta: string, params?: Record<string, unknown>): string {
  const base = API_BASE.replace(/\/$/, '')
  const path = ruta.startsWith('/api/') ? ruta : `/api/v1${ruta.startsWith('/') ? ruta : '/' + ruta}`
  const url = new URL(base + path)
  if (params) {
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') url.searchParams.set(k, String(v))
    })
  }
  return url.toString()
}

async function parseError(resp: Response, respaldo: string): Promise<string> {
  try {
    const d = await resp.json()
    if (typeof d?.detail === 'string') return d.detail
    if (Array.isArray(d?.detail) && d.detail[0]?.msg) return String(d.detail[0].msg)
  } catch {
    // sin cuerpo JSON
  }
  return respaldo
}

export function ProveedorSesionAdmin({ children }: { children: ReactNode }) {
  const [estado, setEstado] = useState<EstadoAdmin>({
    cargando: true, perfil: null, empresaRecordada: null, aviso: null,
  })

  const aplicar = useCallback(async (r: RespuestaSesionAdmin, codigo: string) => {
    cred.token = r.access_token
    cred.empresa = codigo
    const perfil: PerfilAdmin = {
      usuario: r.usuario,
      nombre: r.nombre,
      email: r.email,
      empresaCodigo: r.empresa_codigo,
      empresaNombre: r.empresa_nombre,
      rol: r.rol,
      permisos: r.permisos ?? [],
      implicito: r.implicito,
    }
    await guardar(K_RENOVACION, r.renovacion)
    await guardar(K_EMPRESA, codigo)
    await guardar(K_PERFIL, JSON.stringify(perfil))
    setEstado({ cargando: false, perfil, empresaRecordada: codigo, aviso: null })
  }, [])

  const salir = useCallback(async (motivo?: string) => {
    cred.token = null
    await guardar(K_RENOVACION, null)
    await guardar(K_PERFIL, null)
    setEstado(e => ({ ...e, cargando: false, perfil: null, aviso: motivo ?? null }))
  }, [])

  const renovar = useCallback(async (): Promise<boolean> => {
    if (renovando) return renovando
    renovando = (async () => {
      const secreto = await leer(K_RENOVACION)
      const codigo = cred.empresa ?? await leer(K_EMPRESA)
      if (!secreto || !codigo) return false
      cred.empresa = codigo
      try {
        const resp = await fetch(construirUrl('/plataforma/movil/renovar'), {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-Cliente': codigo,
            'X-App-Version': VERSION_APP,
          },
          body: JSON.stringify({ renovacion: secreto }),
        })
        if (resp.ok) {
          await aplicar(await resp.json(), codigo)
          return true
        }
        if (resp.status === 401 || resp.status === 403) {
          await salir(await parseError(resp, 'Vuelva a ingresar.'))
        }
        return false
      } catch {
        return false
      }
    })()
    try { return await renovando } finally { renovando = null }
  }, [aplicar, salir])

  useEffect(() => {
    (async () => {
      let codigo: string | null = null
      try {
        codigo = await leer(K_EMPRESA)
        const guardado = await leer(K_PERFIL)
        cred.empresa = codigo
        if (!guardado) {
          setEstado(e => ({ ...e, cargando: false, empresaRecordada: codigo }))
          return
        }
        const perfil = JSON.parse(guardado) as PerfilAdmin
        if (!perfil?.usuario) throw new Error('Sesión incompleta')
        setEstado({ cargando: false, perfil, empresaRecordada: codigo, aviso: null })
      } catch {
        await guardar(K_PERFIL, null).catch(() => {})
        await guardar(K_RENOVACION, null).catch(() => {})
        setEstado({ cargando: false, perfil: null, empresaRecordada: codigo, aviso: null })
        return
      }
      await renovar().catch(() => false)
    })()
  }, [renovar])

  const ingresar = useCallback(async (empresa: string, usuario: string, clave: string) => {
    const c = empresa.trim().toLowerCase()
    cred.empresa = c
    let resp: Response
    try {
      resp = await fetch(construirUrl('/plataforma/movil/sesion'), {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Cliente': c,
          'X-App-Version': VERSION_APP,
        },
        body: JSON.stringify({
          username: usuario.trim(),
          password: clave,
          dispositivo: datosDispositivo(),
        }),
      })
    } catch {
      throw new Error('Sin conexión con el servidor de administración. Revise su red.')
    }
    if (!resp.ok) {
      throw new Error(await parseError(resp, 'Credenciales inválidas o sin acceso de operador.'))
    }
    await aplicar(await resp.json(), c)
  }, [aplicar])

  const api = useCallback(async <T = any,>(
    ruta: string,
    opciones?: { metodo?: string; cuerpo?: unknown; params?: Record<string, unknown> },
  ): Promise<T> => {
    const ejecutar = () => fetch(construirUrl(ruta, opciones?.params), {
      method: opciones?.metodo ?? 'GET',
      headers: {
        'Content-Type': 'application/json',
        'X-App-Version': VERSION_APP,
        ...(cred.token ? { Authorization: `Bearer ${cred.token}` } : {}),
      },
      ...(opciones?.cuerpo !== undefined ? { body: JSON.stringify(opciones.cuerpo) } : {}),
    })

    let resp = await ejecutar()
    if (resp.status === 401 && await renovar()) {
      resp = await ejecutar()
    }
    if (!resp.ok) {
      throw new Error(await parseError(resp, `El servidor respondió ${resp.status}`))
    }
    if (resp.status === 204) return undefined as T
    return resp.json() as Promise<T>
  }, [renovar])

  const puede = useCallback(
    (permiso: string) => (estado.perfil?.permisos ?? []).includes(permiso),
    [estado.perfil?.permisos],
  )

  const valor = useMemo<ApiSesionAdmin>(
    () => ({ ...estado, ingresar, salir, puede, api }),
    [estado, ingresar, salir, puede, api],
  )

  return <ContextoAdmin.Provider value={valor}>{children}</ContextoAdmin.Provider>
}

export function useSesionAdmin(): ApiSesionAdmin {
  const s = useContext(ContextoAdmin)
  if (!s) throw new Error('useSesionAdmin fuera de ProveedorSesionAdmin')
  return s
}
