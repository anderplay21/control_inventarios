import type { Tour } from '../types'

export const TOUR_ERP_BASICO: Tour = {
  id: 'erp.basico',
  modulo: 'erp',
  titulo: 'tours.erp.basico.titulo',
  descripcion: 'tours.erp.basico.descripcion',
  duracionMin: 2,
  nivel: 'basico',
  version: 1,
  pasos: [
    {
      id: 'intro',
      tipo: 'modal',
      titulo: 'tours.erp.basico.pasos.intro.titulo',
      cuerpo: 'tours.erp.basico.pasos.intro.cuerpo',
    },
    {
      id: 'tablero',
      ruta: '/erp',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.erp.basico.pasos.tablero.titulo',
      cuerpo: 'tours.erp.basico.pasos.tablero.cuerpo',
    },
    {
      id: 'contabilidad',
      ruta: '/erp/contabilidad',
      ancla: 'erp.contabilidad-tabs',
      posicion: 'bottom',
      titulo: 'tours.erp.basico.pasos.contabilidad.titulo',
      cuerpo: 'tours.erp.basico.pasos.contabilidad.cuerpo',
    },
    {
      id: 'reportes',
      ruta: '/erp/reportes',
      ancla: 'plataforma.contenido',
      posicion: 'bottom',
      titulo: 'tours.erp.basico.pasos.reportes.titulo',
      cuerpo: 'tours.erp.basico.pasos.reportes.cuerpo',
    },
  ],
}

export const TOUR_ERP_CONTABILIDAD: Tour = {
  id: 'erp.contabilidad',
  modulo: 'erp',
  titulo: 'tours.erp.contabilidad.titulo',
  descripcion: 'tours.erp.contabilidad.descripcion',
  duracionMin: 2,
  nivel: 'avanzado',
  version: 1,
  pasos: [
    {
      id: 'tabs',
      ruta: '/erp/contabilidad',
      ancla: 'erp.contabilidad-tabs',
      posicion: 'bottom',
      titulo: 'tours.erp.contabilidad.pasos.tabs.titulo',
      cuerpo: 'tours.erp.contabilidad.pasos.tabs.cuerpo',
    },
    {
      id: 'cuenta',
      ruta: '/erp/contabilidad',
      ancla: 'erp.nueva-cuenta',
      posicion: 'left',
      titulo: 'tours.erp.contabilidad.pasos.cuenta.titulo',
      cuerpo: 'tours.erp.contabilidad.pasos.cuenta.cuerpo',
    },
    {
      id: 'asiento',
      ruta: '/erp/contabilidad',
      ancla: 'erp.nuevo-comprobante',
      posicion: 'left',
      titulo: 'tours.erp.contabilidad.pasos.asiento.titulo',
      cuerpo: 'tours.erp.contabilidad.pasos.asiento.cuerpo',
    },
  ],
}
