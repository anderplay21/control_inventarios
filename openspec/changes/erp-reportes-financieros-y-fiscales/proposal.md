# Proposal

## Why

Prioridad 7 del mapeo contra Alegra (`docs/erp/mapeo-alegra.md`, §7 y §10). El ERP ya calcula desde los movimientos el balance de comprobación, el libro mayor, el libro diario, el estado de situación financiera y el estado de resultados (`/erp/contabilidad/*` en `erp_contable.py`), y el balance de comprobación y el estado de resultados ya filtran por centro de costo. El estado de situación financiera ya acepta una fecha de comparación (`comparar_con`). Pero:

- El estado de resultados no se compara contra otro período, no trae análisis vertical (% sobre ingresos) ni variaciones, y ninguno de los dos estados tiene vista resumida por nivel del PUC.
- Ningún reporte contable se descarga en Excel o PDF.
- El «flujo de caja» que existe (`GET /erp/reportes/flujo-caja` en `erp.py`) suma movimientos bancarios por mes, sin filtro de empresa y con inversión y financiación en cero. No es un estado de flujo de efectivo.
- No hay reportes por tercero (auxiliar, balance de prueba por tercero, movimientos por cuenta agrupados por tercero): el tercero de la línea es texto libre hasta que se implemente `erp-tercero-en-asientos`.
- No hay salidas fiscales: reporte de impuestos y retenciones, borradores del Formulario 300 (IVA) y 350 (retención en la fuente), información exógena ni certificados de retención. Hoy solo existe `POST /erp/tributacion/simular`.
- La pantalla `ERPReportes.tsx` todavía consume los reportes antiguos de `erp.py` (`/erp/reportes/estado-resultados`, `/balance-general`, `/flujo-caja`), no los del núcleo contable.

## What Changes

- **Estados financieros comparativos**: estado de resultados y estado de situación financiera con período de comparación (mismo período del año anterior por omisión, o el anterior inmediato), variación absoluta y relativa, análisis vertical (% sobre ingresos operacionales en el ER, % sobre activo total en el ESF), vista resumida (por nivel: clase, grupo, cuenta) o detallada (subcuenta), y filtro de centro de costo en ambos.
- **Exportación común**: todo reporte contable y fiscal se descarga en Excel (`.xlsx`, `openpyxl`) y PDF (`fpdf2`) con encabezado de empresa, NIT, filtros y fecha de generación, desde el mismo servicio que alimenta la pantalla.
- **Estado de flujo de efectivo, método indirecto**: parte de la utilidad neta, suma partidas que no mueven efectivo (depreciaciones, amortizaciones, provisiones) y las variaciones de capital de trabajo, inversión y financiación. La estructura es **configurable**: cada concepto se mapea a rangos de cuentas, se siembra una estructura estándar y el reporte avisa cuentas de balance con movimiento que no están mapeadas. Comparativo contra el período anterior y verificación contra la variación real del disponible (clase 11).
- **Reportes por tercero**: auxiliar por tercero (tercero obligatorio), balance de prueba por tercero y movimientos por cuenta agrupados por tercero.
- **Reportes fiscales**: impuestos y retenciones por período (pestañas ventas y compras: tipo, tarifa, base, impuesto, base e impuesto de devoluciones, saldo); borrador del **Formulario 300** (IVA, bimestral o cuatrimestral) y del **Formulario 350** (retención en la fuente mensual), con renglones mapeados a cuentas y conceptos y configurables por año.
- **Información exógena**: formatos 1001, 1003, 1005, 1006, 1007, 1008, 1009 y 2276, configurables por formato y año (concepto DIAN → cuentas y columna), con cuantías menores agrupadas en el tercero 222222222, validaciones de datos del tercero y exportación a Excel y al XML de la DIAN.
- **Certificados de retención**: por tercero, año o período y tipo (fuente, IVA, ICA), en PDF, con generación y envío masivo por correo.
- `ERPReportes.tsx` pasa a usar las rutas del núcleo contable; las de `erp.py` quedan deprecadas.

**Implementación por fases** (cada fase es entregable por sí misma):
1. **Fase A** — estados comparativos, vista resumida/detallada y exportación Excel/PDF. Sin dependencias.
2. **Fase B** — flujo de efectivo indirecto. Sin dependencias (usa saldos por cuenta).
3. **Fase C** — reportes por tercero. Requiere `erp-tercero-en-asientos` (P1).
4. **Fase D** — impuestos y retenciones, Formularios 300 y 350. Requiere `erp-impuestos-y-retenciones` (P3).
5. **Fase E** — exógena y certificados de retención. Requiere P1 y P3.

Fuera de alcance: presentación electrónica de declaraciones ante la DIAN (firma y envío), declaración de renta (110), ICA municipal, reportes de ventas y administrativos operativos (ventas por ítem, por vendedor) y favoritos de reportes.

## Capabilities

### New Capabilities
- `erp/estados-financieros-comparativos`: ER y ESF comparativos, análisis vertical, vista resumida/detallada, filtro de centro de costo y exportación común.
- `erp/flujo-efectivo-indirecto`: estructura configurable concepto → cuentas y estado de flujo de efectivo por método indirecto.
- `erp/reportes-por-tercero`: auxiliar por tercero, balance de prueba por tercero y movimientos por cuenta agrupados por tercero.
- `erp/reportes-fiscales`: reporte de impuestos y retenciones y borradores de los Formularios 300 y 350.
- `erp/informacion-exogena`: configuración por formato y año, generación, validación y exportación de los formatos de exógena.
- `erp/certificados-retencion`: certificados de retención por tercero y envío masivo.

### Modified Capabilities
<!-- Ninguna en `openspec/specs/`. -->

## Impact

- **Backend:**
  - `core/erp_reportes.py` (nuevo): servicios de los estados (comparativo, vertical, niveles), flujo indirecto y reportes por tercero, sobre un `_saldos` extendido (por tercero, por nivel).
  - `core/erp_exportar.py` (nuevo): exportación genérica a Excel y PDF de una «tabla de reporte».
  - `core/erp_fiscal.py` (nuevo): impuestos y retenciones, 300, 350, exógena y certificados.
  - `infrastructure/models/erp_reportes.py` (nuevo): `ERPFlujoConcepto`, `ERPFormularioRenglon`, `ERPExogenaConcepto`, `ERPExogenaEnvio`.
  - `api/v1/endpoints/erp_contable.py`: parámetros nuevos en los estados y `formato=xlsx|pdf`; `api/v1/endpoints/erp_fiscal.py` (nuevo) para fiscales, exógena y certificados.
  - `core/erp_semilla.py`: estructura estándar de flujo, renglones 300/350 y conceptos de exógena por año.
  - `main.py`: tablas nuevas.
- **Frontend:** `ERPReportes.tsx` reorganizado por categorías (Contables, Financieros, Fiscales, Exógena), páginas de configuración de flujo, formularios y exógena, y textos de idioma.
- **Datos:** solo tablas nuevas.
- **Dependencias:** `erp-tercero-en-asientos` (fases C y E), `erp-impuestos-y-retenciones` (fases D y E: cuatro cuentas por impuesto, retenciones practicadas vs. soportadas, asumidas), `erp-tipos-comprobante-y-cierre-anual` (exclusión del CA en los estados; si no está, la exclusión no aplica).
