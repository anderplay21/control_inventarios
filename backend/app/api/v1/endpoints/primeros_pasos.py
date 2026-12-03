from datetime import datetime, timezone
from typing import Dict, Set
from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.schemas.primeros_pasos import (
    ConfigEmpresaPatch,
    ConfigEmpresaResponse,
    ProgresoPatchRequest,
    ProgresoResponse,
)
from app.core.acceso_modulos import modulos_de
from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin
from app.core.modulos_servidor import cargado
from app.core.tenant import ESQUEMA_POR_DEFECTO, esquema_actual
from app.infrastructure.models.primeros_pasos import (
    PrimerosPasosConfig,
    PrimerosPasosEvento,
    PrimerosPasosProgreso,
)
from app.infrastructure.models.usuario import Usuario

router = APIRouter(prefix="/primeros-pasos", tags=["Primeros pasos"])


async def _modulos_empresa() -> Set[str]:
    esq = esquema_actual()
    if not esq or esq == ESQUEMA_POR_DEFECTO:
        return {"*"}
    codigo = esq[4:] if esq.startswith("cli_") else esq
    try:
        return await modulos_de(codigo)
    except Exception:
        return {"*"}


async def _hitos_derivables(db: AsyncSession, uid: int) -> Dict[str, bool]:
    """Calcula hitos reales en una sola consulta SQL agregada con EXISTS."""
    mods = await _modulos_empresa()
    todos = "*" in mods or len(mods) == 0

    columnas = [
        "EXISTS(SELECT 1 FROM usuarios WHERE id <> :uid AND activo = true) AS usuario_invitado"
    ]
    if (todos or "eam" in mods) and cargado("eam"):
        columnas.append("EXISTS(SELECT 1 FROM eam_activo) AS eam_primer_activo_creado")
        columnas.append("EXISTS(SELECT 1 FROM eam_orden_trabajo) AS eam_primera_ot_creada")
    if (todos or "wms" in mods) and cargado("wms"):
        columnas.append("EXISTS(SELECT 1 FROM wms_recepciones) AS wms_primera_recepcion")
    if (todos or "pos" in mods) and cargado("pos"):
        columnas.append("EXISTS(SELECT 1 FROM pos_venta) AS pos_primera_venta")
    if (todos or "crm" in mods) and cargado("crm"):
        columnas.append("EXISTS(SELECT 1 FROM crm_lead) AS crm_primer_prospecto")

    sql = text("SELECT " + ", ".join(columnas))
    row = (await db.execute(sql, {"uid": uid})).mappings().first()
    if not row:
        return {}

    mapa = {
        "usuario_invitado": "usuario.invitado",
        "eam_primer_activo_creado": "eam.primer_activo_creado",
        "eam_primera_ot_creada": "eam.primera_ot_creada",
        "wms_primera_recepcion": "wms.primera_recepcion",
        "pos_primera_venta": "pos.primera_venta",
        "crm_primer_prospecto": "crm.primer_prospecto",
    }
    return {clave_hito: bool(row[col]) for col, clave_hito in mapa.items() if col in row and row[col]}


async def _obtener_config(db: AsyncSession) -> PrimerosPasosConfig:
    res = await db.execute(select(PrimerosPasosConfig).where(PrimerosPasosConfig.id == 1))
    cfg = res.scalar_one_or_none()
    if not cfg:
        cfg = PrimerosPasosConfig(id=1, habilitado=True)
        db.add(cfg)
        await db.flush()
    return cfg


async def _obtener_progreso(db: AsyncSession, uid: int) -> PrimerosPasosProgreso:
    res = await db.execute(select(PrimerosPasosProgreso).where(PrimerosPasosProgreso.usuario_id == uid))
    prog = res.scalar_one_or_none()
    if not prog:
        prog = PrimerosPasosProgreso(
            usuario_id=uid,
            tours={},
            hitos={},
            checklist_oculto=False,
            bienvenida_vista=False,
        )
        db.add(prog)
        await db.flush()
    return prog


@router.get("/progreso", response_model=ProgresoResponse)
async def obtener_progreso(
    db: AsyncSession = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    cfg = await _obtener_config(db)
    prog = await _obtener_progreso(db, current_user.id)
    derivados = await _hitos_derivables(db, current_user.id)

    hitos = dict(prog.hitos or {})
    for k, v in derivados.items():
        if v:
            hitos[k] = True

    # Si el perfil tiene nombre y apellido completos, se marca el hito de perfil
    if current_user.nombre and current_user.apellido:
        hitos.setdefault("perfil.completado", True)

    bienvenida_vista = bool(prog.bienvenida_vista)
    checklist_oculto = bool(prog.checklist_oculto)
    if cfg.forzado_en and prog.actualizado_en and prog.actualizado_en < cfg.forzado_en:
        bienvenida_vista = False
        checklist_oculto = False

    await db.commit()
    return ProgresoResponse(
        tours=dict(prog.tours or {}),
        hitos=hitos,
        checklist_oculto=checklist_oculto,
        bienvenida_vista=bienvenida_vista,
        actualizado_en=prog.actualizado_en,
        empresa_habilitado=bool(cfg.habilitado),
    )


@router.patch("/progreso", response_model=ProgresoResponse)
async def actualizar_progreso(
    body: ProgresoPatchRequest,
    db: AsyncSession = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    cfg = await _obtener_config(db)
    prog = await _obtener_progreso(db, current_user.id)

    tours = dict(prog.tours or {})
    if body.tour_id and body.tour:
        tours[body.tour_id] = {
            "estado": body.tour.estado,
            "paso": body.tour.paso,
            "version": body.tour.version,
            "fecha": datetime.now(timezone.utc).isoformat(),
        }
        prog.tours = tours

    hitos = dict(prog.hitos or {})
    if body.hito_id:
        hitos[body.hito_id] = bool(body.hito_valor if body.hito_valor is not None else True)
        prog.hitos = hitos

    if body.checklist_oculto is not None:
        prog.checklist_oculto = body.checklist_oculto
    if body.bienvenida_vista is not None:
        prog.bienvenida_vista = body.bienvenida_vista

    if body.evento:
        db.add(
            PrimerosPasosEvento(
                usuario_id=current_user.id,
                evento=body.evento,
                tour_id=body.tour_id,
                paso=body.paso_evento if body.paso_evento is not None else (body.tour.paso if body.tour else None),
                hito_id=body.hito_id,
            )
        )

    prog.actualizado_en = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(prog)

    return ProgresoResponse(
        tours=dict(prog.tours or {}),
        hitos=dict(prog.hitos or {}),
        checklist_oculto=bool(prog.checklist_oculto),
        bienvenida_vista=bool(prog.bienvenida_vista),
        actualizado_en=prog.actualizado_en,
        empresa_habilitado=bool(cfg.habilitado),
    )


@router.post("/reiniciar", response_model=ProgresoResponse)
async def reiniciar_progreso(
    db: AsyncSession = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    cfg = await _obtener_config(db)
    prog = await _obtener_progreso(db, current_user.id)
    prog.tours = {}
    prog.checklist_oculto = False
    prog.bienvenida_vista = False
    prog.actualizado_en = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(prog)

    return ProgresoResponse(
        tours={},
        hitos=dict(prog.hitos or {}),
        checklist_oculto=False,
        bienvenida_vista=False,
        actualizado_en=prog.actualizado_en,
        empresa_habilitado=bool(cfg.habilitado),
    )


@router.get("/config", response_model=ConfigEmpresaResponse)
async def obtener_config_empresa(
    db: AsyncSession = Depends(get_db),
    _: Usuario = Depends(require_admin),
):
    cfg = await _obtener_config(db)
    await db.commit()
    return ConfigEmpresaResponse(habilitado=bool(cfg.habilitado), forzado_en=cfg.forzado_en)


@router.patch("/config", response_model=ConfigEmpresaResponse)
async def actualizar_config_empresa(
    body: ConfigEmpresaPatch,
    db: AsyncSession = Depends(get_db),
    _: Usuario = Depends(require_admin),
):
    cfg = await _obtener_config(db)
    if body.habilitado is not None:
        cfg.habilitado = body.habilitado
    if body.forzar_todos:
        cfg.forzado_en = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(cfg)
    return ConfigEmpresaResponse(habilitado=bool(cfg.habilitado), forzado_en=cfg.forzado_en)


@router.get("/metricas")
async def obtener_metricas_primeros_pasos(
    db: AsyncSession = Depends(get_db),
    _: Usuario = Depends(require_admin),
):
    total_usuarios = (
        await db.execute(select(func.count(Usuario.id)).where(Usuario.activo == True))  # noqa: E712
    ).scalar() or 0

    con_bienvenida = (
        await db.execute(
            select(func.count(PrimerosPasosProgreso.id)).where(PrimerosPasosProgreso.bienvenida_vista == True)  # noqa: E712
        )
    ).scalar() or 0

    completados_general = (
        await db.execute(
            text(
                "SELECT count(*) FROM primeros_pasos_progreso "
                "WHERE tours -> 'plataforma.basico' ->> 'estado' = 'completado'"
            )
        )
    ).scalar() or 0

    abandonos_res = await db.execute(
        select(
            PrimerosPasosEvento.tour_id,
            PrimerosPasosEvento.paso,
            func.count(PrimerosPasosEvento.id).label("total"),
        )
        .where(PrimerosPasosEvento.evento == "tour_saltado")
        .group_by(PrimerosPasosEvento.tour_id, PrimerosPasosEvento.paso)
        .order_by(func.count(PrimerosPasosEvento.id).desc())
        .limit(20)
    )
    abandonos = [
        {"tour_id": r.tour_id, "paso": r.paso or 0, "total": r.total}
        for r in abandonos_res.all()
        if r.tour_id
    ]

    iniciados_res = await db.execute(
        select(
            PrimerosPasosEvento.tour_id,
            func.count(PrimerosPasosEvento.id).label("total"),
        )
        .where(PrimerosPasosEvento.evento == "tour_iniciado")
        .group_by(PrimerosPasosEvento.tour_id)
    )
    iniciados = {r.tour_id: r.total for r in iniciados_res.all() if r.tour_id}

    completados_res = await db.execute(
        select(
            PrimerosPasosEvento.tour_id,
            func.count(PrimerosPasosEvento.id).label("total"),
        )
        .where(PrimerosPasosEvento.evento == "tour_completado")
        .group_by(PrimerosPasosEvento.tour_id)
    )
    completados = {r.tour_id: r.total for r in completados_res.all() if r.tour_id}

    porcentaje_onboarding = round((completados_general / total_usuarios) * 100, 1) if total_usuarios > 0 else 0.0

    return {
        "total_usuarios": total_usuarios,
        "usuarios_bienvenida_vista": con_bienvenida,
        "usuarios_tour_general_completado": completados_general,
        "porcentaje_completado": porcentaje_onboarding,
        "abandonos": abandonos,
        "iniciados_por_tour": iniciados,
        "completados_por_tour": completados,
    }
