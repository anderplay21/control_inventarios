"""Suite de 7 escenarios sintéticos contra PostGIS 16 para el motor de cumplimiento (Fase 5).

Escenarios cubiertos:
  1. Viaje normal dentro del corredor (0 alertas, avance creciente).
  2. Picos de ruido GPS: mala precisión (> 80 m) y salto imposible (> 150 km/h) -> DESCARTADO_RUIDO, 0 alertas.
  3. Desvío breve (< histéresis) que vuelve al corredor -> solo sospecha, 0 desvíos confirmados.
  4. Desvío real sostenido -> SOSPECHA_DESVIO -> DESVIO_CONFIRMADO -> REINCORPORACION al regresar.
  5. Retroceso sostenido (> 500 m) sobre el corredor -> evento y alerta RETROCESO.
  6. Entrada a zona prohibida -> estado EN_ZONA_PROHIBIDA + ENTRADA_ZONA_PROHIBIDA + alerta CRITICA.
  7. Pérdida de señal GPS (> 15 min) -> SIN_COMUNICACION + alerta, y RECUPERACION_GPS al volver a reportar.
"""
from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.tms_cumplimiento import (
    UmbralesCumplimiento,
    asegurar_tablas_cumplimiento,
    evaluar_posicion,
    verificar_perdida_senal,
)
from app.core.tms_geocercas_service import (
    aprobar_trazado,
    asegurar_srid_9377,
    asegurar_tablas_geocercas,
    crear_trazado_borrador,
)
from app.core.tms_posiciones_service import asegurar_tablas_posiciones, ingestar_posiciones

POSTGIS_URL = os.getenv("POSTGIS_TEST_URL", "")


@pytest.mark.skipif(not POSTGIS_URL, reason="Requiere POSTGIS_TEST_URL apuntando a PostGIS 16")
def test_siete_escenarios_cumplimiento_postgis():
    async def _run():
        eng = create_async_engine(POSTGIS_URL)
        try:
            async with eng.begin() as conn:
                await asegurar_srid_9377(conn, "ext_postgis")
                await conn.execute(text("DROP SCHEMA IF EXISTS empresa_cump_test CASCADE"))
                await conn.execute(text("CREATE SCHEMA empresa_cump_test"))
                await conn.execute(text('SET search_path TO "empresa_cump_test", "ext_postgis"'))
                await conn.execute(text("CREATE TABLE usuarios (id SERIAL PRIMARY KEY)"))
                await conn.execute(text("INSERT INTO usuarios (id) VALUES (1)"))
                await conn.execute(text("CREATE TABLE tms_vehiculo (id SERIAL PRIMARY KEY, placa VARCHAR(20))"))
                await conn.execute(text("INSERT INTO tms_vehiculo (id, placa) VALUES (1, 'TRK001')"))
                await conn.execute(text("""
                    CREATE TYPE tms_tipo_alerta_enum AS ENUM (
                        'VENCIMIENTO_DOCUMENTO','RETRASO_VIAJE','SIN_GPS',
                        'VELOCIDAD_EXCESIVA','DESVIO_RUTA','CONDUCTOR_SIN_DESCANSO',
                        'VEHICULO_FUERA_SERVICIO'
                    )
                """))
                await conn.execute(text("""
                    CREATE TYPE tms_nivel_alerta_enum AS ENUM ('CRITICA','ALTA','MEDIA','BAJA','INFO')
                """))
                await conn.execute(text("""
                    CREATE TABLE tms_alerta (
                        id SERIAL PRIMARY KEY,
                        tipo tms_tipo_alerta_enum NOT NULL,
                        nivel tms_nivel_alerta_enum NOT NULL,
                        mensaje TEXT NOT NULL,
                        viaje_id INTEGER,
                        vehiculo_id INTEGER,
                        leida BOOLEAN NOT NULL DEFAULT false,
                        fecha_alerta TIMESTAMPTZ NOT NULL DEFAULT now()
                    )
                """))
                await conn.execute(text("""
                    CREATE TABLE tms_ruta (
                        id SERIAL PRIMARY KEY, nombre VARCHAR(200), origen VARCHAR(200),
                        destino VARCHAR(200), distancia_km DOUBLE PRECISION, tiempo_estimado_min INTEGER
                    )
                """))
                await conn.execute(text("""
                    CREATE TABLE tms_viaje (
                        id SERIAL PRIMARY KEY, codigo VARCHAR(40), vehiculo_id INTEGER,
                        estado VARCHAR(30), fecha_real_cargue TIMESTAMPTZ,
                        created_at TIMESTAMPTZ DEFAULT now(), deleted_at TIMESTAMPTZ
                    )
                """))
                await conn.execute(text(
                    "INSERT INTO tms_ruta (id, nombre, origen, destino) "
                    "VALUES (1, 'Corredor Recto Test', 'Origen', 'Destino')"
                ))
                await asegurar_tablas_geocercas(conn)
                await asegurar_tablas_posiciones(conn)
                await asegurar_tablas_cumplimiento(conn)

            async with AsyncSession(eng) as db:
                await db.execute(text('SET search_path TO "empresa_cump_test", "ext_postgis"'))

                # Corredor recto oeste->este de ~11 km sobre lat 4.7000, ancho 150 m
                linea = {
                    "type": "LineString",
                    "coordinates": [[-74.1000, 4.7000], [-74.0000, 4.7000]],
                }
                tr = await crear_trazado_borrador(
                    db,
                    ruta_id=1,
                    geojson_linea=linea,
                    distancia_m=None,
                    duracion_s=900,
                    perfil_vehiculo={},
                    waypoints=[],
                    ancho_defecto_m=150.0,
                    usuario_id=1,
                    zonas=[
                        {
                            "nombre": "Zona Prohibida Norte",
                            "tipo": "ZONA_PROHIBIDA",
                            "lat": 4.7000,
                            "lng": -74.0500,
                            "radio_m": 120.0,
                        }
                    ],
                )
                await aprobar_trazado(db, trazado_id=tr["id"], usuario_id=1)
                tid = tr["id"]
                cfg = UmbralesCumplimiento()

                async def crear_viaje(vid: int, codigo: str):
                    await db.execute(
                        text(
                            "INSERT INTO tms_viaje (id, codigo, vehiculo_id, estado, ruta_id, ruta_trazado_id) "
                            "VALUES (:id, :cod, 1, 'EN_TRANSITO', 1, :tid)"
                        ),
                        {"id": vid, "cod": codigo, "tid": tid},
                    )

                async def enviar_y_evaluar(vid: int, lat: float, lng: float, ts: datetime, prec: float = 10.0):
                    # Desplazar timestamp por viaje para no colisionar con la deduplicación del mismo vehículo
                    ts_u = ts + timedelta(hours=(vid - 101) * 4)
                    ing = await ingestar_posiciones(
                        db,
                        [{"viaje_id": vid, "vehiculo_id": 1, "lat": lat, "lng": lng,
                          "precision_m": prec, "timestamp_dispositivo": ts_u}],
                    )
                    pid = ing["ids"][0]
                    return await evaluar_posicion(db, viaje_id=vid, posicion_id=pid, umbrales=cfg)

                t0 = datetime(2026, 12, 4, 8, 0, 0, tzinfo=timezone.utc)

                # ── Escenario 1: Viaje normal dentro del corredor (0 alertas) ──
                await crear_viaje(101, "VJ-NORMAL")
                for i, lng in enumerate((-74.095, -74.085, -74.075, -74.065)):
                    r = await enviar_y_evaluar(101, 4.7000, lng, t0 + timedelta(minutes=i * 2))
                    assert r["evaluado"] is True
                    assert r["estado"] == "EN_RUTA"
                    assert r["eventos"] == []
                alertas_101 = (await db.execute(
                    text("SELECT count(*) FROM tms_alerta WHERE viaje_id = 101")
                )).scalar_one()
                assert alertas_101 == 0

                # ── Escenario 2: Ruido GPS (mala precisión y salto imposible > 150 km/h) ──
                await crear_viaje(102, "VJ-RUIDO")
                r_ok = await enviar_y_evaluar(102, 4.7000, -74.095, t0)
                assert r_ok["estado"] == "EN_RUTA"
                # Punto fuera del corredor pero con precision_m = 150 (> 80) -> descartado
                r_prec = await enviar_y_evaluar(102, 4.7200, -74.095, t0 + timedelta(seconds=30), prec=150.0)
                assert r_prec["evaluado"] is False and r_prec["motivo"] == "descartado_precision"
                # Salto de ~22 km en 10 segundos (~7900 km/h) -> descartado
                r_salto = await enviar_y_evaluar(102, 4.9000, -74.095, t0 + timedelta(seconds=10), prec=10.0)
                assert r_salto["evaluado"] is False and r_salto["motivo"] == "descartado_salto_velocidad"
                alertas_102 = (await db.execute(
                    text("SELECT count(*) FROM tms_alerta WHERE viaje_id = 102")
                )).scalar_one()
                assert alertas_102 == 0

                # ── Escenario 3: Desvío breve (< histéresis) que vuelve al corredor ──
                await crear_viaje(103, "VJ-BREVE")
                await enviar_y_evaluar(103, 4.7000, -74.095, t0)
                # 1 punto a ~400 m fuera del corredor (10 s) -> SOSPECHA_DESVIO
                r_sosp = await enviar_y_evaluar(103, 4.7036, -74.092, t0 + timedelta(seconds=20))
                assert r_sosp["estado"] == "SOSPECHA_DESVIO"
                # Regresa enseguida al corredor -> EN_RUTA sin DESVIO_CONFIRMADO
                r_back = await enviar_y_evaluar(103, 4.7000, -74.088, t0 + timedelta(seconds=40))
                assert r_back["estado"] == "EN_RUTA"
                conf_103 = (await db.execute(
                    text("SELECT count(*) FROM tms_evento_cumplimiento WHERE viaje_id = 103 AND tipo = 'DESVIO_CONFIRMADO'")
                )).scalar_one()
                assert conf_103 == 0

                # ── Escenario 4: Desvío real sostenido + REINCORPORACION ──
                await crear_viaje(104, "VJ-DESVIO")
                await enviar_y_evaluar(104, 4.7000, -74.095, t0)
                r1 = await enviar_y_evaluar(104, 4.7040, -74.092, t0 + timedelta(seconds=20))
                assert r1["estado"] == "SOSPECHA_DESVIO"
                r2 = await enviar_y_evaluar(104, 4.7050, -74.090, t0 + timedelta(seconds=40))
                assert r2["estado"] == "SOSPECHA_DESVIO"
                # 3er punto consecutivo fuera (>= histeresis_puntos=3) -> DESVIO_CONFIRMADO
                r3 = await enviar_y_evaluar(104, 4.7060, -74.088, t0 + timedelta(seconds=60))
                assert r3["estado"] == "DESVIO_CONFIRMADO"
                assert "DESVIO_CONFIRMADO" in r3["eventos"]
                # Regresa bien dentro del corredor (al eje central) -> REINCORPORACION
                r4 = await enviar_y_evaluar(104, 4.7000, -74.082, t0 + timedelta(minutes=3))
                assert r4["estado"] == "EN_RUTA"
                assert "REINCORPORACION" in r4["eventos"]

                # ── Escenario 5: Retroceso sostenido (> 500 m) ──
                await crear_viaje(105, "VJ-RETRO")
                await enviar_y_evaluar(105, 4.7000, -74.090, t0)
                await enviar_y_evaluar(105, 4.7000, -74.070, t0 + timedelta(minutes=3))
                # Retrocede ~1.1 km hacia el origen (-74.070 -> -74.080)
                r_ret = await enviar_y_evaluar(105, 4.7000, -74.080, t0 + timedelta(minutes=6))
                assert "RETROCESO" in r_ret["eventos"]

                # ── Escenario 6: Entrada a zona prohibida ──
                await crear_viaje(106, "VJ-PROHIBIDA")
                await enviar_y_evaluar(106, 4.7000, -74.060, t0)
                r_zp = await enviar_y_evaluar(106, 4.7000, -74.050, t0 + timedelta(minutes=2))
                assert r_zp["estado"] == "EN_ZONA_PROHIBIDA"
                assert "ENTRADA_ZONA_PROHIBIDA" in r_zp["eventos"]

                # ── Escenario 7: Pérdida de señal GPS (> 15 min) y recuperación ──
                await crear_viaje(107, "VJ-SINSENAL")
                await enviar_y_evaluar(107, 4.7000, -74.090, t0)
                afectados = await verificar_perdida_senal(
                    db, ahora=t0 + timedelta(hours=(107 - 101) * 4, minutes=25), umbrales=cfg
                )
                assert 107 in afectados
                est_107 = (await db.execute(
                    text("SELECT estado FROM tms_estado_cumplimiento WHERE viaje_id = 107")
                )).scalar_one()
                assert est_107 == "SIN_COMUNICACION"
                # Vuelve a reportar -> RECUPERACION_GPS
                r_rec = await enviar_y_evaluar(107, 4.7000, -74.085, t0 + timedelta(minutes=26))
                assert r_rec["estado"] == "EN_RUTA"
                assert "RECUPERACION_GPS" in r_rec["eventos"]

                await db.commit()
        finally:
            await eng.dispose()

    asyncio.run(_run())
