"""
ERP · Contabilidad: tipos de comprobante, numeraciones contables, comprobante
manual con tipo y numeración, y cierre contable del año.

Solo traduce HTTP a `core/erp_tipos_comprobante.py` y `core/erp_cierre.py`.
Cuelga de /erp/contabilidad, así que lo cobra y lo protege el módulo `erp`.

Permisos: tipos y numeraciones con `fin_parametrizar`; comprobante manual con
`fin_comprobantes`; cierre, reapertura, traslado y reclasificación con
`fin_periodos` (bloquear el año además exige administrador).
"""
from datetime import date
from decimal import Decimal
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import erp_cierre, erp_motor, erp_permisos, erp_tipos_comprobante
from app.core.database import get_db
from app.infrastructure.models.erp import ERPComprobante
from app.infrastructure.models.erp_nucleo import ERPNumeracionContable, ERPTipoComprobanteCat
from app.infrastructure.models.usuario import Usuario

router = APIRouter(prefix="/erp/contabilidad", tags=["ERP · Contabilidad"])

TIPOS_BASE = ("DIARIO", "INGRESO", "EGRESO", "AJUSTE", "APERTURA", "CIERRE", "TRASLADO")


def _quien(u: Usuario) -> str:
    return getattr(u, "nombre", None) or getattr(u, "username", None) or "sistema"


async def _guardar(db: AsyncSession, operacion):
    try:
        resultado = await operacion
        await db.commit()
    except HTTPException:
        await db.rollback()
        raise
    finally:
        # El rollback expira lo cargado: la memoria de tipos ya no sirve.
        erp_tipos_comprobante.olvidar(db)
    return resultado


async def _empresa(db: AsyncSession, empresa_id: Optional[int]) -> int:
    from app.core.erp_ventas import empresa_de
    return (await empresa_de(db, empresa_id)).id


async def _ultimo(db: AsyncSession, empresa_id: int, prefijo: str, anio: int) -> int:
    return int((await db.execute(text(
        "SELECT ultimo FROM erp_consecutivos WHERE empresa_id = :e AND prefijo = :p AND anio = :a"),
        {"e": empresa_id, "p": prefijo, "a": anio})).scalar() or 0)


async def _emitio(db: AsyncSession, empresa_id: int, prefijo: str) -> bool:
    return bool((await db.execute(text(
        "SELECT 1 FROM erp_consecutivos WHERE empresa_id = :e AND prefijo = :p AND ultimo > 0 LIMIT 1"),
        {"e": empresa_id, "p": prefijo})).first())


async def _prefijo_libre(db: AsyncSession, empresa_id: int, prefijo: str, excepto: Optional[int] = None) -> None:
    q = select(ERPNumeracionContable.id).where(ERPNumeracionContable.empresa_id == empresa_id,
                                               ERPNumeracionContable.prefijo == prefijo)
    if excepto:
        q = q.where(ERPNumeracionContable.id != excepto)
    if (await db.execute(q)).first():
        raise HTTPException(409, f"El prefijo {prefijo} ya lo usa otra numeración.")
    # Talonarios que no son de comprobantes (RCJ, CEG, FC…): compartir el
    # prefijo mezclaría sus números.
    if await _emitio(db, empresa_id, prefijo):
        raise HTTPException(409, f"El prefijo {prefijo} ya lo usa otro talonario de la empresa.")


# ─── Tipos de comprobante ─────────────────────────────────────────────────────

class TipoResp(BaseModel):
    id: int
    codigo: str
    nombre: str
    tipo_base: str
    es_sistema: bool
    activo: bool
    descripcion: Optional[str] = None
    prefijo: Optional[str] = None           # de la numeración preferida
    numeracion_id: Optional[int] = None
    comprobantes: int = 0
    solo_asistente: bool = False


async def _tipos(db: AsyncSession, empresa_id: int, ids=None) -> List[TipoResp]:
    q = select(ERPTipoComprobanteCat).where(ERPTipoComprobanteCat.empresa_id == empresa_id)
    if ids:
        q = q.where(ERPTipoComprobanteCat.id.in_(ids))
    tipos = (await db.execute(q.order_by(ERPTipoComprobanteCat.codigo))).scalars().all()
    pref = {n.tipo_comprobante_id: n for n in (await db.execute(select(ERPNumeracionContable).where(
        ERPNumeracionContable.empresa_id == empresa_id, ERPNumeracionContable.preferida.is_(True)))).scalars()}
    usos = dict((await db.execute(select(ERPComprobante.tipo_comprobante_id, func.count()).where(
        ERPComprobante.empresa_id == empresa_id).group_by(ERPComprobante.tipo_comprobante_id))).all())
    return [TipoResp(id=t.id, codigo=t.codigo, nombre=t.nombre, tipo_base=t.tipo_base, es_sistema=t.es_sistema,
                     activo=t.activo, descripcion=t.descripcion,
                     prefijo=pref[t.id].prefijo if t.id in pref else None,
                     numeracion_id=pref[t.id].id if t.id in pref else None, comprobantes=usos.get(t.id, 0),
                     solo_asistente=t.codigo in erp_tipos_comprobante.SOLO_ASISTENTE) for t in tipos]


@router.get("/tipos-comprobante", response_model=List[TipoResp])
async def listar_tipos(empresa_id: Optional[int] = None, solo_manual: bool = False, db: AsyncSession = Depends(get_db),
                       usuario: Usuario = Depends(erp_permisos.ver_contabilidad)):
    """Los tipos de la empresa. `solo_manual`: los activos que admite el
    comprobante manual (sin CA ni SI)."""
    eid = await _empresa(db, empresa_id)
    if not (await db.execute(select(ERPTipoComprobanteCat.id).where(
            ERPTipoComprobanteCat.empresa_id == eid).limit(1))).first():
        await erp_tipos_comprobante.sembrar(db, eid)
        await db.commit()
    tipos = await _tipos(db, eid)
    if solo_manual:
        tipos = [t for t in tipos if t.activo and not t.solo_asistente and t.prefijo]
    return tipos


class TipoEntrada(BaseModel):
    empresa_id: Optional[int] = None
    codigo: str = Field(min_length=1, max_length=8, pattern=r"^[A-Za-z0-9]+$")
    nombre: str = Field(min_length=1, max_length=150)
    tipo_base: Literal[TIPOS_BASE] = "DIARIO"
    descripcion: Optional[str] = Field(None, max_length=300)


@router.post("/tipos-comprobante", response_model=TipoResp, status_code=201)
async def crear_tipo(datos: TipoEntrada, db: AsyncSession = Depends(get_db),
                     usuario: Usuario = Depends(erp_permisos.parametrizar)):
    """Un tipo nuevo con su numeración preferida (prefijo = código)."""
    eid = await _empresa(db, datos.empresa_id)
    codigo = datos.codigo.upper()

    async def operar():
        if (await db.execute(select(ERPTipoComprobanteCat).where(
                ERPTipoComprobanteCat.empresa_id == eid, ERPTipoComprobanteCat.codigo == codigo))).first():
            raise HTTPException(409, f"El código {codigo} ya existe en el catálogo de tipos de comprobante.")
        await _prefijo_libre(db, eid, codigo)
        t = ERPTipoComprobanteCat(empresa_id=eid, codigo=codigo, nombre=datos.nombre.strip(),
                                  tipo_base=datos.tipo_base, es_sistema=False, activo=True,
                                  descripcion=datos.descripcion)
        db.add(t)
        await db.flush()
        db.add(ERPNumeracionContable(empresa_id=eid, tipo_comprobante_id=t.id, nombre=t.nombre, prefijo=codigo,
                                     preferida=True, activa=True))
        await db.flush()
        return t
    t = await _guardar(db, operar())
    return (await _tipos(db, eid, [t.id]))[0]


class TipoCambio(BaseModel):
    codigo: Optional[str] = Field(None, min_length=1, max_length=8, pattern=r"^[A-Za-z0-9]+$")
    nombre: Optional[str] = Field(None, min_length=1, max_length=150)
    activo: Optional[bool] = None
    descripcion: Optional[str] = Field(None, max_length=300)


async def _tipo(db: AsyncSession, tipo_id: int) -> ERPTipoComprobanteCat:
    t = await db.get(ERPTipoComprobanteCat, tipo_id)
    if t is None:
        raise HTTPException(404, "Ese tipo de comprobante no existe.")
    return t


@router.put("/tipos-comprobante/{tipo_id}", response_model=TipoResp)
async def editar_tipo(tipo_id: int, datos: TipoCambio, db: AsyncSession = Depends(get_db),
                      usuario: Usuario = Depends(erp_permisos.parametrizar)):
    t = await _tipo(db, tipo_id)

    async def operar():
        if datos.codigo and datos.codigo.upper() != t.codigo:
            if t.es_sistema:
                raise HTTPException(409, f"{t.codigo} es un tipo del sistema: se puede cambiar el nombre, no el código.")
            if (await db.execute(select(ERPComprobante.id).where(
                    ERPComprobante.tipo_comprobante_id == t.id).limit(1))).first():
                raise HTTPException(409, f"El tipo {t.codigo} ya tiene comprobantes: su código no cambia.")
            if (await db.execute(select(ERPTipoComprobanteCat.id).where(
                    ERPTipoComprobanteCat.empresa_id == t.empresa_id,
                    ERPTipoComprobanteCat.codigo == datos.codigo.upper()))).first():
                raise HTTPException(409, f"El código {datos.codigo.upper()} ya existe.")
            t.codigo = datos.codigo.upper()
        if datos.nombre:
            t.nombre = datos.nombre.strip()
        if datos.descripcion is not None:
            t.descripcion = datos.descripcion
        if datos.activo is not None:
            if not datos.activo and t.codigo in ("CD", "RC", "CE", "CA", "SI"):
                raise HTTPException(409, f"El tipo {t.codigo} lo usa el sistema y no se puede desactivar.")
            t.activo = datos.activo
        await db.flush()
    await _guardar(db, operar())
    return (await _tipos(db, t.empresa_id, [t.id]))[0]


@router.delete("/tipos-comprobante/{tipo_id}", status_code=204)
async def borrar_tipo(tipo_id: int, db: AsyncSession = Depends(get_db),
                      usuario: Usuario = Depends(erp_permisos.parametrizar)):
    t = await _tipo(db, tipo_id)

    async def operar():
        if t.es_sistema:
            raise HTTPException(409, f"{t.codigo} es un tipo del sistema: no se borra. Puede desactivarlo.")
        usados = (await db.execute(select(func.count()).select_from(ERPComprobante).where(
            ERPComprobante.tipo_comprobante_id == t.id))).scalar() or 0
        if usados:
            raise HTTPException(409, f"El tipo {t.codigo} tiene {usados} comprobante(s): no se borra. Desactívelo.")
        for n in (await db.execute(select(ERPNumeracionContable).where(
                ERPNumeracionContable.tipo_comprobante_id == t.id))).scalars():
            await db.delete(n)
        await db.flush()
        await db.delete(t)
    await _guardar(db, operar())


# ─── Numeraciones contables ───────────────────────────────────────────────────

class NumeracionResp(BaseModel):
    id: int
    tipo_comprobante_id: int
    tipo_codigo: str
    tipo_nombre: str
    nombre: str
    prefijo: str
    preferida: bool
    activa: bool
    siguiente: int
    emitio: bool


async def _numeraciones(db: AsyncSession, empresa_id: int, ids=None) -> List[NumeracionResp]:
    q = select(ERPNumeracionContable, ERPTipoComprobanteCat).join(
        ERPTipoComprobanteCat, ERPTipoComprobanteCat.id == ERPNumeracionContable.tipo_comprobante_id).where(
        ERPNumeracionContable.empresa_id == empresa_id)
    if ids:
        q = q.where(ERPNumeracionContable.id.in_(ids))
    anio = erp_motor.hoy_colombia().year
    salida = []
    for n, t in (await db.execute(q.order_by(ERPTipoComprobanteCat.codigo, ERPNumeracionContable.prefijo))).all():
        salida.append(NumeracionResp(
            id=n.id, tipo_comprobante_id=t.id, tipo_codigo=t.codigo, tipo_nombre=t.nombre, nombre=n.nombre,
            prefijo=n.prefijo, preferida=n.preferida, activa=n.activa,
            siguiente=await _ultimo(db, empresa_id, n.prefijo, anio) + 1, emitio=await _emitio(db, empresa_id, n.prefijo)))
    return salida


@router.get("/numeraciones", response_model=List[NumeracionResp])
async def listar_numeraciones(empresa_id: Optional[int] = None, db: AsyncSession = Depends(get_db),
                              usuario: Usuario = Depends(erp_permisos.ver_contabilidad)):
    """Las numeraciones con su siguiente número del año en curso."""
    return await _numeraciones(db, await _empresa(db, empresa_id))


class NumeracionEntrada(BaseModel):
    empresa_id: Optional[int] = None
    tipo_comprobante_id: int
    nombre: str = Field(min_length=1, max_length=150)
    prefijo: str = Field(min_length=1, max_length=8, pattern=r"^[A-Za-z0-9]+$")
    preferida: bool = False
    siguiente: Optional[int] = Field(None, ge=1)


async def _marcar_preferida(db: AsyncSession, n: ERPNumeracionContable) -> None:
    for otra in (await db.execute(select(ERPNumeracionContable).where(
            ERPNumeracionContable.tipo_comprobante_id == n.tipo_comprobante_id,
            ERPNumeracionContable.id != n.id, ERPNumeracionContable.preferida.is_(True)))).scalars():
        otra.preferida = False
    await db.flush()
    n.preferida = True


async def _fijar_siguiente(db: AsyncSession, empresa_id: int, prefijo: str, siguiente: int) -> None:
    """Solo hacia arriba: bajarlo reutilizaría números ya emitidos."""
    anio = erp_motor.hoy_colombia().year
    ultimo = await _ultimo(db, empresa_id, prefijo, anio)
    if siguiente - 1 < ultimo:
        raise HTTPException(422, f"El siguiente número no puede bajar: ya se emitió hasta el {ultimo} "
                                 f"({prefijo}-{anio}-{ultimo:06d}).")
    await db.execute(text(
        "INSERT INTO erp_consecutivos (empresa_id, prefijo, anio, ultimo) VALUES (:e, :p, :a, :u) "
        "ON CONFLICT (empresa_id, prefijo, anio) DO UPDATE SET ultimo = EXCLUDED.ultimo "
        "WHERE erp_consecutivos.ultimo < EXCLUDED.ultimo"),
        {"e": empresa_id, "p": prefijo, "a": anio, "u": siguiente - 1})


@router.post("/numeraciones", response_model=NumeracionResp, status_code=201)
async def crear_numeracion(datos: NumeracionEntrada, db: AsyncSession = Depends(get_db),
                           usuario: Usuario = Depends(erp_permisos.parametrizar)):
    eid = await _empresa(db, datos.empresa_id)
    t = await _tipo(db, datos.tipo_comprobante_id)
    if t.empresa_id != eid:
        raise HTTPException(404, "Ese tipo de comprobante no es de la empresa.")
    prefijo = datos.prefijo.upper()

    async def operar():
        await _prefijo_libre(db, eid, prefijo)
        n = ERPNumeracionContable(empresa_id=eid, tipo_comprobante_id=t.id, nombre=datos.nombre.strip(),
                                  prefijo=prefijo, preferida=False, activa=True)
        db.add(n)
        await db.flush()
        tiene = (await db.execute(select(ERPNumeracionContable.id).where(
            ERPNumeracionContable.tipo_comprobante_id == t.id, ERPNumeracionContable.preferida.is_(True)))).first()
        if datos.preferida or not tiene:
            await _marcar_preferida(db, n)
        if datos.siguiente:
            await _fijar_siguiente(db, eid, prefijo, datos.siguiente)
        await db.flush()
        return n
    n = await _guardar(db, operar())
    return (await _numeraciones(db, eid, [n.id]))[0]


class NumeracionCambio(BaseModel):
    nombre: Optional[str] = Field(None, min_length=1, max_length=150)
    prefijo: Optional[str] = Field(None, min_length=1, max_length=8, pattern=r"^[A-Za-z0-9]+$")
    preferida: Optional[bool] = None
    activa: Optional[bool] = None
    siguiente: Optional[int] = Field(None, ge=1)


@router.put("/numeraciones/{numeracion_id}", response_model=NumeracionResp)
async def editar_numeracion(numeracion_id: int, datos: NumeracionCambio, db: AsyncSession = Depends(get_db),
                            usuario: Usuario = Depends(erp_permisos.parametrizar)):
    n = await db.get(ERPNumeracionContable, numeracion_id)
    if n is None:
        raise HTTPException(404, "Esa numeración no existe.")

    async def operar():
        if datos.prefijo and datos.prefijo.upper() != n.prefijo:
            if await _emitio(db, n.empresa_id, n.prefijo):
                raise HTTPException(409, f"La numeración {n.prefijo} ya emitió números: su prefijo no cambia.")
            await _prefijo_libre(db, n.empresa_id, datos.prefijo.upper(), excepto=n.id)
            n.prefijo = datos.prefijo.upper()
        if datos.nombre:
            n.nombre = datos.nombre.strip()
        if datos.activa is not None:
            if not datos.activa and n.preferida:
                raise HTTPException(409, "La numeración preferida no se desactiva: marque otra como preferida primero.")
            n.activa = datos.activa
        if datos.preferida is True and not n.preferida:
            if not n.activa:
                raise HTTPException(409, "Una numeración inactiva no puede ser la preferida.")
            await _marcar_preferida(db, n)
        elif datos.preferida is False and n.preferida:
            raise HTTPException(409, "Cada tipo necesita una numeración preferida: marque otra en su lugar.")
        if datos.siguiente:
            await _fijar_siguiente(db, n.empresa_id, n.prefijo, datos.siguiente)
        await db.flush()
    await _guardar(db, operar())
    return (await _numeraciones(db, n.empresa_id, [n.id]))[0]


# ─── Comprobante manual ───────────────────────────────────────────────────────

class LineaManual(BaseModel):
    cuenta_id: int
    tercero_id: Optional[int] = None
    centro_costo_id: Optional[int] = None
    documento: Optional[str] = Field(None, max_length=200)
    descripcion: Optional[str] = Field(None, max_length=300)
    debito: Decimal = Decimal(0)
    credito: Decimal = Decimal(0)


class ComprobanteManualEntrada(BaseModel):
    empresa_id: Optional[int] = None
    tipo_comprobante_id: int
    numeracion_id: Optional[int] = None
    fecha: date
    concepto: str = Field("Comprobante manual", min_length=1, max_length=500)
    observaciones: Optional[str] = None
    codigo: Optional[str] = Field(None, max_length=200)
    lineas: List[LineaManual]


@router.post("/comprobantes/v2", status_code=201)
async def comprobante_manual(datos: ComprobanteManualEntrada, db: AsyncSession = Depends(get_db),
                             usuario: Usuario = Depends(erp_permisos.crear_comprobantes)):
    """Comprobante contable manual: el número lo asigna la numeración del tipo
    (la preferida por omisión). Queda contabilizado."""
    eid = await _empresa(db, datos.empresa_id)
    t = await _tipo(db, datos.tipo_comprobante_id)
    if t.empresa_id != eid:
        raise HTTPException(404, "Ese tipo de comprobante no es de la empresa.")
    comp = await _guardar(db, erp_tipos_comprobante.comprobante_manual(
        db, empresa_id=eid, codigo_tipo=t.codigo, numeracion_id=datos.numeracion_id, fecha=datos.fecha,
        concepto=datos.concepto, observaciones=datos.observaciones, codigo=datos.codigo,
        lineas=[l.model_dump() for l in datos.lineas], usuario=_quien(usuario)))
    return {"id": comp.id, "numero": comp.numero, "fecha": comp.fecha, "tipo": t.codigo,
            "total_debito": str(comp.total_debito), "total_credito": str(comp.total_credito),
            "estado": comp.estado.value}


# ─── Cierre contable ──────────────────────────────────────────────────────────

class AnioEntrada(BaseModel):
    empresa_id: Optional[int] = None
    motivo: Optional[str] = None
    confirmar: bool = False
    fecha: Optional[date] = None


@router.get("/cierre/{anio}")
async def estado_cierre(anio: int, empresa_id: Optional[int] = None, db: AsyncSession = Depends(get_db),
                        usuario: Usuario = Depends(erp_permisos.ver_contabilidad)):
    """La tabla de 13 filas del año."""
    eid = await _empresa(db, empresa_id)
    salida = await erp_cierre.estado_anio(db, eid, anio)
    await db.commit()               # los períodos que faltaban se crean abiertos
    return salida


@router.post("/cierre/{anio}/cerrar")
async def cerrar(anio: int, datos: AnioEntrada, db: AsyncSession = Depends(get_db),
                 usuario: Usuario = Depends(erp_permisos.manejar_periodos)):
    eid = await _empresa(db, datos.empresa_id)
    ca = await _guardar(db, erp_cierre.cerrar_anio(db, eid, anio, _quien(usuario)))
    return {"comprobante_id": ca.id, "numero": ca.numero, **(await erp_cierre.estado_anio(db, eid, anio))}


@router.post("/cierre/{anio}/reabrir")
async def reabrir(anio: int, datos: AnioEntrada, db: AsyncSession = Depends(get_db),
                  usuario: Usuario = Depends(erp_permisos.manejar_periodos)):
    eid = await _empresa(db, datos.empresa_id)
    rev = await _guardar(db, erp_cierre.reabrir_anio(db, eid, anio, datos.motivo, _quien(usuario)))
    return {"reverso_id": rev.id, "reverso": rev.numero, **(await erp_cierre.estado_anio(db, eid, anio))}


@router.post("/cierre/{anio}/bloquear")
async def bloquear(anio: int, datos: AnioEntrada, db: AsyncSession = Depends(get_db),
                   usuario: Usuario = Depends(erp_permisos.manejar_periodos)):
    """Bloqueo definitivo: solo un administrador y con confirmación explícita."""
    if not erp_permisos._es_administrador(usuario):
        raise HTTPException(403, "Bloquear el año definitivamente es solo para un administrador.")
    if not datos.confirmar:
        raise HTTPException(422, "Confirme el bloqueo: después no se puede reabrir el año.")
    eid = await _empresa(db, datos.empresa_id)
    await _guardar(db, erp_cierre.bloquear_anio(db, eid, anio, _quien(usuario)))
    return await erp_cierre.estado_anio(db, eid, anio)


@router.post("/cierre/{anio}/trasladar")
async def trasladar(anio: int, datos: AnioEntrada, db: AsyncSession = Depends(get_db),
                    usuario: Usuario = Depends(erp_permisos.manejar_periodos)):
    eid = await _empresa(db, datos.empresa_id)
    comp = await _guardar(db, erp_cierre.trasladar_resultado(db, eid, anio, _quien(usuario), datos.fecha))
    return {"comprobante_id": comp.id, "numero": comp.numero, **(await erp_cierre.estado_anio(db, eid, anio))}


@router.get("/cierre/{anio}/terceros")
async def verificar_terceros(anio: int, empresa_id: Optional[int] = None, db: AsyncSession = Depends(get_db),
                             usuario: Usuario = Depends(erp_permisos.ver_contabilidad)):
    """Cuentas que exigen tercero: saldo total, por tercero, sin tercero y
    terceros con saldo contrario a la naturaleza."""
    return await erp_cierre.verificar_terceros(db, await _empresa(db, empresa_id), anio)


class ReclasificarEntrada(BaseModel):
    empresa_id: Optional[int] = None
    cuenta_id: int
    tercero_id: int
    fecha: date
    valor: Optional[Decimal] = None


@router.post("/cierre/{anio}/reclasificar-tercero", status_code=201)
async def reclasificar(anio: int, datos: ReclasificarEntrada, db: AsyncSession = Depends(get_db),
                       usuario: Usuario = Depends(erp_permisos.manejar_periodos)):
    eid = await _empresa(db, datos.empresa_id)
    comp = await _guardar(db, erp_cierre.reclasificar_tercero(
        db, eid, datos.cuenta_id, datos.tercero_id, datos.fecha, _quien(usuario), datos.valor))
    return {"comprobante_id": comp.id, "numero": comp.numero}
