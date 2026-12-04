"""Pruebas de Fase 3 (TMS Profundidad): Modelo SQL agrupado del Tablero Interactivo."""
from __future__ import annotations

import asyncio
import os

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.api.v1.endpoints.tms_dashboard_modelo import obtener_modelo_dashboard_tms

POSTGIS_URL = os.getenv("POSTGIS_TEST_URL", "")
MOCK_USER = {"id": 1, "username": "torre"}


@pytest.mark.skipif(not POSTGIS_URL, reason="Requiere POSTGIS_TEST_URL apuntando a PostgreSQL 16")
def test_modelo_dashboard_tms_hechos_dimensiones_y_comparacion():
    async def _run():
        eng = create_async_engine(POSTGIS_URL)
        try:
            async with eng.begin() as conn:
                await conn.execute(text("DROP SCHEMA IF EXISTS empresa_tms_dash_test CASCADE"))
                await conn.execute(text("CREATE SCHEMA empresa_tms_dash_test"))
                await conn.execute(text('SET search_path TO "empresa_tms_dash_test"'))

                await conn.execute(text("CREATE TABLE tms_vehiculo (id SERIAL PRIMARY KEY, placa VARCHAR(20), deleted_at TIMESTAMPTZ)"))
                await conn.execute(text("CREATE TABLE tms_ruta (id SERIAL PRIMARY KEY, nombre VARCHAR(150))"))
                await conn.execute(text("CREATE TABLE generadores_carga (id SERIAL PRIMARY KEY, razon_social VARCHAR(150))"))
                await conn.execute(text("CREATE TABLE hcm_colaborador (id SERIAL PRIMARY KEY, nombres VARCHAR(80), apellidos VARCHAR(80))"))
                await conn.execute(text("CREATE TABLE hcm_conductor (id SERIAL PRIMARY KEY, colaborador_id INT)"))
                await conn.execute(text("CREATE TABLE tms_zona (id SERIAL PRIMARY KEY, nombre VARCHAR(80), ciudades TEXT, activo BOOLEAN DEFAULT true)"))
                await conn.execute(text("""
                    CREATE TABLE tms_viaje (
                        id SERIAL PRIMARY KEY, codigo VARCHAR(40), estado VARCHAR(30),
                        tipo_servicio VARCHAR(30) DEFAULT 'NACIONAL',
                        vehiculo_id INT, conductor_hcm_id INT, ruta_id INT, generador_id INT,
                        origen_ciudad VARCHAR(100), destino_ciudad VARCHAR(100),
                        distancia_km DOUBLE PRECISION, peso_kg DOUBLE PRECISION, valor_flete DOUBLE PRECISION,
                        fecha_programada_entrega TIMESTAMPTZ, fecha_real_entrega TIMESTAMPTZ,
                        otif_on_time BOOLEAN, otif_in_full BOOLEAN, otif_motivo VARCHAR(200),
                        created_at TIMESTAMPTZ DEFAULT now(), deleted_at TIMESTAMPTZ
                    )
                """))
                await conn.execute(text("CREATE TABLE tms_costo_viaje (id SERIAL PRIMARY KEY, viaje_id INT, total_costos DOUBLE PRECISION)"))
                await conn.execute(text("""
                    CREATE TABLE tms_alerta (
                        id SERIAL PRIMARY KEY, tipo VARCHAR(40), nivel VARCHAR(20), estado VARCHAR(30),
                        viaje_id INT, fecha_alerta TIMESTAMPTZ DEFAULT now(),
                        reconocida_en TIMESTAMPTZ, cerrada_en TIMESTAMPTZ
                    )
                """))

                await conn.execute(text("INSERT INTO tms_vehiculo (id, placa) VALUES (1, 'WLP-842'), (2, 'KTR-215')"))
                await conn.execute(text("INSERT INTO tms_ruta (id, nombre) VALUES (1, 'Funza - Barranquilla')"))
                await conn.execute(text("INSERT INTO generadores_carga (id, razon_social) VALUES (1, 'Alimentos Norte')"))
                await conn.execute(text("INSERT INTO hcm_colaborador (id, nombres, apellidos) VALUES (1, 'Carlos', 'Mendoza')"))
                await conn.execute(text("INSERT INTO hcm_conductor (id, colaborador_id) VALUES (1, 1)"))
                await conn.execute(text("INSERT INTO tms_zona (nombre, ciudades) VALUES ('Costa Caribe', 'Barranquilla,Cartagena')"))

                # Viaje actual (retrasado, con costo y desvío) + viaje en periodo anterior
                await conn.execute(text("""
                    INSERT INTO tms_viaje (
                        id, codigo, estado, vehiculo_id, conductor_hcm_id, ruta_id, generador_id,
                        origen_ciudad, destino_ciudad, distancia_km, peso_kg, valor_flete,
                        fecha_programada_entrega, fecha_real_entrega, otif_on_time, otif_in_full, otif_motivo, created_at
                    ) VALUES
                    (1, 'VJ-001', 'ENTREGADO', 1, 1, 1, 1, 'Funza', 'Barranquilla', 980, 18000, 4800000,
                     now() - interval '3 hours', now() - interval '2 hours', false, true, 'Congestión vial', now() - interval '2 days'),
                    (2, 'VJ-002', 'ENTREGADO', 1, 1, 1, 1, 'Funza', 'Barranquilla', 980, 0, 2000000,
                     now() - interval '40 days', now() - interval '40 days', true, true, NULL, now() - interval '40 days')
                """))
                await conn.execute(text("INSERT INTO tms_costo_viaje (viaje_id, total_costos) VALUES (1, 1960000), (2, 1470000)"))
                await conn.execute(text("""
                    INSERT INTO tms_alerta (tipo, nivel, estado, viaje_id, fecha_alerta, reconocida_en, cerrada_en)
                    VALUES ('DESVIO_RUTA', 'ALTA', 'CERRADA', 1, now() - interval '2 days',
                            now() - interval '2 days' + interval '15 minutes',
                            now() - interval '2 days' + interval '45 minutes')
                """))

            async with AsyncSession(eng, expire_on_commit=False) as db:
                await db.execute(text('SET search_path TO "empresa_tms_dash_test"'))
                modelo = await obtener_modelo_dashboard_tms(periodo="30d", desde=None, hasta=None, db=db, current_user=MOCK_USER)

                assert modelo["flota"]["vehiculos_totales"] == 2
                assert modelo["flota"]["vehiculos_usados"] == 1
                assert modelo["flota"]["utilizacion_pct"] == 50.0
                assert len(modelo["viajes"]["filas"]) == 1
                assert modelo["periodo_anterior"]["viajes"] == 1
                assert modelo["periodo_anterior"]["otif_pct"] == 100.0
                assert len(modelo["otif_causas"]["filas"]) == 1
                assert len(modelo["alertas"]["filas"]) == 1
                assert len(modelo["viajes_lista"]) == 1
                assert modelo["viajes_lista"][0]["zona"] == "Costa Caribe"
                assert modelo["viajes_lista"][0]["desvios"] == 1
        finally:
            async with eng.begin() as conn:
                await conn.execute(text("DROP SCHEMA IF EXISTS empresa_tms_dash_test CASCADE"))
            await eng.dispose()

    asyncio.run(_run())
