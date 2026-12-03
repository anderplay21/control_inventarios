import { ACENTO } from '@/config/marca'
import { WORKSPACES } from '@/components/layout/WorkspacePanel'
import type { Tour } from '../types'
import { TOUR_PLATAFORMA } from './plataforma'
import { TOUR_CONTROL_BASICO } from './control'
import { TOUR_EAM_BASICO, TOUR_EAM_OT, TOUR_EAM_PREVENTIVO, TOUR_EAM_LUBRICACION, TOUR_EAM_LLANTAS } from './eam'
import { TOUR_WMS_BASICO, TOUR_WMS_OPERACION } from './wms'
import { TOUR_MES_BASICO, TOUR_MES_FLUJO } from './mes'
import { TOUR_ERP_BASICO, TOUR_ERP_CONTABILIDAD } from './erp'
import { TOUR_POS_BASICO, TOUR_POS_VENTA } from './pos'
import { TOUR_CRM_BASICO, TOUR_CRM_PROSPECCION } from './crm'
import { TOUR_COMMAND_BASICO, TOUR_COMMAND_AVANZADO } from './command'
import { TOUR_GRC_BASICO } from './grc'
import { TOUR_QMS_BASICO } from './qms'
import { TOUR_DMS_BASICO } from './dms'
import { TOUR_TMS_BASICO } from './tms'
import { TOUR_AGS_BASICO } from './ags'
import { TOUR_REENCAUCHE_BASICO } from './reencauche'
import { TOUR_GH_BASICO } from './gh'
import { TOUR_LMS_BASICO } from './lms'
import { TOUR_APS_BASICO } from './aps'
import { TOUR_SCM_BASICO } from './scm'
import { TOUR_SST_BASICO } from './sst'
import { TOUR_CONFIG_BASICO } from './config'

export const TODOS_LOS_TOURS: Tour[] = [
  TOUR_PLATAFORMA,
  TOUR_CONTROL_BASICO,
  TOUR_EAM_BASICO,
  TOUR_EAM_OT,
  TOUR_EAM_PREVENTIVO,
  TOUR_EAM_LUBRICACION,
  TOUR_EAM_LLANTAS,
  TOUR_WMS_BASICO,
  TOUR_WMS_OPERACION,
  TOUR_MES_BASICO,
  TOUR_MES_FLUJO,
  TOUR_ERP_BASICO,
  TOUR_ERP_CONTABILIDAD,
  TOUR_POS_BASICO,
  TOUR_POS_VENTA,
  TOUR_CRM_BASICO,
  TOUR_CRM_PROSPECCION,
  TOUR_COMMAND_BASICO,
  TOUR_COMMAND_AVANZADO,
  TOUR_GRC_BASICO,
  TOUR_QMS_BASICO,
  TOUR_DMS_BASICO,
  TOUR_TMS_BASICO,
  TOUR_AGS_BASICO,
  TOUR_REENCAUCHE_BASICO,
  TOUR_GH_BASICO,
  TOUR_LMS_BASICO,
  TOUR_APS_BASICO,
  TOUR_SCM_BASICO,
  TOUR_SST_BASICO,
  TOUR_CONFIG_BASICO,
]

export const TOURS_POR_ID: Record<string, Tour> = Object.fromEntries(
  TODOS_LOS_TOURS.map(t => [t.id, t])
)

export function obtenerTour(id: string): Tour | undefined {
  return TOURS_POR_ID[id]
}

export function infoModuloTour(moduloId: string): { nombreKey: string; color: string } {
  if (moduloId === 'plataforma') {
    return { nombreKey: 'primerosPasos.plataforma', color: ACENTO.base }
  }
  const ws = WORKSPACES.find(w => w.id === moduloId)
  return {
    nombreKey: ws?.label ?? moduloId,
    color: ws?.color ?? ACENTO.base,
  }
}
