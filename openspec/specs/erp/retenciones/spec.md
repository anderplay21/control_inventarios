# retenciones Specification

## Purpose
Define el catálogo de retenciones (retención en la fuente por concepto, ReteIVA y ReteICA por municipio) con su vigencia, sus bases mínimas y sus cuentas. Cubre:
- la retención practicada, cuando la empresa retiene;
- la retención soportada, cuando a la empresa le retienen;
- la retención asumida, que la empresa paga sin descontarla al tercero.

## Requirements

### Requirement: Catálogo de retenciones
Cada retención SHALL tener:
- tipo: retención en la fuente, ReteIVA o ReteICA;
- concepto y código del concepto;
- tarifa, base mínima en UVT y en pesos;
- municipio (obligatorio para ReteICA) y vigencia;
- exclusiones por autorretenedor y gran contribuyente;
- tres cuentas: practicada, soportada y gasto por retención asumida.

Una tarifa que cambia SHALL registrarse como una regla nueva con vigencia, y la anterior MUST NOT editarse.

#### Scenario: Precarga
- **WHEN** se siembra una empresa nueva
- **THEN** su catálogo trae los conceptos de retención en la fuente de compras, servicios, honorarios, arrendamientos, aseo y vigilancia, hoteles y restaurantes y transporte de carga, además de ReteIVA 15 % y ReteICA. Cada uno tiene sus cuentas y la nota «Verificar base y tarifa contra la norma vigente»

#### Scenario: Cambio de tarifa
- **WHEN** el contador cambia la retención de servicios generales del 4 % al 6 % a partir del 1 de enero de 2027
- **THEN** la regla del 4 % queda vigente hasta el 31 de diciembre de 2026, un documento del 15 de diciembre de 2026 retiene el 4 % y uno del 10 de enero de 2027 retiene el 6 %

#### Scenario: ReteICA de otro municipio
- **WHEN** existe ReteICA de 9,66 ‰ para Bogotá (11001) y una compra se registra en Medellín (05001), que no tiene regla
- **THEN** el sistema no sugiere ReteICA e indica que no hay regla para el municipio 05001

### Requirement: Cálculo de la retención
La retención SHALL calcularse sobre la base gravada, sin incluir el IVA, y solo si la base alcanza la base mínima vigente en pesos. Esa base sale de la UVT del año del documento. MUST NOT practicarse a un tercero excluido, como un autorretenedor cuando la regla lo excluye. Cuando no se practica, el resultado SHALL indicar el motivo.

#### Scenario: Debajo de la base mínima
- **WHEN** la base mínima de compras es 10 UVT, la UVT es 49.799 y se compran 400.000 más IVA
- **THEN** no se practica retención y el motivo indica que la base de 400.000 no alcanza el mínimo de 497.990

#### Scenario: Autorretenedor
- **WHEN** el proveedor está marcado como autorretenedor y la regla de compras lo excluye
- **THEN** no se practica retención y el motivo indica que el tercero es autorretenedor

### Requirement: Cuenta practicada o soportada
Al contabilizar, la retención SHALL usar la cuenta según el documento:
- en documentos de venta y recaudo, la cuenta soportada (activo);
- en documentos de compra y pago, la cuenta practicada (pasivo).

Cada concepto SHALL ir en su propia línea con su base.

#### Scenario: Dos conceptos en un documento de compra
- **WHEN** una compra tiene una línea de honorarios de 2.000.000 al 11 % y otra de servicios de 1.000.000 al 4 %
- **THEN** el asiento tiene dos créditos:
  - 220.000, con base 2.000.000, en la cuenta practicada de honorarios;
  - 40.000, con base 1.000.000, en la cuenta practicada de servicios.

#### Scenario: Retención que le practican a la empresa
- **WHEN** un cliente le retiene a la empresa el 4 % sobre una factura de servicios de 1.000.000
- **THEN** el asiento debita 40.000 en la cuenta soportada de servicios

### Requirement: Retenciones asumidas
Con la configuración avanzada activa, una retención en un documento de compra o pago SHALL poder marcarse como asumida. Cuando es asumida:
- el sistema SHALL registrar el gasto contra la cuenta practicada;
- MUST NOT descontar el valor de lo que se le paga o se le debe al tercero;
- SHALL reportarla en el formulario 350 y en el certificado igual que una retención practicada.

#### Scenario: Retención asumida a un proveedor pequeño
- **WHEN** se registra una compra de servicios por 1.000.000 al 4 % con la retención asumida
- **THEN** el asiento debita 40.000 a la cuenta de gasto por retención asumida y acredita 40.000 a la practicada, y el proveedor queda con un saldo de 1.000.000 más IVA

#### Scenario: Configuración inactiva
- **WHEN** la configuración de retenciones asumidas está inactiva
- **THEN** el formulario no muestra la opción y la API rechaza una retención marcada como asumida

### Requirement: Migración de las retenciones del catálogo antiguo
Los registros de tipo retención del catálogo antiguo de impuestos SHALL migrarse al catálogo de retenciones, con su tarifa y su cuenta, y quedar inactivos en el catálogo de impuestos. La migración MUST ser idempotente.

#### Scenario: Retención antigua
- **WHEN** existe en el catálogo antiguo de impuestos «ReteFuente servicios 4 %» y no existe una regla con ese concepto
- **THEN** después de la migración aparece en el catálogo de retenciones con el 4 % y su cuenta como cuenta practicada, y ya no aparece en el catálogo de impuestos
