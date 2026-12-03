import type { Tour } from '../types'

export const TOUR_POS_BASICO: Tour = {
  id: 'pos.basico',
  modulo: 'pos',
  titulo: 'tours.pos.basico.titulo',
  descripcion: 'tours.pos.basico.descripcion',
  duracionMin: 2,
  nivel: 'basico',
  version: 1,
  pasos: [
    {
      id: 'intro',
      tipo: 'modal',
      titulo: 'tours.pos.basico.pasos.intro.titulo',
      cuerpo: 'tours.pos.basico.pasos.intro.cuerpo',
    },
    {
      id: 'turnos',
      ruta: '/pos/turnos',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.pos.basico.pasos.turnos.titulo',
      cuerpo: 'tours.pos.basico.pasos.turnos.cuerpo',
    },
    {
      id: 'ventas',
      ruta: '/pos/ventas',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.pos.basico.pasos.ventas.titulo',
      cuerpo: 'tours.pos.basico.pasos.ventas.cuerpo',
    },
    {
      id: 'tablero',
      ruta: '/pos/tablero',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.pos.basico.pasos.tablero.titulo',
      cuerpo: 'tours.pos.basico.pasos.tablero.cuerpo',
    },
  ],
}

export const TOUR_POS_VENTA: Tour = {
  id: 'pos.venta',
  modulo: 'pos',
  titulo: 'tours.pos.venta.titulo',
  descripcion: 'tours.pos.venta.descripcion',
  duracionMin: 2,
  nivel: 'avanzado',
  version: 1,
  pasos: [
    {
      id: 'caja',
      ruta: '/pos',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.pos.venta.pasos.caja.titulo',
      cuerpo: 'tours.pos.venta.pasos.caja.cuerpo',
    },
    {
      id: 'cobrar',
      ruta: '/pos',
      ancla: 'pos.cobrar',
      posicion: 'left',
      titulo: 'tours.pos.venta.pasos.cobrar.titulo',
      cuerpo: 'tours.pos.venta.pasos.cobrar.cuerpo',
    },
    {
      id: 'cierre',
      tipo: 'modal',
      titulo: 'tours.pos.venta.pasos.cierre.titulo',
      cuerpo: 'tours.pos.venta.pasos.cierre.cuerpo',
    },
  ],
}
