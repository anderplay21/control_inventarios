# Design

## Context

Motivación y alcance en `proposal.md`; requisitos en `specs/erp/`. Este documento fija el cómo.

Lo que ya existe y condiciona el enfoque (verificado en el código el 18 de noviembre de 2026):

- `erp_contable._saldos(db, empresa_id, hasta, desde, centro_costo_id)` devuelve débito y crédito por cuenta en una sola consulta, con los estados de `erp_motor.ESTADOS_EN_LIBROS` (el anulado cuenta junto con su reverso). Agrupa solo por `cuenta_id`.
- `GET /erp/contabilidad/balance-comprobacion` (saldo inicial, movimiento y final, `centro_costo_id`, `solo_con_movimiento`), `libro-mayor` (una cuenta, paginado con arrastre correcto), `libro-diario` (paginado), `estado-situacion` (`comparar_con`, `centro_costo_id`, resultado del ejercicio calculado dentro del patrimonio) y `estado-resultados` (`desde`, `hasta`, `centro_costo_id`).
- El estado de resultados agrupa en INGRESO, COSTO (código empieza por 6) y GASTO (todo lo demás de tipo EGRESO). No separa ingresos no operacionales (42), gastos no operacionales (53) ni impuesto de renta (54), así que su «utilidad operacional» incluye partidas no operacionales.
- `TipoCuenta` tiene ACTIVO, PASIVO, PATRIMONIO, INGRESO, EGRESO y ORDEN; `ERPPlanCuenta` tiene `codigo`, `nivel` (= longitud del código en la semilla) y `cuenta_padre_id`.
- `GET /erp/reportes/flujo-caja` (`erp.py`) suma `ERPMovimientoBancario` por mes, sin empresa; inversión y financiación siempre en cero. `ERPReportes.tsx` consume esa ruta y las de `/erp/reportes/estado-resultados` y `/balance-general` de `erp.py`, no las del núcleo.
- `ERPComprobanteLinea.tercero` es texto (el motor escribe `str(tercero_id)`); `erp-tercero-en-asientos` lo convierte en `tercero_id` FK.
- `ERPTercero` tiene tipo y número de identificación, DV calculado, nombres y apellidos separados, dirección, `codigo_municipio`, `codigo_departamento`, país, email y responsabilidades: lo que pide la exógena.
- `ERPReglaImpuesto` guarda concepto, código de concepto, tarifa, base mínima y cuenta; `ERPTipoImpuesto` tiene dos cuentas. `erp-impuestos-y-retenciones` (P3) agrega las cuatro cuentas por impuesto y separa retención practicada de soportada.
- Bibliotecas ya instaladas: `openpyxl 3.1.5` y `fpdf2 2.8.4` (backend), `xlsx 0.18.5` (frontend). `erp_ventas_pdf.py` ya arma PDFs con `fpdf2`.
- Permisos en `erp_permisos`: `ver_reportes`, `ver_impuestos`, `editar_impuestos`, `parametrizar`.

## Goals / Non-Goals

**Goals:**
- Una sola fuente de cálculo por reporte: la pantalla, el Excel y el PDF salen del mismo resultado.
- Que todo lo configurable por norma (estructura del flujo, renglones de formularios, conceptos de exógena, topes) viva en tablas por año, no en código.
- Que cada reporte diga cuándo no cuadra (flujo contra disponible, formulario contra contabilidad, exógena contra balance) en vez de esconder la diferencia.

**Non-Goals:**
- Presentar declaraciones o exógena ante la DIAN.
- Reportes operativos de ventas y compras.

## Decisions

### 1. Tabla de reporte como contrato común
Cada servicio devuelve una `TablaReporte`: `titulo`, `empresa` (razón social, NIT), `filtros` (texto legible), `columnas` (clave, título, tipo: texto/moneda/porcentaje) y `filas` (`nivel`, `codigo`, `nombre`, `valores`, `es_total`, `cuenta_id` opcional para el detalle). Las rutas existentes aceptan `formato=json|xlsx|pdf` (json por omisión, con la misma forma de respuesta de hoy más la tabla); `xlsx` y `pdf` devuelven el archivo.
*Alternativa descartada:* exportar en el frontend con `xlsx`. Duplicaría el cálculo de totales y no sirve para el PDF ni para el envío de certificados.

### 2. Exportación
`core/erp_exportar.py`: `a_xlsx(tabla)` con números como números (formato `#,##0` y `0.0%`), encabezado de empresa y filtros, filas de total en negrita, columnas congeladas; `a_pdf(tabla)` con `fpdf2`, horizontal cuando hay más de 6 columnas, número de página y fecha de generación (hora de Colombia, `erp_motor.hoy_colombia`). El PDF se rechaza por encima de 20.000 filas con un mensaje que sugiere el Excel.

### 3. Saldos extendidos
`erp_reportes.saldos(db, empresa_id, hasta, desde=None, centro_costo_id=None, por_tercero=False, incluir_cierre=True)`: misma consulta que `_saldos`, agrupando además por `tercero_id` cuando se pide. `_saldos` pasa a delegar en él. El parámetro `incluir_cierre` ya existe en `_saldos` (lo agregó `erp-tipos-comprobante-y-cierre-anual`, commit `833a313`): excluye los comprobantes con `periodo` terminado en `-13`. El ER lo llama con `False` y el balance de prueba según su opción `cierre_anual`; `erp_reportes.saldos` conserva ese comportamiento.

### 4. Niveles: resumido y detallado
El nivel de una cuenta es la longitud de su código en el PUC (1 clase, 2 grupo, 4 cuenta, 6 subcuenta, 8 auxiliar). Para un nivel pedido, cada subcuenta suma en su ancestro por prefijo de código; si el catálogo de la empresa no sigue prefijos, se sube por `cuenta_padre_id`. Vista detallada = nivel de movimiento; resumida = nivel 4 por omisión, elegible (1, 2, 4, 6).

### 5. Estado de resultados reestructurado y comparativo
Secciones por código: Ingresos operacionales (41), Costo de ventas (6) y de producción (7), **Utilidad bruta**; Gastos operacionales de administración (51) y de ventas (52), **Utilidad operacional**; Ingresos no operacionales (42), Gastos no operacionales (53), **Utilidad antes de impuestos**; Impuesto de renta (54), **Utilidad neta**.
- `comparar`: `anio_anterior` (por omisión: mismas fechas un año antes), `periodo_anterior` (rango de igual duración inmediatamente anterior) o `ninguno`.
- Columnas: actual, % vertical, comparativo, % vertical, variación absoluta, variación relativa.
- % vertical del ER: sobre el total de ingresos operacionales (41) del mismo período; si es cero, se muestra vacío. Variación relativa: `(actual − anterior) / |anterior|`; vacía si el anterior es cero.
- El ESF hace lo mismo con `comparar_con` (ya existe), con % vertical sobre el activo total.

### 6. Flujo de efectivo indirecto
Tabla `erp_flujo_conceptos`: `empresa_id`, `seccion` (`AJUSTE`, `CAPITAL_TRABAJO`, `INVERSION`, `FINANCIACION`), `nombre`, `orden`, `prefijos` (lista de prefijos de cuenta), `activo`.
- Todo concepto se calcula como **variación del saldo** de sus cuentas entre el inicio y el fin del período, con signo de efectivo: aumento de activo resta, aumento de pasivo o patrimonio suma.
- Asignación por **prefijo más largo**: la 159205 cae en «Depreciación» (prefijo 1592) y no en «Propiedad, planta y equipo» (prefijo 15). Dos conceptos con el mismo prefijo se rechazan al guardar.
- Fórmula: utilidad neta del período (ER sin cierre) + Σ conceptos. Se excluyen del mapeo el disponible (11) —es el resultado— y 3605/3610 —ya están en la utilidad—.
- Verificación: el flujo neto se compara con la variación de la clase 11; la diferencia se muestra como «Diferencia sin explicar» junto con la lista de cuentas de balance con movimiento que no cae en ningún concepto.
- La semilla estándar: Ajustes (1592 depreciación acumulada, 1597/1698 amortización, 1399 deterioro de cartera, 2610 provisiones); Capital de trabajo (13, 14, 17, 22, 23, 24, 25, 26, 27, 28); Inversión (12, 15, 16, 18, 19); Financiación (21, 31, 32, 33, 34, 37, 38).

### 7. Reportes por tercero
Dependen de `tercero_id` en la línea. Las líneas sin tercero se agrupan en una fila «Sin tercero» en vez de omitirse.
- **Auxiliar por tercero**: tercero obligatorio, rango de cuentas opcional, fechas; saldo inicial por cuenta, movimientos con comprobante, documento y saldo corriente; paginado con el mismo mecanismo de arrastre que el libro mayor.
- **Balance de prueba por tercero**: por cuenta y dentro de ella por tercero, saldo inicial, débito, crédito y saldo final; centro de costo opcional.
- **Movimientos por cuenta agrupados por tercero**: cuenta obligatoria; subtotales por tercero.

### 8. Impuestos y retenciones
La base no se puede reconstruir de un saldo contable, así que la línea de impuesto en el asiento debe llevar su base y su origen. **Coordinación con P3**: `erp-impuestos-y-retenciones` agrega a `ERPComprobanteLinea` `base`, `impuesto_id` y `retencion_id` y hace que el motor los escriba. Este cambio solo los lee (tarea 6.1).
- Pestaña ventas: impuestos generados (cuenta de ventas) y retenciones soportadas; pestaña compras: impuestos descontables (cuenta de compras) y retenciones practicadas. Por impuesto: nombre, tipo, tarifa, base, impuesto, base de devoluciones, impuesto de devoluciones (cuentas de devolución) y saldo.
- Conciliación: el total de impuesto por cuenta se compara con el saldo de esa cuenta en el período; la diferencia se muestra (asientos manuales sin base).

### 9. Formularios 300 y 350
Tabla `erp_formulario_renglones`: `empresa_id`, `formulario` (`300`, `350`), `anio`, `renglon` (número del formulario prescrito), `descripcion`, `tipo` (`BASE`, `VALOR`, `FORMULA`), `origen` (lista de `impuesto_id`/`retencion_id` o prefijos de cuenta, con signo) y `formula` (expresión sobre otros renglones, p. ej. `r81 - r82`).
- La semilla carga la estructura del formulario vigente del año como configuración **editable**; antes de sembrar un año nuevo se valida contra la resolución DIAN que prescribe el formulario. No se inventan renglones: lo que no tenga origen queda en cero y marcado «sin configurar».
- Período: 350 mensual; 300 bimestral o cuatrimestral según la periodicidad de la empresa (`ERPConfigGeneral`).
- Valores redondeados al múltiplo de mil más cercano, como exige la DIAN; el detalle sin redondear se ve al expandir el renglón.
- Es un **borrador**: se exporta a Excel/PDF y se guarda una instantánea (`erp_formulario_borradores`: formulario, período, valores, usuario, fecha) para comparar con lo presentado. No se presenta.

### 10. Información exógena
Tabla `erp_exogena_conceptos`: `empresa_id`, `anio`, `formato`, `concepto` (código DIAN, p. ej. 5002), `columna` (campo del formato: pago deducible, IVA mayor valor del costo, retención practicada, saldo a 31-dic…), `prefijos`, `fuente` (`DEBITOS`, `CREDITOS`, `MOVIMIENTO_NETO`, `SALDO_FINAL`), `activo`. Tabla `erp_exogena_formatos`: `anio`, `formato`, `version`, `tope_cuantia_menor`, plantilla XML. Tabla `erp_exogena_envios`: `anio`, `formato`, `numero_envio`, archivo, usuario, fecha.
- Generación: por formato y concepto, agrupa por tercero los movimientos de las cuentas mapeadas; una fila por tercero y concepto con sus columnas.
- Cuantías menores: si el total de un tercero en un concepto es inferior al tope configurado para el formato y año, se suma en el tercero 222222222 «CUANTIAS MENORES», con la dirección de la empresa.
- Validaciones por fila (bloquean el XML, no el Excel): tipo de documento con código DIAN (13 CC, 31 NIT, 22 CE, 12 TI, 41 pasaporte, 42 documento extranjero, 47 PEP), DV en NIT, razón social o nombres y apellidos según persona, dirección, departamento y municipio DANE para nacionales, país para extranjeros. Las líneas sin tercero salen como error «movimiento sin tercero en la cuenta X».
- 1001 pagos, 1003 retenciones que le practicaron, 1005 IVA descontable, 1006 IVA generado, 1007 ingresos, 1008 saldos de CxC a 31-dic, 1009 saldos de CxP a 31-dic, 2276 rentas de trabajo. El 2276 usa la nómina si el módulo de nómina publica sus datos; si no, se genera desde las cuentas 5105 de terceros empleados con una advertencia.
- Exportación: Excel por formato y XML con la plantilla versionada del formato/año; el número de envío es un consecutivo por año. El nombre del archivo sigue la convención de la DIAN configurada en la plantilla.

### 11. Certificados de retención
- Fuente: líneas de cuentas de retención **practicada** (2365 fuente por concepto, 2367 IVA, 2368 ICA por municipio) con `tercero_id`, `base`, `impuesto_id` y `retencion_id`.
- Por tercero y año (o período), tipo de certificado: totales por concepto con base, tarifa y valor retenido; datos del agente (empresa, NIT), ciudad donde se consignó, fecha de expedición y la leyenda de que no requiere firma autógrafa (art. 10 del Decreto 836 de 1991) configurable.
- Masivo: lista de terceros con retención > 0 en el período; se generan los PDF (descarga en ZIP) y se envían al email del tercero por el servicio de correo existente del backend. `erp_certificado_envios` registra tercero, tipo, período, email, estado y error. Un tercero sin email queda «sin enviar» y aparece en la lista.

### 12. Pantalla y rutas
- `ERPReportes.tsx` se reorganiza en Contables, Financieros, Fiscales y Exógena, y consume `/erp/contabilidad/*` y `/erp/fiscal/*`. Las rutas `/erp/reportes/estado-resultados`, `/balance-general` y `/flujo-caja` de `erp.py` se marcan deprecadas (siguen respondiendo).
- Permisos: contables y financieros `ver_reportes`; fiscales, exógena y certificados `ver_impuestos`; configuración de flujo, formularios y exógena `parametrizar`; envío masivo `editar_impuestos`.

## Risks / Trade-offs

- [Renglones y conceptos DIAN cambian cada año] → todo va por año en tablas; la semilla solo carga el año vigente y se valida contra la resolución antes de usarse.
- [Asientos manuales sin base] → los reportes fiscales muestran la diferencia contra la contabilidad en vez de forzar el cuadre.
- [Reportes por tercero sobre datos históricos con tercero de texto] → la fila «Sin tercero» los hace visibles; `erp-tercero-en-asientos` define la migración.
- [Rendimiento del flujo y la exógena en empresas grandes] → una consulta agregada por período con `GROUP BY cuenta[, tercero]`; nada de traer líneas a Python.

## Migration Plan

Solo tablas nuevas (creadas en `main.py`) y semillas por empresa y año. Las respuestas JSON existentes conservan sus campos; los nuevos se agregan. Rollback: ignorar las tablas nuevas.

## Notas de implementación (fases A, B y C)

- **Parámetros planos y no `Query(...)`.** `formato`, `comparar` y `nivel` se declaran con `Literal` y valor por omisión simple, para que las rutas se puedan llamar directamente desde Python (las pruebas lo hacen) sin recibir un objeto `Query`.
- **`nivel=0` es la vista detallada.** Por omisión, los dos estados salen resumidos a 4 dígitos, también en el JSON. Las listas `ingresos`, `costos`, `gastos` del ER y `activo`, `pasivo`, `patrimonio` del ESF conservan su nombre y su forma, pero ahora traen las filas del nivel pedido. `utilidad_operacional` excluye las clases 42, 53 y 54, como pide §5. Antes las incluía.
- **ESF con comparativo por omisión.** El ESF acepta `comparar` (`anio_anterior` por omisión, `periodo_anterior` = fin del mes anterior, `ninguno`); `comparar_con` explícito tiene prioridad.
- **El flujo no cuenta el traslado del resultado.** `saldos(..., excluir_eventos=("TRASLADO_RESULTADO",))` deja por fuera el traslado de la 3605 a la 3705, que mueve patrimonio sin mover efectivo. El cierre anual queda por fuera con `incluir_cierre=False`. Si se anula un traslado, su reverso lleva el evento `REVERSION` y sí entra al flujo. Es un caso raro y queda documentado.
- **La estructura del flujo se siembra una sola vez.** `sembrar_flujo` solo actúa si la empresa no tiene ningún concepto: así no revive los conceptos que la empresa borró. Los prefijos 11 y 36 se rechazan al guardar.
- **Rutas nuevas en archivo aparte.** El flujo, sus conceptos y los tres reportes por tercero están en `api/v1/endpoints/erp_contable_reportes.py`, bajo `/erp/contabilidad`. Los reportes por tercero devuelven la `tabla` en el JSON, igual que el ER, el ESF y el flujo, para que la pantalla los pinte con un solo componente (`VistaTabla`).
- **Exportación desde el mismo servicio.** El mayor y el diario exportan el rango completo sin paginar. El PDF se rechaza por encima de 20.000 filas. El PDF usa Helvetica con texto en latin-1, como `erp_ventas_pdf.py`.
- **Pantalla.** `ERPReportes.tsx` queda organizada en Contables, Financieros, Fiscales y Exógena. Fiscales y Exógena muestran un aviso hasta que lleguen las fases D y E. Los indicadores siguen leyendo la ruta antigua `/erp/reportes/kpis`. Las tres rutas viejas de `erp.py` quedan con `deprecated=True`; `ERPConsolidacion.tsx` todavía usa `/erp/reportes/estado-resultados`.

## Notas de implementación (fase D)

- **6.1**: `ERPComprobanteLinea` ya trae `base`, `impuesto_id` y `retencion_id` (P3) y el motor los escribe; lo cubren `test_erp_ventas` (factura con IVA → línea 240805 con base) y `test_erp_fiscal::test_linea_de_iva_guarda_base_e_impuesto`.
- **Clasificación** (`core/erp_fiscal.py`): una consulta agregada por cuenta, impuesto, retención, evento efectivo y tipo de persona del tercero. El evento decide el lado (ventas/compras) y si es devolución (notas crédito de venta y de compra). Un comprobante `REVERSION` toma el evento del original (su `referencia` es el número del original) y pasa al balde contrario: la anulación de una factura se declara como «operación anulada» (casillas 42, 56, 66, 79, 129, 133). El valor va en el sentido normal del impuesto y se invierte en las devoluciones. La línea de gasto de una retención asumida (`cuenta_asumida_id`) no cuenta como retención.
- **Conciliación**: por cada cuenta tributaria (las del período y las configuradas en impuestos y reglas) se compara lo etiquetado con su movimiento total del período; la diferencia son asientos sin base.
- **Estructura de los formularios**: transcrita de los PDF oficiales de la DIAN para 2026 (`Formulario_300_2026.pdf`, `Formulario_350_2026.pdf`; el 350 prescrito por la Resolución 000031 de 2024). Solo se siembra 2026 (`ESTRUCTURAS`); otro año responde 422 y se resuelve con `POST /erp/fiscal/formularios/{f}/copiar` y una revisión manual. El 350 siembra las casillas 29–138 (sin la hoja 2 de pagos al exterior, que se diligencia en el servicio de la DIAN); el 300, 27–93 y 100.
- **Orígenes sembrados** (editables): 300 con `iva_tarifa` 19 (tarifa general) y 5 por lado y devoluciones; los renglones de bienes (50/51, 71/72) reciben todas las compras gravadas porque el sistema no distingue bienes de servicios; 85 desde 135517. 350 por prefijo PUC de la retención (236505 trabajo, 236510 dividendos, 236515 honorarios, 236520 comisiones, 236525 servicios, 236530 arrendamientos, 236535 rendimientos, 236540 compras, 236545 loterías, 236570/236595 otros) separando jurídica/natural por `es_persona_natural` del tercero; autorretenciones 236575 en 59/68 (art. 114-1); 129 = esas cuentas en devoluciones; 131/133 desde 2367; 135 desde 236565. Importaciones, AIU, exterior, sanciones y saldos a favor anteriores quedan «sin configurar».
- **Fórmulas**: `rNN`, números, `+ - *`, paréntesis y `max0(…)`; se validan con una expresión regular y se evalúan sobre los renglones ya redondeados a miles (el «sin redondear» usa los crudos).
- **Periodicidad del IVA**: columna `erp_empresas.periodicidad_iva` (BIMESTRAL por omisión), expuesta en `GET/PUT /erp/fiscal/configuracion`; el borrador acepta `fecha` para tomar el período que la contiene.
- **Instantáneas**: `erp_formulario_borradores`; el borrador muestra la diferencia contra la última instantánea del mismo período.
- **Pruebas**: `tests/integration/test_erp_fiscal.py` (14) y bloque fiscal del humo.

## Notas de implementación (fase E)

- **Modelos** (`models/erp_reportes.py`): `erp_exogena_formatos` (por empresa, año y formato: nombre, versión, concepto del envío, tope de cuantías menores, columnas, plantilla XML en JSON y XSD), `erp_exogena_conceptos` (concepto DIAN, columna, prefijos, fuente) y `erp_exogena_envios` (número de envío consecutivo por empresa y año, nombre del archivo, contenido, cantidad, valor total, usuario). Los ocho formatos se crean al consultarlos con sus columnas de valor, **sin conceptos, sin tope y sin plantilla**.
- **Sin estructura XML en el código**: las fuentes consultadas no coinciden en la versión del 1001 para el año gravable 2026 (10 u 11) ni en la resolución que lo modifica (000227 y 000233 de 2025, 000033 de 2026). La plantilla (`raiz`, `cabecera` con variables `{anio}`, `{numero_envio}`, `{valor_total}`…, `elemento`, `atributos` → campo o `col:<clave>`, `nombre_archivo`) y el XSD se cargan por formato y año desde el anexo técnico. Con XSD, el XML se valida con `xmlschema` (dependencia nueva) antes de guardarse. El nombre por omisión sigue la convención `Dmuisca_{concepto}{formato}{versión}{año}{envío}.xml`. Las pruebas usan una plantilla y un XSD de prueba.
- **Generación** (`core/erp_exogena.py`): por concepto, una consulta agregada por cuenta y tercero; fuentes DEBITOS, CREDITOS, MOVIMIENTO_NETO y SALDO_FINAL (estas dos según la naturaleza de la cuenta; el saldo toma todo hasta el 31-dic). Excluye el período 13 salvo en saldos. Cuantías menores: total del tercero en el concepto menor que el tope → fila 222222222 (tipo 43) con la dirección de la empresa.
- **Validaciones**: tipo de documento → código DIAN (13, 31, 22, 12, 41, 42, 47 y otros), DV del NIT con el algoritmo de la DIAN, nombres y apellidos o razón social, dirección, departamento y municipio DANE (nacionales) o país. Movimientos sin tercero: error con la cuenta y hasta 20 comprobantes. Los errores bloquean el XML y salen en la columna «Errores» del Excel.
- **2276**: la nómina (HCM) no publica sus datos al ERP, así que siempre sale con advertencia, solo con terceros `es_empleado`, y si no tiene conceptos toma los débitos de 5105 como salarios.
- **Certificados** (`core/erp_certificados.py`): retención practicada en 2365 (sin 236575), 2367 y 2368, por tercero; por concepto la regla de la línea (concepto, tarifa y, en ICA, municipio) o, sin regla, el nombre de la cuenta y la tarifa implícita. PDF con fpdf2, ZIP y envío por `mensajeria.correo`; `erp_certificado_envios` registra cada intento (ENVIADO, SIN_CORREO, ERROR). La ciudad y la leyenda (art. 10 del Decreto 836 de 1991) se pueden cambiar por solicitud.
- **Permisos**: exógena y certificados `ver_impuestos`; configuración `parametrizar`; envío por correo `editar_impuestos`. Las rutas de la fase D pasaron de `ver_reportes` a `ver_impuestos`, como dice §12.
- **Pruebas**: `tests/integration/test_erp_exogena.py` (11; el correo se simula) y bloque de exógena y certificados en el humo.
