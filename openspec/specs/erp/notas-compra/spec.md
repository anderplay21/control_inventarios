# notas-compra Specification

## Purpose
Registra las notas crédito y débito que emite el proveedor sobre una factura de compra, para que las devoluciones, descuentos y mayores valores ajusten el saldo por pagar, el IVA descontable y las retenciones.

## Requirements

### Requirement: Nota asociada a una factura de compra
Toda nota de compra SHALL asociarse a una factura de compra vigente del mismo proveedor y tener tipo (crédito o débito), concepto (devolución, descuento, ajuste de precio u otro), número del proveedor, fecha y líneas.

#### Scenario: Factura anulada
- **WHEN** se intenta registrar una nota sobre una factura anulada
- **THEN** el sistema la rechaza

### Requirement: Nota crédito de proveedor
Una nota crédito SHALL disminuir el saldo de la factura y contabilizarse en sentido contrario a la compra: débito a proveedores, crédito a las cuentas de las líneas devueltas y al IVA descontable, y débito a las retenciones que se reversan en proporción. La cantidad devuelta por línea MUST NOT superar la facturada menos lo ya devuelto.

#### Scenario: Devolución parcial
- **WHEN** se devuelven 2 de 10 unidades de 100.000 con IVA 19 % de una línea a 143505, en una factura con ReteFuente de compras 2,5 %
- **THEN** el asiento debita 220505 por 233.000 y 236540 por 5.000, y acredita 143505 por 200.000 y 240820 por 38.000, y el saldo de la factura baja 233.000

#### Scenario: Devolver más de lo facturado
- **WHEN** se intentan devolver 12 unidades de una línea de 10
- **THEN** el sistema rechaza la nota indicando el máximo

### Requirement: Nota crédito mayor que el saldo
Una nota crédito MUST NOT dejar el saldo de la factura negativo. Si la factura ya tiene pagos y la nota supera el saldo, el exceso SHALL quedar como saldo a favor del proveedor para aplicar a otras facturas.

#### Scenario: Factura pagada
- **WHEN** se registra una nota crédito de 233.000 sobre una factura ya pagada
- **THEN** la factura conserva saldo cero y el proveedor queda con saldo a favor de 233.000

### Requirement: Nota débito de proveedor
Una nota débito SHALL aumentar el saldo de la factura y contabilizarse como una compra adicional: débito a las cuentas de las líneas y al IVA descontable, crédito a proveedores y a las retenciones que apliquen.

#### Scenario: Ajuste de precio
- **WHEN** el proveedor cobra 100.000 más IVA por un ajuste de precio de fletes a la cuenta 523550
- **THEN** el asiento debita 523550 por 100.000 y 240810 por 19.000, acredita 220505 por 119.000 y el saldo de la factura sube 119.000

### Requirement: Anulación de una nota de compra
Una nota de compra SHALL poder anularse con motivo, reversando su asiento y restaurando el saldo de la factura, siempre que el saldo resultante no quede negativo.

#### Scenario: Anular nota débito pagada
- **WHEN** se intenta anular una nota débito cuyo mayor valor ya se pagó
- **THEN** el sistema lo rechaza porque el saldo de la factura quedaría negativo
