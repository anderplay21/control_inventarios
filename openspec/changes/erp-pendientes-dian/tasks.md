# Tasks

## 1. Envío real de certificados de retención

Espera: datos SMTP de desarrollo (`SMTP_HOST`, `SMTP_PUERTO`, `SMTP_USUARIO`, `SMTP_CLAVE`, `CORREO_REMITENTE`) o hacer la prueba en producción después de desplegar el PR #4; una dirección de prueba del usuario y su autorización para enviar.

- [ ] 1.1 Configurar el SMTP en el `.env` del backend (sin versionarlo) y verificar que `mensajeria.canales()["CORREO"]` queda activo.
- [ ] 1.2 Poner la dirección de prueba en un tercero con retención practicada y enviarle su certificado desde Reportes → Exógena → Certificados. Verificar que llega con el PDF adjunto y que `erp_certificado_envios` registra ENVIADO; reenviar y verificar el segundo registro (cierra la tarea 7.8 de P7).

## 2. Plantillas XML y XSD oficiales de exógena 2026

Espera: el anexo técnico (especificaciones técnicas) de los formatos 1001, 1003, 1005, 1006, 1007, 1008, 1009 y 2276 del año gravable 2026, con sus XSD, o la confirmación de la resolución y versión vigentes para descargarlos.

- [ ] 2.1 Confirmar versión y resolución por formato y guardar los XSD oficiales en el repositorio.
- [ ] 2.2 Sembrar por `(formato, 2026)` la versión, la plantilla (atributos del anexo) y el XSD cuando el formato del año no los tenga. Verificar con una prueba que el 1001 de 2026 sale con la versión y el XSD sembrados.
- [ ] 2.3 Generar el XML del 1001 de 2026 de la empresa de desarrollo y validarlo en el prevalidador de la DIAN. Verificar que el archivo no tiene errores de estructura.

## 3. CUDS del documento soporte

Espera: el ejemplo de cálculo del CUDS del anexo técnico del documento soporte (datos de entrada y CUDS esperado).

- [ ] 3.1 Agregar una prueba con los datos del ejemplo oficial y verificar que `codigo_unico_ds` produce el CUDS esperado, para el documento y para la nota de ajuste.
- [ ] 3.2 Si no coincide, corregir el cálculo y recalcular el CUDS de los documentos que siguen «Por transmitir». Verificar con la prueba del 3.1.
