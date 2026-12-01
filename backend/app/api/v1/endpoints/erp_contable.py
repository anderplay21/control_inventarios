"""
El núcleo contable expuesto: terceros, períodos, reglas, libros y estados.

Va aparte de `erp.py` —que ya pasa de 1.500 líneas y cubre los documentos— pero
cuelga del MISMO prefijo `/erp`, así que desde fuera es el mismo módulo.

Lo que hay acá es lo que convierte los documentos en contabilidad:

  · el maestro de terceros, sin el cual no hay exógena ni cartera por NIT;
  · los períodos, que son lo que permite cerrar un mes y que se quede cerrado;
  · las reglas contables y tributarias, que sacan las cuentas y las tarifas de
    dentro del código;
  · los libros y los estados financieros, calculados SIEMPRE desde los
    movimientos y nunca desde un saldo guardado aparte.

Ese último punto es el que hace que las cifras se puedan defender: un saldo
almacenado se desincroniza del movimiento que lo produjo y nadie sabe cuál de los
dos miente.
"""
import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import (erp_catalogo, erp_exportar, erp_impuestos, erp_motor, erp_reportes, erp_semilla,
                      erp_terceros_lineas)
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core import erp_permisos
from app.infrastructure.models.erp import (
    EstadoComprobante, TipoCuenta,
    ERPAuditoria, ERPComprobante, ERPComprobanteLinea, ERPEmpresa, ERPPlanCuenta,
)
from app.infrastructure.models.erp_nucleo import (
    ERPEventoContable, ERPParametroFiscal, ERPPeriodo,
    ERPCuentaItem, ERPReglaContable, ERPReglaImpuesto, ERPTercero,
)
from app.infrastructure.models.usuario import Usuario

router = APIRouter(prefix="/erp", tags=["ERP"])


def _quien(u: Usuario) -> str:
    return getattr(u, "nombre", None) or getattr(u, "username", "?")


def _ip(request: Request) -> Optional[str]:
    """La IP de quien pide, si el proxy la pasa.

    No se inventa: `request.client.host` detrás de nginx es la del propio proxy,
    y guardar esa como si fuera la del usuario es peor que no guardar nada.
    """
    reenviada = request.headers.get("x-forwarded-for")
    return reenviada.split(",")[0].strip() if reenviada else None


# ═══ TERCEROS ═════════════════════════════════════════════════════════════════

class TerceroEntrada(BaseModel):
    empresa_id: int
    tipo_identificacion: str = "NIT"
    numero_identificacion: str = Field(min_length=1, max_length=30)
    razon_social: str = Field(min_length=1, max_length=300)
    nombre_comercial: Optional[str] = None
    es_persona_natural: bool = False
    primer_nombre: Optional[str] = None
    primer_apellido: Optional[str] = None
    segundo_apellido: Optional[str] = None
    otros_nombres: Optional[str] = None

    es_cliente: bool = False
    es_proveedor: bool = False
    es_empleado: bool = False
    es_socio: bool = False
    es_vendedor: bool = False

    direccion: Optional[str] = None
    ciudad: Optional[str] = None
    codigo_municipio: Optional[str] = None
    departamento: Optional[str] = None
    pais: str = "Colombia"
    telefono: Optional[str] = None
    email: Optional[str] = None

    responsabilidades: List[str] = []
    regimen: Optional[str] = None
    codigo_ciiu: Optional[str] = None
    autorretenedor: bool = False
    gran_contribuyente: bool = False
    agente_retencion: bool = False
    exento_retencion: bool = False

    dias_credito: int = 0
    cupo_credito: float = 0
    banco_nombre: Optional[str] = None
    banco_tipo_cuenta: Optional[str] = None
    banco_numero_cuenta: Optional[str] = None
    notas: Optional[str] = None
    # Cuentas propias del tercero: mandan sobre la parametrización general desde
    # la fecha de vigencia de la jerarquía de la empresa. Vacías = la general.
    cuenta_cxc_id: Optional[int] = None
    cuenta_cxp_id: Optional[int] = None


async def _validar_cuentas_propias(db: AsyncSession, empresa_id: int,
                                   cxc: Optional[int], cxp: Optional[int]) -> None:
    """La CxC debe ser de activo y la CxP de pasivo, de la empresa y de movimiento:
    una cuenta de ingreso como cartera desviaría la cartera sin que nada falle."""
    for cuenta_id, tipo, nombre in ((cxc, TipoCuenta.ACTIVO, "CxC"), (cxp, TipoCuenta.PASIVO, "CxP")):
        if not cuenta_id:
            continue
        c = await db.get(ERPPlanCuenta, cuenta_id)
        if c is None or (c.empresa_id is not None and c.empresa_id != empresa_id):
            raise HTTPException(422, f"La cuenta {nombre} no existe en la empresa.")
        if c.acepta_movimientos is False:
            raise HTTPException(422, f"La cuenta {nombre} {c.codigo} es agrupadora: elija una subcuenta.")
        if c.tipo != tipo:
            raise HTTPException(422, f"La cuenta {nombre} debe ser de {tipo.value.lower()}; "
                                     f"la {c.codigo} es de {c.tipo.value.lower()}.")


class TerceroResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    empresa_id: int
    cuenta_cxc_id: Optional[int] = None
    cuenta_cxp_id: Optional[int] = None
    tipo_identificacion: str
    numero_identificacion: str
    digito_verificacion: Optional[str] = None
    razon_social: str
    nombre_comercial: Optional[str] = None
    es_persona_natural: bool
    es_cliente: bool
    es_proveedor: bool
    es_empleado: bool
    es_socio: bool
    es_vendedor: bool = False
    direccion: Optional[str] = None
    ciudad: Optional[str] = None
    codigo_municipio: Optional[str] = None
    departamento: Optional[str] = None
    pais: Optional[str] = None
    telefono: Optional[str] = None
    email: Optional[str] = None
    responsabilidades: List[str] = []
    regimen: Optional[str] = None
    codigo_ciiu: Optional[str] = None
    autorretenedor: bool
    gran_contribuyente: bool
    agente_retencion: bool
    exento_retencion: bool
    dias_credito: int
    cupo_credito: Optional[float] = None
    banco_nombre: Optional[str] = None
    banco_numero_cuenta: Optional[str] = None
    activo: bool


@router.get("/terceros", response_model=List[TerceroResponse])
async def listar_terceros(
    empresa_id: Optional[int] = None,
    buscar: Optional[str] = None,
    tipo: Optional[str] = Query(None, description="cliente, proveedor, empleado, vendedor"),
    limite: int = Query(200, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.ver_terceros),
):
    consulta = select(ERPTercero).where(ERPTercero.activo.is_(True))
    if empresa_id:
        consulta = consulta.where(ERPTercero.empresa_id == empresa_id)
    if buscar:
        aguja = f"%{buscar.strip()}%"
        consulta = consulta.where(or_(
            ERPTercero.razon_social.ilike(aguja),
            ERPTercero.nombre_comercial.ilike(aguja),
            ERPTercero.numero_identificacion.ilike(aguja)))
    if tipo:
        campo = {"cliente": ERPTercero.es_cliente,
                 "proveedor": ERPTercero.es_proveedor,
                 "empleado": ERPTercero.es_empleado,
                 "vendedor": ERPTercero.es_vendedor}.get(tipo.lower())
        if campo is not None:
            consulta = consulta.where(campo.is_(True))

    r = await db.execute(consulta.order_by(ERPTercero.razon_social).limit(limite))
    return list(r.scalars().all())


@router.post("/terceros", response_model=TerceroResponse, status_code=201)
async def crear_tercero(
    data: TerceroEntrada, request: Request,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.editar_terceros),
):
    """Da de alta un tercero, calculando su dígito de verificación.

    El DV se calcula y no se pide: pedirlo invita a que alguien lo escriba mal, y
    un DV equivocado hace rechazar la información exógena entera.
    """
    numero = "".join(c for c in data.numero_identificacion if c.isalnum())
    ya = (await db.execute(select(ERPTercero).where(
        ERPTercero.empresa_id == data.empresa_id,
        ERPTercero.numero_identificacion == numero))).scalar_one_or_none()
    if ya is not None:
        raise HTTPException(
            409,
            f"Ya existe «{ya.razon_social}» con la identificación {numero}. "
            f"Edítelo en vez de crear otro: dos veces el mismo tercero parte su "
            f"cartera y su exógena en dos.")

    dv = (erp_motor.digito_verificacion(numero)
          if data.tipo_identificacion == "NIT" else None)
    await _validar_cuentas_propias(db, data.empresa_id, data.cuenta_cxc_id, data.cuenta_cxp_id)

    tercero = ERPTercero(
        **data.model_dump(exclude={"numero_identificacion"}),
        numero_identificacion=numero, digito_verificacion=dv, activo=True)
    db.add(tercero)
    await db.flush()

    await erp_motor.auditar(
        db, empresa_id=data.empresa_id, entidad="tercero", entidad_id=tercero.id,
        accion="CREAR", usuario=_quien(usuario), ip=_ip(request),
        despues={"nit": numero, "razon_social": data.razon_social})
    await db.commit()
    await db.refresh(tercero)
    return tercero


@router.put("/terceros/{tercero_id}", response_model=TerceroResponse)
async def editar_tercero(
    tercero_id: int, data: TerceroEntrada, request: Request,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.editar_terceros),
):
    tercero = await db.get(ERPTercero, tercero_id)
    if tercero is None:
        raise HTTPException(404, "Ese tercero no existe.")

    antes = {"razon_social": tercero.razon_social,
             "numero_identificacion": tercero.numero_identificacion,
             "regimen": tercero.regimen}

    numero = "".join(c for c in data.numero_identificacion if c.isalnum())
    # Las cuentas propias solo cambian si vienen en el cuerpo: una pantalla que
    # no las conoce no debe borrarlas al guardar el resto de la ficha.
    cuentas = {"cuenta_cxc_id", "cuenta_cxp_id"} & data.model_fields_set
    if cuentas:
        await _validar_cuentas_propias(
            db, tercero.empresa_id,
            data.cuenta_cxc_id if "cuenta_cxc_id" in cuentas else None,
            data.cuenta_cxp_id if "cuenta_cxp_id" in cuentas else None)
    for campo, valor in data.model_dump(exclude={"numero_identificacion", "empresa_id",
                                                 "cuenta_cxc_id", "cuenta_cxp_id"}).items():
        setattr(tercero, campo, valor)
    for campo in cuentas:
        setattr(tercero, campo, getattr(data, campo))
    tercero.numero_identificacion = numero
    if data.tipo_identificacion == "NIT":
        tercero.digito_verificacion = erp_motor.digito_verificacion(numero)

    await erp_motor.auditar(
        db, empresa_id=tercero.empresa_id, entidad="tercero",
        entidad_id=tercero.id, accion="EDITAR", usuario=_quien(usuario),
        ip=_ip(request), antes=antes,
        despues={"razon_social": data.razon_social,
                 "numero_identificacion": numero, "regimen": data.regimen})
    await db.commit()
    await db.refresh(tercero)
    return tercero


@router.get("/terceros/dv/{nit}")
async def calcular_dv(nit: str, usuario: Usuario = Depends(get_current_user)):
    """El dígito de verificación de un NIT, para mostrarlo mientras se escribe."""
    return {"nit": nit, "dv": erp_motor.digito_verificacion(nit)}


# ── Terceros pendientes en los asientos ──
#
# Las líneas antiguas guardaban el tercero como texto. Al arrancar se asocian
# solas las que no tienen ambigüedad; lo que queda se lista acá para que el
# contador decida a quién corresponde cada texto.

class AsociarTexto(BaseModel):
    empresa_id: int
    texto: str = Field(min_length=1)
    tercero_id: int


@router.get("/contabilidad/terceros-pendientes")
async def terceros_pendientes(
    empresa_id: int, db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.ver_terceros),
):
    """Los textos de tercero sin asociar, con sus líneas, débitos y créditos."""
    return await erp_terceros_lineas.pendientes(db, empresa_id)


@router.post("/contabilidad/terceros-pendientes/resolver")
async def resolver_tercero_pendiente(
    data: AsociarTexto, db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.editar_terceros),
):
    """Asocia todas las líneas con ese texto exacto al tercero indicado."""
    n = await erp_terceros_lineas.asociar_texto(
        db, empresa_id=data.empresa_id, texto=data.texto,
        tercero_id=data.tercero_id, usuario=_quien(usuario))
    await db.commit()
    return {"texto": data.texto, "tercero_id": data.tercero_id, "lineas": n}


# ═══ PERÍODOS ═════════════════════════════════════════════════════════════════

class PeriodoResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    empresa_id: int
    anio: int
    mes: int
    estado: str
    cerrado_por: Optional[str] = None
    cerrado_en: Optional[datetime] = None
    motivo_reapertura: Optional[str] = None
    # Se calculan
    comprobantes: int = 0
    debitos: float = 0
    creditos: float = 0


@router.get("/contabilidad/periodos", response_model=List[PeriodoResponse])
async def listar_periodos(
    empresa_id: int, anio: Optional[int] = None,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.ver_contabilidad),
):
    consulta = select(ERPPeriodo).where(ERPPeriodo.empresa_id == empresa_id)
    if anio:
        consulta = consulta.where(ERPPeriodo.anio == anio)
    periodos = list((await db.execute(
        consulta.order_by(ERPPeriodo.anio.desc(), ERPPeriodo.mes.desc()))).scalars().all())

    # El movimiento de cada período, en una sola consulta agrupada. Una por
    # período convierte doce meses en doce viajes a la base.
    r = await db.execute(
        select(ERPComprobante.periodo, func.count(),
               func.coalesce(func.sum(ERPComprobante.total_debito), 0),
               func.coalesce(func.sum(ERPComprobante.total_credito), 0))
        .where(ERPComprobante.empresa_id == empresa_id,
               ERPComprobante.estado.in_(erp_motor.ESTADOS_EN_LIBROS))
        .group_by(ERPComprobante.periodo))
    movimiento = {p: (c, float(d), float(cr)) for p, c, d, cr in r.all()}

    salida = []
    for p in periodos:
        ficha = PeriodoResponse.model_validate(p)
        c, d, cr = movimiento.get(f"{p.anio}-{p.mes:02d}", (0, 0.0, 0.0))
        ficha.comprobantes, ficha.debitos, ficha.creditos = c, d, cr
        salida.append(ficha)
    return salida


class CierreEntrada(BaseModel):
    empresa_id: int
    anio: int
    mes: int
    motivo: Optional[str] = None


@router.post("/contabilidad/periodos/cerrar", response_model=PeriodoResponse)
async def cerrar_periodo(
    data: CierreEntrada, request: Request,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.manejar_periodos),
):
    """Cierra un mes. Después de esto no entra ni sale nada de él.

    Antes de cerrar se comprueba que no queden comprobantes en borrador: cerrar
    con borradores dentro los deja inservibles —no se pueden contabilizar ni
    borrar— y quien los escribió no se entera.
    """
    periodo = await erp_motor.periodo_de(
        db, data.empresa_id, date(data.anio, data.mes, 1))
    if periodo.estado != "ABIERTO":
        raise HTTPException(409, f"Ese período ya está {periodo.estado.lower()}.")

    borradores = (await db.execute(
        select(func.count()).select_from(ERPComprobante).where(
            ERPComprobante.empresa_id == data.empresa_id,
            ERPComprobante.periodo == f"{data.anio}-{data.mes:02d}",
            ERPComprobante.estado == EstadoComprobante.BORRADOR))).scalar() or 0
    if borradores:
        raise HTTPException(
            409,
            f"Quedan {borradores} comprobante(s) en borrador en ese período. "
            f"Contabilícelos o anúlelos antes de cerrar: al cerrar quedarían "
            f"inservibles y quien los escribió no se enteraría.")

    pendientes = (await db.execute(
        select(func.count()).select_from(ERPEventoContable).where(
            ERPEventoContable.empresa_id == data.empresa_id,
            ERPEventoContable.estado.in_(("PENDIENTE", "FALLIDO")),
            func.extract("year", ERPEventoContable.fecha) == data.anio,
            func.extract("month", ERPEventoContable.fecha) == data.mes))).scalar() or 0
    if pendientes:
        raise HTTPException(
            409,
            f"Hay {pendientes} hecho(s) económico(s) de ese mes sin contabilizar. "
            f"Revíselos en Contabilidad → Eventos: cerrar ahora dejaría el mes "
            f"incompleto.")

    periodo.estado = "CERRADO"
    periodo.cerrado_por = _quien(usuario)
    periodo.cerrado_en = datetime.now(timezone.utc)

    await erp_motor.auditar(
        db, empresa_id=data.empresa_id, entidad="periodo", entidad_id=periodo.id,
        accion="CERRAR", usuario=_quien(usuario), ip=_ip(request),
        motivo=data.motivo,
        despues={"periodo": f"{data.anio}-{data.mes:02d}", "estado": "CERRADO"})
    await db.commit()
    await db.refresh(periodo)
    return PeriodoResponse.model_validate(periodo)


@router.post("/contabilidad/periodos/reabrir", response_model=PeriodoResponse)
async def reabrir_periodo(
    data: CierreEntrada, request: Request,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.manejar_periodos),
):
    """Reabre un mes cerrado, dejando constancia de quién y por qué.

    El motivo es obligatorio. Reabrir sin justificar es lo mismo que no haber
    cerrado, y la declaración que se presentó con esas cifras queda sin respaldo.
    """
    if not data.motivo or not data.motivo.strip():
        raise HTTPException(
            422,
            "Diga por qué se reabre. Un período que se reabre sin motivo deja sin "
            "respaldo la declaración que se presentó con esas cifras.")

    periodo = (await db.execute(select(ERPPeriodo).where(
        ERPPeriodo.empresa_id == data.empresa_id,
        ERPPeriodo.anio == data.anio,
        ERPPeriodo.mes == data.mes))).scalar_one_or_none()
    if periodo is None:
        raise HTTPException(404, "Ese período no existe.")
    if periodo.estado == "BLOQUEADO":
        raise HTTPException(
            409,
            "Ese período está bloqueado definitivamente. Corrija con un asiento "
            "en el período abierto en vez de reabrirlo.")
    if periodo.estado == "ABIERTO":
        raise HTTPException(409, "Ese período ya está abierto.")
    # Con el año cerrado no se reabre un mes suelto: el cierre anual no
    # cancelaría lo que entre después.
    from app.core import erp_cierre
    await erp_cierre.exigir_mes_reabrible(db, data.empresa_id, data.anio, data.mes)

    periodo.estado = "ABIERTO"
    periodo.motivo_reapertura = data.motivo.strip()
    periodo.reabierto_por = _quien(usuario)
    periodo.reabierto_en = datetime.now(timezone.utc)

    await erp_motor.auditar(
        db, empresa_id=data.empresa_id, entidad="periodo", entidad_id=periodo.id,
        accion="REABRIR", usuario=_quien(usuario), ip=_ip(request),
        motivo=data.motivo.strip(),
        antes={"estado": "CERRADO"}, despues={"estado": "ABIERTO"})
    await db.commit()
    await db.refresh(periodo)
    return PeriodoResponse.model_validate(periodo)


# ═══ REGLAS ═══════════════════════════════════════════════════════════════════

@router.get("/contabilidad/reglas")
async def listar_reglas(
    empresa_id: int,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.ver_contabilidad),
):
    """Qué cuenta cumple cada papel en cada evento.

    Es la parametrización que saca los códigos de cuenta de dentro del código.
    """
    reglas = list((await db.execute(select(ERPReglaContable).where(
        ERPReglaContable.empresa_id == empresa_id
    ).order_by(ERPReglaContable.evento, ERPReglaContable.papel))).scalars().all())
    if not reglas:
        return {"eventos": [], "gramatica": list(erp_motor.NATURALEZA_POR_EVENTO)}

    cuentas = {
        c.id: c for c in (await db.execute(select(ERPPlanCuenta).where(
            ERPPlanCuenta.id.in_([r.cuenta_id for r in reglas])))).scalars().all()
    }

    por_evento: Dict[str, List[dict]] = {}
    for r in reglas:
        cuenta = cuentas.get(r.cuenta_id)
        por_evento.setdefault(r.evento, []).append({
            "id": r.id, "papel": r.papel, "condicion": r.condicion,
            "cuenta_id": r.cuenta_id,
            "cuenta_codigo": cuenta.codigo if cuenta else None,
            "cuenta_nombre": cuenta.nombre if cuenta else None,
            "naturaleza": r.naturaleza, "activa": r.activa,
        })

    return {
        "eventos": [{"evento": e, "reglas": rs} for e, rs in sorted(por_evento.items())],
        # Los papeles que el motor entiende para cada evento. Sale del servidor
        # para que la pantalla no ofrezca un papel que el motor no sabe asentar.
        "gramatica": {
            evento: list(papeles)
            for evento, (_tipo, papeles) in erp_motor.NATURALEZA_POR_EVENTO.items()
        },
    }


class ReglaEntrada(BaseModel):
    empresa_id: int
    evento: str
    papel: str
    condicion: str = ""
    cuenta_id: int
    naturaleza: str
    descripcion: Optional[str] = None


@router.post("/contabilidad/reglas", status_code=201)
async def guardar_regla(
    data: ReglaEntrada, request: Request,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.parametrizar),
):
    """Crea o actualiza la regla de un papel. Comprueba que el papel exista."""
    gramatica = erp_motor.NATURALEZA_POR_EVENTO.get(data.evento)
    if gramatica is None:
        raise HTTPException(
            422, f"El evento «{data.evento}» no está en la gramática del motor.")
    if data.papel not in gramatica[1]:
        raise HTTPException(
            422,
            f"El papel «{data.papel}» no aplica a «{data.evento}». Los que aplican "
            f"son: {', '.join(sorted(gramatica[1]))}.")

    cuenta = await db.get(ERPPlanCuenta, data.cuenta_id)
    if cuenta is None:
        raise HTTPException(404, "Esa cuenta no existe.")
    if not cuenta.acepta_movimientos:
        raise HTTPException(
            422,
            f"La cuenta {cuenta.codigo} es agrupadora y no acepta movimiento. "
            f"Escoja una subcuenta: si no, el balance no cuadraría consigo mismo.")

    regla = (await db.execute(select(ERPReglaContable).where(
        ERPReglaContable.empresa_id == data.empresa_id,
        ERPReglaContable.evento == data.evento,
        ERPReglaContable.papel == data.papel,
        ERPReglaContable.condicion == data.condicion))).scalar_one_or_none()

    if regla is None:
        regla = ERPReglaContable(**data.model_dump(), activa=True)
        db.add(regla)
    else:
        regla.cuenta_id = data.cuenta_id
        regla.naturaleza = data.naturaleza
        regla.descripcion = data.descripcion
        regla.activa = True

    await db.flush()
    await erp_motor.auditar(
        db, empresa_id=data.empresa_id, entidad="regla_contable",
        entidad_id=regla.id, accion="CONFIGURAR", usuario=_quien(usuario),
        ip=_ip(request),
        despues={"evento": data.evento, "papel": data.papel,
                 "cuenta": cuenta.codigo})
    await db.commit()
    return {"id": regla.id, "evento": regla.evento, "papel": regla.papel}


@router.get("/tributacion/reglas")
async def listar_reglas_impuesto(
    empresa_id: int, vigentes: bool = True,
    solo_retenciones: bool = False,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.ver_impuestos),
):
    """El catálogo de retenciones (y las reglas de IVA del simulador, salvo con
    `solo_retenciones`). Con `vigentes=false` trae también las vigencias
    cerradas: el historial de tarifas de cada concepto."""
    consulta = select(ERPReglaImpuesto).where(
        ERPReglaImpuesto.empresa_id == empresa_id)
    if solo_retenciones:
        consulta = consulta.where(ERPReglaImpuesto.impuesto.in_(RETENCIONES))
    if vigentes:
        hoy = date.today()
        consulta = consulta.where(
            ERPReglaImpuesto.activa.is_(True),
            ERPReglaImpuesto.vigente_desde <= hoy,
            or_(ERPReglaImpuesto.vigente_hasta.is_(None),
                ERPReglaImpuesto.vigente_hasta >= hoy))
    reglas = (await db.execute(consulta.order_by(
        ERPReglaImpuesto.impuesto, ERPReglaImpuesto.concepto,
        ERPReglaImpuesto.vigente_desde.desc()))).scalars().all()
    ids = {c for x in reglas for c in (x.cuenta_practicada_id or x.cuenta_id,
                                        x.cuenta_soportada_id, x.cuenta_asumida_id) if c}
    codigos = dict((await db.execute(select(ERPPlanCuenta.id, ERPPlanCuenta.codigo).where(
        ERPPlanCuenta.id.in_(ids)))).all()) if ids else {}
    salida = []
    for x in reglas:
        practicada = x.cuenta_practicada_id or x.cuenta_id
        salida.append({
            "id": x.id, "impuesto": x.impuesto, "concepto": x.concepto,
            "codigo_concepto": x.codigo_concepto,
            "tarifa": float(x.tarifa), "por_mil": bool(x.por_mil),
            "base_minima_uvt": float(x.base_minima_uvt or 0),
            "base_minima_pesos": float(x.base_minima_pesos or 0),
            "vigente_desde": x.vigente_desde, "vigente_hasta": x.vigente_hasta,
            "codigo_municipio": x.codigo_municipio, "papel": x.papel,
            "excluye_autorretenedor": x.excluye_autorretenedor,
            "excluye_gran_contribuyente": x.excluye_gran_contribuyente,
            "cuenta_practicada_id": practicada, "cuenta_practicada": codigos.get(practicada),
            "cuenta_soportada_id": x.cuenta_soportada_id,
            "cuenta_soportada": codigos.get(x.cuenta_soportada_id),
            "cuenta_asumida_id": x.cuenta_asumida_id,
            "cuenta_asumida": codigos.get(x.cuenta_asumida_id),
            "descripcion": x.descripcion, "activa": x.activa})
    return salida


# Los tipos del catálogo de retenciones y el papel con que entran al asiento.
RETENCIONES = ("RETEFUENTE", "RETEIVA", "RETEICA")
PAPEL_DE = {"RETEFUENTE": "retefuente", "RETEIVA": "reteiva", "RETEICA": "reteica",
            "IVA": "iva_generado"}


class ReglaImpuestoEntrada(BaseModel):
    empresa_id: int
    impuesto: str
    concepto: str
    codigo_concepto: Optional[str] = None
    tarifa: float
    por_mil: bool = False
    base_minima_uvt: float = 0
    base_minima_pesos: float = 0
    vigente_desde: date
    codigo_municipio: Optional[str] = None
    papel: Optional[str] = None
    # Obsoleta: la cuenta practicada. Se acepta para los clientes viejos.
    cuenta_id: Optional[int] = None
    cuenta_practicada_id: Optional[int] = None
    cuenta_soportada_id: Optional[int] = None
    cuenta_asumida_id: Optional[int] = None
    excluye_autorretenedor: bool = True
    excluye_gran_contribuyente: bool = False
    descripcion: Optional[str] = None


async def _validar_cuentas_retencion(db: AsyncSession, empresa_id: int, data: ReglaImpuestoEntrada) -> None:
    """Practicada: pasivo; soportada: activo; asumida: gasto. Todas de
    movimiento y de la empresa."""
    for campo, tipos, nombre in (
            ("cuenta_practicada_id", (TipoCuenta.PASIVO,), "practicada (pasivo)"),
            ("cuenta_soportada_id", (TipoCuenta.ACTIVO,), "soportada (activo)"),
            ("cuenta_asumida_id", (TipoCuenta.EGRESO,), "de gasto asumido")):
        cuenta_id = getattr(data, campo)
        if not cuenta_id:
            continue
        c = await db.get(ERPPlanCuenta, cuenta_id)
        if c is None or c.empresa_id not in (None, empresa_id):
            raise HTTPException(422, f"La cuenta {nombre} no existe en la empresa.")
        if not c.acepta_movimientos:
            raise HTTPException(422, f"La cuenta {c.codigo} es agrupadora: elija una subcuenta.")
        if c.tipo not in tipos:
            raise HTTPException(422, f"La cuenta {c.codigo} no sirve como cuenta {nombre}.")


@router.post("/tributacion/reglas", status_code=201)
async def crear_regla_impuesto(
    data: ReglaImpuestoEntrada, request: Request,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.parametrizar),
):
    """Crea una regla tributaria y CIERRA la anterior del mismo concepto.

    No se edita la vieja: se le pone fecha de fin y se crea una nueva. Editar la
    anterior reescribiría cómo se calculó lo que ya se declaró, y entonces
    recalcular una factura de marzo daría una cifra distinta de la presentada.

    La anterior queda vigente hasta el día ANTES de la nueva: un documento de
    ese día no puede caer en las dos. Lo que la nueva no trae (cuentas, papel,
    exclusiones) lo hereda de la anterior.
    """
    data.impuesto = data.impuesto.strip().upper()
    data.codigo_municipio = (data.codigo_municipio or "").strip() or None
    if data.impuesto == "RETEICA" and not data.codigo_municipio:
        raise HTTPException(422, "La ReteICA es municipal: indique el código DANE del municipio "
                                 "(por ejemplo 11001 para Bogotá).")
    anteriores = list((await db.execute(select(ERPReglaImpuesto).where(
        ERPReglaImpuesto.empresa_id == data.empresa_id,
        ERPReglaImpuesto.impuesto == data.impuesto,
        ERPReglaImpuesto.concepto == data.concepto,
        ERPReglaImpuesto.activa.is_(True),
        ERPReglaImpuesto.vigente_hasta.is_(None)))).scalars().all())
    # Las de otro municipio son otra regla, no una vigencia anterior de esta.
    anteriores = [v for v in anteriores
                  if (v.codigo_municipio or None) == data.codigo_municipio]
    for vieja in anteriores:
        if vieja.vigente_desde >= data.vigente_desde:
            raise HTTPException(
                409,
                f"Ya hay una regla de {data.impuesto}/{data.concepto} vigente desde "
                f"{vieja.vigente_desde}. La nueva tiene que empezar después.")
        vieja.vigente_hasta = data.vigente_desde - timedelta(days=1)

    previa = max(anteriores, key=lambda v: v.vigente_desde) if anteriores else None
    datos = data.model_dump()
    datos["cuenta_practicada_id"] = data.cuenta_practicada_id or data.cuenta_id
    if previa is not None:
        for campo in ("cuenta_practicada_id", "cuenta_soportada_id", "cuenta_asumida_id",
                      "papel", "codigo_concepto"):
            if not datos.get(campo):
                datos[campo] = getattr(previa, campo) or (previa.cuenta_id if campo == "cuenta_practicada_id" else None)
    datos["papel"] = datos.get("papel") or PAPEL_DE.get(data.impuesto)
    datos["cuenta_id"] = datos["cuenta_practicada_id"]
    await _validar_cuentas_retencion(db, data.empresa_id, ReglaImpuestoEntrada(**datos))

    regla = ERPReglaImpuesto(**datos, activa=True)
    db.add(regla)
    await db.flush()

    await erp_motor.auditar(
        db, empresa_id=data.empresa_id, entidad="regla_impuesto",
        entidad_id=regla.id, accion="CONFIGURAR", usuario=_quien(usuario),
        ip=_ip(request),
        despues={"impuesto": data.impuesto, "concepto": data.concepto,
                 "tarifa": data.tarifa, "desde": str(data.vigente_desde)},
        motivo=f"Cierra {len(anteriores)} regla(s) anterior(es)")
    await db.commit()
    return {"id": regla.id, "cerradas": len(anteriores)}


@router.post("/tributacion/simular")
async def simular_impuestos(
    empresa_id: int, base: float, concepto: str,
    fecha: Optional[date] = None, tercero_id: Optional[int] = None,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.ver_impuestos),
):
    """Qué impuestos aplicarían a una base, y por qué.

    Devuelve el detalle con el motivo de cada exclusión. Es lo que permite
    explicar por qué no se retuvo, que en una revisión vale tanto como el número.
    """
    tercero = await db.get(ERPTercero, tercero_id) if tercero_id else None
    # Sin `estricto`: el simulador debe MOSTRAR la regla que no se puede liquidar
    # y por qué, no negarse a responder. Detenerse es lo correcto al emitir un
    # documento, y eso lo sigue haciendo `crear_factura_*`.
    return await erp_impuestos.liquidar_documento(
        db, empresa_id=empresa_id, fecha=fecha or date.today(),
        base_gravada=base, concepto=concepto, tercero=tercero, estricto=False)


@router.get("/tributacion/parametros")
async def listar_parametros(
    anio: Optional[int] = None,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.ver_impuestos),
):
    consulta = select(ERPParametroFiscal)
    if anio:
        consulta = consulta.where(ERPParametroFiscal.anio == anio)
    r = await db.execute(consulta.order_by(
        ERPParametroFiscal.anio.desc(), ERPParametroFiscal.clave))
    return [
        {"id": p.id, "anio": p.anio, "clave": p.clave, "valor": float(p.valor),
         "descripcion": p.descripcion, "fuente": p.fuente}
        for p in r.scalars().all()
    ]


class ParametroEntrada(BaseModel):
    anio: int
    clave: str
    valor: float
    descripcion: Optional[str] = None
    fuente: Optional[str] = None


@router.post("/tributacion/parametros", status_code=201)
async def guardar_parametro(
    data: ParametroEntrada,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.parametrizar),
):
    """La UVT, el salario mínimo y demás valores que cambian cada año."""
    p = (await db.execute(select(ERPParametroFiscal).where(
        ERPParametroFiscal.anio == data.anio,
        ERPParametroFiscal.clave == data.clave.upper()))).scalar_one_or_none()
    if p is None:
        p = ERPParametroFiscal(**{**data.model_dump(), "clave": data.clave.upper()})
        db.add(p)
    else:
        p.valor = data.valor
        p.descripcion = data.descripcion
        p.fuente = data.fuente
    await db.commit()
    return {"anio": p.anio, "clave": p.clave, "valor": float(p.valor)}


# ═══ LIBROS Y ESTADOS FINANCIEROS ═════════════════════════════════════════════
#
# Todo se calcula desde `erp_comprobante_lineas`. Nunca desde un saldo guardado
# aparte: un saldo almacenado se desincroniza del movimiento que lo produjo, y
# entonces nadie sabe cuál de los dos miente.


async def _saldos(db: AsyncSession, empresa_id: int, hasta: date,
                  desde: Optional[date] = None,
                  centro_costo_id: Optional[int] = None,
                  incluir_cierre: bool = True) -> Dict[int, Dict[str, Decimal]]:
    """Débitos y créditos por cuenta en un rango (ver `erp_reportes.saldos`)."""
    return await erp_reportes.saldos(db, empresa_id, hasta, desde, centro_costo_id,
                                     incluir_cierre=incluir_cierre)


Formato = Literal["json", "xlsx", "pdf"]


async def _nombre_centro(db: AsyncSession, centro_costo_id: Optional[int]) -> Optional[str]:
    if not centro_costo_id:
        return None
    from app.infrastructure.models.erp import ERPCentroCosto
    cc = await db.get(ERPCentroCosto, centro_costo_id)
    return f"{cc.codigo} {cc.nombre}" if cc else str(centro_costo_id)


@router.get("/contabilidad/balance-comprobacion")
async def balance_comprobacion(
    empresa_id: int, hasta: date,
    desde: Optional[date] = None,
    centro_costo_id: Optional[int] = None,
    solo_con_movimiento: bool = True,
    cierre_anual: bool = False,
    formato: Formato = "json",
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.ver_reportes),
):
    """Saldo inicial, movimiento del período y saldo final, por cuenta.
    `formato=xlsx|pdf` descarga el mismo reporte.

    `cierre_anual` incluye el asiento de cierre del rango (período 13): con él,
    las clases 4 a 7 terminan en cero y el resultado queda en la 3605/3610. Sin
    él (por omisión) muestran el movimiento del año. El saldo inicial siempre
    incluye los cierres de años anteriores.

    Es el reporte que permite detectar un descuadre: si la suma de débitos no
    iguala la de créditos, hay un asiento mal escrito, y desde acá se puede bajar
    hasta el documento que lo produjo.
    """
    inicio_periodo = desde or date(hasta.year, 1, 1)
    # El saldo inicial es todo lo anterior al rango. Sin él, el balance de un mes
    # no explica de dónde viene el saldo con el que arranca.
    anteriores = await _saldos(
        db, empresa_id, inicio_periodo - __import__("datetime").timedelta(days=1),
        centro_costo_id=centro_costo_id)
    movimiento = await _saldos(db, empresa_id, hasta, inicio_periodo, centro_costo_id,
                               incluir_cierre=cierre_anual)

    cuentas = {
        c.id: c for c in (await db.execute(select(ERPPlanCuenta).where(
            ERPPlanCuenta.empresa_id == empresa_id
        ).order_by(ERPPlanCuenta.codigo))).scalars().all()
    }

    filas = []
    total = {"inicial_d": Decimal(0), "inicial_c": Decimal(0),
             "mov_d": Decimal(0), "mov_c": Decimal(0),
             "final_d": Decimal(0), "final_c": Decimal(0)}

    for cuenta in cuentas.values():
        ini = anteriores.get(cuenta.id, {"debito": Decimal(0), "credito": Decimal(0)})
        mov = movimiento.get(cuenta.id, {"debito": Decimal(0), "credito": Decimal(0)})
        if solo_con_movimiento and not (ini["debito"] or ini["credito"]
                                        or mov["debito"] or mov["credito"]):
            continue

        saldo_ini = ini["debito"] - ini["credito"]
        saldo_fin = saldo_ini + mov["debito"] - mov["credito"]

        filas.append({
            "cuenta_id": cuenta.id, "codigo": cuenta.codigo, "nombre": cuenta.nombre,
            "naturaleza": cuenta.naturaleza.value if hasattr(cuenta.naturaleza, "value")
                          else str(cuenta.naturaleza),
            "acepta_movimientos": cuenta.acepta_movimientos,
            "saldo_inicial_debito": float(max(saldo_ini, 0)),
            "saldo_inicial_credito": float(max(-saldo_ini, 0)),
            "debitos": float(mov["debito"]), "creditos": float(mov["credito"]),
            "saldo_final_debito": float(max(saldo_fin, 0)),
            "saldo_final_credito": float(max(-saldo_fin, 0)),
        })
        total["inicial_d"] += max(saldo_ini, Decimal(0))
        total["inicial_c"] += max(-saldo_ini, Decimal(0))
        total["mov_d"] += mov["debito"]
        total["mov_c"] += mov["credito"]
        total["final_d"] += max(saldo_fin, Decimal(0))
        total["final_c"] += max(-saldo_fin, Decimal(0))

    if formato != "json":
        R = erp_reportes
        filtros = [f"Período: {inicio_periodo.isoformat()} a {hasta.isoformat()}"]
        if centro_costo_id:
            filtros.append(f"Centro de costo: {await _nombre_centro(db, centro_costo_id)}")
        if cierre_anual:
            filtros.append("Incluye el cierre anual")
        tabla = R.TablaReporte("Balance de prueba", await R.encabezado(db, empresa_id), filtros, [
            R.Columna("saldo_inicial", "Saldo inicial"), R.Columna("debitos", "Débitos"),
            R.Columna("creditos", "Créditos"), R.Columna("saldo_final", "Saldo final")])
        for f in filas:
            tabla.filas.append(R.Fila(f["nombre"], {
                "saldo_inicial": f["saldo_inicial_debito"] - f["saldo_inicial_credito"],
                "debitos": f["debitos"], "creditos": f["creditos"],
                "saldo_final": f["saldo_final_debito"] - f["saldo_final_credito"]},
                codigo=f["codigo"], es_total=not f["acepta_movimientos"], cuenta_id=f["cuenta_id"]))
        tabla.filas.append(R.Fila("Totales", {
            "saldo_inicial": total["inicial_d"] - total["inicial_c"], "debitos": total["mov_d"],
            "creditos": total["mov_c"], "saldo_final": total["final_d"] - total["final_c"]}, es_total=True))
        return erp_exportar.respuesta(tabla, formato, f"balance_prueba_{inicio_periodo}_{hasta}")

    return {
        "desde": inicio_periodo, "hasta": hasta,
        "filas": filas,
        "totales": {k: float(v) for k, v in total.items()},
        # Que cuadre o no es la información más importante del reporte, así que
        # va explícita y no se deja al ojo de quien suma dos columnas largas.
        "cuadra": abs(total["mov_d"] - total["mov_c"]) < Decimal("0.01"),
    }


# ─── Tercero de las líneas ────────────────────────────────────────────────────

async def _terceros_de(db: AsyncSession, ids) -> Dict[int, ERPTercero]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {t.id: t for t in (await db.execute(
        select(ERPTercero).where(ERPTercero.id.in_(ids)))).scalars().all()}


def _tercero_de_linea(ln: ERPComprobanteLinea, terceros: Dict[int, ERPTercero]) -> dict:
    """El tercero de una línea para mostrar. `tercero` se conserva por las
    pantallas que ya lo leen: ahora trae el nombre, no el id."""
    t = terceros.get(ln.tercero_id) if ln.tercero_id else None
    nombre = t.razon_social if t else ln.tercero
    return {"tercero": nombre, "tercero_id": ln.tercero_id, "tercero_nombre": nombre,
            "tercero_identificacion": t.numero_identificacion if t else None,
            "tercero_texto": None if t else ln.tercero}


async def _saldo_cuenta_tercero(db: AsyncSession, empresa_id: int, cuenta_id: int,
                                tercero_id: int, hasta: date) -> Decimal:
    """Débitos menos créditos de un tercero en una cuenta hasta una fecha."""
    fila = (await db.execute(
        select(func.coalesce(func.sum(ERPComprobanteLinea.debito), 0),
               func.coalesce(func.sum(ERPComprobanteLinea.credito), 0))
        .join(ERPComprobante, ERPComprobante.id == ERPComprobanteLinea.comprobante_id)
        .where(ERPComprobante.empresa_id == empresa_id,
               ERPComprobante.estado.in_(erp_motor.ESTADOS_EN_LIBROS),
               ERPComprobante.fecha <= hasta,
               ERPComprobanteLinea.cuenta_id == cuenta_id,
               ERPComprobanteLinea.tercero_id == tercero_id))).first()
    return Decimal(str(fila[0])) - Decimal(str(fila[1]))


@router.get("/contabilidad/libro-mayor")
async def libro_mayor(
    empresa_id: int, cuenta_id: int, desde: date, hasta: date,
    tercero_id: Optional[int] = None,
    limite: int = Query(500, ge=1, le=5000),
    desplazamiento: int = Query(0, ge=0),
    formato: Formato = "json",
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.ver_reportes),
):
    """El movimiento de una cuenta, con su saldo corriente, por páginas.
    Con `formato=xlsx|pdf` descarga el rango completo, sin paginar.

    Cada línea trae el comprobante que la produjo, que es el eslabón que permite
    ir de una cifra del balance al documento que la originó.

    POR QUÉ VA PAGINADO
    Sin límite, el mayor de la cuenta de clientes de un año devolvía veinticinco
    mil líneas en una sola respuesta: segundo y medio de servidor, varios megas
    por el cable y una tabla que nadie puede leer. Se devuelve el total además de
    la página, para que la pantalla pueda decir «500 de 25.812» en vez de dar a
    entender que eso es todo lo que hay.

    EL SALDO CORRIENTE SIGUE SIENDO CORRECTO
    Paginar un saldo acumulado es donde esto suele salir mal: si cada página
    empieza a acumular desde cero, la columna de saldo miente en todas menos en
    la primera. Acá el arrastre de la página se calcula con una suma agregada de
    lo anterior —una consulta, no traer las filas—, así que la última línea de la
    página 6 muestra el mismo saldo que mostraría sin paginar.
    """
    import datetime as _dt
    if tercero_id:
        # Con tercero, el saldo inicial es solo el de ese tercero en la cuenta.
        saldo_inicial = await _saldo_cuenta_tercero(
            db, empresa_id, cuenta_id, tercero_id, desde - _dt.timedelta(days=1))
    else:
        previos = await _saldos(db, empresa_id, desde - _dt.timedelta(days=1))
        p = previos.get(cuenta_id, {"debito": Decimal(0), "credito": Decimal(0)})
        saldo_inicial = p["debito"] - p["credito"]

    filtro = [ERPComprobanteLinea.cuenta_id == cuenta_id,
              ERPComprobante.empresa_id == empresa_id,
              ERPComprobante.estado.in_(erp_motor.ESTADOS_EN_LIBROS),
              ERPComprobante.fecha >= desde, ERPComprobante.fecha <= hasta]
    if tercero_id:
        filtro.append(ERPComprobanteLinea.tercero_id == tercero_id)

    total = (await db.execute(
        select(func.count())
        .select_from(ERPComprobanteLinea)
        .join(ERPComprobante, ERPComprobante.id == ERPComprobanteLinea.comprobante_id)
        .where(*filtro))).scalar() or 0
    if formato != "json":
        desplazamiento, limite = 0, max(total, 1)

    # El arrastre: lo que suman las líneas que quedaron antes de esta página.
    arrastre = Decimal(0)
    if desplazamiento:
        anteriores = (
            select(ERPComprobanteLinea.debito, ERPComprobanteLinea.credito)
            .join(ERPComprobante,
                  ERPComprobante.id == ERPComprobanteLinea.comprobante_id)
            .where(*filtro)
            .order_by(ERPComprobante.fecha, ERPComprobante.id)
            .limit(desplazamiento).subquery()
        )
        fila = (await db.execute(select(
            func.coalesce(func.sum(anteriores.c.debito), 0),
            func.coalesce(func.sum(anteriores.c.credito), 0)))).first()
        arrastre = Decimal(str(fila[0])) - Decimal(str(fila[1]))

    saldo = saldo_inicial + arrastre

    r = await db.execute(
        select(ERPComprobanteLinea, ERPComprobante)
        .join(ERPComprobante, ERPComprobante.id == ERPComprobanteLinea.comprobante_id)
        .where(*filtro)
        .order_by(ERPComprobante.fecha, ERPComprobante.id)
        .offset(desplazamiento).limit(limite))

    cuenta = await db.get(ERPPlanCuenta, cuenta_id)
    filas = r.all()
    terceros = await _terceros_de(db, {ln.tercero_id for ln, _ in filas})
    lineas = []
    for linea, comp in filas:
        saldo += Decimal(str(linea.debito)) - Decimal(str(linea.credito))
        lineas.append({
            "fecha": comp.fecha, "comprobante_id": comp.id,
            "comprobante": comp.numero, "tipo": comp.tipo.value
            if hasattr(comp.tipo, "value") else str(comp.tipo),
            "concepto": linea.concepto or comp.concepto,
            **_tercero_de_linea(linea, terceros), "referencia": comp.referencia,
            "debito": float(linea.debito), "credito": float(linea.credito),
            "saldo": float(saldo),
        })

    # El saldo final es el de TODO el rango, no el de la página: es la cifra que
    # tiene que coincidir con el balance, y darla por página sería un error.
    if tercero_id:
        saldo_final = await _saldo_cuenta_tercero(db, empresa_id, cuenta_id,
                                                  tercero_id, hasta)
    else:
        cierre = await _saldos(db, empresa_id, hasta)
        c = cierre.get(cuenta_id, {"debito": Decimal(0), "credito": Decimal(0)})
        saldo_final = c["debito"] - c["credito"]

    if formato != "json":
        R = erp_reportes
        filtros = [f"Cuenta: {cuenta.codigo} {cuenta.nombre}" if cuenta else f"Cuenta {cuenta_id}",
                   f"Período: {desde.isoformat()} a {hasta.isoformat()}"]
        if tercero_id:
            t = await db.get(ERPTercero, tercero_id)
            filtros.append(f"Tercero: {t.razon_social if t else tercero_id}")
        tabla = R.TablaReporte("Libro mayor", await R.encabezado(db, empresa_id), filtros, [
            R.Columna("fecha", "Fecha", "texto"), R.Columna("tercero", "Tercero", "texto"),
            R.Columna("debito", "Débito"), R.Columna("credito", "Crédito"), R.Columna("saldo", "Saldo")],
            titulo_concepto="Comprobante")
        tabla.filas.append(R.Fila("Saldo inicial", {"saldo": saldo_inicial}, es_total=True))
        for ln in lineas:
            tabla.filas.append(R.Fila(f"{ln['comprobante']} · {ln['concepto'] or ''}", {
                "fecha": ln["fecha"], "tercero": ln["tercero"], "debito": ln["debito"],
                "credito": ln["credito"], "saldo": ln["saldo"]}))
        tabla.filas.append(R.Fila("Saldo final", {"saldo": saldo_final}, es_total=True))
        return erp_exportar.respuesta(tabla, formato, f"libro_mayor_{cuenta.codigo if cuenta else cuenta_id}")

    return {
        "cuenta": {"id": cuenta_id,
                   "codigo": cuenta.codigo if cuenta else None,
                   "nombre": cuenta.nombre if cuenta else None},
        "desde": desde, "hasta": hasta, "tercero_id": tercero_id,
        "saldo_inicial": float(saldo_inicial),
        "saldo_final": float(saldo_final),
        "total_lineas": total,
        "desplazamiento": desplazamiento,
        "limite": limite,
        "lineas": lineas,
    }


@router.get("/contabilidad/libro-diario")
async def libro_diario(
    empresa_id: int, desde: date, hasta: date,
    tercero_id: Optional[int] = None,
    limite: int = Query(500, ge=1, le=5000),
    formato: Formato = "json",
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.ver_reportes),
):
    """Los comprobantes del período, en orden cronológico, con sus líneas.
    Con `formato=xlsx|pdf` descarga todos los comprobantes del rango.

    Con `tercero_id`, solo los comprobantes que tienen alguna línea de ese
    tercero; se muestran completos para que cada asiento siga cuadrando."""
    filtro = [ERPComprobante.empresa_id == empresa_id,
              ERPComprobante.fecha >= desde, ERPComprobante.fecha <= hasta,
              ERPComprobante.estado.in_(erp_motor.ESTADOS_EN_LIBROS)]
    if tercero_id:
        filtro.append(ERPComprobante.id.in_(
            select(ERPComprobanteLinea.comprobante_id).where(
                ERPComprobanteLinea.tercero_id == tercero_id)))
    if formato != "json":
        limite = None
    comps = list((await db.execute(select(ERPComprobante).where(*filtro)
        .order_by(ERPComprobante.fecha, ERPComprobante.id).limit(limite))).scalars().all())

    # Cuántos hay en realidad. Cortar en 500 sin decirlo hace creer que el mes
    # tuvo 500 comprobantes, y ese es un error que no se nota nunca.
    total = (await db.execute(select(func.count()).select_from(ERPComprobante)
                              .where(*filtro))).scalar() or 0

    if not comps:
        return {"desde": desde, "hasta": hasta, "comprobantes": [],
                "total_comprobantes": total, "limite": limite}

    r = await db.execute(select(ERPComprobanteLinea).where(
        ERPComprobanteLinea.comprobante_id.in_([c.id for c in comps])))
    por_comp: Dict[int, List[ERPComprobanteLinea]] = {}
    for ln in r.scalars().all():
        por_comp.setdefault(ln.comprobante_id, []).append(ln)

    ids = {ln.cuenta_id for lns in por_comp.values() for ln in lns}
    cuentas = {
        c.id: c for c in (await db.execute(select(ERPPlanCuenta).where(
            ERPPlanCuenta.id.in_(ids)))).scalars().all()
    } if ids else {}
    terceros = await _terceros_de(
        db, {ln.tercero_id for lns in por_comp.values() for ln in lns})

    if formato != "json":
        R = erp_reportes
        tabla = R.TablaReporte("Libro diario", await R.encabezado(db, empresa_id),
                               [f"Período: {desde.isoformat()} a {hasta.isoformat()}"], [
            R.Columna("tercero", "Tercero", "texto"), R.Columna("debito", "Débito"),
            R.Columna("credito", "Crédito")], titulo_concepto="Comprobante / cuenta")
        for c in comps:
            tabla.filas.append(R.Fila(f"{c.numero} · {c.fecha.isoformat()} · {c.concepto or ''}", {
                "debito": c.total_debito, "credito": c.total_credito}, es_titulo=True))
            for ln in por_comp.get(c.id, []):
                cta = cuentas.get(ln.cuenta_id)
                tabla.filas.append(R.Fila(cta.nombre if cta else "", {
                    "tercero": _tercero_de_linea(ln, terceros)["tercero"], "debito": ln.debito,
                    "credito": ln.credito}, codigo=cta.codigo if cta else None, nivel=1))
        return erp_exportar.respuesta(tabla, formato, f"libro_diario_{desde}_{hasta}")

    return {
        "desde": desde, "hasta": hasta,
        "total_comprobantes": total, "limite": limite,
        "comprobantes": [
            {
                "id": c.id, "numero": c.numero, "fecha": c.fecha,
                "tipo": c.tipo.value if hasattr(c.tipo, "value") else str(c.tipo),
                "concepto": c.concepto, "referencia": c.referencia,
                "total_debito": float(c.total_debito),
                "total_credito": float(c.total_credito),
                "lineas": [
                    {"cuenta_id": ln.cuenta_id,
                     "codigo": cuentas[ln.cuenta_id].codigo if ln.cuenta_id in cuentas else None,
                     "nombre": cuentas[ln.cuenta_id].nombre if ln.cuenta_id in cuentas else None,
                     "concepto": ln.concepto, **_tercero_de_linea(ln, terceros),
                     "debito": float(ln.debito), "credito": float(ln.credito)}
                    for ln in por_comp.get(c.id, [])
                ],
            }
            for c in comps
        ],
    }


Comparar = Literal["anio_anterior", "periodo_anterior", "ninguno"]


def _nivel(nivel: int) -> int:
    if nivel not in (0, *erp_reportes.NIVELES):
        raise HTTPException(422, "El nivel debe ser 0 (detallado), 1, 2, 4 o 6.")
    return nivel


@router.get("/contabilidad/estado-situacion")
async def estado_situacion_financiera(
    empresa_id: int, hasta: date,
    comparar_con: Optional[date] = None,
    comparar: Comparar = "anio_anterior",
    centro_costo_id: Optional[int] = None,
    nivel: int = 4,
    formato: Formato = "json",
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.ver_reportes),
):
    """El balance, calculado desde los movimientos, con su corte comparativo
    (`comparar_con` explícito, o un año antes / fin del mes anterior según
    `comparar`), % vertical sobre el activo total y vista resumida o detallada.

    Incluye el resultado del ejercicio dentro del patrimonio aunque todavía no se
    haya hecho el asiento de cierre: sin eso, el balance de cualquier mes que no
    sea diciembre no cuadra, y parece un error del sistema cuando es lo normal.
    """
    corte_comp = comparar_con or erp_reportes.corte_comparativo(hasta, comparar)
    datos = await erp_reportes.estado_situacion(
        db, empresa_id, hasta, corte_comp, centro_costo_id, _nivel(nivel),
        await _nombre_centro(db, centro_costo_id))
    if formato != "json":
        return erp_exportar.respuesta(datos["tabla"], formato, f"estado_situacion_{hasta}")
    return {**datos, "tabla": datos["tabla"].dict()}


@router.get("/contabilidad/estado-resultados")
async def estado_resultados(
    empresa_id: int, desde: date, hasta: date,
    centro_costo_id: Optional[int] = None,
    comparar: Comparar = "anio_anterior",
    nivel: int = 4,
    formato: Formato = "json",
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.ver_reportes),
):
    """Ingresos, costos, gastos y utilidades del período por secciones del PUC
    (41, 6-7, 51, 52, 42, 53, 54), con comparativo, % vertical sobre los
    ingresos operacionales y vista resumida o detallada.

    Nunca incluye el asiento de cierre anual: si no, el resultado de un año
    cerrado sería cero. Conserva los campos de antes (`ingresos`, `costos`,
    `gastos`, sus totales y márgenes)."""
    if desde > hasta:
        raise HTTPException(422, "La fecha inicial es posterior a la final.")
    datos = await erp_reportes.estado_resultados(
        db, empresa_id, desde, hasta, centro_costo_id, comparar, _nivel(nivel),
        await _nombre_centro(db, centro_costo_id))
    if formato != "json":
        return erp_exportar.respuesta(datos["tabla"], formato, f"estado_resultados_{desde}_{hasta}")
    sec = {x["clave"]: x for x in datos["secciones"]}
    ingresos = sec["ingresos_operacionales"]["cuentas"] + sec["ingresos_no_operacionales"]["cuentas"]
    gastos = [c for k in ("gastos_administracion", "gastos_ventas", "gastos_no_operacionales", "impuesto_renta")
              for c in sec[k]["cuentas"]]
    total_ing = sum(c["valor"] for c in ingresos)
    total_costos = sec["costos"]["total"]
    ing_op = sec["ingresos_operacionales"]["total"]
    return {
        **datos, "tabla": datos["tabla"].dict(),
        "ingresos": ingresos, "total_ingresos": total_ing,
        "costos": sec["costos"]["cuentas"], "total_costos": total_costos,
        "gastos": gastos, "total_gastos": sum(c["valor"] for c in gastos),
        "margen_bruto": datos["utilidad_bruta"] / ing_op * 100 if ing_op else 0.0,
        "margen_operacional": datos["utilidad_operacional"] / ing_op * 100 if ing_op else 0.0,
    }


# ═══ EVENTOS Y AUDITORÍA ══════════════════════════════════════════════════════

@router.get("/contabilidad/eventos")
async def listar_eventos(
    empresa_id: int, estado: Optional[str] = None,
    limite: int = Query(200, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.ver_contabilidad),
):
    """Los hechos económicos venidos de otros módulos y su contabilización.

    Los FALLIDOS son los que hay que mirar: cada uno trae el motivo, que casi
    siempre es una regla contable sin configurar.
    """
    consulta = select(ERPEventoContable).where(
        ERPEventoContable.empresa_id == empresa_id)
    if estado:
        consulta = consulta.where(ERPEventoContable.estado == estado.upper())
    r = await db.execute(consulta.order_by(
        ERPEventoContable.fecha.desc(), ERPEventoContable.id.desc()).limit(limite))
    return [
        {"id": e.id, "modulo": e.modulo, "evento": e.evento,
         "documento_tipo": e.documento_tipo, "documento_id": e.documento_id,
         "documento_numero": e.documento_numero, "fecha": e.fecha,
         "importes": e.importes, "estado": e.estado,
         "comprobante_id": e.comprobante_id, "error": e.error,
         "intentos": e.intentos}
        for e in r.scalars().all()
    ]


@router.post("/contabilidad/eventos/{evento_id}/contabilizar")
async def contabilizar_evento(
    evento_id: int,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.contabilizar),
):
    """Vuelve a intentar contabilizar un evento que falló."""
    comp = await erp_motor.contabilizar_evento(db, evento_id, _quien(usuario))
    ev = await db.get(ERPEventoContable, evento_id)
    await db.commit()
    if comp is None:
        raise HTTPException(422, {"contabilidad": ev.error if ev else "No se pudo."})
    return {"comprobante_id": comp.id, "numero": comp.numero}


class AnulacionEntrada(BaseModel):
    motivo: str = Field(min_length=3)


@router.post("/contabilidad/comprobantes/{comprobante_id}/anular")
async def anular_comprobante(
    comprobante_id: int, data: AnulacionEntrada, request: Request,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.anular),
):
    """Anula un comprobante creando su contrario.

    No se borra ni se edita: borrarlo dejaría un hueco en el consecutivo y haría
    imposible explicar por qué el libro de un mes cambió.
    """
    reverso = await erp_motor.reversar(db, comprobante_id, _quien(usuario),
                                        data.motivo)
    await db.commit()
    return {"anulado": comprobante_id, "reverso_id": reverso.id,
            "reverso_numero": reverso.numero}


@router.get("/auditoria")
async def listar_auditoria(
    empresa_id: int,
    entidad: Optional[str] = None, entidad_id: Optional[int] = None,
    limite: int = Query(200, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.ver_contabilidad),
):
    """Quién hizo qué. Responde las cinco preguntas de una revisión."""
    consulta = select(ERPAuditoria).where(ERPAuditoria.empresa_id == empresa_id)
    if entidad:
        consulta = consulta.where(ERPAuditoria.entidad == entidad)
    if entidad_id:
        consulta = consulta.where(ERPAuditoria.entidad_id == entidad_id)
    r = await db.execute(consulta.order_by(ERPAuditoria.created_at.desc()).limit(limite))

    def _leer(texto):
        """El detalle vuelve a ser un objeto. La columna es de texto porque ya
        existía así; convertir la tabla a jsonb obligaría a reescribir lo que ya
        está guardado, y el histórico de auditoría es justo lo que no se toca."""
        if not texto:
            return None
        try:
            return json.loads(texto)
        except (TypeError, ValueError):
            return {"texto": texto}

    return [
        {"id": a.id, "entidad": a.entidad, "entidad_id": a.entidad_id,
         "accion": a.accion, "usuario": a.usuario, "creado": a.created_at,
         "antes": _leer(a.datos_antes), "despues": _leer(a.datos_despues),
         "motivo": a.observaciones, "ip": a.ip,
         "documento_origen": a.documento_origen}
        for a in r.scalars().all()
    ]


# ═══ PARAMETRIZACIÓN INICIAL ══════════════════════════════════════════════════

@router.post("/contabilidad/sembrar")
async def sembrar(
    empresa_id: int,
    nivel: str = Query("operativo", pattern="^(operativo|completo)$"),
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.parametrizar),
):
    """Deja una empresa lista para contabilizar: PUC, reglas y tarifas.

    Es idempotente: sobre una empresa que ya tiene cuentas completa lo que falte
    sin pisar lo que alguien haya cambiado.
    """
    empresa = await db.get(ERPEmpresa, empresa_id)
    if empresa is None:
        raise HTTPException(404, "Esa empresa no existe.")

    resultado = await erp_semilla.sembrar_empresa(db, empresa_id, nivel)
    resultado["parametros"] = await erp_semilla.sembrar_parametros(db)

    await erp_motor.auditar(
        db, empresa_id=empresa_id, entidad="empresa", entidad_id=empresa_id,
        accion="SEMBRAR", usuario=_quien(usuario), despues=resultado)
    await db.commit()
    return resultado



# ═══ CATÁLOGO: IMPORTAR Y EXPORTAR ════════════════════════════════════════════

@router.post("/contabilidad/catalogo/importar")
async def importar_catalogo(
    empresa_id: int,
    modo: str = Query("previa", pattern="^(previa|aplicar)$"),
    archivo: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.parametrizar),
):
    """Importa cuentas desde CSV o XLSX.

    `previa` dice qué haría cada fila y no escribe nada. `aplicar` repite la
    validación y aplica todo o nada: con un solo error responde 422 con la misma
    lista de errores y no toca el plan.
    """
    filas = erp_catalogo.leer_archivo(archivo.filename or "", await archivo.read())
    if not filas:
        raise HTTPException(422, "El archivo no tiene filas. La primera fila debe ser el "
                                 "encabezado, con al menos las columnas codigo y nombre.")
    if modo == "previa":
        return await erp_catalogo.previa_importacion(db, empresa_id, filas)
    resultado = await erp_catalogo.aplicar_importacion(db, empresa_id, filas)
    if not resultado["aplicado"]:
        await db.rollback()
        raise HTTPException(422, resultado)
    await erp_motor.auditar(
        db, empresa_id=empresa_id, entidad="empresa", entidad_id=empresa_id,
        accion="IMPORTAR_CATALOGO", usuario=_quien(usuario),
        despues={"archivo": archivo.filename, "crear": resultado["crear"],
                 "actualizar": resultado["actualizar"]})
    await db.commit()
    return resultado


@router.get("/contabilidad/catalogo/exportar")
async def exportar_catalogo(
    empresa_id: int,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.ver_reportes),
):
    """El plan de cuentas en XLSX, listo para editar y volver a importar."""
    contenido = await erp_catalogo.exportar_catalogo(db, empresa_id)
    return Response(
        contenido,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="plan_de_cuentas_{empresa_id}.xlsx"'})



# ═══ SALDOS INICIALES ═════════════════════════════════════════════════════════

class LineaSaldoInicial(BaseModel):
    cuenta_id: Optional[int] = None
    cuenta_codigo: Optional[str] = None
    tercero_id: Optional[int] = None
    tercero_identificacion: Optional[str] = None
    centro_costo_id: Optional[int] = None
    centro_costo_codigo: Optional[str] = None
    debito: Decimal = Decimal("0")
    credito: Decimal = Decimal("0")


class CargaSaldos(BaseModel):
    empresa_id: int
    fecha_corte: date
    lineas: List[LineaSaldoInicial]


async def _cargar_saldos(db, empresa_id, fecha_corte, lineas, modo, usuario):
    if modo == "previa":
        return await erp_catalogo.previa_saldos(db, empresa_id, fecha_corte, lineas)
    resultado = await erp_catalogo.aplicar_saldos(db, empresa_id, fecha_corte, lineas,
                                                  _quien(usuario))
    if not resultado["aplicado"]:
        await db.rollback()
        raise HTTPException(422, resultado)
    await db.commit()
    return resultado


@router.post("/contabilidad/saldos-iniciales")
async def cargar_saldos_iniciales(
    data: CargaSaldos,
    modo: str = Query("previa", pattern="^(previa|aplicar)$"),
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.parametrizar),
):
    """Saldos de apertura a una fecha de corte. `previa` valida y muestra la
    diferencia; `aplicar` crea el comprobante SI y cierra el período del corte.
    Si ya había una carga y no se ha operado después del corte, la reemplaza."""
    return await _cargar_saldos(db, data.empresa_id, data.fecha_corte,
                                [l.model_dump() for l in data.lineas], modo, usuario)


@router.post("/contabilidad/saldos-iniciales/archivo")
async def cargar_saldos_iniciales_archivo(
    empresa_id: int, fecha_corte: date,
    modo: str = Query("previa", pattern="^(previa|aplicar)$"),
    archivo: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.parametrizar),
):
    """Lo mismo desde un CSV o XLSX con columnas cuenta, tercero (identificación),
    centro_costo (código), debito y credito."""
    filas = erp_catalogo.leer_archivo(archivo.filename or "", await archivo.read())
    return await _cargar_saldos(db, empresa_id, fecha_corte,
                                erp_catalogo.lineas_de_archivo(filas), modo, usuario)


@router.get("/contabilidad/saldos-iniciales")
async def ver_saldos_iniciales(
    empresa_id: int, db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.ver_reportes),
):
    """La carga vigente, con sus líneas; vacío si la empresa no ha cargado."""
    comp = await erp_catalogo.saldo_inicial_vigente(db, empresa_id)
    if comp is None:
        return {"comprobante": None, "lineas": []}
    lineas = (await db.execute(select(ERPComprobanteLinea).where(
        ERPComprobanteLinea.comprobante_id == comp.id))).scalars().all()
    cuentas = {c.id: c for c in (await db.execute(select(ERPPlanCuenta).where(
        ERPPlanCuenta.id.in_({l.cuenta_id for l in lineas})))).scalars().all()}
    terceros = await _terceros_de(db, {l.tercero_id for l in lineas})
    return {
        "comprobante": {"id": comp.id, "numero": comp.numero, "fecha_corte": comp.fecha,
                        "total_debito": float(comp.total_debito),
                        "total_credito": float(comp.total_credito)},
        "lineas": [{"cuenta": cuentas[l.cuenta_id].codigo, "nombre": cuentas[l.cuenta_id].nombre,
                    **_tercero_de_linea(l, terceros), "centro_costo_id": l.centro_costo_id,
                    "debito": float(l.debito), "credito": float(l.credito)} for l in lineas],
    }



# ═══ CUENTAS POR ÍTEM ═════════════════════════════════════════════════════════

class CuentaItemEntrada(BaseModel):
    empresa_id: int
    modulo: str = Field(min_length=1, max_length=20)
    referencia: str = Field(min_length=1, max_length=100)
    descripcion: Optional[str] = None
    cuenta_ingreso_id: Optional[int] = None
    cuenta_inventario_id: Optional[int] = None
    cuenta_costo_id: Optional[int] = None
    cuenta_devolucion_id: Optional[int] = None


_COLUMNAS_ITEM = ("cuenta_ingreso_id", "cuenta_inventario_id", "cuenta_costo_id",
                  "cuenta_devolucion_id")


def _fila_item(f: ERPCuentaItem) -> dict:
    return {"id": f.id, "empresa_id": f.empresa_id, "modulo": f.modulo,
            "referencia": f.referencia, "item_ref": f"{f.modulo}:{f.referencia}",
            "descripcion": f.descripcion, **{c: getattr(f, c) for c in _COLUMNAS_ITEM}}


@router.get("/contabilidad/cuentas-item")
async def listar_cuentas_item(
    empresa_id: int, db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.ver_reportes),
):
    filas = (await db.execute(select(ERPCuentaItem).where(
        ERPCuentaItem.empresa_id == empresa_id).order_by(
        ERPCuentaItem.modulo, ERPCuentaItem.referencia))).scalars().all()
    return [_fila_item(f) for f in filas]


@router.put("/contabilidad/cuentas-item")
async def guardar_cuentas_item(
    data: CuentaItemEntrada, db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.parametrizar),
):
    """Crea o reemplaza las cuentas de una referencia («WMS:LLANTA-295»)."""
    modulo = data.modulo.strip().upper()
    for columna in _COLUMNAS_ITEM:
        cuenta_id = getattr(data, columna)
        if not cuenta_id:
            continue
        c = await db.get(ERPPlanCuenta, cuenta_id)
        if c is None or (c.empresa_id is not None and c.empresa_id != data.empresa_id):
            raise HTTPException(422, f"La cuenta de {columna} no existe en la empresa.")
        if c.acepta_movimientos is False:
            raise HTTPException(422, f"La cuenta {c.codigo} es agrupadora: elija una subcuenta.")
    fila = (await db.execute(select(ERPCuentaItem).where(
        ERPCuentaItem.empresa_id == data.empresa_id, ERPCuentaItem.modulo == modulo,
        ERPCuentaItem.referencia == data.referencia.strip()))).scalar_one_or_none()
    antes = _fila_item(fila) if fila else None
    if fila is None:
        fila = ERPCuentaItem(empresa_id=data.empresa_id, modulo=modulo,
                             referencia=data.referencia.strip())
        db.add(fila)
    fila.descripcion = data.descripcion
    for columna in _COLUMNAS_ITEM:
        setattr(fila, columna, getattr(data, columna))
    await db.flush()
    await erp_motor.auditar(
        db, empresa_id=data.empresa_id, entidad="cuenta_item", entidad_id=fila.id,
        accion="GUARDAR", usuario=_quien(usuario), antes=antes, despues=_fila_item(fila))
    await db.commit()
    return _fila_item(fila)


@router.delete("/contabilidad/cuentas-item/{item_id}", status_code=204)
async def borrar_cuentas_item(
    item_id: int, db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.parametrizar),
):
    fila = await db.get(ERPCuentaItem, item_id)
    if fila is None:
        raise HTTPException(404, "No existe esa configuración.")
    await erp_motor.auditar(
        db, empresa_id=fila.empresa_id, entidad="cuenta_item", entidad_id=fila.id,
        accion="BORRAR", usuario=_quien(usuario), antes=_fila_item(fila))
    await db.delete(fila)
    await db.commit()



# ═══ RECONTABILIZAR ═══════════════════════════════════════════════════════════

class Recontabilizar(BaseModel):
    empresa_id: int
    desde: date


@router.post("/contabilidad/recontabilizar")
async def recontabilizar(
    data: Recontabilizar,
    modo: str = Query("previa", pattern="^(previa|aplicar)$"),
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.parametrizar),
):
    """Vuelve a resolver las cuentas de los asientos automáticos desde `desde`.

    Para usar después de cambiar la parametrización, las cuentas propias de un
    tercero o de un ítem, o la vigencia de la jerarquía. Solo períodos abiertos;
    los importes no cambian. `previa` lista lo que cambiaría.
    """
    resultado = await erp_motor.recontabilizar(
        db, data.empresa_id, data.desde, aplicar=modo == "aplicar",
        usuario=_quien(usuario), commit_por_lote=modo == "aplicar")
    if modo == "aplicar":
        await db.commit()
    return resultado
