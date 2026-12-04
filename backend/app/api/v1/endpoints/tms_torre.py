"""TMS Profundidad (Fase 4): Torre de Control operable (riesgo, alertas en vivo, novedades con foto y bitácora)."""
from __future__ import annotations

import base64
import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user

logger = logging.getLogger(__name__)
router = APIRouter()

TIPOS_NOVEDAD_SEMILLA = [
    ("TRAFICO", "Congestión vial / tráfico", "MEDIA"),
    ("FALLA_MECANICA", "Falla mecánica en ruta", "ALTA"),
    ("CLIMA", "Condición climática adversa", "MEDIA"),
    ("SEGURIDAD", "Novedad de seguridad / retén", "CRITICA"),
    ("ESPERA_CARGUE", "Espera en cargue o descargue", "BAJA"),
    ("DOCUMENTACION", "Novedad documental / aduana", "MEDIA"),
    ("ACCIDENTE", "Accidente / incidente vial", "CRITICA"),
    ("OTRO", "Otra novedad operativa", "BAJA"),
]

MOTIVOS_NO_CUMPLIMIENTO_SEMILLA = [
    ("CLIENTE_CERRADO", "Cliente cerrado / fuera de horario", "FALLIDA"),
    ("RECHAZO_PARCIAL", "Rechazo parcial por el cliente", "PARCIAL"),
    ("RECHAZO_TOTAL", "Rechazo total de mercancía", "FALLIDA"),
    ("FALTA_DOCUMENTOS", "Documentación o cita incompleta", "AMBAS"),
    ("CONGESTION_VIAL", "Congestión vial o cierre de carretera", "AMBAS"),
    ("AVERIA_VEHICULO", "Falla mecánica del vehículo", "AMBAS"),
    ("MERCANCIA_AVERIADA", "Mercancía averiada o faltante", "PARCIAL"),
    ("OTRO", "Otro motivo de no cumplimiento", "AMBAS"),
]


async def asegurar_esquema_tms_torre(conn) -> None:
    """Crea catálogos configurables de novedades y motivos de no cumplimiento de forma idempotente."""
    stmts = [
        """
        CREATE TABLE IF NOT EXISTS tms_catalogo_novedad (
            id SERIAL PRIMARY KEY,
            codigo VARCHAR(50) NOT NULL UNIQUE,
            nombre VARCHAR(150) NOT NULL,
            severidad VARCHAR(20) NOT NULL DEFAULT 'MEDIA',
            activo BOOLEAN NOT NULL DEFAULT true,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS tms_motivo_no_cumplimiento (
            id SERIAL PRIMARY KEY,
            codigo VARCHAR(50) NOT NULL UNIQUE,
            nombre VARCHAR(180) NOT NULL,
            aplica_a VARCHAR(20) NOT NULL DEFAULT 'AMBAS',
            activo BOOLEAN NOT NULL DEFAULT true,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """,
        "ALTER TABLE IF EXISTS tms_evento ADD COLUMN IF NOT EXISTS evidencia_url VARCHAR(500)",
    ]
    for sql in stmts:
        try:
            async with conn.begin_nested():
                await conn.execute(text(sql))
        except Exception as exc:
            logger.debug("asegurar_esquema_tms_torre omitido: %s", exc)

    for cod, nom, sev in TIPOS_NOVEDAD_SEMILLA:
        try:
            async with conn.begin_nested():
                await conn.execute(
                    text(
                        """
                        INSERT INTO tms_catalogo_novedad (codigo, nombre, severidad, activo)
                        VALUES (:c, :n, :s, true)
                        ON CONFLICT (codigo) DO NOTHING
                        """
                    ),
                    {"c": cod, "n": nom, "s": sev},
                )
        except Exception:
            pass

    for cod, nom, apl in MOTIVOS_NO_CUMPLIMIENTO_SEMILLA:
        try:
            async with conn.begin_nested():
                await conn.execute(
                    text(
                        """
                        INSERT INTO tms_motivo_no_cumplimiento (codigo, nombre, aplica_a, activo)
                        VALUES (:c, :n, :a, true)
                        ON CONFLICT (codigo) DO NOTHING
                        """
                    ),
                    {"c": cod, "n": nom, "a": apl},
                )
        except Exception:
            pass


async def _tabla_existe(db: AsyncSession, tabla: str) -> bool:
    return bool((await db.execute(text("SELECT to_regclass(:t) IS NOT NULL"), {"t": tabla})).scalar())


def _iso(v: Any) -> Optional[str]:
    if v is None:
        return None
    return v.isoformat() if hasattr(v, "isoformat") else str(v)


def _user_id(user: Any) -> Optional[int]:
    return user.get("id") if isinstance(user, dict) else getattr(user, "id", None)


def _user_nombre(user: Any) -> str:
    if isinstance(user, dict):
        return user.get("nombre_completo") or user.get("username") or "Usuario"
    return getattr(user, "nombre_completo", None) or getattr(user, "username", None) or "Usuario"


def _calcular_riesgo(
    retraso_min: float,
    minutos_sin_gps: Optional[float],
    cumplimiento_ruta: str,
    alertas_criticas: int,
    alertas_abiertas: int,
) -> tuple[int, str]:
    puntaje = 0
    if cumplimiento_ruta == "DESVIADO":
        puntaje += 40
    if alertas_criticas > 0:
        puntaje += 35
    elif alertas_abiertas > 0:
        puntaje += 15
    if retraso_min >= 120:
        puntaje += 35
    elif retraso_min >= 30:
        puntaje += 20
    elif retraso_min > 0:
        puntaje += 10
    if minutos_sin_gps is not None:
        if minutos_sin_gps >= 60:
            puntaje += 30
        elif minutos_sin_gps >= 30:
            puntaje += 15
    puntaje = min(100, puntaje)
    if puntaje >= 50:
        return puntaje, "CRITICO"
    if puntaje >= 20:
        return puntaje, "ALERTA"
    return puntaje, "NORMAL"


@router.get("/torre/estado")
async def obtener_estado_torre_control(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    tiene_veh = await _tabla_existe(db, "tms_vehiculo")
    tiene_hcm_cond = await _tabla_existe(db, "hcm_conductor")
    tiene_hcm_col = await _tabla_existe(db, "hcm_colaborador")
    tiene_evento = await _tabla_existe(db, "tms_evento")
    tiene_alerta = await _tabla_existe(db, "tms_alerta")
    tiene_hist = await _tabla_existe(db, "tms_viaje_historial")
    tiene_cump = await _tabla_existe(db, "tms_viaje_cumplimiento")
    tiene_usr = await _tabla_existe(db, "usuarios")

    veh_join = "LEFT JOIN tms_vehiculo veh ON veh.id = v.vehiculo_id" if tiene_veh else ""
    veh_sel = "veh.placa AS vehiculo_placa" if tiene_veh else "NULL::text AS vehiculo_placa"
    if tiene_hcm_cond and tiene_hcm_col:
        cond_join = "LEFT JOIN hcm_conductor hc ON hc.id = v.conductor_hcm_id LEFT JOIN hcm_colaborador col ON col.id = hc.colaborador_id"
        cond_sel = "TRIM(COALESCE(col.nombres,'') || ' ' || COALESCE(col.apellidos,'')) AS conductor_nombre"
    else:
        cond_join = ""
        cond_sel = "NULL::text AS conductor_nombre"

    gps_join = (
        """
        LEFT JOIN LATERAL (
            SELECT latitud, longitud, velocidad_kmh, timestamp
            FROM tms_evento e
            WHERE e.viaje_id = v.id AND e.latitud IS NOT NULL AND e.longitud IS NOT NULL
            ORDER BY e.timestamp DESC
            LIMIT 1
        ) gps ON true
        """
        if tiene_evento
        else "LEFT JOIN (SELECT NULL::float AS latitud, NULL::float AS longitud, NULL::float AS velocidad_kmh, NULL::timestamptz AS timestamp) gps ON true"
    )

    cump_join = (
        """
        LEFT JOIN LATERAL (
            SELECT estado_corredor
            FROM tms_viaje_cumplimiento vc
            WHERE vc.viaje_id = v.id
            ORDER BY vc.updated_at DESC NULLS LAST
            LIMIT 1
        ) cump ON true
        """
        if tiene_cump
        else "LEFT JOIN (SELECT NULL::text AS estado_corredor) cump ON true"
    )

    al_join = (
        """
        LEFT JOIN (
            SELECT viaje_id,
                   COUNT(*) AS abiertas,
                   COUNT(*) FILTER (WHERE nivel::text = 'CRITICA') AS criticas,
                   BOOL_OR(tipo::text = 'DESVIO_RUTA') AS tiene_desvio
            FROM tms_alerta
            WHERE viaje_id IS NOT NULL AND COALESCE(estado, 'NUEVA') NOT IN ('CERRADA','DESCARTADA')
            GROUP BY viaje_id
        ) al ON al.viaje_id = v.id
        """
        if tiene_alerta
        else "LEFT JOIN (SELECT NULL::int AS viaje_id, 0 AS abiertas, 0 AS criticas, false AS tiene_desvio) al ON false"
    )

    v_rows = (
        await db.execute(
            text(
                f"""
                SELECT v.id, v.codigo, v.estado::text AS estado, v.vehiculo_id, v.conductor_hcm_id,
                       v.origen_ciudad, v.destino_ciudad, v.ruta_trazado_id,
                       v.fecha_programada_entrega, v.fecha_real_cargue,
                       {veh_sel}, {cond_sel},
                       gps.latitud, gps.longitud, gps.velocidad_kmh, gps.timestamp AS gps_ts,
                       cump.estado_corredor,
                       COALESCE(al.abiertas, 0) AS alertas_abiertas,
                       COALESCE(al.criticas, 0) AS alertas_criticas,
                       COALESCE(al.tiene_desvio, false) AS tiene_desvio
                FROM tms_viaje v
                {veh_join}
                {cond_join}
                {gps_join}
                {cump_join}
                {al_join}
                WHERE v.deleted_at IS NULL AND v.estado::text IN ('EN_TRANSITO','ASIGNADO','PROGRAMADO')
                LIMIT 150
                """
            )
        )
    ).mappings().all()

    viajes_out: List[Dict[str, Any]] = []
    for r in v_rows:
        eta = r["fecha_programada_entrega"]
        retraso_min = 0.0
        if eta is not None:
            eta_utc = eta if eta.tzinfo else eta.replace(tzinfo=timezone.utc)
            retraso_min = round((now - eta_utc).total_seconds() / 60.0, 1)

        gps_ts = r["gps_ts"]
        min_sin_gps = None
        if gps_ts is not None:
            gps_utc = gps_ts if gps_ts.tzinfo else gps_ts.replace(tzinfo=timezone.utc)
            min_sin_gps = round(max(0.0, (now - gps_utc).total_seconds() / 60.0), 1)

        if r["tiene_desvio"] or (r["estado_corredor"] and str(r["estado_corredor"]).upper() in ("FUERA_CORREDOR", "DESVIADO")):
            cump_ruta = "DESVIADO"
        elif r["ruta_trazado_id"] or r["estado_corredor"]:
            cump_ruta = "EN_RUTA"
        else:
            cump_ruta = "SIN_TRAZADO"

        puntaje, semaforo = _calcular_riesgo(
            retraso_min=retraso_min,
            minutos_sin_gps=min_sin_gps,
            cumplimiento_ruta=cump_ruta,
            alertas_criticas=int(r["alertas_criticas"] or 0),
            alertas_abiertas=int(r["alertas_abiertas"] or 0),
        )
        viajes_out.append(
            {
                "id": r["id"],
                "codigo": r["codigo"],
                "estado": r["estado"],
                "vehiculo_id": r["vehiculo_id"],
                "vehiculo_placa": r["vehiculo_placa"],
                "conductor_id": r["conductor_hcm_id"],
                "conductor_nombre": r["conductor_nombre"],
                "origen_ciudad": r["origen_ciudad"],
                "destino_ciudad": r["destino_ciudad"],
                "fecha_programada_entrega": _iso(eta),
                "retraso_min": retraso_min,
                "lat": float(r["latitud"]) if r["latitud"] is not None else None,
                "lng": float(r["longitud"]) if r["longitud"] is not None else None,
                "velocidad_kmh": float(r["velocidad_kmh"]) if r["velocidad_kmh"] is not None else None,
                "ultima_posicion_en": _iso(gps_ts),
                "minutos_sin_gps": min_sin_gps,
                "cumplimiento_ruta": cump_ruta,
                "alertas_abiertas": int(r["alertas_abiertas"] or 0),
                "alertas_criticas": int(r["alertas_criticas"] or 0),
                "riesgo_puntaje": puntaje,
                "semaforo": semaforo,
            }
        )

    # Ordenar por riesgo descendente
    viajes_out.sort(key=lambda x: (-x["riesgo_puntaje"], -x["retraso_min"], x["codigo"]))

    # Alertas en vivo y carga sin atender por persona
    alertas_out: List[Dict[str, Any]] = []
    carga_operadores: List[Dict[str, Any]] = []
    if tiene_alerta:
        usr_join = "LEFT JOIN usuarios u ON u.id = a.responsable_id" if tiene_usr else ""
        usr_sel = "COALESCE(u.nombre_completo, 'Sin asignar') AS responsable_nombre" if tiene_usr else "'Sin asignar'::text AS responsable_nombre"
        a_rows = (
            await db.execute(
                text(
                    f"""
                    SELECT a.id, a.tipo::text AS tipo, a.nivel::text AS nivel,
                           COALESCE(a.estado, 'NUEVA') AS estado, a.mensaje, a.fecha_alerta,
                           a.viaje_id, v.codigo AS viaje_codigo, a.vehiculo_id,
                           {veh_sel}, {usr_sel},
                           (a.vence_sla_en IS NOT NULL AND a.vence_sla_en < NOW()) AS sla_vencido
                    FROM tms_alerta a
                    LEFT JOIN tms_viaje v ON v.id = a.viaje_id
                    {veh_join}
                    {usr_join}
                    WHERE COALESCE(a.estado, 'NUEVA') NOT IN ('CERRADA','DESCARTADA')
                    ORDER BY
                        CASE a.nivel::text WHEN 'CRITICA' THEN 1 WHEN 'ALTA' THEN 2 WHEN 'MEDIA' THEN 3 ELSE 4 END,
                        a.fecha_alerta DESC
                    LIMIT 60
                    """
                )
            )
        ).mappings().all()
        conteo_op: Dict[str, int] = {}
        for a in a_rows:
            resp_nom = a["responsable_nombre"] or "Sin asignar"
            conteo_op[resp_nom] = conteo_op.get(resp_nom, 0) + 1
            alertas_out.append(
                {
                    "id": a["id"],
                    "tipo": a["tipo"],
                    "nivel": a["nivel"],
                    "estado": a["estado"],
                    "mensaje": a["mensaje"],
                    "fecha_alerta": _iso(a["fecha_alerta"]),
                    "viaje_id": a["viaje_id"],
                    "viaje_codigo": a["viaje_codigo"],
                    "vehiculo_id": a["vehiculo_id"],
                    "vehiculo_placa": a["vehiculo_placa"],
                    "responsable_nombre": resp_nom,
                    "sla_vencido": bool(a["sla_vencido"]),
                }
            )
        carga_operadores = [
            {"operador": k, "pendientes": v}
            for k, v in sorted(conteo_op.items(), key=lambda kv: (-kv[1], kv[0]))
        ]

    # Bitácora reciente de gestión
    bitacora_out: List[Dict[str, Any]] = []
    if tiene_hist:
        usr_h_join = "LEFT JOIN usuarios u ON u.id = h.usuario_id" if tiene_usr else ""
        usr_h_sel = "COALESCE(u.nombre_completo, 'Sistema') AS usuario_nombre" if tiene_usr else "'Sistema'::text AS usuario_nombre"
        h_rows = (
            await db.execute(
                text(
                    f"""
                    SELECT h.id, h.viaje_id, v.codigo AS viaje_codigo, h.evento, h.detalle,
                           h.created_at, {usr_h_sel}
                    FROM tms_viaje_historial h
                    LEFT JOIN tms_viaje v ON v.id = h.viaje_id
                    {usr_h_join}
                    ORDER BY h.created_at DESC
                    LIMIT 30
                    """
                )
            )
        ).mappings().all()
        bitacora_out = [
            {
                "id": h["id"],
                "viaje_id": h["viaje_id"],
                "viaje_codigo": h["viaje_codigo"],
                "evento": h["evento"],
                "detalle": h["detalle"],
                "usuario_nombre": h["usuario_nombre"],
                "creado_en": _iso(h["created_at"]),
            }
            for h in h_rows
        ]

    return {
        "actualizado_en": now.isoformat(),
        "resumen": {
            "total_en_curso": len(viajes_out),
            "criticos": sum(1 for v in viajes_out if v["semaforo"] == "CRITICO"),
            "alerta": sum(1 for v in viajes_out if v["semaforo"] == "ALERTA"),
            "normal": sum(1 for v in viajes_out if v["semaforo"] == "NORMAL"),
            "alertas_abiertas": len(alertas_out),
            "alertas_criticas": sum(1 for a in alertas_out if a["nivel"] == "CRITICA"),
        },
        "viajes": viajes_out,
        "alertas": alertas_out,
        "carga_operadores": carga_operadores,
        "bitacora": bitacora_out,
    }


class TipoNovedadBody(BaseModel):
    codigo: str = Field(..., min_length=2, max_length=50)
    nombre: str = Field(..., min_length=2, max_length=150)
    severidad: str = Field(default="MEDIA", max_length=20)


@router.get("/torre/tipos-novedad")
async def listar_tipos_novedad(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> List[Dict[str, Any]]:
    if not await _tabla_existe(db, "tms_catalogo_novedad"):
        return [{"id": i + 1, "codigo": c, "nombre": n, "severidad": s, "activo": True} for i, (c, n, s) in enumerate(TIPOS_NOVEDAD_SEMILLA)]
    rows = (
        await db.execute(text("SELECT id, codigo, nombre, severidad, activo FROM tms_catalogo_novedad WHERE activo = true ORDER BY nombre ASC"))
    ).mappings().all()
    return [dict(r) for r in rows]


@router.post("/torre/tipos-novedad")
async def crear_tipo_novedad(
    body: TipoNovedadBody,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> Dict[str, Any]:
    cod = body.codigo.strip().upper().replace(" ", "_")
    row = (
        await db.execute(
            text(
                """
                INSERT INTO tms_catalogo_novedad (codigo, nombre, severidad, activo)
                VALUES (:c, :n, :s, true)
                ON CONFLICT (codigo) DO UPDATE SET nombre = EXCLUDED.nombre, severidad = EXCLUDED.severidad, activo = true
                RETURNING id, codigo, nombre, severidad, activo
                """
            ),
            {"c": cod, "n": body.nombre.strip(), "s": body.severidad.strip().upper()},
        )
    ).mappings().first()
    await db.commit()
    return dict(row)


class NovedadTorreBody(BaseModel):
    tipo_codigo: str = Field(default="OTRO", max_length=50)
    descripcion: str = Field(..., min_length=3, max_length=1000)
    foto_base64: Optional[str] = None
    latitud: Optional[float] = None
    longitud: Optional[float] = None


@router.post("/torre/viajes/{viaje_id}/novedad")
async def registrar_novedad_torre(
    viaje_id: int,
    body: NovedadTorreBody,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> Dict[str, Any]:
    existe = (await db.execute(text("SELECT id FROM tms_viaje WHERE id = :vid AND deleted_at IS NULL"), {"vid": viaje_id})).scalar()
    if not existe:
        raise HTTPException(status_code=404, detail="Viaje no encontrado")

    evidencia_url: Optional[str] = None
    if body.foto_base64:
        try:
            raw_b64 = body.foto_base64.split(",", 1)[-1]
            contenido = base64.b64decode(raw_b64)
            if len(contenido) <= 5 * 1024 * 1024:
                carpeta = os.path.join("uploads", "tms_novedades")
                os.makedirs(carpeta, exist_ok=True)
                nombre = f"nov_{viaje_id}_{uuid.uuid4().hex[:10]}.jpg"
                with open(os.path.join(carpeta, nombre), "wb") as f:
                    f.write(contenido)
                evidencia_url = f"/uploads/tms_novedades/{nombre}"
        except Exception as exc:
            logger.warning("No se pudo guardar foto de novedad: %s", exc)

    now = datetime.now(timezone.utc)
    desc = f"[{body.tipo_codigo}] {body.descripcion.strip()}"
    if await _tabla_existe(db, "tms_evento"):
        await db.execute(
            text(
                """
                INSERT INTO tms_evento (viaje_id, tipo_evento, descripcion, latitud, longitud, timestamp, created_at, updated_at)
                VALUES (:vid, 'NOVEDAD', :desc, :lat, :lng, :now, :now, :now)
                """
            ),
            {"vid": viaje_id, "desc": desc + (f" (foto: {evidencia_url})" if evidencia_url else ""), "lat": body.latitud, "lng": body.longitud, "now": now},
        )
    if await _tabla_existe(db, "tms_viaje_historial"):
        await db.execute(
            text(
                """
                INSERT INTO tms_viaje_historial (viaje_id, evento, detalle, usuario_id, created_at, updated_at)
                VALUES (:vid, 'NOVEDAD', :det, :uid, :now, :now)
                """
            ),
            {"vid": viaje_id, "det": f"{_user_nombre(current_user)}: {desc}", "uid": _user_id(current_user), "now": now},
        )
    await db.commit()
    return {"ok": True, "viaje_id": viaje_id, "evidencia_url": evidencia_url}


# ─────────────────────────────────────────────────────────────────────────────
# FASE 5 · CATÁLOGO CONFIGURABLE DE MOTIVOS DE NO CUMPLIMIENTO + CIERRE ENTREGA
# ─────────────────────────────────────────────────────────────────────────────

class MotivoNoCumplimientoBody(BaseModel):
    codigo: str = Field(..., min_length=2, max_length=50)
    nombre: str = Field(..., min_length=2, max_length=180)
    aplica_a: str = Field(default="AMBAS", max_length=20)
    activo: bool = True


class MotivoNoCumplimientoUpdateBody(BaseModel):
    nombre: Optional[str] = Field(default=None, min_length=2, max_length=180)
    aplica_a: Optional[str] = Field(default=None, max_length=20)
    activo: Optional[bool] = None


class CierreEntregaBody(BaseModel):
    resultado: str = Field(..., description="COMPLETA|PARCIAL|FALLIDA")
    motivo_id: Optional[int] = None
    observaciones: Optional[str] = Field(default=None, max_length=1000)
    foto_base64: Optional[str] = None


@router.get("/config/motivos-no-cumplimiento")
async def listar_motivos_no_cumplimiento(
    solo_activos: bool = False,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> List[Dict[str, Any]]:
    if not await _tabla_existe(db, "tms_motivo_no_cumplimiento"):
        return [
            {"id": i + 1, "codigo": c, "nombre": n, "aplica_a": a, "activo": True}
            for i, (c, n, a) in enumerate(MOTIVOS_NO_CUMPLIMIENTO_SEMILLA)
        ]
    where = "WHERE activo = true" if solo_activos else ""
    rows = (
        await db.execute(text(f"SELECT id, codigo, nombre, aplica_a, activo FROM tms_motivo_no_cumplimiento {where} ORDER BY nombre ASC"))
    ).mappings().all()
    return [dict(r) for r in rows]


@router.post("/config/motivos-no-cumplimiento")
async def crear_motivo_no_cumplimiento(
    body: MotivoNoCumplimientoBody,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> Dict[str, Any]:
    cod = body.codigo.strip().upper().replace(" ", "_")
    apl = body.aplica_a.strip().upper()
    if apl not in ("PARCIAL", "FALLIDA", "AMBAS"):
        apl = "AMBAS"
    row = (
        await db.execute(
            text(
                """
                INSERT INTO tms_motivo_no_cumplimiento (codigo, nombre, aplica_a, activo)
                VALUES (:c, :n, :a, :act)
                ON CONFLICT (codigo) DO UPDATE SET nombre = EXCLUDED.nombre, aplica_a = EXCLUDED.aplica_a, activo = EXCLUDED.activo
                RETURNING id, codigo, nombre, aplica_a, activo
                """
            ),
            {"c": cod, "n": body.nombre.strip(), "a": apl, "act": body.activo},
        )
    ).mappings().first()
    await db.commit()
    return dict(row)


@router.put("/config/motivos-no-cumplimiento/{motivo_id}")
async def actualizar_motivo_no_cumplimiento(
    motivo_id: int,
    body: MotivoNoCumplimientoUpdateBody,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> Dict[str, Any]:
    sets = []
    params: Dict[str, Any] = {"mid": motivo_id}
    if body.nombre is not None:
        sets.append("nombre = :n")
        params["n"] = body.nombre.strip()
    if body.aplica_a is not None:
        sets.append("aplica_a = :a")
        params["a"] = body.aplica_a.strip().upper()
    if body.activo is not None:
        sets.append("activo = :act")
        params["act"] = body.activo
    if not sets:
        raise HTTPException(status_code=400, detail="Sin cambios para aplicar")
    row = (
        await db.execute(
            text(f"UPDATE tms_motivo_no_cumplimiento SET {', '.join(sets)} WHERE id = :mid RETURNING id, codigo, nombre, aplica_a, activo"),
            params,
        )
    ).mappings().first()
    if not row:
        raise HTTPException(status_code=404, detail="Motivo no encontrado")
    await db.commit()
    return dict(row)


@router.post("/torre/viajes/{viaje_id}/cierre-entrega")
async def cerrar_entrega_viaje(
    viaje_id: int,
    body: CierreEntregaBody,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> Dict[str, Any]:
    res_tipo = body.resultado.strip().upper()
    if res_tipo not in ("COMPLETA", "PARCIAL", "FALLIDA"):
        raise HTTPException(status_code=400, detail="Resultado debe ser COMPLETA, PARCIAL o FALLIDA")

    viaje = (
        await db.execute(
            text("SELECT id, estado::text AS estado, fecha_programada_entrega FROM tms_viaje WHERE id = :vid AND deleted_at IS NULL"),
            {"vid": viaje_id},
        )
    ).mappings().first()
    if not viaje:
        raise HTTPException(status_code=404, detail="Viaje no encontrado")

    motivo_nombre: Optional[str] = None
    if res_tipo in ("PARCIAL", "FALLIDA"):
        if not body.motivo_id:
            raise HTTPException(status_code=400, detail="Debes seleccionar un motivo de no cumplimiento para entregas parciales o fallidas")
        if await _tabla_existe(db, "tms_motivo_no_cumplimiento"):
            m = (
                await db.execute(text("SELECT nombre FROM tms_motivo_no_cumplimiento WHERE id = :mid"), {"mid": body.motivo_id})
            ).mappings().first()
            if not m:
                raise HTTPException(status_code=404, detail="Motivo de no cumplimiento no encontrado")
            motivo_nombre = m["nombre"]

    now = datetime.now(timezone.utc)
    eta = viaje["fecha_programada_entrega"]
    on_time = True
    if eta is not None:
        eta_utc = eta if eta.tzinfo else eta.replace(tzinfo=timezone.utc)
        on_time = now <= eta_utc

    in_full = res_tipo == "COMPLETA"
    nuevo_estado = "ENTREGADO" if res_tipo in ("COMPLETA", "PARCIAL") else "CANCELADO"

    await db.execute(
        text(
            """
            UPDATE tms_viaje
            SET estado = :est,
                fecha_real_entrega = :now,
                otif_on_time = :ot,
                otif_in_full = :inf,
                otif_motivo = :mot,
                updated_at = :now
            WHERE id = :vid
            """
        ),
        {"est": nuevo_estado, "now": now, "ot": on_time, "inf": in_full, "mot": motivo_nombre, "vid": viaje_id},
    )

    detalle = f"Cierre de entrega: {res_tipo}" + (f" · Motivo: {motivo_nombre}" if motivo_nombre else "") + (f" · {body.observaciones}" if body.observaciones else "")
    if await _tabla_existe(db, "tms_viaje_historial"):
        await db.execute(
            text(
                """
                INSERT INTO tms_viaje_historial (viaje_id, evento, estado_anterior, estado_nuevo, detalle, usuario_id, created_at, updated_at)
                VALUES (:vid, 'CIERRE_ENTREGA', :prev, :est, :det, :uid, :now, :now)
                """
            ),
            {"vid": viaje_id, "prev": viaje["estado"], "est": nuevo_estado, "det": detalle, "uid": _user_id(current_user), "now": now},
        )
    if await _tabla_existe(db, "tms_evento"):
        await db.execute(
            text(
                """
                INSERT INTO tms_evento (viaje_id, tipo_evento, descripcion, timestamp, created_at, updated_at)
                VALUES (:vid, 'ENTREGA', :det, :now, :now, :now)
                """
            ),
            {"vid": viaje_id, "det": detalle, "now": now},
        )
    await db.commit()
    return {"ok": True, "viaje_id": viaje_id, "estado": nuevo_estado, "otif_in_full": in_full, "otif_motivo": motivo_nombre}
