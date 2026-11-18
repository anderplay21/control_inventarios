# Proposal

## Why

Prioridad 6 del mapeo contra Alegra (`docs/erp/mapeo-alegra.md`, §2.2, §2.5 y §10). Hoy el tipo de un comprobante contable es el enum nativo `tipocomprobante` (`DIARIO`, `INGRESO`, `EGRESO`, `AJUSTE`, `APERTURA`, `CIERRE`, `TRASLADO`), y el prefijo sale de un diccionario fijo en `erp_motor.PREFIJOS` (`RC`, `CE`, `CD`; los demás caen en `CD`). La empresa no puede crear un tipo «Depreciaciones» o «Provisiones», ni elegir con qué talonario numera un ajuste manual. Agregar un valor exige `ALTER TYPE` en cada esquema.

Además, el ERP cierra y reabre meses (`ERPPeriodo`, estados `ABIERTO`, `CERRADO` y `BLOQUEADO`) pero no tiene **cierre anual**: nadie cancela las cuentas de resultado contra la utilidad o pérdida del ejercicio, así que al empezar el año siguiente los ingresos y gastos del anterior siguen acumulados y el patrimonio no muestra el resultado trasladado. El modelo ya reserva el período 13 para ese asiento, pero ningún flujo lo usa. Tampoco hay **cierre de cuentas por tercero**, que Alegra ofrece para dejar los saldos de cartera, proveedores y anticipos abiertos por tercero al iniciar el año.

Por último, el comprobante manual (`POST /erp/contabilidad/comprobantes`) pide el número escrito a mano, no valida el período y guarda el tercero como texto.

## What Changes

- Nuevo catálogo editable **Tipos de comprobante** por empresa (`erp_tipos_comprobante`): código, nombre, prefijo, numeración preferida, activo y marca de sistema. Se siembra con los 17 tipos de Alegra (AC, CSC, CSV, DTB, A, AE, AR, CA, CPC, CPP, D, IMP, ING, NO, PV, RET, SI) y con los tres talonarios que ya usa el motor (CD, RC, CE), para no cambiar la numeración vigente.
- Nuevas **numeraciones contables** (`erp_numeraciones_contables`): cada tipo tiene una o varias, con nombre, prefijo, siguiente número y cuál es la preferida. La numeración sigue usando `erp_consecutivos` (mismo `UPDATE … RETURNING`).
- `ERPComprobante` gana `tipo_comprobante_id` (FK) y `numeracion_id`. La columna `tipo` (enum) **se conserva** y se sigue llenando durante la transición; se deja de leer en reportes y pantallas. Se rellena `tipo_comprobante_id` en los comprobantes existentes según su prefijo y su tipo.
- El motor (`erp_motor.asentar`) resuelve el tipo de comprobante por código desde el catálogo (`NATURALEZA_POR_EVENTO` pasa a nombrar códigos), con el mismo prefijo de hoy para cada evento.
- **Comprobante manual** rehecho: se elige tipo y numeración (la preferida por omisión), el número lo asigna el sistema, se exige período abierto y cuentas de movimiento, cada línea lleva tercero (FK, de `erp-tercero-en-asientos`), centro de costo, documento y descripción, y se puede «Guardar y crear otro».
- **Cierre anual**: asistente que verifica los 12 meses, genera en el período 13 un comprobante tipo **CA** que cancela las cuentas de clases 4, 5, 6 y 7 contra 360505 «Utilidad del ejercicio» o 361005 «Pérdida del ejercicio», y deja los meses 1 a 12 y el 13 en `CERRADO`. Se puede reabrir con motivo, lo que reversa el CA. El bloqueo definitivo (`BLOQUEADO`) es una acción aparte.
- **Traslado del resultado**: al abrir el año siguiente, comprobante de apertura que pasa 3605/3610 a 3705 «Utilidades acumuladas» / 3710 «Pérdidas acumuladas» (opcional, configurable).
- **Cierre de cuentas por tercero**: reporte de verificación de saldos por tercero en las cuentas marcadas «maneja tercero» y, opcionalmente, comprobante en el período 0 del año siguiente que reabre esos saldos por tercero.
- Los reportes excluyen el comprobante CA cuando se pide «sin cierre» (estado de resultados del año, balance de prueba con la opción «Cierre anual» apagada).
- Pantallas nuevas en Configuración → Contabilidad: Tipos de comprobante, Numeraciones contables y Cierre contable (tabla de 13 filas).

Fuera de alcance: cierre fiscal (impuesto de renta diferido, provisión de renta automática), cierre de inventarios y reexpresión en moneda extranjera (DTB solo se crea como tipo).

## Capabilities

### New Capabilities
- `erp/tipos-comprobante`: catálogo editable de tipos y numeraciones contables, migración desde el enum y comprobante manual con tipo y numeración elegibles.
- `erp/cierre-anual`: cierre contable de resultados (período 13, comprobante CA), reapertura, traslado a resultados acumulados y cierre de cuentas por tercero.

### Modified Capabilities
<!-- Ninguna en `openspec/specs/`. Los períodos mensuales (cerrar/reabrir) no tienen spec todavía; este cambio solo agrega el año. -->

## Impact

- **Backend:**
  - `infrastructure/models/erp_nucleo.py`: `ERPTipoComprobanteCat`, `ERPNumeracionContable`; marca `maneja_tercero` en `ERPPlanCuenta` (en `erp.py`).
  - `infrastructure/models/erp.py`: `tipo_comprobante_id` y `numeracion_id` en `ERPComprobante`; nuevo índice único `(empresa_id, numero)` que reemplaza en la práctica a `uq_comprobante`.
  - `core/erp_motor.py`: `PREFIJOS` y `NATURALEZA_POR_EVENTO` por código de catálogo; `asentar` acepta `periodo_mes` explícito (para el 13 y el 0); `siguiente_numero` acepta `numeracion_id`.
  - `core/erp_cierre.py` (nuevo): cierre anual, reapertura, traslado y cierre por tercero.
  - `core/erp_semilla.py`: tipos, numeraciones, cuentas 3610/361005, 3710/371005 y reglas `CIERRE_ANUAL`.
  - `api/v1/endpoints/erp_contable.py`: rutas de tipos, numeraciones, comprobante manual v2 y cierre; `_saldos` con filtro de cierre.
  - `api/v1/endpoints/erp.py`: `POST /contabilidad/comprobantes` delega en el servicio; `/config/numeraciones` lee el catálogo.
  - `main.py`: tablas y columnas nuevas, siembra por empresa y relleno de `tipo_comprobante_id`.
- **Frontend:** `ERPContabilidad.tsx` (formulario del comprobante con tipo, numeración y tercero), `ERPConfig.tsx` (tipos, numeraciones, cierre) y textos de idioma.
- **Datos:** aditivo. El enum `tipocomprobante` y la columna `tipo` quedan deprecados, no se borran.
- **Dependencias:** `erp-tercero-en-asientos` (P1) para el tercero en las líneas y el cierre por tercero. Puede implementarse antes la parte de catálogo y cierre anual si P1 se retrasa (ver tasks §6).
