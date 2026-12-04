# Migración controlada de PostgreSQL 16 a PostGIS 3.4 en producción

Esta guía documenta el cambio de imagen de `postgres:16-alpine` a `postgis/postgis:16-3.4-alpine` y la activación de la extensión PostGIS en el esquema dedicado `ext_postgis`, preservando el aislamiento multiempresa (`search_path` sin `public`).

> **Importante:** Este procedimiento se ejecuta en ventana de mantenimiento sobre el servidor de producción. **Nunca** cambies la imagen sin verificar primero el respaldo.

---

## 1. Por qué `ext_postgis` y no `public`

TittanWare fija `SET search_path TO "{esquema}"` en cada transacción (`backend/app/core/database.py` y `backend/app/main.py`) excluyendo `public` intencionalmente para que una tabla faltante en un cliente jamás se resuelva contra otra empresa.

Al instalar PostGIS en un esquema dedicado `ext_postgis` y usar `SET search_path TO "{esquema}", ext_postgis`:
- Todas las funciones, operadores, tipos (`geometry`, `geography`) y `spatial_ref_sys` quedan disponibles en todos los esquemas de empresa.
- `public` sigue completamente fuera del `search_path` de los inquilinos.

---

## 2. Procedimiento paso a paso

### Paso 1 — Respaldo completo antes de tocar nada

```bash
# Desde la raíz del despliegue en el servidor
./deploy/respaldo.sh

# Verificar que el dump recién creado no esté vacío
ls -lh backups/ | tail -n 5
```

### Paso 2 — Detener el backend (evitar escrituras durante el cambio)

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod stop backend
```

### Paso 3 — Cambiar la imagen de PostgreSQL en `docker-compose.prod.yml`

En el servicio `postgres`, cambiar únicamente la línea `image:`:

```yaml
  postgres:
    image: postgis/postgis:16-3.4-alpine
```

Ambos contenedores usan **PostgreSQL 16** (mismo formato binario de `pgdata`), por lo que no se requiere `pg_upgrade`.

### Paso 4 — Recrear el contenedor de Postgres y esperar estado `healthy`

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d postgres
docker compose -f docker-compose.prod.yml --env-file .env.prod ps postgres
```

### Paso 5 — Crear esquema `ext_postgis`, instalar PostGIS y validar `EPSG:9377`

```bash
source .env.prod
docker exec -i prod_postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" <<'SQL'
CREATE SCHEMA IF NOT EXISTS ext_postgis;
CREATE EXTENSION IF NOT EXISTS postgis SCHEMA ext_postgis;

-- Verificar versión instalada
SELECT ext_postgis.PostGIS_Full_Version();

-- Verificar existencia de EPSG:9377 (MAGNA-SIRGAS / Origen Nacional Colombia)
SELECT srid, auth_name, auth_srid, left(srtext, 80)
FROM ext_postgis.spatial_ref_sys
WHERE srid = 9377;

-- Prueba rápida de transformación métrica (Bogotá -> Medellín en metros)
SELECT round(ext_postgis.ST_Distance(
    ext_postgis.ST_Transform(ext_postgis.ST_SetSRID(ext_postgis.ST_MakePoint(-74.0721, 4.7110), 4326), 9377),
    ext_postgis.ST_Transform(ext_postgis.ST_SetSRID(ext_postgis.ST_MakePoint(-75.5636, 6.2442), 4326), 9377)
)::numeric, 1) AS distancia_bog_med_m;
SQL
```

El resultado esperado de `distancia_bog_med_m` es aproximadamente `239000`–`245000` metros (~240 km en línea recta).

> Si en alguna instalación futura `EPSG:9377` no estuviera en `spatial_ref_sys` (en PostGIS 3.4 sí viene incluido por defecto), el backend inserta/verifica su definición oficial PROJ4 en `_preparar_postgis()`.

### Paso 6 — Levantar el backend y verificar logs

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d backend
docker logs -f --tail=80 prod_backend
```

Confirmar en los logs que aparece `PostGIS disponible en esquema ext_postgis` y que no hay errores en `_migrar_todo()`.

---

## 3. Rollback

Si algo falla antes de crear tablas con columnas geométricas:
1. Detener `backend` y `postgres`.
2. Volver `image: postgres:16-alpine` en `docker-compose.prod.yml`.
3. Si ya se ejecutó `CREATE EXTENSION postgis`, restaurar el respaldo del Paso 1 sobre un volumen limpio antes de volver a `postgres:16-alpine` (una base con extensión `postgis` registrada requiere los binarios de PostGIS para abrir sus funciones).
