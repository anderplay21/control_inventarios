import type { Tour } from '../types'

export const TOUR_CONTROL_BASICO: Tour = {
  id: 'control.basico',
  modulo: 'control',
  titulo: 'tours.control.basico.titulo',
  descripcion: 'tours.control.basico.descripcion',
  duracionMin: 2,
  nivel: 'basico',
  version: 1,
  pasos: [
    {
      id: 'intro',
      tipo: 'modal',
      titulo: 'tours.control.basico.pasos.intro.titulo',
      cuerpo: 'tours.control.basico.pasos.intro.cuerpo',
    },
    {
      id: 'tablero',
      ruta: '/dashboard',
      ancla: 'control.kpis',
      posicion: 'bottom',
      titulo: 'tours.control.basico.pasos.tablero.titulo',
      cuerpo: 'tours.control.basico.pasos.tablero.cuerpo',
    },
    {
      id: 'estibas',
      ruta: '/estibas',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.control.basico.pasos.estibas.titulo',
      cuerpo: 'tours.control.basico.pasos.estibas.cuerpo',
    },
    {
      id: 'movimientos',
      ruta: '/movimientos',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.control.basico.pasos.movimientos.titulo',
      cuerpo: 'tours.control.basico.pasos.movimientos.cuerpo',
    },
    {
      id: 'costos',
      ruta: '/costos',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.control.basico.pasos.costos.titulo',
      cuerpo: 'tours.control.basico.pasos.costos.cuerpo',
    },
  ],
}
