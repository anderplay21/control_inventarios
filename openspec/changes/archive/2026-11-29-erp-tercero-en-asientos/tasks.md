# Tasks

## 1. Esquema

- [x] 1.1 Agregar a `ERPComprobanteLinea` la columna `tercero_id` (FK a `erp_terceros`, admite nulos) con su relación `tercero_rel`, y a `ERPPlanCuenta` la columna `exige_tercero` (bool, default false). Documentar `tercero` como texto histórico. Verificar que `python -c "import app.infrastructure.models"` no falla.
- [x] 1.2 Agregar en `main._migrar_esquema` los `ADD COLUMN IF NOT EXISTS` y el índice `ix_ecl_tercero (tercero_id, cuenta_id)`. Verificar arrancando dos veces contra la base de desarrollo, sin errores, y con `\d erp_comprobante_lineas`.

## 2. Backfill y pendientes

- [x] 2.1 Implementar `_resolver_terceros_lineas(esquema)` con los tres pasos de design §7 y llamarla desde `_migrar_esquema`. Verificar con una prueba que cubra: un id numérico resuelto, un NIT con puntos y DV resuelto, una razón social única resuelta, homónimos sin resolver y un segundo arranque sin cambios.
- [x] 2.2 Agregar `GET /erp/contabilidad/terceros-pendientes` y `POST /erp/contabilidad/terceros-pendientes/resolver`, con permiso `editar_terceros` y registro en la auditoría. Verificar con una prueba HTTP que resolver un texto actualiza todas sus líneas y lo saca de la lista.

## 3. Motor

- [x] 3.1 En `erp_motor.asentar`, escribir `tercero_id` y dejar de escribir `tercero=str(...)`. Cargar en una sola consulta `exige_tercero` y `acepta_movimientos` de las cuentas resueltas, y fallar con `ErrorContable` antes de escribir. Verificar con pruebas: una línea de cartera sin tercero falla sin dejar el comprobante a medias, y una de gasto sin tercero pasa.
- [x] 3.2 Agregar `tercero_generico(db, empresa_id)` (insert idempotente) y el parámetro `permitir_generico` en `asentar`. Pasarlo desde `erp_ventas` (venta, NC, ND, castigo) y `erp_recibos`. Verificar con una prueba de factura de consumidor final con su recaudo y con `pytest tests -k "ventas or recibos"` en verde.
- [x] 3.3 Revisar todos los llamadores de `Linea(` en `app/core` (`wms_contable`, `reencauche_logistica`, `erp_demo` y otros) y pasar el tercero donde la cuenta lo vaya a exigir. Verificar con `python -m tests.humo_erp` en verde con la semilla marcada.

## 4. Semilla

- [x] 4.1 En `erp_semilla`, marcar `exige_tercero` en 1305, 1330, 1355, 2205, 2335, 2365, 2367, 2368, 2408 y 2805 y sus subcuentas, y sembrar el tercero genérico. Agregar la actualización única para las empresas ya sembradas, controlada en `erp_config_general`. Verificar que sembrar dos veces no duplica nada y que una cuenta desmarcada a mano no se vuelve a marcar.
- [x] 4.2 Hacer que `POST /erp/contabilidad/cuentas` herede `exige_tercero` del padre cuando no venga en el cuerpo. Verificar con una prueba de subcuenta de la 1305.

## 5. Comprobante manual

- [x] 5.1 Cambiar `ComprobanteLineaCreate` para que tenga `tercero_id` y deje `tercero` como campo obsoleto que se resuelve (design §6). Hacer que `crear_comprobante` arme `Linea` con `cuenta_id` y pase por la validación del motor (design §5). Validar el período también en `contabilizar`. Verificar con pruebas de cada escenario del requisito «Comprobante manual con las validaciones del motor».

## 6. Libros

- [x] 6.1 Hacer `LEFT JOIN` a terceros en el libro mayor y el libro diario, devolver `tercero_id`, `tercero_nombre`, `tercero_identificacion` y `tercero_texto`, y agregar el filtro `tercero_id`, incluido en el saldo inicial. Verificar con una prueba del escenario «Libro mayor de cartera de un cliente».

## 7. Frontend

- [x] 7.1 En `ERPContabilidad.tsx`, poner un selector de tercero con búsqueda (`GET /erp/terceros?buscar=`) en cada línea del comprobante, que sea obligatorio cuando la cuenta elegida exige tercero. Mostrar el nombre y la identificación en los libros y agregar el filtro de tercero en el libro mayor. Verificar con `npm run build` y en el navegador: crear un comprobante con la 130505 sin tercero muestra el error junto a la línea.
- [x] 7.2 Agregar la vista «Terceros pendientes» en la configuración contable, con la acción de asociar. Verificar en el navegador contra datos migrados.

## Workflow follow-up

- Archivar este change antes de empezar `erp-tipos-comprobante-y-cierre-anual` y `erp-reportes-financieros-y-fiscales` (por tercero).
- Anotar en la nota de despliegue que la API de comprobantes manuales rechaza los terceros en texto que no se pueden resolver.
