# Tasks

## 1. Fase A — Base común y exportación

- [x] 1.1 Crear `core/erp_reportes.py` con `TablaReporte` (design §1) y `saldos(…, por_tercero, incluir_cierre)` (design §3); hacer que `erp_contable._saldos` delegue en él. Verificar con las pruebas existentes de balance, ER y ESF sin cambios de cifras.
- [x] 1.2 Crear `core/erp_exportar.py` con `a_xlsx` y `a_pdf` (design §2), incluido el rechazo de PDF por encima de 20.000 filas. Verificar con una prueba que el Excel tiene celdas numéricas y que el PDF abre y contiene el NIT de la empresa.
- [x] 1.3 Agregar `formato=json|xlsx|pdf` a balance de comprobación, libro mayor y libro diario. Verificar con pruebas HTTP que cada formato responde con su `Content-Type` y que el JSON conserva sus campos actuales.

## 2. Fase A — Estados comparativos

- [x] 2.1 Agrupación por niveles por prefijo con respaldo por `cuenta_padre_id` (design §4). Verificar con una prueba que la vista resumida a 4 dígitos y la detallada dan los mismos subtotales.
- [x] 2.2 Reestructurar el estado de resultados en las secciones de design §5 y agregar `comparar`, `nivel`, % vertical y variaciones. Verificar con los escenarios «Gasto financiero fuera de la operación», «Mismo período del año anterior» y «Cuenta nueva».
- [x] 2.3 Agregar al ESF el % vertical sobre activo total, variaciones y `nivel`, reutilizando `comparar_con`. Verificar con una prueba de dos cortes y el % de una cuenta de activo.
- [x] 2.4 Exportación de ER y ESF. Verificar con el escenario «Excel del ER».

## 3. Fase B — Flujo de efectivo indirecto

- [x] 3.1 Modelo `ERPFlujoConcepto`, tabla en `main.py`, semilla estándar (design §6) y CRUD `/erp/contabilidad/flujo-conceptos` con el rechazo de prefijos repetidos; permiso `fin_parametrizar`. Verificar con pruebas de prefijo repetido y siembra idempotente.
- [x] 3.2 Servicio y ruta `GET /erp/contabilidad/flujo-efectivo` con utilidad neta, variaciones por concepto (prefijo más largo), secciones, verificación contra la clase 11, cuentas sin mapear y comparativo. Verificar con los escenarios «Flujo del año», «Cuenta sin mapear» y «Flujo cuadrado».

## 4. Fase A/B — Pantalla

- [x] 4.1 Reorganizar `ERPReportes.tsx` en Contables, Financieros, Fiscales y Exógena, consumiendo `/erp/contabilidad/*`; controles de comparativo, nivel, centro de costo y botones Excel/PDF. Marcar deprecadas las rutas de reportes de `erp.py`. Verificar en el navegador el ER comparativo y que `npm run build` compila.
- [x] 4.2 Pantalla del flujo de efectivo con la diferencia sin explicar y la lista de cuentas sin concepto, y la configuración de conceptos en `ERPConfig.tsx`. Verificar en el navegador contra la API.

## 5. Fase C — Reportes por tercero (requiere `erp-tercero-en-asientos`)

- [x] 5.1 Auxiliar por tercero paginado con arrastre (design §7) en `GET /erp/contabilidad/auxiliar-tercero`. Verificar con los escenarios «Cartera de un cliente» y «Sin tercero».
- [x] 5.2 Balance de prueba por tercero y movimientos por cuenta agrupados por tercero, con la fila «Sin tercero». Verificar con el escenario «Movimientos sin tercero» y que los subtotales igualan el balance general.
- [x] 5.3 Pantallas y exportación de los tres reportes. Verificar en el navegador que no se generan sin el filtro obligatorio.

## 6. Fase D — Fiscales (requiere `erp-impuestos-y-retenciones`)

- [x] 6.1 Confirmar que P3 (`erp-impuestos-y-retenciones`, tarea 1.1) dejó `base`, `impuesto_id` y `retencion_id` en `ERPComprobanteLinea` y que el motor los escribe. Verificar con una prueba que el asiento de una factura con IVA guarda base e impuesto en la línea de 2408.
- [x] 6.2 Reporte de impuestos y retenciones con pestañas, devoluciones y diferencia contra la contabilidad (design §8) en `GET /erp/fiscal/impuestos-retenciones`. Verificar con los escenarios «IVA generado con devolución» y «Diferencia contra la contabilidad».
- [x] 6.3 Modelo `ERPFormularioRenglon`, tabla, CRUD de renglones por año y semilla del 300 y el 350 del año vigente validada contra la resolución DIAN (design §9). Verificar con el escenario «Renglón sin configurar».
- [x] 6.4 Cálculo del 300 (periodicidad, redondeo a miles, detalle sin redondear) y del 350, más instantáneas `erp_formulario_borradores`. Verificar con los escenarios «Saldo a pagar», «Periodicidad cuatrimestral», «Honorarios y compras» y «Comparar con lo presentado».
- [x] 6.5 Pantallas de reportes fiscales y de configuración de renglones. Verificar en el navegador un 350 mensual y su descarga en PDF.

## 7. Fase E — Exógena y certificados (requiere P1 y P3)

- [x] 7.1 Modelos y tablas de exógena (conceptos, formatos con tope y plantilla, envíos), CRUD por formato y año y «Copiar al año siguiente» (design §10). Verificar con los escenarios «Honorarios en el 1001» y «Copiar al año siguiente».
- [x] 7.2 Generación por tercero y concepto con cuantías menores. Verificar con los escenarios «Retención en el 1001» y «Pago pequeño».
- [x] 7.3 Validaciones de fila (códigos DIAN de documento, DV, nombres, ubicación) y error de movimiento sin tercero. Verificar con los escenarios «Persona natural sin apellido» y «Movimiento sin tercero».
- [x] 7.4 Exportación Excel y XML por plantilla versionada, con consecutivo de envío. Verificar el escenario «Segundo envío» y que el XML valida contra el XSD del formato cargado para el año.
- [x] 7.5 Fuente del 2276 desde nómina si existe, o desde 5105 de terceros empleados con advertencia. Verificar con una prueba sin módulo de nómina que el formato se genera con la advertencia.
- [x] 7.6 Certificado de retención en PDF por tercero, período y tipo (design §11). Verificar con los escenarios «Certificado anual de retención en la fuente» y «Retención de ICA por municipio».
- [x] 7.7 Generación masiva en ZIP, envío por correo con el servicio existente y registro `erp_certificado_envios`. Verificar con los escenarios «Tercero sin correo» y «Reenvío» usando un correo de prueba.
- [ ] 7.8 Pantallas de exógena (configuración, generación con errores, descarga) y de certificados (selección y envío). Verificar en el navegador un 1001 completo y un envío masivo de prueba.

## 8. Integración

- [x] 8.1 Extender `backend/tests/humo_erp.py` con ER comparativo, flujo indirecto cuadrado y su descarga en Excel; y, cuando estén P1 y P3, auxiliar por tercero, 350 y 1001. Verificar que el humo termina en verde.

## Workflow follow-up

- Fases C y E: archivar `erp-tercero-en-asientos` antes. Fases D y E: archivar `erp-impuestos-y-retenciones` antes.
- `incluir_cierre` ya existe (P6): el ER, el flujo de efectivo y los comparativos deben llamarlo con `False`; el balance de prueba, según `cierre_anual`.
- Retirar las rutas `/erp/reportes/estado-resultados`, `/balance-general` y `/flujo-caja` de `erp.py` cuando nada las consuma.
