import type { Tour } from '../types'

export const TOUR_GRC_BASICO: Tour = {
  id: 'grc.basico',
  modulo: 'grc',
  titulo: 'tours.grc.basico.titulo',
  descripcion: 'tours.grc.basico.descripcion',
  duracionMin: 2,
  nivel: 'basico',
  version: 1,
  pasos: [
    {
      id: 'intro',
      tipo: 'modal',
      titulo: 'tours.grc.basico.pasos.intro.titulo',
      cuerpo: 'tours.grc.basico.pasos.intro.cuerpo',
    },
    {
      id: 'tablero',
      ruta: '/grc',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.grc.basico.pasos.tablero.titulo',
      cuerpo: 'tours.grc.basico.pasos.tablero.cuerpo',
    },
    {
      id: 'riesgos',
      ruta: '/grc/riesgos',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.grc.basico.pasos.riesgos.titulo',
      cuerpo: 'tours.grc.basico.pasos.riesgos.cuerpo',
    },
    {
      id: 'controles',
      ruta: '/grc/controles',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.grc.basico.pasos.controles.titulo',
      cuerpo: 'tours.grc.basico.pasos.controles.cuerpo',
    },
  ],
}
