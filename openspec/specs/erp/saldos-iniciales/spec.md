# saldos-iniciales Specification

## Purpose
Permite cargar los saldos de apertura de una empresa a una fecha de corte, con un comprobante de saldos iniciales que cuadra y que deja protegido el período de corte. Así el primer balance del sistema coincide con el del sistema anterior.

## Requirements

### Requirement: Carga de saldos iniciales
El sistema SHALL cargar saldos iniciales a una fecha de corte, desde un formulario o desde un archivo CSV o XLSX. Cada línea tiene cuenta, tercero, centro de costo, débito y crédito. Cada línea MUST cumplir dos condiciones:
- usar una cuenta que acepte movimientos;
- traer tercero cuando la cuenta lo exige.

La carga SHALL generar un único comprobante de tipo apertura («SI») con la fecha de corte.

#### Scenario: Carga que cuadra
- **WHEN** se cargan al 31 de diciembre de 2025 los siguientes saldos:
  - 111005 Bancos, débito 50.000.000;
  - 130505 a cargo de tres clientes, débito 30.000.000;
  - 220505 a favor de dos proveedores, crédito 20.000.000;
  - 310505 Capital, crédito 60.000.000.
- **THEN** se crea el comprobante SI-2025-12-31 por 80.000.000 de débitos y 80.000.000 de créditos, y el balance de comprobación al 1 de enero de 2026 muestra esos saldos como saldo inicial

#### Scenario: Cartera sin tercero
- **WHEN** una línea de saldos iniciales a la 130505 no trae tercero
- **THEN** la vista previa marca la línea con el error «La cuenta 130505 exige tercero» y la carga no se puede aplicar

### Requirement: Diferencia de la carga
Si los débitos y los créditos de la carga no son iguales, la vista previa SHALL advertir la diferencia. Al aplicar, la diferencia SHALL registrarse en la cuenta configurada para el ajuste de saldos iniciales, que por defecto es la 370510 «Ajustes por saldos iniciales».

#### Scenario: Carga descuadrada
- **WHEN** los débitos suman 80.000.000 y los créditos 79.500.000
- **THEN** la vista previa advierte una diferencia de 500.000, y al aplicar, el comprobante incluye un crédito de 500.000 a la 370510

### Requirement: Protección del período de corte
Al aplicar la carga, el período que contiene la fecha de corte SHALL quedar cerrado con el motivo «saldos iniciales».

#### Scenario: Registrar un documento antes del corte
- **WHEN** después de cargar saldos al 31 de diciembre de 2025 se intenta emitir una factura con fecha 20 de diciembre de 2025
- **THEN** el sistema la rechaza porque el período 2025-12 está cerrado

### Requirement: Recarga de saldos iniciales
El sistema SHALL permitir reemplazar la carga mientras no existan comprobantes contabilizados después de la fecha de corte. Al reemplazar, el comprobante anterior MUST reversarse y la operación MUST quedar en la auditoría.

#### Scenario: Recarga sin movimientos posteriores
- **WHEN** se corrige el saldo de bancos y se vuelve a cargar antes de registrar cualquier documento de 2026
- **THEN** el comprobante SI anterior queda anulado con su reverso, se crea uno nuevo con los saldos corregidos y el período de corte vuelve a quedar cerrado

#### Scenario: Recarga con movimientos posteriores
- **WHEN** ya existe una factura contabilizada el 5 de enero de 2026
- **THEN** el sistema rechaza la recarga e indica que los ajustes se hacen con un comprobante de ajuste
