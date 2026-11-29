# catalogo-cuentas Specification

## Purpose
Define el plan de cuentas de cada empresa:
- su precarga con el PUC colombiano, en nivel operativo o completo;
- la importación de un catálogo propio con vista previa;
- su exportación;
- las reglas que mantienen coherente la jerarquía de códigos.

## Requirements

### Requirement: Precarga del PUC
El sistema SHALL ofrecer dos niveles de precarga del PUC:
- **operativo**: las subcuentas necesarias para operar;
- **completo**: clases, grupos y cuentas de 4 dígitos del Decreto 2650, más las subcuentas operativas.

La precarga MUST ser idempotente y MUST NOT modificar cuentas que ya existen en la empresa.

#### Scenario: Precarga completa sobre una empresa operativa
- **WHEN** una empresa sembrada en nivel operativo pide la precarga completa
- **THEN** se agregan las cuentas que faltan, como la 1120 «Cuentas de ahorro» y la 1435 «Mercancías no fabricadas por la empresa»; las existentes conservan su nombre, aunque la empresa lo haya cambiado

#### Scenario: Cuentas de 4 dígitos
- **WHEN** termina la precarga completa
- **THEN** las cuentas de 4 dígitos que vienen del archivo quedan como agrupadoras y no aceptan movimientos

### Requirement: Jerarquía por código
El padre de cada cuenta SHALL ser la cuenta existente con el prefijo más largo de su código. Si la cuenta no indica tipo y naturaleza, SHALL tomarlos de su clase:

| Clase | Tipo | Naturaleza |
|---|---|---|
| 1 | Activo | Débito |
| 2 | Pasivo | Crédito |
| 3 | Patrimonio | Crédito |
| 4 | Ingreso | Crédito |
| 5, 6 y 7 | Egreso | Débito |
| 8 | Orden | Débito |
| 9 | Orden | Crédito |

Una cuenta con movimientos MUST NOT poder pasar a agrupadora.

#### Scenario: Subcuenta sin padre
- **WHEN** se intenta crear la 41359505 y no existe ninguna cuenta que empiece por 4135
- **THEN** el sistema la rechaza indicando que falta la cuenta padre

#### Scenario: Agrupar una cuenta con movimientos
- **WHEN** se intenta marcar como agrupadora la 110505, que tiene movimientos
- **THEN** el sistema lo rechaza

### Requirement: Importación del catálogo
El sistema SHALL importar cuentas desde CSV o XLSX con las columnas `codigo` y `nombre`, y como opcionales `tipo`, `naturaleza`, `acepta_movimientos` y `exige_tercero`.

La importación SHALL tener una vista previa que muestre, por fila, la acción (crear, actualizar nombre o sin cambio) y los errores, sin escribir nada. Aplicar SHALL ser todo o nada.

Las cuentas que no vienen en el archivo MUST NOT borrarse.

#### Scenario: Vista previa con errores
- **WHEN** se previsualiza un archivo de 300 filas donde la fila 41 tiene el código «13A505» y la fila 77 repite la 110505
- **THEN** la vista previa marca esas dos filas con su error, muestra la acción del resto y no guarda nada

#### Scenario: Aplicar con errores
- **WHEN** se intenta aplicar ese mismo archivo
- **THEN** el sistema no aplica ninguna fila y devuelve los mismos errores

#### Scenario: Padre en el mismo archivo
- **WHEN** el archivo trae la 5195 y la 519530, y ninguna de las dos existe todavía
- **THEN** ambas se crean y la 519530 queda como hija de la 5195

### Requirement: Exportación del catálogo
El sistema SHALL exportar el plan de cuentas de la empresa a XLSX con las columnas código, nombre, tipo, naturaleza, nivel, cuenta padre, acepta movimientos, exige tercero y estado. El formato MUST poder importarse de nuevo sin cambios.

#### Scenario: Ida y vuelta
- **WHEN** se exporta el catálogo y se importa el mismo archivo sin editarlo
- **THEN** la vista previa marca todas las filas «sin cambio»
