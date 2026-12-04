"""Pruebas de Fase 2 (TMS Profundidad): Vistas 360, acciones rápidas, emparejamiento GA y rendimiento (< 500 ms con 1.952 viajes y 12.301 eventos)."""
from __future__ import annotations

import asyncio
import os
import time
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.api.v1.endpoints.tms_360 import (
    BloquearVehiculoBody,
    CambiarEtaBody,
    LlegadaManualBody,
    NovedadViaje360Body,
    ReasignarViajeBody,
    VincularVehiculoGABody,
    asegurar_esquema_tms_360,
    bloquear_vehiculo_despacho_360,
    cambiar_eta_viaje_360,
    marcar_llegada_manual_360,
    obtener_emparejamiento_ga,
    reasignar_viaje_360,
    registrar_novedad_viaje_360,
    vincular_vehiculo_ga,
    vista_360_cliente,
    vista_360_conductor,
    vista_360_ruta,
    vista_360_vehiculo,
    vista_360_viaje,
)

POSTGIS_URL = os.getenv("POSTGIS_TEST_URL", "")
MOCK_USER = {"id": 1, "username": "torre", "nombre_completo": "Operador Torre"}


@pytest.mark.skipif(not POSTGIS_URL, reason="Requiere POSTGIS_TEST_URL apuntando a PostgreSQL 16")
def test_vistas_360_acciones_emparejamiento_y_rendimiento():
    async def _run():
        eng = create_async_engine(POSTGIS_URL)
        try:
            async with eng.begin() as conn:
                await conn.execute(text("DROP SCHEMA IF EXISTS empresa_tms360_test CASCADE"))
                await conn.execute(text("CREATE SCHEMA empresa_tms360_test"))
                await conn.execute(text('SET search_path TO "empresa_tms360_test"'))

                await conn.execute(text("""
                    CREATE TABLE tms_vehiculo (
                        id SERIAL PRIMARY KEY, placa VARCHAR(20), tipo_vehiculo VARCHAR(40),
                        tipo_carroceria VARCHAR(40), marca VARCHAR(60), modelo VARCHAR(60),
                        anio INT, capacidad_kg DOUBLE PRECISION, volumen_m3 DOUBLE PRECISION,
                        estado_operativo VARCHAR(30) DEFAULT 'DISPONIBLE', propietario VARCHAR(100),
                        created_at TIMESTAMPTZ DEFAULT now(), updated_at TIMESTAMPTZ DEFAULT now(),
                        deleted_at TIMESTAMPTZ
                    )
                """))
                await conn.execute(text("""
                    CREATE TABLE hcm_colaborador (
                        id SERIAL PRIMARY KEY, nombres VARCHAR(100), apellidos VARCHAR(100),
                        telefono VARCHAR(40), correo VARCHAR(120), numero_documento VARCHAR(40)
                    )
                """))
                await conn.execute(text("""
                    CREATE TABLE hcm_conductor (
                        id SERIAL PRIMARY KEY, colaborador_id INT, num_licencia VARCHAR(50),
                        categoria_licencia VARCHAR(20), fecha_vencimiento_licencia DATE, activo BOOLEAN DEFAULT true
                    )
                """))
                await conn.execute(text("""
                    CREATE TABLE generadores_carga (
                        id SERIAL PRIMARY KEY, razon_social VARCHAR(150), nit VARCHAR(40),
                        telefono VARCHAR(40), correo VARCHAR(120), ciudad VARCHAR(80)
                    )
                """))
                await conn.execute(text("""
                    CREATE TABLE tms_ruta (
                        id SERIAL PRIMARY KEY, codigo VARCHAR(40), nombre VARCHAR(150),
                        origen_ciudad VARCHAR(100), destino_ciudad VARCHAR(100),
                        distancia_km DOUBLE PRECISION, tiempo_estimado_min INT,
                        trazado_activo_id INT, activo BOOLEAN DEFAULT true
                    )
                """))
                await conn.execute(text("""
                    CREATE TABLE tms_viaje (
                        id SERIAL PRIMARY KEY, codigo VARCHAR(40), tipo_servicio VARCHAR(40) DEFAULT 'NACIONAL',
                        estado VARCHAR(30) DEFAULT 'EN_TRANSITO', vehiculo_id INT, conductor_hcm_id INT,
                        generador_id INT, ruta_id INT, ruta_trazado_id INT,
                        origen_ciudad VARCHAR(100), origen_direccion VARCHAR(200), origen_lat DOUBLE PRECISION, origen_lng DOUBLE PRECISION,
                        destino_ciudad VARCHAR(100), destino_direccion VARCHAR(200), destino_lat DOUBLE PRECISION, destino_lng DOUBLE PRECISION,
                        fecha_programada_cargue TIMESTAMPTZ, fecha_real_cargue TIMESTAMPTZ,
                        fecha_programada_entrega TIMESTAMPTZ, fecha_real_entrega TIMESTAMPTZ,
                        distancia_km DOUBLE PRECISION, peso_kg DOUBLE PRECISION, volumen_m3 DOUBLE PRECISION,
                        num_entregas INT DEFAULT 1, descripcion_carga TEXT, valor_flete DOUBLE PRECISION,
                        otif_on_time BOOLEAN, otif_in_full BOOLEAN, otif_motivo VARCHAR(300), notas TEXT,
                        created_at TIMESTAMPTZ DEFAULT now(), updated_at TIMESTAMPTZ DEFAULT now(), deleted_at TIMESTAMPTZ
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
                        mensaje TEXT, viaje_id INT, vehiculo_id INT, conductor_id INT,
                        datos JSONB DEFAULT '{}'::jsonb, fecha_alerta TIMESTAMPTZ DEFAULT now()
                    )
                """))
                await conn.execute(text("""
                    CREATE TABLE tms_viaje_historial (
                        id SERIAL PRIMARY KEY, viaje_id INT, evento VARCHAR(50),
                        estado_anterior VARCHAR(30), estado_nuevo VARCHAR(30),
                        detalle TEXT, usuario_id INT,
                        created_at TIMESTAMPTZ DEFAULT now(), updated_at TIMESTAMPTZ DEFAULT now()
                    )
                """))
                await conn.execute(text("""
                    CREATE TABLE tms_costo_viaje (
                        id SERIAL PRIMARY KEY, viaje_id INT, combustible DOUBLE PRECISION DEFAULT 0,
                        peajes DOUBLE PRECISION DEFAULT 0, viaticos DOUBLE PRECISION DEFAULT 0,
                        mantenimiento DOUBLE PRECISION DEFAULT 0, otros DOUBLE PRECISION DEFAULT 0,
                        total_costos DOUBLE PRECISION DEFAULT 0, ingreso_flete DOUBLE PRECISION DEFAULT 0,
                        margen DOUBLE PRECISION DEFAULT 0
                    )
                """))
                await conn.execute(text("""
                    CREATE TABLE eam_activo (
                        id SERIAL PRIMARY KEY, codigo VARCHAR(40), nombre VARCHAR(150),
                        placa VARCHAR(20), estado VARCHAR(30), marca VARCHAR(60), modelo VARCHAR(60),
                        kilometraje_actual DOUBLE PRECISION DEFAULT 125000
                    )
                """))
                await conn.execute(text("""
                    CREATE TABLE eam_orden_trabajo (
                        id SERIAL PRIMARY KEY, numero VARCHAR(40), activo_id INT,
                        estado VARCHAR(30), prioridad VARCHAR(20), descripcion TEXT,
                        created_at TIMESTAMPTZ DEFAULT now()
                    )
                """))

                # Migración no destructiva Fase 2 (crea activo_id + índices)
                await asegurar_esquema_tms_360(conn)

                # Seed base + volumen real empresa `carga` (1.952 viajes + 12.301 eventos)
                await conn.execute(text("""
                    INSERT INTO tms_vehiculo (id, placa, tipo_vehiculo, marca, modelo, estado_operativo)
                    VALUES (1, 'WLP-842', 'TRACTOCAMION', 'Kenworth', 'T800', 'EN_RUTA'),
                           (2, 'KTR-215', 'SENCILLO', 'Chevrolet', 'FVR', 'DISPONIBLE')
                """))
                await conn.execute(text("""
                    INSERT INTO eam_activo (id, codigo, nombre, placa, estado, marca, modelo)
                    VALUES (10, 'ACT-010', 'Tractocamión WLP842', 'WLP842', 'OPERATIVO', 'Kenworth', 'T800')
                """))
                await conn.execute(text("""
                    INSERT INTO eam_orden_trabajo (numero, activo_id, estado, prioridad, descripcion)
                    VALUES ('OT-2026-088', 10, 'EN_PROCESO', 'ALTA', 'Revisión frenos traseros')
                """))
                await conn.execute(text("""
                    INSERT INTO hcm_colaborador (id, nombres, apellidos, telefono, correo, numero_documento)
                    VALUES (1, 'Carlos', 'Mendoza', '+573105551234', 'carlos@test.com', '10123456')
                """))
                await conn.execute(text("""
                    INSERT INTO hcm_conductor (id, colaborador_id, num_licencia, categoria_licencia, fecha_vencimiento_licencia)
                    VALUES (1, 1, 'LIC-9988', 'C3', CURRENT_DATE + 180)
                """))
                await conn.execute(text("""
                    INSERT INTO generadores_carga (id, razon_social, nit, ciudad)
                    VALUES (1, 'Alimentos del Norte S.A.S.', '900123456-1', 'Barranquilla')
                """))
                await conn.execute(text("""
                    INSERT INTO tms_ruta (id, codigo, nombre, origen_ciudad, destino_ciudad, distancia_km, tiempo_estimado_min)
                    VALUES (1, 'RUT-FUN-BAQ', 'Funza - Barranquilla', 'Funza', 'Barranquilla', 985.0, 960)
                """))

                # 1.952 viajes via generate_series
                await conn.execute(text("""
                    INSERT INTO tms_viaje (
                        codigo, estado, vehiculo_id, conductor_hcm_id, generador_id, ruta_id,
                        origen_ciudad, destino_ciudad, distancia_km, valor_flete,
                        fecha_programada_entrega, fecha_real_cargue, fecha_real_entrega,
                        otif_on_time, otif_in_full, otif_motivo
                    )
                    SELECT
                        'VJ-2026-' || LPAD(gs::text, 4, '0'),
                        CASE WHEN gs = 1 THEN 'EN_TRANSITO' ELSE 'ENTREGADO' END,
                        CASE WHEN gs % 2 = 1 THEN 1 ELSE 2 END,
                        1, 1, 1,
                        'Funza', 'Barranquilla', 985.0, 4800000.0,
                        now() + interval '4 hours', now() - interval '12 hours',
                        CASE WHEN gs = 1 THEN NULL ELSE now() - interval '1 hour' END,
                        (gs % 5 <> 0), true,
                        CASE WHEN gs % 5 = 0 THEN 'Congestión vial' ELSE NULL END
                    FROM generate_series(1, 1952) AS gs
                """))

                # 12.301 eventos via generate_series
                await conn.execute(text("""
                    INSERT INTO tms_evento (viaje_id, tipo_evento, descripcion, latitud, longitud, velocidad_kmh, timestamp)
                    SELECT
                        ((gs - 1) % 1952) + 1,
                        CASE WHEN gs % 20 = 0 THEN 'NOVEDAD' ELSE 'POSICION_GPS' END,
                        'Reporte #' || gs::text,
                        4.71 + (gs % 50) * 0.01, -74.22 + (gs % 50) * 0.01, 68.5,
                        now() - (gs || ' seconds')::interval
                    FROM generate_series(1, 12301) AS gs
                """))
                await conn.execute(text("""
                    INSERT INTO tms_costo_viaje (viaje_id, combustible, peajes, total_costos, ingreso_flete, margen)
                    VALUES (1, 1100000, 350000, 1450000, 4800000, 3350000)
                """))
                await conn.execute(text("ANALYZE"))

            async with AsyncSession(eng, expire_on_commit=False) as db:
                await db.execute(text('SET search_path TO "empresa_tms360_test"'))

                # 1) Emparejamiento asistido GA: NO debe estar vinculado automáticamente
                emp = await obtener_emparejamiento_ga(db=db, current_user=MOCK_USER)
                assert emp["vinculados"] == 0
                assert emp["con_sugerencia"] == 1
                item_wlp = next(x for x in emp["items"] if x["vehiculo_id"] == 1)
                assert item_wlp["activo_id"] is None
                assert item_wlp["activo_sugerido"]["id"] == 10

                # Confirmación humana del vínculo
                await vincular_vehiculo_ga(1, VincularVehiculoGABody(activo_id=10), db=db, current_user=MOCK_USER)
                emp2 = await obtener_emparejamiento_ga(db=db, current_user=MOCK_USER)
                assert emp2["vinculados"] == 1

                # 2) Rendimiento < 500 ms en TODOS los endpoints 360 con 1.952 viajes y 12.301 eventos
                for nombre, coro in [
                    ("viaje", vista_360_viaje(1, seccion="todo", db=db, current_user=MOCK_USER)),
                    ("vehiculo", vista_360_vehiculo(1, seccion="todo", db=db, current_user=MOCK_USER)),
                    ("conductor", vista_360_conductor(1, seccion="todo", db=db, current_user=MOCK_USER)),
                    ("ruta", vista_360_ruta(1, seccion="todo", db=db, current_user=MOCK_USER)),
                    ("cliente", vista_360_cliente(1, seccion="todo", db=db, current_user=MOCK_USER)),
                ]:
                    t0 = time.perf_counter()
                    data = await coro
                    elapsed_ms = (time.perf_counter() - t0) * 1000.0
                    assert elapsed_ms < 500.0, f"360/{nombre} tardó {elapsed_ms:.1f} ms (>= 500 ms)"
                    assert data["entidad"] == nombre

                # Validar cruce GA en vehículo 360
                v360 = await vista_360_vehiculo(1, seccion="ga", db=db, current_user=MOCK_USER)
                assert v360["ga"]["vinculado"] is True
                assert len(v360["ga"]["ordenes_abiertas"]) == 1
                assert v360["ga"]["ordenes_abiertas"][0]["numero"] == "OT-2026-088"

                # 3) Acciones rápidas en viaje y vehículo
                await registrar_novedad_viaje_360(1, NovedadViaje360Body(tipo="TRAFICO", descripcion="Retén en peaje"), db=db, current_user=MOCK_USER)
                await cambiar_eta_viaje_360(1, CambiarEtaBody(nueva_eta=datetime.now(timezone.utc) + timedelta(hours=6), motivo="Lluvia fuerte"), db=db, current_user=MOCK_USER)
                await reasignar_viaje_360(1, ReasignarViajeBody(vehiculo_id=2, motivo="Cambio preventivo"), db=db, current_user=MOCK_USER)
                await marcar_llegada_manual_360(1, LlegadaManualBody(evidencia="Confirmado por bodega destino"), db=db, current_user=MOCK_USER)
                bloq = await bloquear_vehiculo_despacho_360(1, BloquearVehiculoBody(bloquear=True, motivo="OT frenos"), db=db, current_user=MOCK_USER)
                assert bloq["estado_operativo"] == "EN_MANTENIMIENTO"

                viaje_post = await vista_360_viaje(1, seccion="linea_tiempo", db=db, current_user=MOCK_USER)
                assert viaje_post["resumen"]["estado"] == "ENTREGADO"
                assert any(e["tipo"] == "LLEGADA_MANUAL" for e in viaje_post["linea_tiempo"])

        finally:
            async with eng.begin() as conn:
                await conn.execute(text("DROP SCHEMA IF EXISTS empresa_tms360_test CASCADE"))
            await eng.dispose()

    asyncio.run(_run())
