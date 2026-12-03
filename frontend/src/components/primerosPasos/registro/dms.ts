import type { Tour } from '../types'

export const TOUR_DMS_BASICO: Tour = {
  id: 'dms.basico',
  modulo: 'dms',
  titulo: 'tours.dms.basico.titulo',
  descripcion: 'tours.dms.basico.descripcion',
  duracionMin: 2,
  nivel: 'basico',
  version: 1,
  pasos: [
    {
      id: 'intro',
      tipo: 'modal',
      titulo: 'tours.dms.basico.pasos.intro.titulo',
      cuerpo: 'tours.dms.basico.pasos.intro.cuerpo',
    },
    {
      id: 'tablero',
      ruta: '/dms',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.dms.basico.pasos.tablero.titulo',
      cuerpo: 'tours.dms.basico.pasos.tablero.cuerpo',
    },
    {
      id: 'repo',
      ruta: '/dms/repositorio',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.dms.basico.pasos.repo.titulo',
      cuerpo: 'tours.dms.basico.pasos.repo.cuerpo',
    },
    {
      id: 'docs',
      ruta: '/dms/documentos',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.dms.basico.pasos.docs.titulo',
      cuerpo: 'tours.dms.basico.pasos.docs.cuerpo',
    },
  ],
}
