"""
ERP · Gastos · Pagos (comprobantes de egreso) y anticipos a proveedores.

Solo traduce HTTP a `core/erp_egresos.py`, donde viven las reglas. Cuelga del
prefijo /erp, así que lo cobra y lo protege el mismo módulo `erp`.

Dos routers:
  * `router` → /erp/gastos/pagos: listado, detalle, registro, anulación,
    comentarios y PDF del egreso, más el apoyo del formulario.
  * `router_cxp` → /erp/cxp/facturas/{id}: detalle de la factura de proveedor
    con sus pagos, y aplicar o desaplicar anticipos.
"""
from datetime import date, datetime
from decimal import Decimal
from typing import Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import erp_egresos, erp_permisos, erp_recibos, erp_ventas
from app.core.database import get_db
from app.core.paginacion import pagina
from app.infrastructure.models.erp import (
    ERPBanco, ERPCentroCosto, ERPComprobante, ERPCuentaBancaria, ERPFacturaProveedor,
    ERPPlanCuenta, ERPPago,
)
from app.infrastructure.models.erp_egresos import (
    ERPComprobanteEgreso, ERPEgresoComentario, ERPEgresoLinea, ERPEgresoRetencion,
)
from app.infrastructure.models.erp_nucleo import ERPTercero
from app.infrastructure.models.usuario import Usuario  # noqa: F401

router = APIRouter(prefix="/erp/gastos/pagos", tags=["ERP · Gastos"])
router_cxp = APIRouter(prefix="/erp/cxp/facturas", tags=["ERP · Gastos"])

TOPE_LISTA, TOPE_MAXIMO = 50, 500


def quien(usuario: Usuario) -> str:
    return getattr(usuario, "nombre", None) or getattr(usuario, "username", None) or "sistema"


async def _guardar(db: AsyncSession, operacion):
    """Ejecuta y confirma. Un rechazo deshace todo, consecutivo incluido."""
    try:
        resultado = await operacion
        await db.commit()
    except HTTPException:
        await db.rollback()
        raise
    return resultado


def _estado(valor) -> str:
    return valor.value if hasattr(valor, "value") else str(valor)


# ─── Esquemas de respuesta ────────────────────────────────────────────────────

class EgresoFila(BaseModel):
    id: int
    numero: str
    tipo_egreso: str
    tercero_id: Optional[int] = None
    proveedor_nombre: str
    proveedor_nit: Optional[str] = None
    detalle: str
    fecha: date
    cuenta_bancaria_id: Optional[int] = None
    cuenta_bancaria: Optional[str] = None
    estado: str
    moneda: str
    valor_bruto: Decimal
    valor_neto: Decimal
    saldo_por_aplicar: Decimal
    historico: bool = False


class FacturaPagada(BaseModel):
    pago_id: int
    factura_id: int
    factura_numero: str
    factura_fecha: Optional[date] = None
    monto: Decimal
    estado: str
    # Las retenciones de la factura antigua son un solo total: el egreso solo
    # las muestra, no las practica.
    retenciones_factura: Decimal = Decimal(0)


class LineaCuentaResp(BaseModel):
    cuenta_id: int
    cuenta_codigo: str
    cuenta_nombre: str
    descripcion: Optional[str] = None
    cantidad: Decimal
    valor_unitario: Decimal
    impuesto_id: Optional[int] = None
    valor_impuesto: Decimal
    subtotal: Decimal
    centro_costo_id: Optional[int] = None


class RetencionResp(BaseModel):
    tipo: str
    nombre: str
    concepto: Optional[str] = None
    base: Decimal
    porcentaje: Decimal
    valor: Decimal
    editada: bool
    asumida: bool


class AplicacionResp(BaseModel):
    pago_id: int
    factura_id: int
    factura_numero: str
    fecha: date
    monto: Decimal
    estado: str


class ComentarioResp(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    usuario: Optional[str] = None
    texto: str
    created_at: datetime


class EgresoDetalle(EgresoFila):
    forma_pago: Optional[str] = None
    medio_pago: Optional[str] = None
    centro_costo_id: Optional[int] = None
    centro_costo: Optional[str] = None
    referencia: Optional[str] = None
    notas_adicionales: Optional[str] = None
    total_retenciones: Decimal
    total_asumidas: Decimal
    comprobante_id: Optional[int] = None
    comprobante_numero: Optional[str] = None
    creado_por: Optional[str] = None
    created_at: Optional[datetime] = None
    anulado_motivo: Optional[str] = None
    anulado_por: Optional[str] = None
    anulado_en: Optional[datetime] = None
    facturas: List[FacturaPagada] = []
    lineas: List[LineaCuentaResp] = []
    retenciones: List[RetencionResp] = []
    aplicaciones: List[AplicacionResp] = []
    comentarios: List[ComentarioResp] = []
    advertencias: List[str] = []


# ─── Armado de respuestas ─────────────────────────────────────────────────────

async def _nombres_cuentas(db: AsyncSession, ids) -> Dict[int, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    filas = (await db.execute(select(ERPCuentaBancaria, ERPBanco).join(
        ERPBanco, ERPBanco.id == ERPCuentaBancaria.banco_id, isouter=True).where(
        ERPCuentaBancaria.id.in_(ids)))).all()
    return {c.id: " ".join(x for x in ((b.nombre if b else ""), c.numero) if x) for c, b in filas}


async def _detalles(db: AsyncSession, egresos) -> Dict[int, str]:
    """El texto breve de la columna «Detalles»: las facturas pagadas,
    «Anticipo» o las cuentas del pago."""
    ids = [e.id for e in egresos]
    if not ids:
        return {}
    facturas: Dict[int, List[str]] = {}
    for eid, numero in (await db.execute(select(ERPPago.egreso_id, ERPFacturaProveedor.numero_proveedor)
                                         .join(ERPFacturaProveedor,
                                               ERPFacturaProveedor.id == ERPPago.factura_proveedor_id)
                                         .where(ERPPago.egreso_id.in_(ids), ERPPago.origen == "EGRESO")
                                         .order_by(ERPPago.id))).all():
        facturas.setdefault(eid, []).append(numero)
    cuentas: Dict[int, List[str]] = {}
    for eid, codigo, nombre in (await db.execute(select(
            ERPEgresoLinea.egreso_id, ERPPlanCuenta.codigo, ERPPlanCuenta.nombre).join(
            ERPPlanCuenta, ERPPlanCuenta.id == ERPEgresoLinea.cuenta_id).where(
            ERPEgresoLinea.egreso_id.in_(ids)).order_by(ERPEgresoLinea.id))).all():
        cuentas.setdefault(eid, []).append(f"{codigo} {nombre}")
    salida = {}
    for e in egresos:
        if e.tipo_egreso == "ANTICIPO":
            salida[e.id] = "Anticipo"
        elif e.tipo_egreso == "CUENTAS":
            salida[e.id] = ", ".join(cuentas.get(e.id, [])) or "Pago a cuentas contables"
        else:
            numeros = facturas.get(e.id, [])
            salida[e.id] = (("Facturas " if len(numeros) > 1 else "Factura ") + ", ".join(numeros)
                            if numeros else "")
    return salida


def _fila(e: ERPComprobanteEgreso, detalle: str, cuenta: Optional[str]) -> dict:
    return dict(id=e.id, numero=e.numero, tipo_egreso=e.tipo_egreso, tercero_id=e.tercero_id,
                proveedor_nombre=e.proveedor_nombre, proveedor_nit=e.proveedor_nit, detalle=detalle,
                fecha=e.fecha, cuenta_bancaria_id=e.cuenta_bancaria_id, cuenta_bancaria=cuenta,
                estado=e.estado, moneda=e.moneda, valor_bruto=e.valor_bruto, valor_neto=e.valor_neto,
                saldo_por_aplicar=e.saldo_por_aplicar, historico=bool(e.historico))


async def detalle_de(db: AsyncSession, egr: ERPComprobanteEgreso) -> EgresoDetalle:
    cuentas = await _nombres_cuentas(db, [egr.cuenta_bancaria_id])
    detalles = await _detalles(db, [egr])
    pagos = (await db.execute(select(ERPPago, ERPFacturaProveedor).join(
        ERPFacturaProveedor, ERPFacturaProveedor.id == ERPPago.factura_proveedor_id).where(
        ERPPago.egreso_id == egr.id).order_by(ERPPago.id))).all()
    lineas = (await db.execute(select(ERPEgresoLinea, ERPPlanCuenta).join(
        ERPPlanCuenta, ERPPlanCuenta.id == ERPEgresoLinea.cuenta_id).where(
        ERPEgresoLinea.egreso_id == egr.id).order_by(ERPEgresoLinea.id))).all()
    rets = (await db.execute(select(ERPEgresoRetencion).where(
        ERPEgresoRetencion.egreso_id == egr.id).order_by(ERPEgresoRetencion.id))).scalars().all()
    coms = (await db.execute(select(ERPEgresoComentario).where(
        ERPEgresoComentario.egreso_id == egr.id).order_by(ERPEgresoComentario.id))).scalars().all()
    comp = await db.get(ERPComprobante, egr.comprobante_id) if egr.comprobante_id else None
    cc = await db.get(ERPCentroCosto, egr.centro_costo_id) if egr.centro_costo_id else None

    return EgresoDetalle(
        **_fila(egr, detalles.get(egr.id, ""), cuentas.get(egr.cuenta_bancaria_id)),
        forma_pago=egr.forma_pago, medio_pago=egr.medio_pago, centro_costo_id=egr.centro_costo_id,
        centro_costo=f"{cc.codigo} {cc.nombre}" if cc else None, referencia=egr.referencia,
        notas_adicionales=egr.notas_adicionales, total_retenciones=egr.total_retenciones,
        total_asumidas=egr.total_asumidas or 0,
        comprobante_id=egr.comprobante_id, comprobante_numero=comp.numero if comp else None,
        creado_por=egr.creado_por, created_at=egr.created_at, anulado_motivo=egr.anulado_motivo,
        anulado_por=egr.anulado_por, anulado_en=egr.anulado_en,
        facturas=[FacturaPagada(pago_id=p.id, factura_id=f.id, factura_numero=f.numero_proveedor,
                                factura_fecha=f.fecha, monto=p.monto, estado=_estado(p.estado),
                                retenciones_factura=f.retenciones or 0)
                  for p, f in pagos if p.origen == "EGRESO"],
        aplicaciones=[AplicacionResp(pago_id=p.id, factura_id=f.id, factura_numero=f.numero_proveedor,
                                     fecha=p.fecha, monto=p.monto, estado=_estado(p.estado))
                      for p, f in pagos if p.origen == "ANTICIPO"],
        lineas=[LineaCuentaResp(cuenta_id=c.id, cuenta_codigo=c.codigo, cuenta_nombre=c.nombre,
                                descripcion=l.descripcion, cantidad=l.cantidad,
                                valor_unitario=l.valor_unitario, impuesto_id=l.impuesto_id,
                                valor_impuesto=l.valor_impuesto, subtotal=l.subtotal,
                                centro_costo_id=l.centro_costo_id) for l, c in lineas],
        retenciones=[RetencionResp(tipo=r.tipo, nombre=erp_egresos.NOMBRE_RETENCION.get(r.tipo, r.tipo),
                                   concepto=r.concepto, base=r.base, porcentaje=r.porcentaje,
                                   valor=r.valor, editada=r.editada, asumida=bool(r.asumida))
                     for r in rets],
        comentarios=[ComentarioResp.model_validate(c) for c in coms],
        advertencias=list(getattr(egr, "advertencias", None) or []))


async def _egreso(db: AsyncSession, egreso_id: int) -> ERPComprobanteEgreso:
    egr = await db.get(ERPComprobanteEgreso, egreso_id)
    if egr is None:
        raise HTTPException(404, "Ese egreso no existe.")
    return egr


# ─── Apoyo del formulario ─────────────────────────────────────────────────────
# Van antes de `/{egreso_id}` para que la ruta con parámetro no las capture.

@router.get("/permisos")
async def mis_permisos(db: AsyncSession = Depends(get_db),
                       usuario: Usuario = Depends(erp_permisos.ver_pagos)):
    """Qué botones mostrar: «+ Nuevo pago» y «Anular». Es solo para la
    pantalla; cada acción vuelve a exigir su permiso en el servidor."""
    from app.core import erp_impuestos
    asumidas = await erp_impuestos.asumidas_habilitadas(db)
    if erp_permisos._es_administrador(usuario):
        return {"registrar": True, "anular": True, "asumidas": asumidas}
    p = await erp_permisos.permisos_de(db, usuario)
    return {"registrar": bool(p.get("fin_pagos")), "anular": bool(p.get("fin_anular")),
            "asumidas": asumidas}


class TerceroResp(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    tipo_identificacion: str
    numero_identificacion: str
    digito_verificacion: Optional[str] = None
    razon_social: str


@router.get("/proveedores", response_model=List[TerceroResp])
async def buscar_proveedores(buscar: str = "", empresa_id: Optional[int] = None,
                             db: AsyncSession = Depends(get_db),
                             usuario: Usuario = Depends(erp_permisos.ver_pagos)):
    """Terceros activos de la empresa por identificación o nombre (máximo 20).
    Los marcados como proveedor van primero."""
    emp = await erp_ventas.empresa_de(db, empresa_id)
    q = select(ERPTercero).where(ERPTercero.empresa_id == emp.id, ERPTercero.activo.is_(True))
    texto = buscar.strip()
    if texto:
        aguja = f"%{texto}%"
        numero = erp_recibos.identificacion_normalizada(texto)
        q = q.where(or_(ERPTercero.razon_social.ilike(aguja),
                        ERPTercero.numero_identificacion.ilike(f"%{numero or texto}%")))
    return (await db.execute(q.order_by(ERPTercero.es_proveedor.desc(), ERPTercero.razon_social)
                             .limit(20))).scalars().all()


class FacturaPorPagar(BaseModel):
    id: int
    numero: str
    fecha: date
    fecha_vencimiento: date
    total: Decimal
    retenciones: Decimal
    neto_pagar: Decimal
    saldo: Decimal
    moneda: str
    vencida: bool


@router.get("/facturas-por-pagar", response_model=List[FacturaPorPagar])
async def facturas_por_pagar(tercero_id: int, moneda: str = "COP",
                             db: AsyncSession = Depends(get_db),
                             usuario: Usuario = Depends(erp_permisos.ver_pagos)):
    """Las facturas pendientes del proveedor, para la tabla «Facturas por pagar»."""
    t = await db.get(ERPTercero, tercero_id)
    if t is None:
        raise HTTPException(404, "Ese proveedor no existe.")
    hoy = date.today()
    return [FacturaPorPagar(
        id=f.id, numero=f.numero_proveedor, fecha=f.fecha, fecha_vencimiento=f.fecha_vencimiento,
        total=f.total, retenciones=f.retenciones or 0, neto_pagar=f.neto_pagar, saldo=f.saldo,
        moneda=f.moneda or "COP", vencida=bool(f.fecha_vencimiento and f.fecha_vencimiento < hoy))
        for f in await erp_egresos.facturas_por_pagar(db, t.empresa_id, t, moneda.upper())]


@router.get("/saldo-por-legalizar")
async def saldo_por_legalizar(tercero_id: int, db: AsyncSession = Depends(get_db),
                              usuario: Usuario = Depends(erp_permisos.ver_pagos)):
    """Lo entregado al proveedor en anticipos sin aplicar, por moneda."""
    return {m: str(v) for m, v in (await erp_egresos.saldo_por_legalizar(db, tercero_id)).items()}


@router.get("/retenciones/conceptos")
async def conceptos_retencion(empresa_id: Optional[int] = None, db: AsyncSession = Depends(get_db),
                              usuario: Usuario = Depends(erp_permisos.ver_pagos)):
    emp = await erp_ventas.empresa_de(db, empresa_id)
    conceptos = await erp_egresos.conceptos_retencion(db, emp.id)
    return [{"tipo": t, "nombre": erp_egresos.NOMBRE_RETENCION[t], "conceptos": conceptos.get(t, [])}
            for t in erp_egresos.PAPEL_RETENCION]


@router.get("/retenciones/sugerida")
async def retencion_sugerida(tipo: Literal["RETEFUENTE", "RETEIVA", "RETEICA"], base: Decimal,
                             tercero_id: Optional[int] = None, concepto: Optional[str] = None,
                             fecha: Optional[date] = None, db: AsyncSession = Depends(get_db),
                             usuario: Usuario = Depends(erp_permisos.ver_pagos)):
    """El porcentaje y el valor que sugiere la configuración fiscal, con el
    porqué (base mínima, autorretenedor, exento)."""
    t = await db.get(ERPTercero, tercero_id) if tercero_id else None
    emp = await erp_ventas.empresa_de(db, t.empresa_id if t else None)
    r = await erp_egresos.sugerir_retencion(db, emp.id, t, tipo, concepto, base, fecha or date.today())
    return {"porcentaje": str(r["porcentaje"]), "valor": str(r["valor"]), "motivo": r["motivo"]}


@router.get("/cuentas-contables")
async def cuentas_contables(buscar: str = "", empresa_id: Optional[int] = None,
                            db: AsyncSession = Depends(get_db),
                            usuario: Usuario = Depends(erp_permisos.ver_pagos)):
    """Cuentas de movimiento del plan de cuentas para «Pago a cuentas
    contables» (máximo 50). Las agrupadoras no aparecen porque no reciben
    movimiento."""
    emp = await erp_ventas.empresa_de(db, empresa_id)
    q = select(ERPPlanCuenta).where(
        or_(ERPPlanCuenta.empresa_id == emp.id, ERPPlanCuenta.empresa_id.is_(None)),
        ERPPlanCuenta.acepta_movimientos.is_(True), ERPPlanCuenta.activo.is_(True))
    if buscar.strip():
        aguja = f"%{buscar.strip()}%"
        q = q.where(or_(ERPPlanCuenta.codigo.ilike(aguja), ERPPlanCuenta.nombre.ilike(aguja)))
    filas = (await db.execute(q.order_by(ERPPlanCuenta.codigo).limit(50))).scalars().all()
    return [{"id": c.id, "codigo": c.codigo, "nombre": c.nombre} for c in filas]


# ─── Listado ──────────────────────────────────────────────────────────────────

@router.get("", response_model=List[EgresoFila])
async def listar(
    respuesta: Response,
    identificacion: Optional[str] = None,
    proveedor: Optional[str] = None,
    desde: Optional[date] = None,
    hasta: Optional[date] = None,
    cuenta_bancaria_id: Optional[int] = None,
    estado: Optional[Literal["APLICADO", "POR_APLICAR", "ANULADO"]] = None,
    tipo_egreso: Optional[Literal["PAGO_FACTURA", "ANTICIPO", "CUENTAS"]] = None,
    monto_min: Optional[Decimal] = None,
    monto_max: Optional[Decimal] = None,
    limite: int = Query(TOPE_LISTA, ge=1, le=TOPE_MAXIMO),
    desplazamiento: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(erp_permisos.ver_pagos),
):
    """Los comprobantes de egreso, del más reciente al más antiguo, por páginas.

    Todos los filtros se combinan (Y lógico). El total va en `X-Total-Count`.
    El rango de monto es sobre el valor neto (lo que salió del banco).
    """
    q = select(ERPComprobanteEgreso)
    condiciones = []
    if identificacion and identificacion.strip():
        numero = erp_recibos.identificacion_normalizada(identificacion)
        nit = func.regexp_replace(func.coalesce(ERPComprobanteEgreso.proveedor_nit, ""),
                                  "[^0-9A-Za-z]", "", "g")
        condiciones.append(nit.ilike(f"%{numero}%"))
    if proveedor and proveedor.strip():
        condiciones.append(ERPComprobanteEgreso.proveedor_nombre.ilike(f"%{proveedor.strip()}%"))
    if desde:
        condiciones.append(ERPComprobanteEgreso.fecha >= desde)
    if hasta:
        condiciones.append(ERPComprobanteEgreso.fecha <= hasta)
    if cuenta_bancaria_id:
        condiciones.append(ERPComprobanteEgreso.cuenta_bancaria_id == cuenta_bancaria_id)
    if estado:
        condiciones.append(ERPComprobanteEgreso.estado == estado)
    if tipo_egreso:
        condiciones.append(ERPComprobanteEgreso.tipo_egreso == tipo_egreso)
    if monto_min is not None:
        condiciones.append(ERPComprobanteEgreso.valor_neto >= monto_min)
    if monto_max is not None:
        condiciones.append(ERPComprobanteEgreso.valor_neto <= monto_max)
    if condiciones:
        q = q.where(and_(*condiciones))
    q = q.order_by(ERPComprobanteEgreso.fecha.desc(), ERPComprobanteEgreso.numero.desc(),
                   ERPComprobanteEgreso.id.desc())
    egresos = await pagina(db, q, respuesta, limite, desplazamiento)
    cuentas = await _nombres_cuentas(db, [e.cuenta_bancaria_id for e in egresos])
    detalles = await _detalles(db, egresos)
    return [EgresoFila(**_fila(e, detalles.get(e.id, ""), cuentas.get(e.cuenta_bancaria_id)))
            for e in egresos]


# ─── Detalle y acciones ───────────────────────────────────────────────────────

@router.post("", response_model=EgresoDetalle, status_code=201)
async def crear(datos: erp_egresos.EgresoEntrada, db: AsyncSession = Depends(get_db),
                usuario: Usuario = Depends(erp_permisos.registrar_pagos)):
    """«+ Nuevo pago»: pago a facturas, anticipo o pago a cuentas contables.

    Si el egreso deja la cuenta en negativo responde 409 con
    `requiere_confirmacion`; se reenvía con `confirmar_sobregiro: true`.
    """
    egr = await _guardar(db, erp_egresos.crear(db, datos, quien(usuario)))
    advertencias = list(getattr(egr, "advertencias", []) or [])
    det = await detalle_de(db, await _egreso(db, egr.id))
    det.advertencias = advertencias
    return det


@router.get("/{egreso_id}", response_model=EgresoDetalle)
async def ver(egreso_id: int, db: AsyncSession = Depends(get_db),
              usuario: Usuario = Depends(erp_permisos.ver_pagos)):
    return await detalle_de(db, await _egreso(db, egreso_id))


class MotivoEntrada(BaseModel):
    motivo: str = ""


@router.post("/{egreso_id}/anular", response_model=EgresoDetalle)
async def anular(egreso_id: int, datos: MotivoEntrada, db: AsyncSession = Depends(get_db),
                 usuario: Usuario = Depends(erp_permisos.anular)):
    await _guardar(db, erp_egresos.anular(db, egreso_id, datos.motivo, quien(usuario)))
    return await detalle_de(db, await _egreso(db, egreso_id))


class ComentarioEntrada(BaseModel):
    texto: str = ""


@router.post("/{egreso_id}/comentarios", response_model=ComentarioResp, status_code=201)
async def comentar(egreso_id: int, datos: ComentarioEntrada, db: AsyncSession = Depends(get_db),
                   usuario: Usuario = Depends(erp_permisos.registrar_pagos)):
    return ComentarioResp.model_validate(
        await _guardar(db, erp_egresos.comentar(db, egreso_id, datos.texto, quien(usuario))))


@router.get("/{egreso_id}/pdf")
async def descargar_pdf(egreso_id: int, db: AsyncSession = Depends(get_db),
                        usuario: Usuario = Depends(erp_permisos.ver_pagos)):
    from app.core.erp_ventas_pdf import pdf_egreso

    egr = await _egreso(db, egreso_id)
    contenido = pdf_egreso(await detalle_de(db, egr), await erp_ventas.empresa_de(db, egr.empresa_id))
    return Response(content=contenido, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{egr.numero}.pdf"'})


# ─── Factura de proveedor: detalle y anticipos ────────────────────────────────

class PagoDeFactura(BaseModel):
    pago_id: int
    fecha: date
    monto: Decimal
    estado: str
    origen: str
    egreso_id: Optional[int] = None
    egreso_numero: Optional[str] = None
    cuenta_bancaria: Optional[str] = None


class AnticipoDisponible(BaseModel):
    egreso_id: int
    numero: str
    fecha: date
    saldo_por_aplicar: Decimal


class FacturaProveedorDetalle(BaseModel):
    id: int
    empresa_id: Optional[int] = None
    numero_proveedor: str
    proveedor_nombre: str
    proveedor_nit: Optional[str] = None
    tercero_id: Optional[int] = None
    fecha: date
    fecha_vencimiento: date
    subtotal: Decimal
    total_impuestos: Decimal
    retenciones: Decimal
    total: Decimal
    neto_pagar: Decimal
    saldo: Decimal
    moneda: str
    estado: str
    concepto: Optional[str] = None
    pagos: List[PagoDeFactura] = []
    retenciones_anticipo: List[dict] = []
    saldo_por_legalizar: Dict[str, Decimal] = {}
    anticipos_por_aplicar: List[AnticipoDisponible] = []


async def detalle_factura(db: AsyncSession, fp: ERPFacturaProveedor) -> FacturaProveedorDetalle:
    filas = (await db.execute(select(ERPPago, ERPComprobanteEgreso).join(
        ERPComprobanteEgreso, ERPComprobanteEgreso.id == ERPPago.egreso_id, isouter=True).where(
        ERPPago.factura_proveedor_id == fp.id).order_by(ERPPago.fecha, ERPPago.id))).all()
    cuentas = await _nombres_cuentas(db, [p.cuenta_bancaria_id for p, _ in filas])
    tercero = await erp_egresos.tercero_de_factura(db, fp)
    tid = tercero.id if tercero else None
    moneda = fp.moneda or "COP"
    return FacturaProveedorDetalle(
        id=fp.id, empresa_id=fp.empresa_id, numero_proveedor=fp.numero_proveedor,
        proveedor_nombre=fp.proveedor_nombre, proveedor_nit=fp.proveedor_nit, tercero_id=fp.tercero_id,
        fecha=fp.fecha, fecha_vencimiento=fp.fecha_vencimiento, subtotal=fp.subtotal,
        total_impuestos=fp.total_impuestos, retenciones=fp.retenciones, total=fp.total,
        neto_pagar=fp.neto_pagar, saldo=fp.saldo, moneda=moneda, estado=_estado(fp.estado),
        concepto=fp.concepto,
        pagos=[PagoDeFactura(pago_id=p.id, fecha=p.fecha, monto=p.monto, estado=_estado(p.estado),
                             origen=p.origen, egreso_id=p.egreso_id,
                             egreso_numero=e.numero if e else p.numero,
                             cuenta_bancaria=cuentas.get(p.cuenta_bancaria_id)) for p, e in filas],
        retenciones_anticipo=await erp_egresos.retenciones_anticipo(db, fp.id),
        saldo_por_legalizar=await erp_egresos.saldo_por_legalizar(db, tid),
        anticipos_por_aplicar=[AnticipoDisponible(egreso_id=a.id, numero=a.numero, fecha=a.fecha,
                                                  saldo_por_aplicar=a.saldo_por_aplicar)
                               for a in await erp_egresos.anticipos_por_aplicar(db, tid, moneda)])


async def _factura(db: AsyncSession, factura_id: int) -> ERPFacturaProveedor:
    fp = await db.get(ERPFacturaProveedor, factura_id)
    if fp is None or not fp.activo:
        raise HTTPException(404, "Esa factura de proveedor no existe.")
    return fp


@router_cxp.get("/{factura_id}", response_model=FacturaProveedorDetalle)
async def ver_factura(factura_id: int, db: AsyncSession = Depends(get_db),
                      usuario: Usuario = Depends(erp_permisos.ver_pagos)):
    """La factura de proveedor con sus pagos (y el egreso de cada uno), las
    retenciones practicadas en anticipos aplicados y los anticipos que el
    proveedor tiene por legalizar."""
    return await detalle_factura(db, await _factura(db, factura_id))


@router_cxp.post("/{factura_id}/anticipos", response_model=FacturaProveedorDetalle, status_code=201)
async def aplicar_anticipo(factura_id: int, datos: erp_egresos.AplicarAnticipoEntrada,
                           db: AsyncSession = Depends(get_db),
                           usuario: Usuario = Depends(erp_permisos.registrar_pagos)):
    fp = await _factura(db, factura_id)
    await _guardar(db, erp_egresos.aplicar_anticipo(db, fp, datos, quien(usuario)))
    return await detalle_factura(db, await _factura(db, factura_id))


@router_cxp.post("/{factura_id}/anticipos/{pago_id}/desaplicar", response_model=FacturaProveedorDetalle)
async def desaplicar_anticipo(factura_id: int, pago_id: int, datos: MotivoEntrada,
                              db: AsyncSession = Depends(get_db),
                              usuario: Usuario = Depends(erp_permisos.registrar_pagos)):
    fp = await _factura(db, factura_id)
    await _guardar(db, erp_egresos.desaplicar_anticipo(db, fp, pago_id, datos.motivo, quien(usuario)))
    return await detalle_factura(db, await _factura(db, factura_id))
