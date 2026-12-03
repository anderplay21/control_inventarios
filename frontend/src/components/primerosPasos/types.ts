export type PosicionTooltip = 'auto' | 'top' | 'right' | 'bottom' | 'left'

export type TipoPaso = 'foco' | 'modal' | 'accion' | 'beacon'

export type EsperaAccion = 'click' | 'input' | { evento: string }

export interface PasoTour {
  id: string
  /** Valor del atributo data-tour="...". Sin ancla se muestra centrado (modal). */
  ancla?: string
  /** Navega a esta ruta antes de mostrar el paso. */
  ruta?: string
  /** Clave i18n del título del paso. */
  titulo: string
  /** Clave i18n del cuerpo; admite **negrita**. */
  cuerpo: string
  /** URL opcional de imagen o GIF ilustrativo. */
  imagen?: string
  posicion?: PosicionTooltip
  tipo?: TipoPaso
  /** Para tipo 'accion': qué interacción espera para avanzar automáticamente. */
  esperar?: EsperaAccion
  /** Hook previo antes de buscar el ancla (p. ej. abrir un panel o acordeón). */
  antes?: () => void | Promise<void>
  /** Clave de user.permisos; si el usuario no la tiene (y no es admin), se omite. */
  permiso?: string
}

export interface Tour {
  id: string
  /** ID del workspace (WORKSPACES[i].id) o 'plataforma'. */
  modulo: string
  /** Clave i18n del título del tour. */
  titulo: string
  /** Clave i18n de la descripción. */
  descripcion: string
  duracionMin: number
  nivel: 'basico' | 'avanzado'
  pasos: PasoTour[]
  /** Si sube la versión, el sistema vuelve a ofrecer el tour y muestra beacon. */
  version: number
}

export type EstadoProgresoTour = 'completado' | 'saltado' | 'en_curso'

export interface RegistroTourUsuario {
  estado: EstadoProgresoTour
  paso: number
  version: number
  fecha: string
}

export interface ProgresoPrimerosPasos {
  tours: Record<string, RegistroTourUsuario>
  hitos: Record<string, boolean>
  checklist_oculto: boolean
  bienvenida_vista: boolean
  actualizado_en?: string | null
  empresa_habilitado?: boolean
}

export type EventoMetricaTour =
  | 'tour_iniciado'
  | 'paso_visto'
  | 'tour_completado'
  | 'tour_saltado'
  | 'hito_completado'

export interface EstadoMotorTour {
  activo: boolean
  tour: Tour | null
  pasoIndex: number
  totalPasos: number
  pasoActual: PasoTour | null
  cargandoPaso: boolean
}
