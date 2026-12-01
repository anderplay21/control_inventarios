# flujo-efectivo-indirecto Specification

## Purpose
Calcula el estado de flujo de efectivo por el método indirecto a partir de la contabilidad, con una estructura de conceptos que la empresa puede ajustar y con una verificación explícita contra la variación real del efectivo.

## Requirements

### Requirement: Estructura configurable
El sistema SHALL mantener por empresa una estructura de conceptos del flujo, cada uno con sección (ajustes que no mueven efectivo, capital de trabajo, inversión o financiación), nombre, orden y prefijos de cuentas. Una cuenta MUST asignarse al concepto con el prefijo más largo que la contenga, y dos conceptos MUST NOT tener el mismo prefijo. Cada empresa MUST arrancar con una estructura estándar.

#### Scenario: Prefijo más largo
- **WHEN** «Propiedad, planta y equipo» tiene el prefijo 15 y «Depreciación» el prefijo 1592
- **THEN** la cuenta 159205 se calcula en «Depreciación»

#### Scenario: Prefijo repetido
- **WHEN** el usuario agrega el prefijo 1305 a «Otros deudores» y ya está en «Clientes»
- **THEN** el sistema rechaza el cambio indicando el concepto que ya lo tiene

### Requirement: Cálculo por método indirecto
El flujo SHALL partir de la utilidad neta del período y sumar, por cada concepto, la variación del saldo de sus cuentas entre el inicio y el fin del período con signo de efectivo: el aumento de un activo resta y el aumento de un pasivo o del patrimonio suma. MUST mostrar el flujo neto de operación, de inversión y de financiación, el flujo neto total, y el efectivo inicial y final de la clase 11.

#### Scenario: Flujo del año
- **WHEN** en 2026 la utilidad neta es 70.000.000, la depreciación acumulada (1592) aumenta 12.000.000, los clientes (1305) aumentan 20.000.000, los proveedores (2205) aumentan 8.000.000, la maquinaria (1520) aumenta 30.000.000 y las obligaciones financieras (21) aumentan 15.000.000
- **THEN** el flujo de operación es 70.000.000, el de inversión −30.000.000, el de financiación 15.000.000 y el flujo neto 55.000.000

### Requirement: Verificación contra el efectivo
El reporte SHALL comparar el flujo neto con la variación de la clase 11 en el período y mostrar la diferencia como «Diferencia sin explicar». Cuando haya diferencia, MUST listar las cuentas de balance con movimiento que no pertenecen a ningún concepto.

#### Scenario: Cuenta sin mapear
- **WHEN** la empresa quitó el prefijo 19 de la estructura y la cuenta 1910 «Valorizaciones» aumentó 5.000.000 contra 3805 «Superávit por valorizaciones», que sí está en financiación
- **THEN** el reporte muestra una diferencia sin explicar de 5.000.000 entre el flujo neto y la variación del disponible, y lista la 1910 como cuenta sin concepto

#### Scenario: Flujo cuadrado
- **WHEN** todas las cuentas con movimiento están mapeadas y el disponible aumentó 55.000.000
- **THEN** la diferencia sin explicar es cero

### Requirement: Comparativo del flujo
El flujo SHALL poder compararse con el período inmediatamente anterior de igual duración, mostrando ambas columnas y la variación.

#### Scenario: Mes contra mes
- **WHEN** se genera el flujo de octubre de 2026 con comparativo
- **THEN** la segunda columna es septiembre de 2026
