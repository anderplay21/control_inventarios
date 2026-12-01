# Tasks

## 1. Esquema y contabilidad base

- [x] 1.1 Agregar `ERPLineaFacturaProveedor`, `ERPRetencionFacturaProveedor`, `ERPNotaCompra`, `ERPLineaNotaCompra` y `ERPComprasMapeo` (`infrastructure/models/erp_compras.py`), las columnas nuevas de `ERPFacturaProveedor` (design §2; `tercero_id` ya existe desde P4) y `tercero_id` en `ERPOrdenCompra`; exportarlos en `infrastructure/models/__init__.py`. Verificar que `python -c "import app.infrastructure.models"` importa sin error.
- [x] 1.2 Agregar en `main.py` las tablas, columnas, el índice único parcial `uq_efp_proveedor_numero` y el único de `cufe`; si hay duplicados vigentes, listarlos en el log y no crear el índice. Verificar arrancando dos veces seguidas sin errores y con `\d erp_lineas_factura_proveedor` correcto.
- [x] 1.3 Agregar a `NATURALEZA_POR_EVENTO` `COMPRA_NOTA_CREDITO`, `COMPRA_NOTA_DEBITO`, `COMPRA_DOCUMENTO_SOPORTE`, `COMPRA_NOTA_AJUSTE_DS` (`retencion_asumida` en `COMPRA_FACTURA` ya existe desde P3), con sus reglas en `erp_semilla`, y reemplazar los nombres reservados `COMPRA_NOTA` y `DOCUMENTO_SOPORTE` en `EVENTOS_RETENCION_PRACTICADA` y `CUENTA_TRIBUTARIA` (design §6). Verificar que sembrar dos veces no duplica filas y que una nota crédito toma la cuenta de devoluciones en compras del IVA (240820).
- [x] 1.4 Agregar `defusedxml` a `backend/requirements.txt` y la clave de permiso `fin_cxp`, sembrada a los perfiles con `fin_pagos`. Verificar que `pip install -r requirements.txt` instala y que un perfil con `fin_pagos` obtiene `fin_cxp` al arrancar.

## 2. Factura de compra

- [x] 2.1 Crear `core/erp_compras.py` con `FacturaCompraEntrada`, cálculo de totales por línea y validaciones (tercero, número único por proveedor, cuentas de movimiento, al menos una línea, vencimiento por días de crédito). Verificar con pruebas de los totales 1.400.000 / 171.000 / 1.571.000, la factura repetida del mismo proveedor y la del otro proveedor.
- [x] 2.2 Calcular las retenciones por concepto con `erp_impuestos.liquidar_documento` sobre la suma de bases, editables y asumibles. Verificar con pruebas de la base sumada (dos líneas de 600.000) y de la ReteIVA de 28.500.
- [x] 2.3 Contabilizar `COMPRA_FACTURA` por línea con `cuenta_id`, `centro_costo_id`, `tercero_id` y retenciones separadas; dejar la factura `EMITIDA` con su `comprobante_id`. Verificar con una prueba del asiento del mantenimiento de 1.000.000 (514510, 240810, 236525, 220505; la 514510 la crea la prueba, no está en la semilla operativa).
- [x] 2.4 Declarar la interfaz `ProveedorRecepciones` en `erp_compras.py` y registrar la implementación desde el arranque del módulo WMS con `wms_contable.valor_por_facturar`; el tipo `RECEPCION` solo se acepta si hay proveedor registrado. Verificar con `MODULOS_SERVIDOR=erp` que el tipo se rechaza y con WMS montado que salda la 220510.
- [x] 2.5 Implementar la factura desde OC (`GET /ordenes/{oc_id}/pendiente`) y la actualización de lo facturado por línea de OC. Verificar con una prueba de la orden de 100 unidades con 60 facturadas.
- [x] 2.6 Ampliar `erp_egresos.saldo_proveedor` con las notas y hacer que `_asiento_de_compra` use `comprobante_id` antes que la referencia. Implementar `anular_factura` con motivo, reverso y rechazo si tiene pagos o notas vigentes, y ampliar `saldo_proveedor` con notas. Verificar con pruebas de anulación limpia, rechazo por pago y reutilización del número tras anular.
- [x] 2.7 Hacer que `POST /erp/cxp/facturas` delegue en el servicio con una línea, y la conversión de facturas existentes al arrancar (design §9). Verificar con la prueba de compatibilidad (saldo 1.165.000) y arrancando dos veces sobre una factura antigua sin cambiar su comprobante.

## 3. Notas de compra

- [x] 3.1 Implementar la nota crédito con límites por línea, reverso proporcional de retenciones, asiento `COMPRA_NOTA_CREDITO` y saldo a favor cuando la factura está pagada (anticipo `POR_APLICAR` de P4 sin movimiento bancario, design §5). Verificar con pruebas de la devolución de 2 de 10 unidades (233.000), devolver más de lo facturado y factura pagada.
- [x] 3.2 Implementar la nota débito y la anulación de notas. Verificar con pruebas del ajuste de 119.000 y del rechazo al anular una nota débito ya pagada.

## 4. Documento soporte

- [x] 4.1 Aceptar `DOCUMENTO_SOPORTE` y `NOTA_AJUSTE_DS` en `erp_facturacion.py` y agregar el modo CUDS a `facturacion_dian.codigo_unico`; validarlo contra el ejemplo del anexo técnico del documento soporte o dejar el pendiente marcado en el código. Verificar con una prueba unitaria del CUDS y de la numeración concurrente.
- [x] 4.2 Implementar `emitir_documento_soporte` (validación de no obligado, confirmación registrada, número de la resolución, CUDS, `POR_TRANSMITIR`, asiento `COMPRA_DOCUMENTO_SOPORTE`) y declarar la interfaz `TransmisorDIAN`. Verificar con pruebas del transporte de 800.000 con 1 % y del rechazo a un responsable de IVA.
- [x] 4.3 Implementar la nota de ajuste con motivo obligatorio, resolución propia, CUDS y asiento. Verificar con una prueba del ajuste de 100.000 (99.000 / 1.000).

## 5. Importación de XML

- [x] 5.1 Crear `core/erp_compras_xml.py`: lectura de XML o ZIP con `defusedxml`, extracción del Invoice desde el AttachedDocument y de los campos de design §7. Verificar con pruebas sobre tres XML reales anonimizados de proveedores distintos, uno con entidad externa (rechazado) y una nota crédito (rechazada con mensaje).
- [x] 5.2 Implementar `previsualizar` (adquiriente, CUFE duplicado, cuadre, proveedor existente o propuesto, cuentas desde `erp_compras_mapeo`) sin escribir. Verificar con una prueba que no crea filas y con la del CUFE repetido.
- [x] 5.3 Implementar `confirmar`: crea el tercero si se aprobó, crea la factura `origen = XML`, adjunta el XML y actualiza el mapeo. Verificar con pruebas de la factura de 2.380.000 y de la segunda importación que propone 513530.

## 6. API

- [x] 6.1 Crear `api/v1/endpoints/erp_compras.py` con los routers de design §8 y los permisos `fin_cxp`/`fin_contabilidad`; registrarlo bajo `erp`. Verificar con pruebas HTTP de filtros, lista vacía con 200 y 403 sin permiso.
- [x] 6.2 Agregar los PDF de factura de compra (interno), documento soporte y nota de ajuste en `core/erp_ventas_pdf.py`. Verificar con una prueba que el PDF del documento soporte contiene número, resolución y CUDS.

## 7. Frontend

- [x] 7.1 Agregar «Facturas de compra» y «Documento soporte» a la sección `section.gastos` del menú, las rutas `/erp/gastos/facturas-compra` y `/erp/gastos/documentos-soporte` y los textos de idioma. Verificar que `npm run build` compila.
- [x] 7.2 Crear `ERPFacturasCompra.tsx`: listado con filtros, formulario con líneas por tipo, retenciones editables y asumidas, traer desde OC, detalle con asiento, notas, pagos y anulación. Verificar en el navegador una factura de cada tipo de línea y una nota crédito. *(Revisado el 2026-11-30: líneas a cuenta e inventario y nota crédito; la línea de recepción la cubren las pruebas de integración. La revisión halló que la nota crédito prorrateaba la retención por el subtotal total y no por concepto: corregido en `erp_compras.crear_nota`.)*
- [x] 7.3 Agregar el diálogo «Importar XML» con carga, previsualización editable (cuentas, proveedor nuevo) y confirmación. Verificar en el navegador con un XML real. *(Revisado el 2026-11-30 con la copia anonimizada de Novaventa, cambiando el adquiriente al NIT de la empresa de desarrollo.)*
- [x] 7.4 Crear `ERPDocumentoSoporte.tsx`: emisión, confirmación de no obligado, nota de ajuste y PDF. Verificar en el navegador un documento y su nota.

## 8. Integración

- [x] 8.1 Extender `backend/tests/humo_erp.py`: importar XML → factura de compra → nota crédito parcial → documento soporte → nota de ajuste. Comprobar al final el saldo de 220505, 240810 y 2365. Verificar que el humo termina en verde.
- [x] 8.2 Arrancar con `MODULOS_SERVIDOR=erp` y verificar que monta los routers de compras sin cargar WMS ni POS, y que `grep -nE "(^|[^a-z])(wms|pos|reencauche)_" app/core/erp_compras.py app/core/erp_compras_xml.py app/api/v1/endpoints/erp_compras.py` no devuelve nada.

## Workflow follow-up

- ~~Archivar `erp-tercero-en-asientos` y `erp-impuestos-y-retenciones`~~ (archivados el 29 de noviembre de 2026). Archivar `erp-pagos-egresos` (con `--skip-specs`) cuando se verifiquen sus tareas 5.x en el navegador.
- ~~Tarea 5.1~~ cerrada el 29 de noviembre de 2026 con tres XML reales anonimizados de proveedores distintos (Camisería Europea/Taxxa, Novaventa/Carvajal, Credifactory/Siigo) en `backend/tests/integration/datos/xml_compras/`.
- Validar el CUDS (`facturacion_dian.codigo_unico_ds`) contra el ejemplo del anexo técnico del documento soporte antes de transmitir.
- Revisar en el navegador las tareas 7.x.
