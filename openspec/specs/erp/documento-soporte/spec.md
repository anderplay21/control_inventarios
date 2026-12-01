# documento-soporte Specification

## Purpose
Emite el documento soporte de las compras a personas no obligadas a facturar, con numeración autorizada por la DIAN y código único, y su nota de ajuste, para que esos costos y gastos sean deducibles y queden contabilizados.

## Requirements

### Requirement: Resolución del documento soporte
El sistema SHALL permitir registrar resoluciones DIAN de tipo «Documento soporte» y «Nota de ajuste al documento soporte», con prefijo, rango, vigencia, ambiente y PIN del software. El número de cada documento MUST tomarse de la resolución vigente de forma atómica y MUST rechazarse cuando la resolución esté vencida o agotada.

#### Scenario: Resolución agotada
- **WHEN** la resolución de documento soporte llegó al último número del rango
- **THEN** el sistema rechaza el documento indicando que la resolución está agotada

#### Scenario: Numeración concurrente
- **WHEN** dos usuarios emiten un documento soporte al mismo tiempo
- **THEN** reciben números consecutivos distintos dentro del rango

### Requirement: Solo para no obligados a facturar
El documento soporte SHALL emitirse solo a terceros marcados como no obligados a facturar. Si el tercero no tiene la marca, el sistema MUST pedir confirmación explícita y registrar quién confirmó; si el tercero es responsable de IVA, MUST rechazarlo.

#### Scenario: Proveedor responsable de IVA
- **WHEN** se intenta emitir un documento soporte a un tercero responsable de IVA
- **THEN** el sistema lo rechaza e indica registrar la factura de compra del proveedor

### Requirement: Contenido del documento soporte
El documento soporte SHALL tener proveedor, fecha de la operación, forma y medio de pago, líneas (cuenta, descripción, cantidad, valor, descuento, impuesto, centro de costo), retenciones y orden de compra opcional, y se contabiliza como una factura de compra.

#### Scenario: Compra a persona natural
- **WHEN** se emite un documento soporte por servicios de transporte de 800.000 a una persona natural no declarante, con ReteFuente de transporte de carga del 1 %
- **THEN** el asiento debita la cuenta de fletes por 800.000 y acredita 236525 por 8.000 y 220505 por 792.000

### Requirement: Código único y estado DIAN
Cada documento soporte SHALL tener su CUDS calculado con la fórmula del anexo técnico y quedar en estado «Por transmitir». La transmisión a la DIAN MUST quedar declarada como interfaz sin implementar y el sistema MUST NOT mostrar el documento como transmitido.

#### Scenario: Documento emitido
- **WHEN** se emite un documento soporte
- **THEN** tiene número de la resolución, CUDS y estado «Por transmitir»

### Requirement: Pago del documento soporte
El documento soporte SHALL tener saldo por pagar y aparecer entre las facturas por pagar del proveedor igual que una factura de compra.

#### Scenario: Pagarlo desde egresos
- **WHEN** se registra un egreso al proveedor del documento soporte
- **THEN** el documento aparece en la tabla de facturas por pagar

### Requirement: Nota de ajuste al documento soporte
Un documento soporte SHALL poder corregirse con una nota de ajuste que indique el documento asociado, el tipo de nota y el motivo, numerada con su propia resolución y con CUDS. La nota MUST contabilizarse en sentido contrario por el valor ajustado y disminuir el saldo del documento.

#### Scenario: Ajuste por valor
- **WHEN** se emite una nota de ajuste de 100.000 sobre un documento soporte de 800.000 con ReteFuente del 1 %
- **THEN** el asiento debita 220505 por 99.000 y 236525 por 1.000 y acredita la cuenta de fletes por 100.000

#### Scenario: Sin motivo
- **WHEN** se intenta emitir la nota sin motivo
- **THEN** el sistema no la emite y pide el motivo

### Requirement: PDF del documento soporte
El sistema SHALL generar el PDF del documento soporte y de su nota de ajuste con los datos de la empresa como adquiriente, el proveedor, la resolución, el número, el CUDS, las líneas, las retenciones y los totales.

#### Scenario: Descargar PDF
- **WHEN** se descarga el PDF de un documento soporte
- **THEN** el PDF muestra el número, la resolución y el CUDS
