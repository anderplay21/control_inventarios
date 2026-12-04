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


# ─── Lectura de cumplimiento para Tracking, Torre de Control y Detalle (Fase 6) ─

@router.get("/viajes/{viaje_id}/cumplimiento")
async def obtener_cumplimiento_viaje(
    viaje_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """Devuelve estado de cumplimiento, geometría del corredor, últimas posiciones y eventos."""
    if not postgis_disponible():
        return {"viaje_id": viaje_id, "tiene_geocerca": False, "estado": "SIN_GEOCERCA"}

    import json

    viaje = (await db.execute(
        text("SELECT id, codigo, ruta_id, ruta_trazado_id FROM tms_viaje WHERE id = :vid AND deleted_at IS NULL"),
        {"vid": viaje_id},
    )).first()
    if not viaje:
        raise HTTPException(404, "Viaje no encontrado")

    trazado_id = viaje[3]
    if not trazado_id:
        return {
            "viaje_id": viaje_id,
            "codigo": viaje[1],
            "ruta_id": viaje[2],
            "tiene_geocerca": False,
            "estado": "SIN_GEOCERCA",
            "eventos": [],
            "posiciones": [],
        }

    tr_row = (await db.execute(
        text("""
            SELECT t.id, t.version, t.distancia_m, t.duracion_s,
                   ST_AsGeoJSON(t.geom, 6),
                   c.id, c.ancho_defecto_m, ST_AsGeoJSON(c.poligono_simplificado, 6)
            FROM tms_ruta_trazado t
            LEFT JOIN tms_geocerca_corredor c ON c.trazado_id = t.id
            WHERE t.id = :tid
        """),
        {"tid": int(trazado_id)},
    )).first()

    zonas = []
    if tr_row and tr_row[5]:
        z_rows = (await db.execute(
            text("SELECT id, nombre, tipo, ST_AsGeoJSON(geom, 6), radio_m FROM tms_zona_ruta WHERE corredor_id = :cid"),
            {"cid": int(tr_row[5])},
        )).all()
        zonas = [
            {"id": int(z[0]), "nombre": z[1], "tipo": z[2], "geojson": json.loads(z[3]), "radio_m": z[4]}
            for z in z_rows
        ]

    est = (await db.execute(
        text("""
            SELECT estado, fraccion_avance, max_fraccion_avance, distancia_corredor_m,
                   ultima_lat, ultima_lng, ultimo_gps_en, conteo_puntos_fuera, actualizado_en
            FROM tms_estado_cumplimiento
            WHERE viaje_id = :vid
        """),
        {"vid": viaje_id},
    )).first()

    pos_rows = (await db.execute(
        text("""
            SELECT id, lat, lng, velocidad_kmh, precision_m, timestamp_dispositivo, calidad
            FROM tms_posicion_gps
            WHERE viaje_id = :vid AND calidad = 'VALIDO'
            ORDER BY timestamp_dispositivo DESC
            LIMIT 200
        """),
        {"vid": viaje_id},
    )).all()

    ev_rows = (await db.execute(
        text("""
            SELECT id, tipo, lat, lng, distancia_corredor_m, alerta_id, detalle, timestamp
            FROM tms_evento_cumplimiento
            WHERE viaje_id = :vid
            ORDER BY timestamp DESC
            LIMIT 50
        """),
        {"vid": viaje_id},
    )).all()

    return {
        "viaje_id": viaje_id,
        "codigo": viaje[1],
        "ruta_id": viaje[2],
        "ruta_trazado_id": int(trazado_id),
        "tiene_geocerca": True,
        "estado": est[0] if est else "EN_RUTA",
        "fraccion_avance": float(est[1]) if est else 0.0,
        "max_fraccion_avance": float(est[2]) if est else 0.0,
        "distancia_corredor_m": float(est[3]) if est else 0.0,
        "ultima_lat": float(est[4]) if est and est[4] is not None else None,
        "ultima_lng": float(est[5]) if est and est[5] is not None else None,
        "ultimo_gps_en": est[6].isoformat() if est and est[6] else None,
        "conteo_puntos_fuera": int(est[7]) if est else 0,
        "trazado_geojson": json.loads(tr_row[4]) if tr_row and tr_row[4] else None,
        "corredor_geojson": json.loads(tr_row[7]) if tr_row and tr_row[7] else None,
        "ancho_defecto_m": float(tr_row[6]) if tr_row and tr_row[6] else None,
        "zonas": zonas,
        "posiciones": [
            {
                "id": int(p[0]),
                "lat": float(p[1]),
                "lng": float(p[2]),
                "velocidad_kmh": p[3],
                "precision_m": p[4],
                "timestamp": p[5].isoformat() if p[5] else None,
            }
            for p in reversed(pos_rows)
        ],
        "eventos": [
            {
                "id": int(e[0]),
                "tipo": e[1],
                "lat": e[2],
                "lng": e[3],
                "distancia_corredor_m": e[4],
                "alerta_id": e[5],
                "detalle": e[6] or {},
                "timestamp": e[7].isoformat() if e[7] else None,
            }
            for e in ev_rows
        ],
    }


@router.get("/torre-control/cumplimiento")
async def resumen_cumplimiento_torre_control(
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """Resumen de cumplimiento de todos los viajes EN_TRANSITO para Torre de Control."""
    if not postgis_disponible():
        return {"resumen": {}, "viajes": []}

    rows = (await db.execute(text("""
        SELECT v.id, v.codigo, v.origen_ciudad, v.destino_ciudad,
               v.ruta_id, v.ruta_trazado_id, veh.placa,
               COALESCE(e.estado, CASE WHEN v.ruta_trazado_id IS NULL THEN 'SIN_GEOCERCA' ELSE 'EN_RUTA' END) AS estado_cump,
               COALESCE(e.fraccion_avance, 0) AS avance,
               COALESCE(e.distancia_corredor_m, 0) AS dist_m,
               e.ultimo_gps_en
        FROM tms_viaje v
        LEFT JOIN tms_vehiculo veh ON veh.id = v.vehiculo_id
        LEFT JOIN tms_estado_cumplimiento e ON e.viaje_id = v.id
        WHERE v.estado = 'EN_TRANSITO' AND v.deleted_at IS NULL
        ORDER BY
            CASE COALESCE(e.estado, 'EN_RUTA')
                WHEN 'EN_ZONA_PROHIBIDA' THEN 1
                WHEN 'DESVIO_CONFIRMADO' THEN 2
                WHEN 'SOSPECHA_DESVIO' THEN 3
                WHEN 'SIN_COMUNICACION' THEN 4
                ELSE 5
            END,
            v.id DESC
    """))).all()

    resumen: dict[str, int] = {}
    viajes = []
    for r in rows:
        est = str(r[7])
        resumen[est] = resumen.get(est, 0) + 1
        viajes.append({
            "viaje_id": int(r[0]),
            "codigo": r[1],
            "origen": r[2],
            "destino": r[3],
            "ruta_id": r[4],
            "ruta_trazado_id": r[5],
            "placa": r[6],
            "estado": est,
            "avance_pct": round(float(r[8] or 0) * 100, 1),
            "distancia_corredor_m": round(float(r[9] or 0), 1),
            "ultimo_gps_en": r[10].isoformat() if r[10] else None,
        })
    return {"resumen": resumen, "viajes": viajes}
