# asientos-por-tercero Specification

## Purpose
Cada línea contable identifica a su tercero como una entidad del maestro de terceros y no como un texto. Esto permite consultar, filtrar y reportar los movimientos por tercero, que es la base del auxiliar por tercero, la información exógena, los certificados de retención y el cierre por tercero.

## Requirements

### Requirement: Tercero como entidad en la línea contable
Cada línea de comprobante SHALL poder referenciar a un tercero del maestro `erp_terceros` de la misma empresa. Las líneas nuevas MUST guardar la referencia y MUST NOT guardar el tercero como texto.

#### Scenario: Asiento de una factura de venta
- **WHEN** se emite la factura FV-120 al tercero «Transportes Andinos S.A.S.» (NIT 900123456)
- **THEN** las líneas de cartera, ingreso e IVA del asiento quedan asociadas a ese tercero, y el libro diario muestra «Transportes Andinos S.A.S.» y «900123456» en la columna de tercero

#### Scenario: Tercero de otra empresa
- **WHEN** un comprobante de la empresa 1 trae una línea con un tercero que pertenece a la empresa 2
- **THEN** el sistema rechaza el comprobante y no guarda nada

### Requirement: Cuentas que exigen tercero
Las cuentas del plan SHALL tener la marca «exige tercero». Una línea en una cuenta marcada sin tercero MUST rechazarse, y el mensaje MUST indicar la cuenta. Al crear una subcuenta, esta SHALL heredar la marca de su cuenta padre, salvo que se indique otra cosa.

#### Scenario: Comprobante manual sin tercero en cartera
- **WHEN** se intenta guardar un comprobante manual con una línea débito de 500.000 a la 130505 «Clientes nacionales» sin tercero
- **THEN** el sistema rechaza el comprobante con el mensaje «La cuenta 130505 exige tercero» y no guarda nada

#### Scenario: Gasto sin tercero
- **WHEN** se guarda un comprobante con una línea a la 519530 «Útiles y papelería» sin tercero
- **THEN** el comprobante se guarda, porque esa cuenta no exige tercero

#### Scenario: Subcuenta nueva
- **WHEN** se crea la subcuenta 130510 bajo la 1305, que exige tercero
- **THEN** la 130510 queda marcada como cuenta que exige tercero

### Requirement: Tercero genérico para consumidores finales
Cada empresa SHALL tener un tercero genérico «Consumidores finales» con identificación 222222222222. Los documentos de venta y de recaudo sin tercero SHALL asentar con ese tercero sus líneas en cuentas que exigen tercero. El comprobante manual MUST NOT asignarlo automáticamente.

#### Scenario: Factura de consumidor final
- **WHEN** se emite una factura de venta de 119.000 sin cliente identificado
- **THEN** la línea de cartera de 119.000 queda a nombre de «Consumidores finales (222222222222)» y la factura se emite sin error

#### Scenario: El genérico no existe todavía
- **WHEN** una empresa sembrada antes de este cambio emite su primera factura de consumidor final
- **THEN** el sistema crea el tercero genérico una sola vez y lo usa en el asiento

### Requirement: Comprobante manual con las validaciones del motor
El comprobante contable manual SHALL validar lo mismo que los asientos automáticos:
- período abierto;
- cuentas que aceptan movimientos;
- débitos iguales a créditos;
- tercero en las cuentas que lo exigen.

Cada línea SHALL recibir el tercero por su identificador. Si la línea trae el tercero como texto, el sistema SHALL intentar resolverlo por identificación o razón social. Si no lo logra, MUST rechazar el comprobante indicando la línea.

#### Scenario: Período cerrado
- **WHEN** se intenta guardar un comprobante manual con fecha 15 de octubre de 2026 y octubre está cerrado
- **THEN** el sistema lo rechaza indicando que el período 2026-10 está cerrado

#### Scenario: Cuenta agrupadora
- **WHEN** una línea usa la cuenta 1305, que no acepta movimientos
- **THEN** el sistema rechaza el comprobante indicando que la 1305 es agrupadora

#### Scenario: Tercero en texto que se puede resolver
- **WHEN** una línea trae el tercero como «900.123.456-7» y existe un tercero con NIT 900123456
- **THEN** el comprobante se guarda con la línea asociada a ese tercero

#### Scenario: Tercero en texto que no se puede resolver
- **WHEN** la línea 2 trae el tercero «Juan de los Palotes» y no existe ningún tercero con ese nombre ni con esa identificación
- **THEN** el sistema rechaza el comprobante indicando que el tercero de la línea 2 no existe

### Requirement: Migración de las líneas existentes
Al arrancar, el sistema SHALL asociar las líneas antiguas a su tercero cuando se pueda hacer sin ambigüedad. El orden SHALL ser:
1. el texto es el id de un tercero de la empresa;
2. la identificación normalizada coincide;
3. la razón social normalizada coincide con un único tercero.

Las líneas que no se puedan resolver MUST conservar su texto original. La migración MUST ser idempotente.

#### Scenario: Línea escrita por el motor
- **WHEN** una línea antigua tiene el texto «17» y existe el tercero 17 en la misma empresa
- **THEN** la línea queda asociada al tercero 17

#### Scenario: Homónimos
- **WHEN** una línea antigua dice «COMERCIALIZADORA ABC» y hay dos terceros con esa razón social
- **THEN** la línea no se asocia y aparece en el reporte de terceros pendientes

#### Scenario: Segundo arranque
- **WHEN** el sistema arranca por segunda vez después de la migración
- **THEN** ninguna línea cambia

### Requirement: Terceros pendientes
El sistema SHALL listar, por empresa, los textos de tercero no resueltos, con el número de líneas y la suma de débitos y créditos de cada uno. También SHALL permitir asociar un texto a un tercero, de modo que todas sus líneas se actualicen y la operación quede en la auditoría.

#### Scenario: Resolver un texto
- **WHEN** el contador asocia el texto «Juan Pérez» al tercero CC 79123456
- **THEN** las 14 líneas con ese texto quedan asociadas al tercero, la auditoría registra quién lo hizo, y el texto sale de la lista de pendientes

### Requirement: Libros por tercero
El libro mayor y el libro diario SHALL mostrar en cada línea el nombre y la identificación del tercero, y SHALL permitir filtrar por tercero. El saldo inicial del libro mayor filtrado SHALL calcularse solo con los movimientos de ese tercero.

#### Scenario: Libro mayor de cartera de un cliente
- **WHEN** se consulta el libro mayor de la 130505 del 1 al 30 de noviembre de 2026, filtrado por el tercero 900123456, y ese tercero tiene un saldo de 2.000.000 al 31 de octubre
- **THEN** el reporte arranca con un saldo inicial de 2.000.000 y muestra solo los movimientos de ese tercero
