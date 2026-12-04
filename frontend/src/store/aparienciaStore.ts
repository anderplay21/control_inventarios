import { useEffect } from 'react'
import { create } from 'zustand'
import { persist } from 'zustand/middleware'

export type ModoApariencia = 'auto' | 'claro' | 'escenario' | 'oscuro'
export type TonoSuperficie = 'claro' | 'oscuro'

interface AparienciaState {
  modo: ModoApariencia
  armazon: TonoSuperficie
  contenido: TonoSuperficie
  setModo: (modo: ModoApariencia) => void
  sincronizarSistema: () => void
}

function sistemaPrefiereOscuro(): boolean {
  if (typeof window === 'undefined') return false
  return Boolean(window.matchMedia?.('(prefers-color-scheme: dark)').matches)
}

export function resolverTonos(modo: ModoApariencia): { armazon: TonoSuperficie; contenido: TonoSuperficie } {
  const efectivo = modo === 'auto' ? (sistemaPrefiereOscuro() ? 'oscuro' : 'claro') : modo
  if (efectivo === 'claro') return { armazon: 'claro', contenido: 'claro' }
  if (efectivo === 'oscuro') return { armazon: 'oscuro', contenido: 'oscuro' }
  return { armazon: 'oscuro', contenido: 'claro' }
}

function aplicarAtributosHtml(armazon: TonoSuperficie, contenido: TonoSuperficie) {
  if (typeof document === 'undefined') return
  const el = document.documentElement
  el.setAttribute('data-armazon', armazon)
  el.setAttribute('data-contenido', contenido)
  const esquema = contenido === 'oscuro' ? 'dark' : 'light'
  el.setAttribute('data-mui-color-scheme', esquema)
  el.style.colorScheme = esquema
}

const iniciales = resolverTonos('escenario')

export const useAparienciaStore = create<AparienciaState>()(
  persist(
    (set, get) => ({
      modo: 'escenario',
      armazon: iniciales.armazon,
      contenido: iniciales.contenido,
      setModo: modo => {
        const { armazon, contenido } = resolverTonos(modo)
        aplicarAtributosHtml(armazon, contenido)
        set({ modo, armazon, contenido })
      },
      sincronizarSistema: () => {
        const modo = get().modo
        const { armazon, contenido } = resolverTonos(modo)
        aplicarAtributosHtml(armazon, contenido)
        if (armazon !== get().armazon || contenido !== get().contenido) {
          set({ armazon, contenido })
        }
      },
    }),
    {
      name: 'tw-apariencia',
      partialize: s => ({ modo: s.modo }),
      onRehydrateStorage: () => state => {
        if (!state) return
        const { armazon, contenido } = resolverTonos(state.modo)
        state.armazon = armazon
        state.contenido = contenido
        aplicarAtributosHtml(armazon, contenido)
      },
    }
  )
)

export function useApariencia() {
  const modo = useAparienciaStore(s => s.modo)
  const armazon = useAparienciaStore(s => s.armazon)
  const contenido = useAparienciaStore(s => s.contenido)
  const setModo = useAparienciaStore(s => s.setModo)
  return {
    modo,
    armazon,
    contenido,
    armazonOscuro: armazon === 'oscuro',
    contenidoOscuro: contenido === 'oscuro',
    setModo,
  }
}

/**
 * Montar una sola vez en `App.tsx`: sincroniza los atributos HTML y escucha
 * cambios en vivo de `prefers-color-scheme` cuando `modo === 'auto'`.
 */
export function useInicializarApariencia() {
  const sincronizar = useAparienciaStore(s => s.sincronizarSistema)

  useEffect(() => {
    sincronizar()
    const mq = window.matchMedia?.('(prefers-color-scheme: dark)')
    if (!mq) return
    const onChange = () => sincronizar()
    mq.addEventListener?.('change', onChange)
    return () => mq.removeEventListener?.('change', onChange)
  }, [sincronizar])
}
