"""Servicio de ingesta genérica de posiciones GPS y dispositivos TMS (Fase 4).

Características:
- Independiente de proveedor GPS (Satrack, Wialon, Traccar, app móvil o gateway propio).
- Autenticación de dispositivos con JWT firmado (`type="tms_dispositivo"`) revocable
  vía `token_version` / `revocado_en`.
- Deduplicación idempotente por `(COALESCE(dispositivo_id, 0), vehiculo_id, timestamp_dispositivo)`.
- Ingesta rápida (`< 50 ms`): solo valida, persiste y encola en `tms_cola_cumplimiento`
  para que el worker con `FOR UPDATE SKIP LOCKED` evalúe el cumplimiento espacial.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from app.core.config import settings

MAX_LOTE_POSICIONES = 500


async def asegurar_tablas_posiciones(conn: AsyncConnection) -> None:
    """Crea de forma idempotente las tablas de dispositivos, posiciones y cola."""
    await conn.execute(text("""
        CREATE TABLE IF NOT EXISTS tms_dispositivo_gps (
            id                SERIAL PRIMARY KEY,
            identificador     VARCHAR(100) NOT NULL UNIQUE,
            nombre            VARCHAR(150) NOT NULL,
            proveedor         VARCHAR(80),
            vehiculo_id       INTEGER REFERENCES tms_vehiculo(id),
            activo            BOOLEAN NOT NULL DEFAULT true,
            token_version     INTEGER NOT NULL DEFAULT 1,
            revocado_en       TIMESTAMPTZ,
            ultimo_reporte_en TIMESTAMPTZ,
            created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """))
    await conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_tms_dispositivo_gps_vehiculo ON tms_dispositivo_gps (vehiculo_id)"
    ))

    await conn.execute(text("""
        CREATE TABLE IF NOT EXISTS tms_posicion_gps (
            id                    BIGSERIAL PRIMARY KEY,
            viaje_id              INTEGER REFERENCES tms_viaje(id) ON DELETE SET NULL,
            vehiculo_id           INTEGER NOT NULL REFERENCES tms_vehiculo(id),
            dispositivo_id        INTEGER REFERENCES tms_dispositivo_gps(id) ON DELETE SET NULL,
            lat                   DOUBLE PRECISION NOT NULL,
            lng                   DOUBLE PRECISION NOT NULL,
            geom                  geometry(Point, 4326) NOT NULL,
            velocidad_kmh         DOUBLE PRECISION,
            rumbo_grados          DOUBLE PRECISION,
            precision_m           DOUBLE PRECISION,
            altitud_m             DOUBLE PRECISION,
            timestamp_dispositivo TIMESTAMPTZ NOT NULL,
            recibido_en           TIMESTAMPTZ NOT NULL DEFAULT now(),
            calidad               VARCHAR(25) NOT NULL DEFAULT 'VALIDO',
            fuente                VARCHAR(25) NOT NULL DEFAULT 'DISPOSITIVO'
        )
    """))
    await conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_tms_posicion_gps_geom ON tms_posicion_gps USING GIST (geom)"
    ))
    await conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_tms_posicion_gps_viaje_ts "
        "ON tms_posicion_gps (viaje_id, timestamp_dispositivo DESC)"
    ))
    await conn.execute(text(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_tms_posicion_gps_dedup "
        "ON tms_posicion_gps (COALESCE(dispositivo_id, 0), vehiculo_id, timestamp_dispositivo)"
    ))

    await conn.execute(text("""
        CREATE TABLE IF NOT EXISTS tms_cola_cumplimiento (
            id                BIGSERIAL PRIMARY KEY,
            viaje_id          INTEGER NOT NULL REFERENCES tms_viaje(id) ON DELETE CASCADE,
            posicion_id       BIGINT NOT NULL REFERENCES tms_posicion_gps(id) ON DELETE CASCADE,
            estado            VARCHAR(20) NOT NULL DEFAULT 'PENDIENTE',
            intentos          INTEGER NOT NULL DEFAULT 0,
            siguiente_intento TIMESTAMPTZ NOT NULL DEFAULT now(),
            ultimo_error      TEXT,
            created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """))
    await conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_tms_cola_cumplimiento_pend "
        "ON tms_cola_cumplimiento (estado, siguiente_intento, id)"
    ))


def emitir_token_dispositivo(
    *,
    dispositivo_id: int,
    identificador: str,
    esquema: str,
    token_version: int,
    dias_validez: int = 3650,
) -> str:
    """Genera un JWT firmado exclusivo para `/api/v1/tms/posiciones`."""
    import jwt

    ahora = datetime.now(timezone.utc)
    payload = {
        "type": "tms_dispositivo",
        "sub": f"gps:{dispositivo_id}",
        "dispositivo_id": dispositivo_id,
        "identificador": identificador,
        "esquema": esquema,
        "tv": int(token_version),
        "iat": int(ahora.timestamp()),
        "exp": int((ahora + timedelta(days=dias_validez)).timestamp()),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


async def validar_dispositivo_payload(
    db: AsyncSession, payload: Dict[str, Any]
) -> Optional[Dict[str, Any]]:
    """Verifica que el dispositivo del token exista, esté activo y no esté revocado."""
    disp_id = payload.get("dispositivo_id")
    tv = payload.get("tv")
    if not disp_id:
        return None
    fila = (await db.execute(
        text("""
            SELECT id, identificador, nombre, vehiculo_id, activo, token_version, revocado_en
            FROM tms_dispositivo_gps
            WHERE id = :id
        """),
        {"id": int(disp_id)},
    )).first()
    if not fila:
        return None
    if not fila[4] or fila[6] is not None or int(fila[5]) != int(tv or 0):
        return None
    return {
        "id": int(fila[0]),
        "identificador": fila[1],
        "nombre": fila[2],
        "vehiculo_id": int(fila[3]) if fila[3] is not None else None,
    }


async def _resolver_viaje_activo(
    db: AsyncSession, vehiculo_id: int
) -> tuple[Optional[int], Optional[int]]:
    """Busca el viaje EN_TRANSITO más reciente del vehículo y su `ruta_trazado_id`."""
    fila = (await db.execute(
        text("""
            SELECT id, ruta_trazado_id
            FROM tms_viaje
            WHERE vehiculo_id = :vid
              AND estado = 'EN_TRANSITO'
              AND deleted_at IS NULL
            ORDER BY COALESCE(fecha_real_cargue, created_at) DESC
            LIMIT 1
        """),
        {"vid": vehiculo_id},
    )).first()
    if not fila:
        return None, None
    return int(fila[0]), (int(fila[1]) if fila[1] is not None else None)


async def ingestar_posiciones(
    db: AsyncSession,
    posiciones: Sequence[Dict[str, Any]],
    *,
    dispositivo: Optional[Dict[str, Any]] = None,
    fuente: str = "DISPOSITIVO",
) -> Dict[str, Any]:
    """Inserta un lote de posiciones con deduplicación y las encola para cumplimiento."""
    if not posiciones:
        return {"recibidas": 0, "insertadas": 0, "duplicadas": 0, "encoladas": 0, "ids": []}
    if len(posiciones) > MAX_LOTE_POSICIONES:
        raise ValueError(f"El lote supera el máximo de {MAX_LOTE_POSICIONES} posiciones.")

    cache_viajes: Dict[int, tuple[Optional[int], Optional[int]]] = {}
    insertadas = 0
    duplicadas = 0
    encoladas = 0
    ids_creados: List[int] = []
    ultimo_ts: Optional[datetime] = None

    for p in posiciones:
        lat = float(p["lat"])
        lng = float(p["lng"])
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
            raise ValueError(f"Coordenadas fuera de rango: ({lat}, {lng})")

        vehiculo_id = p.get("vehiculo_id") or (dispositivo["vehiculo_id"] if dispositivo else None)
        if not vehiculo_id:
            raise ValueError("Cada posición debe indicar vehiculo_id o provenir de un dispositivo asignado a un vehículo.")
        vehiculo_id = int(vehiculo_id)

        viaje_id = p.get("viaje_id")
        trazado_id = None
        if viaje_id is not None:
            viaje_id = int(viaje_id)
            trazado_id = (await db.execute(
                text("SELECT ruta_trazado_id FROM tms_viaje WHERE id = :vid"),
                {"vid": viaje_id},
            )).scalar_one_or_none()
        else:
            if vehiculo_id not in cache_viajes:
                cache_viajes[vehiculo_id] = await _resolver_viaje_activo(db, vehiculo_id)
            viaje_id, trazado_id = cache_viajes[vehiculo_id]

        ts = p.get("timestamp_dispositivo") or p.get("timestamp") or datetime.now(timezone.utc)
        if isinstance(ts, str):
            ts = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        if ultimo_ts is None or ts > ultimo_ts:
            ultimo_ts = ts

        disp_id = dispositivo["id"] if dispositivo else p.get("dispositivo_id")

        res = (await db.execute(
            text("""
                INSERT INTO tms_posicion_gps (
                    viaje_id, vehiculo_id, dispositivo_id, lat, lng, geom,
                    velocidad_kmh, rumbo_grados, precision_m, altitud_m,
                    timestamp_dispositivo, calidad, fuente
                )
                VALUES (
                    :viaje_id, :vehiculo_id, :dispositivo_id, :lat, :lng,
                    ST_SetSRID(ST_MakePoint(:lng, :lat), 4326),
                    :vel, :rumbo, :prec, :alt,
                    :ts, 'VALIDO', :fuente
                )
                ON CONFLICT (COALESCE(dispositivo_id, 0), vehiculo_id, timestamp_dispositivo)
                DO NOTHING
                RETURNING id
            """),
            {
                "viaje_id": viaje_id,
                "vehiculo_id": vehiculo_id,
                "dispositivo_id": disp_id,
                "lat": lat,
                "lng": lng,
                "vel": p.get("velocidad_kmh"),
                "rumbo": p.get("rumbo_grados") if p.get("rumbo_grados") is not None else p.get("heading"),
                "prec": p.get("precision_m") if p.get("precision_m") is not None else p.get("accuracy"),
                "alt": p.get("altitud_m"),
                "ts": ts,
                "fuente": fuente[:25],
            },
        )).scalar_one_or_none()

        if res is None:
            duplicadas += 1
            continue

        pos_id = int(res)
        insertadas += 1
        ids_creados.append(pos_id)

        if viaje_id is not None and trazado_id is not None:
            await db.execute(
                text("""
                    INSERT INTO tms_cola_cumplimiento (viaje_id, posicion_id, estado)
                    VALUES (:viaje_id, :pos_id, 'PENDIENTE')
                """),
                {"viaje_id": viaje_id, "pos_id": pos_id},
            )
            encoladas += 1

    if dispositivo and ultimo_ts is not None:
        await db.execute(
            text("""
                UPDATE tms_dispositivo_gps
                SET ultimo_reporte_en = GREATEST(COALESCE(ultimo_reporte_en, :ts), :ts),
                    updated_at = now()
                WHERE id = :id
            """),
            {"ts": ultimo_ts, "id": dispositivo["id"]},
        )

    return {
        "recibidas": len(posiciones),
        "insertadas": insertadas,
        "duplicadas": duplicadas,
        "encoladas": encoladas,
        "ids": ids_creados,
    }
