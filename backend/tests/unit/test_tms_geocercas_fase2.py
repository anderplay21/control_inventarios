"""Pruebas de Fase 2: DIVIPOLA, validaciones y operaciones espaciales PostGIS."""
from __future__ import annotations

import asyncio
import os

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.divipola_colombia import buscar_divipola
from app.core.tms_geocercas_service import (
    ErrorGeocerca,
    _validar_linestring_geojson,
    actualizar_corredor,
    aprobar_trazado,
    asegurar_srid_9377,
    asegurar_tablas_geocercas,
    crear_trazado_borrador,
    duplicar_trazado,
    exportar_trazado_geojson,
    exportar_trazado_kml,
    listar_tramos_bbox,
    listar_trazados_ruta,
    validar_ancho_m,
)


def test_divipola_busqueda_sin_acentos_y_por_codigo():
    res_bog = buscar_divipola("bogota")
    assert res_bog and res_bog[0]["codigo"] == "11001"
    assert abs(res_bog[0]["lat"] - 4.711) < 0.05

    res_med = buscar_divipola("medellin")
    assert any(r["codigo"] == "05001" for r in res_med)

    res_cod = buscar_divipola("76109")
    assert res_cod and res_cod[0]["municipio"] == "Buenaventura"


def test_validaciones_ancho_y_linestring():
    assert validar_ancho_m(150) == 150.0
    with pytest.raises(ErrorGeocerca) as e1:
        validar_ancho_m(10)
    assert e1.value.status_code == 422

    with pytest.raises(ErrorGeocerca) as e2:
        validar_ancho_m(5000)
    assert e2.value.status_code == 422

    with pytest.raises(ErrorGeocerca):
        _validar_linestring_geojson({"type": "Point", "coordinates": [-74, 4]})

    with pytest.raises(ErrorGeocerca):
        _validar_linestring_geojson({"type": "LineString", "coordinates": [[-74, 4]]})


POSTGIS_URL = os.getenv("POSTGIS_TEST_URL", "")


@pytest.mark.skipif(not POSTGIS_URL, reason="Requiere POSTGIS_TEST_URL apuntando a PostGIS 16")
def test_ciclo_completo_corredor_en_postgis_ext_postgis():
    """Verifica el flujo completo en un esquema multiempresa aislado con `ext_postgis`."""

    async def _run():
        eng = create_async_engine(POSTGIS_URL)
        try:
            async with eng.begin() as conn:
                # En imágenes nuevas de `postgis/postgis`, la extensión nace en `public`;
                # la reinstalamos en `ext_postgis` para probar el aislamiento exacto de producción.
                ext_schema = (await conn.execute(text(
                    "SELECT n.nspname FROM pg_extension e "
                    "JOIN pg_namespace n ON n.oid = e.extnamespace WHERE e.extname = 'postgis'"
                ))).scalar_one_or_none()
                if ext_schema and ext_schema != "ext_postgis":
                    await conn.execute(text("DROP EXTENSION IF EXISTS postgis_tiger_geocoder CASCADE"))
                    await conn.execute(text("DROP EXTENSION IF EXISTS postgis_topology CASCADE"))
                    await conn.execute(text("DROP EXTENSION IF EXISTS postgis CASCADE"))
                await conn.execute(text("CREATE SCHEMA IF NOT EXISTS ext_postgis"))
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis SCHEMA ext_postgis"))
                await asegurar_srid_9377(conn, "ext_postgis")
                await conn.execute(text("DROP SCHEMA IF EXISTS empresa_gis_test CASCADE"))
                await conn.execute(text("CREATE SCHEMA empresa_gis_test"))
                await conn.execute(text('SET search_path TO "empresa_gis_test", "ext_postgis"'))
                # Tablas mínimas referenciadas por FK
                await conn.execute(text(
                    "CREATE TABLE usuarios (id SERIAL PRIMARY KEY, nombre VARCHAR(100))"
                ))
                await conn.execute(text(
                    "INSERT INTO usuarios (id, nombre) VALUES (1, 'Operador Test')"
                ))
                await conn.execute(text("""
                    CREATE TABLE tms_ruta (
                        id SERIAL PRIMARY KEY,
                        nombre VARCHAR(200) NOT NULL,
                        origen VARCHAR(200) NOT NULL,
                        destino VARCHAR(200) NOT NULL,
                        distancia_km DOUBLE PRECISION,
                        tiempo_estimado_min INTEGER
                    )
                """))
                await conn.execute(text("""
                    CREATE TABLE tms_viaje (
                        id SERIAL PRIMARY KEY,
                        codigo VARCHAR(40) NOT NULL
                    )
                """))
                await conn.execute(text(
                    "INSERT INTO tms_ruta (id, nombre, origen, destino) "
                    "VALUES (10, 'Bogotá - Honda', 'Bogotá', 'Honda')"
                ))
                await asegurar_tablas_geocercas(conn)

            async with AsyncSession(eng) as db:
                await db.execute(text('SET search_path TO "empresa_gis_test", "ext_postgis"'))

                linea = {
                    "type": "LineString",
                    "coordinates": [
                        [-74.0721, 4.7110],
                        [-74.3545, 4.8143],
                        [-74.4730, 5.0127],
                        [-74.7358, 5.2086],
                    ],
                }
                v1 = await crear_trazado_borrador(
                    db,
                    ruta_id=10,
                    geojson_linea=linea,
                    distancia_m=None,
                    duracion_s=10800,
                    perfil_vehiculo={"peso_t": 35},
                    waypoints=[{"lat": 4.7110, "lng": -74.0721}, {"lat": 5.2086, "lng": -74.7358}],
                    ancho_defecto_m=150.0,
                    usuario_id=1,
                )
                assert v1["version"] == 1
                assert v1["estado"] == "BORRADOR"
                assert v1["distancia_m"] > 80_000
                assert v1["corredor"]["area_km2"] > 10
                assert v1["corredor"]["total_tramos"] >= 10

                # Verificar validez topológica en PostGIS
                valido = (await db.execute(text(
                    "SELECT ST_IsValid(poligono_corredor) FROM tms_geocerca_corredor WHERE trazado_id = :tid"
                ), {"tid": v1["id"]})).scalar_one()
                assert valido is True

                # Filtro por bbox
                tramos_bbox = await listar_tramos_bbox(
                    db, trazado_id=v1["id"], bbox=(-74.5, 4.7, -74.0, 5.05)
                )
                assert len(tramos_bbox) >= 1

                # Ensanchar tramo 1 a 600 m y añadir zona prohibida + parada autorizada
                v1_edit = await actualizar_corredor(
                    db,
                    trazado_id=v1["id"],
                    tramos=[{"secuencia": 1, "ancho_m": 600.0, "tipo_zona": "URBANO", "velocidad_max_kmh": 50}],
                    zonas=[
                        {"nombre": "Parada Villeta", "tipo": "PARADA_AUTORIZADA", "lat": 5.0127, "lng": -74.4730, "radio_m": 250, "permanencia_max_min": 45},
                        {"nombre": "Zona restringida", "tipo": "ZONA_PROHIBIDA", "lat": 4.90, "lng": -74.40, "radio_m": 300},
                    ],
                )
                assert v1_edit["corredor"]["area_km2"] > v1["corredor"]["area_km2"]
                assert len(v1_edit["corredor"]["zonas"]) == 2

                # Aprobar v1
                v1_aprob = await aprobar_trazado(db, trazado_id=v1["id"], usuario_id=1)
                assert v1_aprob["estado"] == "APROBADA"

                activo_id = (await db.execute(
                    text("SELECT trazado_activo_id FROM tms_ruta WHERE id = 10")
                )).scalar_one()
                assert activo_id == v1["id"]

                # No se puede editar un trazado ya APROBADO (inmutabilidad)
                with pytest.raises(ErrorGeocerca) as exc_inmut:
                    await actualizar_corredor(db, trazado_id=v1["id"], ancho_defecto_m=200)
                assert exc_inmut.value.status_code == 409

                # Duplicar a v2 borrador sin tocar v1 aprobada
                v2 = await duplicar_trazado(db, trazado_id=v1["id"], usuario_id=1)
                assert v2["version"] == 2
                assert v2["estado"] == "BORRADOR"
                assert len(v2["corredor"]["zonas"]) == 2

                versiones = await listar_trazados_ruta(db, 10)
                assert [v["version"] for v in versiones] == [2, 1]

                # Exportaciones GeoJSON y KML
                gj = await exportar_trazado_geojson(db, v1["id"])
                assert gj["type"] == "FeatureCollection"
                assert len(gj["features"]) == 4  # trazado + corredor + 2 zonas

                kml = await exportar_trazado_kml(db, v1["id"])
                assert "<kml" in kml and "Bogotá - Honda" in kml

                await db.commit()
        finally:
            await eng.dispose()

    asyncio.run(_run())
