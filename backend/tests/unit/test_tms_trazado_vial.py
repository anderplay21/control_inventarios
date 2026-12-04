"""Pruebas completas de trazado vial por carretera, caché, ETA y ligado masivo."""
from __future__ import annotations

import asyncio
import json
import os
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.database import marcar_postgis_disponible, postgis_disponible
from app.core.tms_geocercas_service import (
    aprobar_trazado,
    asegurar_srid_9377,
    asegurar_tablas_geocercas,
    crear_trazado_borrador,
)
from app.core.tms_posiciones_service import asegurar_tablas_posiciones
from app.core.tms_trazado_vial import (
    asegurar_tablas_trazado_vial,
    ligar_rutas_viajes_en_curso,
    obtener_ruta_restante_viaje,
    obtener_trazado_vial_viaje,
    resolver_coordenadas_ciudad,
)

POSTGIS_URL = os.getenv("POSTGIS_TEST_URL", "")


def _codificar_polyline6(coords_lng_lat: list[list[float]]) -> str:
    out: list[str] = []
    prev_lat = 0
    prev_lng = 0
    for lng, lat in coords_lng_lat:
        ilat = int(round(lat * 1e6))
        ilng = int(round(lng * 1e6))
        for diff in (ilat - prev_lat, ilng - prev_lng):
            v = ~(diff << 1) if diff < 0 else (diff << 1)
            while v >= 0x20:
                out.append(chr((0x20 | (v & 0x1F)) + 63))
                v >>= 5
            out.append(chr(v + 63))
        prev_lat, prev_lng = ilat, ilng
    return "".join(out)


def test_resolver_coordenadas_divipola_funza_barranquilla():
    funza = resolver_coordenadas_ciudad("Funza")
    bq = resolver_coordenadas_ciudad("Barranquilla, Atlántico")
    inex = resolver_coordenadas_ciudad("Atlántida Imaginaria")
    assert funza is not None and abs(funza[0] - 4.7164) < 0.05
    assert bq is not None and abs(bq[0] - 10.9685) < 0.05
    assert inex is None


@pytest.mark.skipif(not POSTGIS_URL, reason="Requiere POSTGIS_TEST_URL apuntando a PostGIS 16")
def test_escenarios_completos_trazado_vial_postgis():
    """Valida todos los escenarios requeridos sobre PostGIS 16 real + mock/real Valhalla."""

    # Ruta carretera Funza -> Honda -> Bosconia -> Barranquilla (~1.012 km)
    coords_funza_bq = [
        [-74.2120, 4.7164],
        [-74.7358, 5.2086],
        [-74.5885, 5.9756],
        [-73.6166, 8.3084],
        [-73.8861, 9.9768],
        [-74.7813, 10.9685],
    ]
    shape_funza_bq = _codificar_polyline6(coords_funza_bq)
    shape_restante = _codificar_polyline6(coords_funza_bq[3:])
    llamadas_valhalla = {"count": 0}

    def handler_valhalla(request: httpx.Request) -> httpx.Response:
        llamadas_valhalla["count"] += 1
        body = json.loads(request.content.decode())
        locs = body.get("locations") or []
        # Si parte desde la mitad (Bosconia/Aguachica aprox), responde tramo restante
        if locs and float(locs[0]["lat"]) > 7.0:
            return httpx.Response(200, json={
                "trip": {
                    "summary": {"length": 490.0, "time": 28800, "has_toll": True},
                    "legs": [{"shape": shape_restante, "summary": {"length": 490.0, "time": 28800}}],
                }
            })
        return httpx.Response(200, json={
            "trip": {
                "summary": {"length": 1012.5, "time": 61200, "has_toll": True},
                "legs": [{"shape": shape_funza_bq, "summary": {"length": 1012.5, "time": 61200}}],
            }
        })

    async def _run():
        eng = create_async_engine(POSTGIS_URL)
        prev_pg = postgis_disponible()
        marcar_postgis_disponible(True, esquema="ext_postgis")
        try:
            async with eng.begin() as conn:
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

                await conn.execute(text("DROP SCHEMA IF EXISTS empresa_vial_test CASCADE"))
                await conn.execute(text("CREATE SCHEMA empresa_vial_test"))
                await conn.execute(text('SET search_path TO "empresa_vial_test", "ext_postgis"'))

                await conn.execute(text("CREATE TABLE usuarios (id SERIAL PRIMARY KEY)"))
                await conn.execute(text("INSERT INTO usuarios (id) VALUES (1)"))
                await conn.execute(text("""
                    CREATE TABLE tms_vehiculo (
                        id SERIAL PRIMARY KEY, placa VARCHAR(20),
                        num_ejes INTEGER, peso_bruto_kg DOUBLE PRECISION,
                        caja_alto_m DOUBLE PRECISION, caja_ancho_m DOUBLE PRECISION, caja_largo_m DOUBLE PRECISION
                    )
                """))
                await conn.execute(text(
                    "INSERT INTO tms_vehiculo (id, placa, num_ejes, peso_bruto_kg, caja_alto_m) "
                    "VALUES (1, 'TRK777', 3, 28000, 4.0)"
                ))
                await conn.execute(text("""
                    CREATE TABLE tms_ruta (
                        id SERIAL PRIMARY KEY, nombre VARCHAR(200), codigo VARCHAR(30),
                        origen VARCHAR(200), destino VARCHAR(200),
                        distancia_km DOUBLE PRECISION, tiempo_estimado_min INTEGER,
                        activo BOOLEAN NOT NULL DEFAULT true
                    )
                """))
                await conn.execute(text("""
                    CREATE TABLE tms_viaje (
                        id SERIAL PRIMARY KEY, codigo VARCHAR(40), vehiculo_id INTEGER,
                        estado VARCHAR(30), origen_ciudad VARCHAR(200), destino_ciudad VARCHAR(200),
                        origen_lat DOUBLE PRECISION, origen_lng DOUBLE PRECISION,
                        destino_lat DOUBLE PRECISION, destino_lng DOUBLE PRECISION,
                        fecha_real_cargue TIMESTAMPTZ,
                        created_at TIMESTAMPTZ DEFAULT now(), deleted_at TIMESTAMPTZ
                    )
                """))
                await conn.execute(text("""
                    CREATE TABLE tms_parada (
                        id SERIAL PRIMARY KEY, viaje_id INTEGER REFERENCES tms_viaje(id),
                        secuencia INTEGER, tipo VARCHAR(30), ciudad VARCHAR(200),
                        lat DOUBLE PRECISION, lng DOUBLE PRECISION, estado VARCHAR(30) DEFAULT 'PENDIENTE'
                    )
                """))
                await conn.execute(text("""
                    CREATE TABLE tms_evento (
                        id SERIAL PRIMARY KEY, viaje_id INTEGER REFERENCES tms_viaje(id),
                        tipo_evento VARCHAR(40), lat DOUBLE PRECISION, lng DOUBLE PRECISION,
                        velocidad_kmh DOUBLE PRECISION, timestamp TIMESTAMPTZ DEFAULT now()
                    )
                """))
                await asegurar_tablas_geocercas(conn)
                await asegurar_tablas_posiciones(conn)
                await asegurar_tablas_trazado_vial(conn, con_postgis=True)

            async with AsyncSession(eng) as db:
                await db.execute(text('SET search_path TO "empresa_vial_test", "ext_postgis"'))
                async with httpx.AsyncClient(transport=httpx.MockTransport(handler_valhalla)) as client:
                    # 1. Viaje sin ruta ni coordenadas (solo ciudades Funza -> Barranquilla) -> DIVIPOLA + REFERENCIAL
                    await db.execute(text("""
                        INSERT INTO tms_viaje (id, codigo, vehiculo_id, estado, origen_ciudad, destino_ciudad)
                        VALUES (1, 'VJ-FUN-BQ', 1, 'EN_TRANSITO', 'Funza', 'Barranquilla')
                    """))
                    # Posición a mitad de la carretera (Aguachica aprox)
                    await db.execute(text("""
                        INSERT INTO tms_evento (viaje_id, tipo_evento, lat, lng, velocidad_kmh, timestamp)
                        VALUES (1, 'ACTUALIZACION_GPS', 8.3084, -73.6166, 62, now())
                    """))

                    r1 = await obtener_trazado_vial_viaje(
                        db, 1, incluir_restante=True, valhalla_url="http://valhalla.test:8002", client=client
                    )
                    assert r1["tipo"] == "REFERENCIAL"
                    assert r1["desde_cache"] is False
                    assert r1["distancia_m"] > 950_000  # ~1.012 km por carretera, no ~700 en recta
                    assert r1["corredor_geojson"] is None
                    assert r1["avance"] is not None
                    assert 0.35 <= r1["avance"]["fraccion"] <= 0.65  # ~mitad de la ruta
                    assert r1["restante"] is not None and r1["restante"]["duracion_s"] == 28800

                    # 2. Caché: segunda llamada NO llama a Valhalla
                    llamadas_antes = llamadas_valhalla["count"]
                    r1_cache = await obtener_trazado_vial_viaje(
                        db, 1, incluir_restante=False, valhalla_url="http://valhalla.test:8002", client=client
                    )
                    assert r1_cache["desde_cache"] is True
                    assert llamadas_valhalla["count"] == llamadas_antes

                    # Agregar una parada cambia la huella y recalcula
                    await db.execute(text("""
                        INSERT INTO tms_parada (viaje_id, secuencia, tipo, ciudad, lat, lng)
                        VALUES (1, 2, 'PARADA_INTERMEDIA', 'Honda', 5.2086, -74.7358)
                    """))
                    r1_recalc = await obtener_trazado_vial_viaje(
                        db, 1, incluir_restante=False, valhalla_url="http://valhalla.test:8002", client=client
                    )
                    assert r1_recalc["desde_cache"] is False
                    assert llamadas_valhalla["count"] == llamadas_antes + 1

                    # 3. Caché de ruta restante: tras añadir parada se recalcula una vez,
                    # luego < 2 km y < 10 min usa caché, y > 10 min vuelve a recalcular
                    t_base = datetime.now(timezone.utc)
                    rest_prim = await obtener_ruta_restante_viaje(
                        db, 1, valhalla_url="http://valhalla.test:8002", client=client, ahora=t_base
                    )
                    assert rest_prim is not None and rest_prim["desde_cache"] is False
                    rest_cache = await obtener_ruta_restante_viaje(
                        db, 1, valhalla_url="http://valhalla.test:8002", client=client, ahora=t_base + timedelta(minutes=2)
                    )
                    assert rest_cache is not None and rest_cache["desde_cache"] is True
                    rest_exp = await obtener_ruta_restante_viaje(
                        db, 1, valhalla_url="http://valhalla.test:8002", client=client, ahora=t_base + timedelta(minutes=15)
                    )
                    assert rest_exp is not None and rest_exp["desde_cache"] is False

                    # 4. Valhalla apagado -> LINEA_RECTA con motivo claro, sin 500
                    await db.execute(text("""
                        INSERT INTO tms_viaje (id, codigo, vehiculo_id, estado, origen_ciudad, destino_ciudad)
                        VALUES (2, 'VJ-SIN-VAL', 1, 'EN_TRANSITO', 'Bogotá', 'Medellín')
                    """))
                    r_off = await obtener_trazado_vial_viaje(db, 2, incluir_restante=False, valhalla_url="")
                    assert r_off["tipo"] == "LINEA_RECTA"
                    assert r_off["motivo"] and "VALHALLA_URL" in r_off["motivo"]

                    # 5. Ciudad desconocida sin coordenadas -> LINEA_RECTA con motivo claro
                    await db.execute(text("""
                        INSERT INTO tms_viaje (id, codigo, vehiculo_id, estado, origen_ciudad, destino_ciudad)
                        VALUES (3, 'VJ-DESC', 1, 'EN_TRANSITO', 'Ciudad Inventada', 'Medellín')
                    """))
                    r_desc = await obtener_trazado_vial_viaje(
                        db, 3, incluir_restante=False, valhalla_url="http://valhalla.test:8002", client=client
                    )
                    assert r_desc["tipo"] == "LINEA_RECTA"
                    assert "DIVIPOLA" in (r_desc["motivo"] or "")

                    # 6. Ruta aprobada en catálogo -> AUTORIZADA (ligada) y AUTORIZADA_SUGERIDA (sin ligar)
                    await db.execute(text("""
                        INSERT INTO tms_ruta (id, nombre, codigo, origen, destino)
                        VALUES (10, 'Bogotá - Medellín Oficial', 'RT-BM-1', 'Bogotá, D.C.', 'Medellín')
                    """))
                    tr = await crear_trazado_borrador(
                        db,
                        ruta_id=10,
                        geojson_linea={"type": "LineString", "coordinates": [[-74.0721, 4.7110], [-74.7358, 5.2086], [-75.5812, 6.2442]]},
                        distancia_m=420_000,
                        duracion_s=28800,
                        perfil_vehiculo={},
                        waypoints=[],
                        ancho_defecto_m=150.0,
                        usuario_id=1,
                    )
                    await aprobar_trazado(db, trazado_id=tr["id"], usuario_id=1)

                    # Viaje 2 (Bogotá -> Medellín sin ruta_id) ahora recibe AUTORIZADA_SUGERIDA sin modificarse
                    r_sug = await obtener_trazado_vial_viaje(
                        db, 2, incluir_restante=False, valhalla_url="http://valhalla.test:8002", client=client
                    )
                    assert r_sug["tipo"] == "AUTORIZADA_SUGERIDA"
                    assert r_sug["ruta_id"] == 10
                    assert r_sug["corredor_geojson"] is not None

                    # Simulación de ligar-rutas propone ligar viaje 2 sin tocarlo
                    sim = await ligar_rutas_viajes_en_curso(db, aplicar=False)
                    assert sim["simulacion"] is True
                    assert any(p["viaje_id"] == 2 and p["ruta_id"] == 10 for p in sim["propuestos"])
                    rid_antes = (await db.execute(text("SELECT ruta_id FROM tms_viaje WHERE id = 2"))).scalar_one()
                    assert rid_antes is None

                    # Aplicar=True liga el viaje 2 -> ahora devuelve AUTORIZADA
                    apl = await ligar_rutas_viajes_en_curso(db, aplicar=True)
                    assert apl["aplicado"] is True
                    r_aut = await obtener_trazado_vial_viaje(
                        db, 2, incluir_restante=False, valhalla_url="http://valhalla.test:8002", client=client
                    )
                    assert r_aut["tipo"] == "AUTORIZADA"
                    assert r_aut["corredor_geojson"] is not None

                await db.commit()
        finally:
            marcar_postgis_disponible(prev_pg)
            await eng.dispose()

    asyncio.run(_run())
