"""Endpoints de trazado vial por carretera, ruta restante/ETA y ligado masivo TMS."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.tms_trazado_vial import (
    ligar_rutas_viajes_en_curso,
    obtener_ruta_restante_viaje,
    obtener_trazado_vial_viaje,
)
from app.infrastructure.models.usuario import Usuario

router = APIRouter(prefix="/tms", tags=["TMS · Trazado vial y ETA"])


@router.get("/viajes/{viaje_id}/trazado-vial")
async def consultar_trazado_vial_viaje(
    viaje_id: int,
    incluir_restante: bool = Query(default=True),
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """Devuelve el mejor trazado por carretera para el viaje (autorizada, sugerida, referencial o línea recta)."""
    res = await obtener_trazado_vial_viaje(
        db, viaje_id, incluir_restante=incluir_restante
    )
    if res is None:
        raise HTTPException(404, "Viaje no encontrado")
    await db.commit()
    return res


@router.get("/viajes/{viaje_id}/restante")
async def consultar_ruta_restante_viaje(
    viaje_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """Devuelve el tramo por carretera desde la última posición válida hasta el destino y la ETA vial."""
    res = await obtener_ruta_restante_viaje(db, viaje_id)
    await db.commit()
    if res is None:
        return {
            "viaje_id": viaje_id,
            "disponible": False,
            "geojson_linea": None,
            "distancia_m": None,
            "duracion_s": None,
            "eta_iso": None,
        }
    return {"viaje_id": viaje_id, "disponible": True, **res}


@router.post("/viajes/ligar-rutas")
async def ligar_rutas_masivo(
    aplicar: bool = Query(
        default=False,
        description="False (por defecto) = solo simulación; True = liga los viajes con coincidencia única.",
    ),
    db: AsyncSession = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Recorre viajes en curso sin ruta_id y propone o aplica ligarlos a rutas aprobadas únicas."""
    rol = str(getattr(getattr(current_user, "rol", None), "value", getattr(current_user, "rol", "")) or "").upper()
    if rol not in ("ADMINISTRADOR", "ADMIN"):
        raise HTTPException(403, "Solo un administrador puede ejecutar el ligado masivo de rutas.")
    res = await ligar_rutas_viajes_en_curso(db, aplicar=aplicar)
    if aplicar:
        await db.commit()
    return res
