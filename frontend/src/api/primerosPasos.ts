import { apiClient } from './client'
import type { ProgresoPrimerosPasos } from '@/components/primerosPasos/types'

export interface ProgresoPatchPayload {
  tour_id?: string
  tour?: {
    estado: 'completado' | 'saltado' | 'en_curso'
    paso: number
    version: number
  }
  hito_id?: string
  hito_valor?: boolean
  checklist_oculto?: boolean
  bienvenida_vista?: boolean
  evento?: 'tour_iniciado' | 'paso_visto' | 'tour_completado' | 'tour_saltado' | 'hito_completado'
  paso_evento?: number
}

export interface ConfigEmpresaPrimerosPasos {
  habilitado: boolean
  forzado_en: string | null
}

export interface MetricasPrimerosPasos {
  total_usuarios: number
  usuarios_bienvenida_vista: number
  usuarios_tour_general_completado: number
  porcentaje_completado: number
  abandonos: Array<{ tour_id: string; paso: number; total: number }>
  iniciados_por_tour: Record<string, number>
  completados_por_tour: Record<string, number>
}

export const primerosPasosApi = {
  obtenerProgreso: () =>
    apiClient.get<ProgresoPrimerosPasos>('/primeros-pasos/progreso').then(r => r.data),

  actualizarProgreso: (payload: ProgresoPatchPayload) =>
    apiClient.patch<ProgresoPrimerosPasos>('/primeros-pasos/progreso', payload).then(r => r.data),

  reiniciar: () =>
    apiClient.post<ProgresoPrimerosPasos>('/primeros-pasos/reiniciar').then(r => r.data),

  obtenerConfig: () =>
    apiClient.get<ConfigEmpresaPrimerosPasos>('/primeros-pasos/config').then(r => r.data),

  actualizarConfig: (payload: { habilitado?: boolean; forzar_todos?: boolean }) =>
    apiClient.patch<ConfigEmpresaPrimerosPasos>('/primeros-pasos/config', payload).then(r => r.data),

  obtenerMetricas: () =>
    apiClient.get<MetricasPrimerosPasos>('/primeros-pasos/metricas').then(r => r.data),
}
