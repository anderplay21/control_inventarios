"""Endpoints de trazados de ruta y geocercas en corredor del TMS (Fase 2)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db, postgis_disponible
from app.core.dependencies import get_current_user
from app.core.divipola_colombia import buscar_divipola
from app.core.erp_permisos import exigir
from app.core.tms_geocercas_service import (
    ANCHO_DEFECTO_M,
    ErrorGeocerca,
    actualizar_corredor,
    aprobar_trazado,
    crear_trazado_borrador,
    duplicar_trazado,
    exportar_trazado_geojson,
    exportar_trazado_kml,
    listar_tramos_bbox,
    listar_trazados_ruta,
    obtener_trazado_detalle,
)
from app.core.tms_routing import (
    PerfilCamion,
    PuntoRutaInput,
    ValhallaNoConfiguradoError,
    ValhallaNoDisponibleError,
    ValhallaSinRutaError,
    calcular_ruta_valhalla,
    estado_valhalla,
)
from app.infrastructure.models.tms import TMSRuta
from app.infrastructure.models.usuario import Usuario

router = APIRouter(prefix="/tms", tags=["TMS · Geocercas en corredor"])


def _exigir_postgis() -> None:
    if not postgis_disponible():
        raise HTTPException(
            503,
            "PostGIS no está habilitado en este servidor PostgreSQL. "
            "Consulte deploy/POSTGIS.md para activarlo.",
        )


def _traducir_error(exc: ErrorGeocerca) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.mensaje)


# ─── Schemas de petición ──────────────────────────────────────────────────────

class PuntoCoordenadaIn(BaseModel):
    lat: float = Field(..., ge=-90, le=90)
    lng: float = Field(..., ge=-180, le=180)
    tipo: str = Field(default="break", pattern="^(break|through|via)$")
    etiqueta: Optional[str] = None


class PerfilCamionIn(BaseModel):
    altura_m: float = Field(default=4.1, ge=1.5, le=6.0)
    ancho_m: float = Field(default=2.6, ge=1.5, le=4.0)
    largo_m: float = Field(default=16.5, ge=4.0, le=30.0)
    peso_t: float = Field(default=35.0, ge=1.0, le=80.0)
    peso_eje_t: float = Field(default=11.0, ge=1.0, le=20.0)
    hazmat: bool = False
    evitar_peajes: bool = False
    evitar_autopistas: bool = False


class GenerarTrazadoRequest(BaseModel):
    puntos: List[PuntoCoordenadaIn] = Field(..., min_length=2)
    perfil: Optional[PerfilCamionIn] = None
    alternativas: int = Field(default=2, ge=0, le=3)
    excluir: Optional[List[PuntoCoordenadaIn]] = None


class ZonaRutaIn(BaseModel):
    nombre: str = Field(..., min_length=1, max_length=150)
    tipo: str
    geojson: Optional[Dict[str, Any]] = None
    lat: Optional[float] = None
    lng: Optional[float] = None
    radio_m: Optional[float] = None
    permanencia_max_min: Optional[int] = None


class CrearTrazadoRequest(BaseModel):
    geojson_linea: Dict[str, Any]
    distancia_m: Optional[float] = None
    duracion_s: Optional[int] = None
    perfil_vehiculo: Optional[Dict[str, Any]] = None
    waypoints: Optional[List[Dict[str, Any]]] = None
    ancho_defecto_m: float = Field(default=ANCHO_DEFECTO_M, ge=30, le=2000)
    fuente: str = "VALHALLA"
    notas: Optional[str] = None
    zonas: Optional[List[ZonaRutaIn]] = None


class TramoOverrideIn(BaseModel):
    secuencia: int = Field(..., ge=1)
    ancho_m: Optional[float] = Field(default=None, ge=30, le=2000)
    velocidad_max_kmh: Optional[float] = Field(default=None, ge=10, le=140)
    tipo_zona: Optional[str] = None


class ActualizarCorredorRequest(BaseModel):
    ancho_defecto_m: Optional[float] = Field(default=None, ge=30, le=2000)
    tramos: Optional[List[TramoOverrideIn]] = None
    zonas: Optional[List[ZonaRutaIn]] = None
    notas: Optional[str] = None


# ─── Catálogo DIVIPOLA y estado Valhalla ──────────────────────────────────────

@router.get("/divipola")
async def buscar_municipios_divipola(
    q: str = Query(default="", max_length=80),
    limit: int = Query(default=20, ge=1, le=100),
    _=Depends(get_current_user),
):
    return buscar_divipola(q=q, limit=limit)


@router.get("/valhalla/estado")
async def consultar_estado_valhalla(_=Depends(get_current_user)):
    est = await estado_valhalla()
    est["postgis_disponible"] = postgis_disponible()
    return est


# ─── Generación y gestión de trazados y geocercas en corredor ─────────────────

@router.post("/rutas/{ruta_id}/trazados/generar")
async def generar_trazado_ruta(
    ruta_id: int,
    body: GenerarTrazadoRequest,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    ruta = await db.get(TMSRuta, ruta_id)
    if not ruta:
        raise HTTPException(404, "Ruta no encontrada")

    perfil = PerfilCamion(**body.perfil.model_dump()) if body.perfil else PerfilCamion()
    puntos = [PuntoRutaInput(lat=p.lat, lng=p.lng, tipo=p.tipo) for p in body.puntos]
    excluir = [(e.lat, e.lng) for e in (body.excluir or [])]

    try:
        alternativas = await calcular_ruta_valhalla(
            puntos=puntos,
            perfil=perfil,
            alternativas=body.alternativas,
            excluir=excluir or None,
        )
    except (ValhallaNoConfiguradoError, ValhallaNoDisponibleError) as exc:
        raise HTTPException(503, str(exc))
    except ValhallaSinRutaError as exc:
        raise HTTPException(422, str(exc))

    return {
        "ruta_id": ruta_id,
        "alternativas": [
            {
                "indice": a.indice,
                "geojson_linea": a.a_geojson(),
                "distancia_m": a.distancia_m,
                "duracion_s": a.duracion_s,
                "resumen": a.resumen,
                "tiene_peajes": a.tiene_peajes,
                "tramos_resumen": a.tramos_resumen,
            }
            for a in alternativas
        ],
    }


@router.post("/rutas/{ruta_id}/trazados", status_code=201)
async def guardar_trazado_borrador(
    ruta_id: int,
    body: CrearTrazadoRequest,
    db: AsyncSession = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _exigir_postgis()
    ruta = await db.get(TMSRuta, ruta_id)
    if not ruta:
        raise HTTPException(404, "Ruta no encontrada")
    try:
        detalle = await crear_trazado_borrador(
            db,
            ruta_id=ruta_id,
            geojson_linea=body.geojson_linea,
            distancia_m=body.distancia_m,
            duracion_s=body.duracion_s,
            perfil_vehiculo=body.perfil_vehiculo,
            waypoints=body.waypoints,
            ancho_defecto_m=body.ancho_defecto_m,
            fuente=body.fuente,
            notas=body.notas,
            usuario_id=current_user.id,
            zonas=[z.model_dump() for z in body.zonas] if body.zonas else None,
        )
        await db.commit()
        return detalle
    except ErrorGeocerca as exc:
        raise _traducir_error(exc)


@router.get("/rutas/{ruta_id}/trazados")
async def listar_versiones_trazado(
    ruta_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    if not postgis_disponible():
        return []
    return await listar_trazados_ruta(db, ruta_id)


@router.get("/trazados/{trazado_id}")
async def detalle_trazado(
    trazado_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    _exigir_postgis()
    try:
        return await obtener_trazado_detalle(db, trazado_id)
    except ErrorGeocerca as exc:
        raise _traducir_error(exc)


@router.get("/trazados/{trazado_id}/tramos")
async def listar_tramos_de_trazado(
    trazado_id: int,
    bbox: Optional[str] = Query(
        default=None,
        description="Viewport min_lng,min_lat,max_lng,max_lat",
    ),
    limit: int = Query(default=120, ge=1, le=400),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    _exigir_postgis()
    bbox_tuple = None
    if bbox:
        try:
            parts = [float(x.strip()) for x in bbox.split(",")]
            if len(parts) != 4:
                raise ValueError()
            bbox_tuple = (parts[0], parts[1], parts[2], parts[3])
        except ValueError:
            raise HTTPException(422, "bbox debe tener el formato min_lng,min_lat,max_lng,max_lat")
    return await listar_tramos_bbox(
        db, trazado_id=trazado_id, bbox=bbox_tuple, limit=limit, offset=offset
    )


@router.put("/trazados/{trazado_id}/corredor")
async def editar_corredor_borrador(
    trazado_id: int,
    body: ActualizarCorredorRequest,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    _exigir_postgis()
    try:
        detalle = await actualizar_corredor(
            db,
            trazado_id=trazado_id,
            ancho_defecto_m=body.ancho_defecto_m,
            tramos=[t.model_dump(exclude_unset=True) for t in body.tramos] if body.tramos else None,
            zonas=[z.model_dump() for z in body.zonas] if body.zonas is not None else None,
            notas=body.notas,
        )
        await db.commit()
        return detalle
    except ErrorGeocerca as exc:
        raise _traducir_error(exc)


@router.post("/trazados/{trazado_id}/aprobar")
async def aprobar_version_trazado(
    trazado_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: Usuario = Depends(exigir("tms_aprobar_geocerca")),
):
    _exigir_postgis()
    try:
        detalle = await aprobar_trazado(db, trazado_id=trazado_id, usuario_id=current_user.id)
        await db.commit()
        return detalle
    except ErrorGeocerca as exc:
        raise _traducir_error(exc)


@router.post("/trazados/{trazado_id}/duplicar", status_code=201)
async def duplicar_version_trazado(
    trazado_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _exigir_postgis()
    try:
        detalle = await duplicar_trazado(db, trazado_id=trazado_id, usuario_id=current_user.id)
        await db.commit()
        return detalle
    except ErrorGeocerca as exc:
        raise _traducir_error(exc)


@router.get("/trazados/{trazado_id}/exportar")
async def exportar_trazado(
    trazado_id: int,
    formato: str = Query(default="geojson", pattern="^(geojson|kml)$"),
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    _exigir_postgis()
    try:
        if formato == "kml":
            kml = await exportar_trazado_kml(db, trazado_id)
            return Response(
                content=kml,
                media_type="application/vnd.google-earth.kml+xml",
                headers={
                    "Content-Disposition": f'attachment; filename="trazado_{trazado_id}.kml"'
                },
            )
        gj = await exportar_trazado_geojson(db, trazado_id)
        return JSONResponse(
            content=gj,
            headers={
                "Content-Disposition": f'attachment; filename="trazado_{trazado_id}.geojson"'
            },
        )
    except ErrorGeocerca as exc:
        raise _traducir_error(exc)
