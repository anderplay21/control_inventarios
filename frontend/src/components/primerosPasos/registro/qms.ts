import type { Tour } from '../types'

export const TOUR_QMS_BASICO: Tour = {
  id: 'qms.basico',
  modulo: 'qms',
  titulo: 'tours.qms.basico.titulo',
  descripcion: 'tours.qms.basico.descripcion',
  duracionMin: 2,
  nivel: 'basico',
  version: 1,
  pasos: [
    {
      id: 'intro',
      tipo: 'modal',
      titulo: 'tours.qms.basico.pasos.intro.titulo',
      cuerpo: 'tours.qms.basico.pasos.intro.cuerpo',
    },
    {
      id: 'tablero',
      ruta: '/qms',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.qms.basico.pasos.tablero.titulo',
      cuerpo: 'tours.qms.basico.pasos.tablero.cuerpo',
    },
    {
      id: 'procesos',
      ruta: '/qms/procesos',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.qms.basico.pasos.procesos.titulo',
      cuerpo: 'tours.qms.basico.pasos.procesos.cuerpo',
    },
    {
      id: 'nc',
      ruta: '/qms/no-conformidades',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.qms.basico.pasos.nc.titulo',
      cuerpo: 'tours.qms.basico.pasos.nc.cuerpo',
    },
  ],
}
