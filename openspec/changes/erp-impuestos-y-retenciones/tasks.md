# Tasks

## 1. Esquema y migración

- [ ] 1.1 Agregar a `ERPTipoImpuesto` las columnas `empresa_id`, `tipo_texto`, `descontable`, las cuatro cuentas y `codigo_dian`. Agregar a `ERPReglaImpuesto` las columnas `cuenta_practicada_id`, `cuenta_soportada_id`, `cuenta_asumida_id` y `por_mil`. Crear el modelo `ERPLineaImpuesto`. Agregar en `ERPComprobanteLinea` las columnas `base`, `impuesto_id` y `retencion_id` (design §7). Escribir los `ADD COLUMN` y `CREATE TABLE` en `main._migrar_esquema` y cambiar el índice único a `(empresa_id, codigo)`. Verificar arrancando dos veces.
- [ ] 1.2 Implementar la migración `impuestos_v2` (design §2): copia por empresa, reapunte de las líneas de factura, traslado de las `RETENCION_*` a reglas y llenado de las cuentas desde las reglas contables. Verificar con una prueba de dos empresas que comparten un código con tarifas distintas y del escenario «Retención antigua».

## 2. Semilla

- [ ] 2.0 Corregir los códigos 2365 de la semilla (236515 honorarios, 236525 servicios, 236530 arrendamientos) y renombrar en las empresas ya sembradas solo las cuentas sin movimiento y con el nombre original (design §8). Verificar con una prueba de una empresa sembrada con y sin movimientos en la 236525.
- [ ] 2.1 Sembrar las cuentas 240815, 240820, 2412/241205 y 531520, los impuestos IVA 19/5/exento/excluido e INC 8 % con sus cuatro cuentas, y las 13 retenciones con sus tres cuentas y la nota de verificación (design §8). Verificar que sembrar dos veces no duplica nada y que las 5 retenciones existentes conservan su tarifa.

## 3. Motor y cálculo

- [ ] 3.1 Agregar `impuesto_id` y `retencion_id` a `Linea`. Agregar el nivel `TRIBUTARIA` con la tabla `CUENTA_TRIBUTARIA` en `resolver_cuenta` y los papeles `impuesto_generado`, `impuesto_descontable` y `retencion_asumida` en `NATURALEZA_POR_EVENTO`. Persistir `Linea.base`. Verificar con pruebas del escenario «Nota crédito» y de que una retención en `RECAUDO_CLIENTE` va a la soportada y en `PAGO_PROVEEDOR` a la practicada.
- [ ] 3.2 En `erp_impuestos`, agregar `calcular_linea(impuestos=[...])` para impuestos múltiples, `distribuir_impuestos_compra` (no descontable) y el atributo `asumida` en el resultado de las retenciones. Ajustar `reglas_vigentes` para filtrar por municipio en RETEICA. Verificar con pruebas de «Bebida azucarada», «INC en una compra de restaurante», «Debajo de la base mínima», «Autorretenedor» y «ReteICA de otro municipio».

## 4. Factura de venta y recibos

- [ ] 4.1 En `erp_ventas`, guardar el detalle en `erp_linea_impuestos`, rechazar un segundo impuesto si la configuración está inactiva y emitir una `Linea` por impuesto con su base. Verificar con el escenario «Factura con dos tarifas» y una prueba de regresión de los totales por cuenta.
- [ ] 4.2 En `erp_recibos`, pasar `retencion_id` en las líneas de retención para que vayan a la cuenta soportada del concepto. Verificar con `pytest tests -k recibos` en verde y con el escenario «Retención que le practican a la empresa».

## 5. API

- [ ] 5.1 Cambiar `/tributacion/impuestos`: filtro por empresa, los campos nuevos y un 422 para los tipos de retención. Cambiar `/tributacion/reglas`: las cuentas nuevas y la creación de una regla nueva que cierra la vigencia de la anterior. Agregar las claves `tributacion.multiples_impuestos` y `tributacion.retenciones_asumidas` en `/config/general`. Ajustar `erp_ventas_ia` al filtro por `tipo_texto`. Verificar con pruebas HTTP de «Mismo código en dos empresas», «Intento de crear una retención como impuesto» y «Cambio de tarifa».

## 6. Frontend

- [ ] 6.1 En `ERPTributacion.tsx`, crear las pestañas Impuestos y Retenciones, con las cuentas (selector de cuentas de movimiento), el descontable, la vigencia, el municipio para ReteICA (en ‰) y la configuración avanzada. Verificar con `npm run build` y en el navegador creando una regla con vigencia nueva.
- [ ] 6.2 En `ERPFacturaVenta.tsx`, agregar la opción «+ impuesto» en la línea cuando la configuración está activa, y mostrar el desglose de impuestos en los totales. Verificar en el navegador el escenario «Bebida azucarada».

## 7. Integración

- [ ] 7.1 Extender `tests/humo_erp.py`: factura con IVA 19 % y 5 % → nota crédito → recibo con retención soportada → balance de comprobación cuadrado, con saldos en 240805, 240815 y 135515. Verificar que el humo termina en verde.

## Workflow follow-up

- `erp-pagos-egresos` y `erp-compras-documento-soporte` usan `retencion_id`, `asumida` y `distribuir_impuestos_compra`.
- Un change posterior elimina las columnas obsoletas (`cuenta_debito_id`, `cuenta_credito_id`, `tipo` y `ERPReglaImpuesto.cuenta_id`).
