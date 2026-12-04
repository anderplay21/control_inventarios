"""Endpoints de dispositivos GPS e ingesta genérica de posiciones TMS (Fase 4)."""
from __future__ import annotations

from datetime import datetime
from typing import List, Optional, Union

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db, postgis_disponible
from app.core.dependencies import get_current_user
from app.core.security import decode_token
from app.core.tenant import ESQUEMA_POR_DEFECTO, esquema_actual
from app.core.tms_posiciones_service import (
    emitir_token_dispositivo,
    ingestar_posiciones,
    validar_dispositivo_payload,
)

router = APIRouter(prefix="/tms", tags=["TMS · Ingesta GPS y Dispositivos"])


def _exigir_postgis() -> None:
    if not postgis_disponible():
        raise HTTPException(
            503,
            "PostGIS no está habilitado en este servidor PostgreSQL.",
        )


# ─── Schemas ──────────────────────────────────────────────────────────────────

class DispositivoGPSCreate(BaseModel):
    identificador: str = Field(..., min_length=2, max_length=100)
    nombre: str = Field(..., min_length=2, max_length=150)
    proveedor: Optional[str] = Field(default=None, max_length=80)
    vehiculo_id: Optional[int] = None


class DispositivoGPSUpdate(BaseModel):
    nombre: Optional[str] = Field(default=None, min_length=2, max_length=150)
    proveedor: Optional[str] = Field(default=None, max_length=80)
    vehiculo_id: Optional[int] = None
    activo: Optional[bool] = None


class PosicionGPSIn(BaseModel):
    lat: float = Field(..., ge=-90, le=90)
    lng: float = Field(..., ge=-180, le=180)
    vehiculo_id: Optional[int] = None
    viaje_id: Optional[int] = None
    velocidad_kmh: Optional[float] = Field(default=None, ge=0, le=400)
    rumbo_grados: Optional[float] = Field(default=None, ge=0, le=360)
    heading: Optional[float] = Field(default=None, ge=0, le=360)
    precision_m: Optional[float] = Field(default=None, ge=0, le=5000)
    accuracy: Optional[float] = Field(default=None, ge=0, le=5000)
    altitud_m: Optional[float] = None
    timestamp_dispositivo: Optional[datetime] = None
    timestamp: Optional[datetime] = None


class LotePosicionesIn(BaseModel):
    posiciones: List[PosicionGPSIn] = Field(..., min_length=1, max_length=500)


# ─── Gestión de dispositivos GPS ──────────────────────────────────────────────

@router.get("/dispositivos-gps")
async def listar_dispositivos_gps(
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    if not postgis_disponible():
        return []
    rows = (await db.execute(text("""
        SELECT d.id, d.identificador, d.nombre, d.proveedor, d.vehiculo_id,
               v.placa, d.activo, d.token_version, d.revocado_en, d.ultimo_reporte_en, d.created_at
        FROM tms_dispositivo_gps d
        LEFT JOIN tms_vehiculo v ON v.id = d.vehiculo_id
        ORDER BY d.id DESC
    """))).all()
    return [
        {
            "id": int(r[0]),
            "identificador": r[1],
            "nombre": r[2],
            "proveedor": r[3],
            "vehiculo_id": int(r[4]) if r[4] is not None else None,
            "vehiculo_placa": r[5],
            "activo": bool(r[6]),
            "token_version": int(r[7]),
            "revocado_en": r[8].isoformat() if r[8] else None,
            "ultimo_reporte_en": r[9].isoformat() if r[9] else None,
            "created_at": r[10].isoformat() if r[10] else None,
        }
        for r in rows
    ]


@router.post("/dispositivos-gps", status_code=201)
async def crear_dispositivo_gps(
    body: DispositivoGPSCreate,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    _exigir_postgis()
    row = (await db.execute(
        text("""
            INSERT INTO tms_dispositivo_gps (identificador, nombre, proveedor, vehiculo_id)
            VALUES (:ident, :nombre, :prov, :vid)
            RETURNING id, identificador, nombre, proveedor, vehiculo_id, activo, token_version
        """),
        {
            "ident": body.identificador.strip(),
            "nombre": body.nombre.strip(),
            "prov": body.proveedor.strip() if body.proveedor else None,
            "vid": body.vehiculo_id,
        },
    )).one()
    await db.commit()
    return {
        "id": int(row[0]),
        "identificador": row[1],
        "nombre": row[2],
        "proveedor": row[3],
        "vehiculo_id": int(row[4]) if row[4] is not None else None,
        "activo": bool(row[5]),
        "token_version": int(row[6]),
    }


@router.put("/dispositivos-gps/{dispositivo_id}")
async def actualizar_dispositivo_gps(
    dispositivo_id: int,
    body: DispositivoGPSUpdate,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    _exigir_postgis()
    cambios = body.model_dump(exclude_unset=True)
    if not cambios:
        raise HTTPException(400, "No se enviaron cambios")
    sets = [f"{k} = :{k}" for k in cambios]
    cambios["id"] = dispositivo_id
    res = (await db.execute(
        text(f"UPDATE tms_dispositivo_gps SET {', '.join(sets)}, updated_at = now() WHERE id = :id RETURNING id"),
        cambios,
    )).scalar_one_or_none()
    if res is None:
        raise HTTPException(404, "Dispositivo GPS no encontrado")
    await db.commit()
    return {"id": int(res), "actualizado": True}


@router.post("/dispositivos-gps/{dispositivo_id}/token")
async def generar_token_dispositivo_gps(
    dispositivo_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    _exigir_postgis()
    row = (await db.execute(
        text("""
            UPDATE tms_dispositivo_gps
            SET token_version = token_version + 1,
                revocado_en = NULL,
                activo = true,
                updated_at = now()
            WHERE id = :id
            RETURNING id, identificador, token_version
        """),
        {"id": dispositivo_id},
    )).first()
    if not row:
        raise HTTPException(404, "Dispositivo GPS no encontrado")
    await db.commit()
    token = emitir_token_dispositivo(
        dispositivo_id=int(row[0]),
        identificador=row[1],
        esquema=esquema_actual() or ESQUEMA_POR_DEFECTO,
        token_version=int(row[2]),
    )
    return {
        "dispositivo_id": int(row[0]),
        "identificador": row[1],
        "token_version": int(row[2]),
        "token": token,
    }


@router.post("/dispositivos-gps/{dispositivo_id}/revocar")
async def revocar_token_dispositivo_gps(
    dispositivo_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    _exigir_postgis()
    res = (await db.execute(
        text("""
            UPDATE tms_dispositivo_gps
            SET token_version = token_version + 1,
                revocado_en = now(),
                updated_at = now()
            WHERE id = :id
            RETURNING id
        """),
        {"id": dispositivo_id},
    )).scalar_one_or_none()
    if res is None:
        raise HTTPException(404, "Dispositivo GPS no encontrado")
    await db.commit()
    return {"dispositivo_id": int(res), "revocado": True}


# ─── Ingesta genérica de posiciones (dispositivo o usuario autenticado) ───────

@router.post("/posiciones", status_code=202)
async def recibir_posiciones_gps(
    body: Union[LotePosicionesIn, PosicionGPSIn],
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Recibe una posición o un lote (hasta 500) desde cualquier dispositivo/gateway GPS."""
    _exigir_postgis()
    cred = request.headers.get("authorization") or ""
    payload = decode_token(cred[7:]) if cred.lower().startswith("bearer ") else {}

    dispositivo = None
    fuente = "MANUAL"
    if payload.get("type") == "tms_dispositivo":
        dispositivo = await validar_dispositivo_payload(db, payload)
        if dispositivo is None:
            raise HTTPException(401, "Token de dispositivo GPS inválido o revocado.")
        fuente = "DISPOSITIVO"

    lista = body.posiciones if isinstance(body, LotePosicionesIn) else [body]
    try:
        resumen = await ingestar_posiciones(
            db,
            [p.model_dump() for p in lista],
            dispositivo=dispositivo,
            fuente=fuente,
        )
        await db.commit()
        return resumen
    except ValueError as exc:
        raise HTTPException(422, str(exc))
