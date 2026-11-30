"""
Rutas de los reportes fiscales: impuestos y retenciones del período y
borradores de los formularios 300 (IVA) y 350 (retención en la fuente), con su
configuración de renglones por año y sus instantáneas.

Los borradores no se presentan ante la DIAN.
"""
from datetime import date
from decimal import Decimal
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import erp_exportar, erp_fiscal, erp_permisos, erp_reportes
from app.core.database import get_db
from app.infrastructure.models.erp import ERPEmpresa
from app.infrastructure.models.erp_reportes import ERPFormularioBorrador, ERPFormularioRenglon
from app.infrastructure.models.usuario import Usuario

router = APIRouter(prefix="/erp/fiscal", tags=["ERP · Reportes fiscales"])

Formulario = Literal["300", "350"]
Formato = Literal["json", "xlsx", "pdf"]


async def _empresa(db: AsyncSession, empresa_id: Optional[int]) -> int:
    from app.core.erp_ventas import empresa_de
    return (await empresa_de(db, empresa_id)).id


def _422(e: Exception):
    raise HTTPException(422, str(e))


# ─── Configuración fiscal de la empresa ───────────────────────────────────────

class ConfigFiscal(BaseModel):
    empresa_id: Optional[int] = None
    periodicidad_iva: Literal["BIMESTRAL", "CUATRIMESTRAL", "ANUAL"]


@router.get("/configuracion")
async def ver_configuracion(empresa_id: Optional[int] = None, db: AsyncSession = Depends(get_db),
                            usuario: Usuario = Depends(erp_permisos.ver_impuestos)):
    emp = await db.get(ERPEmpresa, await _empresa(db, empresa_id))
    return {"empresa_id": emp.id, "periodicidad_iva": emp.periodicidad_iva or "BIMESTRAL"}


@router.put("/configuracion")
async def cambiar_configuracion(datos: ConfigFiscal, db: AsyncSession = Depends(get_db),
                                usuario: Usuario = Depends(erp_permisos.parametrizar)):
    emp = await db.get(ERPEmpresa, await _empresa(db, datos.empresa_id))
    emp.periodicidad_iva = datos.periodicidad_iva
    await db.commit()
    return {"empresa_id": emp.id, "periodicidad_iva": emp.periodicidad_iva}


# ─── Impuestos y retenciones ──────────────────────────────────────────────────

@router.get("/impuestos-retenciones")
async def impuestos_retenciones(empresa_id: int, desde: date, hasta: date,
                                formato: Formato = "json",
                                parte: Literal["impuestos", "conciliacion"] = "impuestos",
                                db: AsyncSession = Depends(get_db),
                                usuario: Usuario = Depends(erp_permisos.ver_impuestos)):
    """Pestañas de ventas y compras con base, impuesto, devoluciones y saldo
    por impuesto o retención, y la diferencia de cada cuenta tributaria contra
    su movimiento contable (asientos manuales sin base, por ejemplo)."""
    if desde > hasta:
        raise HTTPException(422, "La fecha inicial es posterior a la final.")
    datos = await erp_fiscal.impuestos_retenciones(db, empresa_id, desde, hasta)
    if formato != "json":
        tabla = datos["tabla"] if parte == "impuestos" else datos["tabla_conciliacion"]
        return erp_exportar.respuesta(tabla, formato, f"impuestos_{parte}_{desde}_{hasta}")
    return erp_reportes.a_json({**datos, "tabla": datos["tabla"].dict(),
                                "tabla_conciliacion": datos["tabla_conciliacion"].dict()})


# ─── Renglones de los formularios ─────────────────────────────────────────────

class Origen(BaseModel):
    tipo: Literal["impuesto", "retencion", "iva_tarifa", "cuenta"]
    id: Optional[int] = None
    prefijo: Optional[str] = None
    tarifa: Optional[Decimal] = None
    lado: Optional[Literal["ventas", "compras"]] = None
    persona: Optional[Literal["JURIDICA", "NATURAL"]] = None
    devoluciones: Optional[Literal["excluir", "solo"]] = None
    signo: Literal[1, -1] = 1

    @model_validator(mode="after")
    def _completo(self):
        if self.tipo in ("impuesto", "retencion") and not self.id:
            raise ValueError(f"Un origen de tipo {self.tipo} necesita el id.")
        if self.tipo == "cuenta" and not (self.prefijo or "").strip().isdigit():
            raise ValueError("Un origen de tipo cuenta necesita un prefijo de cuenta (solo dígitos).")
        if self.tipo == "iva_tarifa" and self.tarifa is None:
            raise ValueError("Un origen de tipo iva_tarifa necesita la tarifa.")
        return self

    def guardar(self) -> dict:
        d = self.model_dump(exclude_none=True)
        if "tarifa" in d:
            d["tarifa"] = float(d["tarifa"])
        return d


class RenglonResp(BaseModel):
    id: int
    formulario: str
    anio: int
    renglon: int
    seccion: Optional[str]
    descripcion: str
    tipo: str
    origen: list
    formula: Optional[str]

    model_config = {"from_attributes": True}


class RenglonEntrada(BaseModel):
    empresa_id: Optional[int] = None
    anio: int = Field(ge=2000, le=2100)
    renglon: int = Field(ge=1, le=999)
    seccion: Optional[str] = Field(None, max_length=120)
    descripcion: str = Field(min_length=1, max_length=300)
    tipo: Literal["BASE", "VALOR", "FORMULA"]
    origen: List[Origen] = []
    formula: Optional[str] = None

    @model_validator(mode="after")
    def _coherente(self):
        _validar_tipo(self.tipo, self.origen, self.formula)
        return self


class RenglonCambio(BaseModel):
    seccion: Optional[str] = Field(None, max_length=120)
    descripcion: Optional[str] = Field(None, min_length=1, max_length=300)
    tipo: Optional[Literal["BASE", "VALOR", "FORMULA"]] = None
    origen: Optional[List[Origen]] = None
    formula: Optional[str] = None


def _validar_tipo(tipo, origen, formula):
    if tipo == "FORMULA":
        if origen:
            raise ValueError("Un renglón de fórmula no lleva origen.")
        try:
            erp_fiscal.validar_formula(formula or "")
        except erp_fiscal.ErrorFiscal as e:
            raise ValueError(str(e))
    elif formula:
        raise ValueError("Solo los renglones de tipo FORMULA llevan fórmula.")


@router.get("/formularios/{formulario}/renglones", response_model=List[RenglonResp])
async def listar_renglones(formulario: Formulario, anio: int, empresa_id: Optional[int] = None,
                           db: AsyncSession = Depends(get_db),
                           usuario: Usuario = Depends(erp_permisos.ver_impuestos)):
    eid = await _empresa(db, empresa_id)
    if await erp_fiscal.sembrar_formulario(db, eid, formulario, anio):
        await db.commit()
    return await erp_fiscal.renglones(db, eid, formulario, anio)


@router.post("/formularios/{formulario}/renglones", response_model=RenglonResp, status_code=201)
async def crear_renglon(formulario: Formulario, datos: RenglonEntrada, db: AsyncSession = Depends(get_db),
                        usuario: Usuario = Depends(erp_permisos.parametrizar)):
    eid = await _empresa(db, datos.empresa_id)
    existe = (await db.execute(select(ERPFormularioRenglon.id).where(
        ERPFormularioRenglon.empresa_id == eid, ERPFormularioRenglon.formulario == formulario,
        ERPFormularioRenglon.anio == datos.anio, ERPFormularioRenglon.renglon == datos.renglon))).first()
    if existe:
        raise HTTPException(409, f"El renglón {datos.renglon} del {formulario} de {datos.anio} ya existe.")
    r = ERPFormularioRenglon(empresa_id=eid, formulario=formulario, anio=datos.anio, renglon=datos.renglon,
                             seccion=datos.seccion, descripcion=datos.descripcion, tipo=datos.tipo,
                             origen=[o.guardar() for o in datos.origen], formula=datos.formula)
    db.add(r)
    await db.commit()
    return r


async def _renglon(db, renglon_id) -> ERPFormularioRenglon:
    r = await db.get(ERPFormularioRenglon, renglon_id)
    if r is None:
        raise HTTPException(404, "Renglón no encontrado.")
    return r


@router.put("/renglones/{renglon_id}", response_model=RenglonResp)
async def editar_renglon(renglon_id: int, datos: RenglonCambio, db: AsyncSession = Depends(get_db),
                         usuario: Usuario = Depends(erp_permisos.parametrizar)):
    r = await _renglon(db, renglon_id)
    cambios = datos.model_dump(exclude_unset=True)
    tipo = cambios.get("tipo", r.tipo)
    origen = datos.origen if "origen" in cambios else r.origen
    formula = cambios.get("formula", r.formula)
    if tipo == "FORMULA" and "origen" not in cambios:
        origen = []
    if tipo != "FORMULA" and "formula" not in cambios:
        formula = None
    try:
        _validar_tipo(tipo, origen, formula)
    except ValueError as e:
        _422(e)
    if "origen" in cambios:
        r.origen = [o.guardar() for o in datos.origen]
    elif tipo == "FORMULA":
        r.origen = []
    for k in ("seccion", "descripcion", "tipo"):
        if k in cambios:
            setattr(r, k, cambios[k])
    r.formula = formula
    await db.commit()
    return r


@router.delete("/renglones/{renglon_id}", status_code=204)
async def borrar_renglon(renglon_id: int, db: AsyncSession = Depends(get_db),
                         usuario: Usuario = Depends(erp_permisos.parametrizar)):
    await db.delete(await _renglon(db, renglon_id))
    await db.commit()


class Copia(BaseModel):
    empresa_id: Optional[int] = None
    desde_anio: int
    hacia_anio: int


@router.post("/formularios/{formulario}/copiar")
async def copiar_renglones(formulario: Formulario, datos: Copia, db: AsyncSession = Depends(get_db),
                           usuario: Usuario = Depends(erp_permisos.parametrizar)):
    """Copia la configuración de un año a otro. Revise el resultado contra el
    formulario que prescriba la DIAN para el año de destino."""
    eid = await _empresa(db, datos.empresa_id)
    try:
        n = await erp_fiscal.copiar_anio(db, eid, formulario, datos.desde_anio, datos.hacia_anio)
    except erp_fiscal.ErrorFiscal as e:
        await db.rollback()
        raise HTTPException(409 if "ya tiene" in str(e) else 422, str(e))
    await db.commit()
    return {"copiados": n}


# ─── Borradores ───────────────────────────────────────────────────────────────

def _periodo(formulario, periodicidad, anio, periodo, fecha) -> tuple:
    if fecha is not None:
        return fecha.year, erp_fiscal.periodo_de(formulario, periodicidad, fecha)
    if anio is None or periodo is None:
        raise HTTPException(422, "Indique el año y el período, o una fecha dentro del período.")
    return anio, periodo


@router.get("/formularios/{formulario}")
async def borrador(formulario: Formulario, empresa_id: int, anio: Optional[int] = None,
                   periodo: Optional[int] = None, fecha: Optional[date] = None,
                   formato: Formato = "json", db: AsyncSession = Depends(get_db),
                   usuario: Usuario = Depends(erp_permisos.ver_impuestos)):
    """El borrador del formulario para un período: renglones redondeados a
    miles, el valor sin redondear de cada uno y, si hay una instantánea
    guardada del mismo período, la diferencia contra ella. Con `fecha` se toma
    el período (según la periodicidad de la empresa) que la contiene."""
    emp = await db.get(ERPEmpresa, empresa_id)
    if emp is None:
        raise HTTPException(404, "Empresa no encontrada.")
    anio, periodo = _periodo(formulario, emp.periodicidad_iva or "BIMESTRAL", anio, periodo, fecha)
    try:
        datos = await erp_fiscal.calcular_formulario(db, empresa_id, formulario, anio, periodo)
    except erp_fiscal.ErrorFiscal as e:
        await db.rollback()
        _422(e)
    await db.commit()               # la estructura sembrada, si faltaba
    if formato != "json":
        return erp_exportar.respuesta(datos["tabla"], formato, f"formulario_{formulario}_{anio}_{periodo:02d}")
    return erp_reportes.a_json({**datos, "tabla": datos["tabla"].dict()})


class BorradorEntrada(BaseModel):
    empresa_id: int
    anio: int
    periodo: int
    nota: Optional[str] = Field(None, max_length=300)


class BorradorResp(BaseModel):
    id: int
    formulario: str
    anio: int
    periodo: int
    desde: date
    hasta: date
    valores: dict
    usuario: Optional[str]
    nota: Optional[str]

    model_config = {"from_attributes": True}


@router.post("/formularios/{formulario}/borradores", response_model=BorradorResp, status_code=201)
async def guardar_borrador(formulario: Formulario, datos: BorradorEntrada, db: AsyncSession = Depends(get_db),
                           usuario: Usuario = Depends(erp_permisos.ver_impuestos)):
    """Guarda una instantánea del borrador calculado ahora. No presenta nada."""
    try:
        b = await erp_fiscal.guardar_borrador(db, datos.empresa_id, formulario, datos.anio, datos.periodo,
                                              getattr(usuario, "username", None) or str(usuario.id), datos.nota)
    except erp_fiscal.ErrorFiscal as e:
        await db.rollback()
        _422(e)
    await db.commit()
    return b


@router.get("/formularios/{formulario}/borradores", response_model=List[BorradorResp])
async def listar_borradores(formulario: Formulario, empresa_id: int, anio: Optional[int] = None,
                            db: AsyncSession = Depends(get_db),
                            usuario: Usuario = Depends(erp_permisos.ver_impuestos)):
    q = select(ERPFormularioBorrador).where(ERPFormularioBorrador.empresa_id == empresa_id,
                                            ERPFormularioBorrador.formulario == formulario)
    if anio:
        q = q.where(ERPFormularioBorrador.anio == anio)
    return list((await db.execute(q.order_by(ERPFormularioBorrador.id.desc()).limit(200))).scalars())
