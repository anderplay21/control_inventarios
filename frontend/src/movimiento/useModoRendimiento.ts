import { useEffect } from 'react'
import { create } from 'zustand'
import { persist } from 'zustand/middleware'

export type PreferenciaEfectos = 'auto' | 'alto' | 'reducido'
export type ModoRendimiento = 'alto' | 'reducido'

interface ModoRendimientoState {
  preferencia: PreferenciaEfectos
  detectado: ModoRendimiento
  modo: ModoRendimiento
  medido: boolean
  setPreferencia: (pref: PreferenciaEfectos) => void
  setDetectado: (det: ModoRendimiento) => void
  marcarMedido: () => void
}

function evaluarHardwareYPreferencias(): ModoRendimiento {
  if (typeof window === 'undefined') return 'alto'

  if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
    return 'reducido'
  }
  const nav = navigator as Navigator & {
    deviceMemory?: number
    connection?: { saveData?: boolean }
  }
  if (typeof nav.hardwareConcurrency === 'number' && nav.hardwareConcurrency <= 4) {
    return 'reducido'
  }
  if (typeof nav.deviceMemory === 'number' && nav.deviceMemory <= 4) {
    return 'reducido'
  }
  if (nav.connection?.saveData) {
    return 'reducido'
  }
  return 'alto'
}

function resolverModo(preferencia: PreferenciaEfectos, detectado: ModoRendimiento): ModoRendimiento {
  if (preferencia === 'alto') return 'alto'
  if (preferencia === 'reducido') return 'reducido'
  return detectado
}

function aplicarAtributoHtml(modo: ModoRendimiento) {
  if (typeof document !== 'undefined') {
    document.documentElement.setAttribute('data-rendimiento', modo)
  }
}

const detectadoInicial = evaluarHardwareYPreferencias()

export const useModoRendimientoStore = create<ModoRendimientoState>()(
  persist(
    (set, get) => ({
      preferencia: 'auto',
      detectado: detectadoInicial,
      modo: detectadoInicial,
      medido: false,
      setPreferencia: preferencia => {
        const modo = resolverModo(preferencia, get().detectado)
        aplicarAtributoHtml(modo)
        set({ preferencia, modo })
      },
      setDetectado: detectado => {
        const modo = resolverModo(get().preferencia, detectado)
        aplicarAtributoHtml(modo)
        set({ detectado, modo })
      },
      marcarMedido: () => set({ medido: true }),
    }),
    {
      name: 'tw-efectos-visuales',
      partialize: s => ({ preferencia: s.preferencia }),
      onRehydrateStorage: () => state => {
        if (!state) return
        const det = evaluarHardwareYPreferencias()
        const modo = resolverModo(state.preferencia, det)
        state.detectado = det
        state.modo = modo
        aplicarAtributoHtml(modo)
      },
    }
  )
)

/**
 * Hook público para consultar el modo de rendimiento activo (`alto` | `reducido`)
 * y cambiar la preferencia manual del usuario (`auto` | `alto` | `reducido`).
 */
export function useModoRendimiento() {
  const modo = useModoRendimientoStore(s => s.modo)
  const preferencia = useModoRendimientoStore(s => s.preferencia)
  const setPreferencia = useModoRendimientoStore(s => s.setPreferencia)
  return {
    modo,
    esReducido: modo === 'reducido',
    esAlto: modo === 'alto',
    preferencia,
    setPreferencia,
  }
}

/**
 * Inicializador global (montar una sola vez en App.tsx):
 * - Aplica `<html data-rendimiento="alto|reducido">`
 * - Escucha cambios en `prefers-reduced-motion`
 * - Durante los primeros 5 s de la sesión mide cuadros con `requestAnimationFrame`:
 *   si más del 20 % superan 25 ms, cambia `detectado` a `'reducido'` para toda la sesión.
 */
export function useInicializarModoRendimiento() {
  const { modo, detectado, medido, setDetectado, marcarMedido } = useModoRendimientoStore()

  useEffect(() => {
    aplicarAtributoHtml(modo)
  }, [modo])

  useEffect(() => {
    const mq = window.matchMedia?.('(prefers-reduced-motion: reduce)')
    if (!mq) return
    const onChange = () => {
      if (mq.matches) setDetectado('reducido')
      else setDetectado(evaluarHardwareYPreferencias())
    }
    mq.addEventListener?.('change', onChange)
    return () => mq.removeEventListener?.('change', onChange)
  }, [setDetectado])

  useEffect(() => {
    if (medido || detectado === 'reducido') {
      if (!medido) marcarMedido()
      return
    }

    let rafId = 0
    let inicio = 0
    let ultimo = 0
    let totalCuadros = 0
    let cuadrosLentos = 0
    const VENTANA_MS = 5000

    const medir = (ts: number) => {
      if (!inicio) {
        inicio = ts
        ultimo = ts
      } else {
        const delta = ts - ultimo
        ultimo = ts
        // Ignorar saltos si la pestaña estuvo oculta
        if (!document.hidden && delta < 250) {
          totalCuadros += 1
          if (delta > 25) cuadrosLentos += 1
        }
      }

      if (ts - inicio < VENTANA_MS) {
        rafId = requestAnimationFrame(medir)
      } else {
        marcarMedido()
        if (totalCuadros >= 20 && cuadrosLentos / totalCuadros > 0.2) {
          setDetectado('reducido')
        }
      }
    }

    rafId = requestAnimationFrame(medir)
    return () => cancelAnimationFrame(rafId)
  }, [detectado, marcarMedido, medido, setDetectado])
}
