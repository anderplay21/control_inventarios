# Geocercas en Corredor y Monitoreo de Cumplimiento de Viajes — TMS

> **Estado:** Fase 0 — Verificación de diagnóstico y plan técnico (sin cambios de código).
> **Fecha:** 2026-12-04
> **Referencia funcional:** [PROMPT_GEOCERCAS_TMS.md](PROMPT_GEOCERCAS_TMS.md)

---

## 1. Verificación del diagnóstico en el repositorio

Se inspeccionaron directamente la infraestructura, el backend, el modelo de datos, la capa de permisos y el frontend del módulo TMS. Todos los puntos del diagnóstico inicial se confirman, con **seis hallazgos críticos adicionales** propios de la arquitectura actual de TittanWare que condicionan el diseño:

| Elemento verificado | Evidencia en el repositorio | Estado y hallazgo relevante |
|---|---|---|
| **Base de datos y PostGIS** | `docker-compose.prod.yml` (`postgres:16-alpine`), `backend/requirements.txt` | **Confirmado.** No existe PostGIS ni GeoAlchemy/Shapely. `httpx==0.28.1` sí está instalado (sirve directo para Valhalla). |
| **Multitenancy (`search_path`)** | `backend/app/core/database.py` (`_fijar_esquema`) y `backend/app/main.py` (`_conexion`, `_migrar_esquema`) | **Hallazgo crítico #1:** Ambos ejecutan `SET search_path TO "{esquema}"` **excluyendo `public` intencionalmente** para aislar clientes. Por ello, PostGIS **no** puede instalarse en `public` sin romper el aislamiento: debe instalarse en un esquema dedicado `ext_postgis` (`CREATE EXTENSION postgis SCHEMA ext_postgis`) y el `search_path` debe quedar en `SET search_path TO "{esquema}", ext_postgis`. |
| **Migraciones por esquema** | `backend/app/main.py` (`_migrar_esquema`), `backend/alembic/versions/` | **Hallazgo crítico #2:** Las migraciones activas de producción para esquemas multiempresa se ejecutan de forma idempotente al arrancar en `_migrar_esquema(esquema)` (iterando sobre `public` y los esquemas activos en `public.plataforma_cliente`), con bloques DDL previos/posteriores a `create_all` para columnas nuevas, particiones, enums e índices. Las tablas y columnas de geocercas deben seguir este patrón (además de mantener los modelos SQLAlchemy alineados). |
| **Motor de rutas actual** | `backend/app/api/v1/endpoints/tms.py` (`GET /tms/rutas-estimar`, L2105–2175) | **Confirmado.** No calcula geometría ni trazado: promedia rutas del catálogo y viajes históricos entre origen y destino por texto (`ilike`). |
| **Catálogo de rutas y viajes** | `backend/app/infrastructure/models/tms.py` (`TMSRuta`, `TMSPuntoRuta`, `TMSViaje`, `TMSEvento`, `TMSAlerta`, `TMSParametro`, `TMSVehiculo`, `TMSTipoVehiculoCapacidad`) | **Confirmado + Hallazgo #3:** `TMSRuta` solo guarda `origen` y `destino` como `String(200)`, sin coordenadas ni geometría. `TMSViaje` tiene `origen_lat/lng` y `destino_lat/lng`, pero **no** tiene `ruta_id` ni `ruta_trazado_id`. `TMSEvento` solo tiene `lat`, `lng`, `velocidad_kmh` (sin `accuracy`, `heading`, `device_id`). **Aprovechable:** `TMSParametro` (`clave`, `valor`) ya existe para umbrales por empresa, y `TMSVehiculo` / `TMSTipoVehiculoCapacidad` ya guardan `num_ejes`, `peso_bruto_kg`, `caja_alto_m`, `caja_largo_m` y `caja_ancho_m` (útiles como defaults del perfil camión en Valhalla). |
| **Alertas TMS existentes** | `backend/app/infrastructure/models/tms.py` (`TipoAlertaTMSEnum`) y `frontend/src/components/tms/ViajeDetalle.tsx` (`TIPOS_ALERTA`) | **Hallazgo #4:** `TipoAlertaTMSEnum` ya contiene `DESVIO_RUTA` y `SIN_GPS`. Para no romper alertas históricas ni la UI existente, se conservarán esos valores y se añadirán con `ALTER TYPE ... ADD VALUE IF NOT EXISTS` los cinco nuevos estados de cumplimiento: `SOSPECHA_DESVIO`, `DESVIO_CONFIRMADO`, `REINCORPORACION`, `RETROCESO` y `GPS_SIN_COMUNICACION`. |
| **Autenticación de dispositivos** | `backend/app/core/auth_global.py` (`RUTAS_DISPOSITIVO`) | **Confirmado.** Ya existe el patrón exacto con `RUTAS_DISPOSITIVO = ("/api/v1/wms/cubicador/",)` y `payload.get("type") == "cubicador"`. Para ingesta GPS (Fase 4) se extenderá con `"/api/v1/tms/posiciones"` y `type == "tms_dispositivo"` (con `vehiculo_id` / `dispositivo_id` y `esquema`). |
| **Cola en segundo plano** | `backend/app/core/reuniones/cola.py` | **Confirmado.** El patrón de producción con 4 workers Uvicorn es una cola en PostgreSQL con `FOR UPDATE SKIP LOCKED` y préstamo (`siguiente_intento`), nunca `BackgroundTasks` de FastAPI. Se replicará este patrón para el motor de cumplimiento en Fase 5. |
| **Permisos finos por perfil** | `backend/app/core/permisos_perfil.py` | **Hallazgo #5:** El catálogo central de permisos ya soporta permisos granulares dentro de un módulo (como el grupo `Finanzas`: `fin_contabilizar`, `fin_anular`, etc.). Se agregará el permiso `tms_aprobar_geocerca` en el grupo `TMS` para restringir la aprobación de geocercas (y se expondrá automáticamente en el editor de roles). |
| **Catálogo DIVIPOLA** | Búsqueda global en `backend/` y `frontend/` | **Hallazgo #6:** No existe catálogo DIVIPOLA en el repositorio. En Fase 2 se incorporará un catálogo estático liviano de municipios de Colombia (código DIVIPOLA, municipio, departamento, `lat`, `lng`) para autocompletar origen, destino y puntos de paso sin depender de Nominatim en producción. |
| **Mapas y UI TMS** | `frontend/src/components/mapa/leaflet.ts`, `MapaSeguimiento.tsx`, `TMSRutas.tsx`, `TMSTracking.tsx`, `TMSTorreControl.tsx`, `TMSViajes.tsx`, `components/tms/ViajeDetalle.tsx` | **Confirmado.** Leaflet `1.9.4` se carga de forma diferida desde `unpkg` y usa `tile.openstreetmap.org`. `MapaSeguimiento` se usa en `TMSTracking.tsx`; `ViajeDetalleDialog` se usa en `TMSViajes.tsx`; `TMSTorreControl.tsx` actualmente no muestra mapa. Además, el repositorio cuenta con trinquete de colores (`frontend/tools/trinquete_colores.cjs`) y 3 modos visuales (Claro / Escenario / Oscuro): toda UI nueva debe usar exclusivamente tokens de `@/config/marca`. |

---

## 2. Arquitectura propuesta (Fases 1 a 6)

### 2.1 Visión general de componentes

```
┌─────────────────────────────────────────────────────────────────────────┐
│ Frontend (React + MUI + Leaflet 1.9.4 + 3 modos visuales)               │
│  - TMSRutas.tsx: editor interactivo de trazado + corredor (Fase 3)      │
│  - TMSTracking.tsx / TMSTorreControl.tsx / ViajeDetalle.tsx (Fase 6)    │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │ HTTPS / API v1
┌───────────────────────────────▼─────────────────────────────────────────┐
│ Backend FastAPI (4 workers Uvicorn, multitenant por esquema)            │
│  - API Rutas/Trazados/Geocercas (Fase 2)                                │
│  - API Ingesta Posiciones + auth dispositivo `tms_dispositivo` (Fase 4) │
│  - Worker de Cumplimiento `FOR UPDATE SKIP LOCKED` (Fase 5)             │
└──────────────┬─────────────────────────────────────────┬────────────────┘
               │ HTTP interno (Docker)                   │ asyncpg (search_path:
               ▼                                         │  "{esquema}", ext_postgis)
┌──────────────────────────────┐        ┌────────────────▼────────────────┐
│ Valhalla (sin puerto público)│        │ PostgreSQL 16 + PostGIS 3.4     │
│  - /route (costing: truck)   │        │  - ext_postgis (extensión)      │
│  - /trace_attributes (solo   │        │  - EPSG:4326 (almacenamiento)   │
│    bajo demanda en desvío    │        │  - EPSG:9377 MAGNA-SIRGAS       │
│    ambiguo)                  │        │    Origen Nacional (cálculos m) │
│  - Volumen `valhalla_tiles`  │        │  - Índices GiST en geometrías   │
└──────────────────────────────┘        └─────────────────────────────────┘
```

### 2.2 Decisiones técnicas clave

1. **Proyección métrica para Colombia — `EPSG:9377` (MAGNA-SIRGAS / Origen Nacional):**
   - Almacenamiento en `geometry(..., 4326)` para interoperabilidad directa con GeoJSON/Leaflet.
   - Todo cálculo métrico (buffers de corredor, distancias GPS-a-corredor, áreas, simplificación topológica) se ejecuta en PostGIS transformando a `EPSG:9377` (`ST_Transform(geom, 9377)`), que cubre todo el territorio colombiano sin saltos de huso UTM (a diferencia de UTM 18N/19N).
2. **Operaciones espaciales en PostGIS puro (sin Shapely en Python):**
   - Evita compilar dependencias nativas GEOS/Shapely en la imagen Docker del backend.
   - `ST_GeomFromGeoJSON`, `ST_AsGeoJSON`, `ST_Buffer(..., 'endcap=round join=round')`, `ST_SimplifyPreserveTopology`, `ST_IsValid`, `ST_MakeValid`, `ST_DWithin`, `ST_Distance`, `ST_LineLocatePoint`, `ST_LineSubstring` corren nativamente en PostGIS 3.4 sobre `ext_postgis`.
3. **Aislamiento multiempresa con PostGIS:**
   - La extensión se crea una vez por base de datos en `ext_postgis`.
   - `_fijar_esquema` (`database.py`) y `_conexion` (`main.py`) fijan `SET search_path TO "{esquema}", ext_postgis`.
   - `public` sigue fuera del `search_path` de los clientes, preservando la garantía de aislamiento existente.
4. **Valhalla en contenedor dedicado con tiles precompilados:**
   - Imagen `ghcr.io/gis-ops/docker-valhalla/valhalla`, red interna Docker, sin puertos expuestos al host, memoria acotada (`1g`–`1.5g`), `VALHALLA_URL` en `Settings` (`backend/app/core/config.py`).
   - Los tiles de Colombia (`colombia-latest.osm.pbf` de Geofabrik) se construyen **fuera del servidor de producción** mediante script reproducible (`deploy/valhalla/build_tiles.sh`) o flujo manual de GitHub Actions, y se montan en el volumen `valhalla_tiles`.
   - **Degradación controlada:** si `VALHALLA_URL` está vacío o no responde, la app no cae; el endpoint responde `503` claro en generación de trazado, el resto del TMS sigue operando normal, y en Fase 5 el cumplimiento sigue funcionando solo con PostGIS (sin map matching).
5. **Rendimiento de segmentos y mapa en frontend:**
   - Un corredor de 1.000 km con tramos de 1 km genera ~1.000 polígonos.
   - En la vista general de la ruta se renderiza el **polígono unificado del corredor** simplificado (`ST_SimplifyPreserveTopology` a 15 m).
   - Los tramos individuales se consultan paginados o filtrados por `bbox` del viewport al hacer zoom o al activar la edición por tramos.
   - Actualizaciones en `MapaSeguimiento` (Fase 6) serán incrementales sobre capas existentes (sin destruir y recrear todo el `layerGroup` en cada refresco ni recentrar si el usuario movió el mapa).
6. **Rendimiento del motor de cumplimiento (Fase 5):**
   - Ingesta `POST /tms/posiciones` hace solo validación + inserción rápida (`tms_posicion_gps` + cola `tms_cola_cumplimiento`), respondiendo `< 50 ms`.
   - El worker consume en lote con `FOR UPDATE SKIP LOCKED`, filtra saltos imposibles (`velocidad > 150 km/h` o `accuracy > 80 m` marcados `DESCARTADO_RUIDO`), evalúa `ST_DWithin` / `ST_Distance` en `EPSG:9377` y `ST_LineLocatePoint` para avance y retroceso.
   - Valhalla `/trace_attributes` solo se invoca cuando el vehículo está en zona ambigua (`SOSPECHA_DESVIO` en ventana corta con vías paralelas), nunca en cada ping GPS.
   - Alerta `GPS_SIN_COMUNICACION` evaluada por pasada periódica (cada 60 s) dentro del mismo worker sobre viajes `EN_TRANSITO` con último reporte vencido.

---

## 3. Plan detallado por fases

### Fase 1 — Infraestructura base (Valhalla + PostGIS + pruebas)
- **Archivos a crear/modificar:**
  - `docker-compose.prod.yml`: agregar servicio `valhalla` (red interna, `mem_limit`, volumen `valhalla_tiles`, healthcheck) y variable `VALHALLA_URL` en `backend`. Nota: la actualización de imagen `postgres:16-alpine` → `postgis/postgis:16-3.4-alpine` **se documenta para ejecución controlada en mantenimiento**, no se fuerza en caliente sin respaldo.
  - `docker-compose.yml` (o `docker-compose.dev.yml` si aplica): soporte local con PostGIS 16 + Valhalla opcional.
  - `deploy/POSTGIS.md`: guía paso a paso de respaldo (`pg_dump`), cambio de imagen a `postgis/postgis:16-3.4-alpine`, creación de `ext_postgis`, instalación de `postgis`, verificación de `EPSG:9377` y rollback.
  - `deploy/valhalla/build_tiles.sh` y `deploy/valhalla/README.md`: descarga de `colombia-latest.osm.pbf`, compilación de tiles con perfiles de camión/peajes/restricciones y empaquetado para despliegue.
  - `backend/app/core/config.py`: `VALHALLA_URL: str = ""` y `VALHALLA_TIMEOUT_S: float = 15.0`.
  - `backend/app/core/database.py` y `backend/app/main.py`: actualizar `search_path` a `"{esquema}", ext_postgis` cuando `ext_postgis` esté disponible (con detección segura al arranque para no romper entornos sin PostGIS).
  - `backend/app/core/tms_routing.py`: cliente `httpx.AsyncClient` para Valhalla (`/route` con `costing: "truck"` y `/status`), decodificador `polyline6`, manejo de alternativas (`alternates`), exclusiones (`exclude_locations`), parámetros de vehículo (`height`, `width`, `length`, `weight`, `axle_load`, `hazmat`) y traducción de errores.
- **Verificación:** pruebas unitarias del cliente Valhalla (mock HTTP + decodificación `polyline6`), verificación de `ST_Transform(..., 9377)` en PostGIS de prueba, y arranque limpio del backend con y sin `VALHALLA_URL`.

### Fase 2 — Modelo de datos y API de rutas, trazados y geocercas en corredor
- **Modelo de datos (por esquema de empresa, migrado en `_migrar_esquema`):**
  - Alteración de `tms_ruta`: `origen_lat`, `origen_lng`, `destino_lat`, `destino_lng`, `trazado_activo_id` (FK nullable a `tms_ruta_trazado.id`).
  - Alteración de `tms_viaje`: `ruta_id` (FK nullable a `tms_ruta.id`), `ruta_trazado_id` (FK nullable a `tms_ruta_trazado.id`). Al asignar/crear viaje con `ruta_id`, se fija automáticamente el `ruta_trazado_id` aprobado vigente para inmutabilidad histórica.
  - `tms_ruta_trazado`: `id`, `ruta_id`, `version`, `estado` (`BORRADOR`, `APROBADA`, `ARCHIVADA`), `geom` (`LineString, 4326`), `distancia_m`, `duracion_s`, `perfil_vehiculo` (JSONB), `waypoints` (JSONB), `fuente` (`VALHALLA`, `MANUAL`), `notas`, `creado_por_id`, `aprobado_por_id`, `aprobado_en`, timestamps.
  - `tms_geocerca_corredor`: `id`, `trazado_id`, `ancho_defecto_m` (default `150`, rango `30..2000`), `poligono_corredor` (`Polygon/MultiPolygon, 4326`, índice GiST), `poligono_simplificado` (`Geometry, 4326`), `area_km2`, `version`, timestamps.
  - `tms_tramo_corredor`: `id`, `corredor_id`, `secuencia`, `km_inicio`, `km_fin`, `ancho_m`, `velocidad_max_kmh`, `geom_linea` (`LineString, 4326`), `geom_poligono` (`Polygon, 4326`, índice GiST), `tipo_zona` (`URBANO`, `CARRETERA`, `PEAJE`, `CRITICO`, `PARADA_AUTORIZADA`).
  - `tms_zona_ruta`: `id`, `corredor_id`, `nombre`, `tipo` (`ORIGEN`, `DESTINO`, `PARADA_AUTORIZADA`, `ZONA_PROHIBIDA`, `PEAJE`), `geom` (`Polygon, 4326`, índice GiST), `radio_m` (si nació de círculo), `permanencia_max_min`.
- **Permiso nuevo:** `tms_aprobar_geocerca` en `backend/app/core/permisos_perfil.py`.
- **Catálogo DIVIPOLA:** `backend/app/core/divipola_colombia.json` (o módulo Python compacto) + `GET /tms/divipola?q=...` (y reutilizable en frontend).
- **Endpoints nuevos (`backend/app/api/v1/endpoints/tms_geocercas.py` montado bajo `/api/v1/tms`):**
  - `POST /tms/rutas/{id}/trazados/generar` (llama a Valhalla con `truck`, devuelve hasta 2–3 alternativas con geometría, distancia y tiempo, sin persistir aún o creando borrador según flag).
  - `POST /tms/rutas/{id}/trazados` (guarda versión `BORRADOR` con `waypoints`, `perfil_vehiculo`, `ancho_defecto_m` y genera el corredor + tramos en PostGIS `EPSG:9377`).
  - `GET /tms/rutas/{id}/trazados` y `GET /tms/trazados/{trazado_id}` (incluye corredor unificado simplificado y metadatos; `GET /tms/trazados/{trazado_id}/tramos?bbox=...` para carga por viewport).
  - `PUT /tms/trazados/{trazado_id}/corredor` (actualiza `ancho_defecto_m`, anchos por tramo, y `zonas` —origen/destino/paradas/zonas prohibidas—, recalculando polígonos válidos con `ST_MakeValid` y `ST_Union`).
  - `POST /tms/trazados/{trazado_id}/aprobar` (requiere permiso `tms_aprobar_geocerca` o rol admin; archiva la versión `APROBADA` anterior, marca esta como `APROBADA` y actualiza `tms_ruta.trazado_activo_id`, `distancia_km`, `tiempo_estimado_min`).
  - `POST /tms/trazados/{trazado_id}/duplicar` (clona una versión aprobada a nuevo `BORRADOR` editable sin tocar viajes en curso).
  - `GET /tms/trazados/{trazado_id}/exportar?formato=geojson|kml`.
  - Extensión de `POST /tms/viajes` y `PUT /tms/viajes/{id}` para aceptar `ruta_id` y congelar `ruta_trazado_id`.
- **Verificación:** pruebas automatizadas contra PostGIS verificando generación de corredor, validez topológica (`ST_IsValid`), ensanche selectivo por tramo, versionado inmutable y control de permisos.

### Fase 3 — Frontend: configurar ruta, generar trazado y aprobar geocerca en el mapa
- **Componentes nuevos (`frontend/src/components/tms/geocercas/`):**
  - `MapaCorredorRuta.tsx`: editor Leaflet sobre el loader existente `leaflet.ts`, respetando los 3 modos visuales y el trinquete de colores (solo tokens de `@/config/marca`).
    - Selección de origen/destino/puntos de paso mediante buscador DIVIPOLA o clic en el mapa.
    - Visualización de alternativas de Valhalla con distancia y tiempo estimado para elegir la preferida.
    - Arrastrar puntos de paso para recalcular trazado.
    - Renderizado del corredor (polígono semitransparente) + control de ancho por defecto (`30–2000 m`) + edición de ancho por tramo seleccionado (cargando tramos por `bbox` en zoom alto).
    - Herramientas para marcar polígonos/círculos de origen, destino, paradas autorizadas y zonas prohibidas.
    - Indicador de estado (`Borrador`, `Aprobada`, `Archivada`), historial de versiones, botón **Aprobar geocerca** (condicionado al permiso `tms_aprobar_geocerca`) y exportación GeoJSON/KML.
- **Integración en pantallas existentes:**
  - `frontend/src/pages/TMSRutas.tsx`: columna/chip de estado de geocerca en el listado de rutas, botón «Trazado y geocerca» que abre el editor (en diálogo amplio o panel dedicado), y actualización de `RutaDialog` para opcionalmente fijar coordenadas con DIVIPOLA.
  - `frontend/src/pages/TMSViajes.tsx` (y formulario de creación/despacho de viaje): selector de ruta del catálogo (mostrando si tiene geocerca aprobada) que rellena origen/destino/distancia y vincula `ruta_id`.
  - `frontend/src/api/tms.ts`: tipado y funciones para todos los endpoints de Fase 2.
- **Verificación:** `tsc --noEmit`, `vite build`, `trinquete_colores.cjs` y `humo.cjs` en los 3 modos visuales.

### Fase 4 — Ingesta genérica de posiciones GPS y autenticación de dispositivos
- **Modelo de datos:**
  - `tms_dispositivo_gps`: `id`, `identificador` (IMEI / serial único por empresa), `nombre`, `vehiculo_id` (FK nullable), `activo`, `ultimo_reporte_en`, `token_hash` / `revocado_en`, timestamps.
  - `tms_posicion_gps`: `id`, `viaje_id` (nullable), `vehiculo_id`, `dispositivo_id` (nullable), `lat`, `lng`, `geom` (`Point, 4326`, índice GiST), `velocidad_kmh`, `rumbo_grados` (`heading`), `precision_m` (`accuracy`), `altitud_m`, `timestamp_dispositivo`, `recibido_en`, `calidad` (`VALIDO`, `DESCARTADO_RUIDO`, `DUPLICADO`), `fuente` (`DISPOSITIVO`, `MANUAL`, `IMPORTADO`).
  - `tms_cola_cumplimiento`: cola `FOR UPDATE SKIP LOCKED` para desacoplar ingesta de evaluación espacial.
- **Autenticación:**
  - Extender `backend/app/core/auth_global.py` con `"/api/v1/tms/posiciones"` y `type == "tms_dispositivo"` (siguiendo exactamente el patrón de `cubicador`).
  - Endpoints administrativos para registrar dispositivos y emitir/revocar tokens de dispositivo.
- **Endpoints de ingesta:**
  - `POST /tms/posiciones` (acepta una posición o lote de hasta 500 posiciones; deduplica por `(dispositivo_id/vehiculo_id, timestamp_dispositivo)`; resuelve el viaje `EN_TRANSITO` activo del vehículo; inserta en `tms_posicion_gps` y encola evaluación).
  - Compatibilidad con `POST /tms/eventos` (`ACTUALIZACION_GPS`): también alimenta el pipeline de cumplimiento cuando el viaje tiene `ruta_trazado_id`.
- **Verificación:** pruebas de ingesta individual/lote, deduplicación, autenticación por token de dispositivo y revocación.

### Fase 5 — Motor de cumplimiento de viajes (PostGIS + máquina de estados + map matching condicional)
- **Modelo de datos:**
  - `tms_estado_cumplimiento` (1 a 1 con `tms_viaje`): `viaje_id`, `estado` (`SIN_GEOCERCA`, `EN_RUTA`, `SOSPECHA_DESVIO`, `DESVIO_CONFIRMADO`, `EN_PARADA_AUTORIZADA`, `EN_ZONA_PROHIBIDA`, `SIN_COMUNICACION`), `fraccion_avance` (`0..1`), `max_fraccion_avance`, `distancia_corredor_m`, `posicion_id_ultima`, `inicio_sospecha_en`, `conteo_puntos_fuera`, `ultimo_gps_en`, `actualizado_en`.
  - `tms_evento_cumplimiento`: bitácora auditable de transiciones (`SOSPECHA_DESVIO`, `DESVIO_CONFIRMADO`, `REINCORPORACION`, `RETROCESO`, `ENTRADA_ZONA_PROHIBIDA`, `GPS_SIN_COMUNICACION`, `RECUPERACION_GPS`) con `lat`, `lng`, `distancia_corredor_m`, `alerta_id`, `detalle` (JSONB), `timestamp`.
  - Nuevos valores en `TipoAlertaTMSEnum`: `SOSPECHA_DESVIO`, `DESVIO_CONFIRMADO`, `REINCORPORACION`, `RETROCESO`, `GPS_SIN_COMUNICACION`.
  - Parámetros configurables por empresa en `TMSParametro` (con valores por defecto seguros):
    - `geocerca_accuracy_max_m = 80`
    - `geocerca_velocidad_max_salto_kmh = 150`
    - `geocerca_histeresis_puntos = 3`
    - `geocerca_histeresis_segundos = 45`
    - `geocerca_tolerancia_reincorporacion_m = 20`
    - `geocerca_retroceso_min_m = 500`
    - `geocerca_sin_comunicacion_min = 15`
- **Lógica del worker (`backend/app/core/tms_cumplimiento.py`, lanzado en `lifespan` de `main.py` como `reuniones/cola.py`):**
  - Filtrado de ruido (`accuracy > umbral`, saltos imposibles `> 150 km/h`, timestamps muy desordenados).
  - Evaluación espacial en `EPSG:9377`: pertenencia a `poligono_corredor`, distancia exacta al borde, pertenencia a zonas prohibidas o paradas autorizadas, proyección lineal `ST_LineLocatePoint` para avance y detección de retroceso.
  - Histéresis para evitar falsas alarmas: `EN_RUTA` → `SOSPECHA_DESVIO` → `DESVIO_CONFIRMADO` (solo tras `N` puntos consecutivos o `T` segundos fuera); reincorporación limpia con margen interior.
  - **Map matching condicional:** si entra en `SOSPECHA_DESVIO` y `VALHALLA_URL` está activo, consulta `/trace_attributes` con los últimos 5–8 puntos para descartar falsos desvíos en vías paralelas/retornos.
  - Creación automática de `TMSAlerta` (sin duplicar alertas activas del mismo tipo para el mismo viaje) y cierre/resolución al reincorporarse.
- **Verificación:** suite de pruebas sintéticas contra PostGIS cubriendo 7 escenarios obligatorios:
  1. Viaje normal dentro del corredor (0 alertas).
  2. Picos de GPS con mala precisión / saltos imposibles (descartados, 0 alertas).
  3. Desvío breve < histéresis que regresa al corredor (0 alertas confirmadas).
  4. Desvío real sostenido (`SOSPECHA_DESVIO` → `DESVIO_CONFIRMADO`) y posterior `REINCORPORACION`.
  5. Retroceso sostenido > 500 m sobre el corredor (`RETROCESO`).
  6. Entrada a zona prohibida.
  7. Pérdida de señal GPS > 15 min (`GPS_SIN_COMUNICACION`) y recuperación.

### Fase 6 — Visualización de cumplimiento en Tracking, Torre de Control y Detalle de Viaje
- **Endpoints de lectura:**
  - `GET /tms/viajes/{id}/cumplimiento` (estado actual, avance %, geometría del trazado/corredor aprobado, últimas posiciones GPS y eventos de cumplimiento).
  - `GET /tms/torre-control/cumplimiento` (resumen de viajes activos con su estado de cumplimiento, última posición y alertas abiertas).
- **Frontend:**
  - `frontend/src/components/mapa/MapaSeguimiento.tsx`:
    - Soportar props opcionales `trazadoGeoJSON`, `corredorGeoJSON`, `zonasGeoJSON`, `desviosGeoJSON`, `estadoCumplimiento`.
    - Refactorizar actualizaciones a capas incrementales (sin destruir el mapa ni robar el pan/zoom al usuario) y reemplazar colores hex literales por tokens de `@/config/marca`.
  - `frontend/src/pages/TMSTracking.tsx`: mostrar corredor, trazado oficial, huella real coloreada (en ruta vs. desvío), badge de estado de cumplimiento y barra de avance real sobre el trazado.
  - `frontend/src/pages/TMSTorreControl.tsx`: filtros/tarjetas por estado de cumplimiento (`En ruta`, `Desvío confirmado`, `Sin comunicación`) y vista rápida de mapa/detalle de viajes en alerta.
  - `frontend/src/components/tms/ViajeDetalle.tsx`: mostrar los nuevos tipos de alerta en `TIPOS_ALERTA`, chip de cumplimiento en el encabezado y línea de tiempo de eventos de cumplimiento junto al tracking.
- **Verificación:** `tsc --noEmit`, `vite build`, `trinquete_colores.cjs` y `humo.cjs` en los 3 modos visuales.

---

## 4. Nota sobre mapas base (`tile.openstreetmap.org`) en producción

Actualmente [leaflet.ts](../frontend/src/components/mapa/leaflet.ts) carga las teselas desde `https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png`.

> **Riesgo en producción:** La política de uso de OpenStreetMap Foundation prohíbe el uso intensivo desde aplicaciones comerciales/operativas (como monitoreo de flota o edición frecuente de rutas); ante tráfico sostenido pueden responder `429` o bloquear el dominio `Referer`.

**Propuesta (sin implementar aún — requiere decisión):**
1. **Corto plazo (llave en mano, costo bajo):** Abstraer la URL de teselas en una variable de entorno del frontend (`VITE_MAP_TILES_URL`, `VITE_MAP_TILES_ATTRIBUTION`, y opcionalmente variante oscura `VITE_MAP_TILES_URL_DARK` para el modo Oscuro) manteniendo OSM solo como fallback de desarrollo, y apuntar en producción a **MapTiler** o **Stadia Maps** (tienen capa gratuita generosa + planes comerciales económicos y estilos claro/oscuro).
2. **Mediano plazo (cero dependencias externas / costo fijo):** Auto-alojar **Protomaps (PMTiles)** de Colombia (un solo archivo estático ~300 MB servido desde Nginx o S3/Cloudflare R2 + plugin `protomaps-leaflet`), coherente con tener Valhalla también auto-alojado.

---

## 5. Puntos abiertos para confirmar antes de iniciar la Fase 1

1. **Coexistencia de alertas `DESVIO_RUTA` / `SIN_GPS`:**
   - Propuesta: conservar los valores existentes en `TipoAlertaTMSEnum` (para no romper historial ni alertas manuales) y agregar los 5 nuevos (`SOSPECHA_DESVIO`, `DESVIO_CONFIRMADO`, `REINCORPORACION`, `RETROCESO`, `GPS_SIN_COMUNICACION`) generados automáticamente por el motor de cumplimiento. ¿De acuerdo, o prefieres que el motor reutilice `DESVIO_RUTA` y `SIN_GPS`?
2. **Permiso para aprobar geocercas:**
   - Propuesta: crear el permiso granular `tms_aprobar_geocerca` en `backend/app/core/permisos_perfil.py` (habilitado por defecto para administradores y asignable a roles de operaciones/seguridad). ¿Confirmas este nombre y comportamiento?
3. **Compilación de tiles de Valhalla (Colombia):**
   - Propuesta: entregar el script reproducible `deploy/valhalla/build_tiles.sh` (ejecutable en cualquier máquina con Docker) **y** opcionalmente un workflow manual de GitHub Actions (`workflow_dispatch`) que compile y suba el paquete de tiles como artefacto para descargarlo en el servidor. ¿Te funciona así?
4. **Umbrales por defecto del motor de cumplimiento:**
   - Ancho por defecto del corredor: `150 m` (editable `30–2000 m`).
   - Ruido GPS: `accuracy > 80 m` o salto `> 150 km/h`.
   - Histéresis de desvío: `3` puntos consecutivos o `45 s` fuera del corredor.
   - Retroceso: `> 500 m` en sentido inverso.
   - Pérdida de señal: `15 min` sin reporte en viaje `EN_TRANSITO`.
   - ¿Ajustamos alguno de estos defaults desde ya?
5. **Proveedor de teselas de mapa base para producción:**
   - ¿Dejamos preparada la variable `VITE_MAP_TILES_URL` (con soporte claro/oscuro) y por ahora seguimos usando OSM como fallback mientras eliges entre MapTiler / Stadia / Protomaps?
