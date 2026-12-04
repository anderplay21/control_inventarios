# Modos Visuales (Claro · Escenario · Oscuro) — Medición y Seguimiento

Este documento registra la línea base de colores escritos a mano antes de la migración a tokens semánticos y el seguimiento de pendientes manuales del codemod.

## Línea base (Fase 0 — commit `a84f19b`)

| Ubicación | Hexadecimales | Únicos | Archivos afectados | `rgba(...)` literales | Fondos blancos fijos (`white`/`#fff`) |
|---|---:|---:|---:|---:|---:|
| `frontend/src/pages/` | **6.363** | 187 | 272 / 292 | 136 | 127 |
| `frontend/src/components/` | **556** | 96 | 52 / 111 | 85 | 42 |
| **Total** | **6.919** | 208 | 324 / 403 | 221 | 169 |

### Colores más frecuentes en `src/pages/`

| Color | Usos | Token destino |
|---|---:|---|
| `#64748B` | 573 | `textoSecundario` |
| `#DC2626` | 480 | `peligro` |
| `#94A3B8` | 349 | `textoTerciario` |
| `#E5E7EB` | 334 | `divisor` |
| `#6B7280` | 314 | `textoSecundario` |
| `#16A34A` | 297 | `exito` |
| `#D97706` | 296 | `alerta` |
| `#FFF` / `#FFFFFF` | 352 | `superficie` (fondo) / `textoSobreAcento` (texto) |
| `#EF4444` | 217 | `peligro` |
| `#F1F5F9` | 198 | `fondoSutil` |
| `#F59E0B` | 178 | `alerta` |
| `#7C3AED` | 160 | categórico |
| `#1A1A1A` | 123 | `textoPrincipal` |
| `#E2E8F0` | 113 | `divisor` / `borde` |

---

## Pendientes manuales del codemod

Total de reemplazos automáticos aplicados: **1796** en **221** archivos. Casos ambiguos conservados sin adivinar: **801**.

| Archivo | Línea | Propiedad | Valor |
|---|---:|---|---|
| `src/pages/AGSConfig.tsx` | 175 | `color` | `#fff` |
| `src/pages/AGSConfig.tsx` | 479 | `color` | `#25D366` |
| `src/pages/AGSIngresos.tsx` | 178 | `color` | `#fff` |
| `src/pages/AGSReservaPublica.tsx` | 231 | `color` | `#fff` |
| `src/pages/AGSReservaPublica.tsx` | 255 | `color` | `#fff` |
| `src/pages/AGSReservaPublica.tsx` | 262 | `color` | `#fff` |
| `src/pages/AGSReservaPublica.tsx` | 269 | `color` | `#fff` |
| `src/pages/AGSReservaPublica.tsx` | 325 | `borderColor` | `#25D366` |
| `src/pages/AGSReservaPublica.tsx` | 325 | `color` | `#25D366` |
| `src/pages/AGSReservaPublica.tsx` | 612 | `color` | `#fff` |
| `src/pages/AGSServicios.tsx` | 206 | `color` | `#fff` |
| `src/pages/AGSServicios.tsx` | 219 | `color` | `#fff` |
| `src/pages/AGSServicios.tsx` | 219 | `color` | `#fff` |
| `src/pages/APSDemanda.tsx` | 50 | `stroke` | `#334155` |
| `src/pages/Alertas.tsx` | 206 | `color` | `#166534` |
| `src/pages/Alertas.tsx` | 209 | `color` | `#166534` |
| `src/pages/Alertas.tsx` | 226 | `bgcolor` | `#16A34A` |
| `src/pages/Alertas.tsx` | 226 | `bgcolor` | `#15803D` |
| `src/pages/Alertas.tsx` | 421 | `bgcolor` | `#16A34A` |
| `src/pages/Alertas.tsx` | 421 | `bgcolor` | `#15803D` |
| `src/pages/CRMCampanas.tsx` | 104 | `color` | `#fff` |
| `src/pages/CRMCampanas.tsx` | 264 | `bgcolor` | `#EEF2F7` |
| `src/pages/CRMClientes.tsx` | 123 | `color` | `#fff` |
| `src/pages/CRMConfig.tsx` | 98 | `color` | `#fff` |
| `src/pages/CRMContratos.tsx` | 139 | `color` | `#fff` |
| `src/pages/CRMContratos.tsx` | 368 | `bgcolor` | `#EEF2F7` |
| `src/pages/CRMCotizaciones.tsx` | 125 | `color` | `#fff` |
| `src/pages/CRMCuentasClave.tsx` | 111 | `color` | `#fff` |
| `src/pages/CRMCuentasClave.tsx` | 201 | `bgcolor` | `#EEF2F7` |
| `src/pages/CRMDashboard.tsx` | 122 | `color` | `#fff` |
| `src/pages/CRMDashboard.tsx` | 148 | `color` | `#fff` |
| `src/pages/CRMDashboard.tsx` | 202 | `bgcolor` | `#EEF2F7` |
| `src/pages/CRMDashboard.tsx` | 259 | `bgcolor` | `#EEF2F7` |
| `src/pages/CRMEncuestas.tsx` | 135 | `color` | `#fff` |
| `src/pages/CRMEncuestas.tsx` | 223 | `bgcolor` | `#EEF2F7` |
| `src/pages/CRMIA.tsx` | 94 | `color` | `#fff` |
| `src/pages/CRMIA.tsx` | 193 | `bgcolor` | `#EEF2F7` |
| `src/pages/CRMInteracciones.tsx` | 120 | `color` | `#fff` |
| `src/pages/CRMLeads.tsx` | 31 | `color` | `#0EA5E9` |
| `src/pages/CRMLeads.tsx` | 41 | `bgcolor` | `#EEF2F7` |
| `src/pages/CRMLeads.tsx` | 153 | `color` | `#FFF` |
| `src/pages/CRMOportunidades.tsx` | 147 | `color` | `#fff` |
| `src/pages/CRMOportunidades.tsx` | 287 | `bgcolor` | `#EEF2F7` |
| `src/pages/CRMRentabilidad.tsx` | 132 | `color` | `#fff` |
| `src/pages/CRMRentabilidad.tsx` | 220 | `bgcolor` | `#EEF2F7` |
| `src/pages/CRMRentabilidad.tsx` | 277 | `bgcolor` | `#EEF2F7` |
| `src/pages/CRMReportes.tsx` | 144 | `color` | `#fff` |
| `src/pages/CRMReportes.tsx` | 214 | `bgcolor` | `#EEF2F7` |
| `src/pages/CRMReportes.tsx` | 326 | `bgcolor` | `#059669` |
| `src/pages/CRMReunion.tsx` | 213 | `bgcolor` | `#0F172A` |
| `src/pages/CRMReunion.tsx` | 213 | `color` | `#E2E8F0` |
| `src/pages/CRMReuniones.tsx` | 149 | `color` | `#fff` |
| `src/pages/CRMTickets.tsx` | 166 | `color` | `#fff` |
| `src/pages/Clientes.tsx` | 63 | `bgcolor` | `#1A1A1A` |
| `src/pages/Clientes.tsx` | 154 | `bgcolor` | `#1A1A1A` |
| `src/pages/Consultas.tsx` | 219 | `color` | `#fff` |
| `src/pages/Consultas.tsx` | 262 | `borderColor` | `#1A1A1A` |
| `src/pages/Consultas.tsx` | 274 | `bgcolor` | `#EAF6EA` |
| `src/pages/Consultas.tsx` | 278 | `bgcolor` | `#ff5f57` |
| `src/pages/Consultas.tsx` | 279 | `bgcolor` | `#febc2e` |
| `src/pages/Consultas.tsx` | 280 | `bgcolor` | `#28c840` |
| `src/pages/Consultas.tsx` | 294 | `bgcolor` | `#EAF6EA` |
| `src/pages/Consultas.tsx` | 328 | `bgcolor` | `#EAF6EA` |
| `src/pages/Consultas.tsx` | 335 | `bgcolor` | `#1A1A1A` |
| `src/pages/Consultas.tsx` | 353 | `bgcolor` | `#EAF6EA` |
| `src/pages/Consultas.tsx` | 356 | `color` | `#6b9e74` |
| `src/pages/DMSAuditoria.tsx` | 93 | `color` | `#fff` |
| `src/pages/DMSBusqueda.tsx` | 78 | `color` | `#fff` |
| `src/pages/DMSBusqueda.tsx` | 220 | `bgcolor` | `#EEF2F7` |
| `src/pages/DMSCategorias.tsx` | 131 | `color` | `#fff` |
| `src/pages/DMSCategorias.tsx` | 298 | `color` | `#0EA5E9` |
| `src/pages/DMSConfig.tsx` | 112 | `color` | `#fff` |
| `src/pages/DMSDashboard.tsx` | 98 | `color` | `#fff` |
| `src/pages/DMSDashboard.tsx` | 124 | `color` | `#fff` |
| `src/pages/DMSDashboard.tsx` | 214 | `bgcolor` | `#EEF2F7` |
| `src/pages/DMSDocumentos.tsx` | 137 | `color` | `#fff` |
| `src/pages/DMSExpedientes.tsx` | 123 | `color` | `#fff` |
| `src/pages/DMSExpedientes.tsx` | 219 | `bgcolor` | `#EEF2F7` |
| `src/pages/DMSFirmas.tsx` | 89 | `color` | `#fff` |
| `src/pages/DMSIA.tsx` | 159 | `color` | `#fff` |

*(Mostrando 80 de 801 pendientes; el inventario completo se controla mediante `frontend/tools/colores_permitidos.json`.)*

---

## App móvil y Consola de administración (Fase 5)

- **App móvil (`movil/src/diseno/`):** Ya cuenta con juegos `CLARO` y `OSCURO` completos en `tokens.ts` y `ProveedorTema` en `tema.tsx` (`useColorScheme()` + `setPreferencia('sistema' | 'claro' | 'oscuro')`). Se agregó `SelectorModoMovil` en `componentes/cinematografico.tsx` para permitir fijar el modo desde el perfil móvil con feedback háptico.
- **Consola de administración (`vite.config.admin.ts`):** Comparte `theme.ts` y opera por defecto en modo **Escenario** (armazón oscuro, contenido claro), compilando limpiamente en `dist-admin/` sin regresiones.
