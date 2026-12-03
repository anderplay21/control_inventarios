import type { Tour } from '../types'

export const TOUR_TMS_BASICO: Tour = {
  id: 'tms.basico',
  modulo: 'tms',
  titulo: 'tours.tms.basico.titulo',
  descripcion: 'tours.tms.basico.descripcion',
  duracionMin: 2,
  nivel: 'basico',
  version: 1,
  pasos: [
    {
      id: 'intro',
      tipo: 'modal',
      titulo: 'tours.tms.basico.pasos.intro.titulo',
      cuerpo: 'tours.tms.basico.pasos.intro.cuerpo',
    },
    {
      id: 'tablero',
      ruta: '/tms',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.tms.basico.pasos.tablero.titulo',
      cuerpo: 'tours.tms.basico.pasos.tablero.cuerpo',
    },
    {
      id: 'viajes',
      ruta: '/tms/viajes',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.tms.basico.pasos.viajes.titulo',
      cuerpo: 'tours.tms.basico.pasos.viajes.cuerpo',
    },
    {
      id: 'tracking',
      ruta: '/tms/tracking',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.tms.basico.pasos.tracking.titulo',
      cuerpo: 'tours.tms.basico.pasos.tracking.cuerpo',
    },
  ],
}
