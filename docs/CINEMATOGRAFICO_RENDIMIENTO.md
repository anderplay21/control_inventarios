# Presupuesto y Medición de Rendimiento — Dirección de Arte «Luz azul sobre acero oscuro»

Este documento registra la línea base (Fase 0) y el seguimiento del presupuesto de rendimiento en cada fase del proyecto cinematográfico de TittanWare.

## Línea base (Fase 0 — rama `main`, commit `642d906`)

### Tamaño de bundles de producción (`npm run build` en Docker `ci_frontend_nm`)

| Artefacto | Tamaño sin comprimir | Tamaño gzip | Umbral |
|---|---:|---:|---|
| `dist/assets/index-*.js` (bundle principal) | 1,215.15 kB | **382.12 kB** | Máx. +15 kB gzip (`<= 397.12 kB`) |
| `dist/assets/Layout-*.js` | 159.09 kB | 45.07 kB | Monitoreado |
| `dist/assets/index-*.css` | 3.62 kB | 1.23 kB | Monitoreado |
| `dist-admin/assets/admin-*.js` | 971.85 kB | 294.24 kB | Build limpio sin regresiones |

### Escenarios de referencia (presupuesto)

| Escenario | Meta / Umbral | Estado base (Fase 0) |
|---|---|---|
| Entrar al Command Center | INP < 200 ms, sin tareas largas > 50 ms por animaciones, Lighthouse >= 85 (CPU 4x) | Redirección directa a iframe Power BI (sin portada ni animaciones ambientales) |
| Abrir módulo desde póster | Transición 200–300 ms sin bloquear carga de datos (prefetch + esqueletos) | Navegación instantánea sin transición ni prefetch |
| Scroll rápido DataGrid (>= 1.000 filas) | Sin caída de FPS respecto a `main`; prohibido vidrio, grano, resplandor o animar filas | Superficie plana clara sin efectos |
| Abrir y cerrar paleta `Ctrl/⌘ + K` | INP < 200 ms; carga lazy (`React.lazy`); vidrio solo en modo alto | Focus en buscador inline de `PanelNavegacion` |
| CPU en reposo (Command Center 2 min) | ~0 % CPU (máx. 2 animaciones infinitas, pausadas con `document.hidden`, inactividad > 60 s e `IntersectionObserver`) | Sin animaciones infinitas en reposo |

### Reglas activas verificadas por fase

- Solo se animan `transform` y `opacity` (nunca `width`, `height`, `top`, `left`, `margin` ni `box-shadow`).
- Vidrio (`backdrop-filter`) restringido exclusivamente a paleta `Ctrl+K`, menús/popovers y globo del tour; reemplazado por fondo sólido al 96 % en `data-rendimiento="reducido"`.
- Grano de película: textura fija 128×128 px en mosaico (opacidad 3–4 %) solo en escenario oscuro; prohibido SVG `feTurbulence` animado.
- `useModoRendimiento`: detección automática (`prefers-reduced-motion`, `hardwareConcurrency <= 4`, `deviceMemory <= 4`, `saveData`, o > 20 % de cuadros > 25 ms en los primeros 5 s) + selector manual en perfil/configuración.

---

## Medición final (Fase 7 vs. Línea base Fase 0)

### Comparativa de bundles (`npm run build` en Docker `ci_frontend_nm`)

| Artefacto | Fase 0 (base) | Fase 7 (final) | Delta gzip | Cumplimiento |
|---|---:|---:|---:|---|
| `dist/assets/index-*.js` (bundle principal) | 382.12 kB | **387.73 kB** | **+5.61 kB** | Cumple (`<= +15 kB`) |
| `dist/assets/Layout-*.js` | 45.07 kB | **47.40 kB** | +2.33 kB | Cumple |
| `dist/assets/index-*.css` | 1.23 kB | **1.46 kB** | +0.23 kB | Cumple |
| `dist-admin/assets/admin-*.js` | 294.24 kB | **294.31 kB** | +0.07 kB | Cumple (sin regresiones) |
| `PaletaComandos.tsx` y `Atmosfera.tsx` | — | Chunks `React.lazy` | 0 kB en carga inicial | Cumple |
| Grano de película (`public/grano.png`) | — | 9.3 kB estático (96×96 px) | 0 kB en JS | Cumple |

### Efectos activos por modo (`<html data-rendimiento="alto|reducido">`)

| Efecto | Modo alto (`alto`) | Modo reducido (`reducido`) |
|---|---|---|
| Atmósfera (resplandor radial 14 s + grano PNG) | Activo en escenario oscuro; se pausa con `document.hidden`, inactividad > 60 s e `IntersectionObserver` | Desactivado (sin grano ni resplandor animado) |
| Vidrio (`backdrop-filter`) | Solo en Paleta `Ctrl+K`, menús/popovers y globo del tour | Reemplazado por fondo sólido al 96 % |
| Pósters 3D en Command Center | Inclinación <= 4° y reflejo único en hover | Sin inclinación 3D ni reflejo |
| Indicadores deslizantes (`layoutId`) | Deslizamiento con `CURVA_CINEMATOGRAFICA` (220 ms) | Cambio directo sin desplazamiento |
| Transiciones de ruta y hoja clara | View Transitions API (220 ms) + hoja sube 40 px (300 ms) | Fundido simple de 150 ms |
| Pantallas de trabajo (DataGrid, tablas, formularios) | Solo hover en `ACENTO.vapor`, foco visible y `shimmer` en esqueletos | Igual (micro-interacciones baratas preservadas) |
| App móvil (`movil/`) | Cabecera iluminada, Reanimated 4 (220 ms), barra isla flotante y haptics | Respeta `AccessibilityInfo.isReduceMotionEnabled` (fundido directo) |

> Nota: Las métricas de bundle, `tsc --noEmit`, auditoría de tokens (0 hexadecimales sueltos) y build completo (`dist/` + `dist-admin/`) fueron verificadas en Docker. Las pruebas de DevTools CPU 4× y Lighthouse en vivo requieren levantar el navegador contra una instancia en ejecución.
