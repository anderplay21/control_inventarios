import type { Tour } from '../types'

export const TOUR_CONFIG_BASICO: Tour = {
  id: 'config.basico',
  modulo: 'config',
  titulo: 'tours.config.basico.titulo',
  descripcion: 'tours.config.basico.descripcion',
  duracionMin: 2,
  nivel: 'basico',
  version: 1,
  pasos: [
    {
      id: 'intro',
      tipo: 'modal',
      titulo: 'tours.config.basico.pasos.intro.titulo',
      cuerpo: 'tours.config.basico.pasos.intro.cuerpo',
    },
    {
      id: 'usuario',
      ruta: '/usuarios',
      ancla: 'config.nuevo-usuario',
      posicion: 'left',
      permiso: 'usuarios',
      titulo: 'tours.config.basico.pasos.usuario.titulo',
      cuerpo: 'tours.config.basico.pasos.usuario.cuerpo',
    },
    {
      id: 'roles',
      ruta: '/usuarios/roles',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      permiso: 'usuarios',
      titulo: 'tours.config.basico.pasos.roles.titulo',
      cuerpo: 'tours.config.basico.pasos.roles.cuerpo',
    },
    {
      id: 'general',
      ruta: '/configuracion',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.config.basico.pasos.general.titulo',
      cuerpo: 'tours.config.basico.pasos.general.cuerpo',
    },
  ],
}
