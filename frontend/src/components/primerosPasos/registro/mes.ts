import type { Tour } from '../types'

export const TOUR_MES_BASICO: Tour = {
  id: 'mes.basico',
  modulo: 'mes',
  titulo: 'tours.mes.basico.titulo',
  descripcion: 'tours.mes.basico.descripcion',
  duracionMin: 2,
  nivel: 'basico',
  version: 1,
  pasos: [
    {
      id: 'intro',
      tipo: 'modal',
      titulo: 'tours.mes.basico.pasos.intro.titulo',
      cuerpo: 'tours.mes.basico.pasos.intro.cuerpo',
    },
    {
      id: 'tablero',
      ruta: '/mes',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.mes.basico.pasos.tablero.titulo',
      cuerpo: 'tours.mes.basico.pasos.tablero.cuerpo',
    },
    {
      id: 'ordenes',
      ruta: '/mes/ordenes',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.mes.basico.pasos.ordenes.titulo',
      cuerpo: 'tours.mes.basico.pasos.ordenes.cuerpo',
    },
    {
      id: 'reportes',
      ruta: '/mes/reportes',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.mes.basico.pasos.reportes.titulo',
      cuerpo: 'tours.mes.basico.pasos.reportes.cuerpo',
    },
  ],
}

export const TOUR_MES_FLUJO: Tour = {
  id: 'mes.flujo',
  modulo: 'mes',
  titulo: 'tours.mes.flujo.titulo',
  descripcion: 'tours.mes.flujo.descripcion',
  duracionMin: 2,
  nivel: 'avanzado',
  version: 1,
  pasos: [
    {
      id: 'config',
      ruta: '/mes/planta',
      ancla: 'mes.planta-config',
      posicion: 'left',
      titulo: 'tours.mes.flujo.pasos.config.titulo',
      cuerpo: 'tours.mes.flujo.pasos.config.cuerpo',
    },
    {
      id: 'esquema',
      ruta: '/mes/planta',
      ancla: 'mes.abrir-esquema',
      posicion: 'bottom',
      titulo: 'tours.mes.flujo.pasos.esquema.titulo',
      cuerpo: 'tours.mes.flujo.pasos.esquema.cuerpo',
    },
    {
      id: 'cierre',
      tipo: 'modal',
      titulo: 'tours.mes.flujo.pasos.cierre.titulo',
      cuerpo: 'tours.mes.flujo.pasos.cierre.cuerpo',
    },
  ],
}
