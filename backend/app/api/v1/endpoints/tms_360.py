"""TMS Profundidad (Fase 2): Vistas 360 agregadas, acciones rápidas y emparejamiento asistido con GA (EAM)."""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user

logger = logging.getLogger(__name__)
router = APIRouter()


async def asegurar_esquema_tms_360(conn) -> None:
    """Migración idempotente y no destructiva para Fase 2 (vínculo GA e índices de rendimiento 360)."""
    stmts = [
        "ALTER TABLE IF EXISTS tms_vehiculo ADD COLUMN IF NOT EXISTS activo_id INTEGER",
        "CREATE INDEX IF NOT EXISTS ix_tms_vehiculo_activo_id ON tms_vehiculo (activo_id)",
        "CREATE INDEX IF NOT EXISTS ix_tms_evento_viaje_ts ON tms_evento (viaje_id, timestamp DESC)",
        "CREATE INDEX IF NOT EXISTS ix_tms_alerta_viaje_id ON tms_alerta (viaje_id)",
        "CREATE INDEX IF NOT EXISTS ix_tms_alerta_vehiculo_id ON tms_alerta (vehiculo_id)",
        "CREATE INDEX IF NOT EXISTS ix_tms_alerta_conductor_id ON tms_alerta (conductor_id)",
        "CREATE INDEX IF NOT EXISTS ix_tms_viaje_veh_estado ON tms_viaje (vehiculo_id, estado) WHERE deleted_at IS NULL",
        "CREATE INDEX IF NOT EXISTS ix_tms_viaje_cond_estado ON tms_viaje (conductor_hcm_id, estado) WHERE deleted_at IS NULL",
        "CREATE INDEX IF NOT EXISTS ix_tms_viaje_ruta_estado ON tms_viaje (ruta_id, estado) WHERE deleted_at IS NULL",
        "CREATE INDEX IF NOT EXISTS ix_tms_viaje_generador ON tms_viaje (generador_id) WHERE deleted_at IS NULL",
    ]
    for sql in stmts:
        try:
            async with conn.begin_nested():
                await conn.execute(text(sql))
        except Exception as exc:
            logger.debug("asegurar_esquema_tms_360 omitido (%s): %s", sql[:60], exc)


async def _tabla_existe(db: AsyncSession, tabla: str) -> bool:
    res = await db.execute(text("SELECT to_regclass(:t) IS NOT NULL"), {"t": tabla})
    return bool(res.scalar())


async def _columna_existe(db: AsyncSession, tabla: str, columna: str) -> bool:
    res = await db.execute(
        text(
            """
            SELECT EXISTS (
                SELECT 1
                FROM information_schema.columns
                WHERE table_schema = ANY(current_schemas(false))
                  AND table_name = :t
                  AND column_name = :c
            )
            """
        ),
        {"t": tabla, "c": columna},
    )
    return bool(res.scalar())


def _iso(v: Any) -> Optional[str]:
    if v is None:
        return None
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return str(v)


def _norm_placa(placa: Optional[str]) -> str:
    if not placa:
        return ""
    return re.sub(r"[^A-Z0-9]", "", placa.upper())


def _user_id(user: Any) -> Optional[int]:
    if isinstance(user, dict):
        return user.get("id")
    return getattr(user, "id", None)


def _user_nombre(user: Any) -> str:
    if isinstance(user, dict):
        return user.get("nombre_completo") or user.get("username") or "Usuario"
    return getattr(user, "nombre_completo", None) or getattr(user, "username", None) or "Usuario"


# ─────────────────────────────────────────────────────────────────────────────
# 1. VISTA 360 · VIAJE
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/360/viaje/{viaje_id}")
async def vista_360_viaje(
    viaje_id: int,
    seccion: str = Query("resumen", description="resumen|linea_tiempo|mapa|costos|documentos|todo"),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> Dict[str, Any]:
    tiene_gen = await _tabla_existe(db, "generadores_carga")
    tiene_hcm_cond = await _tabla_existe(db, "hcm_conductor")
    tiene_hcm_col = await _tabla_existe(db, "hcm_colaborador")
    tiene_rutas = await _tabla_existe(db, "tms_ruta")
    tiene_veh = await _tabla_existe(db, "tms_vehiculo")

    gen_select = "g.razon_social AS generador_nombre" if tiene_gen else "NULL::text AS generador_nombre"
    gen_join = "LEFT JOIN generadores_carga g ON g.id = v.generador_id" if tiene_gen else ""
    veh_select = "veh.placa AS vehiculo_placa, veh.tipo_vehiculo::text AS vehiculo_tipo, veh.estado_operativo::text AS vehiculo_estado" if tiene_veh else "NULL::text AS vehiculo_placa, NULL::text AS vehiculo_tipo, NULL::text AS vehiculo_estado"
    veh_join = "LEFT JOIN tms_vehiculo veh ON veh.id = v.vehiculo_id" if tiene_veh else ""
    ruta_select = "r.nombre AS ruta_nombre, r.codigo AS ruta_codigo" if tiene_rutas else "NULL::text AS ruta_nombre, NULL::text AS ruta_codigo"
    ruta_join = "LEFT JOIN tms_ruta r ON r.id = v.ruta_id" if tiene_rutas else ""
    if tiene_hcm_cond and tiene_hcm_col:
        cond_select = "TRIM(COALESCE(col.nombres,'') || ' ' || COALESCE(col.apellidos,'')) AS conductor_nombre, col.telefono AS conductor_telefono"
        cond_join = "LEFT JOIN hcm_conductor hc ON hc.id = v.conductor_hcm_id LEFT JOIN hcm_colaborador col ON col.id = hc.colaborador_id"
    else:
        cond_select = "NULL::text AS conductor_nombre, NULL::text AS conductor_telefono"
        cond_join = ""

    row = (
        await db.execute(
            text(
                f"""
                SELECT v.id, v.codigo, v.tipo_servicio::text AS tipo_servicio, v.estado::text AS estado,
                       v.vehiculo_id, v.conductor_hcm_id, v.generador_id, v.ruta_id, v.ruta_trazado_id,
                       v.origen_ciudad, v.origen_direccion, v.origen_lat, v.origen_lng,
                       v.destino_ciudad, v.destino_direccion, v.destino_lat, v.destino_lng,
                       v.fecha_programada_cargue, v.fecha_real_cargue,
                       v.fecha_programada_entrega, v.fecha_real_entrega,
                       v.distancia_km, v.peso_kg, v.volumen_m3, v.num_entregas,
                       v.descripcion_carga, v.valor_flete,
                       v.otif_on_time, v.otif_in_full, v.otif_motivo, v.notas, v.created_at,
                       {veh_select}, {cond_select}, {ruta_select}, {gen_select}
                FROM tms_viaje v
                {veh_join}
                {cond_join}
                {ruta_join}
                {gen_join}
                WHERE v.id = :vid AND v.deleted_at IS NULL
                """
            ),
            {"vid": viaje_id},
        )
    ).mappings().first()

    if not row:
        raise HTTPException(status_code=404, detail="Viaje no encontrado")

    # Contadores rápidos siempre disponibles en resumen
    cnt_alertas = 0
    if await _tabla_existe(db, "tms_alerta"):
        cnt_alertas = int(
            (
                await db.execute(
                    text("SELECT COUNT(*) FROM tms_alerta WHERE viaje_id = :vid AND COALESCE(estado, 'NUEVA') NOT IN ('CERRADA','DESCARTADA')"),
                    {"vid": viaje_id},
                )
            ).scalar()
            or 0
        )

    resumen = {
        "id": row["id"],
        "codigo": row["codigo"],
        "tipo_servicio": row["tipo_servicio"],
        "estado": row["estado"],
        "origen_ciudad": row["origen_ciudad"],
        "origen_direccion": row["origen_direccion"],
        "origen_lat": row["origen_lat"],
        "origen_lng": row["origen_lng"],
        "destino_ciudad": row["destino_ciudad"],
        "destino_direccion": row["destino_direccion"],
        "destino_lat": row["destino_lat"],
        "destino_lng": row["destino_lng"],
        "fecha_programada_cargue": _iso(row["fecha_programada_cargue"]),
        "fecha_real_cargue": _iso(row["fecha_real_cargue"]),
        "fecha_programada_entrega": _iso(row["fecha_programada_entrega"]),
        "fecha_real_entrega": _iso(row["fecha_real_entrega"]),
        "distancia_km": row["distancia_km"],
        "peso_kg": row["peso_kg"],
        "volumen_m3": row["volumen_m3"],
        "num_entregas": row["num_entregas"],
        "descripcion_carga": row["descripcion_carga"],
        "valor_flete": row["valor_flete"],
        "otif": {
            "on_time": row["otif_on_time"],
            "in_full": row["otif_in_full"],
            "motivo": row["otif_motivo"],
        },
        "notas": row["notas"],
        "alertas_abiertas": cnt_alertas,
        "vehiculo": {"id": row["vehiculo_id"], "placa": row["vehiculo_placa"], "tipo": row["vehiculo_tipo"], "estado": row["vehiculo_estado"]} if row["vehiculo_id"] else None,
        "conductor": {"id": row["conductor_hcm_id"], "nombre": row["conductor_nombre"] or f"Conductor #{row['conductor_hcm_id']}", "telefono": row["conductor_telefono"]} if row["conductor_hcm_id"] else None,
        "ruta": {"id": row["ruta_id"], "codigo": row["ruta_codigo"], "nombre": row["ruta_nombre"] or f"Ruta #{row['ruta_id']}", "trazado_id": row["ruta_trazado_id"]} if row["ruta_id"] else None,
        "cliente": {"id": row["generador_id"], "nombre": row["generador_nombre"] or f"Generador #{row['generador_id']}"} if row["generador_id"] else None,
    }

    resp: Dict[str, Any] = {"entidad": "viaje", "id": viaje_id, "seccion": seccion, "resumen": resumen}

    if seccion in ("linea_tiempo", "todo"):
        eventos_out: List[Dict[str, Any]] = []
        if await _tabla_existe(db, "tms_evento"):
            evs = (
                await db.execute(
                    text(
                        """
                        SELECT id, tipo_evento::text AS tipo, descripcion, latitud, longitud,
                               velocidad_kmh, timestamp
                        FROM tms_evento
                        WHERE viaje_id = :vid
                        ORDER BY timestamp DESC
                        LIMIT 80
                        """
                    ),
                    {"vid": viaje_id},
                )
            ).mappings().all()
            for e in evs:
                eventos_out.append(
                    {
                        "origen": "evento",
                        "id": e["id"],
                        "tipo": e["tipo"],
                        "titulo": e["tipo"],
                        "descripcion": e["descripcion"],
                        "lat": e["latitud"],
                        "lng": e["longitud"],
                        "velocidad_kmh": e["velocidad_kmh"],
                        "fecha": _iso(e["timestamp"]),
                    }
                )
        if await _tabla_existe(db, "tms_alerta"):
            als = (
                await db.execute(
                    text(
                        """
                        SELECT id, tipo::text AS tipo, nivel::text AS nivel, COALESCE(estado,'NUEVA') AS estado,
                               mensaje, fecha_alerta
                        FROM tms_alerta
                        WHERE viaje_id = :vid
                        ORDER BY fecha_alerta DESC
                        LIMIT 40
                        """
                    ),
                    {"vid": viaje_id},
                )
            ).mappings().all()
            for a in als:
                eventos_out.append(
                    {
                        "origen": "alerta",
                        "id": a["id"],
                        "tipo": a["tipo"],
                        "nivel": a["nivel"],
                        "estado": a["estado"],
                        "titulo": f"Alerta · {a['tipo']}",
                        "descripcion": a["mensaje"],
                        "fecha": _iso(a["fecha_alerta"]),
                    }
                )
        if await _tabla_existe(db, "tms_viaje_historial"):
            hist = (
                await db.execute(
                    text(
                        """
                        SELECT id, evento, detalle, estado_anterior, estado_nuevo, created_at
                        FROM tms_viaje_historial
                        WHERE viaje_id = :vid
                        ORDER BY created_at DESC
                        LIMIT 40
                        """
                    ),
                    {"vid": viaje_id},
                )
            ).mappings().all()
            for h in hist:
                eventos_out.append(
                    {
                        "origen": "historial",
                        "id": h["id"],
                        "tipo": h["evento"],
                        "titulo": h["evento"],
                        "descripcion": h["detalle"] or f"{h['estado_anterior'] or ''} → {h['estado_nuevo'] or ''}".strip(" →"),
                        "fecha": _iso(h["created_at"]),
                    }
                )
        eventos_out.sort(key=lambda x: x.get("fecha") or "", reverse=True)
        resp["linea_tiempo"] = eventos_out[:100]

    if seccion in ("mapa", "todo"):
        puntos: List[Dict[str, Any]] = []
        if await _tabla_existe(db, "tms_evento"):
            pts = (
                await db.execute(
                    text(
                        """
                        SELECT latitud, longitud, velocidad_kmh, timestamp
                        FROM tms_evento
                        WHERE viaje_id = :vid AND latitud IS NOT NULL AND longitud IS NOT NULL
                        ORDER BY timestamp DESC
                        LIMIT 120
                        """
                    ),
                    {"vid": viaje_id},
                )
            ).mappings().all()
            for p in reversed(pts):
                puntos.append(
                    {
                        "lat": float(p["latitud"]),
                        "lng": float(p["longitud"]),
                        "velocidad_kmh": p["velocidad_kmh"],
                        "fecha": _iso(p["timestamp"]),
                    }
                )
        resp["mapa"] = {
            "origen": {"lat": row["origen_lat"], "lng": row["origen_lng"], "ciudad": row["origen_ciudad"]} if row["origen_lat"] and row["origen_lng"] else None,
            "destino": {"lat": row["destino_lat"], "lng": row["destino_lng"], "ciudad": row["destino_ciudad"]} if row["destino_lat"] and row["destino_lng"] else None,
            "ultima_posicion": puntos[-1] if puntos else None,
            "recorrido": puntos,
        }

    if seccion in ("costos", "todo"):
        costo = None
        if await _tabla_existe(db, "tms_costo_viaje"):
            c = (
                await db.execute(
                    text(
                        """
                        SELECT combustible, peajes, viaticos, mantenimiento, otros, total_costos,
                               ingreso_flete, margen
                        FROM tms_costo_viaje
                        WHERE viaje_id = :vid
                        LIMIT 1
                        """
                    ),
                    {"vid": viaje_id},
                )
            ).mappings().first()
            if c:
                costo = dict(c)
        liq = None
        if await _tabla_existe(db, "tms_liquidacion"):
            l = (
                await db.execute(
                    text(
                        """
                        SELECT id, estado::text AS estado, valor_base, bonificaciones, deducciones,
                               anticipos, total_pagar, fecha_pago
                        FROM tms_liquidacion
                        WHERE viaje_id = :vid
                        ORDER BY id DESC
                        LIMIT 1
                        """
                    ),
                    {"vid": viaje_id},
                )
            ).mappings().first()
            if l:
                liq = {**dict(l), "fecha_pago": _iso(l["fecha_pago"])}
        resp["costos"] = {"costo": costo, "liquidacion": liq}

    if seccion in ("documentos", "todo"):
        docs: List[Dict[str, Any]] = []
        if await _tabla_existe(db, "tms_documento"):
            ds = (
                await db.execute(
                    text(
                        """
                        SELECT id, tipo_documento::text AS tipo, numero_documento, estado::text AS estado,
                               archivo_url, created_at
                        FROM tms_documento
                        WHERE viaje_id = :vid
                        ORDER BY created_at DESC
                        """
                    ),
                    {"vid": viaje_id},
                )
            ).mappings().all()
            docs = [{**dict(d), "created_at": _iso(d["created_at"])} for d in ds]
        pod = None
        if await _tabla_existe(db, "tms_pod"):
            p = (
                await db.execute(
                    text(
                        """
                        SELECT id, nombre_receptor, cedula_receptor, firma_url, foto_entrega_url,
                               fecha_entrega, observaciones
                        FROM tms_pod
                        WHERE viaje_id = :vid
                        ORDER BY id DESC
                        LIMIT 1
                        """
                    ),
                    {"vid": viaje_id},
                )
            ).mappings().first()
            if p:
                pod = {**dict(p), "fecha_entrega": _iso(p["fecha_entrega"])}
        resp["documentos"] = {"documentos": docs, "pod": pod}

    return resp


# ─────────────────────────────────────────────────────────────────────────────
# 2. VISTA 360 · VEHÍCULO (con cruce GA/EAM)
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/360/vehiculo/{vehiculo_id}")
async def vista_360_vehiculo(
    vehiculo_id: int,
    seccion: str = Query("resumen", description="resumen|viajes|ga|combustible|documentos|todo"),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> Dict[str, Any]:
    tiene_activo_col = await _columna_existe(db, "tms_vehiculo", "activo_id")
    sel_activo = "v.activo_id" if tiene_activo_col else "NULL::int AS activo_id"

    veh = (
        await db.execute(
            text(
                f"""
                SELECT v.id, v.placa, v.tipo_vehiculo::text AS tipo_vehiculo,
                       v.tipo_carroceria::text AS tipo_carroceria, v.marca, v.modelo, v.anio,
                       v.capacidad_kg, v.volumen_m3, v.estado_operativo::text AS estado_operativo,
                       v.propietario, {sel_activo}
                FROM tms_vehiculo v
                WHERE v.id = :vid AND v.deleted_at IS NULL
                """
            ),
            {"vid": vehiculo_id},
        )
    ).mappings().first()

    if not veh:
        raise HTTPException(status_code=404, detail="Vehículo no encontrado")

    # KPIs agregados en una sola consulta SQL
    kpis = (
        await db.execute(
            text(
                """
                SELECT
                    COUNT(*) AS total_viajes,
                    COUNT(*) FILTER (WHERE estado::text IN ('PROGRAMADO','ASIGNADO','EN_TRANSITO')) AS viajes_activos,
                    COALESCE(SUM(distancia_km), 0) AS km_totales
                FROM tms_viaje
                WHERE vehiculo_id = :vid AND deleted_at IS NULL
                """
            ),
            {"vid": vehiculo_id},
        )
    ).mappings().first()

    costo_total = 0.0
    if await _tabla_existe(db, "tms_costo_viaje"):
        costo_total = float(
            (
                await db.execute(
                    text(
                        """
                        SELECT COALESCE(SUM(c.total_costos), 0)
                        FROM tms_costo_viaje c
                        JOIN tms_viaje v ON v.id = c.viaje_id
                        WHERE v.vehiculo_id = :vid AND v.deleted_at IS NULL
                        """
                    ),
                    {"vid": vehiculo_id},
                )
            ).scalar()
            or 0.0
        )

    km_totales = float(kpis["km_totales"] or 0.0) if kpis else 0.0
    costo_por_km = round(costo_total / km_totales, 2) if km_totales > 0 else None

    alertas_abiertas = 0
    if await _tabla_existe(db, "tms_alerta"):
        alertas_abiertas = int(
            (
                await db.execute(
                    text("SELECT COUNT(*) FROM tms_alerta WHERE vehiculo_id = :vid AND COALESCE(estado,'NUEVA') NOT IN ('CERRADA','DESCARTADA')"),
                    {"vid": vehiculo_id},
                )
            ).scalar()
            or 0
        )

    activo_id = veh["activo_id"]
    activo_info = None
    if activo_id and await _tabla_existe(db, "eam_activo"):
        a = (
            await db.execute(
                text("SELECT id, codigo, nombre, placa, estado, kilometraje_actual FROM eam_activo WHERE id = :aid"),
                {"aid": activo_id},
            )
        ).mappings().first()
        if a:
            activo_info = dict(a)

    resumen = {
        **dict(veh),
        "total_viajes": int(kpis["total_viajes"] or 0) if kpis else 0,
        "viajes_activos": int(kpis["viajes_activos"] or 0) if kpis else 0,
        "km_totales": round(km_totales, 1),
        "costo_total": round(costo_total, 2),
        "costo_por_km": costo_por_km,
        "alertas_abiertas": alertas_abiertas,
        "activo_ga": activo_info,
    }

    resp: Dict[str, Any] = {"entidad": "vehiculo", "id": vehiculo_id, "seccion": seccion, "resumen": resumen}

    if seccion in ("viajes", "todo"):
        vs = (
            await db.execute(
                text(
                    """
                    SELECT id, codigo, estado::text AS estado, origen_ciudad, destino_ciudad,
                           fecha_programada_entrega, fecha_real_entrega, distancia_km, valor_flete
                    FROM tms_viaje
                    WHERE vehiculo_id = :vid AND deleted_at IS NULL
                    ORDER BY created_at DESC
                    LIMIT 30
                    """
                ),
                {"vid": vehiculo_id},
            )
        ).mappings().all()
        als = []
        if await _tabla_existe(db, "tms_alerta"):
            als_rows = (
                await db.execute(
                    text(
                        """
                        SELECT id, tipo::text AS tipo, nivel::text AS nivel, COALESCE(estado,'NUEVA') AS estado,
                               mensaje, fecha_alerta
                        FROM tms_alerta
                        WHERE vehiculo_id = :vid
                        ORDER BY fecha_alerta DESC
                        LIMIT 20
                        """
                    ),
                    {"vid": vehiculo_id},
                )
            ).mappings().all()
            als = [{**dict(a), "fecha_alerta": _iso(a["fecha_alerta"])} for a in als_rows]
        resp["viajes"] = {
            "items": [{**dict(x), "fecha_programada_entrega": _iso(x["fecha_programada_entrega"]), "fecha_real_entrega": _iso(x["fecha_real_entrega"])} for x in vs],
            "alertas": als,
        }

    if seccion in ("ga", "todo"):
        ga_data: Dict[str, Any] = {
            "vinculado": bool(activo_id),
            "activo": activo_info,
            "ordenes_abiertas": [],
            "proximo_preventivo": None,
            "llantas": [],
            "ultimo_aceite": None,
        }
        if activo_id:
            if await _tabla_existe(db, "eam_orden_trabajo"):
                ots = (
                    await db.execute(
                        text(
                            """
                            SELECT id, numero, estado, prioridad, descripcion, created_at
                            FROM eam_orden_trabajo
                            WHERE activo_id = :aid AND UPPER(COALESCE(estado,'')) NOT IN ('CERRADA','CANCELADA','COMPLETADA')
                            ORDER BY created_at DESC
                            LIMIT 15
                            """
                        ),
                        {"aid": activo_id},
                    )
                ).mappings().all()
                ga_data["ordenes_abiertas"] = [{**dict(o), "created_at": _iso(o["created_at"])} for o in ots]
            if await _tabla_existe(db, "eam_plan_activo") and await _tabla_existe(db, "eam_plan_mantenimiento"):
                try:
                    pm = (
                        await db.execute(
                            text(
                                """
                                SELECT pa.id, pm.nombre, pa.proxima_fecha, pa.proximo_kilometraje
                                FROM eam_plan_activo pa
                                JOIN eam_plan_mantenimiento pm ON pm.id = pa.plan_id
                                WHERE pa.activo_id = :aid AND COALESCE(pa.activo, true) = true
                                ORDER BY pa.proxima_fecha ASC NULLS LAST
                                LIMIT 1
                                """
                            ),
                            {"aid": activo_id},
                        )
                    ).mappings().first()
                    if pm:
                        ga_data["proximo_preventivo"] = {**dict(pm), "proxima_fecha": _iso(pm["proxima_fecha"])}
                except Exception:
                    pass
            if await _tabla_existe(db, "eam_neumatico"):
                try:
                    lls = (
                        await db.execute(
                            text(
                                """
                                SELECT id, codigo, posicion, estado, profundidad_actual, profundidad_diseño AS profundidad_diseno
                                FROM eam_neumatico
                                WHERE activo_id = :aid AND UPPER(COALESCE(estado,'')) IN ('MONTADO','EN_USO','INSTALADO')
                                ORDER BY posicion ASC NULLS LAST
                                LIMIT 24
                                """
                            ),
                            {"aid": activo_id},
                        )
                    ).mappings().all()
                    ga_data["llantas"] = [dict(ll) for ll in lls]
                except Exception:
                    pass
            if await _tabla_existe(db, "eam_muestra_aceite"):
                try:
                    ac = (
                        await db.execute(
                            text(
                                """
                                SELECT id, fecha_muestra, estado, diagnostico, observaciones
                                FROM eam_muestra_aceite
                                WHERE activo_id = :aid
                                ORDER BY fecha_muestra DESC NULLS LAST, id DESC
                                LIMIT 1
                                """
                            ),
                            {"aid": activo_id},
                        )
                    ).mappings().first()
                    if ac:
                        ga_data["ultimo_aceite"] = {**dict(ac), "fecha_muestra": _iso(ac["fecha_muestra"])}
                except Exception:
                    pass
        resp["ga"] = ga_data

    if seccion in ("combustible", "todo"):
        tanqueos: List[Dict[str, Any]] = []
        if activo_id and await _tabla_existe(db, "eam_registro_combustible"):
            try:
                cs = (
                    await db.execute(
                        text(
                            """
                            SELECT id, fecha, galones, costo_total, kilometraje, estacion
                            FROM eam_registro_combustible
                            WHERE activo_id = :aid
                            ORDER BY fecha DESC NULLS LAST
                            LIMIT 20
                            """
                        ),
                        {"aid": activo_id},
                    )
                ).mappings().all()
                tanqueos = [{**dict(c), "fecha": _iso(c["fecha"])} for c in cs]
            except Exception:
                pass
        resp["combustible"] = {"items": tanqueos}

    if seccion in ("documentos", "todo"):
        docs: List[Dict[str, Any]] = []
        if activo_id and await _tabla_existe(db, "eam_documento_activo"):
            try:
                ds = (
                    await db.execute(
                        text(
                            """
                            SELECT id, tipo, numero, fecha_vencimiento, estado
                            FROM eam_documento_activo
                            WHERE activo_id = :aid
                            ORDER BY fecha_vencimiento ASC NULLS LAST
                            LIMIT 20
                            """
                        ),
                        {"aid": activo_id},
                    )
                ).mappings().all()
                docs = [{**dict(d), "fecha_vencimiento": _iso(d["fecha_vencimiento"])} for d in ds]
            except Exception:
                pass
        resp["documentos"] = {"items": docs}

    return resp


# ─────────────────────────────────────────────────────────────────────────────
# 3. VISTA 360 · CONDUCTOR
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/360/conductor/{conductor_id}")
async def vista_360_conductor(
    conductor_id: int,
    seccion: str = Query("resumen", description="resumen|viajes|documentos|liquidaciones|todo"),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> Dict[str, Any]:
    if not await _tabla_existe(db, "hcm_conductor"):
        raise HTTPException(status_code=404, detail="Módulo de conductores no disponible")

    tiene_col = await _tabla_existe(db, "hcm_colaborador")
    if tiene_col:
        cond = (
            await db.execute(
                text(
                    """
                    SELECT hc.id, hc.num_licencia, hc.categoria_licencia, hc.fecha_vencimiento_licencia, hc.activo,
                           TRIM(COALESCE(c.nombres,'') || ' ' || COALESCE(c.apellidos,'')) AS nombre_completo,
                           c.telefono, c.correo, c.numero_documento
                    FROM hcm_conductor hc
                    LEFT JOIN hcm_colaborador c ON c.id = hc.colaborador_id
                    WHERE hc.id = :cid
                    """
                ),
                {"cid": conductor_id},
            )
        ).mappings().first()
    else:
        cond = (
            await db.execute(
                text(
                    """
                    SELECT id, num_licencia, NULL::text AS categoria_licencia, fecha_vencimiento_licencia, activo,
                           'Conductor #' || id::text AS nombre_completo,
                           NULL::text AS telefono, NULL::text AS correo, NULL::text AS numero_documento
                    FROM hcm_conductor
                    WHERE id = :cid
                    """
                ),
                {"cid": conductor_id},
            )
        ).mappings().first()

    if not cond:
        raise HTTPException(status_code=404, detail="Conductor no encontrado")

    kpis = (
        await db.execute(
            text(
                """
                SELECT
                    COUNT(*) AS total_viajes,
                    COUNT(*) FILTER (WHERE estado::text IN ('PROGRAMADO','ASIGNADO','EN_TRANSITO')) AS viajes_activos,
                    COUNT(*) FILTER (WHERE otif_on_time IS NOT NULL) AS otif_evaluados,
                    COUNT(*) FILTER (WHERE otif_on_time = true AND COALESCE(otif_in_full, true) = true) AS otif_cumplidos
                FROM tms_viaje
                WHERE conductor_hcm_id = :cid AND deleted_at IS NULL
                """
            ),
            {"cid": conductor_id},
        )
    ).mappings().first()

    otif_eval = int(kpis["otif_evaluados"] or 0) if kpis else 0
    otif_ok = int(kpis["otif_cumplidos"] or 0) if kpis else 0
    otif_pct = round(100.0 * otif_ok / otif_eval, 1) if otif_eval > 0 else None

    alertas_abiertas = 0
    if await _tabla_existe(db, "tms_alerta"):
        alertas_abiertas = int(
            (
                await db.execute(
                    text("SELECT COUNT(*) FROM tms_alerta WHERE conductor_id = :cid AND COALESCE(estado,'NUEVA') NOT IN ('CERRADA','DESCARTADA')"),
                    {"cid": conductor_id},
                )
            ).scalar()
            or 0
        )

    resumen = {
        **dict(cond),
        "fecha_vencimiento_licencia": _iso(cond["fecha_vencimiento_licencia"]),
        "total_viajes": int(kpis["total_viajes"] or 0) if kpis else 0,
        "viajes_activos": int(kpis["viajes_activos"] or 0) if kpis else 0,
        "otif_pct": otif_pct,
        "alertas_abiertas": alertas_abiertas,
    }

    resp: Dict[str, Any] = {"entidad": "conductor", "id": conductor_id, "seccion": seccion, "resumen": resumen}

    if seccion in ("viajes", "todo"):
        vs = (
            await db.execute(
                text(
                    """
                    SELECT v.id, v.codigo, v.estado::text AS estado, v.origen_ciudad, v.destino_ciudad,
                           v.fecha_programada_entrega, v.fecha_real_entrega, v.otif_on_time, v.otif_in_full,
                           v.vehiculo_id, veh.placa AS vehiculo_placa
                    FROM tms_viaje v
                    LEFT JOIN tms_vehiculo veh ON veh.id = v.vehiculo_id
                    WHERE v.conductor_hcm_id = :cid AND v.deleted_at IS NULL
                    ORDER BY v.created_at DESC
                    LIMIT 30
                    """
                ),
                {"cid": conductor_id},
            )
        ).mappings().all()
        novedades = []
        if await _tabla_existe(db, "tms_evento"):
            novs = (
                await db.execute(
                    text(
                        """
                        SELECT e.id, e.viaje_id, v.codigo AS viaje_codigo, e.tipo_evento::text AS tipo,
                               e.descripcion, e.timestamp
                        FROM tms_evento e
                        JOIN tms_viaje v ON v.id = e.viaje_id
                        WHERE v.conductor_hcm_id = :cid AND e.tipo_evento::text = 'NOVEDAD'
                        ORDER BY e.timestamp DESC
                        LIMIT 20
                        """
                    ),
                    {"cid": conductor_id},
                )
            ).mappings().all()
            novedades = [{**dict(n), "timestamp": _iso(n["timestamp"])} for n in novs]
        resp["viajes"] = {
            "items": [{**dict(x), "fecha_programada_entrega": _iso(x["fecha_programada_entrega"]), "fecha_real_entrega": _iso(x["fecha_real_entrega"])} for x in vs],
            "novedades": novedades,
        }

    if seccion in ("documentos", "todo"):
        docs = []
        if await _tabla_existe(db, "hcm_conductor_documento"):
            try:
                ds = (
                    await db.execute(
                        text(
                            """
                            SELECT id, tipo_documento, numero_documento, fecha_vencimiento, estado
                            FROM hcm_conductor_documento
                            WHERE conductor_id = :cid
                            ORDER BY fecha_vencimiento ASC NULLS LAST
                            """
                        ),
                        {"cid": conductor_id},
                    )
                ).mappings().all()
                docs = [{**dict(d), "fecha_vencimiento": _iso(d["fecha_vencimiento"])} for d in ds]
            except Exception:
                pass
        resp["documentos"] = {"items": docs}

    if seccion in ("liquidaciones", "todo"):
        liqs = []
        if await _tabla_existe(db, "tms_liquidacion"):
            ls = (
                await db.execute(
                    text(
                        """
                        SELECT l.id, l.viaje_id, v.codigo AS viaje_codigo, l.estado::text AS estado,
                               l.valor_base, l.bonificaciones, l.deducciones, l.total_pagar, l.fecha_pago
                        FROM tms_liquidacion l
                        JOIN tms_viaje v ON v.id = l.viaje_id
                        WHERE v.conductor_hcm_id = :cid
                        ORDER BY l.id DESC
                        LIMIT 20
                        """
                    ),
                    {"cid": conductor_id},
                )
            ).mappings().all()
            liqs = [{**dict(l), "fecha_pago": _iso(l["fecha_pago"])} for l in ls]
        resp["liquidaciones"] = {"items": liqs}

    return resp


# ─────────────────────────────────────────────────────────────────────────────
# 4. VISTA 360 · RUTA
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/360/ruta/{ruta_id}")
async def vista_360_ruta(
    ruta_id: int,
    seccion: str = Query("resumen", description="resumen|viajes|desvios|geocerca|todo"),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> Dict[str, Any]:
    ruta = (
        await db.execute(
            text(
                """
                SELECT id, codigo, nombre, origen_ciudad, destino_ciudad,
                       distancia_km, tiempo_estimado_min, trazado_activo_id, activo
                FROM tms_ruta
                WHERE id = :rid
                """
            ),
            {"rid": ruta_id},
        )
    ).mappings().first()

    if not ruta:
        raise HTTPException(status_code=404, detail="Ruta no encontrada")

    kpis = (
        await db.execute(
            text(
                """
                SELECT
                    COUNT(*) AS total_viajes,
                    AVG(EXTRACT(EPOCH FROM (fecha_real_entrega - fecha_real_cargue)) / 60.0)
                        FILTER (WHERE fecha_real_cargue IS NOT NULL AND fecha_real_entrega IS NOT NULL) AS tiempo_real_prom_min
                FROM tms_viaje
                WHERE ruta_id = :rid AND deleted_at IS NULL
                """
            ),
            {"rid": ruta_id},
        )
    ).mappings().first()

    costo_prom = None
    if await _tabla_existe(db, "tms_costo_viaje"):
        cp = (
            await db.execute(
                text(
                    """
                    SELECT AVG(c.total_costos)
                    FROM tms_costo_viaje c
                    JOIN tms_viaje v ON v.id = c.viaje_id
                    WHERE v.ruta_id = :rid AND v.deleted_at IS NULL
                    """
                ),
                {"rid": ruta_id},
            )
        ).scalar()
        if cp is not None:
            costo_prom = round(float(cp), 2)

    resumen = {
        **dict(ruta),
        "total_viajes": int(kpis["total_viajes"] or 0) if kpis else 0,
        "tiempo_real_prom_min": round(float(kpis["tiempo_real_prom_min"]), 1) if kpis and kpis["tiempo_real_prom_min"] is not None else None,
        "costo_promedio": costo_prom,
    }

    resp: Dict[str, Any] = {"entidad": "ruta", "id": ruta_id, "seccion": seccion, "resumen": resumen}

    if seccion in ("viajes", "todo"):
        vs = (
            await db.execute(
                text(
                    """
                    SELECT v.id, v.codigo, v.estado::text AS estado, v.vehiculo_id, veh.placa AS vehiculo_placa,
                           v.fecha_programada_entrega, v.fecha_real_entrega, v.valor_flete
                    FROM tms_viaje v
                    LEFT JOIN tms_vehiculo veh ON veh.id = v.vehiculo_id
                    WHERE v.ruta_id = :rid AND v.deleted_at IS NULL
                    ORDER BY v.created_at DESC
                    LIMIT 30
                    """
                ),
                {"rid": ruta_id},
            )
        ).mappings().all()
        resp["viajes"] = {
            "items": [{**dict(x), "fecha_programada_entrega": _iso(x["fecha_programada_entrega"]), "fecha_real_entrega": _iso(x["fecha_real_entrega"])} for x in vs]
        }

    if seccion in ("desvios", "todo"):
        desvios: List[Dict[str, Any]] = []
        if await _tabla_existe(db, "tms_alerta"):
            ds = (
                await db.execute(
                    text(
                        """
                        SELECT a.id, a.viaje_id, v.codigo AS viaje_codigo, a.mensaje, a.fecha_alerta, a.datos
                        FROM tms_alerta a
                        JOIN tms_viaje v ON v.id = a.viaje_id
                        WHERE v.ruta_id = :rid AND a.tipo::text = 'DESVIO_RUTA'
                        ORDER BY a.fecha_alerta DESC
                        LIMIT 40
                        """
                    ),
                    {"rid": ruta_id},
                )
            ).mappings().all()
            for d in ds:
                datos = d["datos"] if isinstance(d["datos"], dict) else {}
                desvios.append(
                    {
                        "id": d["id"],
                        "viaje_id": d["viaje_id"],
                        "viaje_codigo": d["viaje_codigo"],
                        "mensaje": d["mensaje"],
                        "fecha": _iso(d["fecha_alerta"]),
                        "lat": datos.get("lat") or datos.get("latitud"),
                        "lng": datos.get("lng") or datos.get("longitud"),
                    }
                )
        resp["desvios"] = {"items": desvios}

    if seccion in ("geocerca", "todo"):
        versiones: List[Dict[str, Any]] = []
        if await _tabla_existe(db, "tms_ruta_trazado"):
            try:
                ts = (
                    await db.execute(
                        text(
                            """
                            SELECT id, version, estado, distancia_m, duracion_s, ancho_corredor_m, created_at
                            FROM tms_ruta_trazado
                            WHERE ruta_id = :rid
                            ORDER BY version DESC
                            LIMIT 10
                            """
                        ),
                        {"rid": ruta_id},
                    )
                ).mappings().all()
                versiones = [{**dict(t), "created_at": _iso(t["created_at"])} for t in ts]
            except Exception:
                pass
        resp["geocerca"] = {"trazado_activo_id": ruta["trazado_activo_id"], "versiones": versiones}

    return resp


# ─────────────────────────────────────────────────────────────────────────────
# 5. VISTA 360 · CLIENTE / GENERADOR
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/360/cliente/{cliente_id}")
async def vista_360_cliente(
    cliente_id: int,
    seccion: str = Query("resumen", description="resumen|viajes|retrasos|facturacion|todo"),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> Dict[str, Any]:
    cli = None
    if await _tabla_existe(db, "generadores_carga"):
        cli = (
            await db.execute(
                text("SELECT id, razon_social AS nombre, nit, telefono, correo, ciudad FROM generadores_carga WHERE id = :cid"),
                {"cid": cliente_id},
            )
        ).mappings().first()
    if not cli:
        # Fallback si solo existe referencia en tms_viaje.generador_id
        existe = (
            await db.execute(
                text("SELECT COUNT(*) FROM tms_viaje WHERE generador_id = :cid AND deleted_at IS NULL"),
                {"cid": cliente_id},
            )
        ).scalar()
        if not existe:
            raise HTTPException(status_code=404, detail="Cliente o generador no encontrado")
        cli = {"id": cliente_id, "nombre": f"Generador #{cliente_id}", "nit": None, "telefono": None, "correo": None, "ciudad": None}

    kpis = (
        await db.execute(
            text(
                """
                SELECT
                    COUNT(*) AS total_viajes,
                    COUNT(*) FILTER (WHERE otif_on_time IS NOT NULL) AS otif_eval,
                    COUNT(*) FILTER (WHERE otif_on_time = true AND COALESCE(otif_in_full, true) = true) AS otif_ok,
                    COALESCE(SUM(valor_flete), 0) AS valor_flete_total
                FROM tms_viaje
                WHERE generador_id = :cid AND deleted_at IS NULL
                """
            ),
            {"cid": cliente_id},
        )
    ).mappings().first()

    otif_eval = int(kpis["otif_eval"] or 0) if kpis else 0
    otif_ok = int(kpis["otif_ok"] or 0) if kpis else 0
    otif_pct = round(100.0 * otif_ok / otif_eval, 1) if otif_eval > 0 else None

    resumen = {
        **dict(cli),
        "total_viajes": int(kpis["total_viajes"] or 0) if kpis else 0,
        "otif_pct": otif_pct,
        "valor_flete_total": round(float(kpis["valor_flete_total"] or 0.0), 2) if kpis else 0.0,
    }

    resp: Dict[str, Any] = {"entidad": "cliente", "id": cliente_id, "seccion": seccion, "resumen": resumen}

    if seccion in ("viajes", "todo"):
        vs = (
            await db.execute(
                text(
                    """
                    SELECT v.id, v.codigo, v.estado::text AS estado, v.origen_ciudad, v.destino_ciudad,
                           v.fecha_programada_entrega, v.fecha_real_entrega, v.otif_on_time, v.otif_in_full,
                           v.valor_flete, v.vehiculo_id, veh.placa AS vehiculo_placa
                    FROM tms_viaje v
                    LEFT JOIN tms_vehiculo veh ON veh.id = v.vehiculo_id
                    WHERE v.generador_id = :cid AND v.deleted_at IS NULL
                    ORDER BY v.created_at DESC
                    LIMIT 30
                    """
                ),
                {"cid": cliente_id},
            )
        ).mappings().all()
        resp["viajes"] = {
            "items": [{**dict(x), "fecha_programada_entrega": _iso(x["fecha_programada_entrega"]), "fecha_real_entrega": _iso(x["fecha_real_entrega"])} for x in vs]
        }

    if seccion in ("retrasos", "todo"):
        causas = (
            await db.execute(
                text(
                    """
                    SELECT COALESCE(NULLIF(TRIM(otif_motivo), ''), 'Sin motivo registrado') AS motivo,
                           COUNT(*) AS cantidad
                    FROM tms_viaje
                    WHERE generador_id = :cid AND deleted_at IS NULL
                      AND (otif_on_time = false OR otif_in_full = false)
                    GROUP BY 1
                    ORDER BY 2 DESC
                    LIMIT 15
                    """
                ),
                {"cid": cliente_id},
            )
        ).mappings().all()
        resp["retrasos"] = {"causas": [dict(c) for c in causas]}

    if seccion in ("facturacion", "todo"):
        total_costos = 0.0
        if await _tabla_existe(db, "tms_costo_viaje"):
            total_costos = float(
                (
                    await db.execute(
                        text(
                            """
                            SELECT COALESCE(SUM(c.total_costos), 0)
                            FROM tms_costo_viaje c
                            JOIN tms_viaje v ON v.id = c.viaje_id
                            WHERE v.generador_id = :cid AND v.deleted_at IS NULL
                            """
                        ),
                        {"cid": cliente_id},
                    )
                ).scalar()
                or 0.0
            )
        resp["facturacion"] = {
            "flete_facturable": resumen["valor_flete_total"],
            "costos_asociados": round(total_costos, 2),
            "margen_estimado": round(resumen["valor_flete_total"] - total_costos, 2),
        }

    return resp


# ─────────────────────────────────────────────────────────────────────────────
# 6. ACCIONES RÁPIDAS DESDE VISTAS 360
# ─────────────────────────────────────────────────────────────────────────────

class NovedadViaje360Body(BaseModel):
    tipo: str = Field(default="NOVEDAD", max_length=60)
    descripcion: str = Field(..., min_length=3, max_length=1000)
    latitud: Optional[float] = None
    longitud: Optional[float] = None


class CambiarEtaBody(BaseModel):
    nueva_eta: datetime
    motivo: str = Field(..., min_length=3, max_length=500)


class LlegadaManualBody(BaseModel):
    evidencia: str = Field(..., min_length=3, max_length=1000)
    fecha_llegada: Optional[datetime] = None


class ReasignarViajeBody(BaseModel):
    vehiculo_id: Optional[int] = None
    conductor_hcm_id: Optional[int] = None
    motivo: str = Field(..., min_length=3, max_length=500)


class BloquearVehiculoBody(BaseModel):
    bloquear: bool = True
    motivo: str = Field(..., min_length=3, max_length=500)


@router.post("/360/viaje/{viaje_id}/novedad")
async def registrar_novedad_viaje_360(
    viaje_id: int,
    body: NovedadViaje360Body,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> Dict[str, Any]:
    existe = (await db.execute(text("SELECT id FROM tms_viaje WHERE id = :vid AND deleted_at IS NULL"), {"vid": viaje_id})).scalar()
    if not existe:
        raise HTTPException(status_code=404, detail="Viaje no encontrado")

    now = datetime.now(timezone.utc)
    if await _tabla_existe(db, "tms_evento"):
        await db.execute(
            text(
                """
                INSERT INTO tms_evento (viaje_id, tipo_evento, descripcion, latitud, longitud, timestamp, created_at, updated_at)
                VALUES (:vid, 'NOVEDAD', :desc, :lat, :lng, :now, :now, :now)
                """
            ),
            {"vid": viaje_id, "desc": f"[{body.tipo}] {body.descripcion}", "lat": body.latitud, "lng": body.longitud, "now": now},
        )
    if await _tabla_existe(db, "tms_viaje_historial"):
        await db.execute(
            text(
                """
                INSERT INTO tms_viaje_historial (viaje_id, evento, detalle, usuario_id, created_at, updated_at)
                VALUES (:vid, 'NOVEDAD', :desc, :uid, :now, :now)
                """
            ),
            {"vid": viaje_id, "desc": f"{_user_nombre(current_user)}: [{body.tipo}] {body.descripcion}", "uid": _user_id(current_user), "now": now},
        )
    await db.commit()
    return {"ok": True, "viaje_id": viaje_id}


@router.patch("/360/viaje/{viaje_id}/eta")
async def cambiar_eta_viaje_360(
    viaje_id: int,
    body: CambiarEtaBody,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> Dict[str, Any]:
    prev = (
        await db.execute(
            text("SELECT fecha_programada_entrega FROM tms_viaje WHERE id = :vid AND deleted_at IS NULL"),
            {"vid": viaje_id},
        )
    ).mappings().first()
    if not prev:
        raise HTTPException(status_code=404, detail="Viaje no encontrado")

    now = datetime.now(timezone.utc)
    await db.execute(
        text("UPDATE tms_viaje SET fecha_programada_entrega = :eta, updated_at = :now WHERE id = :vid"),
        {"eta": body.nueva_eta, "now": now, "vid": viaje_id},
    )
    detalle = f"ETA comprometida actualizada de {_iso(prev['fecha_programada_entrega']) or 'N/D'} a {_iso(body.nueva_eta)}. Motivo: {body.motivo}"
    if await _tabla_existe(db, "tms_viaje_historial"):
        await db.execute(
            text(
                """
                INSERT INTO tms_viaje_historial (viaje_id, evento, detalle, usuario_id, created_at, updated_at)
                VALUES (:vid, 'CAMBIO_ETA', :det, :uid, :now, :now)
                """
            ),
            {"vid": viaje_id, "det": detalle, "uid": _user_id(current_user), "now": now},
        )
    await db.commit()
    return {"ok": True, "viaje_id": viaje_id, "fecha_programada_entrega": _iso(body.nueva_eta)}


@router.post("/360/viaje/{viaje_id}/llegada-manual")
async def marcar_llegada_manual_360(
    viaje_id: int,
    body: LlegadaManualBody,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> Dict[str, Any]:
    prev = (
        await db.execute(
            text("SELECT estado::text AS estado FROM tms_viaje WHERE id = :vid AND deleted_at IS NULL"),
            {"vid": viaje_id},
        )
    ).mappings().first()
    if not prev:
        raise HTTPException(status_code=404, detail="Viaje no encontrado")

    now = body.fecha_llegada or datetime.now(timezone.utc)
    await db.execute(
        text("UPDATE tms_viaje SET estado = 'ENTREGADO', fecha_real_entrega = :now, updated_at = :now WHERE id = :vid"),
        {"now": now, "vid": viaje_id},
    )
    if await _tabla_existe(db, "tms_viaje_historial"):
        await db.execute(
            text(
                """
                INSERT INTO tms_viaje_historial (viaje_id, evento, estado_anterior, estado_nuevo, detalle, usuario_id, created_at, updated_at)
                VALUES (:vid, 'LLEGADA_MANUAL', :prev, 'ENTREGADO', :det, :uid, :now, :now)
                """
            ),
            {"vid": viaje_id, "prev": prev["estado"], "det": f"Evidencia: {body.evidencia}", "uid": _user_id(current_user), "now": now},
        )
    await db.commit()
    return {"ok": True, "viaje_id": viaje_id, "estado": "ENTREGADO", "fecha_real_entrega": _iso(now)}


@router.patch("/360/viaje/{viaje_id}/reasignar")
async def reasignar_viaje_360(
    viaje_id: int,
    body: ReasignarViajeBody,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> Dict[str, Any]:
    existe = (await db.execute(text("SELECT id FROM tms_viaje WHERE id = :vid AND deleted_at IS NULL"), {"vid": viaje_id})).scalar()
    if not existe:
        raise HTTPException(status_code=404, detail="Viaje no encontrado")

    sets = ["updated_at = :now"]
    params: Dict[str, Any] = {"vid": viaje_id, "now": datetime.now(timezone.utc)}
    cambios = []
    if body.vehiculo_id is not None:
        sets.append("vehiculo_id = :veh")
        params["veh"] = body.vehiculo_id
        cambios.append(f"vehículo={body.vehiculo_id}")
    if body.conductor_hcm_id is not None:
        sets.append("conductor_hcm_id = :cond")
        params["cond"] = body.conductor_hcm_id
        cambios.append(f"conductor={body.conductor_hcm_id}")

    await db.execute(text(f"UPDATE tms_viaje SET {', '.join(sets)} WHERE id = :vid"), params)
    if await _tabla_existe(db, "tms_viaje_historial"):
        await db.execute(
            text(
                """
                INSERT INTO tms_viaje_historial (viaje_id, evento, detalle, usuario_id, created_at, updated_at)
                VALUES (:vid, 'REASIGNACION', :det, :uid, :now, :now)
                """
            ),
            {"vid": viaje_id, "det": f"Reasignación ({', '.join(cambios) or 'sin cambios'}). Motivo: {body.motivo}", "uid": _user_id(current_user), "now": params["now"]},
        )
    await db.commit()
    return {"ok": True, "viaje_id": viaje_id}


@router.post("/360/vehiculo/{vehiculo_id}/bloquear-despacho")
async def bloquear_vehiculo_despacho_360(
    vehiculo_id: int,
    body: BloquearVehiculoBody,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> Dict[str, Any]:
    existe = (await db.execute(text("SELECT id FROM tms_vehiculo WHERE id = :vid AND deleted_at IS NULL"), {"vid": vehiculo_id})).scalar()
    if not existe:
        raise HTTPException(status_code=404, detail="Vehículo no encontrado")

    nuevo_estado = "EN_MANTENIMIENTO" if body.bloquear else "DISPONIBLE"
    await db.execute(
        text("UPDATE tms_vehiculo SET estado_operativo = :est, updated_at = :now WHERE id = :vid"),
        {"est": nuevo_estado, "now": datetime.now(timezone.utc), "vid": vehiculo_id},
    )
    await db.commit()
    return {"ok": True, "vehiculo_id": vehiculo_id, "estado_operativo": nuevo_estado, "motivo": body.motivo}


# ─────────────────────────────────────────────────────────────────────────────
# 7. EMPAREJAMIENTO ASISTIDO VEHÍCULO TMS ↔ ACTIVO GA (EAM)
#    Propone por placa normalizada; SIEMPRE requiere confirmación humana.
# ─────────────────────────────────────────────────────────────────────────────

class VincularVehiculoGABody(BaseModel):
    activo_id: Optional[int] = None


@router.get("/vehiculos/emparejamiento-ga")
async def obtener_emparejamiento_ga(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> Dict[str, Any]:
    tiene_activo_col = await _columna_existe(db, "tms_vehiculo", "activo_id")
    sel_activo = "activo_id" if tiene_activo_col else "NULL::int AS activo_id"

    vehiculos = (
        await db.execute(
            text(
                f"""
                SELECT id, placa, marca, modelo, tipo_vehiculo::text AS tipo_vehiculo,
                       estado_operativo::text AS estado_operativo, {sel_activo}
                FROM tms_vehiculo
                WHERE deleted_at IS NULL
                ORDER BY placa ASC
                """
            )
        )
    ).mappings().all()

    activos: List[Dict[str, Any]] = []
    activos_por_placa: Dict[str, Dict[str, Any]] = {}
    activos_por_id: Dict[int, Dict[str, Any]] = {}
    if await _tabla_existe(db, "eam_activo"):
        acts = (
            await db.execute(
                text("SELECT id, codigo, nombre, placa, estado, marca, modelo FROM eam_activo ORDER BY placa ASC NULLS LAST, nombre ASC")
            )
        ).mappings().all()
        for a in acts:
            d = dict(a)
            activos.append(d)
            activos_por_id[d["id"]] = d
            np = _norm_placa(d.get("placa"))
            if np and np not in activos_por_placa:
                activos_por_placa[np] = d

    propuestas = []
    for v in vehiculos:
        np = _norm_placa(v["placa"])
        actual = activos_por_id.get(v["activo_id"]) if v["activo_id"] else None
        sugerido = None if actual else activos_por_placa.get(np)
        propuestas.append(
            {
                "vehiculo_id": v["id"],
                "placa": v["placa"],
                "marca": v["marca"],
                "modelo": v["modelo"],
                "tipo_vehiculo": v["tipo_vehiculo"],
                "estado_operativo": v["estado_operativo"],
                "activo_id": v["activo_id"],
                "activo_actual": actual,
                "activo_sugerido": sugerido,
            }
        )

    return {
        "total_vehiculos": len(propuestas),
        "vinculados": sum(1 for p in propuestas if p["activo_id"]),
        "con_sugerencia": sum(1 for p in propuestas if p["activo_sugerido"]),
        "items": propuestas,
        "activos_disponibles": activos,
    }


@router.put("/vehiculos/{vehiculo_id}/vincular-ga")
async def vincular_vehiculo_ga(
    vehiculo_id: int,
    body: VincularVehiculoGABody,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> Dict[str, Any]:
    existe = (await db.execute(text("SELECT id FROM tms_vehiculo WHERE id = :vid AND deleted_at IS NULL"), {"vid": vehiculo_id})).scalar()
    if not existe:
        raise HTTPException(status_code=404, detail="Vehículo no encontrado")

    if body.activo_id is not None and await _tabla_existe(db, "eam_activo"):
        existe_act = (await db.execute(text("SELECT id FROM eam_activo WHERE id = :aid"), {"aid": body.activo_id})).scalar()
        if not existe_act:
            raise HTTPException(status_code=404, detail="Activo de GA no encontrado")

    await db.execute(
        text("UPDATE tms_vehiculo SET activo_id = :aid, updated_at = :now WHERE id = :vid"),
        {"aid": body.activo_id, "now": datetime.now(timezone.utc), "vid": vehiculo_id},
    )
    await db.commit()
    return {"ok": True, "vehiculo_id": vehiculo_id, "activo_id": body.activo_id}
