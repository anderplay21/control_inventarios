# Tasks

## 1. Esquema y contabilidad base

- [x] 1.1 Agregar `ERPComprobanteEgreso`, `ERPEgresoLinea`, `ERPEgresoRetencion` y `ERPEgresoComentario` (`infrastructure/models/erp_egresos.py`), `egreso_id` en `ERPPago` y `tercero_id` en `ERPFacturaProveedor` (design §2); exportarlos en `infrastructure/models/__init__.py`. Verificar que `python -c "import app.infrastructure.models"` importa sin error.
- [x] 1.2 Agregar en `main.py` el `CREATE TABLE IF NOT EXISTS`, los `ADD COLUMN IF NOT EXISTS` y los índices `ix_epagos_egreso` e `ix_efp_tercero`. Verificar arrancando dos veces seguidas contra la base de desarrollo sin errores y con `\d erp_comprobantes_egreso` correcto.
- [x] 1.3 Agregar `numero_egreso` con el talonario `CEG` sobre `erp_motor.siguiente_numero`. Verificar con una prueba que dos llamadas concurrentes dan números distintos y que los comprobantes contables siguen con `CE`.
- [x] 1.4 Agregar `ANTICIPO_PROVEEDOR`, `OTRO_EGRESO` y `APLICACION_ANTICIPO_PROVEEDOR` a `NATURALEZA_POR_EVENTO`, y en `erp_semilla` las reglas de los eventos nuevos (la cuenta 531520 la siembra `erp-impuestos-y-retenciones`) (design §4). Verificar que sembrar dos veces no duplica filas y que una regla editada por la empresa no se pisa.

## 2. Servicio de egresos

- [x] 2.1 Crear `core/erp_egresos.py` con `EgresoEntrada`, `saldo_proveedor(fp)` y `crear()` para *Pago a facturas*: tercero obligatorio, misma moneda, montos > 0 y ≤ saldo, orden de bloqueos (design §5), `ERPPago` por factura, asiento `PAGO_PROVEEDOR` con `tercero_id`, movimiento bancario, `saldo_contable`, consecutivo y estado de las facturas. Verificar con pruebas de pago total más abono, sobrepago rechazado sin cambios y período cerrado sin cambios.
- [x] 2.2 Extender `crear()` para *Pago a cuentas contables*: líneas con cuenta de movimiento, IVA descontable, centro de costo y asiento `OTRO_EGRESO`. Verificar con pruebas del arriendo de 2.000.000 + IVA 380.000 y del rechazo de una cuenta agrupadora.
- [x] 2.3 Agregar retenciones practicadas y asumidas: sugerencia con `erp_impuestos.calcular` (base mínima, municipio, marcas del tercero), edición marcada, papel `retencion_asumida`, neto > 0 y advertencia de sobregiro. Verificar con pruebas de honorarios 1.000.000 con 11 % normal (neto 890.000) y asumida (neto 1.000.000, 531520 por 110.000), autorretenedor sin ReteFuente y base mínima no alcanzada.
- [x] 2.4 Implementar *Anticipo a proveedor*, `saldo_por_legalizar`, `aplicar_anticipo` y `desaplicar_anticipo` con el asiento `APLICACION_ANTICIPO_PROVEEDOR` y las retenciones proporcionales. Verificar con pruebas del anticipo de 5.000.000 con 125.000 de retención, aplicación parcial de 3.000.000 (75.000 proporcional), monto mayor que el anticipo y desaplicación.
- [x] 2.5 Implementar `anular()` con motivo obligatorio, reverso, pagos `ANULADO`, saldos recalculados, movimiento contrario y rechazo de anticipos con aplicaciones. Verificar con pruebas de cada escenario de «Anulación del egreso».

## 3. Integración con CxP y pagos existentes

- [x] 3.1 Hacer que `POST /erp/pagos` tipo `PAGO` delegue en `erp_egresos.crear` y exija `fin_pagos`; sin factura responde 422. Verificar con pruebas HTTP del pago normal (`CEG-…`) y del sobrepago con 422.
- [x] 3.2 Hacer que `POST /erp/cxp/facturas` resuelva y guarde `tercero_id` (por id o por NIT) y deje la factura `EMITIDA`. Verificar con una prueba que la factura nueva queda con tercero y estado `EMITIDA`.
- [x] 3.3 Agregar al arranque el relleno idempotente de `tercero_id` por NIT, la corrección de estado de las facturas `BORRADOR` contabilizadas y el agrupamiento de pagos `PAGO` antiguos en egresos `historico` (design §9). Verificar arrancando dos veces sobre una base con datos antiguos: un egreso por pago, número original conservado, sin consumir consecutivo.

## 4. API

- [x] 4.1 Crear `api/v1/endpoints/erp_egresos.py` con el router `/erp/gastos/pagos` (design §8) y los permisos `fin_pagos`, `fin_tesoreria` y `fin_anular`; registrarlo en `api/v1/router.py` bajo `erp`. Verificar con pruebas HTTP de filtros combinados, lista vacía con 200 y 403 sin permiso al crear.
- [x] 4.2 Agregar `POST /erp/cxp/facturas/{id}/anticipos` y `/{pago_id}/desaplicar`, y en el detalle de la factura de proveedor sus pagos con `egreso_id`, número y origen. Verificar con una prueba de la respuesta del detalle.
- [x] 4.3 Agregar `pdf_egreso` en `core/erp_ventas_pdf.py` y `GET /{id}/pdf`. Verificar con una prueba que el texto del PDF contiene las notas y no los comentarios internos.

## 5. Frontend

- [x] 5.1 Agregar la sección `section.gastos` a `ERP_SECTIONS` y la opción «Pagos» a `ERP_NAV_ITEMS`, la ruta `/erp/gastos/pagos` en `App.tsx` y los textos de idioma. Verificar que `npm run build` compila y que la opción aparece bajo Gastos.
- [x] 5.2 Crear `ERPPagosEgresos.tsx` con listado, chips de estado, filtros en la URL, «Limpiar filtros», estado vacío y panel de detalle con PDF, anulación y comentarios. Verificar en el navegador los filtros combinados y el estado vacío.
- [x] 5.3 Agregar el formulario «+ Nuevo pago» con los tres tipos: tabla de facturas por pagar con «Monto a pagar», líneas de cuenta con IVA y centro de costo, retenciones con concepto y casilla «Asumida», totales bruto/retenciones/neto y confirmación de sobregiro. Verificar en el navegador un egreso de cada tipo.
- [x] 5.4 En `ERPCxP.tsx`: diálogo «Aplicar anticipo», desaplicar, enlace al egreso desde cada pago y retenciones del anticipo. Verificar en el navegador una aplicación parcial y su desaplicación.

## 6. Integración

- [x] 6.1 Extender `backend/tests/humo_erp.py`: anticipo a proveedor → factura de proveedor → aplicar anticipo → egreso que paga el resto → anular egreso → pago a cuentas con retención asumida. Comprobar al final el saldo de 220505, de 133005 y el `saldo_contable` de la cuenta. Verificar que el humo termina en verde.
- [x] 6.2 Arrancar con `MODULOS_SERVIDOR=erp` y verificar que monta `/erp/gastos/pagos` sin cargar WMS ni POS, y que `grep -nE "(^|[^a-z])(wms|pos|reencauche)_" app/core/erp_egresos.py app/api/v1/endpoints/erp_egresos.py` no devuelve nada.

## Workflow follow-up

- ~~Archivar `erp-tercero-en-asientos` y `erp-impuestos-y-retenciones` antes que este cambio.~~ Archivados el 29 de noviembre de 2026.
- Los specs de este cambio ya se sincronizaron a `openspec/specs/erp/` (anticipos-proveedores, pagos-egresos-consulta, pagos-egresos-registro): al archivarlo, usar `openspec archive erp-pagos-egresos --skip-specs`.
- Anotar en la nota de despliegue el formato `CEG-…` y el 422 por sobrepago en `POST /erp/pagos`.
