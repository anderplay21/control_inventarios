# compras-xml-dian Specification

## Purpose
Carga las facturas electrónicas que reciben las empresas desde su XML, para registrar la factura de compra sin digitarla y sin registrarla dos veces, con la revisión del usuario antes de contabilizar.

## Requirements

### Requirement: Archivos aceptados
El sistema SHALL aceptar un archivo XML de factura electrónica (AttachedDocument con la factura embebida, o Invoice directo) o un ZIP que lo contenga, de hasta 5 MB. Otro tipo de documento MUST rechazarse indicando qué se recibió. El XML MUST leerse sin resolver entidades externas.

#### Scenario: AttachedDocument
- **WHEN** se carga el ZIP que envió el proveedor con el AttachedDocument y el PDF
- **THEN** el sistema extrae la factura embebida y muestra la previsualización

#### Scenario: XML con entidad externa
- **WHEN** se carga un XML que declara una entidad externa
- **THEN** el sistema lo rechaza sin leer la entidad

#### Scenario: Nota crédito en vez de factura
- **WHEN** se carga el XML de una nota crédito
- **THEN** el sistema indica que el documento es una nota crédito y no una factura

### Requirement: Previsualización sin escribir
La carga SHALL mostrar primero una previsualización con proveedor, número, CUFE, fechas, moneda, líneas, impuestos, retenciones y total, sin guardar nada. La factura MUST crearse solo cuando el usuario confirme.

#### Scenario: Cancelar
- **WHEN** el usuario carga un XML y cierra la previsualización sin confirmar
- **THEN** no se crea ninguna factura ni asiento

### Requirement: Validaciones del XML
El sistema MUST rechazar el documento si el adquiriente no es la empresa, si el CUFE ya fue registrado en la empresa o si las líneas e impuestos no cuadran con el total con una tolerancia de un peso.

#### Scenario: Factura ya importada
- **WHEN** se carga un XML cuyo CUFE ya tiene una factura de compra registrada
- **THEN** el sistema lo rechaza e indica la factura existente

#### Scenario: Factura de otra empresa
- **WHEN** el NIT del adquiriente del XML no es el de la empresa
- **THEN** el sistema lo rechaza indicando el NIT encontrado

### Requirement: Proveedor del XML
El sistema SHALL buscar el proveedor por su NIT. Si no existe, MUST proponer crearlo con la razón social, el NIT y el dígito de verificación del XML, y crearlo solo al confirmar.

#### Scenario: Proveedor nuevo
- **WHEN** el NIT del emisor no está registrado como tercero
- **THEN** la previsualización propone crear el tercero como proveedor con los datos del XML

### Requirement: Cuenta propuesta por línea
Cada línea SHALL proponer la cuenta y el centro de costo usados la última vez para el mismo código de ítem o la misma descripción del mismo proveedor. Si no hay antecedente, la línea MUST quedar sin cuenta y el usuario MUST elegirla antes de confirmar. Al confirmar, el sistema SHALL recordar la elección.

#### Scenario: Proveedor recurrente
- **WHEN** se importa la segunda factura del proveedor de energía con la línea «Energía activa»
- **THEN** la línea trae la cuenta 513530 que se eligió en la primera

#### Scenario: Línea sin cuenta
- **WHEN** el usuario intenta confirmar con una línea sin cuenta
- **THEN** el sistema no crea la factura e indica la línea

### Requirement: Factura creada desde el XML
Al confirmar, el sistema SHALL crear la factura de compra con el número y el CUFE del XML, origen «XML», las líneas revisadas y las retenciones del XML (recalculables por el usuario), contabilizarla como cualquier factura de compra y guardar el XML original como adjunto.

#### Scenario: Importación confirmada
- **WHEN** se confirma una factura de 2.380.000 con IVA de 380.000 y sin retenciones
- **THEN** queda una factura de compra «Por pagar» de 2.380.000, con el CUFE del XML, su asiento y el XML adjunto
