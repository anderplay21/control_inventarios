/**
 * El CRM de la empresa operadora, dentro de la consola.
 *
 * No es una copia: son las mismas pantallas del módulo CRM del portal
 * (`src/pages/CRM*.tsx`) contra la misma API. Como la sesión de la consola es de
 * la empresa operadora, lo que se ve y se guarda es el CRM de ella, aparte del
 * de cada cliente. Dos sustituciones de la compilación lo hacen posible (ver
 * `vite.config.admin.ts`): el cliente HTTP toma la sesión de la consola y el
 * marco del portal se reduce a su contenido.
 *
 * Las pantallas navegan con las rutas del portal (`/crm/reuniones/12`…); acá
 * corren dentro de un enrutador en memoria con esas mismas rutas, así que
 * funcionan sin tocar la barra de direcciones de la consola.
 */
import { lazy, Suspense, useEffect, type ComponentType } from 'react'
import { MemoryRouter, Routes, Route, useLocation, useNavigate } from 'react-router-dom'
import {
  Box, Card, List, ListItemButton, ListItemText, ListSubheader, LinearProgress, Typography,
} from '@mui/material'
import { useQuery } from '@tanstack/react-query'
import { useAuthStore } from '@/store/authStore'
import { apiClient } from '@/api/client'
import { PALETA } from '@/config/marca'
import { sesion } from './api'

type Seccion = { ruta: string; nombre: string; pagina: ComponentType }

const GRUPOS: { titulo: string; secciones: Seccion[] }[] = [
  { titulo: 'Seguimiento', secciones: [
    // El comienzo del embudo: la base de posibles clientes que se llaman. Es de
    // la consola (no del portal): convierte en los leads de abajo.
    { ruta: '/crm/prospectos', nombre: 'Prospección', pagina: lazy(() => import('./Prospeccion')) },
    { ruta: '/crm', nombre: 'Tablero', pagina: lazy(() => import('@/pages/CRMDashboard')) },
    { ruta: '/crm/leads', nombre: 'Leads', pagina: lazy(() => import('@/pages/CRMLeads')) },
    { ruta: '/crm/oportunidades', nombre: 'Oportunidades', pagina: lazy(() => import('@/pages/CRMOportunidades')) },
    { ruta: '/crm/clientes', nombre: 'Clientes', pagina: lazy(() => import('@/pages/CRMClientes')) },
    { ruta: '/crm/interacciones', nombre: 'Interacciones', pagina: lazy(() => import('@/pages/CRMInteracciones')) },
    { ruta: '/crm/reuniones', nombre: 'Reuniones', pagina: lazy(() => import('@/pages/CRMReuniones')) },
  ] },
  { titulo: 'Venta', secciones: [
    { ruta: '/crm/cotizaciones', nombre: 'Cotizaciones', pagina: lazy(() => import('@/pages/CRMCotizaciones')) },
    { ruta: '/crm/contratos', nombre: 'Contratos', pagina: lazy(() => import('@/pages/CRMContratos')) },
    { ruta: '/crm/cuentas-clave', nombre: 'Cuentas clave', pagina: lazy(() => import('@/pages/CRMCuentasClave')) },
    { ruta: '/crm/tickets', nombre: 'Tickets', pagina: lazy(() => import('@/pages/CRMTickets')) },
  ] },
  { titulo: 'Mercadeo y análisis', secciones: [
    { ruta: '/crm/campanas', nombre: 'Campañas', pagina: lazy(() => import('@/pages/CRMCampanas')) },
    { ruta: '/crm/encuestas', nombre: 'Encuestas', pagina: lazy(() => import('@/pages/CRMEncuestas')) },
    { ruta: '/crm/rentabilidad', nombre: 'Rentabilidad', pagina: lazy(() => import('@/pages/CRMRentabilidad')) },
    { ruta: '/crm/reportes', nombre: 'Reportes', pagina: lazy(() => import('@/pages/CRMReportes')) },
    { ruta: '/crm/ia', nombre: 'Análisis IA', pagina: lazy(() => import('@/pages/CRMIA')) },
    { ruta: '/crm/config', nombre: 'Configuración', pagina: lazy(() => import('@/pages/CRMConfig')) },
  ] },
]
const SECCIONES = GRUPOS.flatMap(g => g.secciones)
const Reunion = lazy(() => import('@/pages/CRMReunion'))

const CLAVE_RUTA = 'tw_admin_crm_ruta'
const rutaGuardada = () => {
  try {
    const r = localStorage.getItem(CLAVE_RUTA)
    return r && r.startsWith('/crm') ? r : '/crm/prospectos'
  } catch { return '/crm/prospectos' }
}

/** La sección activa es la más larga que coincide (así /crm/reuniones/12 marca Reuniones). */
const activa = (ruta: string) =>
  SECCIONES.filter(s => ruta === s.ruta || ruta.startsWith(s.ruta + '/'))
    .sort((a, b) => b.ruta.length - a.ruta.length)[0]?.ruta

function Navegacion() {
  const { pathname } = useLocation()
  const ir = useNavigate()
  useEffect(() => {
    try { localStorage.setItem(CLAVE_RUTA, pathname) } catch { /* sin persistencia */ }
  }, [pathname])
  const actual = activa(pathname)
  return (
    <Card sx={{
      borderRadius: 3, width: { md: 210 }, flexShrink: 0, alignSelf: 'flex-start',
      position: { md: 'sticky' }, top: { md: 112 },
    }}>
      <List dense disablePadding sx={{ py: 0.5 }}>
        {GRUPOS.map(g => (
          <Box key={g.titulo}>
            <ListSubheader disableSticky sx={{
              lineHeight: '30px', fontSize: 10.5, fontWeight: 800, letterSpacing: '0.06em',
              textTransform: 'uppercase', color: PALETA.acero,
            }}>
              {g.titulo}
            </ListSubheader>
            {g.secciones.map(s => (
              <ListItemButton key={s.ruta} selected={actual === s.ruta} onClick={() => ir(s.ruta)}
                sx={{ mx: 0.75, borderRadius: 1.5, py: 0.4 }}>
                <ListItemText primary={s.nombre} primaryTypographyProps={{
                  fontSize: 13.5, fontWeight: actual === s.ruta ? 700 : 500,
                }} />
              </ListItemButton>
            ))}
          </Box>
        ))}
      </List>
    </Card>
  )
}

function FueraDeLaConsola() {
  return (
    <Box sx={{ textAlign: 'center', py: 8, color: PALETA.acero }}>
      <Typography variant="body2">Esa pantalla no hace parte del CRM de la consola.</Typography>
    </Box>
  )
}

export default function CRM() {
  // Algunas pantallas leen el usuario y los módulos del estado del portal (por
  // ejemplo, para saber si quien mira es administrador). Se llenan con los de
  // la sesión de la consola.
  const yo = useQuery({
    queryKey: ['consola', 'crm', 'yo'],
    queryFn: () => apiClient.get('/auth/me').then(r => r.data),
    staleTime: 5 * 60_000,
  })
  useEffect(() => {
    if (yo.data) useAuthStore.setState({ user: yo.data, modulos: sesion.leer()?.modulos ?? ['*'] })
  }, [yo.data])

  return (
    <MemoryRouter initialEntries={[rutaGuardada()]}>
      <Box sx={{ display: 'flex', gap: 2.5, flexDirection: { xs: 'column', md: 'row' } }}>
        <Navegacion />
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Suspense fallback={<LinearProgress sx={{ borderRadius: 1 }} />}>
            <Routes>
              {SECCIONES.map(s => <Route key={s.ruta} path={s.ruta} element={<s.pagina />} />)}
              <Route path="/crm/reuniones/:id" element={<Reunion />} />
              <Route path="*" element={<FueraDeLaConsola />} />
            </Routes>
          </Suspense>
        </Box>
      </Box>
    </MemoryRouter>
  )
}
