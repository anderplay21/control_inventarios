export interface DefinicionHito {
  id: string
  modulo: string
  tituloKey: string
  tituloDefault: string
  duracionMin: number
  tourId: string
  permiso?: string
}

export const HITOS_PRIMEROS_PASOS: DefinicionHito[] = [
  {
    id: 'plataforma.tour_visto',
    modulo: 'plataforma',
    tituloKey: 'primerosPasos.hitos.tourPlataforma',
    tituloDefault: 'Completar el recorrido general de la plataforma',
    duracionMin: 2,
    tourId: 'plataforma.basico',
  },
  {
    id: 'perfil.completado',
    modulo: 'plataforma',
    tituloKey: 'primerosPasos.hitos.perfilCompletado',
    tituloDefault: 'Verificar tu perfil y preferencias',
    duracionMin: 1,
    tourId: 'plataforma.basico',
  },
  {
    id: 'usuario.invitado',
    modulo: 'config',
    tituloKey: 'primerosPasos.hitos.usuarioInvitado',
    tituloDefault: 'Invitar o crear un usuario en tu equipo',
    duracionMin: 2,
    tourId: 'config.basico',
    permiso: 'usuarios',
  },
  {
    id: 'eam.primer_activo_creado',
    modulo: 'eam',
    tituloKey: 'primerosPasos.hitos.eamActivo',
    tituloDefault: 'Registrar tu primer activo o vehículo',
    duracionMin: 2,
    tourId: 'eam.basico',
  },
  {
    id: 'eam.primera_ot_creada',
    modulo: 'eam',
    tituloKey: 'primerosPasos.hitos.eamOt',
    tituloDefault: 'Crear tu primera orden de trabajo',
    duracionMin: 2,
    tourId: 'eam.ot',
  },
  {
    id: 'wms.primera_recepcion',
    modulo: 'wms',
    tituloKey: 'primerosPasos.hitos.wmsRecepcion',
    tituloDefault: 'Registrar tu primera recepción en bodega',
    duracionMin: 2,
    tourId: 'wms.operacion',
  },
  {
    id: 'pos.primera_venta',
    modulo: 'pos',
    tituloKey: 'primerosPasos.hitos.posVenta',
    tituloDefault: 'Realizar tu primera venta en POS',
    duracionMin: 2,
    tourId: 'pos.venta',
  },
  {
    id: 'crm.primer_prospecto',
    modulo: 'crm',
    tituloKey: 'primerosPasos.hitos.crmProspecto',
    tituloDefault: 'Crear tu primer prospecto comercial',
    duracionMin: 2,
    tourId: 'crm.prospeccion',
  },
]
