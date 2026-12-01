# Proposal

## Why

El lado de ingresos ya tiene recibo de caja multi-factura, anticipos y otros ingresos (`erp-pagos-recibidos`, archivado el 16 de noviembre de 2026). El lado de egresos sigue como estaba antes de eso: `POST /erp/pagos` paga una sola factura de proveedor, no valida que el monto supere el saldo (solo lo trunca a cero y asienta el monto completo), no crea movimiento bancario ni toca `saldo_contable`, no exige permiso de ERP (usa `get_current_user`) y no permite pagar gastos directos a cuentas contables ni registrar anticipos a proveedores. Tampoco hay retenciones en el pago, que son obligatorias cuando se paga un gasto sin factura causada (honorarios, arriendos, servicios).

El mapeo de Alegra (`docs/erp/mapeo-alegra.md`, sección 4 y prioridad 4) muestra el comprobante de egreso como el documento central de Gastos: paga varias facturas de compra con abonos, o va directo a cuentas contables con impuesto, cantidad y retenciones.

## What Changes

- Nuevo submenú **Gastos > Pagos** (sección nueva `section.gastos` en el menú del ERP) con listado, filtros combinables, detalle y botón **+ Nuevo pago**.
- Nuevo documento **comprobante de egreso** con consecutivo propio por empresa (talonario `CEG`; `CE` ya lo usan los comprobantes contables de tipo `EGRESO`). Cada egreso pertenece a un tercero registrado, sale de una cuenta bancaria o caja, y tiene fecha, forma y medio de pago, moneda, centro de costo, notas visibles en el PDF y comentarios internos.
- Tres tipos de egreso:
  - **Pago a facturas de proveedor**: reparte el dinero entre una o varias facturas de compra del proveedor, con pagos totales o abonos.
  - **Anticipo a proveedor**: dinero entregado antes de recibir la factura. Se registra como activo en la 133005 «Anticipos a proveedores» y deja un saldo por legalizar.
  - **Pago a cuentas contables**: líneas con cuenta de movimiento, descripción, valor, cantidad, IVA descontable opcional y centro de costo.
- **Retenciones practicadas** (ReteFuente, ReteIVA, ReteICA) en *Anticipo* y *Pago a cuentas contables*, sugeridas desde `erp_reglas_impuesto` por concepto, base, municipio y marcas del tercero, editables y con la opción **retención asumida** (la empresa la paga como gasto y no la descuenta del proveedor). En *Pago a facturas* las retenciones viven en la factura de compra y el egreso solo las muestra.
- **Aplicar anticipo de proveedor** desde la factura de compra, y **desaplicar**.
- Cada egreso crea su movimiento bancario (débito) y resta su valor neto al `saldo_contable` de la cuenta. Anular el egreso reversa asiento, movimiento y saldos de las facturas.
- La factura de proveedor gana `tercero_id` (FK a `erp_terceros`), con relleno de las existentes por NIT normalizado.
- `POST /erp/pagos` de tipo `PAGO` pasa a crear un egreso de una sola línea por el servicio nuevo, con la validación de saldo. **BREAKING**: los pagos nuevos a proveedor se numeran `CEG-AAAA-NNNNNN` y un monto mayor que el saldo se rechaza con 422 en vez de truncarse.
- PDF del comprobante de egreso.
- Los pagos a proveedor existentes se agrupan en egresos históricos al arrancar.

Fuera de alcance: dispersión de pagos por archivo plano bancario, pagos recurrentes programados, transferencias entre cuentas propias (van en Tesorería), pagos en moneda extranjera con diferencia en cambio, devolución de anticipos por el proveedor y el certificado de retención (se especifica en reportes fiscales).

## Capabilities

### New Capabilities
- `erp/pagos-egresos-registro`: creación del comprobante de egreso en sus tres tipos, validaciones, retenciones practicadas y asumidas, consecutivo, asiento, movimiento bancario y anulación.
- `erp/pagos-egresos-consulta`: acceso por el menú Gastos, listado, filtros, detalle y PDF.
- `erp/anticipos-proveedores`: saldo por legalizar por proveedor, aplicación y desaplicación sobre facturas de compra.

### Modified Capabilities
<!-- Ninguna con spec vigente: la factura de proveedor no tiene spec en `openspec/specs/erp/`. La factura de compra con líneas se especifica en `erp-compras-documento-soporte`. -->

## Impact

- **Backend:**
  - `core/erp_egresos.py` (nuevo): servicio de egresos, anticipos a proveedores y anulación.
  - `api/v1/endpoints/erp_egresos.py` (nuevo): router `/erp/gastos/pagos`, registrado en `api/v1/router.py` bajo el módulo `erp`.
  - `api/v1/endpoints/erp.py`: `POST /erp/pagos` de tipo `PAGO` delega en el servicio; `POST /cxp/facturas` guarda `tercero_id`.
  - `core/erp_motor.py`: eventos `ANTICIPO_PROVEEDOR`, `OTRO_EGRESO` y `APLICACION_ANTICIPO_PROVEEDOR`, y papeles de retención en `PAGO_PROVEEDOR`.
  - `core/erp_semilla.py`: reglas de los eventos nuevos (la 531520 «Impuestos asumidos» la crea `erp-impuestos-y-retenciones`).
  - `core/erp_ventas_pdf.py`: PDF del egreso.
  - `infrastructure/models`: tablas de egreso, líneas, retenciones y comentarios; `egreso_id` en `ERPPago`; `tercero_id` en `ERPFacturaProveedor`.
  - `main.py`: `CREATE TABLE`/`ALTER` al arranque, relleno de `tercero_id` y agrupamiento de pagos anteriores.
- **Frontend:** `Sidebar.tsx` (sección Gastos), `App.tsx`, página nueva `ERPPagosEgresos.tsx`, `ERPCxP.tsx` (aplicar anticipo, enlace al egreso) y textos de idioma.
- **Datos:** tablas y columnas nuevas, todas aditivas.
- **Dependencias:** requiere `erp-tercero-en-asientos` (tercero como FK en las líneas del asiento) y `erp-impuestos-y-retenciones` (cuentas de retención practicada separadas de la soportada y retenciones asumidas). Puede implementarse antes que `erp-compras-documento-soporte`: paga las facturas de proveedor tal como existen hoy.
