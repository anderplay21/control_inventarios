"""Pruebas de Fase 4 (TMS Profundidad): Torre de Control operable (orden por riesgo, novedades, carga operadores, bitácora)."""
from __future__ import annotations

import asyncio
import os

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.api.v1.endpoints.tms_torre import (
    NovedadTorreBody,
    TipoNovedadBody,
    asegurar_esquema_tms_torre,
    crear_tipo_novedad,
    listar_tipos_novedad,
    obtener_estado_torre_control,
    registrar_novedad_torre,
)

POSTGIS_URL = os.getenv("POSTGIS_TEST_URL", "")
MOCK_USER = {"id": 1, "username": "torre", "nombre_completo": "Operador Torre"}


@pytest.mark.skipif(not POSTGIS_URL, reason="Requiere POSTGIS_TEST_URL apuntando a PostgreSQL 16")
def test_torre_control_orden_riesgo_novedad_y_carga_operadores():
    async def _run():
        eng = create_async_engine(POSTGIS_URL)
        try:
            async with eng.begin() as conn:
                await conn.execute(text("DROP SCHEMA IF EXISTS empresa_tms_torre_test CASCADE"))
                await conn.execute(text("CREATE SCHEMA empresa_tms_torre_test"))
                await conn.execute(text('SET search_path TO "empresa_tms_torre_test"'))

                await conn.execute(text("CREATE TABLE usuarios (id SERIAL PRIMARY KEY, nombre_completo VARCHAR(150))"))
                await conn.execute(text("INSERT INTO usuarios (id, nombre_completo) VALUES (1, 'Operador Torre')"))
                await conn.execute(text("CREATE TABLE tms_vehiculo (id SERIAL PRIMARY KEY, placa VARCHAR(20))"))
                await conn.execute(text("CREATE TABLE hcm_colaborador (id SERIAL PRIMARY KEY, nombres VARCHAR(80), apellidos VARCHAR(80))"))
                await conn.execute(text("CREATE TABLE hcm_conductor (id SERIAL PRIMARY KEY, colaborador_id INT)"))
                await conn.execute(text("""
                    CREATE TABLE tms_viaje (
                        id SERIAL PRIMARY KEY, codigo VARCHAR(40), estado VARCHAR(30),
                        vehiculo_id INT, conductor_hcm_id INT, ruta_trazado_id INT,
                        origen_ciudad VARCHAR(100), destino_ciudad VARCHAR(100),
                        fecha_programada_entrega TIMESTAMPTZ, fecha_real_cargue TIMESTAMPTZ,
                        deleted_at TIMESTAMPTZ
                    )
                """))
                await conn.execute(text("""
                    CREATE TABLE tms_evento (
                        id SERIAL PRIMARY KEY, viaje_id INT, tipo_evento VARCHAR(40),
                        descripcion TEXT, latitud DOUBLE PRECISION, longitud DOUBLE PRECISION,
                        velocidad_kmh DOUBLE PRECISION, timestamp TIMESTAMPTZ DEFAULT now(),
                        created_at TIMESTAMPTZ DEFAULT now(), updated_at TIMESTAMPTZ DEFAULT now()
                    )
                """))
                await conn.execute(text("""
                    CREATE TABLE tms_alerta (
                        id SERIAL PRIMARY KEY, tipo VARCHAR(40), nivel VARCHAR(20), estado VARCHAR(30) DEFAULT 'NUEVA',
                        mensaje TEXT, viaje_id INT, vehiculo_id INT, responsable_id INT,
                        vence_sla_en TIMESTAMPTZ, fecha_alerta TIMESTAMPTZ DEFAULT now()
                    )
                """))
                await conn.execute(text("""
                    CREATE TABLE tms_viaje_historial (
                        id SERIAL PRIMARY KEY, viaje_id INT, evento VARCHAR(50),
                        detalle TEXT, usuario_id INT,
                        created_at TIMESTAMPTZ DEFAULT now(), updated_at TIMESTAMPTZ DEFAULT now()
                    )
                """))

                await asegurar_esquema_tms_torre(conn)

                await conn.execute(text("INSERT INTO tms_vehiculo (id, placa) VALUES (1, 'WLP-842'), (2, 'KTR-215')"))
                await conn.execute(text("INSERT INTO hcm_colaborador (id, nombres, apellidos) VALUES (1, 'Carlos', 'Mendoza')"))
                await conn.execute(text("INSERT INTO hcm_conductor (id, colaborador_id) VALUES (1, 1)"))

                # Viaje 1 normal, Viaje 2 crítico (retrasado + alerta crítica + desvío + sin GPS)
                await conn.execute(text("""
                    INSERT INTO tms_viaje (id, codigo, estado, vehiculo_id, conductor_hcm_id, origen_ciudad, destino_ciudad, fecha_programada_entrega)
                    VALUES
                        (1, 'VJ-NORMAL', 'EN_TRANSITO', 1, 1, 'Funza', 'Medellín', now() + interval '5 hours'),
                        (2, 'VJ-CRITICO', 'EN_TRANSITO', 2, 1, 'Funza', 'Barranquilla', now() - interval '3 hours')
                """))
                await conn.execute(text("""
                    INSERT INTO tms_evento (viaje_id, tipo_evento, latitud, longitud, velocidad_kmh, timestamp)
                    VALUES
                        (1, 'POSICION_GPS', 5.5, -75.1, 65, now() - interval '3 minutes'),
                        (2, 'POSICION_GPS', 10.4, -74.9, 0, now() - interval '90 minutes')
                """))
                await conn.execute(text("""
                    INSERT INTO tms_alerta (tipo, nivel, estado, mensaje, viaje_id, vehiculo_id, responsable_id, vence_sla_en)
                    VALUES ('DESVIO_RUTA', 'CRITICA', 'NUEVA', 'Vehículo fuera de corredor', 2, 2, 1, now() - interval '10 minutes')
                """))

            async with AsyncSession(eng, expire_on_commit=False) as db:
                await db.execute(text('SET search_path TO "empresa_tms_torre_test"'))

                tipos = await listar_tipos_novedad(db=db, current_user=MOCK_USER)
                assert len(tipos) >= 8

                nuevo = await crear_tipo_novedad(TipoNovedadBody(codigo="PARO_VIAL", nombre="Paro vial", severidad="CRITICA"), db=db, current_user=MOCK_USER)
                assert nuevo["codigo"] == "PARO_VIAL"

                estado = await obtener_estado_torre_control(db=db, current_user=MOCK_USER)
                assert estado["resumen"]["total_en_curso"] == 2
                # Ordenado por riesgo: VJ-CRITICO primero!
                assert estado["viajes"][0]["codigo"] == "VJ-CRITICO"
                assert estado["viajes"][0]["semaforo"] == "CRITICO"
                assert estado["viajes"][0]["cumplimiento_ruta"] == "DESVIADO"
                assert estado["viajes"][1]["codigo"] == "VJ-NORMAL"
                assert estado["carga_operadores"][0]["operador"] == "Operador Torre"

                # Registrar novedad rápida y verificar que aparece en bitácora
                res_nov = await registrar_novedad_torre(2, NovedadTorreBody(tipo_codigo="PARO_VIAL", descripcion="Bloqueo en km 42"), db=db, current_user=MOCK_USER)
                assert res_nov["ok"] is True

                estado2 = await obtener_estado_torre_control(db=db, current_user=MOCK_USER)
                assert any(b["evento"] == "NOVEDAD" and "Bloqueo en km 42" in (b["detalle"] or "") for b in estado2["bitacora"])
        finally:
            async with eng.begin() as conn:
                await conn.execute(text("DROP SCHEMA IF EXISTS empresa_tms_torre_test CASCADE"))
            await eng.dispose()

    asyncio.run(_run())
