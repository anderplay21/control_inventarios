import { useContext } from 'react'
import { TourContext, type TourContextValue } from './TourProvider'

const NOOP_CONTEXT: TourContextValue = {
  estado: {
    activo: false,
    tour: null,
    pasoIndex: 0,
    totalPasos: 0,
    pasoActual: null,
    cargandoPaso: false,
  },
  iniciar: () => {},
  siguiente: () => {},
  atras: () => {},
  saltar: () => {},
  terminar: () => {},
}

export function useTour(): TourContextValue {
  return useContext(TourContext) ?? NOOP_CONTEXT
}
