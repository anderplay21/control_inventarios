# PostGIS en producción

La base de producción corre `postgis/postgis:16-3.5-alpine` (PostgreSQL 16.15 + PostGIS 3.5.7), fijada por huella en `docker-compose.prod.yml`. Antes era `postgres:16-alpine` 16.15: misma versión mayor y menor, y ambas Alpine (musl), así que el directorio de datos y la intercalación `es_CO.UTF-8` se abren sin `pg_upgrade` ni reindexar.

## Por qué la extensión vive en `ext_postgis` y no en `public`

TittanWare fija `SET search_path TO "<esquema>"` en cada transacción y deja `public` fuera, para que una tabla que falte en una empresa nunca se resuelva contra otra. Con PostGIS en un esquema propio, el `search_path` pasa a ser `"<esquema>", ext_postgis`: los tipos y funciones espaciales quedan visibles para todas las empresas y `public` sigue fuera.

## Cómo se activó (y cómo se repite en otro servidor)

**No se edita `docker-compose.prod.yml` en el servidor.** `deploy/actualizar.sh` hace `git merge --ff-only` y se detiene si encuentra un archivo versionado modificado allí: los despliegues siguientes quedarían bloqueados. El cambio de imagen va por commit y se despliega como cualquier otro:

1. El commit cambia `image:` del servicio `postgres`.
2. Al desplegar, `actualizar.sh` hace un `pg_dump` completo (`backups/predespliegue-*.dump`) **antes** de recrear contenedores.
3. `up -d` recrea `prod_postgres` con la imagen nueva sobre el mismo volumen `pgdata`. El backend espera a que esté sano (`depends_on: service_healthy`).
4. Al arrancar, el backend (`_preparar_postgis` en `backend/app/main.py`) crea el esquema `ext_postgis`, la extensión y, si faltara, la definición de EPSG:9377. Luego la migración de cada empresa crea las tablas espaciales del TMS.

La parada es la de cualquier despliegue que recrea la base: del orden de un minuto.

### Verificación después del despliegue

```bash
cd /opt/tittanware
sudo docker logs prod_backend 2>&1 | grep -E "PostGIS (disponible|no disponible)"
# Debe decir: PostGIS disponible en esquema ext_postgis (EPSG:9377=True)

PGU=$(sed -n 's/^POSTGRES_USER=//p' .env.prod); PGD=$(sed -n 's/^POSTGRES_DB=//p' .env.prod)
sudo docker exec -i prod_postgres psql -U "$PGU" -d "$PGD" -At <<'SQL'
select extname, extversion, extnamespace::regnamespace from pg_extension where extname = 'postgis';
select count(*) from ext_postgis.spatial_ref_sys where srid = 9377;
select table_schema || '.' || table_name from information_schema.columns where udt_name = 'geometry' order by 1;
SQL
```

### Prueba previa en local (se hizo antes del cambio)

Base con `postgres:16-alpine` y los mismos parámetros de producción → el backend crea todas las tablas → se apaga y se arranca la imagen de PostGIS **sobre el mismo volumen** → el backend arranca (health 200), activa PostGIS, crea las tablas espaciales del TMS, y `ST_Distance` en EPSG:9377 entre Bogotá y Medellín da ~236,7 km.

## Reversa

Si algo falla **antes** de que el backend cree la extensión: volver la línea `image:` a `postgres:16-alpine` por commit y desplegar.

Si la extensión ya existe, `postgres:16-alpine` no puede abrir la base (no tiene los binarios de PostGIS). Dos caminos:
- **Preferido:** quedarse en la imagen de PostGIS y corregir lo que falle; PostGIS no altera las tablas existentes.
- **Volver atrás del todo:** restaurar el `backups/predespliegue-*.dump` del despliegue que activó PostGIS sobre un volumen limpio con `postgres:16-alpine`. Se pierde lo escrito después de ese respaldo.
