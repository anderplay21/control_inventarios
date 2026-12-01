# anticipos-proveedores Specification

## Purpose

Lleva el saldo por legalizar de los anticipos entregados a cada proveedor y permite aplicarlo a sus facturas de compra, sin registrar dos veces el gasto ni las retenciones.

## Requirements

### Requirement: Registro del anticipo
Un egreso de tipo «Anticipo a proveedor» SHALL contabilizarse con débito a la cuenta de anticipos a proveedores por el valor bruto, crédito a las retenciones practicadas y crédito a la cuenta bancaria por el neto. El egreso MUST quedar «Pendiente por aplicar» con su valor bruto como saldo por aplicar.

#### Scenario: Anticipo con retención
- **WHEN** se entrega un anticipo de 5.000.000 por compras con ReteFuente de 2,5 % (125.000)
- **THEN** el asiento debita 133005 por 5.000.000, acredita 236540 por 125.000 y la cuenta bancaria por 4.875.000, y el saldo por aplicar es 5.000.000

### Requirement: Saldo por legalizar del proveedor
El sistema SHALL calcular el saldo por legalizar de cada proveedor como la suma de los saldos por aplicar de sus anticipos vigentes, por moneda.

#### Scenario: Dos anticipos
- **WHEN** el proveedor tiene un anticipo de 5.000.000 sin aplicar y otro de 2.000.000 aplicado en 1.500.000
- **THEN** su saldo por legalizar en COP es 5.500.000

### Requirement: Aplicar anticipo a una factura de compra
Desde la factura de compra con saldo, el sistema SHALL ofrecer «Aplicar anticipo» cuando el proveedor tenga saldo por legalizar en la moneda de la factura. El monto MUST ser mayor que cero y no superar ni el saldo del anticipo ni el de la factura. La aplicación SHALL contabilizarse con débito a proveedores y crédito a anticipos a proveedores.

#### Scenario: Aplicación parcial
- **WHEN** se aplican 3.000.000 de un anticipo de 5.000.000 a una factura con saldo 4.760.000
- **THEN** la factura queda con saldo 1.760.000, el anticipo con 2.000.000 por aplicar y el asiento debita 220505 y acredita 133005 por 3.000.000

#### Scenario: Monto mayor que el anticipo
- **WHEN** se intenta aplicar 6.000.000 de un anticipo con 5.000.000 por aplicar
- **THEN** el sistema lo rechaza indicando el máximo

#### Scenario: Anticipo consumido
- **WHEN** se aplica todo el saldo de un anticipo
- **THEN** el anticipo pasa a «Aplicado»

### Requirement: Retenciones del anticipo en la factura
Al aplicar un anticipo con retenciones, la factura de compra SHALL mostrar las retenciones ya practicadas en el anticipo, en proporción al monto aplicado, para que no se practiquen de nuevo al causar.

#### Scenario: Retención proporcional
- **WHEN** se aplican 3.000.000 de un anticipo de 5.000.000 que tuvo ReteFuente de 125.000
- **THEN** la factura muestra 75.000 de ReteFuente practicada en el anticipo

### Requirement: Desaplicar anticipo
Una aplicación de anticipo SHALL poder desaplicarse mientras la factura no esté anulada. La desaplicación MUST reversar su asiento y devolver el saldo al anticipo y a la factura.

#### Scenario: Desaplicar
- **WHEN** se desaplica la aplicación de 3.000.000
- **THEN** la factura vuelve a saldo 4.760.000 y el anticipo a 5.000.000 por aplicar, con estado «Pendiente por aplicar»
