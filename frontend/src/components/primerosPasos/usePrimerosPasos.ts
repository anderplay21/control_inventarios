import { useCallback, useEffect } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { primerosPasosApi, type ProgresoPatchPayload } from '@/api/primerosPasos'
import { useAuthStore } from '@/store/authStore'
import { suscribirMetricasTour } from './TourProvider'
import type { ProgresoPrimerosPasos } from './types'

const STORAGE_KEY_PREFIX = 'tw_primeros_pasos_respaldo_'
export const QUERY_KEY_PRIMEROS_PASOS = ['primeros-pasos', 'progreso'] as const

const PROGRESO_VACIO: ProgresoPrimerosPasos = {
  tours: {},
  hitos: {},
  checklist_oculto: false,
  bienvenida_vista: true, // Evita parpadear bienvenida mientras carga del servidor
  empresa_habilitado: true,
}

function leerRespaldo(uid?: number | null): ProgresoPrimerosPasos | null {
  if (!uid) return null
  try {
    const raw = localStorage.getItem(`${STORAGE_KEY_PREFIX}${uid}`)
    return raw ? (JSON.parse(raw) as ProgresoPrimerosPasos) : null
  } catch {
    return null
  }
}

function guardarRespaldo(uid: number | undefined | null, data: ProgresoPrimerosPasos) {
  if (!uid) return
  try {
    localStorage.setItem(`${STORAGE_KEY_PREFIX}${uid}`, JSON.stringify(data))
  } catch {
    // Ignorar cuota excedida
  }
}

// Bus global para marcar hitos desde cualquier mutación de TanStack Query
type HitoListener = (hitoId: string) => void
const hitoListeners = new Set<HitoListener>()

export function marcarHito(hitoId: string) {
  hitoListeners.forEach(fn => {
    try {
      fn(hitoId)
    } catch {
      // No interrumpir flujo de mutación
    }
  })
}

export function usePrimerosPasos() {
  const { isAuthenticated, user, portal } = useAuthStore()
  const qc = useQueryClient()
  const habilitado = isAuthenticated && !portal && Boolean(user)

  const query = useQuery({
    queryKey: [...QUERY_KEY_PRIMEROS_PASOS, user?.id],
    queryFn: async () => {
      try {
        const res = await primerosPasosApi.obtenerProgreso()
        guardarRespaldo(user?.id, res)
        return res
      } catch {
        const respaldo = leerRespaldo(user?.id)
        if (respaldo) return respaldo
        return { ...PROGRESO_VACIO, bienvenida_vista: false }
      }
    },
    enabled: habilitado,
    staleTime: 60_000,
    retry: 1,
  })

  const patchMutation = useMutation({
    mutationFn: (payload: ProgresoPatchPayload) => primerosPasosApi.actualizarProgreso(payload),
    onMutate: async payload => {
      const key = [...QUERY_KEY_PRIMEROS_PASOS, user?.id]
      await qc.cancelQueries({ queryKey: key })
      const previo = qc.getQueryData<ProgresoPrimerosPasos>(key)
      if (previo) {
        const siguiente: ProgresoPrimerosPasos = {
          ...previo,
          tours:
            payload.tour_id && payload.tour
              ? {
                  ...previo.tours,
                  [payload.tour_id]: {
                    ...payload.tour,
                    fecha: new Date().toISOString(),
                  },
                }
              : previo.tours,
          hitos: payload.hito_id
            ? { ...previo.hitos, [payload.hito_id]: payload.hito_valor ?? true }
            : previo.hitos,
          checklist_oculto:
            payload.checklist_oculto !== undefined ? payload.checklist_oculto : previo.checklist_oculto,
          bienvenida_vista:
            payload.bienvenida_vista !== undefined ? payload.bienvenida_vista : previo.bienvenida_vista,
        }
        qc.setQueryData(key, siguiente)
        guardarRespaldo(user?.id, siguiente)
      }
      return { previo }
    },
    onError: (_err, _payload, ctx) => {
      if (ctx?.previo) {
        const key = [...QUERY_KEY_PRIMEROS_PASOS, user?.id]
        qc.setQueryData(key, ctx.previo)
      }
    },
    onSuccess: data => {
      const key = [...QUERY_KEY_PRIMEROS_PASOS, user?.id]
      qc.setQueryData(key, data)
      guardarRespaldo(user?.id, data)
    },
  })

  const reiniciarMutation = useMutation({
    mutationFn: () => primerosPasosApi.reiniciar(),
    onSuccess: data => {
      const key = [...QUERY_KEY_PRIMEROS_PASOS, user?.id]
      qc.setQueryData(key, data)
      guardarRespaldo(user?.id, data)
    },
  })

  const registrarHito = useCallback(
    (hitoId: string) => {
      if (!habilitado) return
      const actual = qc.getQueryData<ProgresoPrimerosPasos>([...QUERY_KEY_PRIMEROS_PASOS, user?.id])
      if (actual?.hitos?.[hitoId]) return
      patchMutation.mutate({ hito_id: hitoId, hito_valor: true, evento: 'hito_completado' })
    },
    [habilitado, patchMutation, qc, user?.id]
  )

  return {
    progreso: query.data ?? PROGRESO_VACIO,
    cargando: query.isLoading,
    actualizar: patchMutation.mutate,
    reiniciar: reiniciarMutation.mutate,
    registrarHito,
    refrescar: query.refetch,
  }
}

/**
 * Conector global que sincroniza eventos del motor de tours y llamadas a
 * `marcarHito()` con el backend. Debe montarse una sola vez dentro de TourProvider.
 */
export function useSincronizadorPrimerosPasos() {
  const { actualizar, registrarHito } = usePrimerosPasos()

  useEffect(() => {
    const unsubHito = (hitoId: string) => registrarHito(hitoId)
    hitoListeners.add(unsubHito)

    const unsubTour = suscribirMetricasTour((evento, { tourId, paso = 0, version = 1 }) => {
      if (evento === 'tour_iniciado') {
        actualizar({
          tour_id: tourId,
          tour: { estado: 'en_curso', paso, version },
          evento: 'tour_iniciado',
          paso_evento: paso,
        })
      } else if (evento === 'paso_visto') {
        actualizar({
          tour_id: tourId,
          tour: { estado: 'en_curso', paso, version },
          evento: 'paso_visto',
          paso_evento: paso,
        })
      } else if (evento === 'tour_completado') {
        actualizar({
          tour_id: tourId,
          tour: { estado: 'completado', paso, version },
          evento: 'tour_completado',
          paso_evento: paso,
          ...(tourId === 'plataforma.basico' ? { hito_id: 'plataforma.tour_visto', hito_valor: true } : {}),
        })
      } else if (evento === 'tour_saltado') {
        actualizar({
          tour_id: tourId,
          tour: { estado: 'saltado', paso, version },
          evento: 'tour_saltado',
          paso_evento: paso,
        })
      }
    })

    return () => {
      hitoListeners.delete(unsubHito)
      unsubTour()
    }
  }, [actualizar, registrarHito])
}
