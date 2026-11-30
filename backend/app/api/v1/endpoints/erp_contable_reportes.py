"""
Rutas de los reportes financieros nuevos: estado de flujo de efectivo por el
método indirecto y su estructura de conceptos.

Van bajo el mismo prefijo `/erp/contabilidad` que el resto del núcleo.
"""
from datetime import date
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import erp_exportar, erp_permisos, erp_reportes
from app.core.database import get_db
from app.infrastructure.models.erp_reportes import SECCIONES_FLUJO, ERPFlujoConcepto
from app.infrastructure.models.usuario import Usuario

router = APIRouter(prefix="/erp/contabilidad", tags=["ERP · Reportes financieros"])

Seccion = Literal["AJUSTE", "CAPITAL_TRABAJO", "INVERSION", "FINANCIACION"]
assert set(Seccion.__args__) == set(SECCIONES_FLUJO)


async def _empresa(db: AsyncSession, empresa_id: Optional[int]) -> int:
    from app.core.erp_ventas import empresa_de
    return (await empresa_de(db, empresa_id)).id


# ─── Conceptos del flujo ──────────────────────────────────────────────────────

class ConceptoResp(BaseModel):
    id: int
    seccion: str
    nombre: str
    orden: int
    prefijos: List[str]
    activo: bool

    model_config = {"from_attributes": True}


def _limpiar(prefijos: List[str]) -> List[str]:
    vistos, salida = set(), []
    for p in prefijos:
        p = p.strip()
        if not p.isdigit():
            raise ValueError(f"El prefijo «{p}» debe ser un código de cuenta (solo dígitos).")
        if p.startswith(erp_reportes.EXCLUIDAS_FLUJO):
            raise ValueError(f"El prefijo {p} no va en el flujo: el disponible (11) es su resultado y la 36 "
                             "ya está en la utilidad neta.")
        if p not in vistos:
            vistos.add(p)
            salida.append(p)
    return salida


class ConceptoEntrada(BaseModel):
    empresa_id: Optional[int] = None
    seccion: Seccion
    nombre: str = Field(min_length=1, max_length=150)
    orden: int = 0
    prefijos: List[str] = Field(min_length=1)
    activo: bool = True

    @field_validator("prefijos")
    @classmethod
    def _prefijos(cls, v):
        return _limpiar(v)


class ConceptoCambio(BaseModel):
    seccion: Optional[Seccion] = None
    nombre: Optional[str] = Field(None, min_length=1, max_length=150)
    orden: Optional[int] = None
    prefijos: Optional[List[str]] = Field(None, min_length=1)
    activo: Optional[bool] = None

    @field_validator("prefijos")
    @classmethod
    def _prefijos(cls, v):
        return None if v is None else _limpiar(v)


async def _sin_repetidos(db, empresa_id, prefijos, excepto=None):
    repetido = await erp_reportes.prefijo_repetido(db, empresa_id, prefijos, excepto)
    if repetido:
        p, c = repetido
        raise HTTPException(409, f"El prefijo {p} ya está en el concepto «{c.nombre}».")


@router.get("/flujo-conceptos", response_model=List[ConceptoResp])
async def listar_conceptos(empresa_id: Optional[int] = None, db: AsyncSession = Depends(get_db),
                           usuario: Usuario = Depends(erp_permisos.ver_reportes)):
    eid = await _empresa(db, empresa_id)
    if await erp_reportes.sembrar_flujo(db, eid):
        await db.commit()
    return await erp_reportes.conceptos_flujo(db, eid)


@router.post("/flujo-conceptos", response_model=ConceptoResp, status_code=201)
async def crear_concepto(datos: ConceptoEntrada, db: AsyncSession = Depends(get_db),
                         usuario: Usuario = Depends(erp_permisos.parametrizar)):
    eid = await _empresa(db, datos.empresa_id)
    await erp_reportes.sembrar_flujo(db, eid)
    await _sin_repetidos(db, eid, datos.prefijos)
    c = ERPFlujoConcepto(empresa_id=eid, **datos.model_dump(exclude={"empresa_id"}))
    db.add(c)
    await db.commit()
    return c


async def _concepto(db, concepto_id) -> ERPFlujoConcepto:
    c = await db.get(ERPFlujoConcepto, concepto_id)
    if c is None:
        raise HTTPException(404, "Concepto no encontrado.")
    return c


@router.put("/flujo-conceptos/{concepto_id}", response_model=ConceptoResp)
async def editar_concepto(concepto_id: int, datos: ConceptoCambio, db: AsyncSession = Depends(get_db),
                          usuario: Usuario = Depends(erp_permisos.parametrizar)):
    c = await _concepto(db, concepto_id)
    cambios = datos.model_dump(exclude_unset=True)
    if "prefijos" in cambios:
        await _sin_repetidos(db, c.empresa_id, cambios["prefijos"], c.id)
    for k, v in cambios.items():
        setattr(c, k, v)
    await db.commit()
    return c


@router.delete("/flujo-conceptos/{concepto_id}", status_code=204)
async def borrar_concepto(concepto_id: int, db: AsyncSession = Depends(get_db),
                          usuario: Usuario = Depends(erp_permisos.parametrizar)):
    await db.delete(await _concepto(db, concepto_id))
    await db.commit()


# ─── Estado de flujo de efectivo ──────────────────────────────────────────────

@router.get("/flujo-efectivo")
async def flujo_efectivo(empresa_id: int, desde: date, hasta: date,
                         comparar: Literal["periodo_anterior", "anio_anterior", "ninguno"] = "ninguno",
                         formato: Literal["json", "xlsx", "pdf"] = "json",
                         db: AsyncSession = Depends(get_db),
                         usuario: Usuario = Depends(erp_permisos.ver_reportes)):
    """Método indirecto: utilidad neta + variación de cada concepto con signo
    de efectivo. `diferencia` es lo que el flujo no explica de la variación del
    disponible; `sin_mapear` lista las cuentas de balance con movimiento que no
    caen en ningún concepto."""
    if desde > hasta:
        raise HTTPException(422, "La fecha inicial es posterior a la final.")
    datos = await erp_reportes.flujo_efectivo(db, empresa_id, desde, hasta, comparar)
    await db.commit()               # la estructura estándar, si faltaba
    if formato != "json":
        return erp_exportar.respuesta(datos["tabla"], formato, f"flujo_efectivo_{desde}_{hasta}")
    return {**datos, "tabla": datos["tabla"].dict()}


# ─── Reportes por tercero ─────────────────────────────────────────────────────

@router.get("/auxiliar-tercero")
async def auxiliar_tercero(empresa_id: int, desde: date, hasta: date,
                           tercero_id: Optional[int] = None,
                           cuenta_desde: Optional[str] = None, cuenta_hasta: Optional[str] = None,
                           limite: int = 500, desplazamiento: int = 0,
                           formato: Literal["json", "xlsx", "pdf"] = "json",
                           db: AsyncSession = Depends(get_db),
                           usuario: Usuario = Depends(erp_permisos.ver_reportes)):
    """El auxiliar de un tercero: saldo inicial por cuenta, movimientos con su
    saldo corriente y saldo final. El tercero es obligatorio."""
    if not tercero_id:
        raise HTTPException(422, "Elija el tercero: el auxiliar se genera por tercero.")
    if desde > hasta:
        raise HTTPException(422, "La fecha inicial es posterior a la final.")
    exportar = formato != "json"
    try:
        datos = await erp_reportes.auxiliar_tercero(
            db, empresa_id, tercero_id, desde, hasta, cuenta_desde, cuenta_hasta,
            None if exportar else min(max(limite, 1), 5000), 0 if exportar else max(desplazamiento, 0))
    except LookupError as e:
        raise HTTPException(404, str(e))
    tabla = await erp_reportes.tabla_auxiliar(db, empresa_id, datos, desde, hasta)
    if exportar:
        return erp_exportar.respuesta(tabla, formato, f"auxiliar_{datos['tercero']['identificacion']}")
    return {**erp_reportes.a_json(datos), "tabla": tabla.dict()}


@router.get("/balance-tercero")
async def balance_tercero(empresa_id: int, hasta: date, desde: Optional[date] = None,
                          centro_costo_id: Optional[int] = None, cierre_anual: bool = False,
                          cuenta_desde: Optional[str] = None, cuenta_hasta: Optional[str] = None,
                          formato: Literal["json", "xlsx", "pdf"] = "json",
                          db: AsyncSession = Depends(get_db),
                          usuario: Usuario = Depends(erp_permisos.ver_reportes)):
    """Balance de prueba con una fila por tercero dentro de cada cuenta; lo que
    no tiene tercero va en «Sin tercero»."""
    inicio = desde or date(hasta.year, 1, 1)
    datos = await erp_reportes.balance_por_tercero(db, empresa_id, inicio, hasta, centro_costo_id,
                                                   cierre_anual, cuenta_desde, cuenta_hasta)
    filtros = [f"Período: {inicio.isoformat()} a {hasta.isoformat()}"]
    if cuenta_desde or cuenta_hasta:
        filtros.append(f"Cuentas: {cuenta_desde or '…'} a {cuenta_hasta or '…'}")
    tabla = await erp_reportes.tabla_balance_tercero(db, empresa_id, datos, filtros)
    if formato != "json":
        return erp_exportar.respuesta(tabla, formato, f"balance_tercero_{inicio}_{hasta}")
    return {**erp_reportes.a_json(datos), "tabla": tabla.dict()}


@router.get("/movimientos-tercero")
async def movimientos_tercero(empresa_id: int, desde: date, hasta: date, cuenta_id: Optional[int] = None,
                              formato: Literal["json", "xlsx", "pdf"] = "json",
                              db: AsyncSession = Depends(get_db),
                              usuario: Usuario = Depends(erp_permisos.ver_reportes)):
    """Los movimientos de una cuenta agrupados por tercero. La cuenta es obligatoria."""
    if not cuenta_id:
        raise HTTPException(422, "Elija la cuenta: los movimientos se agrupan por tercero dentro de una cuenta.")
    try:
        datos = await erp_reportes.movimientos_por_tercero(db, empresa_id, cuenta_id, desde, hasta)
    except LookupError as e:
        raise HTTPException(404, str(e))
    tabla = await erp_reportes.tabla_movimientos_tercero(db, empresa_id, datos)
    if formato != "json":
        return erp_exportar.respuesta(tabla, formato, f"movimientos_{datos['cuenta']['codigo']}")
    return {**erp_reportes.a_json(datos), "tabla": tabla.dict()}
