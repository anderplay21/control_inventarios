# Design

## Context

Motivación y alcance en `proposal.md`; requisitos en `specs/erp/`. Este documento fija el cómo.

Lo que ya existe y condiciona el enfoque (verificado en el código el 18 de noviembre de 2026 y actualizado el 29 de noviembre, con P1 a P4 implementados):

- `ERPFacturaProveedor`: `numero_proveedor`, `proveedor_nombre`, `proveedor_nit`, `subtotal`, `total_impuestos`, `retenciones` (un solo total), `total`, `neto_pagar`, `saldo`, `estado`, `orden_compra_id`, `centro_costo_id` y `tercero_id`. Sin líneas, sin CUFE, sin `comprobante_id`, sin unicidad de número por proveedor. Desde `erp-pagos-egresos` (P4): `tercero_id` existe con índice `ix_efp_tercero`, se rellena por NIT al arrancar, y `POST /erp/cxp/facturas` lo resuelve (por id o por NIT con `erp_terceros_lineas.tercero_proveedor`) y deja la factura `EMITIDA`.
- `POST /erp/cxp/facturas` asienta `COMPRA_FACTURA` con `por_facturar`, `gasto`, `iva_descontable`, `retefuente` (todas las retenciones) y `proveedor`. Si recibe `recepcion_wms_id`, importa `WMSRecepcion` y `wms_contable.valor_por_facturar` dentro de la función para saldar la 220510 «Mercancía recibida por facturar».
- P4 dejó en `core/erp_egresos.py` `saldo_proveedor(fp)` (neto − pagos `PROCESADO`), `tercero_de_factura`, `facturas_por_pagar` y los anticipos a proveedor. Como la factura no guarda su asiento, P4 lo reconoce por evento `COMPRA_FACTURA` + empresa + referencia = `numero_proveedor` (`_asiento_de_compra`), para saber si una factura en `BORRADOR` ya está contabilizada.
- P3 dejó en `core/erp_impuestos.py` `distribuir_impuestos_compra` (IVA descontable en su línea y el no descontable al costo), `lineas_retencion` (practicada y asumida), `papel_impuesto` (IVA vs. INC/ICUI/ICL) y `asumidas_habilitadas`. En `erp_motor.CUENTA_TRIBUTARIA` reservó los nombres `COMPRA_NOTA` (cuenta de devoluciones en compras) y `DOCUMENTO_SOPORTE` (cuenta de compras).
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
- Impuestos por línea con `erp_impuestos.distribuir_impuestos_compra`: el descontable va en su línea (`iva_descontable` o `impuesto_descontable`) con `impuesto_id` y base, y el motor toma la cuenta de compras del impuesto; el no descontable se suma al gasto o inventario de la línea.
- Retenciones: `retefuente`, `reteiva`, `reteica` al crédito con `retencion_id` = la regla del concepto. El motor toma la cuenta practicada de esa regla (nivel tributario de `resolver_cuenta`, `erp-impuestos-y-retenciones` design §4). Las asumidas llevan además `retencion_asumida` al débito (se arman con `erp_impuestos.lineas_retencion`) y exigen la configuración `tributacion_retenciones_asumidas`, igual que en los egresos.
- `proveedor` al crédito por el neto (total − retenciones no asumidas).
Todas con `tercero_id`.

### 4. Saldo de la factura
`erp_egresos.saldo_proveedor(fp)` se amplía en su lugar: `neto_pagar` − pagos `PROCESADO` − notas crédito vigentes + notas débito vigentes. Los egresos y la aplicación de anticipos la usan tal cual, así que respetan las notas sin cambios.

La factura gana `comprobante_id` (§2). `erp_egresos._asiento_de_compra` (el reconocimiento por referencia que dejó P4) pasa a mirar primero `comprobante_id` y solo cae a la referencia en las facturas antiguas; la conversión del arranque (§9) llena `comprobante_id` cuando encuentra el asiento por referencia.

### 5. Notas de compra
Tabla `erp_notas_compra`: `empresa_id`, `tipo` (`CREDITO`, `DEBITO`), `factura_id`, `numero_proveedor`, `concepto` (`DEVOLUCION`, `DESCUENTO`, `AJUSTE_PRECIO`, `OTRO`), `fecha`, totales, `estado`, `comprobante_id`, `cufe`; líneas en `erp_lineas_nota_compra` con la misma forma que las de la factura y `linea_factura_id` de origen.
Eventos nuevos:

| Evento | Papeles |
|---|---|
| `COMPRA_NOTA_CREDITO` | `proveedor` D, `gasto` C, `inventario` C, `iva_descontable` C, `retefuente` D, `reteiva` D, `reteica` D |
| `COMPRA_NOTA_DEBITO` | igual a `COMPRA_FACTURA` |

Una nota crédito no puede dejar el saldo de la factura negativo; si la factura ya está pagada, el exceso queda como saldo a favor del proveedor: un `ERPComprobanteEgreso` de tipo `ANTICIPO` en `POR_APLICAR`, `historico = false`, sin cuenta bancaria ni movimiento, con el número de la nota como referencia. Se aplica a otras facturas con `erp_egresos.aplicar_anticipo`.

### 6. Documento soporte
- Es una `ERPFacturaProveedor` con `tipo_documento = DOCUMENTO_SOPORTE`: así lo pagan los egresos y lo ven los reportes de CxP sin casos especiales.
- El número sale de `facturacion_dian.tomar_numero` con una resolución `DOCUMENTO_SOPORTE`; `numero_proveedor` = ese número.
- Se exige que el tercero tenga marcada la responsabilidad de no obligado a facturar (`R-99-PN` o regla equivalente en `responsabilidades`) o que el usuario lo confirme explícitamente; un tercero responsable de IVA que factura electrónicamente se rechaza.
- `codigo_unico` gana el modo CUDS: misma estructura del anexo técnico del documento soporte con el PIN del software. Se valida contra el ejemplo del anexo antes de cerrar la tarea; si no hay ejemplo disponible, queda marcado como pendiente de validación en el código.
- Estado DIAN `POR_TRANSMITIR`. Una interfaz `TransmisorDIAN.transmitir(documento)` queda declarada sin implementación.
- Evento `COMPRA_DOCUMENTO_SOPORTE` = misma gramática de `COMPRA_FACTURA`.
- **Nombres de eventos en el motor.** Los nombres reservados por P3 (`COMPRA_NOTA`, `DOCUMENTO_SOPORTE`) se reemplazan por los de este cambio en `EVENTOS_RETENCION_PRACTICADA` y `CUENTA_TRIBUTARIA`: `COMPRA_NOTA_CREDITO` y `COMPRA_NOTA_AJUSTE_DS` usan la cuenta de devoluciones en compras del impuesto; `COMPRA_NOTA_DEBITO` y `COMPRA_DOCUMENTO_SOPORTE`, la de compras. Ningún asiento existente usa los nombres reservados.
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
Al arrancar, idempotente: cada factura de proveedor sin líneas gana una línea `CUENTA` por su subtotal con la cuenta del débito de su asiento (o la regla `gasto`), una retención `RETEFUENTE` por su total de `retenciones` si es mayor que cero, y `comprobante_id` si su asiento se encuentra por referencia. No se recontabiliza nada. El tercero ya lo rellenó P4.

## Risks / Trade-offs

- [Formato de XML de proveedores tecnológicos con variaciones] → se prueban al menos tres ejemplos reales distintos; un campo que no se encuentra se reporta en la previsualización en vez de fallar.
- [CUDS sin validar contra el anexo] → el documento queda `POR_TRANSMITIR`; un CUDS errado se corrige antes de transmitir, no afecta la contabilidad.
- [Unicidad de número por proveedor con datos viejos duplicados] → el índice se crea `WHERE estado <> 'ANULADA'`; si hay duplicados vigentes el arranque los lista en el log y crea el índice al resolverse.

## Migration Plan

Aditivo. Rollback: el código anterior ignora las tablas nuevas; las facturas siguen teniendo encabezado completo y saldo.

## Notas de implementación (29 de noviembre de 2026)

- **Agente de ReteIVA y ReteICA.** La empresa no tenía cómo decir que es agente de esas retenciones. `erp_empresas` gana `agente_reteiva` y `agente_reteica` (en falso por omisión): solo con ellos la factura sugiere ReteIVA (15 % sobre el IVA) y ReteICA (concepto «General»). Siempre se pueden agregar a mano. La ReteFuente se sugiere por el concepto de cada línea, sobre la suma de las bases del documento.
- **Saldo a favor de una nota crédito.** Lo que la nota excede del saldo de una factura ya pagada se lleva a la 133005 (papel nuevo `anticipo` en `COMPRA_NOTA_CREDITO` y `COMPRA_NOTA_AJUSTE_DS`) y queda como `ERPComprobanteEgreso` ANTICIPO `POR_APLICAR` sin banco. Así, aplicarlo después con `erp_egresos.aplicar_anticipo` (D 220505 / C 133005) cuadra. La nota guarda `valor_aplicado` (lo que toca el saldo de la factura) y `saldo_a_favor_egreso_id`.
- **Documento soporte.** El CUDS se guarda en `cufe`. Columnas adicionales en la factura de proveedor: `estado_dian`, `forma_pago`, `medio_pago` y `no_obligado_confirmado_por`. Un tercero es responsable de IVA si su `regimen` es `RESPONSABLE_IVA` o tiene la responsabilidad `O-48` (se rechaza). Está marcado como no obligado si su `regimen` es `NO_RESPONSABLE` o tiene `R-99-PN`. Sin marca, el servidor responde 409 con `requiere_confirmacion`. El PIN del software es la `clave_tecnica` de la resolución.
- **CUDS sin validar.** `facturacion_dian.codigo_unico_ds` arma la cadena del anexo del documento soporte, pero no se ha comprobado contra el ejemplo publicado (queda indicado en el código y en la prueba unitaria). Hay que validarlo antes de transmitir.
- **Recepciones.** `core/wms_recepciones_erp.py` implementa `ProveedorRecepciones`; `main.lifespan` lo registra solo si WMS está cargado. Las notas sobre líneas de recepción se contabilizan contra inventario.
- **Nombres reservados por P3.** `COMPRA_NOTA` y `DOCUMENTO_SOPORTE` se reemplazaron en el motor por los cuatro eventos de este cambio.
- **XML.** El XML viaja en base64 de la previsualización a la confirmación, y el servidor lo vuelve a leer: no confía en los valores de la pantalla. Si `cantidad × precio` no da exacto el valor de la línea (descuentos de línea), la línea se registra como una unidad por su valor y la cantidad queda en la descripción. Si la tarifa está en el catálogo, la línea queda ligada a ese impuesto y conserva el valor exacto del XML cuando difiere por redondeo, hasta un peso. Pasa en la práctica: Camisería Europea factura 58.739,50 × 19 % como 11.160,50, no 11.160,51. Si la tarifa no está en el catálogo, el impuesto va por valor. Las pruebas usan XML sintéticos y tres XML reales anonimizados (`tests/integration/datos/xml_compras/`), de proveedores tecnológicos distintos. Son Camisería Europea (Taxxa), Novaventa (Carvajal: IVA del 19 % y del 5 %, cantidades de 2) y Credifactory (Siigo: sin impuestos). Los tres son AttachedDocument con firma y con la respuesta de la DIAN. Los códigos de ítem de relleno («0», «NA») no identifican el ítem: en ese caso la línea se reconoce por la descripción, porque Novaventa manda «0» en el cargo por manejo.
- **Apoyo del formulario.** El router de compras expone sus propios `/proveedores`, `/cuentas-contables`, `/retenciones/conceptos`, `/ordenes` y `/retenciones/sugeridas`, para que un perfil con solo `fin_cxp` no dependa de los de Pagos (`fin_pagos`).
- **Factura en estado inicial.** `POST /erp/cxp/facturas` delega en el servicio nuevo y responde 409 si el número ya existe para el proveedor. La factura y el documento soporte quedan `EMITIDA` («Por pagar») con `comprobante_id`.
