"""
ERP · Gastos · Facturas de compra, notas de compra y documento soporte.

Solo traduce HTTP a `core/erp_compras.py`, donde viven las reglas. Cuelga del
prefijo /erp, así que lo cobra y lo protege el mismo módulo `erp`.

Routers:
  * `router` → /erp/gastos/facturas-compra
  * `router_ds` → /erp/gastos/documentos-soporte
  * `router_xml` → /erp/gastos/importar-xml (lo agrega `erp_compras_xml`)

Permisos: crear y anular con `fin_cxp`; ver con `fin_cxp` o `fin_contabilidad`.
"""
from datetime import date, datetime
from decimal import Decimal
from typing import Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import erp_compras, erp_permisos, erp_recibos, erp_ventas
from app.core.database import get_db
from app.core.paginacion import pagina
from app.infrastructure.models.erp import (
    ERPCentroCosto, ERPComprobante, ERPFacturaProveedor, ERPPlanCuenta, ERPPago, ERPTipoImpuesto,
    EstadoFactura,
)
from app.infrastructure.models.erp_compras import (
    ERPFacturaProveedorAdjunto, ERPLineaFacturaProveedor, ERPLineaNotaCompra, ERPNotaCompra,
    ERPRetencionFacturaProveedor, ERPRetencionNotaCompra,
)
from app.infrastructure.models.erp_egresos import ERPComprobanteEgreso
from app.infrastructure.models.erp_facturacion import ERPResolucionFacturacion
from app.infrastructure.models.erp_nucleo import ERPTercero
from app.infrastructure.models.usuario import Usuario  # noqa: F401

router = APIRouter(prefix="/erp/gastos/facturas-compra", tags=["ERP · Gastos"])
router_ds = APIRouter(prefix="/erp/gastos/documentos-soporte", tags=["ERP · Gastos"])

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

class FacturaFila(BaseModel):
    id: int
    tipo_documento: str
    numero_proveedor: str
    numero_interno: Optional[str] = None
    tercero_id: Optional[int] = None
    proveedor_nombre: str
    proveedor_nit: Optional[str] = None
    fecha: date
    fecha_vencimiento: date
    moneda: str
    total: Decimal
    neto_pagar: Decimal
    saldo: Decimal
    estado: str
    vencida: bool
    origen: str
    estado_dian: Optional[str] = None


class LineaResp(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    tipo_linea: str
    cuenta_id: Optional[int] = None
    cuenta: Optional[str] = None
    referencia: Optional[str] = None
    bodega: Optional[str] = None
    recepcion_ref: Optional[int] = None
    descripcion: str
    cantidad: Decimal
    precio_unitario: Decimal
    descuento_pct: Decimal
    impuesto_id: Optional[int] = None
    impuesto: Optional[str] = None
    subtotal: Decimal
    valor_impuesto: Decimal
    total: Decimal
    concepto_retencion: Optional[str] = None
    centro_costo_id: Optional[int] = None
    orden_compra_linea_id: Optional[int] = None
    devuelto: Decimal = Decimal(0)


class RetencionResp(BaseModel):
    tipo: str
    nombre: str
    concepto: Optional[str] = None
    base: Decimal
    porcentaje: Decimal
    valor: Decimal
    editada: bool = False
    asumida: bool = False


class NotaResp(BaseModel):
    id: int
    tipo: str
    numero_proveedor: Optional[str] = None
    concepto: str
    motivo: Optional[str] = None
    fecha: date
    subtotal: Decimal
    total_impuestos: Decimal
    total_retenciones: Decimal
    total: Decimal
    valor_neto: Decimal
    valor_aplicado: Decimal
    saldo_a_favor_egreso_id: Optional[int] = None
    estado: str
    estado_dian: Optional[str] = None
    cufe: Optional[str] = None
    comprobante_numero: Optional[str] = None
    anulada_motivo: Optional[str] = None
    lineas: List[dict] = []
    retenciones: List[RetencionResp] = []


class PagoResp(BaseModel):
    pago_id: int
    fecha: date
    monto: Decimal
    estado: str
    origen: str
    egreso_id: Optional[int] = None
    egreso_numero: Optional[str] = None


class AdjuntoResp(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    nombre: str
    tipo_mime: Optional[str] = None
    tamano: Optional[int] = None


class FacturaDetalle(FacturaFila):
    subtotal: Decimal
    total_impuestos: Decimal
    retenciones_total: Decimal
    centro_costo_id: Optional[int] = None
    centro_costo: Optional[str] = None
    orden_compra_id: Optional[int] = None
    concepto: Optional[str] = None
    notas: Optional[str] = None
    cufe: Optional[str] = None
    fecha_recepcion: Optional[date] = None
    comprobante_id: Optional[int] = None
    comprobante_numero: Optional[str] = None
    resolucion: Optional[str] = None
    forma_pago: Optional[str] = None
    medio_pago: Optional[str] = None
    no_obligado_confirmado_por: Optional[str] = None
    anulada_motivo: Optional[str] = None
    anulada_por: Optional[str] = None
    anulada_en: Optional[datetime] = None
    lineas: List[LineaResp] = []
    retenciones: List[RetencionResp] = []
    notas_compra: List[NotaResp] = []
    pagos: List[PagoResp] = []
    adjuntos: List[AdjuntoResp] = []


# ─── Armado de respuestas ─────────────────────────────────────────────────────

def _fila(fp: ERPFacturaProveedor) -> dict:
    hoy = date.today()
    return dict(id=fp.id, tipo_documento=fp.tipo_documento or "FACTURA", numero_proveedor=fp.numero_proveedor,
                numero_interno=fp.numero_interno, tercero_id=fp.tercero_id, proveedor_nombre=fp.proveedor_nombre,
                proveedor_nit=fp.proveedor_nit, fecha=fp.fecha, fecha_vencimiento=fp.fecha_vencimiento,
                moneda=fp.moneda or "COP", total=fp.total, neto_pagar=fp.neto_pagar, saldo=fp.saldo,
                estado=_estado(fp.estado), origen=fp.origen or "MANUAL", estado_dian=fp.estado_dian,
                vencida=bool(fp.saldo and fp.saldo > 0 and fp.fecha_vencimiento < hoy
                             and fp.estado != EstadoFactura.ANULADA))


async def _nombres(db: AsyncSession, modelo, ids, fmt) -> Dict[int, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {x.id: fmt(x) for x in (await db.execute(select(modelo).where(modelo.id.in_(ids)))).scalars()}


def _ret(r) -> RetencionResp:
    return RetencionResp(tipo=r.tipo, nombre=erp_compras.NOMBRE_RETENCION.get(r.tipo, r.tipo), concepto=r.concepto,
                         base=r.base, porcentaje=r.porcentaje, valor=r.valor,
                         editada=bool(getattr(r, "editada", False)), asumida=bool(r.asumida))


async def detalle_de(db: AsyncSession, fp: ERPFacturaProveedor) -> FacturaDetalle:
    lineas = (await db.execute(select(ERPLineaFacturaProveedor).where(
        ERPLineaFacturaProveedor.factura_id == fp.id).order_by(ERPLineaFacturaProveedor.id))).scalars().all()
    cuentas = await _nombres(db, ERPPlanCuenta, [l.cuenta_id for l in lineas], lambda c: f"{c.codigo} {c.nombre}")
    impuestos = await _nombres(db, ERPTipoImpuesto, [l.impuesto_id for l in lineas], lambda t: t.nombre)
    rets = (await db.execute(select(ERPRetencionFacturaProveedor).where(
        ERPRetencionFacturaProveedor.factura_id == fp.id).order_by(ERPRetencionFacturaProveedor.id))).scalars().all()
    notas = (await db.execute(select(ERPNotaCompra).where(ERPNotaCompra.factura_id == fp.id)
                              .order_by(ERPNotaCompra.id))).scalars().all()
    devuelto: Dict[int, Decimal] = {}
    notas_resp = []
    for n in notas:
        ln = (await db.execute(select(ERPLineaNotaCompra).where(ERPLineaNotaCompra.nota_id == n.id)
                               .order_by(ERPLineaNotaCompra.id))).scalars().all()
        rn = (await db.execute(select(ERPRetencionNotaCompra).where(
            ERPRetencionNotaCompra.nota_id == n.id))).scalars().all()
        comp = await db.get(ERPComprobante, n.comprobante_id) if n.comprobante_id else None
        if n.estado == "VIGENTE" and n.tipo in ("CREDITO", "AJUSTE_DS"):
            for l in ln:
                if l.linea_factura_id:
                    devuelto[l.linea_factura_id] = devuelto.get(l.linea_factura_id, Decimal(0)) + Decimal(str(l.cantidad))
        notas_resp.append(NotaResp(
            id=n.id, tipo=n.tipo, numero_proveedor=n.numero_proveedor, concepto=n.concepto, motivo=n.motivo,
            fecha=n.fecha, subtotal=n.subtotal, total_impuestos=n.total_impuestos,
            total_retenciones=n.total_retenciones, total=n.total, valor_neto=n.valor_neto,
            valor_aplicado=n.valor_aplicado, saldo_a_favor_egreso_id=n.saldo_a_favor_egreso_id, estado=n.estado,
            estado_dian=n.estado_dian, cufe=n.cufe, comprobante_numero=comp.numero if comp else None,
            anulada_motivo=n.anulada_motivo,
            lineas=[{"linea_factura_id": l.linea_factura_id, "descripcion": l.descripcion, "cantidad": str(l.cantidad),
                     "precio_unitario": str(l.precio_unitario), "subtotal": str(l.subtotal),
                     "valor_impuesto": str(l.valor_impuesto), "total": str(l.total)} for l in ln],
            retenciones=[_ret(r) for r in rn]))
    pagos = (await db.execute(select(ERPPago, ERPComprobanteEgreso).join(
        ERPComprobanteEgreso, ERPComprobanteEgreso.id == ERPPago.egreso_id, isouter=True).where(
        ERPPago.factura_proveedor_id == fp.id).order_by(ERPPago.fecha, ERPPago.id))).all()
    adjuntos = (await db.execute(select(ERPFacturaProveedorAdjunto).where(
        ERPFacturaProveedorAdjunto.factura_id == fp.id))).scalars().all()
    comp = await db.get(ERPComprobante, fp.comprobante_id) if fp.comprobante_id else None
    cc = await db.get(ERPCentroCosto, fp.centro_costo_id) if fp.centro_costo_id else None
    res = await db.get(ERPResolucionFacturacion, fp.resolucion_id) if fp.resolucion_id else None
    return FacturaDetalle(
        **_fila(fp), subtotal=fp.subtotal, total_impuestos=fp.total_impuestos, retenciones_total=fp.retenciones,
        centro_costo_id=fp.centro_costo_id, centro_costo=f"{cc.codigo} {cc.nombre}" if cc else None,
        orden_compra_id=fp.orden_compra_id, concepto=fp.concepto, notas=fp.notas, cufe=fp.cufe,
        fecha_recepcion=fp.fecha_recepcion, comprobante_id=fp.comprobante_id,
        comprobante_numero=comp.numero if comp else None,
        resolucion=(f"{res.numero_resolucion} del {res.fecha_resolucion.isoformat()} · "
                    f"{res.prefijo}{res.desde}–{res.prefijo}{res.hasta}") if res else None,
        forma_pago=fp.forma_pago, medio_pago=fp.medio_pago,
        no_obligado_confirmado_por=fp.no_obligado_confirmado_por, anulada_motivo=fp.anulada_motivo,
        anulada_por=fp.anulada_por, anulada_en=fp.anulada_en,
        lineas=[LineaResp(**{c: getattr(l, c) for c in LineaResp.model_fields if hasattr(l, c)},
                          cuenta=cuentas.get(l.cuenta_id), impuesto=impuestos.get(l.impuesto_id),
                          devuelto=devuelto.get(l.id, Decimal(0))) for l in lineas],
        retenciones=[_ret(r) for r in rets], notas_compra=notas_resp,
        pagos=[PagoResp(pago_id=p.id, fecha=p.fecha, monto=p.monto, estado=_estado(p.estado), origen=p.origen,
                        egreso_id=p.egreso_id, egreso_numero=e.numero if e else p.numero) for p, e in pagos],
        adjuntos=[AdjuntoResp.model_validate(a) for a in adjuntos])


async def _factura(db: AsyncSession, factura_id: int, tipo: Optional[str] = None) -> ERPFacturaProveedor:
    fp = await db.get(ERPFacturaProveedor, factura_id)
    if fp is None or not fp.activo or (tipo and (fp.tipo_documento or "FACTURA") != tipo):
        raise HTTPException(404, "Ese documento no existe.")
    return fp


async def _listar(db: AsyncSession, respuesta: Response, tipo: str, *, proveedor, identificacion, numero, desde,
                  hasta, estado, vencidas, centro_costo_id, limite, desplazamiento) -> List[FacturaFila]:
    q = select(ERPFacturaProveedor).where(ERPFacturaProveedor.activo.is_(True),
                                          func.coalesce(ERPFacturaProveedor.tipo_documento, "FACTURA") == tipo)
    condiciones = []
    if proveedor and proveedor.strip():
        condiciones.append(ERPFacturaProveedor.proveedor_nombre.ilike(f"%{proveedor.strip()}%"))
    if identificacion and identificacion.strip():
        nit = func.regexp_replace(func.coalesce(ERPFacturaProveedor.proveedor_nit, ""), "[^0-9A-Za-z]", "", "g")
        condiciones.append(nit.ilike(f"%{erp_recibos.identificacion_normalizada(identificacion)}%"))
    if numero and numero.strip():
        condiciones.append(or_(ERPFacturaProveedor.numero_proveedor.ilike(f"%{numero.strip()}%"),
                               ERPFacturaProveedor.numero_interno.ilike(f"%{numero.strip()}%")))
    if desde:
        condiciones.append(ERPFacturaProveedor.fecha >= desde)
    if hasta:
        condiciones.append(ERPFacturaProveedor.fecha <= hasta)
    if estado:
        condiciones.append(ERPFacturaProveedor.estado == EstadoFactura(estado))
    if vencidas:
        condiciones.append(and_(ERPFacturaProveedor.saldo > 0, ERPFacturaProveedor.fecha_vencimiento < date.today(),
                                ERPFacturaProveedor.estado != EstadoFactura.ANULADA))
    if centro_costo_id:
        condiciones.append(ERPFacturaProveedor.centro_costo_id == centro_costo_id)
    if condiciones:
        q = q.where(and_(*condiciones))
    q = q.order_by(ERPFacturaProveedor.fecha.desc(), ERPFacturaProveedor.id.desc())
    return [FacturaFila(**_fila(fp)) for fp in await pagina(db, q, respuesta, limite, desplazamiento)]


EstadoFiltro = Optional[Literal["BORRADOR", "EMITIDA", "PARCIALMENTE_PAGADA", "PAGADA", "VENCIDA", "ANULADA"]]


# ─── Apoyo del formulario ─────────────────────────────────────────────────────

@router.get("/permisos")
async def mis_permisos(db: AsyncSession = Depends(get_db), usuario: Usuario = Depends(erp_permisos.ver_compras)):
    from app.core import erp_impuestos
    asumidas = await erp_impuestos.asumidas_habilitadas(db)
    if erp_permisos._es_administrador(usuario):
        return {"registrar": True, "anular": True, "asumidas": asumidas,
                "recepciones": erp_compras.proveedor_recepciones() is not None}
    p = await erp_permisos.permisos_de(db, usuario)
    return {"registrar": bool(p.get("fin_cxp")), "anular": bool(p.get("fin_cxp")), "asumidas": asumidas,
            "recepciones": erp_compras.proveedor_recepciones() is not None}


@router.get("/proveedores")
async def proveedores(buscar: str = "", empresa_id: Optional[int] = None, db: AsyncSession = Depends(get_db),
                      usuario: Usuario = Depends(erp_permisos.ver_compras)):
    """Terceros activos por identificación o nombre (máximo 20), proveedores primero."""
    from app.api.v1.endpoints import erp_egresos as egresos
    return await egresos.buscar_proveedores(buscar=buscar, empresa_id=empresa_id, db=db, usuario=usuario)


@router.get("/cuentas-contables")
async def cuentas_contables(buscar: str = "", empresa_id: Optional[int] = None, db: AsyncSession = Depends(get_db),
                            usuario: Usuario = Depends(erp_permisos.ver_compras)):
    """Cuentas de movimiento (máximo 50): las agrupadoras no reciben líneas."""
    from app.api.v1.endpoints import erp_egresos as egresos
    return await egresos.cuentas_contables(buscar=buscar, empresa_id=empresa_id, db=db, usuario=usuario)


@router.get("/retenciones/conceptos")
async def conceptos_retencion(empresa_id: Optional[int] = None, db: AsyncSession = Depends(get_db),
                              usuario: Usuario = Depends(erp_permisos.ver_compras)):
    from app.api.v1.endpoints import erp_egresos as egresos
    return await egresos.conceptos_retencion(empresa_id=empresa_id, db=db, usuario=usuario)


@router.get("/ordenes")
async def ordenes_por_facturar(tercero_id: int, db: AsyncSession = Depends(get_db),
                               usuario: Usuario = Depends(erp_permisos.ver_compras)):
    """Las órdenes de compra aprobadas del proveedor que tienen algo por facturar."""
    from app.core.erp_recibos import _candidatos_nit
    from app.infrastructure.models.erp import ERPLineaOrdenCompra, ERPOrdenCompra, EstadoOC
    t = await db.get(ERPTercero, tercero_id)
    if t is None:
        raise HTTPException(404, "Ese proveedor no existe.")
    nit = func.regexp_replace(func.coalesce(ERPOrdenCompra.proveedor_nit, ""), "[^0-9A-Za-z]", "", "g")
    pendiente = select(ERPLineaOrdenCompra.id).where(
        ERPLineaOrdenCompra.orden_id == ERPOrdenCompra.id,
        ERPLineaOrdenCompra.cantidad > ERPLineaOrdenCompra.cantidad_facturada).exists()
    filas = (await db.execute(select(ERPOrdenCompra).where(
        ERPOrdenCompra.activo.is_(True),
        ERPOrdenCompra.estado.in_((EstadoOC.APROBADA, EstadoOC.PARCIALMENTE_RECIBIDA, EstadoOC.RECIBIDA)),
        or_(ERPOrdenCompra.tercero_id == t.id,
            and_(ERPOrdenCompra.tercero_id.is_(None), nit.in_(_candidatos_nit(t) or ["-"]))),
        pendiente).order_by(ERPOrdenCompra.fecha.desc()).limit(50))).scalars().all()
    return [{"id": o.id, "numero": o.numero, "fecha": o.fecha.isoformat(), "total": str(o.total),
             "estado": o.estado.value} for o in filas]


class RetencionesSugeridasEntrada(BaseModel):
    empresa_id: Optional[int] = None
    tercero_id: Optional[int] = None
    fecha: date
    lineas: List[erp_compras.LineaCompraEntrada]


@router.post("/retenciones/sugeridas")
async def retenciones_sugeridas(datos: RetencionesSugeridasEntrada, db: AsyncSession = Depends(get_db),
                                usuario: Usuario = Depends(erp_permisos.ver_compras)):
    """Las retenciones que piden las reglas para esas líneas, con su motivo
    (base mínima, autorretenedor, empresa no agente). No escribe nada."""
    emp = await erp_ventas.empresa_de(db, datos.empresa_id)
    tercero = await db.get(ERPTercero, datos.tercero_id) if datos.tercero_id else None
    lineas = [erp_compras.calcular_linea(l, await db.get(ERPTipoImpuesto, l.impuesto_id) if l.impuesto_id else None)
              for l in datos.lineas]
    totales = erp_compras.calcular_totales(lineas)
    sugeridas = await erp_compras.sugerir_retenciones(db, emp, tercero, totales, datos.fecha)
    return {"subtotal": str(totales.subtotal), "impuestos": str(totales.impuestos), "total": str(totales.total),
            "retenciones": [{**s, "base": str(s["base"]), "porcentaje": str(s["porcentaje"]), "valor": str(s["valor"]),
                             "nombre": erp_compras.NOMBRE_RETENCION[s["tipo"]]} for s in sugeridas]}


@router.get("/ordenes/{oc_id}/pendiente")
async def orden_pendiente(oc_id: int, db: AsyncSession = Depends(get_db),
                          usuario: Usuario = Depends(erp_permisos.ver_compras)):
    """Las líneas de la orden de compra con lo que falta por facturar."""
    try:
        return await erp_compras.pendiente_de_orden(db, oc_id)
    except HTTPException:
        raise


# ─── Facturas de compra ───────────────────────────────────────────────────────

@router.get("", response_model=List[FacturaFila])
async def listar(respuesta: Response, proveedor: Optional[str] = None, identificacion: Optional[str] = None,
                 numero: Optional[str] = None, desde: Optional[date] = None, hasta: Optional[date] = None,
                 estado: EstadoFiltro = None, vencidas: bool = False, centro_costo_id: Optional[int] = None,
                 limite: int = Query(TOPE_LISTA, ge=1, le=TOPE_MAXIMO), desplazamiento: int = Query(0, ge=0),
                 db: AsyncSession = Depends(get_db), usuario: Usuario = Depends(erp_permisos.ver_compras)):
    """Las facturas de compra, de la más reciente a la más antigua. Filtros
    combinables; el total va en `X-Total-Count`."""
    return await _listar(db, respuesta, "FACTURA", proveedor=proveedor, identificacion=identificacion,
                         numero=numero, desde=desde, hasta=hasta, estado=estado, vencidas=vencidas,
                         centro_costo_id=centro_costo_id, limite=limite, desplazamiento=desplazamiento)


@router.post("", response_model=FacturaDetalle, status_code=201)
async def crear(datos: erp_compras.FacturaCompraEntrada, db: AsyncSession = Depends(get_db),
                usuario: Usuario = Depends(erp_permisos.registrar_compras)):
    fp = await _guardar(db, erp_compras.crear_factura(db, datos, quien(usuario)))
    return await detalle_de(db, await _factura(db, fp.id))


@router.get("/{factura_id}", response_model=FacturaDetalle)
async def ver(factura_id: int, db: AsyncSession = Depends(get_db),
              usuario: Usuario = Depends(erp_permisos.ver_compras)):
    return await detalle_de(db, await _factura(db, factura_id))


class MotivoEntrada(BaseModel):
    motivo: str = ""


@router.post("/{factura_id}/anular", response_model=FacturaDetalle)
async def anular(factura_id: int, datos: MotivoEntrada, db: AsyncSession = Depends(get_db),
                 usuario: Usuario = Depends(erp_permisos.registrar_compras)):
    await _guardar(db, erp_compras.anular_factura(db, factura_id, datos.motivo, quien(usuario)))
    return await detalle_de(db, await _factura(db, factura_id))


@router.post("/{factura_id}/notas", response_model=FacturaDetalle, status_code=201)
async def crear_nota(factura_id: int, datos: erp_compras.NotaCompraEntrada, db: AsyncSession = Depends(get_db),
                     usuario: Usuario = Depends(erp_permisos.registrar_compras)):
    """Nota crédito o débito del proveedor sobre la factura."""
    await _factura(db, factura_id, "FACTURA")
    await _guardar(db, erp_compras.crear_nota(db, factura_id, datos, quien(usuario)))
    return await detalle_de(db, await _factura(db, factura_id))


@router.post("/notas/{nota_id}/anular", response_model=FacturaDetalle)
async def anular_nota(nota_id: int, datos: MotivoEntrada, db: AsyncSession = Depends(get_db),
                      usuario: Usuario = Depends(erp_permisos.registrar_compras)):
    nota = await _guardar(db, erp_compras.anular_nota(db, nota_id, datos.motivo, quien(usuario)))
    return await detalle_de(db, await _factura(db, nota.factura_id))


@router.get("/{factura_id}/pdf")
async def descargar_pdf(factura_id: int, db: AsyncSession = Depends(get_db),
                        usuario: Usuario = Depends(erp_permisos.ver_compras)):
    from app.core.erp_ventas_pdf import pdf_documento_compra
    fp = await _factura(db, factura_id)
    contenido = pdf_documento_compra(await detalle_de(db, fp), await erp_ventas.empresa_de(db, fp.empresa_id))
    return Response(content=contenido, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{fp.numero_interno or fp.numero_proveedor}.pdf"'})


@router.get("/{factura_id}/adjuntos/{adjunto_id}")
async def descargar_adjunto(factura_id: int, adjunto_id: int, db: AsyncSession = Depends(get_db),
                            usuario: Usuario = Depends(erp_permisos.ver_compras)):
    import os
    from fastapi.responses import FileResponse
    adj = await db.get(ERPFacturaProveedorAdjunto, adjunto_id)
    if adj is None or adj.factura_id != factura_id or not os.path.isfile(adj.ruta):
        raise HTTPException(404, "Ese adjunto no existe.")
    return FileResponse(adj.ruta, media_type=adj.tipo_mime or "application/octet-stream", filename=adj.nombre)


# ─── Documento soporte ────────────────────────────────────────────────────────

@router_ds.get("", response_model=List[FacturaFila])
async def listar_ds(respuesta: Response, proveedor: Optional[str] = None, identificacion: Optional[str] = None,
                    numero: Optional[str] = None, desde: Optional[date] = None, hasta: Optional[date] = None,
                    estado: EstadoFiltro = None, vencidas: bool = False, centro_costo_id: Optional[int] = None,
                    limite: int = Query(TOPE_LISTA, ge=1, le=TOPE_MAXIMO), desplazamiento: int = Query(0, ge=0),
                    db: AsyncSession = Depends(get_db), usuario: Usuario = Depends(erp_permisos.ver_compras)):
    return await _listar(db, respuesta, "DOCUMENTO_SOPORTE", proveedor=proveedor, identificacion=identificacion,
                         numero=numero, desde=desde, hasta=hasta, estado=estado, vencidas=vencidas,
                         centro_costo_id=centro_costo_id, limite=limite, desplazamiento=desplazamiento)


@router_ds.post("", response_model=FacturaDetalle, status_code=201)
async def emitir_ds(datos: erp_compras.DocumentoSoporteEntrada, db: AsyncSession = Depends(get_db),
                    usuario: Usuario = Depends(erp_permisos.registrar_compras)):
    """Emite el documento soporte. Si el tercero no tiene la marca de no
    obligado a facturar responde 409 con `requiere_confirmacion`."""
    ds = await _guardar(db, erp_compras.emitir_documento_soporte(db, datos, quien(usuario)))
    return await detalle_de(db, await _factura(db, ds.id))


@router_ds.get("/{documento_id}", response_model=FacturaDetalle)
async def ver_ds(documento_id: int, db: AsyncSession = Depends(get_db),
                 usuario: Usuario = Depends(erp_permisos.ver_compras)):
    return await detalle_de(db, await _factura(db, documento_id, "DOCUMENTO_SOPORTE"))


@router_ds.post("/{documento_id}/nota-ajuste", response_model=FacturaDetalle, status_code=201)
async def nota_ajuste(documento_id: int, datos: erp_compras.NotaCompraEntrada, db: AsyncSession = Depends(get_db),
                      usuario: Usuario = Depends(erp_permisos.registrar_compras)):
    await _factura(db, documento_id, "DOCUMENTO_SOPORTE")
    await _guardar(db, erp_compras.emitir_nota_ajuste(db, documento_id, datos, quien(usuario)))
    return await detalle_de(db, await _factura(db, documento_id))


@router_ds.post("/{documento_id}/anular", response_model=FacturaDetalle)
async def anular_ds(documento_id: int, datos: MotivoEntrada, db: AsyncSession = Depends(get_db),
                    usuario: Usuario = Depends(erp_permisos.registrar_compras)):
    await _factura(db, documento_id, "DOCUMENTO_SOPORTE")
    await _guardar(db, erp_compras.anular_factura(db, documento_id, datos.motivo, quien(usuario)))
    return await detalle_de(db, await _factura(db, documento_id))


@router_ds.get("/{documento_id}/pdf")
async def pdf_ds(documento_id: int, nota_id: Optional[int] = None, db: AsyncSession = Depends(get_db),
                 usuario: Usuario = Depends(erp_permisos.ver_compras)):
    """PDF del documento soporte, o de su nota de ajuste con `nota_id`."""
    from app.core.erp_ventas_pdf import pdf_documento_compra
    ds = await _factura(db, documento_id, "DOCUMENTO_SOPORTE")
    det = await detalle_de(db, ds)
    emp = await erp_ventas.empresa_de(db, ds.empresa_id)
    if nota_id:
        nota = next((n for n in det.notas_compra if n.id == nota_id), None)
        if nota is None:
            raise HTTPException(404, "Esa nota de ajuste no es de este documento.")
        contenido, nombre = pdf_documento_compra(det, emp, nota=nota), nota.numero_proveedor
    else:
        contenido, nombre = pdf_documento_compra(det, emp), ds.numero_proveedor
    return Response(content=contenido, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{nombre}.pdf"'})


# ─── Importación de XML ───────────────────────────────────────────────────────

from fastapi import File, Form, UploadFile  # noqa: E402

from app.core.erp_compras_xml import ConfirmarXMLEntrada  # noqa: E402

router_xml = APIRouter(prefix="/erp/gastos/importar-xml", tags=["ERP · Gastos"])


@router_xml.post("/previsualizar")
async def previsualizar_xml(archivo: UploadFile = File(...), empresa_id: Optional[int] = Form(None),
                            db: AsyncSession = Depends(get_db),
                            usuario: Usuario = Depends(erp_permisos.registrar_compras)):
    """Lee el XML (o el ZIP) de la factura electrónica y propone la factura de
    compra, sin guardar nada."""
    from app.core import erp_compras_xml
    contenido = await archivo.read(erp_compras_xml.TAMANO_MAXIMO + 1)
    return await erp_compras_xml.previsualizar(db, empresa_id, archivo.filename or "factura.xml", contenido)


@router_xml.post("/confirmar", response_model=FacturaDetalle, status_code=201)
async def confirmar_xml(datos: ConfirmarXMLEntrada, db: AsyncSession = Depends(get_db),
                        usuario: Usuario = Depends(erp_permisos.registrar_compras)):
    from app.core import erp_compras_xml
    fp = await _guardar(db, erp_compras_xml.confirmar(db, datos, quien(usuario)))
    return await detalle_de(db, await _factura(db, fp.id))

