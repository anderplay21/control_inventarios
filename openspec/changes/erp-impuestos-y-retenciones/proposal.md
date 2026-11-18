# Proposal

## Why

Hoy lo tributario vive en dos lugares que no se hablan:

- **`ERPTipoImpuesto`** (`erp_tipos_impuesto`) es lo que usan las líneas de la factura de venta para la tarifa del IVA.
  - No tiene `empresa_id` y su `codigo` es único global.
  - Tiene dos cuentas que nadie lee.
  - Su enum mezcla impuestos con retenciones (`RETENCION_FUENTE`, `RETENCION_ICA`…).
- **`ERPReglaImpuesto`** (`erp_reglas_impuesto`) es el catálogo con vigencia, concepto, base en UVT y municipio que usan los recibos y el simulador. Tiene una sola `cuenta_id`.

Además, el motor contabiliza todo el IVA generado en la 240805 y toda retención practicada en una misma cuenta por evento (`COMPRA_FACTURA/retefuente → 236540`), sin importar la tarifa ni el concepto. Por eso no salen:

- el Formulario 300 por tarifa;
- el Formulario 350 por concepto;
- los certificados de retención.

Tampoco existen el INC, el ICUI ni el ICL, ni la marca de IVA no descontable, ni las retenciones asumidas.

Es la prioridad 3 de `docs/erp/mapeo-alegra.md` §10. Ver `docs/erp/comparativo-alegra.md` §1 y §2.4.

## What Changes

- **Catálogo de impuestos por empresa** (sigue en `erp_tipos_impuesto`, ampliado):
  - `empresa_id`, con el código único por empresa.
  - Tipo: `IVA`, `INC`, `ICUI`, `ICL` u `OTRO`.
  - Tarifa.
  - Marca **descontable** (acreditable).
  - **Cuatro cuentas**: ventas, compras, devoluciones en ventas y devoluciones en compras.
  - Precarga: IVA 19%, IVA 5%, IVA exento, IVA excluido, INC 8%. Las tarifas son editables.
  - Los registros con tipo de retención se migran al catálogo de retenciones y salen de este. **BREAKING:** `TipoImpuestoEnum` deja de aceptar `RETENCION_*` en la API de creación.
- **Catálogo de retenciones** (sigue en `erp_reglas_impuesto`, ampliado):
  - Tipo: `RETEFUENTE`, `RETEIVA` o `RETEICA`.
  - Concepto, código del concepto para el F350, tarifa, base mínima en UVT y en pesos, municipio (para ReteICA), vigencia y exclusiones.
  - **Dos cuentas**: practicada (pasivo, cuando la empresa retiene) y soportada (activo, cuando le retienen).
  - **Cuenta de gasto para la retención asumida.**
  - Precarga del listado de conceptos de `mapeo-alegra.md` §8. Sus tarifas y bases se marcan como «por validar con el contador».
- **Varios impuestos por línea**: la línea de la factura de venta puede llevar, por ejemplo, IVA e ICUI a la vez. Se guarda en una tabla de detalle de impuestos por línea con base, tarifa y valor. `impuesto_id` se conserva como el impuesto principal, por compatibilidad.
- **El motor resuelve la cuenta del impuesto o de la retención** antes que la regla general. Es un nuevo nivel en `resolver_cuenta` de `erp-catalogo-cuentas-y-saldos-iniciales`:
  - **IVA:** ventas → cuenta de ventas; compras → cuenta de compras, o el gasto o costo de la línea si no es descontable; devoluciones → sus cuentas.
  - **Retenciones:** en ventas o recaudos → soportada; en compras o pagos → practicada.
  - **Retención asumida:** gasto contra practicada, sin descontarla al tercero.
- **Una línea contable por cada impuesto o retención distinta**, con su base. Así el libro muestra la base gravable y el F300 y el F350 se pueden armar desde la contabilidad.
- Pantalla de tributación: los dos catálogos con sus cuentas y la configuración avanzada (varios impuestos por línea y retenciones asumidas).

Fuera de alcance:
- Las tarifas reales vigentes. Las fija el contador; la semilla no las afirma.
- Los formularios 300 y 350 (P7).
- Las retenciones en compras y pagos: las usarán `erp-compras-documento-soporte` y `erp-pagos-egresos`. Aquí queda el catálogo, el cálculo y la contabilización.

## Capabilities

### New Capabilities
- `erp/impuestos`: catálogo de impuestos por empresa, tipos, descontable, cuatro cuentas, varios impuestos por línea y su contabilización.
- `erp/retenciones`: catálogo de retenciones con concepto, base, municipio y vigencia, cuentas practicada y soportada, retenciones asumidas y su contabilización.

### Modified Capabilities
<!-- `erp/factura-venta-emision` (openspec/specs) calcula el IVA de cada línea con `impuesto_id`. No cambia su comportamiento visible: sigue eligiendo un impuesto por línea y gana la opción de agregar otros. Si hace falta, se agrega aquí un delta MODIFIED al requisito de impuestos por línea al revisar la spec vigente. -->

## Impact

- **Backend:**
  - Modelos `ERPTipoImpuesto` (columnas nuevas) y `ERPReglaImpuesto` (columnas nuevas); tabla nueva `erp_linea_impuestos`.
  - `core/erp_impuestos.py`: cálculo con impuestos múltiples y asumidas.
  - `core/erp_motor.py`: nivel de cuenta del impuesto; `Linea.impuesto_id` y `Linea.retencion_id`.
  - `core/erp_ventas.py`: líneas con varios impuestos y asiento por impuesto.
  - `core/erp_recibos.py`: retención soportada por concepto.
  - `core/erp_semilla.py`: impuestos y retenciones con sus cuentas.
  - `core/erp_ventas_ia.py`: filtro por tipo.
  - `api/v1/endpoints/erp.py` y `erp_contable.py`: las rutas `/tributacion/*`.
  - `main.py`: migración.
- **Frontend:** `ERPTributacion.tsx` (los dos catálogos) y `ERPFacturaVenta.tsx` (agregar un impuesto a la línea).
- **Dependencias:** requiere `erp-catalogo-cuentas-y-saldos-iniciales` (`resolver_cuenta` y las cuentas de la semilla completa: 2408, 2412 para el INC, 2365, 1355 y 5115).
