# Design

## Context

Motivación y alcance en `proposal.md`; requisitos en `specs/erp/`. Este documento fija el cómo.

Lo que ya existe y condiciona el enfoque (verificado en el código el 18 de noviembre de 2026):

- `ERPComprobante.tipo` es `Enum(TipoComprobante)` nativo de PostgreSQL (`tipocomprobante`) con siete valores, y la unicidad es `uq_comprobante (numero, empresa_id, tipo)`. `TipoComprobante.` aparece 47 veces en 11 archivos, incluidos `pos_servicio.py`, `wms_contable.py`, `wms_3pl.py` y `reencauche_logistica.py`.
- `erp_motor.PREFIJOS` asigna `RC` a `INGRESO`, `CE` a `EGRESO` y `CD` a `DIARIO`; cualquier otro tipo numera con `CD`. `siguiente_numero` produce `{prefijo}-{año}-{n:06d}` con `erp_consecutivos (empresa_id, prefijo, anio)`. El recibo de caja ya usa un prefijo explícito (`RCJ`).
- `NATURALEZA_POR_EVENTO` decide el tipo de comprobante de cada evento (`VENTA_FACTURA` → `DIARIO`, `RECAUDO_CLIENTE` → `INGRESO`, `PAGO_PROVEEDOR` → `EGRESO`…).
- `erp_motor.asentar` calcula el período con `fecha.month` (`periodo_de`) y guarda `periodo = "YYYY-MM"` (`String(7)`). No hay forma de asentar en el mes 13 ni en el 0, aunque `ERPPeriodo` los documenta.
- `erp_motor.reversar` asienta el contrario con la fecha de **hoy** y exige que ese período esté abierto.
- `cerrar_periodo` rechaza el cierre si hay comprobantes en borrador o eventos contables pendientes del mes; `reabrir_periodo` exige motivo y rechaza los `BLOQUEADO`. Permiso `fin_periodos`.
- `_saldos` (`erp_contable.py`) filtra solo por fecha y centro de costo. El estado de resultados de un año y el balance de prueba no distinguen un asiento de cierre.
- `POST /erp/contabilidad/comprobantes` (`erp.py`) recibe el número escrito por el usuario, no valida período, ni cuentas agrupadoras, ni permisos finos (solo `get_current_user`), y guarda `tercero` como texto.
- La semilla tiene 3605/360505 y 37/370505, pero no 3610 (pérdida del ejercicio) ni 3710 (pérdidas acumuladas).
- El esquema se crea al arranque en `main.py` (`_migrar_esquema`, por esquema de empresa); Alembic no se usa para esto. Ya hay precedente de `ALTER TYPE … ADD VALUE IF NOT EXISTS`.

## Goals / Non-Goals

**Goals:**
- Que agregar un tipo de comprobante sea una fila en una tabla, no un `ALTER TYPE` ni un despliegue.
- Que ningún número ya emitido cambie y que los módulos que usan `TipoComprobante` (POS, WMS, reencauche) sigan funcionando sin tocarlos en este cambio.
- Que el cierre anual sea reversible mientras no se bloquee el año, y que sus efectos en los reportes sean explícitos.

**Non-Goals:**
- Borrar el enum `tipocomprobante` o la columna `tipo` (queda para un cambio de limpieza posterior).
- Cierre fiscal (renta, diferidos) y ajustes por diferencia en cambio.

## Decisions

### 1. Catálogo por empresa, con tipo base para compatibilidad
Tabla `erp_tipos_comprobante`: `id`, `empresa_id`, `codigo` (único por empresa, máx. 8), `nombre`, `tipo_base` (texto con uno de los siete valores del enum), `es_sistema` (bool), `activo`, `descripcion`.
- `tipo_base` es lo que se escribe en la columna vieja `ERPComprobante.tipo` mientras exista. Un tipo creado por el usuario toma `DIARIO` por omisión.
- Los tipos `es_sistema` no se borran ni cambian de código; sí de nombre. Un tipo con comprobantes no se borra: se desactiva.
*Alternativa descartada:* convertir `tipo` a texto. Obliga a tocar 47 usos en módulos ajenos dentro del mismo cambio.

### 2. Siembra y mapeo
| Código | Nombre | tipo_base | Prefijo | Origen |
|---|---|---|---|---|
| CD | Comprobante de diario | DIARIO | CD | sistema (motor) |
| RC | Comprobante de ingreso | INGRESO | RC | sistema (motor) |
| CE | Comprobante de egreso | EGRESO | CE | sistema (motor) |
| AC | Ajuste contable | AJUSTE | AC | Alegra |
| SI | Saldos iniciales | APERTURA | SI | Alegra |
| CA | Cierre de periodos contables | CIERRE | CA | Alegra |
| TR | Traslado | TRASLADO | TR | compatibilidad |
| CSC, CSV, DTB, A, AE, AR, CPC, CPP, D, IMP, ING, NO, PV, RET | (nombres del mapeo §2.2) | DIARIO | = código | Alegra |

Los comprobantes existentes se rellenan así: si el número empieza por `CD-`, `RC-` o `CE-`, el tipo de ese código; si no, por `tipo`: `AJUSTE`→AC, `APERTURA`→SI, `CIERRE`→CA, `TRASLADO`→TR, `DIARIO`→CD. El relleno corre en `main.py`, es idempotente (`WHERE tipo_comprobante_id IS NULL`) y por empresa.

### 3. Numeraciones contables
Tabla `erp_numeraciones_contables`: `id`, `empresa_id`, `tipo_comprobante_id`, `nombre`, `prefijo` (único por empresa, máx. 8), `preferida` (una por tipo, índice único parcial `WHERE preferida`), `activa`.
- El contador sigue en `erp_consecutivos (empresa_id, prefijo, anio)`; la numeración no guarda «siguiente número» propio. El «siguiente número» que muestra la pantalla es `ultimo + 1` del año en curso.
- Editar el siguiente número solo puede **subirlo** (`UPDATE erp_consecutivos SET ultimo = :n - 1 WHERE ultimo < :n - 1`). Bajarlo reutilizaría números ya emitidos.
- El prefijo no se cambia si la numeración ya emitió números en algún año.
- El formato del número no cambia: `{prefijo}-{año}-{n:06d}`.

### 4. Unicidad del número
Se agrega el índice único `uq_comprobante_numero (empresa_id, numero)`. Antes de crearlo, `main.py` cuenta duplicados; si los hay, no crea el índice y deja un aviso en el log con los números repetidos (no se renumera nada automáticamente). `uq_comprobante` se conserva.

### 5. El motor por código
- `NATURALEZA_POR_EVENTO` pasa a guardar el **código** (`"CD"`, `"RC"`, `"CE"`) en vez del miembro del enum. `asentar(…, tipo=…)` acepta un código de catálogo o, por compatibilidad, un `TipoComprobante` (se traduce con `tipo_base` → código sistema).
- `asentar` resuelve el tipo y su numeración preferida (memoria por sesión, como `cuenta_para`) y escribe `tipo_comprobante_id`, `numeracion_id` y `tipo = tipo_base`.
- Si la empresa no tiene el tipo sembrado (esquema viejo sin arranque), `asentar` lo siembra en la misma transacción (`ON CONFLICT DO NOTHING`) antes de fallar.

### 6. Período explícito en `asentar`
Nuevo parámetro `periodo_mes: Optional[int]`. Por omisión es `fecha.month`. Solo el servicio de cierre pasa `13` (y `erp-catalogo-cuentas` pasará `0`). `exigir_periodo_abierto` recibe `(anio, mes)` y `periodo` se guarda como `"YYYY-13"`.

### 7. Comprobante manual v2
Nuevo servicio `erp_motor.comprobante_manual(…)` y ruta `POST /erp/contabilidad/comprobantes/v2` (la vieja delega en él y pasa a ignorar `numero`):
- Entrada: `empresa_id`, `tipo_comprobante_id`, `numeracion_id` opcional (preferida), `fecha`, `observaciones`, `codigo` opcional (dato informativo), líneas `{cuenta_id, tercero_id, centro_costo_id, documento, descripcion, debito, credito}`.
- Reglas: al menos dos líneas; cada línea débito **o** crédito > 0, no ambos; cuentas con `acepta_movimientos`; período abierto; diferencia = 0 (tolerancia del motor); tercero obligatorio si la cuenta tiene `maneja_tercero`. Permiso `fin_comprobantes`.
- No admite los tipos CA ni SI: esos los generan sus asistentes.

### 8. Cierre anual
`core/erp_cierre.py`, `cerrar_anio(db, empresa_id, anio, usuario)`, en una transacción con `SELECT … FOR UPDATE` sobre las filas de `erp_periodos` del año:
1. Rechaza si el año ya tiene un CA vigente o si algún mes está `BLOQUEADO`.
2. Para cada mes 1–12 abierto, aplica las mismas validaciones de `cerrar_periodo` (sin borradores, sin eventos pendientes). Si alguna falla, no cierra nada y devuelve la lista de meses y motivos.
3. Calcula saldos por `(cuenta, centro_costo_id)` de las cuentas cuyo código empieza por 4, 5, 6 o 7, con fecha en el año y `periodo <> 'YYYY-13'`, estados en libros.
4. Asienta, con `periodo_mes=13`, fecha 31-dic, tipo CA, evento `CIERRE_ANUAL`: una línea contraria por cada saldo distinto de cero (con su centro de costo) y la diferencia contra el papel `utilidad_ejercicio` (crédito, 360505) o `perdida_ejercicio` (débito, 361005). Las cuentas de esos papeles se configuran como reglas contables, igual que cualquier otro evento.
5. Deja los meses 1–13 en `CERRADO` (`cerrado_por`, `cerrado_en`) y audita.
Por centro de costo y no solo por cuenta: así el balance de prueba filtrado por centro también queda en cero después del cierre.

### 9. Reapertura del año y bloqueo
- `reabrir_anio(…, motivo)`: exige motivo, rechaza si el año está `BLOQUEADO`, abre temporalmente el 13, reversa el CA **con fecha 31-dic y período 13** (variante de `reversar` con `fecha` y `periodo_mes` explícitos) y deja el 13 `ABIERTO`. Los meses 1–12 quedan como estaban (cerrados); se reabren uno por uno con la ruta existente.
- `reabrir_periodo` de un mes 1–12 se rechaza mientras el año tenga un CA vigente: primero se reabre el año. Esto evita movimientos después del cierre que el CA no canceló.
- `bloquear_anio(…)`: pasa los 13 períodos a `BLOQUEADO`. Exige el CA vigente. Es irreversible por la aplicación.

### 10. Reportes y el asiento de cierre
`_saldos` gana `incluir_cierre: bool` que, si es falso, excluye `ERPComprobante.periodo LIKE '%-13'`.
- Estado de resultados: `incluir_cierre=False` siempre (si no, el resultado anual sería cero).
- Balance de prueba: parámetro `cierre_anual` (falso por omisión), como la opción de Alegra.
- Estado de situación financiera: sin cambio (el total del patrimonio es el mismo con o sin CA; con CA el resultado aparece en 3605/3610 en vez de calculado).
- Libro diario y mayor: muestran el CA, marcado con su tipo.

### 11. Traslado a resultados acumulados
`trasladar_resultado(…, anio, fecha)`: requiere el CA del año. Asienta tipo CA, evento `TRASLADO_RESULTADO`, en la fecha indicada (por omisión 1-ene del año siguiente, en su mes normal): 360505 D contra 370505 C (o 371005 D contra 361005 C). Se rechaza si ya existe un traslado vigente de ese año.

### 12. Cierre de cuentas por tercero
El libro del ERP es continuo: los saldos de balance no se «reabren» cada año porque `_saldos` acumula desde el principio. Por eso el cierre por tercero aquí es una **verificación con reclasificación opcional**, no un traslado:
- `ERPPlanCuenta.maneja_tercero` (bool, sembrado en verdadero para 1305, 1330, 1355, 2205, 2335, 2365, 2367, 2368, 2805).
- Reporte por año: para cada cuenta con `maneja_tercero`, saldo total, suma por tercero, saldo sin tercero y terceros con saldo contrario a la naturaleza de la cuenta.
- Acción «Reclasificar saldo sin tercero»: comprobante AC que mueve el saldo sin tercero de una cuenta al tercero elegido. Requiere período abierto.
Depende de `erp-tercero-en-asientos` (`tercero_id` en la línea).

### 13. Permisos
- Tipos y numeraciones: `fin_parametrizar`.
- Comprobante manual: `fin_comprobantes` para crear, `fin_contabilizar` para contabilizar un borrador.
- Cierre, reapertura, traslado, bloqueo y reclasificación: `fin_periodos`. Bloquear el año además exige rol administrador.

## Risks / Trade-offs

- [Dos fuentes del tipo durante la transición] → `tipo` siempre se deriva de `tipo_base` dentro de `asentar` y del servicio manual; ninguna ruta nueva lo recibe del cliente.
- [Duplicados de número impiden el índice único] → se detecta y reporta al arranque, sin renumerar.
- [Movimientos posteriores al CA] → bloqueo de reapertura de meses mientras el CA esté vigente (§9).
- [Clase 7 en empresas que la trasladan a inventario] → la clase 7 se cancela en el CA como en Alegra; si la empresa la traslada a 14xx mensualmente su saldo ya es cero y no genera líneas.

## Migration Plan

1. Arranque: crear tablas, columnas y `maneja_tercero`; sembrar tipos y numeraciones por empresa; rellenar `tipo_comprobante_id`/`numeracion_id`; crear el índice único si no hay duplicados.
2. Desplegar el motor por código. Los módulos externos siguen pasando `TipoComprobante` y funcionan por la traducción.
3. Rollback: las columnas nuevas son nulas y la vieja se sigue llenando, así que volver a la versión anterior no pierde datos.

## Notas de implementación

- **`exige_tercero` en vez de `maneja_tercero`.** La marca que pide §12 ya existe desde `erp-tercero-en-asientos` (`ERPPlanCuenta.exige_tercero`, sembrada por prefijo). No se agregó una columna nueva: la verificación por tercero y el comprobante manual usan esa.
- **El enum viejo conserva el prefijo.** `asentar` con un `TipoComprobante` numera INGRESO con RC, EGRESO con CE y todo lo demás con CD, como antes. La columna `tipo` guarda el enum que se pasó (no el `tipo_base` del catálogo), porque los saldos iniciales se filtran por `APERTURA` y numeran con CD.
- **Rutas en archivo aparte.** Las de tipos, numeraciones, comprobante v2 y cierre están en `api/v1/endpoints/erp_contable_cierre.py`, montado bajo el mismo prefijo `/erp/contabilidad`.
- **El CA no exige tercero.** Las líneas del cierre anual van por cuenta y centro de costo, sin tercero (`exigir_tercero=False`). Las cuentas de resultado no exigen tercero, y la 3605 tampoco.
- **Reabrir el año con traslado vigente se rechaza.** Antes hay que anular el traslado; si no, la utilidad quedaría trasladada dos veces al volver a cerrar.
- **El mes 13 no se reabre desde Períodos.** `reabrir_periodo` rechaza el 13 y, con un CA vigente, también diciembre: el único camino es «Reabrir año».
- **`exigir_periodo_abierto(fecha, mes=None)`.** El mes explícito es opcional y solo se usa para el 13; los llamadores existentes no cambian.
- **La memoria de tipos se descarta tras un rollback.** `erp_tipos_comprobante.resolver` guarda en `db.info` el par (tipo, numeración); si un rollback los expiró, se vuelven a buscar.
- **Balance con «Cierre anual».** El balance de prueba vive en `PanelLibros` (`pages/erp/nucleo.tsx`), no en `ERPReportes.tsx`; la opción se agregó ahí. Las pantallas nuevas no usan claves de idioma: las del ERP contable escriben el texto directamente, igual que el resto de `ERPContabilidad`.
