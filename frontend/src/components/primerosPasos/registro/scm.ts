import type { Tour } from '../types'

export const TOUR_SCM_BASICO: Tour = {
  id: 'scm.basico',
  modulo: 'scm',
  titulo: 'tours.scm.basico.titulo',
  descripcion: 'tours.scm.basico.descripcion',
  duracionMin: 2,
  nivel: 'basico',
  version: 1,
  pasos: [
    {
      id: 'intro',
      tipo: 'modal',
      titulo: 'tours.scm.basico.pasos.intro.titulo',
      cuerpo: 'tours.scm.basico.pasos.intro.cuerpo',
    },
    {
      id: 'tablero',
      ruta: '/scm',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.scm.basico.pasos.tablero.titulo',
      cuerpo: 'tours.scm.basico.pasos.tablero.cuerpo',
    },
    {
      id: 'proveedores',
      ruta: '/scm/proveedores',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.scm.basico.pasos.proveedores.titulo',
      cuerpo: 'tours.scm.basico.pasos.proveedores.cuerpo',
    },
    {
      id: 'oc',
      ruta: '/scm/ordenes-compra',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.scm.basico.pasos.oc.titulo',
      cuerpo: 'tours.scm.basico.pasos.oc.cuerpo',
    },
  ],
}
