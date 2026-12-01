# factura-compra Specification

## Purpose
Registra las facturas de compra con el detalle de cada concepto comprado, las contabiliza línea por línea con sus impuestos y retenciones, y lleva su saldo por pagar hasta el pago o la anulación.

## Requirements

### Requirement: Encabezado de la factura de compra
La factura de compra SHALL pedir el proveedor (tercero registrado o creado desde el formulario), el número de la factura del proveedor, la fecha de emisión, la fecha de vencimiento, la moneda, el centro de costo y, opcionalmente, la orden de compra. El proveedor, el número y la fecha MUST ser obligatorios. Si no se indica el vencimiento, SHALL calcularse con los días de crédito del tercero.

#### Scenario: Vencimiento por días de crédito
- **WHEN** se registra una factura del 1 de noviembre de 2026 de un proveedor con 30 días de crédito sin indicar vencimiento
- **THEN** la factura vence el 1 de diciembre de 2026

### Requirement: Número único por proveedor
El número de la factura del proveedor MUST ser único por proveedor entre las facturas no anuladas de la empresa.

#### Scenario: Factura repetida
- **WHEN** se intenta registrar la factura «FE-1234» del proveedor 800200300 y ya existe una vigente con ese número
- **THEN** el sistema la rechaza e indica la factura existente

#### Scenario: Mismo número de otro proveedor
- **WHEN** otro proveedor tiene también una factura «FE-1234»
- **THEN** el sistema la acepta

### Requirement: Líneas de la factura de compra
Cada línea SHALL ser de tipo «Cuenta contable», «Inventario» o «Recepción por facturar» y tener descripción, cantidad, precio unitario, descuento, impuesto, concepto de retención y centro de costo. Una línea de tipo cuenta MUST usar una cuenta que acepte movimientos. La factura MUST tener al menos una línea.

#### Scenario: Totales de las líneas
- **WHEN** se registran dos líneas: 10 unidades a 100.000 con 10 % de descuento e IVA 19 %, y una línea de servicio de 500.000 sin IVA
- **THEN** el subtotal es 1.400.000, el IVA 171.000 y el total 1.571.000

#### Scenario: Cuenta agrupadora
- **WHEN** una línea de tipo cuenta usa la cuenta 5135
- **THEN** el sistema rechaza la línea y pide una subcuenta

#### Scenario: Recepción sin módulo de bodega
- **WHEN** el servidor corre solo con el módulo ERP
- **THEN** el tipo «Recepción por facturar» no se ofrece

### Requirement: Retenciones de la factura de compra
El sistema SHALL calcular ReteFuente, ReteIVA y ReteICA sobre la suma de las bases por concepto de retención del documento, con las reglas tributarias vigentes a la fecha de la factura, la base mínima en UVT, el municipio y las marcas del tercero. El usuario MAY editarlas o marcarlas como asumidas, y el sistema MUST registrar que fueron editadas.

#### Scenario: Base sumada por concepto
- **WHEN** una factura tiene dos líneas de compras de 600.000 cada una y la base mínima de compras vigente está entre 600.000 y 1.200.000
- **THEN** se practica ReteFuente de compras sobre 1.200.000

#### Scenario: ReteIVA
- **WHEN** la empresa es agente de retención de IVA y compra un servicio de 1.000.000 con IVA 190.000 a un responsable de IVA
- **THEN** se sugiere ReteIVA del 15 % sobre el IVA, por 28.500

### Requirement: Contabilización por línea
Al guardar, la factura SHALL contabilizarse con el evento de compra: cada línea a su cuenta (gasto, inventario o mercancía por facturar) con su centro de costo, el IVA a la cuenta de IVA descontable del impuesto, cada retención a su propia cuenta de pasivo y el neto a la cuenta de proveedores. Todas las líneas del asiento MUST llevar el tercero.

#### Scenario: Asiento de una compra de servicios
- **WHEN** se registra una factura de mantenimiento por 1.000.000 a la cuenta 514510 con IVA 19 % y ReteFuente de servicios 4 %
- **THEN** el asiento debita 514510 por 1.000.000 y 240810 por 190.000, y acredita 236525 por 40.000 y 220505 por 1.150.000

#### Scenario: Retenciones separadas
- **WHEN** la factura tiene ReteFuente, ReteIVA y ReteICA
- **THEN** cada una se acredita a su cuenta (2365, 2367 y 2368) en lugar de sumarse en una sola

### Requirement: Estado y saldo de la factura de compra
Una factura registrada SHALL quedar «Por pagar» con saldo igual al neto. El saldo MUST disminuir con los pagos y las notas crédito y aumentar con las notas débito; con saldo cero la factura queda «Pagada».

#### Scenario: Factura nueva
- **WHEN** se registra una factura con neto de 1.150.000
- **THEN** queda «Por pagar» con saldo 1.150.000

### Requirement: Factura desde una orden de compra
Al elegir una orden de compra aprobada del mismo proveedor, el sistema SHALL traer sus líneas con la cantidad pendiente por facturar, editables.

#### Scenario: Orden parcialmente facturada
- **WHEN** la orden tiene una línea de 100 unidades y ya se facturaron 60
- **THEN** la factura trae la línea con 40 unidades

### Requirement: Anulación de la factura de compra
Una factura de compra sin pagos ni notas vigentes SHALL poder anularse con motivo obligatorio. La anulación MUST reversar su asiento y liberar el número del proveedor para volver a registrarlo.

#### Scenario: Factura con pagos
- **WHEN** se intenta anular una factura que tiene un pago vigente
- **THEN** el sistema lo rechaza y pide anular primero el pago

### Requirement: Compatibilidad con la API anterior
`POST /erp/cxp/facturas` SHALL seguir aceptando el cuerpo anterior y crear una factura de compra de una sola línea, con las validaciones de unicidad.

#### Scenario: Integración existente
- **WHEN** una integración envía una factura con subtotal 1.000.000, impuestos 190.000 y retenciones 25.000
- **THEN** se crea una factura con una línea de 1.000.000, IVA 190.000 y una retención de 25.000, con saldo 1.165.000

### Requirement: Facturas existentes
Las facturas de proveedor registradas antes de este cambio SHALL quedar con una línea por su subtotal y una retención por su total de retenciones, sin modificar su asiento.

#### Scenario: Factura antigua
- **WHEN** arranca el sistema con una factura antigua de subtotal 2.000.000 y retenciones 50.000
- **THEN** la factura muestra una línea de 2.000.000 y una ReteFuente de 50.000, y su comprobante no cambia
