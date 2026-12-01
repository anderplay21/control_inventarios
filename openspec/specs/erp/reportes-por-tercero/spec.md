# reportes-por-tercero Specification

## Purpose
Muestra los saldos y movimientos contables por tercero, que son la base de la conciliación de cartera y proveedores, de la exógena y de los certificados de retención.

## Requirements

### Requirement: Auxiliar por tercero
El sistema SHALL generar el auxiliar de un tercero obligatorio entre dos fechas, opcionalmente limitado a un rango de cuentas, con el saldo inicial de cada cuenta, cada movimiento con su fecha, comprobante, documento, descripción, débito y crédito, y el saldo corriente. Sin tercero elegido el reporte MUST NOT generarse.

#### Scenario: Cartera de un cliente
- **WHEN** «Transportes Andinos S.A.S.» tenía saldo 5.000.000 en 130505 al 1-oct-2026, en octubre se le facturó 2.380.000 y pagó 4.000.000
- **THEN** el auxiliar de octubre muestra saldo inicial 5.000.000, los dos movimientos y saldo final 3.380.000

#### Scenario: Sin tercero
- **WHEN** se intenta generar el auxiliar sin elegir tercero
- **THEN** el sistema pide elegir el tercero

### Requirement: Balance de prueba por tercero
El sistema SHALL generar el balance de prueba con, dentro de cada cuenta, una fila por tercero con saldo inicial, débito, crédito y saldo final. Los movimientos sin tercero MUST mostrarse en una fila «Sin tercero» de su cuenta, y los subtotales de cada cuenta MUST coincidir con el balance de prueba general.

#### Scenario: Movimientos sin tercero
- **WHEN** 220505 tiene 18.000.000 de saldo, 17.400.000 con tercero y 600.000 de un comprobante histórico sin tercero
- **THEN** la cuenta 220505 muestra sus terceros y una fila «Sin tercero» por 600.000, con subtotal 18.000.000

### Requirement: Movimientos por cuenta agrupados por tercero
El sistema SHALL generar, para una cuenta obligatoria y un rango de fechas, los movimientos agrupados por tercero con subtotales por tercero y total de la cuenta.

#### Scenario: Retenciones practicadas
- **WHEN** se generan los movimientos de 236515 de 2026 agrupados por tercero
- **THEN** cada proveedor al que se le retuvo aparece con sus movimientos y su subtotal, y el total coincide con el saldo crédito del año de 236515
