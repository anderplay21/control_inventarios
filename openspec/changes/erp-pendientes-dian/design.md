# Design

## Context

- **Certificados**: `core/erp_certificados.enviar` usa `mensajeria.correo` y deja constancia en `erp_certificado_envios` (ENVIADO, SIN_CORREO, ERROR). En desarrollo el canal CORREO está apagado (`mensajeria.canales()["CORREO"]` es falso), así que un envío termina en ERROR «El correo de TittanWare no está configurado». Las pruebas de integración simulan el correo.
- **Exógena**: `erp_exogena_formatos` guarda por empresa, formato y año la versión, la plantilla XML (JSON: raíz, cabecera, elemento, atributos, nombre del archivo) y el XSD. La plantilla y el XSD se cargan hoy a mano desde Configuración → Exógena. No vienen sembrados porque las fuentes públicas no coinciden en la versión del 1001 para el año gravable 2026 (10 u 11) ni en la resolución que la modifica (000227 y 000233 de 2025, 000033 de 2026).
- **CUDS**: `facturacion_dian.codigo_unico_ds` arma el CUDS con la estructura del anexo técnico del documento soporte. No se ha contrastado con el ejemplo oficial, por eso los documentos quedan «Por transmitir».

## Goals / Non-Goals

**Goals:**
- Cerrar las tres verificaciones con los insumos oficiales y dejar constancia del resultado en este change.
- Que la plantilla y el XSD de exógena 2026 queden disponibles para todas las empresas sin cargarlos a mano.

**Non-Goals:**
- Transmitir documentos a la DIAN: sigue siendo una interfaz hacia un proveedor tecnológico.
- Cambiar los requisitos de las specs.

## Decisions

- **Plantillas de exógena en código, por año**: se siembran como la estructura de los formularios 300 y 350, en una tabla `(formato, año) → (versión, plantilla, XSD)` que se aplica cuando el formato del año no tiene plantilla. Sobre lo sembrado se puede editar desde la pantalla, igual que hoy. Alternativa descartada: dejarlas solo en la pantalla, porque cada empresa tendría que cargarlas.
- **XSD tal cual los publica la DIAN**, como archivos en el repositorio y referenciados por la semilla. No se reescriben a mano.
- **Correo real solo con autorización explícita** del usuario y a una dirección de prueba suya. Los terceros reales de la base de desarrollo no reciben correo.

## Risks / Trade-offs

- [La DIAN publica una versión nueva después de sembrar] → la semilla es por año y editable; se agrega el año siguiente sin tocar el anterior.
- [El CUDS no cuadra con el ejemplo] → los documentos ya emitidos siguen «Por transmitir»: se corrige el cálculo y se recalcula el CUDS de los pendientes antes de transmitir.
- [Credenciales SMTP en el repositorio por error] → van solo en el `.env`, que no se versiona.
