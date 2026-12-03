import type { Tour } from '../types'

export const TOUR_GH_BASICO: Tour = {
  id: 'gh.basico',
  modulo: 'gh',
  titulo: 'tours.gh.basico.titulo',
  descripcion: 'tours.gh.basico.descripcion',
  duracionMin: 2,
  nivel: 'basico',
  version: 1,
  pasos: [
    {
      id: 'intro',
      tipo: 'modal',
      titulo: 'tours.gh.basico.pasos.intro.titulo',
      cuerpo: 'tours.gh.basico.pasos.intro.cuerpo',
    },
    {
      id: 'tablero',
      ruta: '/gh',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.gh.basico.pasos.tablero.titulo',
      cuerpo: 'tours.gh.basico.pasos.tablero.cuerpo',
    },
    {
      id: 'colaboradores',
      ruta: '/gh/colaboradores',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.gh.basico.pasos.colaboradores.titulo',
      cuerpo: 'tours.gh.basico.pasos.colaboradores.cuerpo',
    },
    {
      id: 'nomina',
      ruta: '/gh/nomina',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.gh.basico.pasos.nomina.titulo',
      cuerpo: 'tours.gh.basico.pasos.nomina.cuerpo',
    },
  ],
}
