"""Endpoints del Centro de Alertas TMS: bandeja, gestión, reglas, simulación y causas."""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.erp_permisos import exigir
from app.core.tms_alertas_motor import (
    ESTADOS_ALERTA,
    evaluar_regla_sql,
    evaluar_todas_las_reglas_esquema,
)
from app.infrastructure.models.usuario import Usuario

router = APIRouter(prefix="/tms/alertas", tags=["TMS · Centro de Alertas"])

PARAMETROS_GEOCERCA_DEFECTO: List[Dict[str, Any]] = [
    {"clave": "geocerca_accuracy_max_m", "etiqueta": "Precisión GPS máxima aceptada (m)", "defecto": 80, "min": 10, "max": 500, "unidad": "m"},
    {"clave": "geocerca_velocidad_max_salto_kmh", "etiqueta": "Velocidad máxima anti-salto GPS (km/h)", "defecto": 150, "min": 80, "max": 300, "unidad": "km/h"},
    {"clave": "geocerca_histeresis_puntos", "etiqueta": "Puntos consecutivos fuera para confirmar desvío", "defecto": 3, "min": 1, "max": 20, "unidad": "pts"},
    {"clave": "geocerca_histeresis_segundos", "etiqueta": "Segundos fuera para confirmar desvío", "defecto": 45, "min": 10, "max": 600, "unidad": "s"},
    {"clave": "geocerca_tolerancia_reincorporacion_m", "etiqueta": "Margen interior para reincorporación (m)", "defecto": 20, "min": 0, "max": 200, "unidad": "m"},
    {"clave": "geocerca_retroceso_min_m", "etiqueta": "Distancia mínima para alertar retroceso (m)", "defecto": 500, "min": 100, "max": 5000, "unidad": "m"},
    {"clave": "geocerca_sin_comunicacion_min", "etiqueta": "Minutos sin señal GPS en corredor", "defecto": 15, "min": 5, "max": 240, "unidad": "min"},
]


# ─── Schemas ──────────────────────────────────────────────────────────────────

class AccionAlertaIn(BaseModel):
    accion: str = Field(..., pattern="^(reconocer|asignar|comentar|escalar|cerrar|descartar|reabrir)$")
    texto: Optional[str] = None
    responsable_id: Optional[int] = None
    causa_cierre_id: Optional[int] = None
    adjunto_id: Optional[int] = None


class AccionMasivaIn(BaseModel):
    alerta_ids: List[int] = Field(..., min_length=1, max_length=200)
    accion: str = Field(..., pattern="^(reconocer|asignar|cerrar|descartar)$")
    responsable_id: Optional[int] = None
    causa_cierre_id: Optional[int] = None
    texto: Optional[str] = None


class ReglaAlertaIn(BaseModel):
    tipo: str = Field(..., min_length=2, max_length=40)
    nombre: str = Field(..., min_length=2, max_length=200)
    activa: bool = False
    severidad: str = Field(default="MEDIA", pattern="^(CRITICA|ALTA|MEDIA|BAJA|INFO)$")
    umbral: Dict[str, Any] = Field(default_factory=dict)
    alcance: Dict[str, Any] = Field(default_factory=dict)
    horario: Dict[str, Any] = Field(default_factory=dict)
    silencio_min: int = Field(default=30, ge=0, le=10080)
    sla_reconocer_min: int = Field(default=20, ge=1, le=10080)
    sla_cerrar_min: int = Field(default=120, ge=1, le=43200)
    escalar_a: List[Any] = Field(default_factory=list)
    canales: Dict[str, Any] = Field(default_factory=lambda: {"app": True})
    nota_disponibilidad: Optional[str] = None


class ReglaAlertaUpdate(BaseModel):
    nombre: Optional[str] = Field(default=None, min_length=2, max_length=200)
    activa: Optional[bool] = None
    severidad: Optional[str] = Field(default=None, pattern="^(CRITICA|ALTA|MEDIA|BAJA|INFO)$")
    umbral: Optional[Dict[str, Any]] = None
    alcance: Optional[Dict[str, Any]] = None
    horario: Optional[Dict[str, Any]] = None
    silencio_min: Optional[int] = Field(default=None, ge=0, le=10080)
    sla_reconocer_min: Optional[int] = Field(default=None, ge=1, le=10080)
    sla_cerrar_min: Optional[int] = Field(default=None, ge=1, le=43200)
    escalar_a: Optional[List[Any]] = None
    canales: Optional[Dict[str, Any]] = None
    nota_disponibilidad: Optional[str] = None


class CausaCierreIn(BaseModel):
    tipo_alerta: Optional[str] = None
    codigo: str = Field(..., min_length=2, max_length=60)
    nombre: str = Field(..., min_length=2, max_length=200)
    activo: bool = True


class PreferenciasAlertaIn(BaseModel):
    severidades: List[str] = Field(default_factory=lambda: ["CRITICA", "ALTA", "MEDIA"])
    canales: Dict[str, bool] = Field(default_factory=lambda: {"app": True, "correo": False, "telegram": False, "whatsapp": False})
    resumen_baja_min: int = Field(default=0, ge=0, le=1440)


# ─── Bandeja y detalle de alertas ─────────────────────────────────────────────

@router.get("/bandeja")
async def listar_bandeja_alertas(
    estado: Optional[str] = None,
    tipo: Optional[str] = None,
    nivel: Optional[str] = None,
    responsable_id: Optional[int] = None,
    viaje_id: Optional[int] = None,
    vehiculo_id: Optional[int] = None,
    conductor_id: Optional[int] = None,
    solo_sla_vencido: bool = False,
    q: Optional[str] = None,
    limit: int = Query(default=100, ge=1, le=300),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    _=Depends(exigir("tms.alertas.ver")),
):
    """Bandeja operable del Centro de Alertas ordenada por riesgo (severidad + SLA + antigüedad)."""
    # Contadores por estado (una sola consulta agregada)
    cnt_rows = (await db.execute(text("""
        SELECT
            COALESCE(estado, CASE WHEN leida THEN 'RECONOCIDA' ELSE 'NUEVA' END) AS est,
            COUNT(*) AS total,
            COUNT(*) FILTER (
                WHERE COALESCE(estado, 'NUEVA') IN ('NUEVA', 'RECONOCIDA', 'EN_GESTION')
                  AND vence_sla_en IS NOT NULL AND vence_sla_en < now()
            ) AS sla_vencido
        FROM tms_alerta
        GROUP BY 1
    """))).all()

    contadores = {e: 0 for e in ESTADOS_ALERTA}
    sla_vencidas = 0
    for est, tot, sv in cnt_rows:
        contadores[str(est)] = int(tot)
        sla_vencidas += int(sv or 0)
    contadores["SLA_VENCIDO"] = sla_vencidas

    conds = ["1=1"]
    params: Dict[str, Any] = {"lim": limit, "off": offset}
    if estado:
        if estado == "ABIERTAS":
            conds.append("COALESCE(a.estado, 'NUEVA') IN ('NUEVA', 'RECONOCIDA', 'EN_GESTION')")
        else:
            conds.append("COALESCE(a.estado, 'NUEVA') = :estado")
            params["estado"] = estado
    if tipo:
        conds.append("a.tipo::text = :tipo")
        params["tipo"] = tipo
    if nivel:
        conds.append("a.nivel::text = :nivel")
        params["nivel"] = nivel
    if responsable_id is not None:
        conds.append("a.responsable_id = :resp_id")
        params["resp_id"] = responsable_id
    if viaje_id is not None:
        conds.append("a.viaje_id = :viaje_id")
        params["viaje_id"] = viaje_id
    if vehiculo_id is not None:
        conds.append("a.vehiculo_id = :vehiculo_id")
        params["vehiculo_id"] = vehiculo_id
    if conductor_id is not None:
        conds.append("a.conductor_id = :conductor_id")
        params["conductor_id"] = conductor_id
    if solo_sla_vencido:
        conds.append(
            "COALESCE(a.estado, 'NUEVA') IN ('NUEVA', 'RECONOCIDA', 'EN_GESTION') "
            "AND a.vence_sla_en IS NOT NULL AND a.vence_sla_en < now()"
        )
    if q and q.strip():
        conds.append(
            "(a.mensaje ILIKE :q OR COALESCE(v.codigo, '') ILIKE :q OR COALESCE(veh.placa, '') ILIKE :q)"
        )
        params["q"] = f"%{q.strip()}%"

    where_sql = " AND ".join(conds)
    rows = (await db.execute(
        text(f"""
            SELECT a.id, a.tipo::text, a.nivel::text, a.mensaje,
                   COALESCE(a.estado, CASE WHEN a.leida THEN 'RECONOCIDA' ELSE 'NUEVA' END) AS estado,
                   a.leida, a.fecha_alerta, a.viaje_id, a.vehiculo_id, a.conductor_id,
                   a.responsable_id, a.vence_sla_en, a.escalada, a.nivel_escalamiento,
                   a.regla_id, a.causa_cierre_id, a.comentario_cierre, a.datos,
                   v.codigo AS viaje_codigo, v.origen_ciudad, v.destino_ciudad,
                   veh.placa AS vehiculo_placa,
                   u.nombre_completo AS responsable_nombre,
                   (a.vence_sla_en IS NOT NULL AND a.vence_sla_en < now()
                    AND COALESCE(a.estado, 'NUEVA') IN ('NUEVA', 'RECONOCIDA', 'EN_GESTION')) AS sla_vencido
            FROM tms_alerta a
            LEFT JOIN tms_viaje v ON v.id = a.viaje_id
            LEFT JOIN tms_vehiculo veh ON veh.id = a.vehiculo_id
            LEFT JOIN usuarios u ON u.id = a.responsable_id
            WHERE {where_sql}
            ORDER BY
                CASE WHEN COALESCE(a.estado, 'NUEVA') IN ('CERRADA', 'DESCARTADA') THEN 1 ELSE 0 END ASC,
                CASE WHEN a.vence_sla_en IS NOT NULL AND a.vence_sla_en < now() THEN 0 ELSE 1 END ASC,
                CASE a.nivel::text
                    WHEN 'CRITICA' THEN 1
                    WHEN 'ALTA' THEN 2
                    WHEN 'MEDIA' THEN 3
                    WHEN 'BAJA' THEN 4
                    ELSE 5
                END ASC,
                a.fecha_alerta DESC
            LIMIT :lim OFFSET :off
        """),
        params,
    )).all()

    items = []
    for r in rows:
        datos_obj = {}
        if r[17]:
            try:
                datos_obj = json.loads(r[17]) if isinstance(r[17], str) else r[17]
            except Exception:
                datos_obj = {}
        items.append({
            "id": int(r[0]),
            "tipo": r[1],
            "nivel": r[2],
            "mensaje": r[3],
            "estado": r[4],
            "leida": bool(r[5]),
            "fecha_alerta": r[6].isoformat() if r[6] else None,
            "viaje_id": r[7],
            "vehiculo_id": r[8],
            "conductor_id": r[9],
            "responsable_id": r[10],
            "responsable_nombre": r[22],
            "vence_sla_en": r[11].isoformat() if r[11] else None,
            "sla_vencido": bool(r[23]),
            "escalada": bool(r[12]),
            "nivel_escalamiento": int(r[13] or 0),
            "regla_id": r[14],
            "causa_cierre_id": r[15],
            "comentario_cierre": r[16],
            "datos": datos_obj,
            "viaje_codigo": r[18],
            "origen_ciudad": r[19],
            "destino_ciudad": r[20],
            "vehiculo_placa": r[21],
        })

    return {"contadores": contadores, "items": items, "total": len(items)}


@router.get("/{alerta_id}/detalle")
async def detalle_alerta(
    alerta_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(exigir("tms.alertas.ver")),
):
    """Detalle completo de una alerta: evidencia, viaje/vehículo/conductor, teléfono, historial y bitácora."""
    a = (await db.execute(
        text("""
            SELECT a.id, a.tipo::text, a.nivel::text, a.mensaje,
                   COALESCE(a.estado, 'NUEVA'), a.leida, a.fecha_alerta,
                   a.viaje_id, a.vehiculo_id, a.conductor_id, a.responsable_id,
                   a.reconocida_en, a.cerrada_en, a.causa_cierre_id, a.comentario_cierre,
                   a.regla_id, a.vence_sla_en, a.escalada, a.nivel_escalamiento, a.datos,
                   v.codigo, v.estado::text, v.origen_ciudad, v.destino_ciudad,
                   veh.placa, veh.marca, veh.modelo,
                   u.nombre_completo AS responsable_nombre,
                   cc.nombre AS causa_cierre_nombre
            FROM tms_alerta a
            LEFT JOIN tms_viaje v ON v.id = a.viaje_id
            LEFT JOIN tms_vehiculo veh ON veh.id = a.vehiculo_id
            LEFT JOIN usuarios u ON u.id = a.responsable_id
            LEFT JOIN tms_causa_cierre cc ON cc.id = a.causa_cierre_id
            WHERE a.id = :id
        """),
        {"id": alerta_id},
    )).first()
    if not a:
        raise HTTPException(404, "Alerta no encontrada")

    # Datos del conductor (incluyendo teléfono para botón WhatsApp wa.me)
    conductor_info = None
    cond_id = a[9]
    if cond_id is None and a[7] is not None:
        cond_id = (await db.execute(
            text("SELECT conductor_hcm_id FROM tms_viaje WHERE id = :vid"), {"vid": a[7]}
        )).scalar_one_or_none()
    if cond_id is not None:
        c_row = (await db.execute(
            text("""
                SELECT c.id, c.num_licencia, col.nombres, col.apellidos, col.telefono
                FROM hcm_conductor c
                LEFT JOIN hcm_colaborador col ON col.id = c.colaborador_id
                WHERE c.id = :cid
            """),
            {"cid": int(cond_id)},
        )).first()
        if c_row:
            conductor_info = {
                "id": int(c_row[0]),
                "num_licencia": c_row[1],
                "nombre": f"{c_row[2] or ''} {c_row[3] or ''}".strip() or f"Conductor #{c_row[0]}",
                "telefono": c_row[4],
            }

    # Última posición para mini-mapa
    posicion = None
    if a[7] is not None:
        ev = (await db.execute(
            text("""
                SELECT lat, lng, timestamp
                FROM tms_evento
                WHERE viaje_id = :vid AND lat IS NOT NULL AND lng IS NOT NULL
                ORDER BY timestamp DESC
                LIMIT 1
            """),
            {"vid": a[7]},
        )).first()
        if ev:
            posicion = {"lat": float(ev[0]), "lng": float(ev[1]), "timestamp": ev[2].isoformat() if ev[2] else None}

    # Historial de alertas del mismo viaje
    historial_viaje = []
    if a[7] is not None:
        h_rows = (await db.execute(
            text("""
                SELECT id, tipo::text, nivel::text, COALESCE(estado, 'NUEVA'), mensaje, fecha_alerta
                FROM tms_alerta
                WHERE viaje_id = :vid AND id <> :aid
                ORDER BY fecha_alerta DESC
                LIMIT 15
            """),
            {"vid": a[7], "aid": alerta_id},
        )).all()
        historial_viaje = [
            {
                "id": int(h[0]), "tipo": h[1], "nivel": h[2], "estado": h[3],
                "mensaje": h[4], "fecha_alerta": h[5].isoformat() if h[5] else None,
            }
            for h in h_rows
        ]

    # Bitácora de gestión
    b_rows = (await db.execute(
        text("""
            SELECT g.id, g.accion, g.texto, g.creado_en, g.usuario_id, u.nombre_completo
            FROM tms_alerta_gestion g
            LEFT JOIN usuarios u ON u.id = g.usuario_id
            WHERE g.alerta_id = :aid
            ORDER BY g.creado_en DESC
            LIMIT 50
        """),
        {"aid": alerta_id},
    )).all()
    bitacora = [
        {
            "id": int(b[0]),
            "accion": b[1],
            "texto": b[2],
            "creado_en": b[3].isoformat() if b[3] else None,
            "usuario_id": b[4],
            "usuario_nombre": b[5] or "Sistema",
        }
        for b in b_rows
    ]

    datos_obj = {}
    if a[19]:
        try:
            datos_obj = json.loads(a[19]) if isinstance(a[19], str) else a[19]
        except Exception:
            datos_obj = {}

    return {
        "id": int(a[0]),
        "tipo": a[1],
        "nivel": a[2],
        "mensaje": a[3],
        "estado": a[4],
        "leida": bool(a[5]),
        "fecha_alerta": a[6].isoformat() if a[6] else None,
        "viaje_id": a[7],
        "vehiculo_id": a[8],
        "conductor_id": cond_id,
        "responsable_id": a[10],
        "responsable_nombre": a[27],
        "reconocida_en": a[11].isoformat() if a[11] else None,
        "cerrada_en": a[12].isoformat() if a[12] else None,
        "causa_cierre_id": a[13],
        "causa_cierre_nombre": a[28],
        "comentario_cierre": a[14],
        "regla_id": a[15],
        "vence_sla_en": a[16].isoformat() if a[16] else None,
        "escalada": bool(a[17]),
        "nivel_escalamiento": int(a[18] or 0),
        "datos": datos_obj,
        "viaje": {
            "id": a[7], "codigo": a[20], "estado": a[21],
            "origen_ciudad": a[22], "destino_ciudad": a[23],
        } if a[7] else None,
        "vehiculo": {
            "id": a[8], "placa": a[24], "marca": a[25], "modelo": a[26],
        } if a[8] else None,
        "conductor": conductor_info,
        "posicion": posicion,
        "historial_viaje": historial_viaje,
        "bitacora": bitacora,
    }


async def _aplicar_accion_alerta(
    db: AsyncSession, alerta_id: int, data: AccionAlertaIn, usuario: Usuario
) -> Dict[str, Any]:
    existe = (await db.execute(
        text("SELECT estado FROM tms_alerta WHERE id = :id"), {"id": alerta_id}
    )).scalar_one_or_none()
    if existe is None:
        raise HTTPException(404, "Alerta no encontrada")

    acc = data.accion
    uid = usuario.id

    if acc == "reconocer":
        await db.execute(
            text("""
                UPDATE tms_alerta
                SET estado = CASE WHEN estado = 'NUEVA' THEN 'RECONOCIDA' ELSE estado END,
                    leida = true,
                    reconocida_en = COALESCE(reconocida_en, now()),
                    reconocida_por_id = COALESCE(reconocida_por_id, :uid),
                    responsable_id = COALESCE(responsable_id, :uid)
                WHERE id = :id
            """),
            {"id": alerta_id, "uid": uid},
        )
    elif acc == "asignar":
        if not data.responsable_id:
            raise HTTPException(422, "Debe indicar responsable_id para asignar")
        await db.execute(
            text("""
                UPDATE tms_alerta
                SET responsable_id = :resp,
                    estado = CASE WHEN estado = 'NUEVA' THEN 'EN_GESTION' ELSE estado END,
                    leida = true
                WHERE id = :id
            """),
            {"id": alerta_id, "resp": data.responsable_id},
        )
    elif acc == "comentar":
        if not (data.texto or "").strip():
            raise HTTPException(422, "El comentario no puede estar vacío")
        await db.execute(
            text("""
                UPDATE tms_alerta
                SET estado = CASE WHEN estado IN ('NUEVA', 'RECONOCIDA') THEN 'EN_GESTION' ELSE estado END,
                    leida = true
                WHERE id = :id
            """),
            {"id": alerta_id},
        )
    elif acc == "escalar":
        await db.execute(
            text("""
                UPDATE tms_alerta
                SET escalada = true,
                    nivel_escalamiento = COALESCE(nivel_escalamiento, 0) + 1,
                    leida = true
                WHERE id = :id
            """),
            {"id": alerta_id},
        )
    elif acc in ("cerrar", "descartar"):
        est_fin = "CERRADA" if acc == "cerrar" else "DESCARTADA"
        await db.execute(
            text("""
                UPDATE tms_alerta
                SET estado = :est,
                    leida = true,
                    cerrada_en = now(),
                    cerrada_por_id = :uid,
                    causa_cierre_id = COALESCE(:causa, causa_cierre_id),
                    comentario_cierre = COALESCE(:txt, comentario_cierre)
                WHERE id = :id
            """),
            {"id": alerta_id, "est": est_fin, "uid": uid, "causa": data.causa_cierre_id, "txt": data.texto},
        )
    elif acc == "reabrir":
        await db.execute(
            text("""
                UPDATE tms_alerta
                SET estado = 'EN_GESTION',
                    cerrada_en = NULL,
                    cerrada_por_id = NULL
                WHERE id = :id
            """),
            {"id": alerta_id},
        )

    await db.execute(
        text("""
            INSERT INTO tms_alerta_gestion (alerta_id, usuario_id, accion, texto, adjunto_id)
            VALUES (:aid, :uid, :acc, :txt, :adj)
        """),
        {
            "aid": alerta_id,
            "uid": uid,
            "acc": acc.upper(),
            "txt": data.texto or (f"Asignada a usuario #{data.responsable_id}" if acc == "asignar" else None),
            "adj": data.adjunto_id,
        },
    )
    return {"id": alerta_id, "accion": acc, "ok": True}


@router.post("/{alerta_id}/accion")
async def gestionar_alerta(
    alerta_id: int,
    body: AccionAlertaIn,
    db: AsyncSession = Depends(get_db),
    current_user: Usuario = Depends(exigir("tms.alertas.gestionar")),
):
    res = await _aplicar_accion_alerta(db, alerta_id, body, current_user)
    await db.commit()
    return res


@router.post("/masivo")
async def gestionar_alertas_masivo(
    body: AccionMasivaIn,
    db: AsyncSession = Depends(get_db),
    current_user: Usuario = Depends(exigir("tms.alertas.gestionar")),
):
    procesadas = 0
    for aid in body.alerta_ids:
        try:
            await _aplicar_accion_alerta(
                db,
                aid,
                AccionAlertaIn(
                    accion=body.accion,
                    responsable_id=body.responsable_id,
                    causa_cierre_id=body.causa_cierre_id,
                    texto=body.texto,
                ),
                current_user,
            )
            procesadas += 1
        except HTTPException:
            continue
    await db.commit()
    return {"procesadas": procesadas, "total_solicitadas": len(body.alerta_ids)}


# ─── Reglas de alertas y simulación ───────────────────────────────────────────

@router.get("/reglas")
async def listar_reglas(
    db: AsyncSession = Depends(get_db),
    _=Depends(exigir("tms.alertas.ver")),
):
    rows = (await db.execute(text("""
        SELECT id, tipo, nombre, activa, severidad, umbral, alcance, horario,
               silencio_min, sla_reconocer_min, sla_cerrar_min, escalar_a,
               canales, es_plantilla, nota_disponibilidad, updated_at
        FROM tms_regla_alerta
        ORDER BY id ASC
    """))).all()
    return [
        {
            "id": int(r[0]), "tipo": r[1], "nombre": r[2], "activa": bool(r[3]),
            "severidad": r[4], "umbral": r[5] or {}, "alcance": r[6] or {},
            "horario": r[7] or {}, "silencio_min": int(r[8]),
            "sla_reconocer_min": int(r[9]), "sla_cerrar_min": int(r[10]),
            "escalar_a": r[11] or [], "canales": r[12] or {"app": True},
            "es_plantilla": bool(r[13]), "nota_disponibilidad": r[14],
            "updated_at": r[15].isoformat() if r[15] else None,
        }
        for r in rows
    ]


@router.post("/reglas", status_code=201)
async def crear_regla(
    body: ReglaAlertaIn,
    db: AsyncSession = Depends(get_db),
    _=Depends(exigir("tms.alertas.configurar")),
):
    rid = (await db.execute(
        text("""
            INSERT INTO tms_regla_alerta (
                tipo, nombre, activa, severidad, umbral, alcance, horario,
                silencio_min, sla_reconocer_min, sla_cerrar_min,
                escalar_a, canales, es_plantilla, nota_disponibilidad
            )
            VALUES (
                :tipo, :nombre, :activa, :sev,
                CAST(:umbral AS jsonb), CAST(:alcance AS jsonb), CAST(:horario AS jsonb),
                :sil, :sla_r, :sla_c,
                CAST(:esc AS jsonb), CAST(:can AS jsonb), false, :nota
            )
            RETURNING id
        """),
        {
            "tipo": body.tipo.upper(),
            "nombre": body.nombre.strip(),
            "activa": body.activa,
            "sev": body.severidad,
            "umbral": json.dumps(body.umbral),
            "alcance": json.dumps(body.alcance),
            "horario": json.dumps(body.horario),
            "sil": body.silencio_min,
            "sla_r": body.sla_reconocer_min,
            "sla_c": body.sla_cerrar_min,
            "esc": json.dumps(body.escalar_a),
            "can": json.dumps(body.canales),
            "nota": body.nota_disponibilidad,
        },
    )).scalar_one()
    await db.commit()
    return {"id": int(rid), **body.model_dump()}


@router.put("/reglas/{regla_id}")
async def editar_regla(
    regla_id: int,
    body: ReglaAlertaUpdate,
    db: AsyncSession = Depends(get_db),
    _=Depends(exigir("tms.alertas.configurar")),
):
    cambios = body.model_dump(exclude_unset=True)
    if not cambios:
        raise HTTPException(400, "No se enviaron cambios")
    sets = []
    params: Dict[str, Any] = {"id": regla_id}
    json_cols = {"umbral", "alcance", "horario", "escalar_a", "canales"}
    for k, v in cambios.items():
        if k in json_cols:
            sets.append(f"{k} = CAST(:{k} AS jsonb)")
            params[k] = json.dumps(v)
        else:
            sets.append(f"{k} = :{k}")
            params[k] = v
    res = (await db.execute(
        text(f"UPDATE tms_regla_alerta SET {', '.join(sets)}, updated_at = now() WHERE id = :id RETURNING id"),
        params,
    )).scalar_one_or_none()
    if res is None:
        raise HTTPException(404, "Regla no encontrada")
    await db.commit()
    return {"id": int(res), "actualizada": True}


@router.delete("/reglas/{regla_id}", status_code=204)
async def eliminar_regla(
    regla_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(exigir("tms.alertas.configurar")),
):
    await db.execute(text("DELETE FROM tms_regla_alerta WHERE id = :id"), {"id": regla_id})
    await db.commit()


@router.post("/reglas/{regla_id}/simular")
async def simular_regla(
    regla_id: int,
    dias: int = Query(default=7, ge=1, le=30),
    db: AsyncSession = Depends(get_db),
    _=Depends(exigir("tms.alertas.configurar")),
):
    """Simula cuántas alertas habría generado la regla en los últimos N días sin crear ninguna."""
    r = (await db.execute(
        text("SELECT id, tipo, nombre, severidad, umbral, alcance, horario FROM tms_regla_alerta WHERE id = :id"),
        {"id": regla_id},
    )).first()
    if not r:
        raise HTTPException(404, "Regla no encontrada")
    regla = {
        "id": int(r[0]), "tipo": r[1], "nombre": r[2], "severidad": r[3],
        "umbral": r[4], "alcance": r[5], "horario": r[6],
    }
    return await evaluar_regla_sql(db, regla, simular=True, dias_sim=dias)


@router.post("/reglas/evaluar-ahora")
async def evaluar_reglas_ahora(
    db: AsyncSession = Depends(get_db),
    _=Depends(exigir("tms.alertas.configurar")),
):
    """Ejecuta una pasada inmediata de evaluación de reglas activas y escalamientos."""
    res = await evaluar_todas_las_reglas_esquema(db)
    await db.commit()
    return res


# ─── Causas de cierre, preferencias y parámetros de geocercas ─────────────────

@router.get("/causas-cierre")
async def listar_causas_cierre(
    db: AsyncSession = Depends(get_db),
    _=Depends(exigir("tms.alertas.ver")),
):
    rows = (await db.execute(text("""
        SELECT id, tipo_alerta, codigo, nombre, activo
        FROM tms_causa_cierre
        ORDER BY tipo_alerta NULLS FIRST, nombre ASC
    """))).all()
    return [
        {"id": int(r[0]), "tipo_alerta": r[1], "codigo": r[2], "nombre": r[3], "activo": bool(r[4])}
        for r in rows
    ]


@router.post("/causas-cierre", status_code=201)
async def crear_causa_cierre(
    body: CausaCierreIn,
    db: AsyncSession = Depends(get_db),
    _=Depends(exigir("tms.alertas.configurar")),
):
    cid = (await db.execute(
        text("""
            INSERT INTO tms_causa_cierre (tipo_alerta, codigo, nombre, activo)
            VALUES (:tipo, :cod, :nom, :act)
            RETURNING id
        """),
        {"tipo": body.tipo_alerta, "cod": body.codigo.upper().strip(), "nom": body.nombre.strip(), "act": body.activo},
    )).scalar_one()
    await db.commit()
    return {"id": int(cid), **body.model_dump()}


@router.get("/preferencias")
async def obtener_preferencias_alertas(
    db: AsyncSession = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    row = (await db.execute(
        text("SELECT severidades, canales, resumen_baja_min FROM tms_alerta_preferencia_usuario WHERE usuario_id = :u"),
        {"u": current_user.id},
    )).first()
    if not row:
        return {
            "severidades": ["CRITICA", "ALTA", "MEDIA"],
            "canales": {"app": True, "correo": False, "telegram": False, "whatsapp": False},
            "resumen_baja_min": 0,
        }
    return {"severidades": row[0], "canales": row[1], "resumen_baja_min": int(row[2])}


@router.put("/preferencias")
async def guardar_preferencias_alertas(
    body: PreferenciasAlertaIn,
    db: AsyncSession = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    await db.execute(
        text("""
            INSERT INTO tms_alerta_preferencia_usuario (usuario_id, severidades, canales, resumen_baja_min, updated_at)
            VALUES (:u, CAST(:sev AS jsonb), CAST(:can AS jsonb), :res, now())
            ON CONFLICT (usuario_id) DO UPDATE SET
                severidades = EXCLUDED.severidades,
                canales = EXCLUDED.canales,
                resumen_baja_min = EXCLUDED.resumen_baja_min,
                updated_at = now()
        """),
        {
            "u": current_user.id,
            "sev": json.dumps(body.severidades),
            "can": json.dumps(body.canales),
            "res": body.resumen_baja_min,
        },
    )
    await db.commit()
    return body.model_dump()


@router.get("/parametros-geocerca")
async def listar_parametros_geocerca(
    db: AsyncSession = Depends(get_db),
    _=Depends(exigir("tms.alertas.ver")),
):
    rows = (await db.execute(text(
        "SELECT clave, valor FROM tms_parametro WHERE clave LIKE 'geocerca_%'"
    ))).all()
    actuales = {str(k): str(v) for k, v in rows}
    salida = []
    for p in PARAMETROS_GEOCERCA_DEFECTO:
        val = p["defecto"]
        if p["clave"] in actuales:
            try:
                val = float(actuales[p["clave"]])
            except ValueError:
                pass
        salida.append({**p, "valor": val})
    return salida


@router.put("/parametros-geocerca")
async def guardar_parametros_geocerca(
    valores: Dict[str, float],
    db: AsyncSession = Depends(get_db),
    _=Depends(exigir("tms.alertas.configurar")),
):
    permitidos = {p["clave"]: p for p in PARAMETROS_GEOCERCA_DEFECTO}
    for clave, valor in valores.items():
        if clave not in permitidos:
            continue
        meta = permitidos[clave]
        v = float(valor)
        if not (meta["min"] <= v <= meta["max"]):
            raise HTTPException(422, f"{clave} debe estar entre {meta['min']} y {meta['max']}")
        await db.execute(
            text("""
                INSERT INTO tms_parametro (clave, valor, descripcion)
                VALUES (:c, :v, :d)
                ON CONFLICT (clave) DO UPDATE SET valor = EXCLUDED.valor
            """),
            {"c": clave, "v": str(v), "d": meta["etiqueta"]},
        )
    await db.commit()
    return {"actualizados": len(valores)}
