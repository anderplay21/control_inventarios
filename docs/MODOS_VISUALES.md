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

*(Se actualiza automáticamente al ejecutar `frontend/tools/codemod_colores.cjs` en Fase 3).*
