# Design

## Context

Motivación en `proposal.md`; requisitos en `specs/erp/asientos-por-tercero/spec.md`.

Lo que ya existe (verificado en el código el 18 de noviembre de 2026):

- `ERPComprobanteLinea` tiene `tercero = String(300)` y no tiene FK. Sus índices (`ix_ecl_comprobante`, `ix_ecl_cuenta` e `ix_ecl_centro`) se crean en `main._migrar_esquema`.
- `erp_motor.Linea` ya lleva `tercero_id: int`. Todos los servicios lo pasan: `erp_ventas`, `erp_recibos`, `erp_demo` y `wms_contable`. `ERPEventoContable.tercero_id` ya es una FK. Lo único que se pierde es la última escritura en `asentar`.
- El comprobante manual (`erp.py:crear_comprobante`) crea las líneas con `**ldata.model_dump()`. No pasa por el motor: no valida el período, ni las cuentas agrupadoras, ni el tercero.
- El libro mayor (`erp_contable.py:850`) y el libro diario (`:925`) devuelven `linea.tercero` sin hacer join.
- Hay un esquema por cliente: el backfill corre por esquema, dentro de `_migrar_esquema`.

## Goals / Non-Goals

**Goals:**
- Que ninguna línea nueva quede sin un tercero que se pueda resolver cuando su cuenta lo exige.
- Que el backfill sea idempotente y no pierda el texto original.
- Que no cambien las firmas del motor que ya usan los servicios.

**Non-Goals:**
- Que el tercero sea obligatorio en todas las cuentas: las de gasto, ingreso o banco lo admiten pero no lo exigen.
- Reportes nuevos por tercero (P7).

## Decisions

### 1. Columna nueva y no reutilizar `tercero`
Se agrega `tercero_id INTEGER REFERENCES erp_terceros(id)`, que admite nulos. La columna `tercero` se conserva, pero solo como texto histórico.
Convertir `tercero` a entero en el mismo lugar perdería los textos libres que no se pueden resolver, y esos son justo los que el contador necesita revisar.
*Alternativa descartada:* renombrar `tercero` a `tercero_texto`. Rompería las lecturas existentes sin ganar nada. El nombre se aclara en el comentario del modelo y en la API (`tercero_texto` solo en la respuesta).

### 2. `exige_tercero` en la cuenta, no en la regla
Es una propiedad de la cuenta: la 130505 necesita tercero sin importar qué evento la mueva. La marca se hereda al crear subcuentas: una cuenta nueva copia la marca de su padre si no se indica otra cosa.
La semilla marca las cuentas 1305, 1330, 1355, 2205, 2335, 2365, 2367, 2368, 2408 y 2805, y todas sus subcuentas, **salvo la 220510 «Recibidos por facturar»**. Esa cuenta es transitoria: la salda la factura del proveedor, y la recepción de bodega sin orden de compra todavía no sabe quién es el proveedor. Ajuste hecho durante la implementación.

La marca se aplica una sola vez por empresa. El testigo es una entrada de auditoría `MARCA_EXIGE_TERCERO`, que además lista las cuentas marcadas, y no una columna en `erp_config_general`: esa tabla tiene columnas fijas, no claves.

Durante la implementación se encontraron otros llamadores del motor que asientan en estas cuentas:
- **POS** (venta y devolución) y la **nota crédito por devolución del WMS** usan `permitir_generico`.
- El **CxP antiguo** de `erp.py` (factura de proveedor y pago) busca el tercero por el NIT del proveedor y lo crea si no existe (`erp_terceros_lineas.tercero_proveedor`).
- El **contabilizado de movimientos bancarios** acepta un `tercero_id` opcional para la contrapartida.
- **`reversar`** copia el tercero del original y no valida la exigencia (`exigir_tercero=False`): el contrario refleja la línea tal como fue.

### 3. Tercero genérico
Hay documentos legítimos sin tercero: la factura de consumidor final y el POS. En vez de exceptuarlos de la regla, se les asigna el tercero `222222222222` "Consumidores finales", con tipo de identificación `SIN_IDENTIFICACION` y `es_cliente = true`, que crea la semilla.
`erp_motor.tercero_generico(db, empresa_id)` lo busca, y si no existe lo crea con el mismo `INSERT … ON CONFLICT DO NOTHING`. `asentar` lo usa solo cuando la línea cae en una cuenta con `exige_tercero`, viene sin tercero, y quien llama lo autoriza con `permitir_generico=True`. Ventas y recibos pasan ese valor; el comprobante manual no lo pasa.
Así un error de programación, como un servicio que olvida pasar el tercero, sigue fallando ruidosamente en vez de terminar en el genérico.

### 4. Validación en `asentar`
Después de resolver las cuentas se cargan, en una sola consulta, sus `exige_tercero` y `acepta_movimientos`. Si una línea cae en una cuenta que exige tercero y no lo tiene, se levanta `ErrorContable` indicando la cuenta y el papel.
La validación va antes de escribir nada, igual que la de las reglas.

### 5. Comprobante manual a través del motor
`crear_comprobante` deja de escribir el modelo directamente. Arma una lista de `Linea` con `cuenta_id` explícito y llama a una variante de `asentar` sin evento (`evento=None`, sin resolver reglas). Así hereda la validación del período, de las agrupadoras, del cuadre y del tercero.
El número sigue siendo el que manda el usuario, porque la numeración editable llega en P6. El estado sigue en `BORRADOR` hasta que se contabiliza, y la validación del período se repite al contabilizar.

### 6. Compatibilidad del campo `tercero` en la API
`ComprobanteLineaCreate` gana `tercero_id`. Si llega `tercero` (texto) sin `tercero_id`, se intenta resolver con el mismo normalizador del backfill (decisión 7). Si se resuelve se usa; si no, se responde 422 con `{"linea": n, "tercero": "no encontrado"}`.
Este campo de texto queda marcado como obsoleto en el esquema OpenAPI.

### 7. Backfill
La función `_resolver_terceros_lineas(esquema)` corre en `_migrar_esquema` después del `ADD COLUMN`, solo sobre las filas con `tercero_id IS NULL AND tercero IS NOT NULL AND tercero <> ''`. Va en tres `UPDATE … FROM` por empresa, del más seguro al menos seguro:
1. `tercero ~ '^\d+$'` y existe `erp_terceros.id = tercero::int` con la misma empresa que el comprobante. Así salen las líneas del motor.
2. La identificación normalizada coincide: se quitan puntos, guiones, espacios y el DV final si el texto tiene la forma `NIT-DV`, y se compara con `numero_identificacion`.
3. `upper(unaccent(trim(tercero)))` coincide con la razón social normalizada de **un solo** tercero. Si hay varios terceros con esa razón social, la línea no se resuelve.

Al ser idempotente, los arranques siguientes no tocan nada. Lo que queda sin resolver se consulta en `GET /erp/contabilidad/terceros-pendientes?empresa_id=`, agrupado por texto, con el número de líneas y la suma de débitos y créditos.
Para resolver a mano se usa `POST /erp/contabilidad/terceros-pendientes/resolver` con `{texto, tercero_id}`, que actualiza todas las líneas con ese texto exacto y deja registro en la auditoría.
Si la extensión `unaccent` no está instalada, el paso 3 usa solo `upper(trim())`.

### 8. Libros
El libro mayor y el libro diario hacen `LEFT JOIN erp_terceros` y devuelven:
- `tercero_id`;
- `tercero_nombre`: la razón social o, si no hay tercero, el texto histórico;
- `tercero_identificacion`;
- `tercero_texto`: solo si la línea no está resuelta.

Ambos aceptan `tercero_id` como filtro. El saldo inicial del libro mayor filtrado por tercero se calcula con el mismo filtro.

## Risks / Trade-offs

- **[Riesgo]** Una empresa con muchos textos libres queda con muchas líneas pendientes. **Mitigación:** el reporte de pendientes y la resolución masiva por texto.
- **[Riesgo]** Algún servicio no pasa el tercero en una cuenta que lo exige y la operación empieza a fallar. **Mitigación:** antes de activar la marca se corre el humo completo (`tests/humo_erp.py`) con la semilla marcada, y se revisan los `Linea(...)` de `wms_contable.py`, `reencauche_logistica.py` y los demás llamadores con `grep -rn "erp_motor.Linea\|Linea(" app/core`.
- **[Trade-off]** El paso 3 del backfill por razón social puede asociar un homónimo. Se acepta porque solo resuelve cuando hay un único candidato, y queda registrado en la auditoría como `MIGRACION_TERCERO`.

## Migration Plan

1. Despliegue: el arranque agrega las columnas, el índice y el backfill. El tercero genérico se crea en la próxima siembra o, de forma perezosa, en el primer `tercero_generico`.
2. Las marcas `exige_tercero` de la semilla se aplican solo a las cuentas que tienen la marca en `false` y nunca han sido editadas. Es una actualización con `WHERE exige_tercero IS NOT TRUE AND codigo LIKE '1305%' …`, que se ejecuta una sola vez y se controla con `erp_config_general`.
3. Reversión: quitar el código nuevo. Las columnas quedan sin uso y el texto histórico sigue intacto.
