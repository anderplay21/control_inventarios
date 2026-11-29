# pagos-egresos-registro Specification

## Purpose

Registra el dinero que sale de la empresa como un comprobante de egreso, ya sea pago de facturas de proveedor, anticipo o pago directo a cuentas contables, y mantiene consistentes las cuentas por pagar, los bancos y la contabilidad, incluida su anulación.

## Requirements

### Requirement: Proveedor registrado obligatorio
Todo egreso nuevo SHALL pertenecer a un tercero registrado de la empresa. Un egreso sin tercero MUST rechazarse.

#### Scenario: Sin tercero
- **WHEN** se intenta guardar un egreso escribiendo un nombre de proveedor que no está registrado como tercero
- **THEN** el sistema lo rechaza y pide elegir un tercero existente

### Requirement: Datos generales del egreso
El formulario SHALL pedir el tipo de egreso, la cuenta bancaria o caja de origen, la fecha, la forma y el medio de pago, la moneda y el centro de costo. La cuenta, la fecha y el tipo MUST ser obligatorios.

#### Scenario: Cuenta faltante
- **WHEN** se intenta guardar sin elegir la cuenta bancaria
- **THEN** el sistema no guarda y pide elegirla

### Requirement: Tipos de egreso
El egreso SHALL ser de uno de tres tipos: «Pago a facturas de proveedor», «Anticipo a proveedor» o «Pago a cuentas contables». El tipo MUST determinar qué secciones muestra el formulario y cómo se contabiliza.

#### Scenario: Cambio de tipo
- **WHEN** el usuario cambia el tipo de «Pago a facturas de proveedor» a «Pago a cuentas contables»
- **THEN** se oculta la tabla de facturas por pagar y aparecen las líneas de cuenta contable y las retenciones

### Requirement: Facturas por pagar del proveedor
En «Pago a facturas de proveedor», al elegir el tercero, el sistema SHALL cargar sus facturas de compra con saldo pendiente en la moneda del egreso, incluidas las que coinciden por NIT normalizado aunque no tengan `tercero_id`.

#### Scenario: Factura antigua por NIT
- **WHEN** el proveedor con NIT 800.200.300-1 tiene una factura guardada solo con el NIT «800200300»
- **THEN** la factura aparece en la tabla de facturas por pagar

#### Scenario: Otra moneda
- **WHEN** el proveedor tiene una factura en USD y el egreso es en COP
- **THEN** esa factura no aparece

### Requirement: Monto a pagar por factura
Cada factura cargada SHALL tener un campo «Monto a pagar». El valor MUST ser mayor que cero y no superar el saldo pendiente, y el egreso MUST aplicar dinero al menos a una factura. Un monto mayor que el saldo MUST rechazar el egreso completo sin modificar nada.

#### Scenario: Pago total y abono en el mismo egreso
- **WHEN** se pagan 2.380.000 a la factura FC-501 (saldo 2.380.000) y 1.000.000 a la FC-507 (saldo 3.570.000)
- **THEN** el egreso queda por 3.380.000, FC-501 pasa a «Pagada» y FC-507 queda «Parcialmente pagada» con saldo 2.570.000

#### Scenario: Monto mayor que el saldo
- **WHEN** se ingresan 4.000.000 para una factura con saldo 3.570.000
- **THEN** el sistema rechaza el egreso indicando el saldo máximo y no cambia ni la factura ni el banco

### Requirement: Contabilización del pago a facturas
El pago a facturas SHALL contabilizarse con el evento `PAGO_PROVEEDOR`: débito a la cuenta de proveedores y crédito a la cuenta contable de la cuenta bancaria, con el tercero del egreso en cada línea.

#### Scenario: Asiento del pago
- **WHEN** se registra un egreso de 3.380.000 desde la cuenta de Bancolombia (111005) a dos facturas
- **THEN** se crea un comprobante `CE` con débito 220505 por 3.380.000 y crédito 111005 por 3.380.000, ambas líneas con el tercero del proveedor

### Requirement: Pago a cuentas contables
En «Pago a cuentas contables», cada línea SHALL tener cuenta contable, descripción, cantidad, valor unitario, IVA descontable opcional y centro de costo. La cuenta MUST aceptar movimientos.

#### Scenario: Gasto de arriendo con IVA
- **WHEN** se paga una línea a la cuenta 512010 «Arrendamientos» por 2.000.000 con IVA 19 %
- **THEN** el asiento debita 512010 por 2.000.000 y 240810 por 380.000

#### Scenario: Cuenta agrupadora
- **WHEN** se elige la cuenta 5120 que no acepta movimientos
- **THEN** el sistema rechaza la línea y pide una subcuenta

### Requirement: Retenciones practicadas
En «Anticipo a proveedor» y «Pago a cuentas contables», el egreso SHALL permitir agregar ReteFuente, ReteIVA o ReteICA por concepto, con porcentaje y valor sugeridos desde las reglas tributarias vigentes (base mínima en UVT, municipio y marcas del tercero). El usuario MAY editarlos y el sistema MUST marcar la retención como editada.

#### Scenario: Pago a facturas
- **WHEN** el egreso es de tipo «Pago a facturas de proveedor»
- **THEN** las retenciones se muestran desde cada factura y no se pueden agregar en el egreso

#### Scenario: Honorarios a persona jurídica
- **WHEN** se paga una línea de honorarios por 1.000.000 a un proveedor persona jurídica no autorretenedor
- **THEN** se sugiere ReteFuente del 11 % por 110.000 y el neto a pagar es 890.000

#### Scenario: Base mínima no alcanzada
- **WHEN** se paga una compra por un valor menor que la base mínima vigente de compras
- **THEN** no se sugiere ReteFuente y se muestra el motivo

#### Scenario: Proveedor autorretenedor
- **WHEN** el tercero está marcado como autorretenedor
- **THEN** no se sugiere ReteFuente y se muestra el motivo

#### Scenario: Asiento con retención
- **WHEN** se guarda el pago de honorarios de 1.000.000 con ReteFuente de 110.000
- **THEN** el asiento debita 511095 por 1.000.000 y acredita 236515 por 110.000 y la cuenta bancaria por 890.000

### Requirement: Retención asumida
Cada retención SHALL poder marcarse como asumida. Una retención asumida MUST acreditarse al pasivo de retenciones, debitarse a la cuenta de impuestos asumidos y no reducir el valor neto pagado al proveedor.

#### Scenario: ReteFuente asumida
- **WHEN** se pagan honorarios por 1.000.000 con ReteFuente de 110.000 marcada como asumida
- **THEN** el neto pagado es 1.000.000 y el asiento debita 511095 por 1.000.000 y 531520 por 110.000, y acredita 236515 por 110.000 y la cuenta bancaria por 1.000.000

### Requirement: Neto positivo
El valor neto del egreso (bruto − retenciones no asumidas) MUST ser mayor que cero.

#### Scenario: Retenciones iguales al bruto
- **WHEN** las retenciones suman lo mismo que el valor bruto
- **THEN** el sistema rechaza el egreso

### Requirement: Consecutivo del egreso
Cada egreso SHALL recibir un número único por empresa con el formato `CEG-AAAA-NNNNNN`, asignado por el servidor y sin huecos por concurrencia.

#### Scenario: Dos egresos simultáneos
- **WHEN** dos usuarios guardan un egreso al mismo tiempo
- **THEN** reciben números consecutivos distintos

### Requirement: Movimiento bancario
Cada egreso SHALL crear un movimiento bancario de débito por el valor neto en la cuenta de origen y restar ese valor al saldo contable de la cuenta. Si el saldo queda negativo, el sistema SHALL advertirlo y MUST permitir guardar tras la confirmación del usuario.

#### Scenario: Saldo de la cuenta
- **WHEN** la cuenta tiene saldo contable de 10.000.000 y se registra un egreso con neto de 3.380.000
- **THEN** el saldo contable queda en 6.620.000 y aparece un movimiento de débito «No conciliado» por 3.380.000

#### Scenario: Sobregiro
- **WHEN** el egreso deja la cuenta en −500.000
- **THEN** el sistema muestra la advertencia y guarda solo si el usuario confirma

### Requirement: Período contable abierto
Un egreso MUST rechazarse si su fecha cae en un período contable cerrado.

#### Scenario: Mes cerrado
- **WHEN** se intenta registrar un egreso con fecha de octubre y octubre está cerrado
- **THEN** el sistema lo rechaza indicando que el período está cerrado

### Requirement: Anulación del egreso
Un egreso SHALL poder anularse con un motivo obligatorio. La anulación MUST reversar el asiento, devolver el saldo a cada factura pagada, crear el movimiento bancario contrario y restaurar el saldo contable. Un anticipo con aplicaciones vigentes MUST NOT anularse.

#### Scenario: Anular un pago a dos facturas
- **WHEN** se anula el egreso que pagó FC-501 y abonó FC-507
- **THEN** FC-501 vuelve a saldo 2.380.000, FC-507 a 3.570.000, el egreso queda «Anulado» y el saldo bancario sube 3.380.000

#### Scenario: Anticipo aplicado
- **WHEN** se intenta anular un anticipo que ya se aplicó a una factura
- **THEN** el sistema lo rechaza y pide desaplicarlo primero

#### Scenario: Sin motivo
- **WHEN** se intenta anular sin escribir el motivo
- **THEN** el sistema no anula y pide el motivo

### Requirement: Pagos por la API anterior
`POST /erp/pagos` de tipo pago a una factura de proveedor SHALL crear un egreso de una sola factura con las mismas validaciones. Sin factura MUST responder 422 indicando usar el registro de egresos.

#### Scenario: Sobrepago por la API anterior
- **WHEN** una integración envía un pago de 5.000.000 a una factura con saldo 3.000.000
- **THEN** responde 422 y no registra nada

### Requirement: Facturas de proveedor con tercero
La factura de proveedor SHALL tener referencia al tercero. Las facturas existentes MUST relacionarse con su tercero por NIT normalizado al arrancar, y las que no crucen MUST conservar sus datos de texto.

#### Scenario: Relleno por NIT
- **WHEN** una factura antigua tiene el NIT «800200300-1» y existe el tercero 800200300 en la misma empresa
- **THEN** la factura queda con ese tercero
