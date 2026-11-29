# pagos-egresos-consulta Specification

## Purpose

Da acceso a los comprobantes de egreso desde el menú Gastos, con listado, filtros, detalle y PDF, para consultar todo el dinero que sale de la empresa.

## Requirements

### Requirement: Menú Gastos
El menú del ERP SHALL tener una sección «Gastos» con la opción «Pagos», que abre el listado de comprobantes de egreso. La opción MUST mostrarse solo a usuarios con permiso para ver pagos o tesorería.

#### Scenario: Usuario con permiso
- **WHEN** un usuario con permiso de pagos entra al ERP
- **THEN** ve la sección Gastos con la opción Pagos

#### Scenario: Usuario sin permiso
- **WHEN** un usuario sin permisos de pagos ni de tesorería entra al ERP
- **THEN** no ve la opción Pagos y la API le responde 403

### Requirement: Listado de egresos
El listado SHALL mostrar número, fecha, proveedor, identificación, cuenta bancaria, tipo, valor neto y estado, ordenado por fecha y número descendentes, con paginación.

#### Scenario: Orden por omisión
- **WHEN** se abre el listado
- **THEN** el egreso más reciente aparece primero

### Requirement: Filtros combinables
El listado SHALL filtrar por identificación, proveedor, rango de fechas, cuenta bancaria, tipo, estado y rango de monto, combinados entre sí. Los filtros MUST conservarse en la URL y existir un botón «Limpiar filtros».

#### Scenario: Filtros combinados
- **WHEN** se filtra por la cuenta de Bancolombia, estado «Aplicado» y monto entre 1.000.000 y 5.000.000
- **THEN** solo aparecen los egresos que cumplen las tres condiciones

#### Scenario: Sin resultados
- **WHEN** ningún egreso cumple los filtros
- **THEN** la API responde 200 con lista vacía y la pantalla muestra el estado vacío con «Limpiar filtros»

### Requirement: Detalle del egreso
El detalle SHALL mostrar los datos generales, las facturas pagadas con su monto o las líneas de cuenta, las retenciones (indicando las asumidas), los totales bruto, retenciones y neto, el asiento contable, el estado y, si está anulado, el motivo, quién y cuándo. Cada factura MUST enlazar a su detalle en cuentas por pagar.

#### Scenario: Egreso anulado
- **WHEN** se abre un egreso anulado
- **THEN** se ve el motivo, el usuario y la fecha de anulación, y no se ofrece anular de nuevo

### Requirement: PDF del egreso
El sistema SHALL generar el PDF del comprobante de egreso con la empresa, el proveedor, el número, la fecha, la cuenta, las facturas o líneas, las retenciones, los totales, las notas y un espacio de firma de recibido. Los comentarios internos MUST NOT aparecer en el PDF.

#### Scenario: Comentarios internos
- **WHEN** el egreso tiene un comentario interno y notas para el proveedor
- **THEN** el PDF contiene las notas y no el comentario

### Requirement: Comentarios internos
El detalle SHALL permitir agregar comentarios internos con usuario y fecha.

#### Scenario: Agregar comentario
- **WHEN** un usuario agrega «Pago autorizado por gerencia»
- **THEN** el comentario aparece con su nombre y la hora
