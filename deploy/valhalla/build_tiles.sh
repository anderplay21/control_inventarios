#!/usr/bin/env bash
# Compila los tiles de Valhalla para Colombia fuera del servidor de producción.
#
# Uso:
#   ./deploy/valhalla/build_tiles.sh [directorio_salida]
#
# Requisitos: Docker y ~4 GB de disco libre temporal (RAM recomendada >= 4 GB).
# Salida: <directorio_salida>/valhalla_tiles.tar + valhalla.json listo para
#         montar en el volumen `valhalla_tiles` (/custom_files) de producción.
set -euo pipefail

OUT_DIR="${1:-$(pwd)/valhalla_build}"
PBF_URL="https://download.geofabrik.de/south-america/colombia-latest.osm.pbf"
# La MISMA imagen que sirve los tiles en docker-compose.prod.yml (fijada por huella).
IMAGE="ghcr.io/gis-ops/docker-valhalla/valhalla@sha256:060da5b92e6024a67f65135c236d918b021d63e73d1808a0d55b7e7cbd17240c"

mkdir -p "$OUT_DIR"
echo "==> Directorio de salida: $OUT_DIR"

if [ ! -f "$OUT_DIR/colombia-latest.osm.pbf" ]; then
  echo "==> Descargando extracto OSM de Colombia desde Geofabrik..."
  curl -fL --retry 3 -o "$OUT_DIR/colombia-latest.osm.pbf" "$PBF_URL"
else
  echo "==> Usando extracto existente: $OUT_DIR/colombia-latest.osm.pbf"
fi

echo "==> Compilando grafo Valhalla (esto tarda ~10-25 min según CPU/RAM)..."
docker run --rm \
  -v "$OUT_DIR:/custom_files" \
  -e tile_urls="" \
  -e use_tiles_ignore_pbf="False" \
  -e force_rebuild="True" \
  -e build_elevation="False" \
  -e build_admins="False" \
  -e build_time_zones="False" \
  -e build_tar="True" \
  -e serve_tiles="False" \
  "$IMAGE"

echo "==> Verificando artefactos generados..."
ls -lh "$OUT_DIR/valhalla_tiles.tar" "$OUT_DIR/valhalla.json"
echo "==> Listo. Copia valhalla_tiles.tar y valhalla.json al volumen valhalla_tiles del servidor."
