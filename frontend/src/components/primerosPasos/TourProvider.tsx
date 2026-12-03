import React, { Component, createContext, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { useAuthStore } from '@/store/authStore'
import { TourOverlay } from './TourOverlay'
import { TourTooltip } from './TourTooltip'
import { infoModuloTour, obtenerTour } from './registro'
import type { EstadoMotorTour, EventoMetricaTour, PasoTour, Tour } from './types'

export interface TourContextValue {
  estado: EstadoMotorTour
  iniciar: (tourId: string) => void
  siguiente: () => void
  atras: () => void
  saltar: () => void
  terminar: () => void
}

export const TourContext = createContext<TourContextValue | null>(null)

// Bus global ligero para invocar tours desde fuera del árbol o desde TittanBot
type MetricaListener = (evento: EventoMetricaTour, payload: { tourId: string; paso?: number; version?: number }) => void
let globalIniciar: ((tourId: string) => void) | null = null
const metricaListeners = new Set<MetricaListener>()

export function iniciarTourGlobal(tourId: string) {
  globalIniciar?.(tourId)
}

export function suscribirMetricasTour(fn: MetricaListener): () => void {
  metricaListeners.add(fn)
  return () => {
    metricaListeners.delete(fn)
  }
}

function emitirMetrica(evento: EventoMetricaTour, payload: { tourId: string; paso?: number; version?: number }) {
  metricaListeners.forEach(fn => {
    try {
      fn(evento, payload)
    } catch {
      // No interrumpir el motor por un fallo en métricas
    }
  })
}

class TourErrorBoundary extends Component<{ children: React.ReactNode }, { error: boolean }> {
  state = { error: false }

  static getDerivedStateFromError() {
    return { error: true }
  }

  componentDidCatch(err: unknown) {
    if (import.meta.env.DEV) {
      console.warn('[PrimerosPasos] Error capturado en el motor de tours:', err)
    }
  }

  render() {
    if (this.state.error) return null
    return this.props.children
  }
}

const TIMEOUT_ANCLA_MS = 5000

function esperarAncla(ancla: string, signal: AbortSignal): Promise<HTMLElement | null> {
  const selector = `[data-tour="${ancla}"]`
  const encontrado = document.querySelector<HTMLElement>(selector)
  if (encontrado) return Promise.resolve(encontrado)

  return new Promise(resolve => {
    if (signal.aborted) {
      resolve(null)
      return
    }

    let terminado = false
    const limpiar = () => {
      if (terminado) return
      terminado = true
      observer.disconnect()
      clearTimeout(timer)
      clearInterval(intervalo)
      signal.removeEventListener('abort', onAbort)
    }

    const verificar = () => {
      const el = document.querySelector<HTMLElement>(selector)
      if (el) {
        limpiar()
        resolve(el)
      }
    }

    const onAbort = () => {
      limpiar()
      resolve(null)
    }

    const observer = new MutationObserver(verificar)
    observer.observe(document.body, { childList: true, subtree: true, attributes: true })

    const intervalo = window.setInterval(verificar, 150)
    const timer = window.setTimeout(() => {
      limpiar()
      resolve(null)
    }, TIMEOUT_ANCLA_MS)

    signal.addEventListener('abort', onAbort, { once: true })
  })
}

function TourEngine({ children }: { children: React.ReactNode }) {
  const navigate = useNavigate()
  const location = useLocation()
  const { t } = useTranslation()
  const { user } = useAuthStore()

  const [tour, setTour] = useState<Tour | null>(null)
  const [pasosFiltrados, setPasosFiltrados] = useState<PasoTour[]>([])
  const [pasoIndex, setPasoIndex] = useState(0)
  const [elementoActual, setElementoActual] = useState<HTMLElement | null>(null)
  const [cargandoPaso, setCargandoPaso] = useState(false)

  const abortRef = useRef<AbortController | null>(null)
  const pathnameRef = useRef(location.pathname)
  pathnameRef.current = location.pathname

  const pasoActual = tour ? pasosFiltrados[pasoIndex] ?? null : null
  const activo = Boolean(tour && pasoActual)

  const cerrar = useCallback(() => {
    abortRef.current?.abort()
    abortRef.current = null
    setTour(null)
    setPasosFiltrados([])
    setPasoIndex(0)
    setElementoActual(null)
    setCargandoPaso(false)
  }, [])

  const iniciar = useCallback(
    (tourId: string) => {
      const encontrado = obtenerTour(tourId)
      if (!encontrado) {
        if (import.meta.env.DEV) {
          console.warn('[PrimerosPasos] Tour no encontrado:', tourId)
        }
        return
      }

      const esAdmin = user?.rol === 'ADMINISTRADOR'
      const visibles = encontrado.pasos.filter(p => {
        if (!p.permiso || esAdmin) return true
        return Boolean(user?.permisos?.[p.permiso])
      })

      if (visibles.length === 0) return

      abortRef.current?.abort()
      setTour(encontrado)
      setPasosFiltrados(visibles)
      setPasoIndex(0)
      setElementoActual(null)
      emitirMetrica('tour_iniciado', { tourId: encontrado.id, paso: 0, version: encontrado.version })
    },
    [user]
  )

  useEffect(() => {
    globalIniciar = iniciar
    return () => {
      if (globalIniciar === iniciar) globalIniciar = null
    }
  }, [iniciar])

  const terminar = useCallback(() => {
    if (tour) {
      emitirMetrica('tour_completado', {
        tourId: tour.id,
        paso: pasosFiltrados.length - 1,
        version: tour.version,
      })
    }
    cerrar()
  }, [cerrar, pasosFiltrados.length, tour])

  const saltar = useCallback(() => {
    if (tour) {
      emitirMetrica('tour_saltado', {
        tourId: tour.id,
        paso: pasoIndex,
        version: tour.version,
      })
    }
    cerrar()
  }, [cerrar, pasoIndex, tour])

  const siguiente = useCallback(() => {
    if (!tour) return
    if (pasoIndex + 1 >= pasosFiltrados.length) {
      terminar()
    } else {
      setPasoIndex(i => i + 1)
    }
  }, [pasoIndex, pasosFiltrados.length, terminar, tour])

  const atras = useCallback(() => {
    setPasoIndex(i => Math.max(0, i - 1))
  }, [])

  // Resolver ruta, `antes()` y ancla cada vez que cambia el paso activo
  useEffect(() => {
    if (!tour || !pasoActual) return

    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller
    const { signal } = controller

    let cancelado = false

    const prepararPaso = async () => {
      setCargandoPaso(true)
      setElementoActual(null)

      try {
        if (pasoActual.ruta && pathnameRef.current !== pasoActual.ruta) {
          navigate(pasoActual.ruta)
          // Dar un frame para que el router monte la vista
          await new Promise(r => setTimeout(r, 60))
        }
        if (signal.aborted || cancelado) return

        if (pasoActual.antes) {
          await pasoActual.antes()
          await new Promise(r => setTimeout(r, 60))
        }
        if (signal.aborted || cancelado) return

        if (pasoActual.tipo === 'modal' || !pasoActual.ancla) {
          setElementoActual(null)
          setCargandoPaso(false)
          emitirMetrica('paso_visto', { tourId: tour.id, paso: pasoIndex, version: tour.version })
          return
        }

        const el = await esperarAncla(pasoActual.ancla, signal)
        if (signal.aborted || cancelado) return

        if (!el) {
          if (import.meta.env.DEV) {
            console.warn(
              `[PrimerosPasos] Ancla "${pasoActual.ancla}" no apareció en ${TIMEOUT_ANCLA_MS}ms; saltando paso "${pasoActual.id}".`
            )
          }
          setCargandoPaso(false)
          siguiente()
          return
        }

        const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
        el.scrollIntoView({ block: 'center', behavior: reduceMotion ? 'auto' : 'smooth' })
        setElementoActual(el)
        setCargandoPaso(false)
        emitirMetrica('paso_visto', { tourId: tour.id, paso: pasoIndex, version: tour.version })
      } catch (err) {
        if (import.meta.env.DEV) {
          console.warn('[PrimerosPasos] Error preparando paso:', err)
        }
        if (!signal.aborted && !cancelado) {
          setCargandoPaso(false)
          siguiente()
        }
      }
    }

    prepararPaso()

    return () => {
      cancelado = true
      controller.abort()
    }
  }, [navigate, pasoActual, pasoIndex, siguiente, tour])

  // Manejo de pasos tipo 'accion'
  useEffect(() => {
    if (!activo || !pasoActual || pasoActual.tipo !== 'accion') return
    const esperar = pasoActual.esperar ?? 'click'

    if (typeof esperar === 'object' && 'evento' in esperar) {
      const handler = () => siguiente()
      window.addEventListener(esperar.evento, handler, { once: true })
      return () => window.removeEventListener(esperar.evento, handler)
    }

    if (!elementoActual) return

    if (esperar === 'click') {
      const handler = () => {
        window.setTimeout(() => siguiente(), 120)
      }
      elementoActual.addEventListener('click', handler, { once: true })
      return () => elementoActual.removeEventListener('click', handler)
    }

    if (esperar === 'input') {
      const target =
        elementoActual.tagName === 'INPUT' || elementoActual.tagName === 'TEXTAREA'
          ? elementoActual
          : elementoActual.querySelector('input, textarea') ?? elementoActual
      const handler = () => {
        window.setTimeout(() => siguiente(), 250)
      }
      target.addEventListener('input', handler, { once: true })
      return () => target.removeEventListener('input', handler)
    }
  }, [activo, elementoActual, pasoActual, siguiente])

  const estado = useMemo<EstadoMotorTour>(
    () => ({
      activo,
      tour,
      pasoIndex,
      totalPasos: pasosFiltrados.length,
      pasoActual,
      cargandoPaso,
    }),
    [activo, cargandoPaso, pasoActual, pasoIndex, pasosFiltrados.length, tour]
  )

  const value = useMemo<TourContextValue>(
    () => ({ estado, iniciar, siguiente, atras, saltar, terminar }),
    [atras, estado, iniciar, saltar, siguiente, terminar]
  )

  const infoMod = tour ? infoModuloTour(tour.modulo) : null
  const esModal = !pasoActual || pasoActual.tipo === 'modal' || !pasoActual.ancla
  const esAccion = pasoActual?.tipo === 'accion'

  return (
    <TourContext.Provider value={value}>
      {children}
      {activo && pasoActual && !cargandoPaso && (
        <TourErrorBoundary>
          <TourOverlay
            visible={activo}
            elemento={elementoActual}
            esModal={esModal}
            esAccion={esAccion}
            onConfirmarSalida={saltar}
          />
          <TourTooltip
            paso={pasoActual}
            pasoIndex={pasoIndex}
            totalPasos={pasosFiltrados.length}
            elemento={elementoActual}
            nombreModulo={infoMod ? t(infoMod.nombreKey, tour?.modulo ?? '') : ''}
            colorModulo={infoMod?.color ?? ''}
            onSiguiente={siguiente}
            onAtras={atras}
            onSaltar={saltar}
            onTerminar={terminar}
          />
        </TourErrorBoundary>
      )}
    </TourContext.Provider>
  )
}

export function TourProvider({ children }: { children: React.ReactNode }) {
  return (
    <TourErrorBoundary>
      <TourEngine>{children}</TourEngine>
    </TourErrorBoundary>
  )
}
