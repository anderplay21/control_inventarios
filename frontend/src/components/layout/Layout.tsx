import React from 'react'
import { Box } from '@mui/material'
import { useLocation } from 'react-router-dom'
import { Header } from './Header'
import { PanelNavegacion, ALTO_ENCABEZADO } from './PanelNavegacion'
import { PortadaModulo } from './PortadaModulo'
import { WORKSPACES } from './WorkspacePanel'
import { useModuleNav } from './Sidebar'
import { VAR } from '@/config/marca'
import { CURVA_CSS, DURACION_MS, useModoRendimiento } from '@/movimiento'

const PanelEntidad360 = React.lazy(() =>
  import('@/components/tms/vista360/PanelEntidad360').then(m => ({ default: m.PanelEntidad360 }))
)

interface LayoutProps {
  children: React.ReactNode
  title?: string
  noPadding?: boolean
}

export function Layout({ children, title, noPadding = false }: LayoutProps) {
  const { pathname } = useLocation()
  const mod = useModuleNav()
  const { esReducido } = useModoRendimiento()

  // Portada de capítulo automática en la ruta raíz de cada módulo (salvo Command Center)
  const wsPortada = !noPadding
    ? WORKSPACES.find(w => w.id !== 'command' && w.path === pathname)
    : undefined

  return (
    <Box
      sx={{
        display: 'flex',
        flexDirection: 'column',
        ...(noPadding ? { height: '100vh' } : { minHeight: '100vh' }),
        bgcolor: VAR.fondo,
      }}
    >
      {/* Barra de marca, migas y acciones del usuario */}
      <Box sx={{ position: 'sticky', top: 0, zIndex: 1100, flexShrink: 0, height: ALTO_ENCABEZADO }}>
        <Header titulo={title} />
      </Box>

      <Box sx={{ display: 'flex', flex: 1, minHeight: 0, alignItems: 'stretch' }}>
        {/* Menú a la izquierda: módulos y árbol del módulo activo */}
        <PanelNavegacion />

        {/* Columna derecha: portada de capítulo (si aplica) + hoja clara de trabajo */}
        <Box sx={{ flex: 1, display: 'flex', flexDirection: 'column', minWidth: 0, minHeight: 0 }}>
          {wsPortada && (
            <PortadaModulo
              id={wsPortada.id}
              short={wsPortada.short}
              labelKey={wsPortada.label}
              tituloPantalla={title}
              totalPantallas={mod.navItems.length}
            />
          )}

          {/* Hoja clara de trabajo (sube 40 px y funde en 300 ms sobre la portada) */}
          <Box
            component="main"
            data-tour="plataforma.contenido"
            sx={{
              flex: 1,
              position: 'relative',
              zIndex: 2,
              bgcolor: noPadding ? 'transparent' : VAR.fondo,
              ...(wsPortada
                ? {
                    mt: -2.5,
                    borderRadius: '20px 20px 0 0',
                    px: { xs: 2, sm: 3 },
                    pt: { xs: 2.5, sm: 3 },
                    pb: { xs: 2, sm: 3 },
                    '@keyframes hojaSube': {
                      from: { opacity: 0, transform: 'translate3d(0, 40px, 0)' },
                      to: { opacity: 1, transform: 'translate3d(0, 0, 0)' },
                    },
                    animation: esReducido
                      ? `fadeIn ${DURACION_MS.rapida}ms ease both`
                      : `hojaSube ${DURACION_MS.media}ms ${CURVA_CSS} both`,
                  }
                : {
                    p: noPadding ? 0 : { xs: 2, sm: 3 },
                    animation: `fadeIn ${DURACION_MS.rapida}ms ease both`,
                  }),
              overflow: noPadding ? 'hidden' : 'visible',
              display: noPadding ? 'flex' : 'block',
              flexDirection: 'column',
              minHeight: 0,
              minWidth: 0,
            }}
          >
            {children}
            {pathname.startsWith('/tms') && (
              <React.Suspense fallback={null}>
                <PanelEntidad360 />
              </React.Suspense>
            )}
          </Box>
        </Box>
      </Box>
    </Box>
  )
}
