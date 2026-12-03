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

## Registro de evolución por fase

*(Se completa al cerrar Fase 7 con la comparativa final frente a la línea base).*
