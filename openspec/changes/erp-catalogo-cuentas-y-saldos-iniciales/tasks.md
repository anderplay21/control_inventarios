# Tasks

## 1. Catálogo PUC

- [ ] 1.1 Crear `core/datos/puc_colombia.csv` con las clases, los grupos y las cuentas de 4 dígitos del Decreto 2650, y un lector que deduzca el tipo y la naturaleza por clase (design §1). Verificar con una prueba que todos los códigos tienen padre en el archivo y que no hay códigos repetidos.
- [ ] 1.2 Agregar el parámetro `nivel` a `sembrar_empresa` y a `POST /contabilidad/sembrar`, y sembrar la 370510 con la regla `SALDOS_INICIALES/ajuste_saldos_iniciales`. Verificar que sembrar el nivel completo dos veces no duplica filas y que una cuenta renombrada conserva su nombre.
- [ ] 1.3 Validar la jerarquía al crear o editar cuentas: el padre se busca por el prefijo más largo, y una cuenta con movimientos no puede pasar a agrupadora. Verificar con pruebas de los dos escenarios de «Jerarquía por código».

## 2. Importación y exportación

- [ ] 2.1 Crear `core/erp_catalogo.py` con `leer_archivo` (CSV `;`/`,` y XLSX con openpyxl) y `previa_importacion`, que devuelve la acción y los errores por fila. Verificar con una prueba del escenario «Vista previa con errores».
- [ ] 2.2 Implementar `aplicar_importacion` en una sola transacción, con orden por longitud de código para que los padres del mismo archivo se creen primero, y exponer `POST /contabilidad/catalogo/importar?modo=`. Verificar con pruebas de «Padre en el mismo archivo» y «Aplicar con errores».
- [ ] 2.3 Implementar `GET /contabilidad/catalogo/exportar` en XLSX. Verificar con la prueba de ida y vuelta.

## 3. Saldos iniciales

- [ ] 3.1 Agregar el evento `SALDOS_INICIALES` con el papel de doble naturaleza y el tipo `APERTURA` al motor. Implementar `previa_saldos` en `erp_catalogo`: resuelve cuentas por código y terceros por identificación, aplica las validaciones de movimiento y `exige_tercero`, y calcula la diferencia. Verificar con pruebas de «Cartera sin tercero» y «Carga descuadrada».
- [ ] 3.2 Implementar `aplicar_saldos` (comprobante SI y cierre del período de corte) y la recarga con reverso (design §3). Exponer `POST /contabilidad/saldos-iniciales?modo=` y `GET /contabilidad/saldos-iniciales`. Verificar con pruebas de «Carga que cuadra», «Registrar un documento antes del corte», «Recarga sin movimientos posteriores» y «Recarga con movimientos posteriores».

## 4. Jerarquía de cuentas

- [ ] 4.1 Agregar las columnas `ERPComprobante.evento` y `ERPComprobanteLinea.papel`, `condicion`, `item_ref`, `cuenta_fija` y `cuenta_origen`, y el modelo `ERPCuentaItem` con su tabla, en `main._migrar_esquema`. Verificar arrancando dos veces.
- [ ] 4.2 Reemplazar `cuenta_para` por `resolver_cuenta` (design §5), con la memoria ampliada, y hacer que `asentar` guarde el papel, el origen y el evento. Agregar `item_ref` a `Linea`. Verificar con pruebas de los cuatro escenarios de «Orden de resolución de cuentas» y con `pytest tests -k erp` en verde sin `jerarquia_desde`.
- [ ] 4.3 Validar las cuentas propias al guardar un tercero: CxC de activo y CxP de pasivo, que acepten movimientos. Exponer `GET/PUT /contabilidad/cuentas-item` y la clave `contabilidad.jerarquia_desde` en `/config/general`. Verificar con una prueba de «Cuenta propia agrupadora».
- [ ] 4.4 Pasar `item_ref="ERP:<referencia>"` desde `erp_ventas` en las líneas de ingreso, y `item_ref="WMS:<sku>"` desde `wms_contable` en las líneas de inventario y costo. Verificar con una prueba de «Ítem del WMS» y con `grep -n "wms" app/core/erp_motor.py` sin resultados.

## 5. Recontabilización

- [ ] 5.1 Implementar `erp_motor.recontabilizar(db, empresa_id, desde, aplicar)` por lotes, con la auditoría por comprobante, y `POST /contabilidad/recontabilizar` con el permiso `parametrizar`. Verificar con pruebas de «Cambio de la cuenta de un cliente» y «Línea con cuenta elegida por el usuario».

## 6. Frontend

- [ ] 6.1 Pantalla de catálogo: botones «Precargar PUC completo», «Importar» (con la vista previa en tabla y los errores resaltados) y «Exportar». Verificar en el navegador con un archivo que tenga errores.
- [ ] 6.2 Asistente de saldos iniciales: fecha de corte, grilla editable o archivo, vista previa con la diferencia, y aplicar o recargar. Verificar en el navegador el escenario «Carga descuadrada».
- [ ] 6.3 En la ficha del tercero, las cuentas CxC y CxP. En la configuración contable, la vigencia de la jerarquía, las cuentas por ítem y «Recontabilizar» con la vista previa. Verificar con `npm run build` y en el navegador el escenario del cliente con cuenta propia.

## 7. Integración

- [ ] 7.1 Extender `tests/humo_erp.py`: saldos iniciales → factura a un cliente con cuenta propia → cambio de la cuenta → recontabilizar → balance de comprobación cuadrado. Verificar que el humo termina en verde.

## Workflow follow-up

- Requiere `erp-tercero-en-asientos` archivado.
- `erp-impuestos-y-retenciones` agrega el nivel «cuenta del impuesto» a `resolver_cuenta`.
