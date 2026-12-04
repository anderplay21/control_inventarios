import { useCallback, useMemo } from 'react'
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import type { Entidad360TMS } from '@/api/tms'

export const ENTIDADES_360: Entidad360TMS[] = ['viaje', 'vehiculo', 'conductor', 'ruta', 'cliente']

export interface Seleccion360 {
  entidad: Entidad360TMS
  id: number
}

/**
 * Sincroniza el panel lateral 360 con la URL (?viaje=123, ?vehiculo=45, ...).
 * Cada apertura empuja una entrada al historial del navegador para que:
 *  - se pueda compartir el enlace directo,
 *  - los paneles se encadenen (viaje -> conductor -> vehículo),
 *  - el botón «atrás» del navegador vuelva al panel anterior o lo cierre.
 */
export function usePanel360() {
  const [searchParams] = useSearchParams()
  const location = useLocation()
  const navigate = useNavigate()

  const activa = useMemo<Seleccion360 | null>(() => {
    for (const ent of ENTIDADES_360) {
      const raw = searchParams.get(ent)
      if (raw) {
        const num = Number(raw)
        if (Number.isFinite(num) && num > 0) return { entidad: ent, id: num }
      }
    }
    return null
  }, [searchParams])

  const abrir = useCallback(
    (entidad: Entidad360TMS, id: number) => {
      const next = new URLSearchParams(searchParams)
      for (const e of ENTIDADES_360) next.delete(e)
      next.set(entidad, String(id))
      const qs = next.toString()
      navigate({ pathname: location.pathname, search: qs ? `?${qs}` : '' })
    },
    [searchParams, navigate, location.pathname]
  )

  const cerrar = useCallback(() => {
    const next = new URLSearchParams(searchParams)
    for (const e of ENTIDADES_360) next.delete(e)
    const qs = next.toString()
    navigate({ pathname: location.pathname, search: qs ? `?${qs}` : '' }, { replace: true })
  }, [searchParams, navigate, location.pathname])

  const atras = useCallback(() => {
    navigate(-1)
  }, [navigate])

  return { activa, abrir, cerrar, atras }
}
