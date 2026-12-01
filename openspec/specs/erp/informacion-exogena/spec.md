# informacion-exogena Specification

## Purpose
Prepara los formatos de información exógena que la empresa reporta a la DIAN cada año, a partir de los movimientos contables por tercero y de una configuración de conceptos por formato y año.

## Requirements

### Requirement: Configuración por formato y año
El sistema SHALL permitir configurar, para cada formato (1001, 1003, 1005, 1006, 1007, 1008, 1009 y 2276) y año, los conceptos DIAN con la columna del formato que alimentan, los prefijos de cuentas y la fuente del valor (débitos, créditos, movimiento neto o saldo final), además del tope de cuantías menores del formato. Copiar la configuración de un año al siguiente MUST ser una acción disponible.

#### Scenario: Honorarios en el 1001
- **WHEN** el concepto 5002 del formato 1001 de 2026 toma los débitos de las cuentas 5110 y la columna «pago o abono en cuenta deducible»
- **THEN** el 1001 de 2026 reporta en ese concepto los honorarios de cada tercero

#### Scenario: Copiar al año siguiente
- **WHEN** se copia la configuración de 2026 a 2027
- **THEN** 2027 queda con los mismos conceptos, cuentas y topes, editables sin afectar 2026

### Requirement: Generación por tercero
Para cada formato y año, el sistema SHALL generar una fila por tercero y concepto con los valores de cada columna, tomando los movimientos de las cuentas configuradas agrupados por tercero.

#### Scenario: Retención en el 1001
- **WHEN** a «Consultores ABC S.A.S.» se le pagaron en 2026 honorarios por 24.000.000 con retención practicada de 2.640.000
- **THEN** su fila del concepto 5002 muestra pago 24.000.000 y retención en la fuente practicada 2.640.000

### Requirement: Cuantías menores
Cuando el total de un tercero en un concepto sea inferior al tope configurado del formato y año, el sistema SHALL sumarlo en el tercero 222222222 «CUANTIAS MENORES» en lugar de reportarlo por separado.

#### Scenario: Pago pequeño
- **WHEN** el tope del 1001 es 100.000 y a un tercero se le pagaron 80.000 en el concepto 5004
- **THEN** ese valor se suma a la fila 222222222 del concepto 5004 y el tercero no aparece en el formato

### Requirement: Validaciones del tercero
El sistema SHALL validar cada fila: tipo de documento con su código DIAN, dígito de verificación en NIT, razón social o nombres y apellidos según el tipo de persona, dirección, departamento y municipio para terceros nacionales y país para extranjeros. Los movimientos sin tercero MUST aparecer como error. Las filas con error MUST impedir generar el XML pero MUST NOT impedir el Excel.

#### Scenario: Persona natural sin apellido
- **WHEN** un tercero con cédula 13 no tiene primer apellido
- **THEN** la fila queda con el error «falta primer apellido» y el XML no se genera hasta corregirlo

#### Scenario: Movimiento sin tercero
- **WHEN** la cuenta 5110 tiene 1.200.000 en un comprobante histórico sin tercero
- **THEN** la generación muestra el error «movimiento sin tercero en la cuenta 5110» con el comprobante

### Requirement: Exportación
El sistema SHALL exportar cada formato a Excel y al XML de la versión configurada del formato y año, numerando los envíos con un consecutivo por año y registrando quién y cuándo generó cada envío.

#### Scenario: Segundo envío
- **WHEN** se genera el XML del 1001 de 2026 por segunda vez
- **THEN** el archivo lleva el número de envío 2 y el primero queda en el historial
