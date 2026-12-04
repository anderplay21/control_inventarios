# Valhalla (Motor de rutas para camión — TMS)

Valhalla calcula el trazado real por carretera para vehículos de carga (`costing: "truck"`) usando los datos de OpenStreetMap de Colombia.

## Por qué se compilan los tiles fuera de producción

Construir el grafo de Colombia desde `colombia-latest.osm.pbf` requiere un pico de CPU y 3–4 GB de RAM durante 10–25 minutos, mientras que **servir** los tiles ya compilados consume menos de 1 GB de RAM. Compilar fuera del servidor evita degradar la operación en vivo.

## 1. Compilar los tiles localmente (o en una máquina de build)

```bash
chmod +x deploy/valhalla/build_tiles.sh
./deploy/valhalla/build_tiles.sh ./valhalla_build
```

Esto genera:
- `valhalla_build/valhalla_tiles.tar`
- `valhalla_build/valhalla.json`

## 2. Copiar al volumen de producción y encender Valhalla

```bash
# 1. Subir artefactos al servidor (ej. /tmp/valhalla_build)
scp valhalla_build/valhalla_tiles.tar valhalla_build/valhalla.json usuario@servidor:/tmp/valhalla_build/

# 2. En el servidor: cargar en el volumen `valhalla_tiles`
docker compose -f docker-compose.prod.yml --env-file .env.prod --profile valhalla create valhalla
docker run --rm \
  -v "$(docker volume ls -q -f name=valhalla_tiles)":/custom_files \
  -v /tmp/valhalla_build:/src:ro \
  alpine sh -c "cp /src/valhalla_tiles.tar /src/valhalla.json /custom_files/"

# 3. Configurar VALHALLA_URL=http://valhalla:8002 en .env.prod y levantar
docker compose -f docker-compose.prod.yml --env-file .env.prod --profile valhalla up -d valhalla backend
```

## 3. Verificar estado (desde red interna)

```bash
docker exec prod_valhalla curl -sf http://localhost:8002/status
```

## 4. Actualización periódica del mapa

Se recomienda recompilar los tiles cada 2–3 meses (o tras cambios viales importantes en Colombia) repitiendo los pasos 1 y 2 y reiniciando solo el contenedor `prod_valhalla` (`docker compose ... restart valhalla`).

## 5. Comportamiento si Valhalla está apagado

Si `VALHALLA_URL` está vacío o el contenedor no responde:
- El backend arranca y opera normalmente.
- La generación de nuevos trazados responde `503` con mensaje claro para el usuario.
- Las rutas ya aprobadas y el monitoreo de cumplimiento en PostGIS siguen funcionando sin interrupción.
