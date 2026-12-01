# cierre-anual Specification

## Purpose
Cierra el ejercicio contable cancelando las cuentas de resultado contra la utilidad o pérdida del ejercicio, protege el año cerrado, permite reabrirlo con motivo mientras no esté bloqueado y verifica que los saldos por tercero queden limpios para el año siguiente.

## Requirements

### Requirement: Tabla de cierre contable
La pantalla Cierre contable SHALL mostrar, para el año elegido, los meses 1 a 12 y una fila 13 «Año», cada uno con su estado (abierto, cerrado o bloqueado), su último cierre y su última reapertura. La fila 13 MUST ofrecer «Cerrar año» cuando el año no tiene cierre vigente.

#### Scenario: Año en curso
- **WHEN** el contador abre Cierre contable para 2026 con enero a octubre cerrados
- **THEN** ve octubre «Cerrado», noviembre y diciembre «Abierto» y la fila 13 con el botón «Cerrar año»

### Requirement: Validaciones previas al cierre anual
Antes de cerrar el año, el sistema SHALL verificar en cada mes abierto que no haya comprobantes en borrador ni eventos contables pendientes. Si algún mes falla, el cierre MUST NOT hacer ningún cambio y MUST listar cada mes con su motivo.

#### Scenario: Borrador en diciembre
- **WHEN** se intenta cerrar 2026 con un comprobante en borrador fechado 20-dic-2026
- **THEN** el sistema no cierra ningún mes y dice que diciembre tiene 1 comprobante en borrador

### Requirement: Asiento de cierre anual
Al cerrar el año, el sistema SHALL generar en el período 13, con fecha 31 de diciembre y tipo CA, un comprobante que deje en cero cada cuenta de las clases 4, 5, 6 y 7 por centro de costo, y que lleve la diferencia a la cuenta configurada como utilidad del ejercicio (crédito) o pérdida del ejercicio (débito). Luego MUST dejar los períodos 1 a 13 del año en estado cerrado.

#### Scenario: Año con utilidad
- **WHEN** 2026 tiene 413550 con saldo crédito 500.000.000, 613550 con saldo débito 320.000.000 y 513505 con saldo débito 110.000.000, y se cierra el año
- **THEN** el CA debita 413550 por 500.000.000, acredita 613550 por 320.000.000 y 513505 por 110.000.000, y acredita 360505 «Utilidad del ejercicio» por 70.000.000

#### Scenario: Año con pérdida
- **WHEN** los ingresos del año suman 80.000.000 y los costos y gastos 95.000.000
- **THEN** el CA debita 361005 «Pérdida del ejercicio» por 15.000.000

#### Scenario: Balance de prueba después del cierre
- **WHEN** se genera el balance de prueba de 2026 con la opción «Cierre anual» activada
- **THEN** las cuentas de las clases 4 a 7 muestran saldo final cero y 360505 muestra 70.000.000

#### Scenario: Estado de resultados después del cierre
- **WHEN** se genera el estado de resultados de enero a diciembre de 2026 después del cierre
- **THEN** la utilidad sigue siendo 70.000.000, porque el asiento de cierre no se incluye

#### Scenario: Cierre repetido
- **WHEN** se intenta cerrar 2026 por segunda vez
- **THEN** el sistema lo rechaza indicando que el año ya tiene cierre vigente

### Requirement: Año cerrado protegido
Mientras el año tenga un cierre vigente, el sistema MUST rechazar cualquier asiento con fecha de ese año y MUST rechazar la reapertura de un mes individual de ese año.

#### Scenario: Factura con fecha del año cerrado
- **WHEN** se intenta emitir una factura con fecha 28-dic-2026 después de cerrar 2026
- **THEN** el sistema la rechaza indicando que el período está cerrado

#### Scenario: Reabrir diciembre
- **WHEN** se intenta reabrir diciembre de 2026 con el año cerrado
- **THEN** el sistema pide reabrir primero el año

### Requirement: Reapertura del año
El usuario con permiso de períodos SHALL poder reabrir un año cerrado indicando un motivo. La reapertura MUST reversar el comprobante CA en el período 13 con fecha 31 de diciembre y MUST quedar auditada. Un año bloqueado MUST NOT poder reabrirse.

#### Scenario: Reapertura con motivo
- **WHEN** el contador reabre 2026 con el motivo «Ajuste de provisión de cartera solicitado por revisoría»
- **THEN** el CA queda anulado con su reverso en el período 13, el año queda sin cierre vigente y los meses 1 a 12 siguen cerrados hasta que se reabran uno a uno

#### Scenario: Sin motivo
- **WHEN** se intenta reabrir el año sin motivo
- **THEN** el sistema lo rechaza

#### Scenario: Año bloqueado
- **WHEN** 2025 fue bloqueado después de presentar la declaración de renta y se intenta reabrir
- **THEN** el sistema lo rechaza y sugiere registrar el ajuste en un período abierto

### Requirement: Bloqueo definitivo
El sistema SHALL permitir bloquear un año que tenga cierre vigente, dejando sus 13 períodos en estado bloqueado. Solo un administrador MUST poder hacerlo, y la acción MUST pedir confirmación explícita.

#### Scenario: Bloquear sin cierre
- **WHEN** se intenta bloquear 2026 sin haberlo cerrado
- **THEN** el sistema lo rechaza indicando que primero hay que cerrar el año

### Requirement: Traslado a resultados acumulados
El sistema SHALL permitir trasladar el resultado de un año cerrado a resultados de ejercicios anteriores con un comprobante en una fecha abierta del año siguiente (1 de enero por omisión). El traslado MUST hacerse una sola vez por año mientras esté vigente.

#### Scenario: Traslado de utilidad
- **WHEN** se traslada el resultado de 2026 con utilidad de 70.000.000
- **THEN** se genera un comprobante con fecha 1-ene-2027 que debita 360505 y acredita 370505 «Utilidades acumuladas» por 70.000.000

### Requirement: Cierre de cuentas por tercero
El sistema SHALL ofrecer, por año, una verificación de las cuentas que manejan tercero que muestre por cuenta el saldo total, la suma por tercero, el saldo sin tercero y los terceros con saldo contrario a la naturaleza de la cuenta. El usuario MUST poder reclasificar el saldo sin tercero de una cuenta a un tercero elegido con un comprobante AC.

#### Scenario: Saldo sin tercero
- **WHEN** 130505 tiene saldo 12.500.000 y la suma por tercero es 12.000.000
- **THEN** la verificación muestra 500.000 sin tercero en 130505

#### Scenario: Reclasificar
- **WHEN** el contador reclasifica esos 500.000 al tercero «Transportes Andinos S.A.S.» con fecha 31-ene-2027
- **THEN** se genera un AC que acredita 130505 sin tercero y debita 130505 con ese tercero por 500.000, y la verificación queda sin diferencia

#### Scenario: Saldo contrario
- **WHEN** el proveedor «Llantas del Norte» tiene saldo débito de 3.000.000 en 220505
- **THEN** la verificación lo marca como saldo contrario a la naturaleza de la cuenta
