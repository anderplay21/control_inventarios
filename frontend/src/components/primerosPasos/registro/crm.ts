import type { Tour } from '../types'

export const TOUR_CRM_BASICO: Tour = {
  id: 'crm.basico',
  modulo: 'crm',
  titulo: 'tours.crm.basico.titulo',
  descripcion: 'tours.crm.basico.descripcion',
  duracionMin: 2,
  nivel: 'basico',
  version: 1,
  pasos: [
    {
      id: 'intro',
      tipo: 'modal',
      titulo: 'tours.crm.basico.pasos.intro.titulo',
      cuerpo: 'tours.crm.basico.pasos.intro.cuerpo',
    },
    {
      id: 'tablero',
      ruta: '/crm',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.crm.basico.pasos.tablero.titulo',
      cuerpo: 'tours.crm.basico.pasos.tablero.cuerpo',
    },
    {
      id: 'oportunidades',
      ruta: '/crm/oportunidades',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.crm.basico.pasos.oportunidades.titulo',
      cuerpo: 'tours.crm.basico.pasos.oportunidades.cuerpo',
    },
    {
      id: 'reportes',
      ruta: '/crm/reportes',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.crm.basico.pasos.reportes.titulo',
      cuerpo: 'tours.crm.basico.pasos.reportes.cuerpo',
    },
  ],
}

export const TOUR_CRM_PROSPECCION: Tour = {
  id: 'crm.prospeccion',
  modulo: 'crm',
  titulo: 'tours.crm.prospeccion.titulo',
  descripcion: 'tours.crm.prospeccion.descripcion',
  duracionMin: 2,
  nivel: 'avanzado',
  version: 1,
  pasos: [
    {
      id: 'lista',
      ruta: '/crm/leads',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.crm.prospeccion.pasos.lista.titulo',
      cuerpo: 'tours.crm.prospeccion.pasos.lista.cuerpo',
    },
    {
      id: 'nuevo',
      ruta: '/crm/leads',
      ancla: 'crm.nuevo-lead',
      posicion: 'left',
      titulo: 'tours.crm.prospeccion.pasos.nuevo.titulo',
      cuerpo: 'tours.crm.prospeccion.pasos.nuevo.cuerpo',
    },
    {
      id: 'cierre',
      tipo: 'modal',
      titulo: 'tours.crm.prospeccion.pasos.cierre.titulo',
      cuerpo: 'tours.crm.prospeccion.pasos.cierre.cuerpo',
    },
  ],
}
