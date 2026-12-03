import type { Tour } from '../types'

export const TOUR_EAM_BASICO: Tour = {
  id: 'eam.basico',
  modulo: 'eam',
  titulo: 'tours.eam.basico.titulo',
  descripcion: 'tours.eam.basico.descripcion',
  duracionMin: 2,
  nivel: 'basico',
  version: 1,
  pasos: [
    {
      id: 'intro',
      tipo: 'modal',
      titulo: 'tours.eam.basico.pasos.intro.titulo',
      cuerpo: 'tours.eam.basico.pasos.intro.cuerpo',
    },
    {
      id: 'tablero',
      ruta: '/eam',
      ancla: 'eam.tablero',
      posicion: 'bottom',
      titulo: 'tours.eam.basico.pasos.tablero.titulo',
      cuerpo: 'tours.eam.basico.pasos.tablero.cuerpo',
    },
    {
      id: 'activos',
      ruta: '/eam/activos',
      ancla: 'eam.activos-lista',
      posicion: 'top',
      titulo: 'tours.eam.basico.pasos.activos.titulo',
      cuerpo: 'tours.eam.basico.pasos.activos.cuerpo',
    },
    {
      id: 'crear',
      ruta: '/eam/activos',
      ancla: 'eam.crear-activo',
      posicion: 'left',
      titulo: 'tours.eam.basico.pasos.crear.titulo',
      cuerpo: 'tours.eam.basico.pasos.crear.cuerpo',
    },
    {
      id: 'reportes',
      ruta: '/eam/reportes',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.eam.basico.pasos.reportes.titulo',
      cuerpo: 'tours.eam.basico.pasos.reportes.cuerpo',
    },
  ],
}

export const TOUR_EAM_OT: Tour = {
  id: 'eam.ot',
  modulo: 'eam',
  titulo: 'tours.eam.ot.titulo',
  descripcion: 'tours.eam.ot.descripcion',
  duracionMin: 2,
  nivel: 'avanzado',
  version: 1,
  pasos: [
    {
      id: 'kpis',
      ruta: '/eam/ordenes-trabajo',
      ancla: 'eam.ot-kpis',
      posicion: 'bottom',
      titulo: 'tours.eam.ot.pasos.kpis.titulo',
      cuerpo: 'tours.eam.ot.pasos.kpis.cuerpo',
    },
    {
      id: 'nueva',
      ruta: '/eam/ordenes-trabajo',
      ancla: 'eam.nueva-ot',
      posicion: 'left',
      titulo: 'tours.eam.ot.pasos.nueva.titulo',
      cuerpo: 'tours.eam.ot.pasos.nueva.cuerpo',
    },
    {
      id: 'cierre',
      tipo: 'modal',
      titulo: 'tours.eam.ot.pasos.cierre.titulo',
      cuerpo: 'tours.eam.ot.pasos.cierre.cuerpo',
    },
  ],
}

export const TOUR_EAM_PREVENTIVO: Tour = {
  id: 'eam.preventivo',
  modulo: 'eam',
  titulo: 'tours.eam.preventivo.titulo',
  descripcion: 'tours.eam.preventivo.descripcion',
  duracionMin: 2,
  nivel: 'avanzado',
  version: 1,
  pasos: [
    {
      id: 'tabs',
      ruta: '/eam/planes',
      ancla: 'eam.planes-tabs',
      posicion: 'bottom',
      titulo: 'tours.eam.preventivo.pasos.tabs.titulo',
      cuerpo: 'tours.eam.preventivo.pasos.tabs.cuerpo',
    },
    {
      id: 'nueva',
      ruta: '/eam/planes',
      ancla: 'eam.nueva-rutina',
      posicion: 'left',
      titulo: 'tours.eam.preventivo.pasos.nueva.titulo',
      cuerpo: 'tours.eam.preventivo.pasos.nueva.cuerpo',
    },
    {
      id: 'cierre',
      tipo: 'modal',
      titulo: 'tours.eam.preventivo.pasos.cierre.titulo',
      cuerpo: 'tours.eam.preventivo.pasos.cierre.cuerpo',
    },
  ],
}

export const TOUR_EAM_LUBRICACION: Tour = {
  id: 'eam.lubricacion',
  modulo: 'eam',
  titulo: 'tours.eam.lubricacion.titulo',
  descripcion: 'tours.eam.lubricacion.descripcion',
  duracionMin: 2,
  nivel: 'avanzado',
  version: 1,
  pasos: [
    {
      id: 'muestra',
      ruta: '/eam/lubricacion',
      ancla: 'eam.lube-registrar',
      posicion: 'bottom',
      titulo: 'tours.eam.lubricacion.pasos.muestra.titulo',
      cuerpo: 'tours.eam.lubricacion.pasos.muestra.cuerpo',
    },
    {
      id: 'reportes',
      ruta: '/eam/lubricacion',
      ancla: 'eam.lube-reportes',
      posicion: 'bottom',
      titulo: 'tours.eam.lubricacion.pasos.reportes.titulo',
      cuerpo: 'tours.eam.lubricacion.pasos.reportes.cuerpo',
    },
    {
      id: 'cierre',
      tipo: 'modal',
      titulo: 'tours.eam.lubricacion.pasos.cierre.titulo',
      cuerpo: 'tours.eam.lubricacion.pasos.cierre.cuerpo',
    },
  ],
}

export const TOUR_EAM_LLANTAS: Tour = {
  id: 'eam.llantas',
  modulo: 'eam',
  titulo: 'tours.eam.llantas.titulo',
  descripcion: 'tours.eam.llantas.descripcion',
  duracionMin: 2,
  nivel: 'avanzado',
  version: 1,
  pasos: [
    {
      id: 'tabs',
      ruta: '/eam/neumaticos',
      ancla: 'eam.llantas-tabs',
      posicion: 'bottom',
      titulo: 'tours.eam.llantas.pasos.tabs.titulo',
      cuerpo: 'tours.eam.llantas.pasos.tabs.cuerpo',
    },
    {
      id: 'nueva',
      ruta: '/eam/neumaticos',
      ancla: 'eam.llantas-nuevo',
      posicion: 'left',
      titulo: 'tours.eam.llantas.pasos.nueva.titulo',
      cuerpo: 'tours.eam.llantas.pasos.nueva.cuerpo',
    },
    {
      id: 'cierre',
      tipo: 'modal',
      titulo: 'tours.eam.llantas.pasos.cierre.titulo',
      cuerpo: 'tours.eam.llantas.pasos.cierre.cuerpo',
    },
  ],
}
