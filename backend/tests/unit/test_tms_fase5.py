"""Pruebas de Fase 5 (TMS Profundidad): Catálogo configurable de motivos de no cumplimiento y cierre de entrega."""
from __future__ import annotations

import asyncio
import os

import pytest
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.api.v1.endpoints.tms_torre import (
    CierreEntregaBody,
    MotivoNoCumplimientoBody,
    MotivoNoCumplimientoUpdateBody,
    actualizar_motivo_no_cumplimiento,
    asegurar_esquema_tms_torre,
    cerrar_entrega_viaje,
    crear_motivo_no_cumplimiento,
    listar_motivos_no_cumplimiento,
)

POSTGIS_URL = os.getenv("POSTGIS_TEST_URL", "")
MOCK_USER = {"id": 1, "username": "torre", "nombre_completo": "Operador Torre"}


@pytest.mark.skipif(not POSTGIS_URL, reason="Requiere POSTGIS_TEST_URL apuntando a PostgreSQL 16")
def test_motivos_no_cumplimiento_y_cierre_entrega_parcial():
    async def _run():
        eng = create_async_engine(POSTGIS_URL)
        try:
            async with eng.begin() as conn:
                await conn.execute(text("DROP SCHEMA IF EXISTS empresa_tms_f5_test CASCADE"))
                await conn.execute(text("CREATE SCHEMA empresa_tms_f5_test"))
                await conn.execute(text('SET search_path TO "empresa_tms_f5_test"'))

                await conn.execute(text("""
                    CREATE TABLE tms_viaje (
                        id SERIAL PRIMARY KEY, codigo VARCHAR(40), estado VARCHAR(30) DEFAULT 'EN_TRANSITO',
                        fecha_programada_entrega TIMESTAMPTZ, fecha_real_entrega TIMESTAMPTZ,
                        otif_on_time BOOLEAN, otif_in_full BOOLEAN, otif_motivo VARCHAR(300),
                        updated_at TIMESTAMPTZ DEFAULT now(), deleted_at TIMESTAMPTZ
                    )
                """))
                await conn.execute(text("""
                    CREATE TABLE tms_evento (
                        id SERIAL PRIMARY KEY, viaje_id INT, tipo_evento VARCHAR(40),
                        descripcion TEXT, timestamp TIMESTAMPTZ DEFAULT now(),
                        created_at TIMESTAMPTZ DEFAULT now(), updated_at TIMESTAMPTZ DEFAULT now()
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
                await asegurar_esquema_tms_torre(conn)
                await conn.execute(text("INSERT INTO tms_viaje (id, codigo, fecha_programada_entrega) VALUES (1, 'VJ-F5-01', now() + interval '2 hours')"))

            async with AsyncSession(eng, expire_on_commit=False) as db:
                await db.execute(text('SET search_path TO "empresa_tms_f5_test"'))

                # 1) Catálogo sembrado + crear + editar
                motivos = await listar_motivos_no_cumplimiento(db=db, current_user=MOCK_USER)
                assert len(motivos) >= 8

                nuevo = await crear_motivo_no_cumplimiento(
                    MotivoNoCumplimientoBody(codigo="MUELLE_OCUPADO", nombre="Muelle de descargue sin turno", aplica_a="PARCIAL"),
                    db=db, current_user=MOCK_USER,
                )
                assert nuevo["codigo"] == "MUELLE_OCUPADO"

                editado = await actualizar_motivo_no_cumplimiento(
                    nuevo["id"], MotivoNoCumplimientoUpdateBody(nombre="Muelle ocupado / sin cita"), db=db, current_user=MOCK_USER
                )
                assert editado["nombre"] == "Muelle ocupado / sin cita"

                # 2) Cierre parcial SIN motivo debe fallar con 400
                with pytest.raises(HTTPException) as exc_info:
                    await cerrar_entrega_viaje(1, CierreEntregaBody(resultado="PARCIAL"), db=db, current_user=MOCK_USER)
                assert exc_info.value.status_code == 400

                # 3) Cierre parcial CON motivo registra otif_in_full=False y otif_motivo
                res = await cerrar_entrega_viaje(
                    1,
                    CierreEntregaBody(resultado="PARCIAL", motivo_id=nuevo["id"], observaciones="Se entregaron 18 de 20 estibas"),
                    db=db, current_user=MOCK_USER,
                )
                assert res["ok"] is True
                assert res["otif_in_full"] is False
                assert res["otif_motivo"] == "Muelle ocupado / sin cita"
        finally:
            async with eng.begin() as conn:
                await conn.execute(text("DROP SCHEMA IF EXISTS empresa_tms_f5_test CASCADE"))
            await eng.dispose()

    asyncio.run(_run())
