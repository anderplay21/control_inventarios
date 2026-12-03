import type { Tour } from '../types'

export const TOUR_COMMAND_BASICO: Tour = {
  id: 'command.basico',
  modulo: 'command',
  titulo: 'tours.command.basico.titulo',
  descripcion: 'tours.command.basico.descripcion',
  duracionMin: 1,
  nivel: 'basico',
  version: 1,
  pasos: [
    {
      id: 'intro',
      tipo: 'modal',
      titulo: 'tours.command.basico.pasos.intro.titulo',
      cuerpo: 'tours.command.basico.pasos.intro.cuerpo',
    },
    {
      id: 'tablero',
      ruta: '/command-center',
      ancla: 'command.tablero',
      posicion: 'bottom',
      titulo: 'tours.command.basico.pasos.tablero.titulo',
      cuerpo: 'tours.command.basico.pasos.tablero.cuerpo',
    },
    {
      id: 'nav',
      ancla: 'plataforma.navegacion',
      posicion: 'right',
      titulo: 'tours.command.basico.pasos.nav.titulo',
      cuerpo: 'tours.command.basico.pasos.nav.cuerpo',
    },
  ],
}

export const TOUR_COMMAND_AVANZADO: Tour = {
  id: 'command.avanzado',
  modulo: 'command',
  titulo: 'tours.command.avanzado.titulo',
  descripcion: 'tours.command.avanzado.descripcion',
  duracionMin: 2,
  nivel: 'avanzado',
  version: 1,
  pasos: [
    {
      id: 'tablero',
      ruta: '/command-center',
      ancla: 'command.tablero',
      posicion: 'bottom',
      titulo: 'tours.command.avanzado.pasos.tablero.titulo',
      cuerpo: 'tours.command.avanzado.pasos.tablero.cuerpo',
    },
    {
      id: 'cierre',
      tipo: 'modal',
      titulo: 'tours.command.avanzado.pasos.cierre.titulo',
      cuerpo: 'tours.command.avanzado.pasos.cierre.cuerpo',
    },
  ],
}
