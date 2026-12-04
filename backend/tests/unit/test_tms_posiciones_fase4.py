"""Pruebas de Fase 4: ingesta genérica GPS, deduplicación y tokens de dispositivo."""
from __future__ import annotations

import asyncio
import os
from datetime import datetime, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.tms_geocercas_service import asegurar_srid_9377, asegurar_tablas_geocercas
from app.core.tms_posiciones_service import (
    asegurar_tablas_posiciones,
    ingestar_posiciones,
    validar_dispositivo_payload,
)

POSTGIS_URL = os.getenv("POSTGIS_TEST_URL", "")


@pytest.mark.skipif(not POSTGIS_URL, reason="Requiere POSTGIS_TEST_URL apuntando a PostGIS 16")
def test_ingesta_posiciones_deduplicacion_y_dispositivo_revocado():
    async def _run():
        eng = create_async_engine(POSTGIS_URL)
        try:
            async with eng.begin() as conn:
                await asegurar_srid_9377(conn, "ext_postgis")
                await conn.execute(text("DROP SCHEMA IF EXISTS empresa_gps_test CASCADE"))
                await conn.execute(text("CREATE SCHEMA empresa_gps_test"))
                await conn.execute(text('SET search_path TO "empresa_gps_test", "ext_postgis"'))
                await conn.execute(text("CREATE TABLE usuarios (id SERIAL PRIMARY KEY)"))
                await conn.execute(text("CREATE TABLE tms_vehiculo (id SERIAL PRIMARY KEY, placa VARCHAR(20))"))
                await conn.execute(text("INSERT INTO tms_vehiculo (id, placa) VALUES (1, 'ABC123')"))
                await conn.execute(text("""
                    CREATE TABLE tms_ruta (
                        id SERIAL PRIMARY KEY, nombre VARCHAR(200), origen VARCHAR(200), destino VARCHAR(200)
                    )
                """))
                await conn.execute(text("""
                    CREATE TABLE tms_viaje (
                        id SERIAL PRIMARY KEY, codigo VARCHAR(40), vehiculo_id INTEGER,
                        estado VARCHAR(30), fecha_real_cargue TIMESTAMPTZ,
                        created_at TIMESTAMPTZ DEFAULT now(), deleted_at TIMESTAMPTZ
                    )
                """))
                await asegurar_tablas_geocercas(conn)
                await asegurar_tablas_posiciones(conn)

                await conn.execute(text(
                    "INSERT INTO tms_viaje (id, codigo, vehiculo_id, estado, ruta_trazado_id) "
                    "VALUES (50, 'VJ-2026-000050', 1, 'EN_TRANSITO', 99)"
                ))
                await conn.execute(text(
                    "INSERT INTO tms_dispositivo_gps (id, identificador, nombre, vehiculo_id, token_version) "
                    "VALUES (7, 'IMEI-999001', 'Satrack Camión 1', 1, 2)"
                ))

            async with AsyncSession(eng) as db:
                await db.execute(text('SET search_path TO "empresa_gps_test", "ext_postgis"'))

                # Validación de dispositivo (versión correcta vs vieja)
                disp_ok = await validar_dispositivo_payload(db, {"dispositivo_id": 7, "tv": 2})
                assert disp_ok is not None and disp_ok["vehiculo_id"] == 1
                assert await validar_dispositivo_payload(db, {"dispositivo_id": 7, "tv": 1}) is None

                ts1 = datetime(2026, 12, 4, 10, 0, 0, tzinfo=timezone.utc)
                ts2 = datetime(2026, 12, 4, 10, 1, 0, tzinfo=timezone.utc)

                # Ingesta en lote con un duplicado exacto
                res = await ingestar_posiciones(
                    db,
                    [
                        {"lat": 4.711, "lng": -74.0721, "velocidad_kmh": 60, "accuracy": 12, "timestamp_dispositivo": ts1},
                        {"lat": 4.711, "lng": -74.0721, "velocidad_kmh": 60, "accuracy": 12, "timestamp_dispositivo": ts1},
                        {"lat": 4.720, "lng": -74.0800, "velocidad_kmh": 65, "accuracy": 10, "timestamp_dispositivo": ts2},
                    ],
                    dispositivo=disp_ok,
                    fuente="DISPOSITIVO",
                )
                assert res["recibidas"] == 3
                assert res["insertadas"] == 2
                assert res["duplicadas"] == 1
                assert res["encoladas"] == 2

                pendientes = (await db.execute(
                    text("SELECT count(*) FROM tms_cola_cumplimiento WHERE viaje_id = 50 AND estado = 'PENDIENTE'")
                )).scalar_one()
                assert pendientes == 2

                # Revocar dispositivo -> ya no pasa validación
                await db.execute(text("UPDATE tms_dispositivo_gps SET revocado_en = now() WHERE id = 7"))
                assert await validar_dispositivo_payload(db, {"dispositivo_id": 7, "tv": 2}) is None

                await db.commit()
        finally:
            await eng.dispose()

    asyncio.run(_run())
