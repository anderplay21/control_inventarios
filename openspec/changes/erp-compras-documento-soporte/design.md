# Design

## Context

Motivación y alcance en `proposal.md`; requisitos en `specs/erp/`. Este documento fija el cómo.

Lo que ya existe y condiciona el enfoque (verificado en el código el 18 de noviembre de 2026):

- `ERPFacturaProveedor`: `numero_proveedor`, `proveedor_nombre`, `proveedor_nit`, `subtotal`, `total_impuestos`, `retenciones` (un solo total), `total`, `neto_pagar`, `saldo`, `estado` (queda en `BORRADOR` al crearse), `orden_compra_id`, `centro_costo_id`. Sin líneas, sin CUFE, sin unicidad de número por proveedor. `erp-pagos-egresos` le agrega `tercero_id`.
- `POST /erp/cxp/facturas` asienta `COMPRA_FACTURA` con `por_facturar`, `gasto`, `iva_descontable`, `retefuente` (todas las retenciones) y `proveedor`. Si recibe `recepcion_wms_id`, importa `WMSRecepcion` y `wms_contable.valor_por_facturar` dentro de la función para saldar la 220510 «Mercancía recibida por facturar».
- `NATURALEZA_POR_EVENTO["COMPRA_FACTURA"]` ya tiene `gasto`, `inventario`, `iva_descontable`, `proveedor`, `retefuente`, `reteica`, `reteiva` y `por_facturar`, y la semilla sus reglas (220505, 143505, 240810, 236540, 236801, 236701). `erp_motor.Linea` acepta `cuenta_id` directo, que no busca regla.
- `ERPOrdenCompra` y `ERPLineaOrdenCompra` existen (con `cuenta_id`, `impuesto_id`, `cantidad_recibida`), con proveedor en texto.
- `ERPResolucionFacturacion.tipo_documento` es texto (`FACTURA_VENTA`, `POS`, `NOTA_CREDITO`, `NOTA_DEBITO`); `facturacion_dian.tomar_numero` numera con `UPDATE … RETURNING` dentro del rango y la vigencia, y `codigo_unico` calcula CUFE/CUDE con SHA-384. No se genera XML ni se transmite.
- `ERPLineaFacturaCliente.item_id` está reservado sin FK porque el ERP no tiene catálogo de ítems.
- No hay ninguna librería XML en uso en el backend.

## Goals / Non-Goals

**Goals:**
- Que cada peso de una compra quede en la cuenta, el centro de costo y la retención correctos, línea por línea.
- Que el documento soporte salga numerado y con CUDS, listo para transmitir cuando haya proveedor tecnológico.
- Que importar un XML ahorre la digitación sin contabilizar nada que el usuario no revisó.
- Compatibilidad: `POST /erp/cxp/facturas` sigue funcionando.

**Non-Goals:**
- Transmisión a la DIAN, eventos RADIAN y descarga automática de XML.
- Catálogo de ítems y costo promedio en el ERP.

## Decisions

### 1. Líneas de factura de compra
Tabla nueva `erp_lineas_factura_proveedor`: `factura_id`, `tipo_linea` (`CUENTA`, `INVENTARIO`, `RECEPCION`), `cuenta_id` (obligatoria en `CUENTA`; en `INVENTARIO` toma la regla `inventario` si va vacía), `referencia` e `item_id` (sin FK, como en ventas), `bodega` (texto), `recepcion_ref` (id de la recepción, sin FK), `descripcion`, `cantidad`, `precio_unitario`, `descuento_pct`, `impuesto_id`, `subtotal`, `valor_impuesto`, `total`, `concepto_retencion`, `centro_costo_id`, `orden_compra_linea_id`.
Las retenciones del documento van en `erp_retenciones_factura_proveedor` (`factura_id`, `tipo`, `concepto`, `base`, `porcentaje`, `valor`, `editada`, `asumida`), calculadas sobre la suma de bases por concepto con `erp_impuestos.liquidar_documento`. La columna `retenciones` del encabezado se conserva como total.
*Alternativa descartada:* retención por línea. La base mínima en UVT se mide sobre el documento por concepto, no por línea; calcularla por línea dejaría sin retener compras que sí la superan.

### 2. Columnas nuevas en `erp_facturas_proveedor`
`tipo_documento` (`FACTURA`, `DOCUMENTO_SOPORTE`), `cufe` (único por empresa cuando no es nulo), `origen` (`MANUAL`, `XML`, `API`), `fecha_recepcion`, `comprobante_id`, `notas`, `anulada_motivo`, `anulada_por`, `anulada_en`, `numero_interno` (consecutivo `FC-AAAA-NNNNNN` para referencia interna) y `resolucion_id` (solo documento soporte).
Índice único parcial `uq_efp_proveedor_numero (empresa_id, tercero_id, numero_proveedor) WHERE estado <> 'ANULADA'`.

### 3. Contabilización por línea
`COMPRA_FACTURA` se arma con una `Linea` por línea de la factura:
- `CUENTA`: papel `gasto` con `cuenta_id` de la línea y `centro_costo_id` de la línea.
- `INVENTARIO`: papel `inventario` (regla o `cuenta_id`).
- `RECEPCION`: papel `por_facturar` por el valor que dejó la recepción; la diferencia de precio va a `gasto` con la cuenta de la línea. El valor por facturar se obtiene por una interfaz `ProveedorRecepciones` registrada por el módulo WMS al arrancar; con `MODULOS_SERVIDOR=erp` no hay proveedor registrado y el tipo `RECEPCION` no se ofrece. Así `erp_compras.py` no importa WMS.
- IVA por impuesto: `iva_descontable` con la cuenta del impuesto (de `erp-impuestos-y-retenciones`, cuenta de compras).
- Retenciones: `retefuente`, `reteiva`, `reteica` al crédito con `retencion_id` = la regla del concepto. El motor toma la cuenta practicada de esa regla (nivel tributario de `resolver_cuenta`, `erp-impuestos-y-retenciones` design §4). Las asumidas llevan además `retencion_asumida` al débito.
- `proveedor` al crédito por el neto (total − retenciones no asumidas).
Todas con `tercero_id`.

### 4. Saldo de la factura
`saldo_proveedor(fp)` (de `erp-pagos-egresos`) se amplía: `neto_pagar` − pagos `PROCESADO` − notas crédito vigentes + notas débito vigentes. Si `erp-pagos-egresos` no está implementado, la función se crea acá.

### 5. Notas de compra
Tabla `erp_notas_compra`: `empresa_id`, `tipo` (`CREDITO`, `DEBITO`), `factura_id`, `numero_proveedor`, `concepto` (`DEVOLUCION`, `DESCUENTO`, `AJUSTE_PRECIO`, `OTRO`), `fecha`, totales, `estado`, `comprobante_id`, `cufe`; líneas en `erp_lineas_nota_compra` con la misma forma que las de la factura y `linea_factura_id` de origen.
Eventos nuevos:

| Evento | Papeles |
|---|---|
| `COMPRA_NOTA_CREDITO` | `proveedor` D, `gasto` C, `inventario` C, `iva_descontable` C, `retefuente` D, `reteiva` D, `reteica` D |
| `COMPRA_NOTA_DEBITO` | igual a `COMPRA_FACTURA` |

Una nota crédito no puede dejar el saldo de la factura negativo; si la factura ya está pagada, el exceso queda como saldo a favor del proveedor (anticipo `POR_APLICAR` de `erp-pagos-egresos` sin movimiento bancario) — si ese cambio no existe aún, se rechaza.

### 6. Documento soporte
- Es una `ERPFacturaProveedor` con `tipo_documento = DOCUMENTO_SOPORTE`: así lo pagan los egresos y lo ven los reportes de CxP sin casos especiales.
- El número sale de `facturacion_dian.tomar_numero` con una resolución `DOCUMENTO_SOPORTE`; `numero_proveedor` = ese número.
- Se exige que el tercero tenga marcada la responsabilidad de no obligado a facturar (`R-99-PN` o regla equivalente en `responsabilidades`) o que el usuario lo confirme explícitamente; un tercero responsable de IVA que factura electrónicamente se rechaza.
- `codigo_unico` gana el modo CUDS: misma estructura del anexo técnico del documento soporte con el PIN del software. Se valida contra el ejemplo del anexo antes de cerrar la tarea; si no hay ejemplo disponible, queda marcado como pendiente de validación en el código.
- Estado DIAN `POR_TRANSMITIR`. Una interfaz `TransmisorDIAN.transmitir(documento)` queda declarada sin implementación.
- Evento `COMPRA_DOCUMENTO_SOPORTE` = misma gramática de `COMPRA_FACTURA`.
- Nota de ajuste: `erp_notas_compra` con `tipo = AJUSTE_DS`, numerada con resolución `NOTA_AJUSTE_DS`, CUDS y evento `COMPRA_NOTA_AJUSTE_DS` (gramática de la nota crédito). Exige documento soporte asociado y motivo.

### 7. Importación de XML
- Entrada: archivo `.xml` o `.zip` (máx. 5 MB; dentro del ZIP solo se lee el primer `.xml`). Se parsea con `defusedxml.ElementTree` para impedir XXE y bombas de entidades.
- Si la raíz es `AttachedDocument`, se extrae el `Invoice` de `cac:Attachment/cac:ExternalReference/cbc:Description` (CDATA). Si la raíz es `Invoice`, se usa directo. Otro tipo se rechaza.
- Campos: `cbc:UUID` (CUFE), `cbc:ID`, `cbc:IssueDate`, `cbc:DueDate`, `cac:AccountingSupplierParty//cbc:CompanyID` (+ `schemeID` = DV), nombre, `cac:AccountingCustomerParty//cbc:CompanyID`, `cbc:DocumentCurrencyCode`, cada `cac:InvoiceLine` (cantidad, `cbc:LineExtensionAmount`, descripción, código estándar del ítem, `cac:TaxTotal`), `cac:WithholdingTaxTotal` y `cac:LegalMonetaryTotal/cbc:PayableAmount`.
- Validaciones: el NIT del adquiriente es el de la empresa; el CUFE no existe ya en la empresa; la suma de líneas e impuestos cuadra con el total (tolerancia 1 peso por redondeo).
- El proveedor se busca por NIT; si no existe, se propone crearlo con los datos del XML.
- Mapeo: tabla `erp_compras_mapeo (empresa_id, tercero_id, clave, tipo_linea, cuenta_id, centro_costo_id)` donde `clave` es el código del ítem del proveedor o la descripción normalizada. Se propone la cuenta guardada; al confirmar, se actualiza.
- Dos pasos: `POST /importar-xml/previsualizar` devuelve la propuesta sin escribir nada; `POST /importar-xml/confirmar` recibe la propuesta revisada y crea la factura con `origen = XML`. El XML original se guarda como adjunto.

### 8. API
- `/erp/gastos/facturas-compra`: `GET` (filtros: proveedor, identificación, número, fechas, estado, vencidas, centro de costo), `GET /{id}`, `POST`, `POST /{id}/anular`, `POST /{id}/notas`, `GET /{id}/pdf`, `GET /ordenes/{oc_id}/pendiente`.
- `/erp/gastos/documentos-soporte`: `GET`, `GET /{id}`, `POST`, `POST /{id}/nota-ajuste`, `GET /{id}/pdf`.
- `/erp/gastos/importar-xml/previsualizar` y `/confirmar`.
- `POST /erp/cxp/facturas` sigue aceptando el cuerpo anterior y lo convierte en una factura de una línea `CUENTA` con la cuenta de la regla `gasto` (o una línea `RECEPCION`).
Permisos: crear y anular con `fin_cxp` (clave nueva, sembrada a los perfiles que hoy tienen `fin_pagos`), ver con `fin_cxp` o `fin_contabilidad`.

### 9. Datos existentes
Al arrancar, idempotente: cada factura de proveedor sin líneas gana una línea `CUENTA` por su subtotal con la cuenta del débito de su asiento (o la regla `gasto`), y una retención `RETEFUENTE` por su total de `retenciones` si es mayor que cero. No se recontabiliza nada.

## Risks / Trade-offs

- [Formato de XML de proveedores tecnológicos con variaciones] → se prueban al menos tres ejemplos reales distintos; un campo que no se encuentra se reporta en la previsualización en vez de fallar.
- [CUDS sin validar contra el anexo] → el documento queda `POR_TRANSMITIR`; un CUDS errado se corrige antes de transmitir, no afecta la contabilidad.
- [Unicidad de número por proveedor con datos viejos duplicados] → el índice se crea `WHERE estado <> 'ANULADA'`; si hay duplicados vigentes el arranque los lista en el log y crea el índice al resolverse.

## Migration Plan

Aditivo. Rollback: el código anterior ignora las tablas nuevas; las facturas siguen teniendo encabezado completo y saldo.
