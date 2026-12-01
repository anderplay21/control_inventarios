# reportes-fiscales Specification

## Purpose
Resume los impuestos y retenciones de un período desde la contabilidad y prepara los borradores de las declaraciones de IVA (Formulario 300) y de retención en la fuente (Formulario 350), mostrando siempre su diferencia frente a los saldos contables.

## Requirements

### Requirement: Reporte de impuestos y retenciones
El sistema SHALL generar, para un período, una pestaña de ventas y otra de compras con una fila por impuesto o retención: nombre, tipo, tarifa, base gravable, impuesto, base de devoluciones, impuesto de devoluciones y saldo (impuesto menos impuesto de devoluciones).

#### Scenario: IVA generado con devolución
- **WHEN** en noviembre de 2026 se facturaron 50.000.000 de base con IVA 19 % (9.500.000) y se emitió una nota crédito de 2.000.000 de base (380.000 de IVA)
- **THEN** la fila «IVA 19 %» de ventas muestra base 50.000.000, impuesto 9.500.000, base de devoluciones 2.000.000, impuesto de devoluciones 380.000 y saldo 9.120.000

#### Scenario: Diferencia contra la contabilidad
- **WHEN** un comprobante manual acreditó 100.000 a 240805 «IVA generado» sin base
- **THEN** el reporte muestra una diferencia de 100.000 entre el total del impuesto y el saldo contable de la cuenta

### Requirement: Renglones configurables por año
El sistema SHALL guardar por formulario (300 y 350) y por año los renglones con su número, descripción, tipo (base, valor o fórmula) y origen (impuestos, conceptos de retención o cuentas, con signo). Los renglones sin origen configurado MUST mostrarse en cero y marcados «sin configurar».

#### Scenario: Renglón sin configurar
- **WHEN** el renglón de «IVA por importaciones» del 300 de 2026 no tiene origen
- **THEN** el borrador lo muestra en cero con la marca «sin configurar»

### Requirement: Borrador del Formulario 300
El sistema SHALL calcular el borrador de la declaración de IVA para el bimestre o cuatrimestre que corresponda a la periodicidad de la empresa, con los valores redondeados al múltiplo de mil más cercano, y MUST permitir ver el valor sin redondear de cada renglón.

#### Scenario: Saldo a pagar
- **WHEN** en el bimestre noviembre–diciembre de 2026 el IVA generado neto es 9.120.400 y el IVA descontable 4.350.700
- **THEN** el borrador muestra IVA generado 9.120.000, descontable 4.351.000 y saldo a pagar 4.769.000

#### Scenario: Periodicidad cuatrimestral
- **WHEN** la empresa declara IVA cuatrimestral y se pide el período que incluye noviembre de 2026
- **THEN** el borrador cubre septiembre a diciembre de 2026

### Requirement: Borrador del Formulario 350
El sistema SHALL calcular el borrador mensual de retención en la fuente con, por concepto, la base y el valor retenido, separando personas jurídicas y naturales cuando el formulario lo exige, más las retenciones de IVA y las autorretenciones, con el total a pagar redondeado al múltiplo de mil.

#### Scenario: Honorarios y compras
- **WHEN** en octubre de 2026 se practicaron retenciones por honorarios a personas jurídicas sobre una base de 10.000.000 (1.100.000) y por compras sobre 40.000.000 (1.000.000)
- **THEN** el borrador muestra esas bases y valores en sus renglones y un total de retenciones de 2.100.000

### Requirement: Instantánea del borrador
El usuario SHALL poder guardar una instantánea del borrador de un formulario y período, con usuario y fecha, y descargarla en Excel o PDF. El sistema MUST NOT presentar la declaración ante la DIAN.

#### Scenario: Comparar con lo presentado
- **WHEN** se guardó la instantánea del 350 de octubre y luego se registra un ajuste en octubre
- **THEN** el borrador recalculado muestra la diferencia frente a la instantánea guardada
