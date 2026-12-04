/**
 * Las vistas de conjunto del transporte: costos, OTIF, planeación y documentos.
 *
 * Las otras pantallas de TMS arman sus URL con `apiClient` directamente; estas
 * cuatro eran maqueta y nacen con sus rutas en un solo sitio.
 */
import { apiClient } from './client'

const get = <T,>(ruta: string, params?: Record<string, unknown>) =>
  apiClient.get<T>(ruta, { params }).then(r => r.data)

export interface CostoDesglose {
  id: number
  combustible: number; peajes: number; viaticos: number
  horas_extras: number; mantenimiento: number; costos_indirectos: number
  valor_flete_cobrado: number; notas?: string | null
  /** Calculados por el servidor con la distancia actual del viaje. */
  costo_total: number; margen: number
  margen_pct: number | null; costo_por_km: number | null
}

export interface ViajeCosto {
  viaje_id: number; codigo: string; estado: string
  origen?: string | null; destino?: string | null; conductor?: string | null
  distancia_km?: number | null; num_entregas?: number | null
  valor_flete?: number | null; fecha?: string | null
  costo: CostoDesglose | null
}

export type ComponentesCosto = Pick<CostoDesglose,
  'combustible' | 'peajes' | 'viaticos' | 'horas_extras' | 'mantenimiento' | 'costos_indirectos' | 'valor_flete_cobrado'>
  & { notas?: string | null }

export interface ViajeOTIF {
  viaje_id: number; codigo: string
  cliente?: string | null; conductor?: string | null
  origen?: string | null; destino?: string | null
  fecha_programada?: string | null; fecha_real?: string | null
  horas_retraso?: number | null
  /** null = no se sabe (sin fecha programada / nadie lo confirmó). */
  on_time: boolean | null; in_full: boolean | null; otif: boolean | null
  motivo?: string | null
}

export interface ResumenOTIF {
  on_time_rate: number; in_full_rate: number; otif_rate: number
  total: number; sin_confirmar_in_full: number
}

export interface Planeacion {
  pendientes: {
    viaje_id: number; codigo: string; cliente?: string | null
    origen?: string | null; destino?: string | null
    peso_kg?: number | null; volumen_m3?: number | null
    tipo_servicio?: string | null
    fecha_cargue?: string | null; fecha_entrega?: string | null
    valor_flete?: number | null
  }[]
  vehiculos: {
    id: number; placa: string; tipo?: string | null; estado: string
    capacidad_kg?: number | null; volumen_m3?: number | null
    carga_asignada_kg: number; capacidad_libre_kg?: number | null
    viaje_activo?: string | null
  }[]
  conductores: {
    id: number; nombre: string; licencia?: string | null
    licencia_vence?: string | null; licencia_vencida: boolean
    viaje_activo?: string | null
  }[]
}

export interface DocumentoTMS {
  id: number; viaje_id: number; tipo_documento: string
  numero?: string | null; fecha_emision?: string | null
  archivo_url?: string | null; estado: string; observaciones?: string | null
}

export interface ViajeResumen {
  id: number; codigo: string; estado: string
  origen_ciudad?: string | null; destino_ciudad?: string | null
  conductor_nombre?: string | null; vehiculo_placa?: string | null
  fecha_programada_cargue?: string | null
}

export interface PendienteDocs {
  viaje_id: number; codigo: string; estado: string
  origen?: string | null; destino?: string | null
  fecha_programada?: string | null; faltantes: string[]
}

export interface POD {
  id: number; viaje_id: number; codigo_viaje: string
  destino?: string | null; conductor?: string | null
  receptor_nombre?: string | null; receptor_documento?: string | null
  lat?: number | null; lng?: number | null; fecha_hora?: string | null
  foto_url?: string | null; firma_url?: string | null
  observaciones?: string | null
}

export const tmsApi = {
  costos: (f?: { fecha_desde?: string; fecha_hasta?: string }) => get<ViajeCosto[]>('/tms/costos', f),
  crearCostos: (viaje_id: number, d: ComponentesCosto) =>
    apiClient.post('/tms/costos', { viaje_id, ...d }).then(r => r.data),
  editarCostos: (costo_id: number, d: ComponentesCosto) =>
    apiClient.put(`/tms/costos/${costo_id}`, d).then(r => r.data),

  otif: (f?: { fecha_desde?: string; fecha_hasta?: string }) => get<ViajeOTIF[]>('/tms/otif/viajes', f),
  resumenOtif: (f?: { fecha_desde?: string; fecha_hasta?: string }) => get<ResumenOTIF>('/tms/otif/resumen', f),
  confirmarInFull: (viaje_id: number, in_full: boolean | null, motivo?: string | null) =>
    apiClient.put(`/tms/viajes/${viaje_id}/in-full`, { in_full, motivo }).then(r => r.data),

  planeacion: () => get<Planeacion>('/tms/planeacion'),
  asignar: (d: { viaje_id: number; vehiculo_id: number; conductor_hcm_id: number }) =>
    apiClient.post('/tms/planeacion/asignar', d).then(r => r.data),

  viajes: (f?: { estado?: string; per_page?: number }) =>
    get<{ items: ViajeResumen[]; total: number }>('/tms/viajes', { per_page: 100, ...f }),
  viaje: (id: number) => get<ViajeResumen>(`/tms/viajes/${id}`),
  documentos: (viaje_id: number) => get<DocumentoTMS[]>(`/tms/viajes/${viaje_id}/documentos`),
  crearDocumento: (d: Partial<DocumentoTMS>) => apiClient.post<DocumentoTMS>('/tms/documentos', d).then(r => r.data),
  editarDocumento: (id: number, d: Partial<DocumentoTMS>) =>
    apiClient.put<DocumentoTMS>(`/tms/documentos/${id}`, d).then(r => r.data),
  borrarDocumento: (id: number) => apiClient.delete(`/tms/documentos/${id}`),
  pendientesDocs: () => get<PendienteDocs[]>('/tms/documentos/pendientes'),
  pods: () => get<POD[]>('/tms/pod'),
  crearPod: (d: Partial<POD> & { viaje_id: number }) => apiClient.post('/tms/pod', d).then(r => r.data),

  // ── Lo que se registra dentro de un viaje ──
  /** El servidor responde 404 mientras no haya prueba de entrega: aquí es «todavía no», no un error. */
  pod: (viaje_id: number) => get<POD>(`/tms/viajes/${viaje_id}/pod`)
    .catch((e: any) => (e?.response?.status === 404 ? null : Promise.reject(e))),
  paradas: (viaje_id: number) => get<ParadaTMS[]>(`/tms/viajes/${viaje_id}/paradas`),
  crearParada: (d: Partial<ParadaTMS> & { viaje_id: number }) => apiClient.post('/tms/paradas', d).then(r => r.data),
  estadoParada: (id: number, estado: string, extra?: { tiempo_real_llegada?: string; tiempo_real_salida?: string
    cantidad_recogida?: number; remision_recogida?: string }) =>
    apiClient.put(`/tms/paradas/${id}/estado`, null, { params: { estado, ...extra } }).then(r => r.data),
  borrarParada: (id: number) => apiClient.delete(`/tms/paradas/${id}`),
  eventos: (viaje_id: number) => get<EventoTMS[]>(`/tms/viajes/${viaje_id}/eventos`),
  crearEvento: (d: Partial<EventoTMS> & { viaje_id: number; tipo_evento: string }) =>
    apiClient.post('/tms/eventos', d).then(r => r.data),
  alertas: (f?: { viaje_id?: number; leida?: boolean }) => get<AlertaTMS[]>('/tms/alertas', f),
  crearAlerta: (d: Partial<AlertaTMS> & { tipo: string; nivel: string; mensaje: string }) =>
    apiClient.post('/tms/alertas', d).then(r => r.data),
  leerAlerta: (id: number) => apiClient.put(`/tms/alertas/${id}/leer`).then(r => r.data),

  // ── Geocercas en corredor y motor de rutas (Valhalla + PostGIS) ──
  divipola: (q = '', limit = 20) => get<MunicipioDivipola[]>('/tms/divipola', { q, limit }),
  valhallaEstado: () => get<EstadoValhalla>('/tms/valhalla/estado'),
  generarTrazado: (ruta_id: number, body: {
    puntos: { lat: number; lng: number; tipo?: string; etiqueta?: string }[]
    perfil?: PerfilCamionTMS
    alternativas?: number
    excluir?: { lat: number; lng: number }[]
  }) => apiClient.post<{ ruta_id: number; alternativas: AlternativaTrazadoTMS[] }>(
    `/tms/rutas/${ruta_id}/trazados/generar`, body,
  ).then(r => r.data),
  guardarTrazado: (ruta_id: number, body: {
    geojson_linea: GeoJSONLineString
    distancia_m?: number
    duracion_s?: number
    perfil_vehiculo?: Record<string, unknown>
    waypoints?: Record<string, unknown>[]
    ancho_defecto_m?: number
    fuente?: string
    notas?: string
    zonas?: ZonaRutaInputTMS[]
  }) => apiClient.post<TrazadoDetalleTMS>(`/tms/rutas/${ruta_id}/trazados`, body).then(r => r.data),
  trazadosRuta: (ruta_id: number) => get<TrazadoResumenTMS[]>(`/tms/rutas/${ruta_id}/trazados`),
  trazadoDetalle: (trazado_id: number) => get<TrazadoDetalleTMS>(`/tms/trazados/${trazado_id}`),
  tramosTrazado: (trazado_id: number, params?: { bbox?: string; limit?: number; offset?: number }) =>
    get<TramoCorredorTMS[]>(`/tms/trazados/${trazado_id}/tramos`, params),
  actualizarCorredor: (trazado_id: number, body: {
    ancho_defecto_m?: number
    tramos?: { secuencia: number; ancho_m?: number; velocidad_max_kmh?: number | null; tipo_zona?: string }[]
    zonas?: ZonaRutaInputTMS[]
    notas?: string
  }) => apiClient.put<TrazadoDetalleTMS>(`/tms/trazados/${trazado_id}/corredor`, body).then(r => r.data),
  aprobarTrazado: (trazado_id: number) =>
    apiClient.post<TrazadoDetalleTMS>(`/tms/trazados/${trazado_id}/aprobar`).then(r => r.data),
  duplicarTrazado: (trazado_id: number) =>
    apiClient.post<TrazadoDetalleTMS>(`/tms/trazados/${trazado_id}/duplicar`).then(r => r.data),
  exportarTrazado: (trazado_id: number, formato: 'geojson' | 'kml') =>
    apiClient.get<Blob>(`/tms/trazados/${trazado_id}/exportar`, {
      params: { formato },
      responseType: 'blob',
    }).then(r => r.data),
  cumplimientoViaje: (viaje_id: number) =>
    get<CumplimientoViajeTMS>(`/tms/viajes/${viaje_id}/cumplimiento`),
  torreControlCumplimiento: () =>
    get<TorreControlCumplimientoTMS>('/tms/torre-control/cumplimiento'),
  trazadoVialViaje: (viaje_id: number, incluir_restante = true) =>
    get<TrazadoVialViajeTMS>(`/tms/viajes/${viaje_id}/trazado-vial`, { incluir_restante }),
  rutaRestanteViaje: (viaje_id: number) =>
    get<RutaRestanteTMS>(`/tms/viajes/${viaje_id}/restante`),
  ligarRutaViaje: (viaje_id: number, ruta_id: number, ruta_trazado_id?: number | null) =>
    apiClient.put(`/tms/viajes/${viaje_id}`, {
      ruta_id,
      ...(ruta_trazado_id != null ? { ruta_trazado_id } : {}),
    }).then(r => r.data),
  ligarRutasMasivo: (aplicar = false) =>
    apiClient.post('/tms/viajes/ligar-rutas', null, { params: { aplicar } }).then(r => r.data),

  // ── Centro de Alertas TMS (Profundidad Fase 1) ──
  bandejaAlertas: (params?: Record<string, unknown>) =>
    get<BandejaAlertasTMS>('/tms/alertas/bandeja', params),
  detalleAlerta: (alerta_id: number) =>
    get<DetalleAlertaTMS>(`/tms/alertas/${alerta_id}/detalle`),
  accionAlerta: (alerta_id: number, body: {
    accion: 'reconocer' | 'asignar' | 'comentar' | 'escalar' | 'cerrar' | 'descartar' | 'reabrir'
    texto?: string
    responsable_id?: number
    causa_cierre_id?: number
  }) => apiClient.post(`/tms/alertas/${alerta_id}/accion`, body).then(r => r.data),
  accionAlertasMasivo: (body: {
    alerta_ids: number[]
    accion: 'reconocer' | 'asignar' | 'cerrar' | 'descartar'
    responsable_id?: number
    causa_cierre_id?: number
    texto?: string
  }) => apiClient.post('/tms/alertas/masivo', body).then(r => r.data),
  reglasAlertas: () => get<ReglaAlertaTMS[]>('/tms/alertas/reglas'),
  crearReglaAlerta: (body: Partial<ReglaAlertaTMS>) =>
    apiClient.post<ReglaAlertaTMS>('/tms/alertas/reglas', body).then(r => r.data),
  editarReglaAlerta: (id: number, body: Partial<ReglaAlertaTMS>) =>
    apiClient.put(`/tms/alertas/reglas/${id}`, body).then(r => r.data),
  eliminarReglaAlerta: (id: number) =>
    apiClient.delete(`/tms/alertas/reglas/${id}`),
  simularReglaAlerta: (id: number, dias = 7) =>
    apiClient.post<SimulacionReglaTMS>(`/tms/alertas/reglas/${id}/simular`, null, { params: { dias } }).then(r => r.data),
  evaluarReglasAhora: () =>
    apiClient.post('/tms/alertas/reglas/evaluar-ahora').then(r => r.data),
  causasCierreAlertas: () => get<CausaCierreTMS[]>('/tms/alertas/causas-cierre'),
  crearCausaCierre: (body: { tipo_alerta?: string | null; codigo: string; nombre: string }) =>
    apiClient.post<CausaCierreTMS>('/tms/alertas/causas-cierre', body).then(r => r.data),
  parametrosGeocerca: () => get<ParametroGeocercaTMS[]>('/tms/alertas/parametros-geocerca'),
  guardarParametrosGeocerca: (valores: Record<string, number>) =>
    apiClient.put('/tms/alertas/parametros-geocerca', valores).then(r => r.data),

  // Vistas 360 y acciones rápidas (Fase 2)
  vista360: <T = any>(entidad: Entidad360TMS, id: number, seccion = 'resumen') =>
    get<T>(`/tms/360/${entidad}/${id}`, { seccion }),
  registrarNovedadViaje360: (viajeId: number, body: { tipo: string; descripcion: string; latitud?: number; longitud?: number }) =>
    apiClient.post(`/tms/360/viaje/${viajeId}/novedad`, body).then(r => r.data),
  cambiarEtaViaje360: (viajeId: number, body: { nueva_eta: string; motivo: string }) =>
    apiClient.patch(`/tms/360/viaje/${viajeId}/eta`, body).then(r => r.data),
  marcarLlegadaManual360: (viajeId: number, body: { evidencia: string; fecha_llegada?: string }) =>
    apiClient.post(`/tms/360/viaje/${viajeId}/llegada-manual`, body).then(r => r.data),
  reasignarViaje360: (viajeId: number, body: { vehiculo_id?: number; conductor_hcm_id?: number; motivo: string }) =>
    apiClient.patch(`/tms/360/viaje/${viajeId}/reasignar`, body).then(r => r.data),
  bloquearVehiculoDespacho360: (vehiculoId: number, body: { bloquear: boolean; motivo: string }) =>
    apiClient.post(`/tms/360/vehiculo/${vehiculoId}/bloquear-despacho`, body).then(r => r.data),

  // Emparejamiento asistido Vehículo TMS ↔ Activo GA (EAM)
  emparejamientoGA: () => get<EmparejamientoGARespuesta>('/tms/vehiculos/emparejamiento-ga'),
  vincularVehiculoGA: (vehiculoId: number, activo_id: number | null) =>
    apiClient.put(`/tms/vehiculos/${vehiculoId}/vincular-ga`, { activo_id }).then(r => r.data),

  // Tablero interactivo (Fase 3)
  dashboardModelo: (params?: { periodo?: string; desde?: string; hasta?: string }) =>
    get<DashboardModeloTMS>('/tms/dashboard/modelo', params),

  // Torre de Control operable (Fase 4)
  torreEstado: () => get<TorreControlEstadoTMS>('/tms/torre/estado'),
  tiposNovedadTorre: () => get<TipoNovedadTorreTMS[]>('/tms/torre/tipos-novedad'),
  crearTipoNovedadTorre: (body: { codigo: string; nombre: string; severidad?: string }) =>
    apiClient.post<TipoNovedadTorreTMS>('/tms/torre/tipos-novedad', body).then(r => r.data),
  registrarNovedadTorre: (viajeId: number, body: { tipo_codigo: string; descripcion: string; foto_base64?: string | null; latitud?: number; longitud?: number }) =>
    apiClient.post(`/tms/torre/viajes/${viajeId}/novedad`, body).then(r => r.data),

  // Seguimiento accionable y motivos de no cumplimiento (Fase 5)
  motivosNoCumplimiento: (solo_activos = false) =>
    get<MotivoNoCumplimientoTMS[]>('/tms/config/motivos-no-cumplimiento', { solo_activos }),
  crearMotivoNoCumplimiento: (body: { codigo: string; nombre: string; aplica_a: 'PARCIAL' | 'FALLIDA' | 'AMBAS'; activo?: boolean }) =>
    apiClient.post<MotivoNoCumplimientoTMS>('/tms/config/motivos-no-cumplimiento', body).then(r => r.data),
  actualizarMotivoNoCumplimiento: (id: number, body: { nombre?: string; aplica_a?: 'PARCIAL' | 'FALLIDA' | 'AMBAS'; activo?: boolean }) =>
    apiClient.put<MotivoNoCumplimientoTMS>(`/tms/config/motivos-no-cumplimiento/${id}`, body).then(r => r.data),
  cerrarEntregaViaje: (viajeId: number, body: { resultado: 'COMPLETA' | 'PARCIAL' | 'FALLIDA'; motivo_id?: number; observaciones?: string; foto_base64?: string | null }) =>
    apiClient.post(`/tms/torre/viajes/${viajeId}/cierre-entrega`, body).then(r => r.data),
}

export interface MotivoNoCumplimientoTMS {
  id: number
  codigo: string
  nombre: string
  aplica_a: 'PARCIAL' | 'FALLIDA' | 'AMBAS'
  activo: boolean
}

export interface TipoNovedadTorreTMS {
  id: number
  codigo: string
  nombre: string
  severidad: string
  activo: boolean
}

export interface ViajeTorreTMS {
  id: number
  codigo: string
  estado: string
  vehiculo_id: number | null
  vehiculo_placa: string | null
  conductor_id: number | null
  conductor_nombre: string | null
  origen_ciudad: string | null
  destino_ciudad: string | null
  fecha_programada_entrega: string | null
  retraso_min: number
  lat: number | null
  lng: number | null
  velocidad_kmh: number | null
  ultima_posicion_en: string | null
  minutos_sin_gps: number | null
  cumplimiento_ruta: 'EN_RUTA' | 'DESVIADO' | 'SIN_TRAZADO'
  alertas_abiertas: number
  alertas_criticas: number
  riesgo_puntaje: number
  semaforo: 'CRITICO' | 'ALERTA' | 'NORMAL'
}

export interface AlertaTorreTMS {
  id: number
  tipo: string
  nivel: string
  estado: string
  mensaje: string
  fecha_alerta: string | null
  viaje_id: number | null
  viaje_codigo: string | null
  vehiculo_id: number | null
  vehiculo_placa: string | null
  responsable_nombre: string
  sla_vencido: boolean
}

export interface TorreControlEstadoTMS {
  actualizado_en: string
  resumen: {
    total_en_curso: number
    criticos: number
    alerta: number
    normal: number
    alertas_abiertas: number
    alertas_criticas: number
  }
  viajes: ViajeTorreTMS[]
  alertas: AlertaTorreTMS[]
  carga_operadores: { operador: string; pendientes: number }[]
  bitacora: {
    id: number
    viaje_id: number | null
    viaje_codigo: string | null
    evento: string
    detalle: string | null
    usuario_nombre: string
    creado_en: string | null
  }[]
}

export interface TablaServidorTMS {
  columnas: string[]
  filas: unknown[][]
}

export interface ViajeResumenDashTMS {
  id: number
  codigo: string
  estado: string
  dia: string
  semana: string
  mes: string
  origen: string
  destino: string
  zona: string
  tipo_servicio: string
  vehiculo_id: number | null
  vehiculo: string
  conductor_id: number | null
  conductor: string
  ruta_id: number | null
  ruta: string
  cliente_id: number | null
  cliente: string
  otif_ok: boolean | null
  otif_motivo: string | null
  distancia_km: number
  costo_total: number
  desvios: number
  retraso_min: number
}

export interface DashboardModeloTMS {
  periodo: string
  desde: string | null
  hasta: string
  flota: {
    vehiculos_totales: number
    vehiculos_usados: number
    utilizacion_pct: number
  }
  periodo_anterior: {
    viajes: number
    otif_pct: number | null
    retrasados: number
    minutos_retraso: number
    costo_por_km: number | null
    km_totales: number
    alertas: number
    desvios: number
  }
  viajes: TablaServidorTMS
  otif_causas: TablaServidorTMS
  alertas: TablaServidorTMS
  viajes_lista: ViajeResumenDashTMS[]
}

export type Entidad360TMS = 'viaje' | 'vehiculo' | 'conductor' | 'ruta' | 'cliente'

export interface ActivoGAResumen {
  id: number
  codigo: string
  nombre: string
  placa?: string | null
  estado?: string | null
  marca?: string | null
  modelo?: string | null
  kilometraje_actual?: number | null
}

export interface PropuestaEmparejamientoGA {
  vehiculo_id: number
  placa: string
  marca?: string | null
  modelo?: string | null
  tipo_vehiculo?: string | null
  estado_operativo?: string | null
  activo_id: number | null
  activo_actual: ActivoGAResumen | null
  activo_sugerido: ActivoGAResumen | null
}

export interface EmparejamientoGARespuesta {
  total_vehiculos: number
  vinculados: number
  con_sugerencia: number
  items: PropuestaEmparejamientoGA[]
  activos_disponibles: ActivoGAResumen[]
}

export interface AlertaBandejaItemTMS {
  id: number
  tipo: string
  nivel: string
  mensaje: string
  estado: 'NUEVA' | 'RECONOCIDA' | 'EN_GESTION' | 'CERRADA' | 'DESCARTADA'
  leida: boolean
  fecha_alerta: string | null
  viaje_id: number | null
  vehiculo_id: number | null
  conductor_id: number | null
  responsable_id: number | null
  responsable_nombre: string | null
  vence_sla_en: string | null
  sla_vencido: boolean
  escalada: boolean
  nivel_escalamiento: number
  regla_id: number | null
  causa_cierre_id: number | null
  comentario_cierre: string | null
  datos: Record<string, unknown>
  viaje_codigo: string | null
  origen_ciudad: string | null
  destino_ciudad: string | null
  vehiculo_placa: string | null
}

export interface BandejaAlertasTMS {
  contadores: Record<string, number>
  items: AlertaBandejaItemTMS[]
  total: number
}

export interface DetalleAlertaTMS {
  id: number
  tipo: string
  nivel: string
  mensaje: string
  estado: string
  fecha_alerta: string | null
  responsable_id: number | null
  responsable_nombre: string | null
  reconocida_en: string | null
  cerrada_en: string | null
  causa_cierre_id: number | null
  causa_cierre_nombre: string | null
  comentario_cierre: string | null
  vence_sla_en: string | null
  escalada: boolean
  nivel_escalamiento: number
  datos: Record<string, unknown>
  viaje: { id: number; codigo: string; estado: string; origen_ciudad?: string | null; destino_ciudad?: string | null } | null
  vehiculo: { id: number; placa: string; marca?: string | null; modelo?: string | null } | null
  conductor: { id: number; num_licencia?: string | null; nombre: string; telefono?: string | null } | null
  posicion: { lat: number; lng: number; timestamp?: string | null } | null
  historial_viaje: { id: number; tipo: string; nivel: string; estado: string; mensaje: string; fecha_alerta: string | null }[]
  bitacora: { id: number; accion: string; texto?: string | null; creado_en: string | null; usuario_nombre: string }[]
}

export interface ReglaAlertaTMS {
  id: number
  tipo: string
  nombre: string
  activa: boolean
  severidad: 'CRITICA' | 'ALTA' | 'MEDIA' | 'BAJA' | 'INFO'
  umbral: Record<string, unknown>
  alcance: Record<string, unknown>
  horario: Record<string, unknown>
  silencio_min: number
  sla_reconocer_min: number
  sla_cerrar_min: number
  escalar_a: unknown[]
  canales: Record<string, unknown>
  es_plantilla?: boolean
  nota_disponibilidad?: string | null
}

export interface SimulacionReglaTMS {
  regla_id: number
  tipo: string
  dias: number
  total: number
  ejemplos: { clave_dedup: string; mensaje: string; datos: Record<string, unknown> }[]
}

export interface CausaCierreTMS {
  id: number
  tipo_alerta: string | null
  codigo: string
  nombre: string
  activo: boolean
}

export interface ParametroGeocercaTMS {
  clave: string
  etiqueta: string
  valor: number
  defecto: number
  min: number
  max: number
  unidad: string
}

export type TipoTrazadoVialTMS =
  | 'AUTORIZADA'
  | 'AUTORIZADA_SUGERIDA'
  | 'REFERENCIAL'
  | 'LINEA_RECTA'

export interface RutaRestanteTMS {
  viaje_id?: number
  disponible?: boolean
  geojson_linea: GeoJSONLineString | null
  distancia_m: number | null
  duracion_s: number | null
  eta_iso: string | null
  calculado_en?: string | null
  desde_cache?: boolean
}

export interface TrazadoVialViajeTMS {
  viaje_id: number
  tipo: TipoTrazadoVialTMS
  ruta_id: number | null
  ruta_nombre: string | null
  ruta_trazado_id: number | null
  geojson_linea: GeoJSONLineString | null
  corredor_geojson: Record<string, unknown> | null
  zonas: (ZonaRutaInputTMS & { id: number; geojson: Record<string, unknown> })[]
  distancia_m: number | null
  duracion_s: number | null
  avance: {
    fraccion: number
    km_recorridos: number
    km_restantes: number
  } | null
  restante: RutaRestanteTMS | null
  ultima_posicion: {
    lat: number
    lng: number
    velocidad_kmh?: number | null
    timestamp?: string | null
  } | null
  motivo: string | null
  desde_cache: boolean
}

export interface CumplimientoViajeTMS {
  viaje_id: number
  codigo?: string
  ruta_id?: number | null
  ruta_trazado_id?: number | null
  tiene_geocerca: boolean
  estado: string
  fraccion_avance?: number
  max_fraccion_avance?: number
  distancia_corredor_m?: number
  ultima_lat?: number | null
  ultima_lng?: number | null
  ultimo_gps_en?: string | null
  conteo_puntos_fuera?: number
  trazado_geojson?: GeoJSONLineString | null
  corredor_geojson?: Record<string, unknown> | null
  ancho_defecto_m?: number | null
  zonas?: (ZonaRutaInputTMS & { id: number; geojson: Record<string, unknown> })[]
  posiciones?: { id: number; lat: number; lng: number; velocidad_kmh?: number | null; precision_m?: number | null; timestamp?: string | null }[]
  eventos?: { id: number; tipo: string; lat?: number | null; lng?: number | null; distancia_corredor_m?: number | null; alerta_id?: number | null; detalle?: Record<string, unknown>; timestamp?: string | null }[]
}

export interface TorreControlCumplimientoTMS {
  resumen: Record<string, number>
  viajes: {
    viaje_id: number
    codigo: string
    origen?: string | null
    destino?: string | null
    ruta_id?: number | null
    ruta_trazado_id?: number | null
    placa?: string | null
    estado: string
    avance_pct: number
    distancia_corredor_m: number
    ultimo_gps_en?: string | null
  }[]
}

export interface MunicipioDivipola {
  codigo: string
  municipio: string
  departamento: string
  etiqueta: string
  lat: number
  lng: number
}

export interface EstadoValhalla {
  configurado: boolean
  disponible: boolean
  postgis_disponible?: boolean
  version?: string
  error?: string
}

export interface PerfilCamionTMS {
  altura_m?: number
  ancho_m?: number
  largo_m?: number
  peso_t?: number
  peso_eje_t?: number
  hazmat?: boolean
  evitar_peajes?: boolean
  evitar_autopistas?: boolean
}

export interface GeoJSONLineString {
  type: 'LineString'
  coordinates: [number, number][]
}

export interface AlternativaTrazadoTMS {
  indice: number
  geojson_linea: GeoJSONLineString
  distancia_m: number
  duracion_s: number
  resumen: string
  tiene_peajes: boolean
}

export interface ZonaRutaInputTMS {
  id?: number
  nombre: string
  tipo: 'ORIGEN' | 'DESTINO' | 'PARADA_AUTORIZADA' | 'ZONA_PROHIBIDA' | 'PEAJE'
  lat?: number
  lng?: number
  radio_m?: number
  permanencia_max_min?: number | null
  geojson?: Record<string, unknown>
}

export interface TrazadoResumenTMS {
  id: number
  ruta_id: number
  version: number
  estado: 'BORRADOR' | 'APROBADA' | 'ARCHIVADA'
  distancia_m: number
  duracion_s: number
  fuente: string
  notas?: string | null
  aprobado_en?: string | null
  created_at?: string | null
  corredor_id?: number | null
  ancho_defecto_m: number
  area_km2: number
  total_tramos: number
  total_zonas: number
}

export interface TrazadoDetalleTMS {
  id: number
  ruta_id: number
  version: number
  estado: 'BORRADOR' | 'APROBADA' | 'ARCHIVADA'
  geojson_linea: GeoJSONLineString
  distancia_m: number
  duracion_s: number
  perfil_vehiculo: PerfilCamionTMS
  waypoints: { lat: number; lng: number; tipo?: string; etiqueta?: string }[]
  fuente: string
  notas?: string | null
  aprobado_por_id?: number | null
  aprobado_en?: string | null
  created_at?: string | null
  corredor: {
    id: number
    ancho_defecto_m: number
    area_km2: number
    version: number
    geojson_corredor: Record<string, unknown> | null
    total_tramos: number
    zonas: (ZonaRutaInputTMS & { id: number; geojson: Record<string, unknown> })[]
  } | null
}

export interface TramoCorredorTMS {
  id: number
  secuencia: number
  km_inicio: number
  km_fin: number
  ancho_m: number
  velocidad_max_kmh?: number | null
  tipo_zona: string
  geojson_linea: GeoJSONLineString
  geojson_poligono: Record<string, unknown>
}

export interface ParadaTMS {
  id: number; viaje_id: number; secuencia: number; tipo: string
  ciudad: string; direccion?: string | null; estado: string
  tiempo_estimado_llegada?: string | null; tiempo_real_llegada?: string | null
  tiempo_real_salida?: string | null
  contacto?: string | null; telefono_contacto?: string | null; observaciones?: string | null
  /** Recogida de llantas para la planta de reencauche: lo que contó el conductor. */
  recogida_cantidad?: number | null; recogida_remision?: string | null
}

export interface EventoTMS {
  id: number; viaje_id: number; parada_id?: number | null
  tipo_evento: string; descripcion?: string | null
  lat?: number | null; lng?: number | null; velocidad_kmh?: number | null
  timestamp?: string | null; created_at?: string | null
}

export interface AlertaTMS {
  id: number; tipo: string; nivel: string; mensaje: string
  viaje_id?: number | null; vehiculo_id?: number | null
  leida: boolean; fecha_alerta?: string | null
}
