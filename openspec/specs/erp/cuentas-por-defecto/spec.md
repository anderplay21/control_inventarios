# cuentas-por-defecto Specification

## Purpose
Define en qué orden el motor contable elige la cuenta de cada línea automática: cuenta explícita, cuenta del ítem, cuenta del tercero y, por último, la parametrización general. También define cómo se vuelven a contabilizar los periodos abiertos cuando esa configuración cambia.

## Requirements

### Requirement: Orden de resolución de cuentas
Para cada línea de un asiento automático, el sistema SHALL usar la primera cuenta disponible en este orden:
1. la cuenta explícita de la línea;
2. la cuenta del ítem para ese papel;
3. la cuenta del tercero para ese papel;
4. la regla contable específica de la condición;
5. la regla contable general.

Los niveles 2 y 3 SHALL aplicarse solo a documentos con fecha igual o posterior a la fecha de vigencia configurada. Si no hay fecha configurada, MUST NOT aplicarse.

#### Scenario: Cliente con cuenta de cartera propia
- **WHEN** la vigencia es el 1 de enero de 2026, el cliente «Grupo Éxito» tiene como cuenta CxC la 130510 «Clientes grandes superficies» y se le emite una factura el 10 de febrero de 2026
- **THEN** la línea de cartera va a la 130510 y no a la 130505 de la regla general

#### Scenario: Antes de la vigencia
- **WHEN** a ese mismo cliente se le emite una factura con fecha 20 de diciembre de 2025, en un período abierto
- **THEN** la línea de cartera va a la 130505

#### Scenario: Ítem con cuenta de ingreso propia
- **WHEN** la referencia «ERP:SERV-TRANSP» tiene como cuenta de ingreso la 414505 «Servicio de transporte de carga» y se factura esa referencia
- **THEN** la línea de ingreso de esa referencia va a la 414505, y las demás líneas usan la regla

#### Scenario: Cuenta propia agrupadora
- **WHEN** la cuenta propia configurada en un tercero es una cuenta agrupadora
- **THEN** el sistema rechaza guardar esa configuración del tercero

### Requirement: Cuentas por ítem
El sistema SHALL permitir configurar, por módulo de origen y referencia del ítem, cuatro cuentas opcionales: ingreso, inventario, costo de venta y devolución. El ERP MUST NOT depender del catálogo de ítems del módulo de origen para esta configuración.

#### Scenario: Ítem del WMS
- **WHEN** se configura la referencia «WMS:LLANTA-295» con la cuenta de inventario 143505 y la de costo 613505, y el WMS registra la salida de esa referencia
- **THEN** el asiento debita la 613505 y acredita la 143505

### Requirement: Origen de la cuenta en cada línea
Cada línea de un asiento automático SHALL registrar:
- su papel;
- su condición;
- la referencia del ítem;
- de qué nivel de la jerarquía salió la cuenta.

Cada comprobante automático SHALL registrar su evento.

#### Scenario: Consulta del asiento
- **WHEN** se consulta el asiento de la factura del escenario «Cliente con cuenta de cartera propia»
- **THEN** la línea de cartera indica el papel «cartera» y el origen «tercero»

### Requirement: Recontabilización de periodos abiertos
El sistema SHALL volver a resolver las cuentas de las líneas automáticas desde una fecha, solo en periodos abiertos, y solo en las líneas que tienen papel y no tienen cuenta fija.

El proceso SHALL tener una vista previa que liste las líneas cuya cuenta cambia, con la cuenta anterior, la cuenta nueva y el importe.

Al aplicar, los importes MUST NOT cambiar. Cada comprobante modificado MUST quedar en la auditoría con el antes y el después. Los periodos cerrados MUST reportarse como omitidos.

#### Scenario: Cambio de la cuenta de un cliente
- **WHEN** se asigna la 130510 al cliente «Grupo Éxito», se recontabiliza desde el 1 de octubre de 2026 con octubre cerrado y noviembre abierto, y el cliente tiene facturas en los dos meses
- **THEN** la vista previa lista solo las líneas de cartera de noviembre; al aplicar, esas líneas pasan a la 130510, los totales de cada comprobante no cambian y octubre aparece como omitido

#### Scenario: Línea con cuenta elegida por el usuario
- **WHEN** un recibo de «Otros ingresos» acreditó la 421005, elegida por el usuario
- **THEN** la recontabilización no cambia esa línea
