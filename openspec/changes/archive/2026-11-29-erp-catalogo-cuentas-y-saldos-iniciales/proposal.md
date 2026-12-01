# Proposal

## Why

`core/erp_semilla.py` siembra un PUC operativo de unas 136 cuentas, que alcanza para facturar y recaudar. No alcanza para que una empresa real migre su contabilidad, por tres razones:

- **El catálogo está incompleto.** No tiene el PUC hasta el nivel de cuenta (4 dígitos), no se puede importar un catálogo propio y no se puede exportar.
- **No hay saldos iniciales.** No existe una forma de cargar los saldos de apertura, así que el balance del primer mes nunca cuadra con el sistema anterior.
- **El motor solo conoce la cuenta por defecto.** `erp_motor.cuenta_para` resuelve cada papel con `ERPReglaContable` (evento, papel, condición). Las cuentas propias de cada tercero (`ERPTercero.cuenta_cxc_id` y `cuenta_cxp_id`) ya existen en el modelo, pero nadie las usa. Tampoco se puede cambiar la parametrización y recontabilizar los periodos abiertos, como hace Alegra con «Actualizar registros contables».

Es la prioridad 2 de `docs/erp/mapeo-alegra.md` §10. Ver también `docs/erp/comparativo-alegra.md`.

## What Changes

- **PUC completo**:
  - Plantilla de datos `core/datos/puc_colombia.csv` con las clases 1 a 9, grupos y cuentas de 4 dígitos (Decreto 2650 de 1993), más las subcuentas que ya usa la semilla.
  - La siembra se vuelve opcional en dos niveles: **operativo** (el actual) y **completo**.
  - Sigue siendo idempotente y no pisa las cuentas editadas.
- **Importar catálogo propio** desde CSV o XLSX:
  - Tiene validación previa (vista previa con errores por fila) y luego aplica.
  - La jerarquía se deduce del código; el tipo y la naturaleza, de la clase cuando no vienen en el archivo.
  - No borra cuentas con movimientos.
- **Exportar el catálogo** a XLSX.
- **Saldos iniciales**:
  - Se cargan con una fecha de corte, desde un formulario o desde un archivo, por cuenta, tercero y centro de costo.
  - Generan un comprobante `APERTURA` («SI») con la fecha de corte.
  - Si la carga no cuadra, la diferencia va al papel `ajuste_saldos_iniciales` (por defecto la 370510 «Ajustes por saldos iniciales»), y el sistema lo avisa.
  - El período de la fecha de corte queda cerrado después de la carga.
  - Se puede recargar mientras el período siguiente no tenga movimientos, y la recarga reversa la anterior.
- **Jerarquía de cuentas por defecto** en el motor. Para cada línea manda, en este orden:
  1. la cuenta explícita de la línea;
  2. la cuenta del ítem (`erp_cuentas_item`, por módulo y referencia);
  3. la cuenta del tercero (cartera y anticipos con `cuenta_cxc_id`; proveedor con `cuenta_cxp_id`);
  4. la regla con condición;
  5. la regla general.

  La cuenta del impuesto entra en este mismo punto de extensión en `erp-impuestos-y-retenciones`.
- **Vigencia de la jerarquía**: la configuración dice desde qué fecha se usan las cuentas propias. Antes de esa fecha manda solo la regla.
- **Recontabilizar periodos abiertos**:
  - Cada línea automática guarda ahora su `papel`, su `condicion` y su `item_ref`, y cada comprobante guarda su `evento`.
  - Con eso, el sistema puede volver a resolver la cuenta de las líneas automáticas en los periodos abiertos a partir de una fecha.
  - Primero muestra una vista previa con las líneas que cambian; luego aplica y registra en la auditoría el antes y el después.

Fuera de alcance:
- El catálogo de presentación NIIF de Alegra: la agrupación para estados financieros va en P7.
- La carga de cartera y proveedores por documento (facturas históricas).
- Las cuentas por impuesto (P3).

## Capabilities

### New Capabilities
- `erp/catalogo-cuentas`: PUC completo, importación, exportación y reglas de la jerarquía de códigos.
- `erp/saldos-iniciales`: carga, validación, comprobante de apertura, cierre del período de corte y recarga.
- `erp/cuentas-por-defecto`: jerarquía de resolución de cuentas, cuentas por ítem, vigencia y recontabilización de periodos abiertos.

### Modified Capabilities
<!-- Ninguna en openspec/specs/. Usa `exige_tercero` de `erp/asientos-por-tercero` (change erp-tercero-en-asientos). -->

## Impact

- **Backend:**
  - `core/erp_semilla.py` y `core/datos/puc_colombia.csv` (nuevo).
  - `core/erp_catalogo.py` (nuevo): importación, exportación y saldos iniciales.
  - `core/erp_motor.py`: resolución jerárquica, columnas nuevas en las líneas, `recontabilizar`.
  - `infrastructure/models/erp.py`: `ERPComprobante.evento`, y `papel`, `condicion` e `item_ref` en `ERPComprobanteLinea`.
  - `infrastructure/models/erp_nucleo.py`: `ERPCuentaItem`.
  - `api/v1/endpoints/erp_contable.py`: rutas `/contabilidad/catalogo/*`, `/contabilidad/saldos-iniciales/*`, `/contabilidad/cuentas-item` y `/contabilidad/recontabilizar`.
  - `main.py`: esquema.
- **Frontend:** `ERPContabilidad.tsx`/`ERPConfig.tsx`: catálogo (importar y exportar), asistente de saldos iniciales, cuentas por ítem, cuentas del tercero en su ficha y recontabilización con vista previa.
- **Dependencias:** requiere `erp-tercero-en-asientos` (tercero como FK y `exige_tercero` para validar la carga de saldos).
