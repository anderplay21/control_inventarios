# Tasks

## 1. Esquema y siembra

- [ ] 1.1 Agregar los modelos `ERPTipoComprobanteCat` y `ERPNumeracionContable` (design §1 y §3), las columnas `tipo_comprobante_id` y `numeracion_id` en `ERPComprobante` y `maneja_tercero` en `ERPPlanCuenta`; exportarlos en `infrastructure/models/__init__.py`. Verificar que `python -c "import app.infrastructure.models"` importa sin error.
- [ ] 1.2 Agregar en `main.py` los `CREATE TABLE IF NOT EXISTS`, `ADD COLUMN IF NOT EXISTS`, el índice único parcial de la numeración preferida y la creación condicional de `uq_comprobante_numero` con aviso de duplicados (design §4). Verificar arrancando dos veces seguidas contra la base de desarrollo sin errores y con `\d erp_tipos_comprobante`.
- [ ] 1.3 En `erp_semilla.py`: sembrar los 21 tipos y sus numeraciones preferidas (design §2), las cuentas 3610/361005 y 3710/371005, `maneja_tercero` en las cuentas listadas en design §12 y las reglas de `CIERRE_ANUAL` (`utilidad_ejercicio`, `perdida_ejercicio`) y `TRASLADO_RESULTADO`. Verificar que sembrar dos veces no duplica filas y que un nombre de tipo editado por la empresa no se pisa.
- [ ] 1.4 Rellenar al arranque `tipo_comprobante_id` y `numeracion_id` de los comprobantes existentes según prefijo y tipo (design §2), de forma idempotente. Verificar con una base que tenga comprobantes `CD-`, `RC-`, `CE-` y uno `AJUSTE` manual que todos quedan con tipo y ningún número cambia.

## 2. Motor por catálogo

- [ ] 2.1 Cambiar `NATURALEZA_POR_EVENTO` a códigos y hacer que `asentar` resuelva tipo y numeración preferida con memoria por sesión, escriba `tipo_comprobante_id`, `numeracion_id` y `tipo = tipo_base`, y acepte también un `TipoComprobante` por compatibilidad (design §5). Verificar con las pruebas existentes de factura, recibo y POS sin cambios en los números esperados.
- [ ] 2.2 Agregar `periodo_mes` a `asentar` y `exigir_periodo_abierto(anio, mes)`, y una variante de `reversar` con fecha y período explícitos (design §6 y §9). Verificar con una prueba que un asiento con `periodo_mes=13` guarda `periodo = "2026-13"` y falla si el 13 está cerrado.
- [ ] 2.3 Agregar `incluir_cierre` a `_saldos` y aplicarlo: estado de resultados siempre sin cierre, balance de prueba con el parámetro `cierre_anual` (design §10). Verificar con una prueba que el resultado anual no cambia antes y después de un CA.

## 3. Catálogo y comprobante manual (API)

- [ ] 3.1 Rutas `GET/POST/PUT /erp/contabilidad/tipos-comprobante` y `GET/POST/PUT /erp/contabilidad/numeraciones` con las reglas de sistema, borrado, desactivación, preferida y siguiente número solo hacia arriba; permiso `fin_parametrizar`. Verificar con pruebas HTTP de cada escenario de `erp/tipos-comprobante`.
- [ ] 3.2 Hacer que `GET /erp/config/numeraciones` lea el catálogo (nombre del tipo, prefijo, siguiente número). Verificar que la respuesta incluye AC con su nombre y no solo el prefijo.
- [ ] 3.3 Implementar `comprobante_manual` y `POST /erp/contabilidad/comprobantes/v2` (design §7), y hacer que la ruta vieja delegue ignorando `numero`. Verificar con pruebas: cuadrado, descuadrado, cuenta agrupadora, débito y crédito en la misma línea, período cerrado, tercero faltante en 130505 y tipo CA rechazado.

## 4. Cierre anual

- [ ] 4.1 Crear `core/erp_cierre.py` con `cerrar_anio` (design §8): bloqueo de períodos, validaciones por mes sin efectos parciales, cálculo por cuenta y centro de costo, asiento CA en el 13 y cierre de los 13 períodos. Verificar con la prueba del escenario «Año con utilidad» (asiento exacto) y con la de pérdida.
- [ ] 4.2 Implementar `reabrir_anio`, `bloquear_anio` y el rechazo de reabrir un mes con CA vigente en `reabrir_periodo` (design §9). Verificar con pruebas de reapertura con y sin motivo, año bloqueado y reapertura de diciembre rechazada.
- [ ] 4.3 Implementar `trasladar_resultado` (design §11). Verificar con una prueba de traslado de utilidad y del rechazo del segundo traslado.
- [ ] 4.4 Rutas `GET /erp/contabilidad/cierre/{anio}`, `POST …/cerrar`, `…/reabrir`, `…/bloquear`, `…/trasladar` con permiso `fin_periodos` (bloquear además administrador). Verificar con pruebas HTTP de la tabla de 13 filas y un 403 sin `fin_periodos`.

## 5. Cierre por tercero

- [ ] 5.1 Implementar la verificación por tercero y `POST /erp/contabilidad/cierre/{anio}/reclasificar-tercero` (design §12). Verificar con pruebas de saldo sin tercero, reclasificación que deja la diferencia en cero y saldo contrario a la naturaleza. Requiere `erp-tercero-en-asientos` implementado.

## 6. Frontend

- [ ] 6.1 En `ERPConfig.tsx`: pantallas Tipos de comprobante y Numeraciones contables, con alta, edición, desactivación y preferida. Verificar en el navegador contra la API y que `npm run build` compila.
- [ ] 6.2 En `ERPContabilidad.tsx`: rehacer el formulario de comprobante con tipo y numeración del catálogo (sin el tipo fijo `'DIARIO' | 'INGRESO' | …`), tercero por búsqueda, documento, descripción, centro de costo, totales con diferencia y «Guardar y crear otro». Verificar en el navegador un AC cuadrado y el mensaje de diferencia.
- [ ] 6.3 Pantalla Cierre contable: tabla de 13 filas, asistente «Cerrar año» con la lista de motivos cuando falla, reabrir con motivo, bloquear con confirmación, trasladar resultado y la verificación por tercero con «Reclasificar». Verificar en el navegador un cierre y su reapertura.
- [ ] 6.4 Agregar la opción «Cierre anual» al balance de prueba en `ERPReportes.tsx` y los textos en los archivos de idioma. Verificar que con la opción apagada las clases 4 a 7 muestran el movimiento del año.

## 7. Integración

- [ ] 7.1 Extender `backend/tests/humo_erp.py`: factura → gasto manual → cerrar año → intentar factura en el año cerrado (rechazo) → reabrir año → cerrar de nuevo → trasladar. Comprobar que el ESF cuadra en cada paso. Verificar que el humo termina en verde.
- [ ] 7.2 Verificar con `grep -rn "TipoComprobante\." app/core/pos_servicio.py app/core/wms_contable.py app/core/reencauche_logistica.py` que esos módulos no se tocaron y que sus pruebas siguen pasando.

## Workflow follow-up

- Archivar `erp-tercero-en-asientos` antes que este cambio (tarea 5.1 y el tercero en el comprobante manual dependen de él).
- Abrir un cambio de limpieza que elimine `ERPComprobante.tipo` y el enum `tipocomprobante` cuando POS, WMS y reencauche pasen a códigos.
