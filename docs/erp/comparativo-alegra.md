# Comparativo Alegra vs. módulo ERP de `control_inventarios`

Revisado el 18 de noviembre de 2026 contra el código de `main` (commit `b798ccd`).

Complementa la sección 10 de [mapeo-alegra.md](mapeo-alegra.md). Esa sección se armó leyendo solo los nombres de modelos y endpoints. Este documento lee los modelos, el motor contable (`core/erp_motor.py`), los servicios (`core/erp_*.py`) y los endpoints. En varios puntos corrige lo que dice el mapeo.

Leyenda: ✅ existe y funciona · 🟡 existe a medias · ❌ no existe.

## Estado al 30 de noviembre de 2026

Las siete prioridades están implementadas, con pruebas de integración y humo en verde. De P4 a P7 falta la revisión en el navegador:

| # | Change | Estado | Commit |
|---|---|---|---|
| 1 | `erp-tercero-en-asientos` | ✅ Archivado | `fb190d2` |
| 2 | `erp-catalogo-cuentas-y-saldos-iniciales` | ✅ Archivado | `b12f8d9` |
| 3 | `erp-impuestos-y-retenciones` | ✅ Archivado | `7c3d21d` |
| 4 | `erp-pagos-egresos` | 🟡 Implementado; falta revisar en el navegador la pantalla Gastos › Pagos y el detalle de CxP (tareas 5.x). Sus specs ya están en `openspec/specs/erp/` | `9fcffea` |
| 5 | `erp-compras-documento-soporte` | 🟡 Implementado; validada la importación con tres XML reales anonimizados. Falta revisar en el navegador las pantallas de compras (tareas 7.x) y validar el CUDS del documento soporte contra el anexo técnico de la DIAN | `5f70cf0` · `6869af9` |
| 6 | `erp-tipos-comprobante-y-cierre-anual` | 🟡 Implementado (17/21 tareas); falta revisar en el navegador tipos y numeraciones, el comprobante manual, la pestaña Cierre contable y la opción «Cierre anual» del balance (tareas 6.x) | `833a313` |
| 7 | `erp-reportes-financieros-y-fiscales` | 🟡 Implementado (23/28 tareas); falta revisar en el navegador los reportes por categoría, el flujo de efectivo, los reportes por tercero, los formularios 300/350 y la exógena con los certificados (4.1, 4.2, 5.3, 6.5 y 7.8). Las plantillas XML de exógena se cargan por año desde el anexo técnico de la DIAN | `cb9c813` · `086d62f` · `3b30efa` |

Las secciones 1 y 2 describen el código al 18 de noviembre. Se dejan como estaban y cada hallazgo indica si ya se resolvió. Las tablas de las secciones 3 y 4 sí reflejan el estado actual.

## 1. Correcciones al mapeo

| Lo que dice el mapeo | Lo que hay en el código |
|---|---|
| Faltan las cuentas CxC y CxP por tercero | `ERPTercero` ya tiene `cuenta_cxc_id` y `cuenta_cxp_id`. Lo que falta es que el motor las use: `erp_motor.cuenta_para` solo consulta `ERPReglaContable` (evento, papel, condición) |
| No hay catálogo de retenciones | `ERPReglaImpuesto` ya es ese catálogo: tiene concepto, tarifa, base mínima en UVT y en pesos, municipio, vigencia y exclusión de autorretenedores. `/erp/ingresos/pagos-recibidos/retenciones/conceptos` lo usa. Faltan las cuentas separadas de retención practicada y soportada, y las retenciones asumidas |
| `ERPPago` admite una factura por pago | Del lado de ingresos ya está resuelto: `ERPReciboCaja` paga varias facturas, registra anticipos y otros ingresos con retenciones (spec `erp/pagos-recibidos-registro`). **El hueco está en egresos:** el pago a proveedores sigue siendo de una factura por pago |
| Falta la nota débito de ventas | Ya existe: `POST /erp/ingresos/facturas/{id}/notas-debito` y el evento `VENTA_NOTA_DEBITO` |
| Falta la plantilla PUC precargada | `core/erp_semilla.py` siembra un PUC operativo de unas 136 cuentas, con sus reglas y parámetros, desde `POST /erp/contabilidad/sembrar`. Faltan el PUC completo hasta el nivel de cuenta (4 dígitos), la importación de un catálogo propio y el flujo de saldos iniciales |
| Los estados financieros no filtran por centro de costo | El balance de comprobación y el estado de resultados ya reciben `centro_costo_id`. Faltan el comparativo, el análisis vertical, la vista resumida y la exportación |

## 2. Hallazgos que el mapeo no menciona

1. ✅ *Resuelto en P1.* **El tercero de cada línea contable se guarda como el id convertido a texto.** El motor escribe `tercero=str(ln.tercero_id)` en `erp_comprobante_lineas.tercero` (`erp_motor.py:362`). El libro mayor y el libro diario devuelven ese texto tal cual, así que la columna "tercero" muestra `"17"` en vez del nombre. Los comprobantes manuales guardan texto libre en la misma columna. Esto confirma la prioridad 1 y además sirve para el backfill: los valores que son solo dígitos y coinciden con un `ERPTercero` se migran directamente.
2. ✅ *Resuelto en P5.* **La factura de proveedor no tiene líneas ni tercero.** `ERPFacturaProveedor` solo guarda totales, `proveedor_nombre` y `proveedor_nit`. Sin líneas no es posible comprar contra una cuenta contable, aplicar un impuesto por concepto ni calcular retenciones por concepto. Es un requisito previo de las prioridades 4 y 5.
3. **La factura de venta no tiene catálogo de ítems.** `ERPLineaFacturaCliente.item_id` existe sin clave foránea, reservado para el futuro. Por eso la jerarquía "cuenta del ítem" de la prioridad 2 solo se puede aplicar a lo que llega del WMS (`wms_contable.py`). Para el resto queda como un punto de extensión.
4. ✅ *Resuelto en P3.* **`ERPTipoImpuesto` mezcla impuestos y retenciones en el mismo enum** (`IVA`, `RETENCION_FUENTE`, `RETENCION_ICA`…). Además tiene solo dos cuentas, débito y crédito, y convive con `ERPReglaImpuesto`. Hay dos fuentes de verdad para lo tributario.
5. ✅ *Resuelto en P7.* **El flujo de caja de `/erp/reportes/flujo-caja` sale de los bancos**, no del método indirecto. Es útil para tesorería, pero no es el estado de flujo de efectivo. ✅ P7: `GET /erp/contabilidad/flujo-efectivo` por el método indirecto, con conceptos configurables; la ruta vieja queda deprecada.
6. ✅ *Resuelto en P4 y P5.* **CxP tiene errores además de huecos.**
   - `POST /erp/cxp/facturas` deja la factura en `BORRADOR` aunque ya la contabilizó. ✅ P4: ahora queda `EMITIDA` y con tercero, y el arranque corrige las antiguas. Además mete todas las retenciones en la 236540 y no impide registrar dos veces el mismo número de un mismo proveedor. ✅ P5: retenciones por concepto con su cuenta y control de duplicados por proveedor y número (y por CUFE en el XML).
   - `POST /erp/pagos` a proveedor deja el saldo en cero cuando se paga de más, pero asienta el monto completo. Tampoco bloquea la factura ni crea el movimiento bancario. ✅ P4: ahora crea un comprobante de egreso con bloqueo, validación de saldo (422), movimiento bancario y `saldo_contable`.
   - `erp.py` importa WMS dentro de la función para saldar las recepciones (220510). ✅ P5: interfaz `ProveedorRecepciones` (`core/wms_recepciones_erp.py`).
7. ✅ *Resuelto en P3.* **La semilla tiene mal dos códigos de retención.** Usa la 236525 como «Honorarios» y la 236530 como «Servicios». En el PUC, la 236515 es honorarios, la 236525 es servicios y la 236530 es arrendamientos. La corrección va en P3.
8. ✅ *Resuelto en P7, salvo las cuentas 3610 y 3710.* **Los reportes tienen detalles a corregir.**
   - El estado de resultados suma a «gastos» los no operacionales (53) y el impuesto de renta (54), así que la utilidad operacional sale mal. ✅ P7: la utilidad operacional ya no incluye 42, 53 ni 54.
   - El estado de situación financiera ya acepta `comparar_con`.
   - `ERPReportes.tsx` todavía consume las rutas viejas de `erp.py`, y el flujo de caja de `erp.py` no filtra por empresa. ✅ P7: `ERPReportes.tsx` se reorganizó en Contables, Financieros, Fiscales y Exógena sobre `/erp/contabilidad/*` y `/erp/fiscal/*`; solo los indicadores siguen en la ruta vieja.
   - En la semilla faltan la 3610 «Pérdida del ejercicio» y la 3710 «Pérdidas acumuladas».
9. **El esquema se migra al arrancar** (`main._migrar_esquema`, con `IF NOT EXISTS`) y hay un esquema por cliente. Los changes nuevos tienen que seguir ese patrón y ser idempotentes.

## 3. Comparativo por capacidad

| Capacidad (Alegra) | Estado | Qué falta | Change |
|---|---|---|---|
| Plan de cuentas jerárquico | ✅ | — | — |
| PUC precargado completo · importar catálogo · exportar | ✅ | — | P2 |
| Saldos iniciales | ✅ | — | P2 |
| Parametrización contable (cuentas por defecto) | ✅ | `ERPReglaContable` por evento y papel | — |
| Jerarquía cuenta propia → cuenta por defecto | ✅ | Explícita → tributaria → ítem → tercero → regla. La cuenta del ítem solo aplica a lo que llega con `item_ref` (WMS y ventas) | P2 · P3 |
| Recontabilizar periodos abiertos | ✅ | — | P2 |
| Comprobante contable con tercero (FK) | ✅ | — | P1 |
| Tipos de comprobante y numeraciones editables | ✅ | Revisión en el navegador | P6 |
| Periodos: cierre y reapertura mensual | ✅ | — | — |
| Cierre anual (CA) y cierre por tercero | ✅ | Revisión en el navegador | P6 |
| Centros de costo | ✅ | — | — |
| Terceros con DV y responsabilidades | ✅ | — | — |
| Impuestos con 4 cuentas · INC/ICUI/ICL · acreditable | ✅ | — | P3 |
| Catálogo de retenciones | ✅ | — | P3 |
| Factura de venta · resolución DIAN · NC · ND · retenciones · anticipos | ✅ | Factura recurrente, cotización → remisión → factura | Fuera de las 7 prioridades |
| Recibos de caja multi-factura, anticipos y otros ingresos | ✅ | — | — |
| Comprobante de egreso multi-factura, pagos a cuentas y anticipos a proveedores | ✅ | Revisión en el navegador | P4 |
| Factura de compra con líneas (ítem o cuenta) | ✅ | Revisión en el navegador | P5 |
| Documento soporte y nota de ajuste | 🟡 | Validar el CUDS contra el anexo técnico; la transmisión DIAN queda como interfaz | P5 |
| Notas de compra (devolución o ND al proveedor) | ✅ | — | P5 |
| Importación de XML DIAN de compras | ✅ | — (validada con tres facturas reales anonimizadas) | P5 |
| Bancos, movimientos y conciliación | ✅ | Transferencias entre cuentas, saldo inicial con asiento, tipos tarjeta y caja | Fuera de las 7 prioridades |
| Multimoneda y diferencia en cambio (DTB) | 🟡 | Ajuste por diferencia en cambio y su reporte | Fuera de las 7 prioridades |
| Activos fijos y depreciación | ✅ | Verificar el asiento de alta | — |
| Libro diario, mayor y balance de comprobación | ✅ | — | P1 |
| ER y ESF comparativos, con centro de costo, vista resumida y Excel/PDF | ✅ | Revisión en el navegador | P7 |
| Flujo de efectivo indirecto | ✅ | Revisión en el navegador | P7 |
| Auxiliar, balance y movimientos por tercero | ✅ | Revisión en el navegador | P7 |
| Impuestos y retenciones · F300 · F350 | ✅ | Revisión en el navegador. Son borradores (estructura DIAN 2026): no se presentan | P7 |
| Exógena 1001–2276 | 🟡 | Cargar por año la plantilla XML y el XSD del anexo técnico (no vienen sembrados) y configurar los conceptos; revisión en el navegador | P7 |
| Certificados de retención | ✅ | Revisión en el navegador y un envío real por correo | P7 |
| Auditoría | ✅ | — | — |
| Presupuestos, proyectos, ABC, EPM y consolidación | ✅ | Ventaja propia: Alegra no los tiene | — |

## 4. Secuencia de desarrollo

Cada prioridad tiene su change de OpenSpec en `openspec/changes/`:

| # | Change | Depende de | Estado |
|---|---|---|---|
| 1 | `erp-tercero-en-asientos` | — | ✅ Archivado |
| 2 | `erp-catalogo-cuentas-y-saldos-iniciales` | 1 | ✅ Archivado |
| 3 | `erp-impuestos-y-retenciones` | 2 (cuentas de la semilla) | ✅ Archivado |
| 4 | `erp-pagos-egresos` | 1 y 3 | 🟡 Falta la revisión en el navegador |
| 5 | `erp-compras-documento-soporte` | 1, 3 y 4 (tercero en la factura de proveedor) | 🟡 Falta la revisión en el navegador y el CUDS |
| 6 | `erp-tipos-comprobante-y-cierre-anual` | 1 (el cierre por tercero) | 🟡 Falta la revisión en el navegador |
| 7 | `erp-reportes-financieros-y-fiscales` | 1 y 3. Los estados comparativos pueden adelantarse | 🟡 Falta la revisión en el navegador y las plantillas de exógena |

Los changes 1 y 6 tocan `ERPComprobante` y `ERPComprobanteLinea`, así que conviene archivar el 1 antes de empezar el 6 (ya está archivado). Los estados comparativos del 7 no dependen de nada y pueden avanzar en paralelo con el 2 y el 3.
