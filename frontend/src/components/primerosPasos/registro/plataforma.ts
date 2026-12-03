import { useNavStore } from '@/store/navStore'
import type { Tour } from '../types'

const abrirPanelNav = () => {
  const nav = useNavStore.getState()
  if (window.innerWidth < 900) {
    nav.setMovil(true)
  } else if (nav.plegado) {
    nav.setPlegado(false)
  }
}

const cerrarCajonMovil = () => {
  const nav = useNavStore.getState()
  if (nav.movil) nav.setMovil(false)
}

export const TOUR_PLATAFORMA: Tour = {
  id: 'plataforma.basico',
  modulo: 'plataforma',
  titulo: 'tours.plataforma.basico.titulo',
  descripcion: 'tours.plataforma.basico.descripcion',
  duracionMin: 2,
  nivel: 'basico',
  version: 1,
  pasos: [
    {
      id: 'bienvenida',
      tipo: 'modal',
      titulo: 'tours.plataforma.basico.pasos.bienvenida.titulo',
      cuerpo: 'tours.plataforma.basico.pasos.bienvenida.cuerpo',
    },
    {
      id: 'modulos',
      ancla: 'plataforma.modulos',
      posicion: 'right',
      titulo: 'tours.plataforma.basico.pasos.modulos.titulo',
      cuerpo: 'tours.plataforma.basico.pasos.modulos.cuerpo',
      antes: abrirPanelNav,
    },
    {
      id: 'buscador',
      ancla: 'plataforma.buscador',
      posicion: 'right',
      titulo: 'tours.plataforma.basico.pasos.buscador.titulo',
      cuerpo: 'tours.plataforma.basico.pasos.buscador.cuerpo',
      antes: abrirPanelNav,
    },
    {
      id: 'cabecera',
      ancla: 'plataforma.cabecera-usuario',
      posicion: 'bottom',
      titulo: 'tours.plataforma.basico.pasos.cabecera.titulo',
      cuerpo: 'tours.plataforma.basico.pasos.cabecera.cuerpo',
      antes: cerrarCajonMovil,
    },
    {
      id: 'tittanbot',
      ancla: 'plataforma.tittanbot',
      posicion: 'left',
      permiso: 'asistente',
      titulo: 'tours.plataforma.basico.pasos.tittanbot.titulo',
      cuerpo: 'tours.plataforma.basico.pasos.tittanbot.cuerpo',
      antes: cerrarCajonMovil,
    },
    {
      id: 'ayuda',
      ancla: 'plataforma.ayuda',
      posicion: 'bottom',
      titulo: 'tours.plataforma.basico.pasos.ayuda.titulo',
      cuerpo: 'tours.plataforma.basico.pasos.ayuda.cuerpo',
      antes: cerrarCajonMovil,
    },
    {
      id: 'checklist',
      ancla: 'plataforma.checklist',
      posicion: 'left',
      titulo: 'tours.plataforma.basico.pasos.checklist.titulo',
      cuerpo: 'tours.plataforma.basico.pasos.checklist.cuerpo',
      antes: cerrarCajonMovil,
    },
    {
      id: 'cierre',
      tipo: 'modal',
      titulo: 'tours.plataforma.basico.pasos.cierre.titulo',
      cuerpo: 'tours.plataforma.basico.pasos.cierre.cuerpo',
    },
  ],
}
