# certificados-retencion Specification

## Purpose
Expide los certificados de las retenciones que la empresa practicó a sus terceros, individualmente o en lote, y los envía por correo con constancia de cada envío.

## Requirements

### Requirement: Certificado por tercero
El sistema SHALL generar en PDF el certificado de un tercero para un año o período y un tipo (retención en la fuente, de IVA o de ICA), con los datos del agente retenedor, los del tercero, por concepto la base, la tarifa y el valor retenido, el total, la ciudad donde se consignó y la fecha de expedición. Solo MUST incluir retenciones practicadas, no las soportadas.

#### Scenario: Certificado anual de retención en la fuente
- **WHEN** a «Consultores ABC S.A.S.» se le retuvieron en 2026 2.640.000 por honorarios sobre 24.000.000 y 75.000 por compras sobre 3.000.000
- **THEN** el certificado de 2026 muestra los dos conceptos con base, tarifa (11 % y 2,5 %) y valor, y un total retenido de 2.715.000

#### Scenario: Retención de ICA por municipio
- **WHEN** se genera el certificado de ReteICA de 2026 de un proveedor con retenciones en Bogotá y en Medellín
- **THEN** el certificado separa los valores por municipio

### Requirement: Generación y envío masivo
El sistema SHALL listar los terceros con retenciones practicadas mayores que cero en el período y tipo elegidos, permitir seleccionarlos, generar todos los certificados en un ZIP y enviarlos al correo de cada tercero. Cada envío MUST quedar registrado con tercero, tipo, período, correo, fecha y resultado.

#### Scenario: Tercero sin correo
- **WHEN** se envían 40 certificados y 3 terceros no tienen correo
- **THEN** se envían 37, los 3 quedan «sin enviar» con el motivo y pueden descargarse en el ZIP

#### Scenario: Reenvío
- **WHEN** se reenvía el certificado de un tercero que ya lo recibió
- **THEN** se registra un segundo envío sin borrar el primero
