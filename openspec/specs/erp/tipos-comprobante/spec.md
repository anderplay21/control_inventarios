# tipos-comprobante Specification

## Purpose
Permite que cada empresa defina sus tipos de comprobante contable y sus numeraciones, en vez de depender de una lista fija en el código, y que el comprobante manual se numere, valide y clasifique con ese catálogo.

## Requirements

### Requirement: Catálogo de tipos de comprobante
El sistema SHALL mantener por empresa un catálogo de tipos de comprobante con código, nombre, prefijo de su numeración preferida, estado activo y la marca de tipo de sistema. Cada empresa MUST arrancar con los tipos CD, RC, CE, AC, SI, CA, TR, CSC, CSV, DTB, A, AE, AR, CPC, CPP, D, IMP, ING, NO, PV y RET. El código MUST ser único dentro de la empresa.

#### Scenario: Empresa nueva
- **WHEN** se siembra la contabilidad de una empresa nueva
- **THEN** la pantalla Tipos de comprobante lista los 21 tipos, y AC aparece como «Ajuste contable» con prefijo AC

#### Scenario: Código repetido
- **WHEN** el usuario crea un tipo con código «D» y ya existe «D Depreciaciones»
- **THEN** el sistema rechaza la creación indicando que el código ya existe

### Requirement: Tipos creados por el usuario
El usuario con permiso de parametrización SHALL poder crear tipos nuevos con nombre y código, y editar el nombre de cualquier tipo. Un tipo de sistema MUST NOT poder borrarse ni cambiar de código. Un tipo con comprobantes MUST NOT borrarse; solo desactivarse.

#### Scenario: Tipo nuevo
- **WHEN** el contador crea el tipo «LEA Leasing» y registra un comprobante con él
- **THEN** el comprobante queda numerado `LEA-2026-000001`

#### Scenario: Borrar un tipo usado
- **WHEN** se intenta borrar el tipo PV que tiene 12 comprobantes
- **THEN** el sistema lo impide y ofrece desactivarlo

#### Scenario: Tipo inactivo
- **WHEN** el tipo PV está desactivado
- **THEN** no aparece en el formulario de comprobante manual, y sus comprobantes siguen visibles en los libros

### Requirement: Numeraciones contables
Cada tipo SHALL tener una o más numeraciones con nombre, prefijo y siguiente número, y exactamente una MUST ser la preferida. El siguiente número MUST poder subirse pero MUST NOT poder bajarse por debajo del último emitido. El prefijo MUST NOT cambiarse si la numeración ya emitió números.

#### Scenario: Siguiente número por omisión
- **WHEN** la numeración AC emitió hasta `AC-2026-000041`
- **THEN** la pantalla muestra 42 como siguiente número

#### Scenario: Bajar el consecutivo
- **WHEN** el usuario cambia el siguiente número de AC de 42 a 30
- **THEN** el sistema lo rechaza indicando que ya se emitió hasta el 41

#### Scenario: Cambiar la preferida
- **WHEN** el tipo AC tiene las numeraciones «AC» y «AJ-NIIF» y se marca «AJ-NIIF» como preferida
- **THEN** «AC» deja de ser preferida y el siguiente comprobante AC sin numeración explícita sale con prefijo AJ-NIIF

### Requirement: Compatibilidad con los comprobantes existentes
Los comprobantes que ya existen SHALL quedar asociados a un tipo del catálogo sin cambiar su número. Los documentos que hoy contabilizan solos (facturas, recibos, POS, WMS) MUST seguir numerando con el mismo prefijo que hoy.

#### Scenario: Comprobante de recaudo anterior
- **WHEN** arranca el sistema con un comprobante `RC-2026-000315` de tipo INGRESO
- **THEN** queda con tipo «RC Comprobante de ingreso» y su número no cambia

#### Scenario: Factura después del cambio
- **WHEN** se emite una factura de venta luego de desplegar este cambio y el último CD del año era `CD-2026-000900`
- **THEN** su asiento sale como `CD-2026-000901`

### Requirement: Comprobante contable manual
El formulario de comprobante manual SHALL pedir fecha, tipo, numeración (la preferida por omisión), código y observaciones, y por cada línea cuenta, tercero, número de documento, descripción, centro de costo, débito y crédito. El número MUST asignarlo el sistema. Los tipos CA y SI MUST NOT estar disponibles en el formulario manual.

#### Scenario: Tipo de cierre no disponible
- **WHEN** el usuario despliega la lista de tipos del comprobante manual
- **THEN** CA y SI no aparecen

### Requirement: Validaciones del comprobante manual
El comprobante manual MUST rechazarse si está descuadrado, si alguna línea usa una cuenta agrupadora, si una línea tiene débito y crédito a la vez, si el período está cerrado o si una cuenta que maneja tercero no lo tiene.

#### Scenario: Ajuste cuadrado
- **WHEN** se registra un AC con 519530 «Útiles y papelería» débito 250.000 y 110505 «Caja general» crédito 250.000, fecha 15-nov-2026
- **THEN** el comprobante se guarda con número `AC-2026-…` y aparece en el libro diario

#### Scenario: Descuadrado
- **WHEN** las líneas suman débito 250.000 y crédito 240.000
- **THEN** el sistema no guarda y muestra una diferencia de 10.000

#### Scenario: Cuenta agrupadora
- **WHEN** una línea usa la cuenta 1105 «CAJA»
- **THEN** el sistema rechaza el comprobante indicando que esa cuenta no acepta movimientos

#### Scenario: Cuenta con tercero obligatorio
- **WHEN** una línea a 130505 «Clientes nacionales» no tiene tercero
- **THEN** el sistema rechaza el comprobante pidiendo el tercero de esa línea

#### Scenario: Guardar y crear otro
- **WHEN** el usuario guarda con «Guardar y crear otro»
- **THEN** el comprobante se guarda y el formulario queda vacío con el mismo tipo y numeración
