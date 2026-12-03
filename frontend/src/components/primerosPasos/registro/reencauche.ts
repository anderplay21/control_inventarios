import type { Tour } from '../types'

export const TOUR_REENCAUCHE_BASICO: Tour = {
  id: 'reencauche.basico',
  modulo: 'reencauche',
  titulo: 'tours.reencauche.basico.titulo',
  descripcion: 'tours.reencauche.basico.descripcion',
  duracionMin: 2,
  nivel: 'basico',
  version: 1,
  pasos: [
    {
      id: 'intro',
      tipo: 'modal',
      titulo: 'tours.reencauche.basico.pasos.intro.titulo',
      cuerpo: 'tours.reencauche.basico.pasos.intro.cuerpo',
    },
    {
      id: 'tablero',
      ruta: '/reencauche',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.reencauche.basico.pasos.tablero.titulo',
      cuerpo: 'tours.reencauche.basico.pasos.tablero.cuerpo',
    },
    {
      id: 'recepcion',
      ruta: '/reencauche/recepcion',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.reencauche.basico.pasos.recepcion.titulo',
      cuerpo: 'tours.reencauche.basico.pasos.recepcion.cuerpo',
    },
    {
      id: 'carcasas',
      ruta: '/reencauche/carcasas',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.reencauche.basico.pasos.carcasas.titulo',
      cuerpo: 'tours.reencauche.basico.pasos.carcasas.cuerpo',
    },
  ],
}
