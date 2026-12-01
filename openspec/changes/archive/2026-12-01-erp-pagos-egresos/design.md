# Design

## Context

Motivación y alcance en `proposal.md`; requisitos en `specs/erp/`. Este documento fija el cómo.

Lo que ya existe y condiciona el enfoque (verificado en el código el 18 de noviembre de 2026):

- `ERPFacturaProveedor` guarda `proveedor_nombre` y `proveedor_nit` como texto, sin `tercero_id`, sin líneas, con un único total de `retenciones` y `saldo`. Las facturas que crea `POST /erp/cxp/facturas` quedan con `estado = BORRADOR` (el valor por omisión del modelo) aunque ya están contabilizadas.
- `POST /erp/pagos` sin `factura_cliente_id` crea un `ERPPago` `PROCESADO`, resta el monto del saldo con `max(0, …)` (un sobrepago queda en cero pero asienta el monto completo), asienta `PAGO_PROVEEDOR` (`proveedor` D, `banco` C) y no crea `ERPMovimientoBancario` ni toca `saldo_contable`. No bloquea la factura con `FOR UPDATE` y solo exige `get_current_user`.
- `core/erp_recibos.py` resolvió el mismo problema para ingresos: encabezado `ERPReciboCaja`, cada factura cruzada es un `ERPPago` con `recibo_id`, anticipos aplicados como `ERPPago` con `origen = ANTICIPO`, retenciones sugeridas con `erp_impuestos.calcular`, movimiento bancario, anulación con `erp_motor.reversar`, agrupamiento de históricos al arrancar e `identificacion_normalizada` para cruzar por NIT.
- `erp_motor.siguiente_numero` acepta prefijo explícito. `PREFIJOS` asigna `CE` a los comprobantes contables de tipo `EGRESO`; los recibos usan `RCJ` para no chocar con `RC`.
- `NATURALEZA_POR_EVENTO["PAGO_PROVEEDOR"]` = `proveedor` D, `banco` C, `caja` C, `descuento` C. La semilla ya tiene 133005, 220505, 236540/525/530, 236701, 236801 y las reglas de retención de `COMPRA_FACTURA`.
- El menú del ERP (`ERP_NAV_ITEMS` en `Sidebar.tsx`) no tiene sección de gastos; CxP vive en `section.cuentas`.
- El esquema se crea al arranque en `main.py` (`CREATE TABLE IF NOT EXISTS`, `ADD COLUMN IF NOT EXISTS`).

## Goals / Non-Goals

**Goals:**
- Que el comprobante de egreso sea la única puerta de salida de dinero a proveedores y gastos: `POST /erp/pagos` (tipo pago) pasa por el mismo servicio.
- Simetría con recibos de caja: mismo modelo de datos, mismas reglas de bloqueo, mismo patrón de anulación. Quien conoce uno conoce el otro.
- Cero imports de WMS, POS o reencauche en el código nuevo.

**Non-Goals:**
- Archivo plano de dispersión bancaria y pagos programados.
- Reescribir la factura de compra (eso es `erp-compras-documento-soporte`).

## Decisions

### 1. El egreso como encabezado y `ERPPago` como aplicación
Tabla nueva `erp_comprobantes_egreso`. `ERPPago` gana `egreso_id`. Cada factura de proveedor pagada en un egreso es un `ERPPago` con `tipo = PAGO`, `origen = EGRESO`; cada aplicación de anticipo a proveedor es un `ERPPago` con `tipo = PAGO`, `origen = ANTICIPO`, `egreso_id` del egreso del anticipo, sin cuenta bancaria y con su propio `comprobante_id`.
El saldo de la factura de proveedor se calcula con una función nueva `saldo_proveedor(fp)` = `neto_pagar` − pagos `PROCESADO` (y, cuando exista, ± notas de compra), igual que `erp_ventas.saldo_actual`.
*Alternativa descartada:* reutilizar `erp_recibos_caja` con un campo de dirección. Mezcla dos talonarios, dos permisos y dos naturalezas contables en una tabla, y cada consulta tendría que filtrar por dirección.

### 2. Esquema
- `erp_comprobantes_egreso`: `empresa_id`, `numero` (único por empresa), `tipo_egreso` (`PAGO_FACTURA`, `ANTICIPO`, `CUENTAS`), `tercero_id` (FK, obligatoria salvo históricos), copia de `proveedor_nombre` y `proveedor_nit`, `cuenta_bancaria_id`, `fecha`, `forma_pago`, `medio_pago`, `moneda`, `centro_costo_id`, `valor_bruto`, `total_retenciones`, `total_asumidas`, `valor_neto`, `saldo_por_aplicar`, `estado` (`APLICADO`, `POR_APLICAR`, `ANULADO`), `notas_adicionales`, `referencia`, `comprobante_id`, `movimiento_bancario_id`, `creado_por`, `anulado_motivo`, `anulado_por`, `anulado_en`, `historico`.
- `erp_egreso_lineas`: `egreso_id`, `cuenta_id`, `descripcion`, `cantidad`, `valor_unitario`, `impuesto_id` (IVA descontable, nulo si no aplica), `valor_impuesto`, `subtotal`, `centro_costo_id`.
- `erp_egreso_retenciones`: `egreso_id`, `tipo` (`RETEFUENTE`, `RETEIVA`, `RETEICA`), `concepto`, `base`, `porcentaje`, `valor`, `editada`, `asumida`.
- `erp_egreso_comentarios`: `egreso_id`, `usuario`, `texto`, `creado`.
- `erp_pagos.egreso_id` INTEGER REFERENCES `erp_comprobantes_egreso(id)`, índice `ix_epagos_egreso`.
- `erp_facturas_proveedor.tercero_id` INTEGER REFERENCES `erp_terceros(id)`, índice `ix_efp_tercero`.

`tipo_egreso` y `estado` en texto, no enum nativo (igual que recibos).

### 3. Consecutivo
Talonario `CEG` con `erp_motor.siguiente_numero(..., prefijo="CEG")`: `CEG-2026-000001`. El asiento sigue numerándose `CE-…` por su tipo `EGRESO`, igual que el recibo `RCJ` produce un asiento `RC`.

### 4. Contabilización
Gramática nueva o ampliada en `NATURALEZA_POR_EVENTO`:

| Evento | Tipo | Papeles |
|---|---|---|
| `PAGO_PROVEEDOR` (ampliado) | EGRESO | `proveedor` D, `banco` C, `caja` C, `descuento` C |
| `ANTICIPO_PROVEEDOR` | EGRESO | `anticipo` D, `banco` C, `caja` C, `retefuente` C, `reteiva` C, `reteica` C, `retencion_asumida` D |
| `OTRO_EGRESO` | EGRESO | `contrapartida` D (con `cuenta_id`), `iva_descontable` D, `banco` C, `caja` C, `retefuente` C, `reteiva` C, `reteica` C, `retencion_asumida` D |
| `APLICACION_ANTICIPO_PROVEEDOR` | DIARIO | `proveedor` D, `anticipo` C |

Cuentas en la semilla: `anticipo` → 133005; `retencion_asumida` → 531520 «Impuestos asumidos» (nueva, clase 5); retenciones → las de practicadas que defina `erp-impuestos-y-retenciones` (hoy 236540, 236701, 236801). `banco` toma la `cuenta_contable_id` de la cuenta bancaria, como en recibos.

Retención asumida: se acredita la retención al pasivo y se debita `retencion_asumida` por el mismo valor; el neto pagado al proveedor no se reduce. Ejemplo: honorarios 1.000.000 con ReteFuente 11 % asumida → D 511095 1.000.000, D 531520 110.000, C 236515 110.000, C banco 1.000.000.

Todas las líneas del asiento llevan `tercero_id` del egreso (depende de `erp-tercero-en-asientos`).

### 5. Validaciones y bloqueos
Orden de bloqueo: cuenta bancaria → facturas por `id` ascendente con `FOR UPDATE` → egreso del anticipo. Igual que recibos, para no cruzarse en un interbloqueo.
- Monto por factura > 0 y ≤ `saldo_proveedor`. Facturas en la misma moneda del egreso y del mismo tercero (por `tercero_id` o, si es nulo, por NIT normalizado).
- Facturas `ANULADA` o `PAGADA` no aparecen; `BORRADOR` sí aparece si tiene comprobante contable (corrige el estado heredado; ver §9).
- Período abierto en la fecha (`erp_motor.exigir_periodo_abierto`).
- Neto > 0. Líneas de cuentas solo con cuentas `acepta_movimientos`.
- Saldo de la cuenta bancaria: no se bloquea un egreso que deja el saldo negativo, pero la respuesta trae `advertencias` y el frontend pide confirmación. Bloquearlo impediría registrar sobregiros reales.

### 6. Anulación
`anular(egreso_id, motivo)`: motivo obligatorio; `erp_motor.reversar` del asiento; `ERPPago` → `ANULADO`; saldo y estado de cada factura recalculados; movimiento bancario contrario y `saldo_contable` restaurado. Se rechaza si el anticipo tiene aplicaciones vigentes, o si la fecha del egreso cae en período cerrado (en ese caso la reversión iría al período abierto actual: misma regla que recibos).

### 7. Anticipos a proveedores
- `saldo_por_legalizar(tercero_id)` por moneda = suma de `saldo_por_aplicar` de sus anticipos `POR_APLICAR`.
- `aplicar_anticipo(fp, egreso_id, monto)`: monto ≤ saldo del anticipo y ≤ saldo de la factura; asiento `APLICACION_ANTICIPO_PROVEEDOR`; `ERPPago` origen `ANTICIPO`; recalcula `saldo_por_aplicar` y estado del anticipo.
- Las retenciones practicadas al anticipo se informan en la factura (como `retenciones_anticipo` en ventas), para no volver a practicarlas al causar.

### 8. API
Router `/erp/gastos/pagos`:
- `GET ""` listado con filtros (identificación, proveedor, fecha desde/hasta, cuenta, tipo, estado, monto mín/máx), paginado, orden fecha y número desc.
- `GET /{id}`, `POST ""`, `POST /{id}/anular`, `POST /{id}/comentarios`, `GET /{id}/pdf`.
- `GET /facturas-por-pagar?tercero_id=&moneda=`, `GET /saldo-por-legalizar?tercero_id=`, `GET /retenciones/sugerida`, `GET /cuentas-contables`, `GET /permisos`.
- `POST /erp/cxp/facturas/{id}/anticipos` y `POST /erp/cxp/facturas/{id}/anticipos/{pago_id}/desaplicar`.

Permisos: ver con `fin_pagos` o `fin_tesoreria`; crear con `fin_pagos`; anular con `fin_anular`.

### 9. Datos existentes
Al arrancar, idempotente:
1. `tercero_id` de `erp_facturas_proveedor` por NIT normalizado (con y sin DV) contra `erp_terceros` de la misma empresa. Las que no cruzan quedan nulas y el listado de facturas por pagar las encuentra por NIT.
2. Las facturas de proveedor en `BORRADOR` que tienen asiento `COMPRA_FACTURA` contabilizado pasan a `EMITIDA`, `PARCIALMENTE_PAGADA` o `PAGADA` según su saldo.
3. Cada `ERPPago` `tipo = PAGO` sin `egreso_id` gana un egreso `historico` con su número original, sin consumir consecutivo, sin asiento nuevo ni movimiento bancario.

### 10. `POST /erp/pagos`
Tipo `PAGO` con `factura_proveedor_id` arma un `EgresoEntrada` de una línea y llama `erp_egresos.crear`. Exige `fin_pagos`. Sin factura responde 422 indicando usar `/erp/gastos/pagos`.

## Risks / Trade-offs

- [Integraciones que esperan el truncado silencioso del sobrepago] → ahora reciben 422. Se anota en la nota de despliegue.
- [Facturas sin tercero ni NIT] → no aparecen para pagar por egreso hasta que se les asigne tercero. El detalle de la factura en CxP ofrece «Asignar tercero».
- [Retenciones en facturas antiguas con un solo total] → el egreso las muestra como un total, sin desglose.

## Migration Plan

Despliegue aditivo. Rollback: el código anterior ignora las columnas y tablas nuevas; los pagos creados como egreso siguen siendo `ERPPago` válidos para el saldo de la factura.

## Notas de implementación (29 de noviembre de 2026)

- **Cuentas de los ejemplos.** Los escenarios se escribieron con la 511035 y la 236525 para honorarios; se corrigieron a la 511095 (gasto) y la 236515 (retención practicada de «Honorarios»), que son las de la semilla vigente tras la corrección de la 2365 en `erp-impuestos-y-retenciones`.
- **Sobregiro.** Sin `confirmar_sobregiro`, el egreso que deja la cuenta en negativo responde 409 con `requiere_confirmacion` y el saldo resultante, sin escribir nada; con la confirmación se guarda y la respuesta trae `advertencias`. `POST /erp/pagos` confirma solo (una integración no puede confirmar en pantalla).
- **Orden de bloqueo.** En todo el módulo: egreso → cuenta bancaria → facturas por id. `crear` no bloquea egresos, así que conserva el orden de §5 (cuenta → facturas).
- **Retención asumida.** Exige la configuración avanzada `tributacion_retenciones_asumidas` (la que habilita la casilla en P3); sin ella el servidor rechaza con 422. Una regla bloqueada (p. ej., sin UVT del año) sin porcentaje ni valor digitado también se rechaza con su motivo.
- **Factura de proveedor contabilizada.** La factura no guarda aún `comprobante_id`: el asiento `COMPRA_FACTURA` se reconoce por evento, empresa y referencia (el número del proveedor). Así se decide si una factura en `BORRADOR` admite pagos y cuáles corrige el arranque.
- **Detalle de la factura de proveedor.** No existía: se agregó `GET /erp/cxp/facturas/{id}` (pagos con su egreso, retenciones del anticipo, anticipos por aplicar) en `erp_egresos.py`, junto a aplicar y desaplicar.
- **CxP en el frontend.** El diálogo «Registrar Pago» de `ERPCxP.tsx` no enviaba `tipo` ni `numero` (la API lo rechazaba); se reemplazó por el paso a Gastos · Pagos. `PagoResponse` gana `egreso_id`.
