/**
 * Fuente única de duraciones, curvas y escalonados para toda la plataforma
 * (incluyendo `primerosPasos` y las transiciones de escenario/hoja).
 */
export const DURACION_MS = {
  rapida: 150,
  base: 220,
  media: 300,
  lenta: 450,
} as const

export const DURACION_S = {
  rapida: 0.15,
  base: 0.22,
  media: 0.3,
  lenta: 0.45,
} as const

/** Curva cinematográfica de desaceleración suave. */
export const CURVA_CINEMATOGRAFICA = [0.22, 1, 0.36, 1] as const
export const CURVA_CSS = 'cubic-bezier(0.22, 1, 0.36, 1)'

/** Escalonado máximo permitido por el presupuesto de rendimiento. */
export const ESCALONADO_MS = 40
export const ESCALONADO_S = 0.04
export const MAX_ESCALONADOS = 6

/** Retardo en segundos para el índice `i`, acotado a `MAX_ESCALONADOS`. */
export function retardoEscalonado(indice: number): number {
  if (indice >= MAX_ESCALONADOS) return 0
  return indice * ESCALONADO_S
}
