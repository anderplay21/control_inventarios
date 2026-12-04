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

## 2. Copiar al volumen de producción

Valhalla arranca con cada despliegue (ya no va detrás de un perfil), así que los tiles deben estar en el volumen **antes** del despliegue que lo enciende. El volumen del proyecto `tittanware` se llama `tittanware_valhalla_tiles`.

```bash
# 1. Subir artefactos al servidor. El .tar pesa ~460 MB y la conexión a
#    Lightsail se corta en archivos grandes: subir en partes y verificar.
split -b 50m -d valhalla_build/valhalla_tiles.tar partes/t.
(cd valhalla_build && sha256sum valhalla_tiles.tar valhalla.json > sumas.txt)
scp partes/t.* valhalla_build/valhalla.json valhalla_build/sumas.txt admin@servidor:/tmp/valhalla_build/

# 2. En el servidor: unir, verificar y cargar en el volumen
cd /tmp/valhalla_build && cat t.* > valhalla_tiles.tar && sha256sum -c sumas.txt
sudo docker volume inspect tittanware_valhalla_tiles >/dev/null 2>&1 || \
  sudo docker volume create --label com.docker.compose.project=tittanware \
    --label com.docker.compose.volume=valhalla_tiles tittanware_valhalla_tiles
sudo docker run --rm -v tittanware_valhalla_tiles:/custom_files -v /tmp/valhalla_build:/src:ro \
  alpine sh -c "cp /src/valhalla_tiles.tar /src/valhalla.json /custom_files/"

# 3. .env.prod debe tener VALHALLA_URL=http://valhalla:8002 (no versionado).
#    El siguiente despliegue levanta `prod_valhalla`; para recargar tiles sin
#    desplegar: sudo docker restart prod_valhalla
```

Primera carga en producción: 2026-12-04, extracto Geofabrik de esa fecha (1.402 tiles). Verificado antes de subir: Bogotá–Medellín 423 km, Cali–Cartagena 1.089 km y Bogotá–Barranquilla 1.031 km en camión, con ~120 MB de RAM.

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
