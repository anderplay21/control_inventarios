# Proposal

## Why

Las prioridades 1 a 7 del ERP quedaron implementadas, revisadas y archivadas, pero tres verificaciones no se pudieron cerrar porque dependen de insumos que no están en el repositorio: credenciales de correo, el anexo técnico de exógena del año gravable 2026 y el ejemplo oficial del CUDS. Hoy solo constan como notas dentro de changes archivados, donde se pierden. Este change las deja como tareas activas, cada una con lo que espera.

## What Changes

- Probar el envío real de certificados de retención por correo, con un servidor SMTP configurado y una dirección de prueba.
- Sembrar, por formato y año, la plantilla XML y el XSD oficiales de la información exógena 2026 (1001 a 2276), y validar un XML generado contra el prevalidador de la DIAN.
- Validar el CUDS del documento soporte y de su nota de ajuste contra el ejemplo del anexo técnico.

No cambia el comportamiento especificado: las specs `certificados-retencion`, `informacion-exogena` y `documento-soporte` ya describen lo que debe pasar. Si alguna verificación muestra una diferencia, se corrige el código para que cumpla la spec.

## Capabilities

### New Capabilities

Ninguna.

### Modified Capabilities

Ninguna: el change no agrega ni cambia requisitos (`skip_specs`). Toca la operación de `certificados-retencion`, `informacion-exogena` y `documento-soporte`.

## Impact

- Configuración: variables SMTP en el `.env` del backend (`SMTP_HOST`, `SMTP_PUERTO`, `SMTP_USUARIO`, `SMTP_CLAVE`, `CORREO_REMITENTE`, `CORREO_NOMBRE`). Nunca en el repositorio.
- Código: posible semilla de plantillas de exógena por año en `core/erp_exogena.py` y, si el ejemplo del anexo no cuadra, ajuste del CUDS en `core/facturacion_dian.py`.
- Sin migraciones nuevas: las tablas de formatos, envíos y certificados ya existen.
