import React, { useState, useEffect } from 'react'
import {
  Box, TextField, Button, Typography,
  InputAdornment, IconButton, Alert, CircularProgress, alpha,
} from '@mui/material'
import {
  Visibility, VisibilityOff, LockOutlined, PersonOutline,
  Inventory2, LocalShipping, QrCode2, CheckCircle,
  TableChart,
  Route, AssignmentInd, QueuePlayNext, Schedule,
  DirectionsCar, Build, LocalGasStation, Description,
  Engineering, Shield, Bolt, Inventory2 as ActivoIcon2,
  Warehouse, MoveToInbox, SwapHoriz, Send as WMSDespachoIcon,
  PeopleAlt, Groups as GroupsIcon, Payments as PaymentsIcon, HealthAndSafety as HASIcon,
  AirportShuttle, GpsFixed, Speed as SpeedIcon, AccountBalance as TMSLiqIcon,
  FolderSpecial, Draw as DrawIcon, ManageSearch, Policy as PolicyIcon,
  VerifiedUser as QMSQualityIcon, BugReport as QMSNCIcon, FactCheck as QMSAuditIcon, Analytics as QMSAnalyticsIcon,
  GppGood as GRCShieldIcon, Warning as GRCRiskIcon, Gavel as GRCComplianceIcon, Security as GRCCyberIcon,
  School as LMSUniversityIcon, Psychology as LMSSkillsIcon, WorkspacePremium as LMSCertIcon, AutoAwesome as LMSAIIcon,
  Handshake as CRMHandshakeIcon, Whatshot as CRMLeadIcon, SupportAgent as CRMSupportIcon, QueryStats as CRMStatsIcon,
  Engineering as EAMEngineeringIcon, TireRepair as EAMTireIcon, Science as EAMScienceIcon, PrecisionManufacturing as EAMAIIcon,
  Factory as MESFactoryIcon, Speed as MESSpeedIcon, Recycling as MESRecyclingIcon, AutoAwesome as MESAIIcon2,
  ScatterPlot as APSScatterIcon, Leaderboard as APSLeaderIcon, SyncAlt as APSSyncIcon, Insights as APSInsightsIcon,
} from '@mui/icons-material'
import { useNavigate } from 'react-router-dom'
import { useAuthStore } from '@/store/authStore'
import { tomarMotivoSalida } from '@/utils/inactividad'
import { rutaInicial } from '@/components/layout/WorkspacePanel'
import { MARCA, PALETA, COLOR_MODULO_SOBRE_OSCURO, VAR } from '@/config/marca'
import { Logotipo } from '@/components/Logotipo'
import { clienteGuardado, olvidarCliente } from '@/api/cliente'
import toast from 'react-hot-toast'
import { motion, AnimatePresence } from 'framer-motion'

// ─────────────────────────────────────────────────────────────────────────────
// MÓDULOS DEL CARRUSEL
// Para agregar un nuevo módulo simplemente añade un objeto a este array.
// Campos:
//   id          → clave única (string)
//   badge       → texto del ícono cuadrado (2–3 letras)
//   appName     → línea 1 del nombre de la app
//   appAccent   → línea 2 del nombre de la app (en color)
//   headline    → título grande, línea 1
//   headlineAccent → título grande, línea 2 (en color)
//   description → subtítulo debajo del headline
//   color       → color primario del módulo (hex)
//   colorDark   → color primario oscuro (para gradientes)
//   features    → array de { icon: ReactNode, text: string }
// ─────────────────────────────────────────────────────────────────────────────
const MODULES = [
  {
    id: 'ce',
    badge: 'CE',
    appName: 'Control de',
    appAccent: 'Estibas',
    headline: 'Trazabilidad total',
    headlineAccent: 'de cada estiba',
    description: 'Plataforma empresarial para la compañía.\nControl, visibilidad y eficiencia operacional.',
    color: COLOR_MODULO_SOBRE_OSCURO,
    colorDark: PALETA.grafito,
    features: [
      { icon: <Inventory2 sx={{ fontSize: 17 }} />, text: 'Gestión de estibas en tiempo real' },
      { icon: <LocalShipping sx={{ fontSize: 17 }} />, text: 'Trazabilidad completa de movimientos' },
      { icon: <QrCode2 sx={{ fontSize: 17 }} />, text: 'Escaneo QR y RFID integrado' },
      { icon: <CheckCircle sx={{ fontSize: 17 }} />, text: 'Alertas automáticas y reportes de costos' },
    ],
  },
  {
     id: 'Command Center',
     badge: 'CC',
     appName: 'Command Center',
     appAccent: 'Visualización de datos',
     headline: 'Analiza tus datos y',
     headlineAccent: 'Toma decisiones en segundos',
     description: 'Modúlo dedicado a la visualización y analítica de datos.',
     color: COLOR_MODULO_SOBRE_OSCURO,
     colorDark: PALETA.grafito,
     features: [
       { icon: <TableChart sx={{ fontSize: 17 }} />, text: 'Dashboard Operaciones, Almacenamiento y Logística' },
       { icon: <TableChart sx={{ fontSize: 17 }} />, text: 'Dashboard Mantenimiento' },
       { icon: <TableChart sx={{ fontSize: 17 }} />, text: 'Dashboard Gestión Humana' },
     ],
   },
  {
    id: 'fletes',
    badge: 'FT',
    appName: 'Módulo de',
    appAccent: 'Fletes',
    headline: 'Despacho y asignación',
    headlineAccent: 'de conductores',
    description: 'Gestión integral de fletes para la compañía.\nRegistra viajes, asigna conductores y administra turnos.',
    color: COLOR_MODULO_SOBRE_OSCURO,
    colorDark: PALETA.grafito,
    features: [
      { icon: <Route sx={{ fontSize: 17 }} />, text: 'Registro de fletes con origen, destino y tipo de vehículo' },
      { icon: <AssignmentInd sx={{ fontSize: 17 }} />, text: 'Asignación directa de conductor y vehículo al viaje' },
      { icon: <QueuePlayNext sx={{ fontSize: 17 }} />, text: 'Sistema de enturnamiento de conductores disponibles' },
      { icon: <Schedule sx={{ fontSize: 17 }} />, text: 'Agenda de citas de cargue y entrega por ciudad' },
    ],
  },
  {
    id: 'flota',
    badge: 'GA',
    appName: 'Gestión de',
    appAccent: 'Activos',
    headline: 'Control total',
    headlineAccent: 'de tu flota vehicular',
    description: 'Módulo integral de gestión de flotas para la compañía.\nVehículos, mantenimiento, combustible y documentos.',
    color: COLOR_MODULO_SOBRE_OSCURO,
    colorDark: PALETA.grafito,
    features: [
      { icon: <DirectionsCar sx={{ fontSize: 17 }} />, text: 'Catálogo de vehículos con semáforo documental' },
      { icon: <Build sx={{ fontSize: 17 }} />, text: 'Órdenes de trabajo: preventivo y correctivo' },
      { icon: <LocalGasStation sx={{ fontSize: 17 }} />, text: 'Registro y análisis de consumo de combustible' },
      { icon: <Description sx={{ fontSize: 17 }} />, text: 'Alertas automáticas de vencimiento de documentos' },
    ],
  },
  {
    id: 'locativa',
    badge: 'ML',
    appName: 'Mantenimiento',
    appAccent: 'Locativo',
    headline: 'Activos bajo control,',
    headlineAccent: 'instalaciones en orden',
    description: 'ISO 55000 · ISO 41001 · IAS 16 · ISO 31000.\nGestión integral de activos físicos e instalaciones.',
    color: COLOR_MODULO_SOBRE_OSCURO,
    colorDark: PALETA.grafito,
    features: [
      { icon: <ActivoIcon2 sx={{ fontSize: 17 }} />, text: 'Inventario de activos con valoración IAS 16' },
      { icon: <Engineering sx={{ fontSize: 17 }} />, text: 'Órdenes de trabajo preventivas y correctivas' },
      { icon: <Shield sx={{ fontSize: 17 }} />, text: 'Registro de riesgos ISO 31000 con matriz 5×5' },
      { icon: <Bolt sx={{ fontSize: 17 }} />, text: 'Monitoreo de energía y detección de anomalías ISO 50001' },
    ],
  },
  {
    id: 'gh',
    badge: 'GH',
    appName: 'Gestión',
    appAccent: 'Humana HCM',
    headline: 'Personas en el centro,',
    headlineAccent: 'operación sin límites',
    description: 'ISO 45001 · SGSST · Nómina · Talento.\nCiclo completo del colaborador, desde el ingreso hasta la desvinculación.',
    color: COLOR_MODULO_SOBRE_OSCURO,
    colorDark: PALETA.grafito,
    features: [
      { icon: <PeopleAlt sx={{ fontSize: 17 }} />, text: 'Colaboradores y conductores con perfil 360°' },
      { icon: <PaymentsIcon sx={{ fontSize: 17 }} />, text: 'Nómina automática: horas extras, recargos y cesantías' },
      { icon: <GroupsIcon sx={{ fontSize: 17 }} />, text: 'Reclutamiento, evaluación de desempeño y capacitación' },
      { icon: <HASIcon sx={{ fontSize: 17 }} />, text: 'SST ISO 45001: incidentes, riesgos e inspecciones' },
    ],
  },
  {
    id: 'wms',
    badge: 'WMS',
    appName: 'Warehouse',
    appAccent: 'Management System',
    headline: 'Bodega inteligente,',
    headlineAccent: 'despacho perfecto',
    description: 'OTIF · Fill Rate · Inventory Accuracy.\nGestión end-to-end de la cadena logística interna.',
    color: COLOR_MODULO_SOBRE_OSCURO,
    colorDark: PALETA.grafito,
    features: [
      { icon: <MoveToInbox sx={{ fontSize: 17 }} />, text: 'Recepción con ASN y control de calidad por lote' },
      { icon: <Warehouse sx={{ fontSize: 17 }} />, text: 'Inventario por ubicación FIFO/FEFO con conteos cíclicos' },
      { icon: <SwapHoriz sx={{ fontSize: 17 }} />, text: 'Picking Batch/Zone/Wave con confirmación QR' },
      { icon: <WMSDespachoIcon sx={{ fontSize: 17 }} />, text: 'Despacho OTIF y trazabilidad total por producto/lote' },
    ],
  },
  {
    id: 'dms',
    badge: 'DMS',
    appName: 'Document',
    appAccent: 'Management System',
    headline: 'Gobierno documental',
    headlineAccent: 'de clase mundial',
    description: 'ISO 15489 · ISO 27001 · ISO 30301.\nRepositorio corporativo único con trazabilidad, firma y cumplimiento normativo.',
    color: COLOR_MODULO_SOBRE_OSCURO,
    colorDark: PALETA.grafito,
    features: [
      { icon: <FolderSpecial sx={{ fontSize: 17 }} />, text: 'Repositorio centralizado con versionamiento y control documental' },
      { icon: <DrawIcon sx={{ fontSize: 17 }} />, text: 'Firma electrónica y digital con validez legal y auditoría inmutable' },
      { icon: <ManageSearch sx={{ fontSize: 17 }} />, text: 'Búsqueda avanzada con OCR e Inteligencia Artificial integrada' },
      { icon: <PolicyIcon sx={{ fontSize: 17 }} />, text: 'Expedientes electrónicos integrados con HCM, TMS, WMS y FMS' },
    ],
  },
  {
    id: 'grc',
    badge: 'GRC',
    appName: 'Governance',
    appAccent: 'Risk & Compliance',
    headline: 'Riesgos bajo control,',
    headlineAccent: 'cumplimiento garantizado',
    description: 'ISO 31000 · ISO 37301 · ISO 27001 · ISO 22301 · COSO ERM · COBIT.\nPlataforma GRC empresarial para gobiernos corporativos de clase mundial.',
    color: COLOR_MODULO_SOBRE_OSCURO,
    colorDark: PALETA.grafito,
    features: [
      { icon: <GRCShieldIcon sx={{ fontSize: 17 }} />, text: 'Gobierno corporativo: comités, RACI y estructura de control' },
      { icon: <GRCRiskIcon sx={{ fontSize: 17 }} />, text: 'Gestión de riesgos con mapa de calor 5×5 e inherente vs residual' },
      { icon: <GRCComplianceIcon sx={{ fontSize: 17 }} />, text: 'Matriz de cumplimiento normativo multipaís y multisector' },
      { icon: <GRCCyberIcon sx={{ fontSize: 17 }} />, text: 'Continuidad del negocio, incidentes y auditorías corporativas' },
    ],
  },
  {
    id: 'qms',
    badge: 'QMS',
    appName: 'Quality',
    appAccent: 'Management System',
    headline: 'Calidad certificada,',
    headlineAccent: 'cero no conformidades',
    description: 'ISO 9001 · ISO 28000 · ISO 45001 · ISO 14001.\nSistema integral de gestión de calidad para operaciones logísticas.',
    color: COLOR_MODULO_SOBRE_OSCURO,
    colorDark: PALETA.grafito,
    features: [
      { icon: <QMSQualityIcon sx={{ fontSize: 17 }} />, text: 'Gestión de procesos y mapa de procesos ISO 9001' },
      { icon: <QMSNCIcon sx={{ fontSize: 17 }} />, text: 'No conformidades, CAPA y análisis de causa raíz' },
      { icon: <QMSAuditIcon sx={{ fontSize: 17 }} />, text: 'Auditorías internas y seguimiento de hallazgos' },
      { icon: <QMSAnalyticsIcon sx={{ fontSize: 17 }} />, text: 'Torre de control de calidad con KPIs e IA integrada' },
    ],
  },
  {
    id: 'tms',
    badge: 'TMS',
    appName: 'Transportation',
    appAccent: 'Management System',
    headline: 'Transporte de clase mundial,',
    headlineAccent: 'OTIF garantizado',
    description: 'ISO 39001 · OTIF · Torre de Control.\nOrquestación end-to-end de la cadena de transporte.',
    color: COLOR_MODULO_SOBRE_OSCURO,
    colorDark: PALETA.grafito,
    features: [
      { icon: <AirportShuttle sx={{ fontSize: 17 }} />, text: 'Planificación y despacho inteligente de viajes' },
      { icon: <GpsFixed sx={{ fontSize: 17 }} />, text: 'Tracking en tiempo real con eventos georreferenciados' },
      { icon: <SpeedIcon sx={{ fontSize: 17 }} />, text: 'OTIF, KPIs de clase mundial y Torre de Control' },
      { icon: <TMSLiqIcon sx={{ fontSize: 17 }} />, text: 'Motor de costos, liquidaciones y rentabilidad por viaje' },
    ],
  },
  {
    id: 'lms',
    badge: 'LMS',
    appName: 'Learning',
    appAccent: 'Management System',
    headline: 'Universidad Corporativa Digital,',
    headlineAccent: 'talento en constante evolución',
    description: 'Escuela de Conductores · ISO 9001 · SCORM · xAPI · 70:20:10.\nPlataforma LMS empresarial con IA, gamificación y certificaciones integradas.',
    color: COLOR_MODULO_SOBRE_OSCURO,
    colorDark: PALETA.grafito,
    features: [
      { icon: <LMSUniversityIcon sx={{ fontSize: 17 }} />, text: 'Universidad corporativa con facultades, escuelas y programas' },
      { icon: <LMSSkillsIcon sx={{ fontSize: 17 }} />, text: 'Rutas de aprendizaje automáticas por cargo, área y brecha de competencias' },
      { icon: <LMSCertIcon sx={{ fontSize: 17 }} />, text: 'Certificaciones con alertas de vencimiento y renovación automática' },
      { icon: <LMSAIIcon sx={{ fontSize: 17 }} />, text: 'IA que recomienda cursos, predice riesgos y gamifica el aprendizaje' },
    ],
  },
  {
    id: 'crm',
    badge: 'CRM',
    appName: 'Customer',
    appAccent: 'Relationship Mgmt',
    headline: 'Clientes en el centro,',
    headlineAccent: 'ventas bajo control',
    description: 'Pipeline · Lead Scoring · NPS · IA Comercial.\nGestión integral del ciclo de vida del cliente con visibilidad 360°.',
    color: COLOR_MODULO_SOBRE_OSCURO,
    colorDark: PALETA.grafito,
    features: [
      { icon: <CRMLeadIcon sx={{ fontSize: 17 }} />, text: 'Lead Scoring automático FRÍO/TIBIO/CALIENTE con IA predictiva' },
      { icon: <CRMHandshakeIcon sx={{ fontSize: 17 }} />, text: 'Pipeline Kanban: oportunidades, cotizaciones y contratos con SLA' },
      { icon: <CRMSupportIcon sx={{ fontSize: 17 }} />, text: 'Centro de servicio PQRS, tickets, escalaciones y NPS en tiempo real' },
      { icon: <CRMStatsIcon sx={{ fontSize: 17 }} />, text: 'Torre de control comercial: rentabilidad, churn y asistente IA' },
    ],
  },
  {
    id: 'eam',
    badge: 'EAM',
    appName: 'CMMS /',
    appAccent: 'Enterprise Asset Mgmt',
    headline: 'Activos bajo control,',
    headlineAccent: 'cero paros no planificados',
    description: 'ISO 55000 · RCM · FMEA · Lubricación · IA Predictiva.\nSistema maestro del ciclo de vida de vehículos, equipos e infraestructura.',
    color: COLOR_MODULO_SOBRE_OSCURO,
    colorDark: PALETA.grafito,
    features: [
      { icon: <EAMEngineeringIcon sx={{ fontSize: 17 }} />, text: 'Maestro de activos jerárquico: vehículos, montacargas, infraestructura y maquinaria' },
      { icon: <EAMTireIcon sx={{ fontSize: 17 }} />, text: 'OTs preventivas/correctivas/predictivas con checklists dinámicos y confiabilidad MTBF/MTTR' },
      { icon: <EAMScienceIcon sx={{ fontSize: 17 }} />, text: 'Laboratorio de lubricación con análisis de aceite, neumáticos y gestión de combustible' },
      { icon: <EAMAIIcon sx={{ fontSize: 17 }} />, text: 'IA predictiva: detección de fallas, FMEA, gemelo digital y optimización de repuestos' },
    ],
  },
  {
    id: 'aps',
    badge: 'APS',
    appName: 'Advanced Planning',
    appAccent: '& Scheduling',
    headline: 'El cerebro de tu',
    headlineAccent: 'cadena de suministro',
    description: 'S&OP · IBP · MPS · MRP · CRP · DRP · Inventario Multi-Echelon.\nOptimización matemática y IA para planificar toda la cadena de valor.',
    color: COLOR_MODULO_SOBRE_OSCURO,
    colorDark: PALETA.grafito,
    features: [
      { icon: <APSScatterIcon sx={{ fontSize: 17 }} />, text: 'Demand Planning estadístico + ML: ARIMA, LSTM, Ensemble con consenso colaborativo' },
      { icon: <APSLeaderIcon sx={{ fontSize: 17 }} />, text: 'MPS · MRP · CRP con programación finita de capacidad y gestión de restricciones duras/blandas' },
      { icon: <APSSyncIcon sx={{ fontSize: 17 }} />, text: 'S&OP / IBP digital: revisiones Demanda-Supply-Finanzas-Ejecutivo en un solo ciclo' },
      { icon: <APSInsightsIcon sx={{ fontSize: 17 }} />, text: 'IA Autónoma: simulador What-If, Digital Twin de la SC y planificación autónoma con XAI' },
    ],
  },
  {
    id: 'mes',
    badge: 'MES',
    appName: 'Manufacturing',
    appAccent: 'Execution System',
    headline: 'Producción inteligente,',
    headlineAccent: 'cero paros no planificados',
    description: 'ISO 22400 · OEE · SPC · APS · Industria 4.0.\nControl total desde la materia prima hasta el producto terminado.',
    color: COLOR_MODULO_SOBRE_OSCURO,
    colorDark: PALETA.grafito,
    features: [
      { icon: <MESFactoryIcon sx={{ fontSize: 17 }} />, text: 'Órdenes de producción con BOM multinivel, recetas y programación APS de capacidad finita' },
      { icon: <MESSpeedIcon sx={{ fontSize: 17 }} />, text: 'OEE en tiempo real: Disponibilidad × Rendimiento × Calidad por línea, equipo y turno' },
      { icon: <MESRecyclingIcon sx={{ fontSize: 17 }} />, text: 'Scrap, mermas y reprocesos con Lean Manufacturing: Kanban, SMED, Andon y Kaizen integrados' },
      { icon: <MESAIIcon2 sx={{ fontSize: 17 }} />, text: 'IA manufactura: predicción de paradas, optimización de secuencias y gemelo digital de planta' },
    ],
  },
]

const INTERVAL_MS = 5000  // milisegundos entre cada slide

// Variantes de animación: la nueva slide entra desde la derecha
const slideVariants = {
  enter: { x: 60, opacity: 0 },
  center: { x: 0, opacity: 1, transition: { duration: 0.55, ease: [0.22, 1, 0.36, 1] } },
  exit:  { x: -60, opacity: 0, transition: { duration: 0.35, ease: [0.22, 1, 0.36, 1] } },
}

export default function Login() {
  // La empresa ya quedó elegida en el paso previo; acá solo se muestra, para
  // que quien entra vea a cuál está entrando.
  const cliente = clienteGuardado()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [showPwd, setShowPwd]   = useState(false)
  const [loading, setLoading]   = useState(false)
  const [error, setError]       = useState('')
  // Por qué se cerró la sesión anterior (inactividad, tiempo máximo…), si fue así.
  const [aviso] = useState(() => tomarMotivoSalida())
  const [slide, setSlide]       = useState(0)
  const { login }  = useAuthStore()
  const navigate   = useNavigate()

  const current = MODULES[slide]

  // Auto-avance del carrusel
  useEffect(() => {
    const timer = setInterval(() => {
      setSlide(s => (s + 1) % MODULES.length)
    }, INTERVAL_MS)
    return () => clearInterval(timer)
  }, [])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setLoading(true)
    setError('')
    try {
      await login(username, password)
      toast.success('Bienvenido al sistema')
      navigate(rutaInicial(useAuthStore.getState().user))
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Credenciales inválidas')
    } finally {
      setLoading(false)
    }
  }

  return (
    <Box sx={{ display: 'flex', minHeight: '100vh' }}>

      {/* ── Panel izquierdo — carrusel ── */}
      <Box
        sx={{
          display: { xs: 'none', md: 'flex' },
          flexDirection: 'column',
          justifyContent: 'space-between',
          width: '45%',
          background: `linear-gradient(150deg, #0D0D0D 0%, #1A1A1A 60%, #262626 100%)`,
          p: 5,
          position: 'relative',
          overflow: 'hidden',
        }}
      >
        {/* Puntos de fondo */}
        <Box sx={{
          position: 'absolute', inset: 0, opacity: 0.07,
          backgroundImage: 'radial-gradient(circle, #1A1A1A 1px, transparent 1px)',
          backgroundSize: '28px 28px',
          pointerEvents: 'none',
        }} />

        {/* Orbes de luz — cambian de color con el módulo activo */}
        <AnimatePresence mode="sync">
          <motion.div
            key={`orb-top-${slide}`}
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.8 }}
            style={{ position: 'absolute', top: -80, left: -80, width: 320, height: 320,
              borderRadius: '50%', background: alpha(current.color, 0.14),
              filter: 'blur(60px)', pointerEvents: 'none' }}
          />
          <motion.div
            key={`orb-bot-${slide}`}
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.8 }}
            style={{ position: 'absolute', bottom: -60, right: -60, width: 260, height: 260,
              borderRadius: '50%', background: alpha(current.color, 0.09),
              filter: 'blur(50px)', pointerEvents: 'none' }}
          />
        </AnimatePresence>

        {/* Badge de la app (arriba a la izquierda) */}
        <AnimatePresence mode="wait">
          <motion.div
            key={`badge-${slide}`}
            initial={{ opacity: 0, y: -8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 8 }}
            transition={{ duration: 0.35 }}
            style={{ position: 'relative' }}
          >
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
              <Box sx={{
                width: 44, height: 44, borderRadius: '12px',
                bgcolor: alpha('#FFFFFF', 0.12),
                border: `1px solid ${alpha('#FFFFFF', 0.22)}`,
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                boxShadow: '0 8px 24px rgba(0,0,0,0.35)',
                transition: 'all 0.4s ease',
              }}>
                <Typography sx={{ color: '#FFF', fontWeight: 800, fontSize: 16, letterSpacing: '-0.5px' }}>
                  {current.badge}
                </Typography>
              </Box>
              <Box>
                <Typography sx={{ color: '#FFF', fontWeight: 700, fontSize: 13.5, lineHeight: 1.2 }}>
                  {current.appName}
                </Typography>
                <Typography sx={{ color: current.color, fontWeight: 700, fontSize: 13.5, lineHeight: 1.2, transition: 'color 0.4s ease' }}>
                  {current.appAccent}
                </Typography>
              </Box>
            </Box>
          </motion.div>
        </AnimatePresence>

        {/* Contenido principal — anima como carrusel */}
        <Box sx={{ position: 'relative' }}>
          <AnimatePresence mode="wait">
            <motion.div
              key={slide}
              variants={slideVariants}
              initial="enter"
              animate="center"
              exit="exit"
            >
              {/* Headline */}
              <Typography sx={{
                color: '#FFF', fontWeight: 800, fontSize: '2rem',
                lineHeight: 1.2, letterSpacing: '-0.03em', mb: 1.5,
              }}>
                {current.headline}<br />
                <Box component="span" sx={{ color: current.color, transition: 'color 0.4s ease' }}>
                  {current.headlineAccent}
                </Box>
              </Typography>

              {/* Descripción */}
              <Typography sx={{ color: 'rgba(255,255,255,0.72)', fontSize: 13.5, lineHeight: 1.75, mb: 4, whiteSpace: 'pre-line' }}>
                {current.description}
              </Typography>

              {/* Lista de características */}
              <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.4 }}>
                {current.features.map((f, i) => (
                  <motion.div
                    key={i}
                    initial={{ opacity: 0, x: -14 }}
                    animate={{ opacity: 1, x: 0 }}
                    transition={{ duration: 0.35, delay: 0.1 + i * 0.07 }}
                  >
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
                      <Box sx={{
                        width: 32, height: 32, borderRadius: '8px',
                        bgcolor: alpha(current.color, 0.15),
                        border: `1px solid ${alpha(current.color, 0.28)}`,
                        display: 'flex', alignItems: 'center', justifyContent: 'center',
                        color: current.color, flexShrink: 0,
                        transition: 'all 0.4s ease',
                      }}>
                        {f.icon}
                      </Box>
                      <Typography sx={{ color: 'rgba(255,255,255,0.8)', fontSize: 13.5 }}>
                        {f.text}
                      </Typography>
                    </Box>
                  </motion.div>
                ))}
              </Box>
            </motion.div>
          </AnimatePresence>
        </Box>

        {/* Footer: indicadores de slide + copyright */}
        <Box sx={{ position: 'relative', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          {/* Dots */}
          <Box sx={{ display: 'flex', gap: 0.75 }}>
            {MODULES.map((m, i) => (
              <Box
                key={m.id}
                onClick={() => setSlide(i)}
                sx={{
                  height: 6,
                  width: i === slide ? 22 : 6,
                  borderRadius: 99,
                  bgcolor: i === slide ? current.color : 'rgba(255,255,255,0.35)',
                  cursor: 'pointer',
                  transition: 'all 0.35s ease',
                  '&:hover': { bgcolor: i === slide ? current.color : 'rgba(255,255,255,0.4)' },
                }}
              />
            ))}
          </Box>
          <Typography sx={{ color: 'rgba(255,255,255,0.45)', fontSize: 11.5 }}>
            {MARCA.legal}
          </Typography>
        </Box>
      </Box>

      {/* ── Panel derecho — formulario ── */}
      <Box sx={{
        flex: 1,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        bgcolor: VAR.fondoSutil,
        p: { xs: 3, sm: 5 },
      }}>
        <motion.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.45, ease: 'easeOut' }}
          style={{ width: '100%', maxWidth: 400 }}
        >
          {/* Logo del cliente que se eligió antes del login. La mayoría de los
              clientes no carga logo, así que sin uno se muestra su nombre: una
              imagen rota se vería como si la plataforma estuviera fallando. */}
          <Box sx={{ display: 'flex', justifyContent: 'center', mb: 4.5 }}>
            <Box
              sx={{
                bgcolor: VAR.superficie,
                borderRadius: '16px',
                border: '1px solid #E8EDF2',
                boxShadow: '0 2px 12px rgba(0,0,0,0.07)',
                px: 4,
                py: 2.5,
                display: 'inline-flex',
                alignItems: 'center',
                justifyContent: 'center',
                minWidth: 240,
              }}
            >
              {cliente?.logo_url ? (
                <Box
                  component="img"
                  src={cliente.logo_url}
                  alt={cliente.nombre ?? MARCA.nombre}
                  sx={{ width: 200, height: 'auto', display: 'block' }}
                />
              ) : (
                <Typography sx={{
                  fontFamily: '"Montserrat", sans-serif', fontWeight: 600, fontSize: 20,
                  color: PALETA.tinta, letterSpacing: '0.02em', textAlign: 'center',
                }}>
                  {cliente?.nombre ?? MARCA.nombre}
                </Typography>
              )}
            </Box>
          </Box>

          {/* Título */}
          <Box sx={{ mb: 4 }}>
            <Typography sx={{
              fontWeight: 800, fontSize: '1.75rem', color: '#0D1117',
              letterSpacing: '-0.03em', lineHeight: 1.2, mb: 0.75,
            }}>
              Bienvenido
            </Typography>
            <Typography sx={{ color: VAR.textoSecundario, fontSize: 14 }}>
              Ingresa tus credenciales para continuar
            </Typography>
            {cliente && (
              <Typography sx={{ color: VAR.textoSecundario, fontSize: 13, mt: 1 }}>
                Entrando a <strong>{cliente.nombre}</strong>
                {' · '}
                <Box
                  component="span" role="button" tabIndex={0}
                  onClick={() => { olvidarCliente(); navigate('/empresa') }}
                  onKeyDown={e => {
                    if (e.key === 'Enter' || e.key === ' ') { olvidarCliente(); navigate('/empresa') }
                  }}
                  sx={{
                    color: PALETA.tinta, fontWeight: 700, cursor: 'pointer',
                    textDecoration: 'underline', '&:hover': { opacity: 0.7 },
                  }}
                >
                  cambiar empresa
                </Box>
              </Typography>
            )}
          </Box>

          {aviso && !error && (
            <Alert severity="info" sx={{ mb: 3, borderRadius: '10px', fontSize: 13 }}>
              {aviso}
            </Alert>
          )}
          {error && (
            <Alert severity="error" sx={{ mb: 3, borderRadius: '10px', fontSize: 13 }}>
              {error}
            </Alert>
          )}

          <form onSubmit={handleSubmit}>
            <Box sx={{ mb: 2 }}>
              <Typography sx={{ fontSize: 13, fontWeight: 600, color: VAR.textoSecundario, mb: 0.75 }}>Usuario</Typography>
              <TextField
                fullWidth placeholder="Tu nombre de usuario"
                value={username} onChange={e => setUsername(e.target.value)}
                required size="small"
                InputProps={{
                  startAdornment: <InputAdornment position="start"><PersonOutline sx={{ fontSize: 18, color: VAR.textoTerciario }} /></InputAdornment>,
                }}
                sx={{ '& .MuiOutlinedInput-root': { bgcolor: VAR.superficie, fontSize: 14, borderRadius: '10px',
                  '& fieldset': { borderColor: VAR.divisor }, '&:hover fieldset': { borderColor: VAR.borde },
                  '&.Mui-focused fieldset': { borderColor: '#1A1A1A', borderWidth: 1.5 },
                  '&.Mui-focused': { boxShadow: '0 0 0 3px rgba(47, 111, 235, 0.12)' } } }}
              />
            </Box>

            <Box sx={{ mb: 3.5 }}>
              <Typography sx={{ fontSize: 13, fontWeight: 600, color: VAR.textoSecundario, mb: 0.75 }}>Contraseña</Typography>
              <TextField
                fullWidth placeholder="Tu contraseña"
                type={showPwd ? 'text' : 'password'}
                value={password} onChange={e => setPassword(e.target.value)}
                required size="small"
                InputProps={{
                  startAdornment: <InputAdornment position="start"><LockOutlined sx={{ fontSize: 18, color: VAR.textoTerciario }} /></InputAdornment>,
                  endAdornment: (
                    <InputAdornment position="end">
                      <IconButton onClick={() => setShowPwd(!showPwd)} edge="end" size="small" tabIndex={-1}>
                        {showPwd
                          ? <VisibilityOff sx={{ fontSize: 18, color: VAR.textoTerciario }} />
                          : <Visibility sx={{ fontSize: 18, color: VAR.textoTerciario }} />}
                      </IconButton>
                    </InputAdornment>
                  ),
                }}
                sx={{ '& .MuiOutlinedInput-root': { bgcolor: VAR.superficie, fontSize: 14, borderRadius: '10px',
                  '& fieldset': { borderColor: VAR.divisor }, '&:hover fieldset': { borderColor: VAR.borde },
                  '&.Mui-focused fieldset': { borderColor: '#1A1A1A', borderWidth: 1.5 },
                  '&.Mui-focused': { boxShadow: '0 0 0 3px rgba(47, 111, 235, 0.12)' } } }}
              />
            </Box>

            <Button
              type="submit" fullWidth variant="contained" disabled={loading}
              sx={{
                py: 1.35, fontSize: 14.5, fontWeight: 700, borderRadius: '10px',
                background: 'linear-gradient(135deg, #1A1A1A 0%, #1A1A1A 100%)',
                boxShadow: '0 4px 14px rgba(47, 111, 235, 0.4)', letterSpacing: '-0.01em',
                '&:hover': { background: 'linear-gradient(135deg, #4D4D4D 0%, #1A1A1A 100%)',
                  boxShadow: '0 6px 20px rgba(0,0,0,0.35)', transform: 'translateY(-1px)' },
                '&:active': { transform: 'translateY(0)' },
                transition: 'all 0.18s ease',
              }}
            >
              {loading ? <CircularProgress size={20} sx={{ color: '#FFF' }} /> : 'Ingresar al sistema'}
            </Button>
          </form>

          <Box sx={{ mt: 4, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 1 }}>
            <Logotipo tamano={13} />
            <Typography sx={{ textAlign: 'center', color: VAR.textoSecundario, fontSize: 12 }}>
              {MARCA.legal}
            </Typography>
          </Box>
        </motion.div>
      </Box>
    </Box>
  )
}
