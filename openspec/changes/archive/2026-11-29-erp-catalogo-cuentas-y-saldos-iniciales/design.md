# Design

## Context

Motivación en `proposal.md`; requisitos en `specs/erp/`.

Lo que ya existe (verificado el 18 de noviembre de 2026):

- **Semilla.** `erp_semilla.PUC` es una lista de tuplas `(código, nombre, tipo, naturaleza, mueve)` con unas 136 cuentas.
  - `sembrar_empresa` deduce el padre quitando dígitos, no pisa lo existente y siembra `REGLAS` por evento y papel.
  - Patrimonio tiene 3105, 3605/360505 y 370505. No hay cuenta de ajustes por saldos iniciales.
- **Resolución de cuentas.** `erp_motor.Linea` ya tiene `cuenta_id` explícito y `condicion`. `cuenta_para` resuelve la regla específica o la general y memoriza el resultado por sesión en `db.info["erp_reglas"]`.
- **Lo que no guarda el comprobante.** `ERPComprobante` no guarda el evento y `ERPComprobanteLinea` no guarda el papel. Sin eso no hay forma de saber, después de asentar, qué papel cumplía cada línea.
- **Períodos.** `ERPPeriodo` tiene `mes` 0 y 13 previstos en el comentario, pero `periodo_de` solo crea meses 1 a 12 según la fecha.
- **Terceros.** `ERPTercero.cuenta_cxc_id` y `cuenta_cxp_id` existen sin uso.
- **Dependencias.** `openpyxl==3.1.5` ya es dependencia.
- **Aislamiento del ERP.** El ERP no importa módulos de WMS ni de POS. `wms_contable.py` es el puente y vive del lado de WMS.

## Goals / Non-Goals

**Goals:**
- Que una empresa migre su catálogo y sus saldos sin escribir SQL.
- Que cambiar una cuenta por defecto o una cuenta propia no obligue a anular documentos en periodos abiertos.
- Que la recontabilización sea segura: con vista previa, solo en periodos abiertos y con auditoría.

**Non-Goals:**
- Recontabilizar periodos cerrados.
- Reconstruir el asiento desde el documento de origen: solo se reasignan las cuentas, no los importes.
- Un catálogo de ítems propio del ERP.

## Decisions

### 1. PUC como archivo de datos
`core/datos/puc_colombia.csv`, con las columnas `codigo;nombre;naturaleza` (separador `;` porque los nombres llevan comas). `naturaleza` solo se llena en las cuentas correctoras que invierten la de su clase: depreciación, amortización y agotamiento acumulados, provisiones, devoluciones en ventas (4175, 4275), devoluciones en compras (6225), pérdida del ejercicio y pérdidas acumuladas (3610, 3710). Ajuste de implementación: antes era `nivel_minimo`, que no hacía falta porque todo el archivo es el nivel completo.
La lista `PUC` actual se conserva como nivel **operativo**: son las subcuentas con las que se opera. El archivo agrega las clases, los grupos y las cuentas de 4 dígitos del Decreto 2650.
El tipo y la naturaleza se deducen de la clase:

| Clase | Tipo | Naturaleza |
|---|---|---|
| 1 | Activo | Débito |
| 2 | Pasivo | Crédito |
| 3 | Patrimonio | Crédito |
| 4 | Ingreso | Crédito |
| 5, 6 y 7 | Egreso | Débito |
| 8 | Orden deudoras | Débito (crédito en los grupos 84–86 «por contra») |
| 9 | Orden acreedoras | Crédito (débito en los grupos 94–96 «por contra») |

Las cuentas de 4 dígitos del archivo se crean con `acepta_movimientos=false`. La empresa abre las subcuentas que necesite.
`sembrar_empresa(db, empresa_id, nivel="operativo"|"completo")` y `POST /contabilidad/sembrar?nivel=`.
*Alternativa descartada:* llevar todo el PUC en tuplas de Python. Son unas 600 filas que el contador querrá revisar en una hoja.

### 2. Importación en dos pasos
- `POST /contabilidad/catalogo/importar?modo=previa` recibe el archivo y devuelve las filas con su acción (`CREAR`, `ACTUALIZAR_NOMBRE` o `SIN_CAMBIO`) y sus errores. No escribe nada.
- `modo=aplicar` repite la validación y aplica todo en una sola transacción, o nada.
- Columnas: `codigo`, `nombre`, y como opcionales `tipo`, `naturaleza`, `acepta_movimientos` y `exige_tercero`.

Reglas de validación:
- El código es solo dígitos.
- El padre está a lo sumo dos dígitos arriba (`erp_catalogo.padre_requerido`): la 41359505 exige la 413595, aunque exista la 41. Es la misma regla de `POST /contabilidad/cuentas`, que ahora deduce el padre, el nivel, el tipo y la naturaleza del código. La edición (`PUT /contabilidad/cuentas/{id}`) no permite pasar a agrupadora una cuenta con movimientos.
- Un código no se repite dentro del archivo.
- El padre debe existir en el plan o en el mismo archivo.
- Una cuenta con movimientos no puede pasar a agrupadora.
- Las cuentas que no vienen en el archivo no se borran: importar no es sincronizar.

### 3. Saldos iniciales
- El modelo no tiene tabla nueva: la carga es un `ERPComprobante` con `tipo=APERTURA`, `evento="SALDOS_INICIALES"` y `referencia="SI-{fecha_corte}"`, de modo que hay uno vigente por empresa.
- `POST /contabilidad/saldos-iniciales?modo=previa|aplicar` recibe `{fecha_corte, lineas:[{cuenta_codigo|cuenta_id, tercero_id|tercero_identificacion, centro_costo_id, debito, credito}]}` o un archivo con esas columnas.
- La fecha de corte es el último día antes de empezar a operar, por ejemplo el 31 de diciembre de 2025. El comprobante va en el período de esa fecha, que se crea si hace falta.
- Si la carga descuadra, se agrega una línea con el papel `ajuste_saldos_iniciales` (regla del evento `SALDOS_INICIALES`) y la previa devuelve una advertencia con el monto.
- Al aplicar, el período de corte queda `CERRADO` con el motivo «saldos iniciales».
- **Recarga**: se permite si no existen comprobantes `CONTABILIZADO` posteriores a la fecha de corte, salvo los de apertura. La recarga reversa el SI vigente y crea uno nuevo, reabriendo y cerrando el período de forma automática, con la auditoría de ambas cosas.
- **Ajustes de implementación:**
  - El contrario del SI anterior se asienta en la fecha de **su** corte, no hoy. `erp_motor.reversar` lo pondría en el período actual y movería los saldos de apertura hacia el presente.
  - Los dos períodos (el del corte anterior y el del nuevo) se reabren y se vuelven a cerrar dentro de la misma transacción, con constancia en la auditoría.
  - El archivo va por una ruta aparte, `POST /contabilidad/saldos-iniciales/archivo` (multipart, con `fecha_corte` en la consulta). El JSON va por `POST /contabilidad/saldos-iniciales`.
- Con este diseño los reportes no cambian: el saldo inicial al 1 de enero de 2026 ya incluye el comprobante del 31 de diciembre.
*Alternativa descartada:* el período `mes=0`. Obligaría a tocar `periodo_de` y todos los reportes para que entiendan un mes que no corresponde a ninguna fecha.

### 4. Semilla nueva
- Subcuenta 370510 «Ajustes por saldos iniciales» (patrimonio, crédito, acepta movimientos).
- Regla `SALDOS_INICIALES / ajuste_saldos_iniciales → 370510`.
- Evento `SALDOS_INICIALES` en `NATURALEZA_POR_EVENTO` con el tipo `APERTURA`. El papel admite las dos naturalezas, y se marca con `"*"`.

### 5. Jerarquía de resolución
`cuenta_para` pasa a `resolver_cuenta(db, empresa_id, evento, linea, fecha)`, que devuelve `(cuenta_id, origen)`. El `origen` puede ser `EXPLICITA`, `ITEM`, `TERCERO`, `REGLA_CONDICION` o `REGLA`. Se busca en este orden:

1. `linea.cuenta_id` → `EXPLICITA`. La línea queda marcada como `cuenta_fija=true`.
2. Si `fecha >= jerarquia_desde` y la línea trae `item_ref` (`"MODULO:REF"`), se busca en `erp_cuentas_item(empresa_id, modulo, referencia)` la columna que corresponde al papel:
   - `ingreso` → `cuenta_ingreso_id`;
   - `inventario` → `cuenta_inventario_id`;
   - `costo_venta` → `cuenta_costo_id`;
   - `devolucion` → `cuenta_devolucion_id`.
3. Si `fecha >= jerarquia_desde` y la línea trae `tercero_id`, se busca en el tercero según el papel:
   - `cartera` → `cuenta_cxc_id`;
   - `proveedor` → `cuenta_cxp_id`.

   El mapa papel → atributo es una constante del motor (`PAPELES_TERCERO`), extensible.
4. La regla con condición.
5. La regla general.

Las cuentas que salen de los pasos 2 y 3 se validan igual que las demás: deben aceptar movimientos y respetar `exige_tercero`.
La vigencia se guarda **por empresa**, en `erp_empresas.jerarquia_cuentas_desde`, y se edita con `PUT /erp/empresas/{id}`. Si está vacía, la jerarquía no se aplica y el comportamiento es el de hoy.
*Ajuste de implementación:* el diseño original la ponía en `erp_config_general`, pero esa tabla es una fila única por esquema, con columnas fijas, y en un esquema puede haber varias empresas (holding y filiales).

**Tercero genérico.** Una línea que recibe el tercero genérico en `validar_lineas` se resolvió sin tercero. Por eso `asentar` la vuelve a resolver: si el genérico tiene cuenta propia para ese papel, manda la suya. Así el asiento coincide con lo que haría una recontabilización.
La memoria por sesión se amplía a la clave `(empresa, evento, papel, condicion, item_ref, tercero_id)`.

### 6. Cuentas por ítem
Tabla nueva `erp_cuentas_item`, con la restricción única `(empresa_id, modulo, referencia)`:
- `id`, `empresa_id`, `modulo` (`ERP`, `WMS`, `POS`…) y `referencia`;
- `cuenta_ingreso_id`, `cuenta_inventario_id`, `cuenta_costo_id` y `cuenta_devolucion_id`, todas opcionales;
- `descripcion`.

El ERP no necesita conocer los catálogos de otros módulos: el puente (`wms_contable`) manda `item_ref="WMS:<sku>"` en la línea. En ventas, `erp_ventas` manda `item_ref="ERP:<referencia>"` cuando la línea de la factura tiene referencia.
- **WMS:** `wms_contable.por_sku` parte las líneas de inventario y costo en una por producto (recepción, despacho, devolución y ajustes). La suma redondea movimiento por movimiento, igual que `valor()`, así que el total del asiento no cambia.
- **Ventas:** `erp_ventas.lineas_de_ingreso` emite una línea de ingreso por referencia, solo si las líneas suman exactamente el subtotal de la factura y ninguna referencia queda negativa. Si no, emite una sola línea, para no inventar a qué referencia le toca un descuento a nivel de factura.

### 7. Trazabilidad para recontabilizar
- `ERPComprobante` gana `evento` (`String(60)`).
- `ERPComprobanteLinea` gana `papel`, `condicion`, `item_ref`, `cuenta_fija` (bool) y `cuenta_origen` (de dónde salió la cuenta).
- `asentar` los llena.
- Las líneas anteriores al cambio quedan con `papel` nulo y no se recontabilizan.

### 8. Recontabilización
`POST /contabilidad/recontabilizar?modo=previa|aplicar` recibe `{empresa_id, desde}`:
- Recorre los comprobantes `CONTABILIZADO` con `evento` no nulo, `fecha >= desde`, en periodos `ABIERTO`, procesando por lotes de 500.
- Por cada línea con `papel` no nulo y `cuenta_fija=false`, vuelve a ejecutar `resolver_cuenta`.
- Si la cuenta cambia, `previa` la lista: comprobante, línea, cuenta anterior, cuenta nueva, importe.
- `aplicar` actualiza `cuenta_id` y `cuenta_origen` en el mismo comprobante, sin reversar. El período está abierto y el importe no cambia.
- Escribe una entrada de auditoría por comprobante, con el antes y el después.
- Los periodos cerrados encontrados se reportan como «omitidos».
- Requiere el permiso `parametrizar`.

*Alternativa descartada:* reversar y volver a asentar. Duplica el libro diario con ruido, y en un período abierto no aporta trazabilidad que la auditoría no dé ya.

## Risks / Trade-offs

- **[Riesgo]** Una recontabilización grande bloquea las tablas. **Mitigación:** lotes de 500 comprobantes con commit por lote. La operación es idempotente, porque volver a resolver da la misma cuenta, así que se puede reintentar.
- **[Riesgo]** Una cuenta propia de un tercero mal configurada (una cuenta de ingreso como CxC) desvía la cartera. **Mitigación:** validar al guardar el tercero que `cuenta_cxc_id` sea una cuenta de activo y `cuenta_cxp_id` una de pasivo, y que ambas acepten movimientos.
- **[Trade-off]** Las líneas anteriores a este cambio no se recontabilizan. Se acepta y queda documentado en la pantalla.

## Migration Plan

1. El arranque agrega las columnas y la tabla. `jerarquia_desde` queda vacío, así que no cambia ningún comportamiento.
2. La semilla agrega la 370510 y su regla a las empresas existentes en la próxima siembra o en el arranque.
3. Reversión: vaciar `jerarquia_desde`.
