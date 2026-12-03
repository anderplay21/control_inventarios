import { ACENTO } from '@/config/marca'
import { WORKSPACES } from '@/components/layout/WorkspacePanel'
import type { Tour } from '../types'
import { TOUR_PLATAFORMA } from './plataforma'

export const TODOS_LOS_TOURS: Tour[] = [
  TOUR_PLATAFORMA,
]

export const TOURS_POR_ID: Record<string, Tour> = Object.fromEntries(
  TODOS_LOS_TOURS.map(t => [t.id, t])
)

export function obtenerTour(id: string): Tour | undefined {
  return TOURS_POR_ID[id]
}

export function infoModuloTour(moduloId: string): { nombreKey: string; color: string } {
  if (moduloId === 'plataforma') {
    return { nombreKey: 'primerosPasos.plataforma', color: ACENTO.base }
  }
  const ws = WORKSPACES.find(w => w.id === moduloId)
  return {
    nombreKey: ws?.label ?? moduloId,
    color: ws?.color ?? ACENTO.base,
  }
}
