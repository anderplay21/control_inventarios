import type { Tour } from '../types'

export const TOUR_WMS_BASICO: Tour = {
  id: 'wms.basico',
  modulo: 'wms',
  titulo: 'tours.wms.basico.titulo',
  descripcion: 'tours.wms.basico.descripcion',
  duracionMin: 2,
  nivel: 'basico',
  version: 1,
  pasos: [
    {
      id: 'intro',
      tipo: 'modal',
      titulo: 'tours.wms.basico.pasos.intro.titulo',
      cuerpo: 'tours.wms.basico.pasos.intro.cuerpo',
    },
    {
      id: 'tablero',
      ruta: '/wms',
      ancla: 'wms.tablero',
      posicion: 'bottom',
      titulo: 'tours.wms.basico.pasos.tablero.titulo',
      cuerpo: 'tours.wms.basico.pasos.tablero.cuerpo',
    },
    {
      id: 'inventario',
      ruta: '/wms/inventario',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.wms.basico.pasos.inventario.titulo',
      cuerpo: 'tours.wms.basico.pasos.inventario.cuerpo',
    },
    {
      id: 'indicadores',
      ruta: '/wms/indicadores',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.wms.basico.pasos.indicadores.titulo',
      cuerpo: 'tours.wms.basico.pasos.indicadores.cuerpo',
    },
  ],
}

export const TOUR_WMS_OPERACION: Tour = {
  id: 'wms.operacion',
  modulo: 'wms',
  titulo: 'tours.wms.operacion.titulo',
  descripcion: 'tours.wms.operacion.descripcion',
  duracionMin: 2,
  nivel: 'avanzado',
  version: 1,
  pasos: [
    {
      id: 'oc',
      ruta: '/wms/recepcion',
      ancla: 'wms.nueva-oc',
      posicion: 'left',
      titulo: 'tours.wms.operacion.pasos.oc.titulo',
      cuerpo: 'tours.wms.operacion.pasos.oc.cuerpo',
    },
    {
      id: 'recepcion',
      ruta: '/wms/recepcion',
      ancla: 'wms.nueva-recepcion',
      posicion: 'left',
      titulo: 'tours.wms.operacion.pasos.recepcion.titulo',
      cuerpo: 'tours.wms.operacion.pasos.recepcion.cuerpo',
    },
    {
      id: 'ubicacion',
      ruta: '/wms/inventario',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.wms.operacion.pasos.ubicacion.titulo',
      cuerpo: 'tours.wms.operacion.pasos.ubicacion.cuerpo',
    },
    {
      id: 'despacho',
      ruta: '/wms/despacho',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.wms.operacion.pasos.despacho.titulo',
      cuerpo: 'tours.wms.operacion.pasos.despacho.cuerpo',
    },
  ],
}
