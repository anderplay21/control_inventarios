import type { Tour } from '../types'

export const TOUR_AGS_BASICO: Tour = {
  id: 'ags.basico',
  modulo: 'ags',
  titulo: 'tours.ags.basico.titulo',
  descripcion: 'tours.ags.basico.descripcion',
  duracionMin: 2,
  nivel: 'basico',
  version: 1,
  pasos: [
    {
      id: 'intro',
      tipo: 'modal',
      titulo: 'tours.ags.basico.pasos.intro.titulo',
      cuerpo: 'tours.ags.basico.pasos.intro.cuerpo',
    },
    {
      id: 'tablero',
      ruta: '/ags',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.ags.basico.pasos.tablero.titulo',
      cuerpo: 'tours.ags.basico.pasos.tablero.cuerpo',
    },
    {
      id: 'agenda',
      ruta: '/ags/agenda',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.ags.basico.pasos.agenda.titulo',
      cuerpo: 'tours.ags.basico.pasos.agenda.cuerpo',
    },
    {
      id: 'servicios',
      ruta: '/ags/servicios',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.ags.basico.pasos.servicios.titulo',
      cuerpo: 'tours.ags.basico.pasos.servicios.cuerpo',
    },
  ],
}
