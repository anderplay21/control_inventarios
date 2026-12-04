"""Pruebas de Fase 1 (TMS Profundidad): Centro de alertas, reglas SQL, dedup, cierre, escalamiento y horario."""
from __future__ import annotations

import asyncio
import os
import time
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.tms_alertas_motor import (
    asegurar_tablas_centro_alertas,
    dentro_de_horario,
    evaluar_regla_sql,
    evaluar_todas_las_reglas_esquema,
    procesar_escalamientos,
)

POSTGIS_URL = os.getenv("POSTGIS_TEST_URL", "")


def test_horario_regla_colombia():
    # 2026-12-04 es viernes (weekday == 4). 15:00 UTC == 10:00 Colombia (UTC-5)
    viernes_10am = datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)
    assert dentro_de_horario({}, viernes_10am) is True
    assert dentro_de_horario({"dias": [4], "hora_inicio": "08:00", "hora_fin": "18:00"}, viernes_10am) is True
    assert dentro_de_horario({"dias": [0, 1], "hora_inicio": "08:00", "hora_fin": "18:00"}, viernes_10am) is False
    assert dentro_de_horario({"dias": [4], "hora_inicio": "14:00", "hora_fin": "18:00"}, viernes_10am) is False
    # Horario nocturno que cruza medianoche
    assert dentro_de_horario({"hora_inicio": "22:00", "hora_fin": "06:00"}, viernes_10am) is False
    madrugada_3am = datetime(2026, 12, 4, 8, 0, tzinfo=timezone.utc)
    assert dentro_de_horario({"hora_inicio": "22:00", "hora_fin": "06:00"}, madrugada_3am) is True


@pytest.mark.skipif(not POSTGIS_URL, reason="Requiere POSTGIS_TEST_URL apuntando a PostgreSQL/PostGIS 16")
def test_motor_alertas_todos_los_tipos_dedup_cierre_escalamiento_y_simulacion():
    async def _run():
        eng = create_async_engine(POSTGIS_URL)
        try:
            async with eng.begin() as conn:
                await conn.execute(text("DROP SCHEMA IF EXISTS empresa_alertas_test CASCADE"))
                await conn.execute(text("CREATE SCHEMA empresa_alertas_test"))
                await conn.execute(text('SET search_path TO "empresa_alertas_test"'))

                await conn.execute(text("CREATE TABLE usuarios (id SERIAL PRIMARY KEY, nombre_completo VARCHAR(150))"))
                await conn.execute(text("INSERT INTO usuarios (id, nombre_completo) VALUES (1, 'Operador Torre')"))

                await conn.execute(text("""
                    CREATE TYPE tms_tipo_alerta_enum AS ENUM (
                        'VENCIMIENTO_DOCUMENTO','RETRASO_VIAJE','SIN_GPS',
                        'VELOCIDAD_EXCESIVA','DESVIO_RUTA','CONDUCTOR_SIN_DESCANSO',
                        'VEHICULO_FUERA_SERVICIO'
                    )
                """))
                await conn.execute(text("CREATE TYPE tms_nivel_alerta_enum AS ENUM ('CRITICA','ALTA','MEDIA','BAJA','INFO')"))
                await conn.execute(text("""
                    CREATE TABLE tms_vehiculo (id SERIAL PRIMARY KEY, placa VARCHAR(20), estado VARCHAR(30) DEFAULT 'DISPONIBLE')
                """))
                await conn.execute(text("""
                    CREATE TABLE hcm_conductor (
                        id SERIAL PRIMARY KEY, num_licencia VARCHAR(50),
                        fecha_vencimiento_licencia DATE, activo BOOLEAN DEFAULT true
                    )
                """))
                await conn.execute(text("""
                    CREATE TABLE tms_viaje (
                        id SERIAL PRIMARY KEY, codigo VARCHAR(40), vehiculo_id INTEGER,
                        conductor_hcm_id INTEGER, estado VARCHAR(30),
                        fecha_programada_entrega TIMESTAMPTZ, fecha_real_cargue TIMESTAMPTZ,
                        fecha_real_entrega TIMESTAMPTZ,
                        created_at TIMESTAMPTZ DEFAULT now(), updated_at TIMESTAMPTZ DEFAULT now(),
                        deleted_at TIMESTAMPTZ
                    )
                """))
                await conn.execute(text("""
                    CREATE TABLE tms_evento (
                        id SERIAL PRIMARY KEY, viaje_id INTEGER, tipo_evento VARCHAR(40),
                        velocidad_kmh DOUBLE PRECISION, timestamp TIMESTAMPTZ DEFAULT now()
                    )
                """))
                await conn.execute(text("""
                    CREATE TABLE tms_documento (
                        id SERIAL PRIMARY KEY, viaje_id INTEGER, tipo_documento VARCHAR(40), estado VARCHAR(20) DEFAULT 'GENERADO'
                    )
                """))
                await conn.execute(text("CREATE TABLE tms_pod (id SERIAL PRIMARY KEY, viaje_id INTEGER)"))
                await conn.execute(text("""
                    CREATE TABLE tms_alerta (
                        id SERIAL PRIMARY KEY,
                        tipo tms_tipo_alerta_enum NOT NULL,
                        nivel tms_nivel_alerta_enum NOT NULL,
                        mensaje TEXT NOT NULL,
                        viaje_id INTEGER, vehiculo_id INTEGER, conductor_id INTEGER,
                        leida BOOLEAN NOT NULL DEFAULT false,
                        fecha_alerta TIMESTAMPTZ NOT NULL DEFAULT now()
                    )
                """))
                # Tablas de GA (EAM) para cruce VEHICULO_FUERA_SERVICIO por OT crítica
                await conn.execute(text("CREATE TABLE eam_activo (id SERIAL PRIMARY KEY, placa VARCHAR(20))"))
                await conn.execute(text("CREATE TABLE eam_orden_trabajo (id SERIAL PRIMARY KEY, activo_id INTEGER, estado VARCHAR(30), prioridad VARCHAR(20))"))

                await asegurar_tablas_centro_alertas(conn)

            async with AsyncSession(eng) as db:
                await db.execute(text('SET search_path TO "empresa_alertas_test"'))

                # Verificar que todas las plantillas nacen DESACTIVADAS
                activas_init = (await db.execute(text("SELECT count(*) FROM tms_regla_alerta WHERE activa = true"))).scalar_one()
                assert activas_init == 0

                ahora = datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)

                # Sembrar datos de prueba para cada regla
                await db.execute(text("INSERT INTO tms_vehiculo (id, placa, estado) VALUES (1, 'TRK100', 'EN_RUTA'), (2, 'TRK200', 'DISPONIBLE')"))
                await db.execute(text("INSERT INTO eam_activo (id, placa) VALUES (10, 'TRK200')"))
                await db.execute(text("INSERT INTO eam_orden_trabajo (id, activo_id, estado, prioridad) VALUES (100, 10, 'EN_PROGRESO', 'CRITICA')"))
                await db.execute(
                    text("INSERT INTO hcm_conductor (id, num_licencia, fecha_vencimiento_licencia, activo) VALUES (1, 'LIC-999', :fv, true)"),
                    {"fv": date(2026, 12, 10)},
                )
                # Viaje 1: EN_TRANSITO, retrasado 2h, sin GPS hace 90 min, sin docs, con 3 excesos de velocidad
                await db.execute(
                    text("""
                        INSERT INTO tms_viaje (id, codigo, vehiculo_id, conductor_hcm_id, estado,
                            fecha_programada_entrega, fecha_real_cargue, created_at)
                        VALUES (1, 'VJ-1', 1, 1, 'EN_TRANSITO', :fpe, :frc, :frc)
                    """),
                    {"fpe": ahora - timedelta(hours=2), "frc": ahora - timedelta(hours=4)},
                )
                for m in (2, 5):
                    await db.execute(
                        text("INSERT INTO tms_evento (viaje_id, tipo_evento, velocidad_kmh, timestamp) VALUES (1, 'ACTUALIZACION_GPS', 105, :ts)"),
                        {"ts": ahora - timedelta(minutes=m)},
                    )
                # Viaje 2: PROGRAMADO con vehículo TRK200 que tiene OT CRITICA en GA
                await db.execute(
                    text("INSERT INTO tms_viaje (id, codigo, vehiculo_id, estado) VALUES (2, 'VJ-GA', 2, 'PROGRAMADO')")
                )
                # Viaje 3: ENTREGADO hace 48h sin POD
                await db.execute(
                    text("INSERT INTO tms_viaje (id, codigo, vehiculo_id, estado, fecha_real_entrega) VALUES (3, 'VJ-POD', 1, 'ENTREGADO', :fre)"),
                    {"fre": ahora - timedelta(hours=48)},
                )
                # Viaje 4: EN_TRANSITO sin ningún evento hace 2h -> SIN_GPS
                await db.execute(
                    text("INSERT INTO tms_viaje (id, codigo, vehiculo_id, estado, fecha_real_cargue) VALUES (4, 'VJ-NOGPS', 1, 'EN_TRANSITO', :frc)"),
                    {"frc": ahora - timedelta(hours=2)},
                )

                # Simulación 7 días sobre RETRASO_VIAJE (sin insertar alertas)
                r_ret = (await db.execute(
                    text("SELECT id, tipo, nombre, severidad, umbral, alcance, horario FROM tms_regla_alerta WHERE tipo = 'RETRASO_VIAJE'")
                )).first()
                sim = await evaluar_regla_sql(
                    db,
                    {"id": r_ret[0], "tipo": r_ret[1], "nombre": r_ret[2], "severidad": r_ret[3], "umbral": r_ret[4], "alcance": r_ret[5], "horario": r_ret[6]},
                    ahora=ahora, simular=True, dias_sim=7,
                )
                assert sim["total"] >= 1
                assert (await db.execute(text("SELECT count(*) FROM tms_alerta"))).scalar_one() == 0

                # Activar todas las reglas (excepto CONDUCTOR_SIN_DESCANSO) y ejecutar evaluación completa
                await db.execute(text("UPDATE tms_regla_alerta SET activa = true WHERE tipo <> 'CONDUCTOR_SIN_DESCANSO'"))
                t0 = time.perf_counter()
                res1 = await evaluar_todas_las_reglas_esquema(db, ahora=ahora)
                dt = time.perf_counter() - t0
                assert dt < 5.0  # Presupuesto obligatorio < 5 s

                tipos_creados = set((await db.execute(text("SELECT DISTINCT tipo::text FROM tms_alerta"))).scalars().all())
                assert {"RETRASO_VIAJE", "SIN_GPS", "VELOCIDAD_EXCESIVA", "VENCIMIENTO_DOCUMENTO",
                        "VEHICULO_FUERA_SERVICIO", "SIN_POD", "DOCUMENTOS_INCOMPLETOS"}.issubset(tipos_creados)

                # 2da corrida: deduplicación (0 alertas nuevas)
                res2 = await evaluar_todas_las_reglas_esquema(db, ahora=ahora + timedelta(minutes=1))
                assert sum(r["creadas"] for r in res2["resultados"]) == 0

                # Escalamiento al vencer SLA (+60 min)
                esc = await procesar_escalamientos(db, ahora=ahora + timedelta(minutes=60))
                assert esc >= 1
                assert (await db.execute(text("SELECT count(*) FROM tms_alerta WHERE escalada = true"))).scalar_one() >= 1

                # Cierre automático: llega GPS al viaje 4 -> su alerta SIN_GPS (en NUEVA) se cierra sola
                await db.execute(
                    text("INSERT INTO tms_evento (viaje_id, tipo_evento, timestamp) VALUES (4, 'ACTUALIZACION_GPS', :ts)"),
                    {"ts": ahora + timedelta(minutes=2)},
                )
                await evaluar_todas_las_reglas_esquema(db, ahora=ahora + timedelta(minutes=3))
                est_v4 = (await db.execute(
                    text("SELECT estado FROM tms_alerta WHERE clave_dedup = 'SIN_GPS:viaje:4'")
                )).scalar_one()
                assert est_v4 == "CERRADA"

                # Regla fuera de horario no dispara
                await db.execute(
                    text("UPDATE tms_regla_alerta SET horario = '{\"dias\": [0]}'::jsonb WHERE tipo = 'SIN_POD'")
                )
                r_pod = (await db.execute(
                    text("SELECT id, tipo, nombre, severidad, umbral, alcance, horario FROM tms_regla_alerta WHERE tipo = 'SIN_POD'")
                )).first()
                res_hor = await evaluar_regla_sql(
                    db,
                    {"id": r_pod[0], "tipo": r_pod[1], "nombre": r_pod[2], "severidad": r_pod[3], "umbral": r_pod[4], "alcance": r_pod[5], "horario": r_pod[6]},
                    ahora=ahora, simular=False,
                )
                assert res_hor.get("fuera_de_horario") is True

                await db.commit()
        finally:
            await eng.dispose()

    asyncio.run(_run())
