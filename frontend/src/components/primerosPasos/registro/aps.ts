import type { Tour } from '../types'

export const TOUR_APS_BASICO: Tour = {
  id: 'aps.basico',
  modulo: 'aps',
  titulo: 'tours.aps.basico.titulo',
  descripcion: 'tours.aps.basico.descripcion',
  duracionMin: 2,
  nivel: 'basico',
  version: 1,
  pasos: [
    {
      id: 'intro',
      tipo: 'modal',
      titulo: 'tours.aps.basico.pasos.intro.titulo',
      cuerpo: 'tours.aps.basico.pasos.intro.cuerpo',
    },
    {
      id: 'tablero',
      ruta: '/aps',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.aps.basico.pasos.tablero.titulo',
      cuerpo: 'tours.aps.basico.pasos.tablero.cuerpo',
    },
    {
      id: 'plan',
      ruta: '/aps/plan',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.aps.basico.pasos.plan.titulo',
      cuerpo: 'tours.aps.basico.pasos.plan.cuerpo',
    },
    {
      id: 'kpis',
      ruta: '/aps/kpis',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.aps.basico.pasos.kpis.titulo',
      cuerpo: 'tours.aps.basico.pasos.kpis.cuerpo',
    },
  ],
}
