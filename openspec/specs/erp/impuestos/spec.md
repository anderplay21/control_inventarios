# impuestos Specification

## Purpose
Define el catálogo de impuestos que gravan las líneas de los documentos (IVA, INC, ICUI, ICL y otros) de cada empresa: cuatro cuentas contables por impuesto, la marca de descontable, varios impuestos por línea y cómo se contabilizan.

## Requirements

### Requirement: Catálogo de impuestos por empresa
Cada empresa SHALL tener su propio catálogo de impuestos. Cada impuesto SHALL tener:
- nombre y código, único dentro de la empresa;
- tipo: IVA, INC, ICUI, ICL u Otro;
- tarifa y la marca de descontable;
- cuatro cuentas: ventas, compras, devoluciones en ventas y devoluciones en compras.

El catálogo MUST NOT contener retenciones.

#### Scenario: Precarga
- **WHEN** se siembra una empresa nueva
- **THEN** su catálogo trae IVA 19 %, IVA 5 %, IVA exento, IVA excluido e INC 8 %, cada uno con sus cuatro cuentas configuradas

#### Scenario: Mismo código en dos empresas
- **WHEN** la empresa 1 y la empresa 2 crean cada una un impuesto con el código «IVA19»
- **THEN** ambos se guardan y cada empresa ve solo el suyo

#### Scenario: Intento de crear una retención como impuesto
- **WHEN** se intenta crear en el catálogo de impuestos uno de tipo «retención en la fuente»
- **THEN** el sistema lo rechaza e indica que las retenciones se configuran en el catálogo de retenciones

### Requirement: Cuentas del impuesto en el asiento
Al contabilizar, la línea de un impuesto SHALL usar la cuenta del impuesto según el documento:
- ventas y notas débito de venta: la cuenta de ventas;
- notas crédito de venta: la de devoluciones en ventas;
- compras: la de compras;
- devoluciones en compras: la de devoluciones en compras.

Si el impuesto no tiene esa cuenta, SHALL usarse la parametrización general.

#### Scenario: Factura con dos tarifas
- **WHEN** se emite una factura con una línea de 1.000.000 gravada al 19 % y otra de 500.000 al 5 %
- **THEN** el asiento tiene dos líneas de IVA:
  - 190.000, con base 1.000.000, en la cuenta de ventas del IVA 19 %;
  - 25.000, con base 500.000, en la cuenta de ventas del IVA 5 %.

#### Scenario: Nota crédito
- **WHEN** se emite una nota crédito por la devolución de 200.000 más IVA 19 % de esa factura
- **THEN** el asiento debita 38.000 en la cuenta de devoluciones en ventas del IVA 19 %

### Requirement: Varios impuestos por línea
Con la configuración avanzada activa, una línea de documento SHALL poder llevar más de un impuesto, por ejemplo IVA más ICUI. Cada impuesto se calcula sobre la base de la línea. Con la configuración inactiva, el sistema MUST rechazar un segundo impuesto en la misma línea.

#### Scenario: Bebida azucarada
- **WHEN** con la configuración avanzada activa se factura una línea de 100.000 con IVA 19 % e ICUI 20 %
- **THEN** la línea tiene un total de impuestos de 39.000 (19.000 de IVA y 20.000 de ICUI) y el asiento acredita cada uno en su cuenta de ventas

#### Scenario: Configuración inactiva
- **WHEN** con la configuración avanzada inactiva se envía una línea con dos impuestos
- **THEN** el sistema rechaza la línea

### Requirement: Impuesto no descontable
Cuando en una compra el impuesto está marcado como no descontable, su valor SHALL sumarse al costo o gasto de la línea, y MUST NOT registrarse como impuesto descontable.

#### Scenario: INC en una compra de restaurante
- **WHEN** se compra un servicio de alimentación de 100.000 con INC 8 % no descontable, imputado a la 519595
- **THEN** el asiento debita 108.000 a la 519595 y no tiene ninguna línea de impuesto descontable

### Requirement: Compatibilidad con los documentos existentes
Las facturas emitidas antes de este cambio SHALL conservar su tarifa, su total de impuestos y su asiento. Las líneas que tienen un solo impuesto y no tienen detalle SHALL seguir leyéndose con ese impuesto.

#### Scenario: Factura antigua
- **WHEN** se consulta una factura emitida antes de la migración con IVA 19 %
- **THEN** el detalle muestra el mismo IVA y el mismo total que antes de la migración
