# Design

## Context

Motivación en `proposal.md`; requisitos en `specs/erp/impuestos` y `specs/erp/retenciones`.

Lo que existe (verificado el 18 de noviembre de 2026):

- **`ERPTipoImpuesto`.** Sus columnas son `nombre`, `codigo` (único global), `tipo` (enum nativo `TipoImpuestoEnum`, que mezcla IVA con `RETENCION_*`), `porcentaje`, `cuenta_debito_id`, `cuenta_credito_id` y `activo`. No tiene `empresa_id`. Lo usan:
  - `erp_ventas.py:212`, para las tarifas de las líneas;
  - `erp.py:1355-1374`, el CRUD y el POST antiguo de facturas;
  - `erp_ventas_ia.py:306`, que filtra los IVA;
  - `ERPFacturaVenta.tsx` y `ERPTributacion.tsx`.
- **`ERPReglaImpuesto`.** Sus columnas son `impuesto` (texto: `IVA`, `RETEFUENTE`, `RETEIVA`, `RETEICA`…), `concepto`, `codigo_concepto`, `tarifa`, `base_minima_uvt`, `base_minima_pesos`, la vigencia, `codigo_municipio`, `codigo_ciiu`, las exclusiones, `cuenta_id` y `papel`. Lo usan:
  - `erp_impuestos.calcular` y `liquidar_documento`;
  - los recibos, con las sugerencias de retención;
  - el simulador.
- **La semilla.** Siembra en `IMPUESTOS` el IVA 19/5/0 hacia la 240805 y las retenciones con su cuenta. Las reglas contables por evento ponen una sola cuenta por papel: `COMPRA_FACTURA/retefuente → 236540` y `VENTA_FACTURA/retefuente → 135515`.
- **La factura de venta.** Guarda las retenciones en el encabezado (`retencion_fuente`, `retencion_ica`, `retencion_iva`) y asienta un renglón por tipo. El concepto no queda en el asiento.

## Goals / Non-Goals

**Goals:**
- Una sola fuente de verdad para cada cosa: `erp_tipos_impuesto` para los impuestos que gravan una línea y `erp_reglas_impuesto` para las retenciones.
- Que cada asiento tenga, por impuesto o retención, la cuenta y la base correctas, que es lo que necesitan el F300, el F350, la exógena y los certificados.
- Compatibilidad: las facturas emitidas no cambian y la API antigua sigue respondiendo.

**Non-Goals:**
- Liquidar la declaración (P7).
- Cambiar cómo se elige el concepto de retención: sigue siendo decisión de quien factura (`erp_impuestos`, docstring).

## Decisions

### 1. Ampliar las tablas existentes, no crear nuevas
- **`erp_tipos_impuesto`** gana:
  - `empresa_id`;
  - `tipo_texto` (`IVA`, `INC`, `ICUI`, `ICL`, `OTRO`), que reemplaza al enum nativo para no tener que hacer `ALTER TYPE`;
  - `descontable` (bool, default true);
  - `cuenta_ventas_id`, `cuenta_compras_id`, `cuenta_dev_ventas_id` y `cuenta_dev_compras_id`;
  - `codigo_dian` (01 IVA, 04 INC… según el anexo técnico de facturación electrónica).
  - El índice único pasa a `(empresa_id, codigo)`.
  - `cuenta_debito_id`, `cuenta_credito_id` y la columna `tipo` del enum quedan obsoletas: se leen para migrar y no se escriben más.
- **`erp_reglas_impuesto`** gana:
  - `cuenta_practicada_id` y `cuenta_soportada_id`;
  - `cuenta_asumida_id` (el gasto);
  - `por_mil` (bool, para mostrar la ReteICA en ‰; el cálculo sigue usando `tarifa` en %).
  - `cuenta_id` queda obsoleta y se migra a `cuenta_practicada_id`. El IVA deja de vivir aquí.

*Alternativa descartada:* tablas nuevas `erp_impuestos` y `erp_retenciones`. Duplicarían los datos durante la transición y obligarían a migrar cada FK de las líneas de factura.

### 2. Migración al arranque (idempotente)
- Cada fila de `erp_tipos_impuesto` sin `empresa_id` se copia a cada empresa existente: la fila original queda para la primera empresa y se crean copias para las demás. Las líneas de factura se reapuntan por `(empresa de la factura, codigo)`.
- `tipo_texto` se llena desde `tipo`.
- Las filas con `tipo` `RETENCION_*`, `INDUSTRIA_COMERCIO` o `TIMBRE` se copian a `erp_reglas_impuesto` cuando no existe ya una regla con ese concepto, y se desactivan (`activo=false`).
- `cuenta_ventas_id` se toma de la regla `VENTA_FACTURA/iva_generado` de la empresa y `cuenta_compras_id` de `COMPRA_FACTURA/iva_descontable`. Las cuentas de devolución quedan iguales a las de venta y compra si no hay otras (Alegra precarga 2408 «IVA devuelto»).
- Para las retenciones, `cuenta_practicada_id` sale de `cuenta_id` y `cuenta_soportada_id` de la regla `VENTA_FACTURA/<papel>`.
- La migración se controla con `erp_config_general` (`migracion.impuestos_v2`).

### 3. Impuestos múltiples por línea
Tabla nueva `erp_linea_impuestos`, con índice `(documento_tipo, linea_id)`:
- `documento_tipo` (`FV`, `NC`, `ND`, `FC`… para que la reusen compras y documento soporte) y `linea_id`;
- `impuesto_id`;
- `base`, `tarifa` y `valor`.

`ERPLineaFacturaCliente.impuesto_id` sigue siendo el impuesto principal. `total_impuesto` es la suma del detalle. Una línea sin filas en el detalle se interpreta como hoy, con un solo impuesto sacado de `impuesto_id`; así las facturas viejas siguen leyéndose igual.
La opción «varios impuestos por línea» se activa en `erp_config_general` (`tributacion.multiples_impuestos`). Si está apagada, la API rechaza un segundo impuesto.

### 4. Nivel «cuenta del impuesto» en el motor
`Linea` gana `impuesto_id` y `retencion_id`. Este nivel se evalúa en `resolver_cuenta` después de `EXPLICITA` y antes de `ITEM`, porque la cuenta del impuesto es más específica que la del ítem para los papeles tributarios. La cuenta sale de esta tabla, guardada como constante en el motor (`CUENTA_TRIBUTARIA`):

| Evento | Papel | Columna |
|---|---|---|
| `VENTA_FACTURA` y `VENTA_NOTA_DEBITO` | `iva_generado` / `impuesto_generado` | `cuenta_ventas_id` |
| `VENTA_NOTA_CREDITO` | `iva_generado` / `impuesto_generado` | `cuenta_dev_ventas_id` |
| `COMPRA_FACTURA` | `iva_descontable` / `impuesto_descontable` | `cuenta_compras_id` |
| `COMPRA_NOTA` | `iva_descontable` / `impuesto_descontable` | `cuenta_dev_compras_id` |
| Ventas y recaudos (`VENTA_*`, `RECAUDO_CLIENTE`, `ANTICIPO_CLIENTE`, `OTRO_INGRESO`) | `retefuente` / `reteiva` / `reteica` | `cuenta_soportada_id` |
| Compras y pagos (`COMPRA_*`, `PAGO_PROVEEDOR`, `OTRO_EGRESO`, `DOCUMENTO_SOPORTE`) | `retefuente` / `reteiva` / `reteica` | `cuenta_practicada_id` |
| Compras y pagos | `retencion_asumida` | `cuenta_asumida_id` |

Si la columna está vacía, se sigue con la regla general: el comportamiento actual.
Nuevos papeles: `impuesto_generado` (C) en los eventos de venta y `impuesto_descontable` (D) en los de compra, para el INC, el ICUI y el ICL, y `retencion_asumida` (D) en los de compra y pago.

### 5. IVA no descontable
Si en una compra el impuesto tiene `descontable=false`, el servicio de compras (P5) no emite la línea `iva_descontable`: suma el valor al papel de la línea de compra (`gasto` o `inventario`), con la misma cuenta. Este change deja la función `erp_impuestos.distribuir_impuestos_compra(lineas)`, que devuelve las líneas del asiento ya separadas. Se prueba de forma aislada.

### 6. Retenciones asumidas
La aplicación de una retención en una compra o un pago gana el atributo `asumida` (bool). Cuando es asumida:
- el asiento lleva `retencion_asumida` (D) a la cuenta de gasto y `retefuente` (C) a la practicada;
- el valor no se descuenta de lo que se le debe al proveedor;
- la base y la retención se reportan igual en el F350 y en el certificado.

La configuración avanzada `tributacion.retenciones_asumidas` habilita la casilla.

### 7. Una línea contable por impuesto y por concepto
`erp_ventas` deja de agrupar el IVA en una sola línea y emite una `Linea` por cada `(impuesto_id)` del detalle, con `base`. Lo mismo para las retenciones por `(retencion_id)` cuando la factura las tenga por concepto.
Las retenciones del encabezado de la factura (`retencion_fuente`…) se conservan como totales. El detalle por concepto va en `erp_linea_impuestos` con `documento_tipo='FV_RET'` y `linea_id` = id de la factura.
`ERPComprobanteLinea` ya tiene un concepto. `ERPComprobanteLinea` gana `base` (Numeric), `impuesto_id` (FK a `erp_tipos_impuesto`) y `retencion_id` (FK a `erp_reglas_impuesto`). El motor los llena desde `Linea`; hoy `Linea.base` existe, pero no se persiste. Son la fuente del F300, el F350, la exógena y los certificados (`erp-reportes-financieros-y-fiscales`).

### 8. Semilla
- **Corrección de códigos 2365.** La semilla actual nombra «Honorarios» a la 236525 y «Servicios» a la 236530. En el PUC (Decreto 2650), la 236515 es honorarios, la 236525 es servicios y la 236530 es arrendamientos.
  - Se corrige la semilla.
  - En las empresas ya sembradas solo se renombran las cuentas que conservan el nombre original de la semilla y no tienen movimientos.
  - Las que tienen movimientos se reportan en el resultado de la siembra para que el contador decida.
- **Impuestos:** IVA 19 % (240805 ventas y compras 240810; devoluciones 240815 y 240820, que se crean), IVA 5 %, exento y excluido con las mismas cuentas, e INC 8 % (249505 «Impuesto nacional al consumo», subcuenta de la 2495 «Otros», que se crea: en el PUC la 2412 es industria y comercio). `descontable=true` salvo en el INC.
- **Retenciones:** las 13 filas de `mapeo-alegra.md` §8 con tarifa y concepto:
  - practicada en 2365xx y soportada en 1355xx;
  - ReteIVA en 2367 y 135517;
  - ReteICA en 2368 y 135518;
  - asumida en 531520 «Impuestos asumidos», que se crea.

  `base_minima_uvt` va en 0 y la descripción dice «Verificar base y tarifa contra la norma vigente». Es coherente con la política de `erp_semilla`: no inventar cifras que la DIAN cambia. Las 5 retenciones que ya existen conservan sus valores.

## Ajustes al implementar

- **`tipo` se sigue llenando.** La columna del enum es `NOT NULL`; en vez de cambiarla, los impuestos nuevos la llenan con `IVA` u `OTRO` para los clientes viejos de la API. Manda `tipo_texto`.
- **Configuración en columnas.** `erp_config_general` es una fila con columnas, no una tabla clave-valor: las claves son `tributacion_multiples_impuestos`, `tributacion_retenciones_asumidas` y `migracion_impuestos_v2`.
- **Migración con empresa que ya tiene el código.** Si una empresa ya tiene un impuesto con el código de una fila global, sus facturas se reapuntan a ese y no se crea copia. Si todas lo tienen, la fila global queda sin empresa e inactiva.
- **Corrección de la 2365, todo o nada.** Si la 236525 o la 236530 tienen movimientos, no se renombra ninguna ni se reapunta ninguna retención: renombrar solo una dejaría «Servicios generales» en una cuenta llamada «Arrendamientos». El resultado de la siembra las devuelve en `revisar_2365`.
- **Las reglas de IVA se quedan en `erp_reglas_impuesto`** solo para el simulador (`liquidar_documento`). La pestaña Retenciones las filtra (`solo_retenciones`).
- **Las 7 retenciones que ya traía la semilla conservan nombre, tarifa y base**; las 6 nuevas van con base 0. Las 13 llevan la nota de verificación.
- **Tarifa con cuatro decimales.** `calcular` redondeaba la tarifa a centavo: la ReteICA de 9,66 ‰ (0,966 %) quedaba en 0,97 %. Ahora se conserva y la prueba existente se ajustó.
- **ReteICA por municipio.** La regla sin municipio sigue valiendo como general; la de otro municipio no. Sin ninguna, el motivo dice «No hay regla de RETEICA para el municipio …». La API exige municipio al crear una ReteICA.
- **Cambio de tarifa.** La regla anterior queda vigente hasta el día ANTES de la nueva (antes quedaba hasta el mismo día). La nueva hereda de la anterior las cuentas, el papel y el código del concepto si no los trae. Las de otro municipio no se cierran.
- **Nota crédito.** `NotaEntrada` gana `impuesto_id`; sin él, se toma el impuesto de la factura con esa tarifa o, si no, el IVA del catálogo con esa tarifa. La línea va con su base a la cuenta de devoluciones.
- **Retenciones de la factura de venta.** Siguen como totales del encabezado y van a la regla general: el detalle por concepto (`FV_RET`) queda para cuando la factura registre retenciones por concepto.
- **Recibos.** La línea de retención busca la regla vigente de su concepto (o el concepto por defecto) y lleva su `retencion_id` y su base.
- **Respaldo en la semilla.** Reglas generales nuevas para `PAGO_PROVEEDOR` (retenciones y `retencion_asumida`), `COMPRA_FACTURA/retencion_asumida` y `RECAUDO_CLIENTE` (ReteIVA y ReteICA), por si una retención no tiene cuenta propia.
- **`flush` explícito del detalle.** La sesión de la API no hace autoflush (`database.py`): sin un `flush` después de escribir `erp_linea_impuestos`, el asiento de la factura no veía el detalle y juntaba todos los impuestos de la línea en uno. Se vio en el navegador (las pruebas usaban autoflush); la prueba «Bebida azucarada» ahora corre sin autoflush.
- **Ayudantes para P4 y P5.** `erp_impuestos.lineas_retencion` arma las líneas de una retención (practicada o soportada, y la asumida contra el gasto) y `asumidas_habilitadas` / `multiples_impuestos_habilitados` leen la configuración.

## Risks / Trade-offs

- **[Riesgo]** El reapunte de `impuesto_id` en las líneas de factura entre empresas falla si dos empresas comparten un código con tarifas distintas. **Mitigación:** se copia la fila por empresa con la tarifa original, de modo que una factura nunca cambia de tarifa. Hay una prueba con dos empresas.
- **[Riesgo]** Romper el asiento de la factura de venta al separar el IVA por tarifa. **Mitigación:** la suma por papel es idéntica, y hay una prueba de regresión que compara los totales por cuenta antes y después en una factura con IVA 19 % y 5 %.
- **[Trade-off]** Mantener las columnas obsoletas un tiempo. Se eliminarán en un change posterior, cuando ningún cliente de la API las use.

## Migration Plan

1. El arranque agrega las columnas y la tabla y ejecuta la migración (decisión 2) una sola vez por esquema.
2. `POST /tributacion/impuestos` acepta `tipo` antiguo para IVA. Con `RETENCION_*` responde 422 indicando que se use `/tributacion/reglas`.
3. Reversión: el código anterior sigue leyendo `porcentaje` e `impuesto_id`, que no se tocan.
