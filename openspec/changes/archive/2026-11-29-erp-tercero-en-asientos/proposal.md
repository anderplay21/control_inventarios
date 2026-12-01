# Proposal

## Why

Cada línea contable guarda el tercero en `erp_comprobante_lineas.tercero`, una columna de texto. El motor escribe ahí el id convertido a cadena (`str(ln.tercero_id)`, en `erp_motor.py:362`), y por eso el libro mayor y el libro diario muestran "17" en vez del nombre del tercero. Los comprobantes manuales escriben texto libre en la misma columna. Con el tercero así no se puede:

- sacar el auxiliar ni el balance de prueba por tercero;
- generar la información exógena (formatos 1001 a 2276);
- expedir certificados de retención;
- hacer el cierre de cuentas por tercero.

Es la prioridad 1 de `docs/erp/mapeo-alegra.md` §10 y está confirmada en `docs/erp/comparativo-alegra.md` §2.1. Las prioridades 4, 5, 6 y 7 dependen de ella.

## What Changes

- `erp_comprobante_lineas` gana la columna `tercero_id`, con clave foránea a `erp_terceros`, y un índice `(tercero_id, cuenta_id)`. La columna `tercero` pasa a llamarse **texto histórico**: solo la leen las líneas antiguas que no se pudieron resolver, y ninguna línea nueva escribe en ella.
- El motor (`erp_motor.asentar`) escribe `tercero_id` y deja de escribir el id como texto.
- Una **migración al arranque**, idempotente, resuelve las líneas existentes en este orden:
  1. un texto de solo dígitos que coincide con el id de un tercero de la empresa;
  2. una identificación normalizada que coincide con el NIT de un tercero;
  3. una razón social normalizada que coincide con un único tercero.

  Las líneas que no se resuelven conservan su texto y aparecen en un reporte de pendientes.
- Las cuentas del plan ganan la marca **`exige_tercero`**. La semilla la activa en las cuentas de cartera, proveedores, anticipos, retenciones y obligaciones con terceros. Una línea en una de esas cuentas sin tercero se rechaza, tanto en el motor como en el comprobante manual.
- Se crea un **tercero genérico "Consumidores finales"** (`222222222222`). Lo siembra la semilla y lo usan los documentos sin tercero (consumidor final, POS) en las cuentas que exigen tercero.
- **Comprobante manual** (`POST /erp/contabilidad/comprobantes`): cada línea recibe `tercero_id`. El campo `tercero` de texto se acepta un tiempo solo si se puede resolver a un tercero; si no, se rechaza. Además, el comprobante manual pasa a validar el período abierto y que la cuenta acepte movimientos, como ya hace el motor. **BREAKING:** un cliente de la API que mande nombres libres de tercero recibe un 422.
- El **libro mayor** y el **libro diario** devuelven `tercero_id`, `tercero_nombre` y `tercero_identificacion`, y admiten el filtro `tercero_id`.
- Frontend: selector de tercero con búsqueda en las líneas del comprobante manual, y nombre del tercero en los libros.

Fuera de alcance: el auxiliar por tercero, el balance por tercero y la exógena (van en `erp-reportes-financieros-y-fiscales`), el cierre por tercero (`erp-tipos-comprobante-y-cierre-anual`) y el tercero en la factura de proveedor (`erp-pagos-egresos`).

## Capabilities

### New Capabilities
- `erp/asientos-por-tercero`: tercero como entidad en cada línea contable, cuentas que exigen tercero, tercero genérico, migración de las líneas antiguas, y consulta y filtro por tercero en los libros.

### Modified Capabilities
<!-- Ninguna en openspec/specs/: el comprobante contable y los libros no tienen spec todavía. -->

## Impact

- **Backend:**
  - `infrastructure/models/erp.py`: `ERPComprobanteLinea.tercero_id` y su relación, y `ERPPlanCuenta.exige_tercero`.
  - `core/erp_motor.py`: `asentar` escribe la FK y valida `exige_tercero`; nueva función `tercero_generico(db, empresa_id)`.
  - `core/erp_semilla.py`: marca `exige_tercero` y siembra el tercero genérico.
  - `api/v1/endpoints/erp.py`: esquema y validaciones del comprobante manual.
  - `api/v1/endpoints/erp_contable.py`: libro mayor, libro diario y `GET /contabilidad/terceros-pendientes`.
  - `main.py`: `ADD COLUMN`, índice y backfill.
  - `core/erp_ventas.py` y `core/erp_recibos.py`: usar el tercero genérico cuando la factura o el recibo no tienen tercero.
- **Frontend:** `pages/ERPContabilidad.tsx` (formulario de comprobante y libros) y `pages/erp/nucleo.tsx` (tipo `tercero`).
- **Datos:** dos columnas nuevas y un backfill. No se borra nada.
