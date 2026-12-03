import type { Tour } from '../types'

export const TOUR_SST_BASICO: Tour = {
  id: 'sst.basico',
  modulo: 'sst',
  titulo: 'tours.sst.basico.titulo',
  descripcion: 'tours.sst.basico.descripcion',
  duracionMin: 2,
  nivel: 'basico',
  version: 1,
  pasos: [
    {
      id: 'intro',
      tipo: 'modal',
      titulo: 'tours.sst.basico.pasos.intro.titulo',
      cuerpo: 'tours.sst.basico.pasos.intro.cuerpo',
    },
    {
      id: 'tablero',
      ruta: '/sst',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.sst.basico.pasos.tablero.titulo',
      cuerpo: 'tours.sst.basico.pasos.tablero.cuerpo',
    },
    {
      id: 'incidentes',
      ruta: '/sst/incidentes',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.sst.basico.pasos.incidentes.titulo',
      cuerpo: 'tours.sst.basico.pasos.incidentes.cuerpo',
    },
    {
      id: 'indicadores',
      ruta: '/sst/indicadores',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.sst.basico.pasos.indicadores.titulo',
      cuerpo: 'tours.sst.basico.pasos.indicadores.cuerpo',
    },
  ],
}
