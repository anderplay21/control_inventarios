# estados-financieros-comparativos Specification

## Purpose
Presenta el estado de resultados y el estado de situación financiera con comparativo, análisis vertical, variaciones, nivel de detalle elegible y filtro de centro de costo, y permite descargar cualquier reporte contable en Excel o PDF.

## Requirements

### Requirement: Estructura del estado de resultados
El estado de resultados SHALL presentar ingresos operacionales (41), costos (6 y 7), utilidad bruta, gastos de administración (51) y de ventas (52), utilidad operacional, ingresos no operacionales (42), gastos no operacionales (53), utilidad antes de impuestos, impuesto de renta (54) y utilidad neta.

#### Scenario: Gasto financiero fuera de la operación
- **WHEN** en el período hay ingresos 41 por 100.000.000, costos 6 por 60.000.000, gastos 51 por 15.000.000 y gastos financieros 5305 por 5.000.000
- **THEN** la utilidad operacional es 25.000.000 y la utilidad antes de impuestos es 20.000.000

### Requirement: Comparativo y variaciones
El estado de resultados y el estado de situación financiera SHALL poder compararse contra el mismo período del año anterior (opción por omisión), contra el período inmediatamente anterior de igual duración o no compararse. Cada fila MUST mostrar el valor actual, el comparativo, la variación absoluta y la variación relativa; la variación relativa MUST quedar vacía cuando el valor comparativo es cero.

#### Scenario: Mismo período del año anterior
- **WHEN** se genera el ER de enero a junio de 2026 con ingresos 41 por 120.000.000, y de enero a junio de 2025 fueron 100.000.000
- **THEN** la fila de ingresos operacionales muestra variación absoluta 20.000.000 y relativa 20,0 %

#### Scenario: Cuenta nueva
- **WHEN** la cuenta 4250 no tuvo movimiento en 2025 y en 2026 suma 3.000.000
- **THEN** su variación absoluta es 3.000.000 y su variación relativa queda vacía

### Requirement: Análisis vertical
Cada valor del estado de resultados SHALL mostrar su porcentaje sobre los ingresos operacionales del mismo período, y cada valor del estado de situación financiera su porcentaje sobre el activo total de la misma fecha.

#### Scenario: Costo sobre ingresos
- **WHEN** los ingresos operacionales son 120.000.000 y el costo de ventas 78.000.000
- **THEN** el costo de ventas muestra 65,0 %

#### Scenario: Sin ingresos
- **WHEN** el período no tiene ingresos operacionales
- **THEN** la columna de porcentaje vertical del ER queda vacía en todas las filas

### Requirement: Vista resumida o detallada
Los dos estados SHALL ofrecer vista detallada (cuentas de movimiento) y resumida por nivel del plan (clase, grupo o cuenta de 4 dígitos, esta última por omisión), y los subtotales MUST ser iguales en ambas vistas.

#### Scenario: Resumida a 4 dígitos
- **WHEN** 513505 «Aseo y vigilancia» suma 4.000.000 y 513525 «Acueducto» 1.500.000, y se pide la vista resumida
- **THEN** aparece una sola fila 5135 «Servicios» por 5.500.000

### Requirement: Filtro de centro de costo
Los dos estados SHALL aceptar un centro de costo y calcular solo con las líneas de ese centro, también en el comparativo.

#### Scenario: Centro de costo con comparativo
- **WHEN** se genera el ER de 2026 para el centro «Bodega Funza» comparado con 2025
- **THEN** las dos columnas incluyen solo líneas de ese centro de costo

### Requirement: Exportación a Excel y PDF
Todo reporte contable (balance de prueba, libro mayor, libro diario, ER, ESF, flujo de efectivo y reportes por tercero) SHALL descargarse en Excel y en PDF con el mismo contenido de la pantalla, el encabezado de la empresa con su NIT, los filtros aplicados y la fecha de generación. En Excel los importes MUST ser números, no texto.

#### Scenario: Excel del ER
- **WHEN** se descarga en Excel el ER comparativo de 2026
- **THEN** el archivo tiene las mismas filas y totales que la pantalla y la celda de utilidad neta se puede sumar en Excel

#### Scenario: PDF demasiado grande
- **WHEN** se pide en PDF un libro diario de 45.000 líneas
- **THEN** el sistema lo rechaza y sugiere descargarlo en Excel
