import type { Tour } from '../types'

export const TOUR_LMS_BASICO: Tour = {
  id: 'lms.basico',
  modulo: 'lms',
  titulo: 'tours.lms.basico.titulo',
  descripcion: 'tours.lms.basico.descripcion',
  duracionMin: 2,
  nivel: 'basico',
  version: 1,
  pasos: [
    {
      id: 'intro',
      tipo: 'modal',
      titulo: 'tours.lms.basico.pasos.intro.titulo',
      cuerpo: 'tours.lms.basico.pasos.intro.cuerpo',
    },
    {
      id: 'tablero',
      ruta: '/lms',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.lms.basico.pasos.tablero.titulo',
      cuerpo: 'tours.lms.basico.pasos.tablero.cuerpo',
    },
    {
      id: 'catalogo',
      ruta: '/lms/catalogo',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.lms.basico.pasos.catalogo.titulo',
      cuerpo: 'tours.lms.basico.pasos.catalogo.cuerpo',
    },
    {
      id: 'reportes',
      ruta: '/lms/reportes',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.lms.basico.pasos.reportes.titulo',
      cuerpo: 'tours.lms.basico.pasos.reportes.cuerpo',
    },
  ],
}
