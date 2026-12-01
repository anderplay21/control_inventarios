# Proposal

## Why

La factura de compra del ERP es hoy un encabezado con totales: `ERPFacturaProveedor` no tiene líneas, guarda el proveedor como texto, junta todas las retenciones en un solo número que siempre se contabiliza como ReteFuente de compras (236540), carga todo el subtotal a un único papel `gasto` y no impide registrar dos veces la misma factura del mismo proveedor. Con eso no se puede saber qué se compró, a qué cuenta o centro de costo fue cada concepto, ni declarar bien ReteIVA y ReteICA.

Tampoco existen el **documento soporte** (obligatorio en Colombia para compras a personas no obligadas a facturar, Resolución DIAN 000167 de 2021), su nota de ajuste, las notas crédito y débito de proveedor, ni la carga de facturas electrónicas recibidas desde su XML. El mapeo de Alegra (`docs/erp/mapeo-alegra.md`, sección 4 y prioridad 5) los muestra como parte del menú Gastos.

La nota débito de **ventas** ya existe (`POST /erp/ingresos/facturas/{id}/notas-debito`) y queda fuera de este cambio.

## What Changes

- **Factura de compra con líneas** en el menú **Gastos > Facturas de compra**: proveedor como tercero, número del proveedor, fechas, moneda, centro de costo, orden de compra opcional y líneas de tipo *cuenta contable*, *inventario* (con referencia y bodega opcionales) o *recepción por facturar*, cada una con cantidad, precio, descuento, impuesto, concepto de retención y centro de costo.
- Contabilización **por línea** del evento `COMPRA_FACTURA`, con ReteFuente, ReteIVA y ReteICA separadas en sus cuentas y con el tercero en cada línea del asiento.
- Unicidad del número de factura por proveedor y del CUFE por empresa.
- Estados reales de la factura de compra (`EMITIDA`, `PARCIALMENTE_PAGADA`, `PAGADA`, `ANULADA`) y anulación con reverso.
- **Notas de compra**: nota crédito del proveedor (devolución o descuento) y nota débito del proveedor (mayor valor), asociadas a una factura de compra, que ajustan su saldo y se contabilizan.
- **Documento soporte** con su propia resolución DIAN (`DOCUMENTO_SOPORTE`), numeración atómica, CUDS calculado y estado `POR_TRANSMITIR`, y su **nota de ajuste** (`NOTA_AJUSTE_DS`). Solo se permite a terceros no obligados a facturar.
- **Importación de XML** de facturas electrónicas recibidas (AttachedDocument UBL 2.1, suelto o en ZIP): lee proveedor, número, CUFE, fechas, líneas, impuestos y retenciones, propone la cuenta de cada línea con lo aprendido de importaciones anteriores del mismo proveedor y crea la factura de compra tras la revisión del usuario.
- La OC del ERP gana `tercero_id`; la factura puede traer sus líneas pendientes.

Fuera de alcance: transmitir el documento soporte a la DIAN y los eventos RADIAN de acuse (quedan como interfaz declarada, igual que `facturacion_dian.py`), descargar los XML desde el buzón de correo o desde la DIAN, el catálogo de ítems del ERP y el costo promedio (la línea de inventario usa una cuenta de inventario y una referencia en texto), y las compras en moneda extranjera con diferencia en cambio.

## Capabilities

### New Capabilities
- `erp/factura-compra`: registro, contabilización por línea, consulta y anulación de la factura de compra.
- `erp/notas-compra`: notas crédito y débito del proveedor sobre una factura de compra.
- `erp/documento-soporte`: documento soporte a no obligados a facturar y su nota de ajuste, con resolución y CUDS.
- `erp/compras-xml-dian`: importación de facturas electrónicas recibidas desde su XML.

### Modified Capabilities
<!-- Ninguna modificada en su texto. `erp/pagos-egresos-registro` y `erp/anticipos-proveedores` (ya en specs) leen el saldo de la factura de compra con `erp_egresos.saldo_proveedor`, que este cambio amplía con las notas. -->

## Impact

- **Backend:**
  - `core/erp_compras.py` (nuevo): servicio de factura de compra, notas y documento soporte.
  - `core/erp_compras_xml.py` (nuevo): lectura del AttachedDocument con `defusedxml`.
  - `api/v1/endpoints/erp_compras.py` (nuevo): routers `/erp/gastos/facturas-compra`, `/erp/gastos/documentos-soporte` y `/erp/gastos/importar-xml`.
  - `api/v1/endpoints/erp.py`: `POST /erp/cxp/facturas` delega en el servicio nuevo con una sola línea (compatibilidad).
  - `core/facturacion_dian.py`: tipos `DOCUMENTO_SOPORTE` y `NOTA_AJUSTE_DS` y el CUDS.
  - `api/v1/endpoints/erp_facturacion.py`: los tipos nuevos en la resolución.
  - `core/erp_motor.py` y `core/erp_semilla.py`: eventos `COMPRA_NOTA_CREDITO`, `COMPRA_NOTA_DEBITO`, `COMPRA_DOCUMENTO_SOPORTE`, `COMPRA_NOTA_AJUSTE_DS` y sus reglas.
  - `infrastructure/models`: líneas de factura de compra, notas de compra, documento soporte, mapeo de importación; columnas nuevas en `ERPFacturaProveedor` y `ERPOrdenCompra`.
  - `main.py`: tablas, columnas, índices únicos y la conversión de las facturas existentes a una línea.
- **Frontend:** sección Gastos con «Facturas de compra» y «Documento soporte», páginas nuevas `ERPFacturasCompra.tsx` y `ERPDocumentoSoporte.tsx`, diálogo de importación de XML y textos de idioma.
- **Dependencias nuevas:** `defusedxml` en `backend/requirements.txt`.
- **Dependencias de cambios:** requiere `erp-tercero-en-asientos` y `erp-impuestos-y-retenciones` (archivados el 29 de noviembre de 2026) y se apoya en `erp-pagos-egresos` (implementado), que ya agregó `tercero_id` a la factura de proveedor, `saldo_proveedor`, los anticipos a proveedor y la sección Gastos del menú.
