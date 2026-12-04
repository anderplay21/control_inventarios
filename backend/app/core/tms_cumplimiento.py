"""Motor de cumplimiento de viajes contra geocercas en corredor (TMS · Fase 5).

Evalúa cada posición GPS en PostGIS (`EPSG:9377`) con:
  1. Filtro de ruido GPS (`precision_m > umbral` o salto de velocidad imposible `> 150 km/h`).
  2. Máquina de estados con histéresis (`EN_RUTA` -> `SOSPECHA_DESVIO` -> `DESVIO_CONFIRMADO` -> `REINCORPORACION`).
  3. Detección de retroceso sostenido sobre el eje del trazado (`ST_LineLocatePoint`).
  4. Detección de entrada en `ZONA_PROHIBIDA` y permanencia en `PARADA_AUTORIZADA`.
  5. Map matching condicional con Valhalla (`/trace_attributes`) solo al confirmar desvío ambiguo.
  6. Detección periódica de pérdida de señal GPS (`GPS_SIN_COMUNICACION`).
  7. Cola segura multi-worker con `FOR UPDATE SKIP LOCKED` (igual que `core/reuniones/cola.py`).
"""
from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

log = logging.getLogger(__name__)

INTERVALO_COLA_S = 3
INTERVALO_SIN_SENAL_S = 60
PRESTAMO_S = 120
MAX_INTENTOS = 5

NUEVOS_TIPOS_ALERTA = (
    "SOSPECHA_DESVIO",
    "DESVIO_CONFIRMADO",
    "REINCORPORACION",
    "RETROCESO",
    "GPS_SIN_COMUNICACION",
)


@dataclass(frozen=True)
class UmbralesCumplimiento:
    accuracy_max_m: float = 80.0
    velocidad_max_salto_kmh: float = 150.0
    histeresis_puntos: int = 3
    histeresis_segundos: float = 45.0
    tolerancia_reincorporacion_m: float = 20.0
    retroceso_min_m: float = 500.0
    sin_comunicacion_min: float = 15.0


async def asegurar_tablas_cumplimiento(conn: AsyncConnection) -> None:
    """Crea tablas de estado/eventos de cumplimiento y extiende `tms_tipo_alerta_enum`."""
    # Extender enum de alertas de forma idempotente si ya existe en el esquema
    enum_existe = (await conn.execute(text(
        "SELECT 1 FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace "
        "WHERE t.typname = 'tms_tipo_alerta_enum' AND n.nspname = current_schema()"
    ))).scalar_one_or_none()
    if enum_existe:
        for val in NUEVOS_TIPOS_ALERTA:
            await conn.execute(text(
                f"ALTER TYPE tms_tipo_alerta_enum ADD VALUE IF NOT EXISTS '{val}'"
            ))

    await conn.execute(text("""
        CREATE TABLE IF NOT EXISTS tms_estado_cumplimiento (
            viaje_id             INTEGER PRIMARY KEY REFERENCES tms_viaje(id) ON DELETE CASCADE,
            estado               VARCHAR(30) NOT NULL DEFAULT 'EN_RUTA',
            fraccion_avance      DOUBLE PRECISION NOT NULL DEFAULT 0,
            max_fraccion_avance  DOUBLE PRECISION NOT NULL DEFAULT 0,
            distancia_corredor_m DOUBLE PRECISION NOT NULL DEFAULT 0,
            ultima_lat           DOUBLE PRECISION,
            ultima_lng           DOUBLE PRECISION,
            posicion_id_ultima   BIGINT,
            ultimo_gps_en        TIMESTAMPTZ,
            inicio_sospecha_en   TIMESTAMPTZ,
            conteo_puntos_fuera  INTEGER NOT NULL DEFAULT 0,
            retroceso_reportado  BOOLEAN NOT NULL DEFAULT false,
            actualizado_en       TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """))

    await conn.execute(text("""
        CREATE TABLE IF NOT EXISTS tms_evento_cumplimiento (
            id                   BIGSERIAL PRIMARY KEY,
            viaje_id             INTEGER NOT NULL REFERENCES tms_viaje(id) ON DELETE CASCADE,
            posicion_id          BIGINT REFERENCES tms_posicion_gps(id) ON DELETE SET NULL,
            tipo                 VARCHAR(35) NOT NULL,
            lat                  DOUBLE PRECISION,
            lng                  DOUBLE PRECISION,
            distancia_corredor_m DOUBLE PRECISION,
            alerta_id            INTEGER,
            detalle              JSONB NOT NULL DEFAULT '{}'::jsonb,
            timestamp            TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """))
    await conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_tms_evento_cumplimiento_viaje "
        "ON tms_evento_cumplimiento (viaje_id, timestamp DESC)"
    ))


async def cargar_umbrales_empresa(db: AsyncSession) -> UmbralesCumplimiento:
    """Lee umbrales configurados en `tms_parametro` (si la tabla existe) o usa defaults."""
    base = UmbralesCumplimiento()
    try:
        rows = (await db.execute(text(
            "SELECT clave, valor FROM tms_parametro WHERE clave LIKE 'geocerca_%'"
        ))).all()
    except Exception:
        return base

    mapa = {str(k): str(v) for k, v in rows if v is not None}

    def _f(clave: str, defecto: float) -> float:
        try:
            return float(mapa[clave]) if clave in mapa else defecto
        except (TypeError, ValueError):
            return defecto

    def _i(clave: str, defecto: int) -> int:
        try:
            return int(float(mapa[clave])) if clave in mapa else defecto
        except (TypeError, ValueError):
            return defecto

    return UmbralesCumplimiento(
        accuracy_max_m=_f("geocerca_accuracy_max_m", base.accuracy_max_m),
        velocidad_max_salto_kmh=_f("geocerca_velocidad_max_salto_kmh", base.velocidad_max_salto_kmh),
        histeresis_puntos=_i("geocerca_histeresis_puntos", base.histeresis_puntos),
        histeresis_segundos=_f("geocerca_histeresis_segundos", base.histeresis_segundos),
        tolerancia_reincorporacion_m=_f("geocerca_tolerancia_reincorporacion_m", base.tolerancia_reincorporacion_m),
        retroceso_min_m=_f("geocerca_retroceso_min_m", base.retroceso_min_m),
        sin_comunicacion_min=_f("geocerca_sin_comunicacion_min", base.sin_comunicacion_min),
    )


async def _crear_alerta_sin_duplicar(
    db: AsyncSession,
    *,
    viaje_id: int,
    vehiculo_id: Optional[int],
    tipo: str,
    nivel: str,
    mensaje: str,
) -> Optional[int]:
    """Inserta en `tms_alerta` si la tabla existe y no hay alerta abierta idéntica."""
    existe_tabla = (await db.execute(text("SELECT to_regclass('tms_alerta')"))).scalar_one_or_none()
    if existe_tabla is None:
        return None
    abierta = (await db.execute(
        text("""
            SELECT id FROM tms_alerta
            WHERE viaje_id = :vid AND tipo::text = :tipo AND leida = false
            LIMIT 1
        """),
        {"vid": viaje_id, "tipo": tipo},
    )).scalar_one_or_none()
    if abierta is not None:
        return int(abierta)

    alerta_id = (await db.execute(
        text("""
            INSERT INTO tms_alerta (tipo, nivel, mensaje, viaje_id, vehiculo_id, leida, fecha_alerta)
            VALUES (CAST(:tipo AS tms_tipo_alerta_enum), CAST(:nivel AS tms_nivel_alerta_enum),
                    :msg, :vid, :veh, false, now())
            RETURNING id
        """),
        {"tipo": tipo, "nivel": nivel, "msg": mensaje[:500], "vid": viaje_id, "veh": vehiculo_id},
    )).scalar_one()
    return int(alerta_id)


async def _cerrar_alertas_abiertas(db: AsyncSession, viaje_id: int, tipos: tuple[str, ...]) -> None:
    existe_tabla = (await db.execute(text("SELECT to_regclass('tms_alerta')"))).scalar_one_or_none()
    if existe_tabla is None:
        return
    await db.execute(
        text("""
            UPDATE tms_alerta
            SET leida = true
            WHERE viaje_id = :vid AND leida = false AND tipo::text = ANY(:tipos)
        """),
        {"vid": viaje_id, "tipos": list(tipos)},
    )


async def _registrar_evento(
    db: AsyncSession,
    *,
    viaje_id: int,
    posicion_id: Optional[int],
    tipo: str,
    lat: Optional[float],
    lng: Optional[float],
    distancia_m: Optional[float],
    alerta_id: Optional[int],
    detalle: Optional[Dict[str, Any]] = None,
    ts: Optional[datetime] = None,
) -> None:
    await db.execute(
        text("""
            INSERT INTO tms_evento_cumplimiento (
                viaje_id, posicion_id, tipo, lat, lng,
                distancia_corredor_m, alerta_id, detalle, timestamp
            )
            VALUES (
                :vid, :pid, :tipo, :lat, :lng,
                :dist, :aid, CAST(:det AS jsonb), COALESCE(:ts, now())
            )
        """),
        {
            "vid": viaje_id,
            "pid": posicion_id,
            "tipo": tipo,
            "lat": lat,
            "lng": lng,
            "dist": distancia_m,
            "aid": alerta_id,
            "det": json.dumps(detalle or {}),
            "ts": ts,
        },
    )


async def _intentar_map_matching(db: AsyncSession, viaje_id: int) -> Optional[Dict[str, Any]]:
    """Consulta Valhalla `/trace_attributes` solo si `VALHALLA_URL` está configurado."""
    from app.core.config import settings
    if not settings.VALHALLA_URL.strip():
        return None
    try:
        from app.core.tms_routing import emparejar_traza_valhalla
        rows = (await db.execute(
            text("""
                SELECT lat, lng, EXTRACT(EPOCH FROM timestamp_dispositivo)
                FROM tms_posicion_gps
                WHERE viaje_id = :vid AND calidad = 'VALIDO'
                ORDER BY timestamp_dispositivo DESC
                LIMIT 6
            """),
            {"vid": viaje_id},
        )).all()
        if len(rows) < 2:
            return None
        pts = [{"lat": float(r[0]), "lng": float(r[1]), "time": int(r[2])} for r in reversed(rows)]
        return await emparejar_traza_valhalla(pts)
    except Exception as exc:
        log.debug("Map matching condicional omitido para viaje %s: %s", viaje_id, exc)
        return None


async def evaluar_posicion(
    db: AsyncSession,
    *,
    viaje_id: int,
    posicion_id: int,
    umbrales: Optional[UmbralesCumplimiento] = None,
) -> Dict[str, Any]:
    """Evalúa una posición GPS contra la geocerca aprobada del viaje y actualiza estado."""
    cfg = umbrales or await cargar_umbrales_empresa(db)

    pos = (await db.execute(
        text("""
            SELECT p.id, p.lat, p.lng, p.precision_m, p.velocidad_kmh,
                   p.timestamp_dispositivo, p.vehiculo_id,
                   v.ruta_trazado_id, v.codigo
            FROM tms_posicion_gps p
            JOIN tms_viaje v ON v.id = :vid
            WHERE p.id = :pid
        """),
        {"vid": viaje_id, "pid": posicion_id},
    )).first()
    if not pos:
        return {"evaluado": False, "motivo": "posicion_no_encontrada"}

    _, lat, lng, prec_m, vel_kmh, ts_gps, vehiculo_id, trazado_id, codigo_viaje = pos
    if not trazado_id:
        return {"evaluado": False, "motivo": "sin_geocerca"}

    # 1. Filtro de ruido por precisión GPS
    if prec_m is not None and float(prec_m) > cfg.accuracy_max_m:
        await db.execute(
            text("UPDATE tms_posicion_gps SET calidad = 'DESCARTADO_RUIDO' WHERE id = :pid"),
            {"pid": posicion_id},
        )
        return {"evaluado": False, "motivo": "descartado_precision", "precision_m": float(prec_m)}

    # Leer estado anterior del viaje
    prev = (await db.execute(
        text("""
            SELECT estado, fraccion_avance, max_fraccion_avance, ultima_lat, ultima_lng,
                   ultimo_gps_en, inicio_sospecha_en, conteo_puntos_fuera, retroceso_reportado
            FROM tms_estado_cumplimiento
            WHERE viaje_id = :vid
        """),
        {"vid": viaje_id},
    )).first()

    # 2. Filtro de salto de velocidad imposible respecto a la última posición válida
    if prev and prev[3] is not None and prev[4] is not None and prev[5] is not None:
        dt_s = (ts_gps - prev[5]).total_seconds()
        if dt_s < -60:
            # Punto muy antiguo fuera de orden: no retrocede el estado vivo
            return {"evaluado": False, "motivo": "fuera_de_orden"}
        if dt_s > 0:
            salto_m = float((await db.execute(
                text("""
                    SELECT ST_Distance(
                        ST_Transform(ST_SetSRID(ST_MakePoint(:lng0, :lat0), 4326), 9377),
                        ST_Transform(ST_SetSRID(ST_MakePoint(:lng1, :lat1), 4326), 9377)
                    )
                """),
                {"lng0": float(prev[4]), "lat0": float(prev[3]), "lng1": float(lng), "lat1": float(lat)},
            )).scalar_one())
            vel_implicita = (salto_m / 1000.0) / (dt_s / 3600.0)
            if salto_m > 300.0 and vel_implicita > cfg.velocidad_max_salto_kmh:
                await db.execute(
                    text("UPDATE tms_posicion_gps SET calidad = 'DESCARTADO_RUIDO' WHERE id = :pid"),
                    {"pid": posicion_id},
                )
                return {
                    "evaluado": False,
                    "motivo": "descartado_salto_velocidad",
                    "velocidad_implicita_kmh": round(vel_implicita, 1),
                }

    # 3. Evaluación espacial en PostGIS (EPSG:9377)
    eval_row = (await db.execute(
        text("""
            WITH pt AS (
                SELECT ST_SetSRID(ST_MakePoint(:lng, :lat), 4326) AS g4326,
                       ST_Transform(ST_SetSRID(ST_MakePoint(:lng, :lat), 4326), 9377) AS g9377
            )
            SELECT
                c.id AS corredor_id,
                t.distancia_m,
                ST_Contains(c.poligono_corredor, pt.g4326) AS dentro,
                ST_Distance(pt.g9377, ST_Transform(c.poligono_corredor, 9377)) AS dist_m,
                ST_Distance(pt.g9377, ST_Boundary(ST_Transform(c.poligono_corredor, 9377))) AS dist_borde_m,
                ST_LineLocatePoint(t.geom, pt.g4326) AS fraccion
            FROM tms_ruta_trazado t
            JOIN tms_geocerca_corredor c ON c.trazado_id = t.id
            CROSS JOIN pt
            WHERE t.id = :tid
        """),
        {"lng": float(lng), "lat": float(lat), "tid": int(trazado_id)},
    )).first()
    if not eval_row:
        return {"evaluado": False, "motivo": "corredor_no_encontrado"}

    corredor_id = int(eval_row[0])
    dist_total_m = float(eval_row[1] or 0.0)
    dentro = bool(eval_row[2])
    dist_corredor_m = round(float(eval_row[3] or 0.0), 1)
    dist_borde_m = round(float(eval_row[4] or 0.0), 1)
    fraccion = float(eval_row[5] or 0.0)

    # Revisar zonas especiales del corredor (prohibidas / paradas autorizadas)
    zonas_hit = (await db.execute(
        text("""
            SELECT tipo, nombre
            FROM tms_zona_ruta
            WHERE corredor_id = :cid
              AND ST_Contains(geom, ST_SetSRID(ST_MakePoint(:lng, :lat), 4326))
        """),
        {"cid": corredor_id, "lng": float(lng), "lat": float(lat)},
    )).all()
    zona_prohibida = next((z[1] for z in zonas_hit if z[0] == "ZONA_PROHIBIDA"), None)
    parada_autorizada = next((z[1] for z in zonas_hit if z[0] == "PARADA_AUTORIZADA"), None)

    estado_prev = prev[0] if prev else "EN_RUTA"
    max_frac_prev = float(prev[2]) if prev else 0.0
    inicio_sospecha = prev[6] if prev else None
    conteo_fuera = int(prev[7]) if prev else 0
    retroceso_rep = bool(prev[8]) if prev else False

    nuevo_estado = estado_prev
    eventos_disparados: List[str] = []

    # Recuperación tras SIN_COMUNICACION
    if estado_prev == "SIN_COMUNICACION":
        await _cerrar_alertas_abiertas(db, viaje_id, ("GPS_SIN_COMUNICACION", "SIN_GPS"))
        await _registrar_evento(
            db, viaje_id=viaje_id, posicion_id=posicion_id, tipo="RECUPERACION_GPS",
            lat=lat, lng=lng, distancia_m=dist_corredor_m, alerta_id=None, ts=ts_gps,
        )
        eventos_disparados.append("RECUPERACION_GPS")
        estado_prev = "EN_RUTA"
        nuevo_estado = "EN_RUTA"

    # 4. Máquina de estados
    if zona_prohibida is not None:
        nuevo_estado = "EN_ZONA_PROHIBIDA"
        if estado_prev != "EN_ZONA_PROHIBIDA":
            aid = await _crear_alerta_sin_duplicar(
                db, viaje_id=viaje_id, vehiculo_id=vehiculo_id,
                tipo="DESVIO_CONFIRMADO", nivel="CRITICA",
                mensaje=f"Viaje {codigo_viaje}: ingreso a zona prohibida «{zona_prohibida}».",
            )
            await _registrar_evento(
                db, viaje_id=viaje_id, posicion_id=posicion_id, tipo="ENTRADA_ZONA_PROHIBIDA",
                lat=lat, lng=lng, distancia_m=dist_corredor_m, alerta_id=aid,
                detalle={"zona": zona_prohibida}, ts=ts_gps,
            )
            eventos_disparados.append("ENTRADA_ZONA_PROHIBIDA")
    elif not dentro:
        conteo_fuera += 1
        if inicio_sospecha is None:
            inicio_sospecha = ts_gps
        segundos_fuera = max(0.0, (ts_gps - inicio_sospecha).total_seconds())

        if estado_prev == "DESVIO_CONFIRMADO":
            nuevo_estado = "DESVIO_CONFIRMADO"
        elif conteo_fuera >= cfg.histeresis_puntos or segundos_fuera >= cfg.histeresis_segundos:
            nuevo_estado = "DESVIO_CONFIRMADO"
            mm = await _intentar_map_matching(db, viaje_id)
            aid = await _crear_alerta_sin_duplicar(
                db, viaje_id=viaje_id, vehiculo_id=vehiculo_id,
                tipo="DESVIO_CONFIRMADO", nivel="CRITICA",
                mensaje=(
                    f"Viaje {codigo_viaje}: desvío confirmado a {dist_corredor_m:.0f} m "
                    f"fuera del corredor ({conteo_fuera} reportes / {int(segundos_fuera)} s)."
                ),
            )
            await _registrar_evento(
                db, viaje_id=viaje_id, posicion_id=posicion_id, tipo="DESVIO_CONFIRMADO",
                lat=lat, lng=lng, distancia_m=dist_corredor_m, alerta_id=aid,
                detalle={
                    "conteo_puntos_fuera": conteo_fuera,
                    "segundos_fuera": round(segundos_fuera, 1),
                    "map_matching": bool(mm),
                },
                ts=ts_gps,
            )
            eventos_disparados.append("DESVIO_CONFIRMADO")
        else:
            nuevo_estado = "SOSPECHA_DESVIO"
            if estado_prev != "SOSPECHA_DESVIO":
                aid = await _crear_alerta_sin_duplicar(
                    db, viaje_id=viaje_id, vehiculo_id=vehiculo_id,
                    tipo="SOSPECHA_DESVIO", nivel="MEDIA",
                    mensaje=f"Viaje {codigo_viaje}: posible desvío ({dist_corredor_m:.0f} m fuera del corredor).",
                )
                await _registrar_evento(
                    db, viaje_id=viaje_id, posicion_id=posicion_id, tipo="SOSPECHA_DESVIO",
                    lat=lat, lng=lng, distancia_m=dist_corredor_m, alerta_id=aid, ts=ts_gps,
                )
                eventos_disparados.append("SOSPECHA_DESVIO")
    else:
        # Dentro del corredor
        dentro_con_margen = dist_borde_m >= cfg.tolerancia_reincorporacion_m or parada_autorizada is not None
        if estado_prev in ("DESVIO_CONFIRMADO", "SOSPECHA_DESVIO", "EN_ZONA_PROHIBIDA"):
            if dentro_con_margen or estado_prev == "SOSPECHA_DESVIO":
                conteo_fuera = 0
                inicio_sospecha = None
                nuevo_estado = "EN_PARADA_AUTORIZADA" if parada_autorizada else "EN_RUTA"
                await _cerrar_alertas_abiertas(db, viaje_id, ("SOSPECHA_DESVIO", "DESVIO_CONFIRMADO"))
                if estado_prev in ("DESVIO_CONFIRMADO", "EN_ZONA_PROHIBIDA"):
                    aid = await _crear_alerta_sin_duplicar(
                        db, viaje_id=viaje_id, vehiculo_id=vehiculo_id,
                        tipo="REINCORPORACION", nivel="INFO",
                        mensaje=f"Viaje {codigo_viaje}: vehículo reincorporado al corredor autorizado.",
                    )
                    await _registrar_evento(
                        db, viaje_id=viaje_id, posicion_id=posicion_id, tipo="REINCORPORACION",
                        lat=lat, lng=lng, distancia_m=0.0, alerta_id=aid, ts=ts_gps,
                    )
                    eventos_disparados.append("REINCORPORACION")
        else:
            conteo_fuera = 0
            inicio_sospecha = None
            nuevo_estado = "EN_PARADA_AUTORIZADA" if parada_autorizada else "EN_RUTA"

        # 5. Detección de retroceso sostenido sobre el trazado
        if dist_total_m > 0 and max_frac_prev > fraccion:
            retroceso_m = (max_frac_prev - fraccion) * dist_total_m
            if retroceso_m >= cfg.retroceso_min_m and not retroceso_rep:
                retroceso_rep = True
                aid = await _crear_alerta_sin_duplicar(
                    db, viaje_id=viaje_id, vehiculo_id=vehiculo_id,
                    tipo="RETROCESO", nivel="ALTA",
                    mensaje=f"Viaje {codigo_viaje}: retroceso detectado de {retroceso_m:.0f} m sobre la ruta.",
                )
                await _registrar_evento(
                    db, viaje_id=viaje_id, posicion_id=posicion_id, tipo="RETROCESO",
                    lat=lat, lng=lng, distancia_m=0.0, alerta_id=aid,
                    detalle={"retroceso_m": round(retroceso_m, 1)}, ts=ts_gps,
                )
                eventos_disparados.append("RETROCESO")
        elif fraccion >= max_frac_prev:
            retroceso_rep = False

    max_frac_nuevo = max(max_frac_prev, fraccion) if dentro else max_frac_prev

    # Upsert estado de cumplimiento del viaje
    await db.execute(
        text("""
            INSERT INTO tms_estado_cumplimiento (
                viaje_id, estado, fraccion_avance, max_fraccion_avance,
                distancia_corredor_m, ultima_lat, ultima_lng, posicion_id_ultima,
                ultimo_gps_en, inicio_sospecha_en, conteo_puntos_fuera,
                retroceso_reportado, actualizado_en
            )
            VALUES (
                :vid, :estado, :frac, :max_frac,
                :dist, :lat, :lng, :pid,
                :ts, :ini_sosp, :conteo,
                :retro, now()
            )
            ON CONFLICT (viaje_id) DO UPDATE SET
                estado = EXCLUDED.estado,
                fraccion_avance = EXCLUDED.fraccion_avance,
                max_fraccion_avance = EXCLUDED.max_fraccion_avance,
                distancia_corredor_m = EXCLUDED.distancia_corredor_m,
                ultima_lat = EXCLUDED.ultima_lat,
                ultima_lng = EXCLUDED.ultima_lng,
                posicion_id_ultima = EXCLUDED.posicion_id_ultima,
                ultimo_gps_en = EXCLUDED.ultimo_gps_en,
                inicio_sospecha_en = EXCLUDED.inicio_sospecha_en,
                conteo_puntos_fuera = EXCLUDED.conteo_puntos_fuera,
                retroceso_reportado = EXCLUDED.retroceso_reportado,
                actualizado_en = now()
        """),
        {
            "vid": viaje_id,
            "estado": nuevo_estado,
            "frac": round(fraccion, 5),
            "max_frac": round(max_frac_nuevo, 5),
            "dist": dist_corredor_m,
            "lat": float(lat),
            "lng": float(lng),
            "pid": posicion_id,
            "ts": ts_gps,
            "ini_sosp": inicio_sospecha,
            "conteo": conteo_fuera,
            "retro": retroceso_rep,
        },
    )

    return {
        "evaluado": True,
        "estado": nuevo_estado,
        "dentro_corredor": dentro,
        "distancia_corredor_m": dist_corredor_m,
        "fraccion_avance": round(fraccion, 5),
        "eventos": eventos_disparados,
    }


async def verificar_perdida_senal(
    db: AsyncSession,
    *,
    ahora: Optional[datetime] = None,
    umbrales: Optional[UmbralesCumplimiento] = None,
) -> List[int]:
    """Detecta viajes EN_TRANSITO con geocerca que superaron el límite sin señal GPS."""
    cfg = umbrales or await cargar_umbrales_empresa(db)
    ref = ahora or datetime.now(timezone.utc)
    limite = ref - timedelta(minutes=cfg.sin_comunicacion_min)

    rows = (await db.execute(
        text("""
            SELECT v.id, v.codigo, v.vehiculo_id, e.ultima_lat, e.ultima_lng,
                   COALESCE(e.ultimo_gps_en, v.fecha_real_cargue, v.created_at) AS ultimo_ts
            FROM tms_viaje v
            LEFT JOIN tms_estado_cumplimiento e ON e.viaje_id = v.id
            WHERE v.estado = 'EN_TRANSITO'
              AND v.deleted_at IS NULL
              AND v.ruta_trazado_id IS NOT NULL
              AND COALESCE(e.estado, 'EN_RUTA') <> 'SIN_COMUNICACION'
              AND COALESCE(e.ultimo_gps_en, v.fecha_real_cargue, v.created_at) < :limite
        """),
        {"limite": limite},
    )).all()

    afectados: List[int] = []
    for vid, codigo, veh_id, ulat, ulng, ultimo_ts in rows:
        mins = int(max(1, (ref - ultimo_ts).total_seconds() // 60)) if ultimo_ts else int(cfg.sin_comunicacion_min)
        aid = await _crear_alerta_sin_duplicar(
            db, viaje_id=int(vid), vehiculo_id=veh_id,
            tipo="GPS_SIN_COMUNICACION", nivel="ALTA",
            mensaje=f"Viaje {codigo}: sin señal GPS hace {mins} minutos.",
        )
        await db.execute(
            text("""
                INSERT INTO tms_estado_cumplimiento (viaje_id, estado, actualizado_en)
                VALUES (:vid, 'SIN_COMUNICACION', now())
                ON CONFLICT (viaje_id) DO UPDATE SET estado = 'SIN_COMUNICACION', actualizado_en = now()
            """),
            {"vid": int(vid)},
        )
        await _registrar_evento(
            db, viaje_id=int(vid), posicion_id=None, tipo="GPS_SIN_COMUNICACION",
            lat=ulat, lng=ulng, distancia_m=None, alerta_id=aid,
            detalle={"minutos_sin_senal": mins}, ts=ref,
        )
        afectados.append(int(vid))
    return afectados


# ─── Worker multi-proceso `FOR UPDATE SKIP LOCKED` ─────────────────────────────

_RECLAMAR_TRABAJO = text("""
    UPDATE tms_cola_cumplimiento
       SET intentos = intentos + 1,
           siguiente_intento = now() + make_interval(secs => :prestamo)
     WHERE id = (
         SELECT id FROM tms_cola_cumplimiento
         WHERE estado = 'PENDIENTE' AND siguiente_intento <= now()
         ORDER BY siguiente_intento, id
         FOR UPDATE SKIP LOCKED
         LIMIT 1
     )
 RETURNING id, viaje_id, posicion_id, intentos
""")


async def procesar_uno_esquema(esquema: str) -> bool:
    """Reclama y evalúa un trabajo pendiente en `esquema`. Devuelve True si procesó alguno."""
    from app.core.database import AsyncSessionLocal

    async with AsyncSessionLocal(info={"esquema": esquema}) as db:
        fila = (await db.execute(_RECLAMAR_TRABAJO, {"prestamo": PRESTAMO_S})).first()
        await db.commit()
    if not fila:
        return False

    trabajo_id, viaje_id, posicion_id, intentos = int(fila[0]), int(fila[1]), int(fila[2]), int(fila[3])
    async with AsyncSessionLocal(info={"esquema": esquema}) as db:
        try:
            await evaluar_posicion(db, viaje_id=viaje_id, posicion_id=posicion_id)
            await db.execute(
                text("UPDATE tms_cola_cumplimiento SET estado = 'HECHO' WHERE id = :id"),
                {"id": trabajo_id},
            )
            await db.commit()
        except Exception as exc:
            await db.rollback()
            estado_fin = "ERROR" if intentos >= MAX_INTENTOS else "PENDIENTE"
            async with AsyncSessionLocal(info={"esquema": esquema}) as db_err:
                await db_err.execute(
                    text("""
                        UPDATE tms_cola_cumplimiento
                        SET estado = :est,
                            ultimo_error = :err,
                            siguiente_intento = now() + make_interval(secs => :esp)
                        WHERE id = :id
                    """),
                    {"est": estado_fin, "err": str(exc)[:400], "esp": min(30 * intentos, 300), "id": trabajo_id},
                )
                await db_err.commit()
    return True


async def ciclo_cumplimiento() -> None:
    """Bucle de fondo lanzado en `lifespan` para procesar la cola de cumplimiento."""
    from app.core.database import AsyncSessionLocal, postgis_disponible
    from app.core.tenant import ESQUEMA_POR_DEFECTO

    ultimo_chequeo_senal = 0.0
    while True:
        try:
            if not postgis_disponible():
                await asyncio.sleep(30)
                continue

            esquemas = [ESQUEMA_POR_DEFECTO]
            try:
                async with AsyncSessionLocal(info={"esquema": ESQUEMA_POR_DEFECTO}) as db:
                    existe = (await db.execute(text("SELECT to_regclass('public.plataforma_cliente')"))).scalar()
                    if existe:
                        rows = (await db.execute(text(
                            "SELECT esquema FROM public.plataforma_cliente WHERE activo = true"
                        ))).all()
                        for (e,) in rows:
                            if e and e not in esquemas:
                                esquemas.append(e)
            except Exception:
                pass

            hubo_trabajo = False
            for esq in esquemas:
                try:
                    for _ in range(25):
                        if not await procesar_uno_esquema(esq):
                            break
                        hubo_trabajo = True
                except Exception as exc:
                    log.debug("Cola cumplimiento TMS omitida en %s: %s", esq, exc)

            ahora_mono = asyncio.get_running_loop().time()
            if ahora_mono - ultimo_chequeo_senal >= INTERVALO_SIN_SENAL_S:
                ultimo_chequeo_senal = ahora_mono
                for esq in esquemas:
                    try:
                        async with AsyncSessionLocal(info={"esquema": esq}) as db:
                            await verificar_perdida_senal(db)
                            await db.commit()
                    except Exception as exc:
                        log.debug("Chequeo sin señal TMS omitido en %s: %s", esq, exc)

            if not hubo_trabajo:
                await asyncio.sleep(INTERVALO_COLA_S)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            log.warning("Error en ciclo_cumplimiento TMS: %s", exc)
            await asyncio.sleep(10)
