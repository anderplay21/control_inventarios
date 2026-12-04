import React from 'react'
import { Link, Tooltip, alpha } from '@mui/material'
import {
  LocalShipping,
  DirectionsCar,
  Person,
  Route,
  Business,
  NotificationsActive,
} from '@mui/icons-material'
import { useNavigate } from 'react-router-dom'
import type { Entidad360TMS } from '@/api/tms'
import { COLOR_MODULO } from '@/config/marca'
import { usePanel360 } from './usePanel360'

export type TipoEnlaceEntidad = Entidad360TMS | 'alerta'

const ICONO: Record<TipoEnlaceEntidad, React.ReactElement> = {
  viaje: <LocalShipping sx={{ fontSize: 14 }} />,
  vehiculo: <DirectionsCar sx={{ fontSize: 14 }} />,
  conductor: <Person sx={{ fontSize: 14 }} />,
  ruta: <Route sx={{ fontSize: 14 }} />,
  cliente: <Business sx={{ fontSize: 14 }} />,
  alerta: <NotificationsActive sx={{ fontSize: 14 }} />,
}

const ETIQUETA_TIPO: Record<TipoEnlaceEntidad, string> = {
  viaje: 'Abrir vista 360 del viaje',
  vehiculo: 'Abrir vista 360 del vehículo',
  conductor: 'Abrir vista 360 del conductor',
  ruta: 'Abrir vista 360 de la ruta',
  cliente: 'Abrir vista 360 del cliente',
  alerta: 'Abrir alerta en el Centro de Alertas',
}

export interface EnlaceEntidadProps {
  tipo: TipoEnlaceEntidad
  id?: number | null
  etiqueta: string
  mostrarIcono?: boolean
  negrita?: boolean
  stopPropagation?: boolean
}

/**
 * Enlace interactivo universal para entidades del TMS.
 * Un clic abre la vista 360 en el panel lateral (sincronizado con la URL) o la alerta.
 */
export const EnlaceEntidad: React.FC<EnlaceEntidadProps> = ({
  tipo,
  id,
  etiqueta,
  mostrarIcono = false,
  negrita = true,
  stopPropagation = true,
}) => {
  const { abrir } = usePanel360()
  const navigate = useNavigate()

  if (!id || id <= 0) {
    return <span>{etiqueta}</span>
  }

  const handleClick = (e: React.MouseEvent) => {
    e.preventDefault()
    if (stopPropagation) e.stopPropagation()
    if (tipo === 'alerta') {
      navigate(`/tms/alertas?alerta=${id}`)
    } else {
      abrir(tipo, id)
    }
  }

  return (
    <Tooltip title={ETIQUETA_TIPO[tipo]} arrow enterDelay={400}>
      <Link
        component="button"
        type="button"
        underline="hover"
        onClick={handleClick}
        sx={{
          display: 'inline-flex',
          alignItems: 'center',
          gap: 0.5,
          fontWeight: negrita ? 700 : 500,
          fontSize: 'inherit',
          color: COLOR_MODULO,
          verticalAlign: 'baseline',
          textAlign: 'left',
          borderRadius: 0.75,
          px: 0.35,
          mx: -0.35,
          cursor: 'pointer',
          '&:hover': {
            bgcolor: alpha(COLOR_MODULO, 0.1),
          },
        }}
      >
        {mostrarIcono && ICONO[tipo]}
        <span>{etiqueta}</span>
      </Link>
    </Tooltip>
  )
}
