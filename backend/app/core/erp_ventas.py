"""
Factura de venta del ERP (Ingresos · Factura de venta).

Un solo lugar para las reglas de la factura de venta que crea el usuario de
Finanzas: cómo se calcula, cómo se numera, qué se puede hacer con ella según su
estado y cómo se cobra o se corrige. Los endpoints solo traducen HTTP a estas
funciones; así las mismas reglas valen para la pantalla, para el `POST` viejo de
cartera y para cualquier otro llamador.

No importa nada del WMS, del POS ni de reencauche: el ERP tiene que funcionar
solo. Esos módulos siguen facturando con sus propios flujos sobre la misma
resolución.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from typing import List, Optional, Sequence

CENTAVO = Decimal("0.01")


def r2(valor) -> Decimal:
    """Redondeo a centavos, mitad hacia arriba, como lo exige la DIAN."""
    return Decimal(str(valor or 0)).quantize(CENTAVO, ROUND_HALF_UP)


# ─── Cálculo ──────────────────────────────────────────────────────────────────

@dataclass
class LineaCalculada:
    bruto: Decimal          # cantidad × precio
    descuento: Decimal      # valor del descuento
    subtotal: Decimal       # base gravable: bruto − descuento
    impuesto: Decimal
    total: Decimal          # subtotal + impuesto


@dataclass
class TotalesDocumento:
    """Los totales del documento.

    `subtotal` es la base, ya sin descuentos: es lo que se guarda en la factura y
    lo que va al ingreso. Para mostrar «Subtotal − Descuentos + Impuestos =
    Total» la pantalla usa `bruto`.
    """
    bruto: Decimal = Decimal(0)
    descuento: Decimal = Decimal(0)
    subtotal: Decimal = Decimal(0)
    impuestos: Decimal = Decimal(0)
    total: Decimal = Decimal(0)
    lineas: List[LineaCalculada] = field(default_factory=list)


def calcular_linea(cantidad, precio_unitario, descuento_pct=0, tarifa_impuesto=0) -> LineaCalculada:
    """Una línea: cada valor se redondea a centavos al calcularlo, para que la
    suma de las líneas sea exactamente el total del documento."""
    cantidad, precio = Decimal(str(cantidad or 0)), Decimal(str(precio_unitario or 0))
    pct, tarifa = Decimal(str(descuento_pct or 0)), Decimal(str(tarifa_impuesto or 0))
    if cantidad < 0 or precio < 0:
        raise ValueError("La cantidad y el precio no pueden ser negativos.")
    if not (0 <= pct <= 100):
        raise ValueError("El descuento debe estar entre 0 % y 100 %.")
    if tarifa < 0:
        raise ValueError("La tarifa del impuesto no puede ser negativa.")
    bruto = r2(cantidad * precio)
    descuento = r2(bruto * pct / 100)
    subtotal = bruto - descuento
    impuesto = r2(subtotal * tarifa / 100)
    return LineaCalculada(bruto=bruto, descuento=descuento, subtotal=subtotal,
                          impuesto=impuesto, total=subtotal + impuesto)


def calcular_totales(lineas: Sequence[LineaCalculada]) -> TotalesDocumento:
    t = TotalesDocumento(lineas=list(lineas))
    for ln in lineas:
        t.bruto += ln.bruto
        t.descuento += ln.descuento
        t.subtotal += ln.subtotal
        t.impuestos += ln.impuesto
        t.total += ln.total
    return t


def linea_valida(cantidad, precio_unitario) -> bool:
    """Una línea cuenta para «al menos un ítem válido» si vende algo con precio."""
    try:
        return Decimal(str(cantidad or 0)) > 0 and Decimal(str(precio_unitario or 0)) > 0
    except ArithmeticError:
        return False


def saldo_de(total, retenciones=0, pagos=0, notas_credito=0, notas_debito=0) -> Decimal:
    """Lo que el cliente todavía debe. Se calcula en un solo lugar (decisión 4)."""
    return r2(Decimal(str(total or 0)) - Decimal(str(retenciones or 0))
              - Decimal(str(pagos or 0)) - Decimal(str(notas_credito or 0))
              + Decimal(str(notas_debito or 0)))


# ─── Emisión ──────────────────────────────────────────────────────────────────

import re  # noqa: E402
from datetime import date, datetime, timedelta, timezone  # noqa: E402
from typing import Literal  # noqa: E402

from fastapi import HTTPException  # noqa: E402
from pydantic import BaseModel, Field, field_validator  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: E402

from app.core import erp_motor  # noqa: E402
from app.core import facturacion_dian as dian  # noqa: E402
from app.infrastructure.models.erp import (  # noqa: E402
    ERPCentroCosto, ERPConfigGeneral, ERPEmpresa, ERPFacturaCliente,
    ERPLineaFacturaCliente, ERPLineaImpuesto, ERPTipoImpuesto, EstadoFactura, TipoComprobante,
)
from app.infrastructure.models.erp_facturacion import ERPFacturaClienteEvento  # noqa: E402
from app.infrastructure.models.erp_nucleo import ERPTercero  # noqa: E402

# Tipo de documento de la factura → tipo de la resolución que lo numera.
RESOLUCION_DE = {"FACTURA_VENTA": "FACTURA_VENTA", "TICKET": "POS"}

_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class LineaVentaEntrada(BaseModel):
    referencia: Optional[str] = Field(None, max_length=100)
    descripcion: str = Field("", max_length=500)
    cantidad: Decimal = Decimal(1)
    precio_unitario: Decimal = Decimal(0)
    descuento_pct: Decimal = Decimal(0)
    impuesto_id: Optional[int] = None
    # Todos los impuestos de la línea, el principal primero (IVA más ICUI, por
    # ejemplo). Más de uno exige la configuración avanzada. Sin esta lista, la
    # línea lleva solo `impuesto_id`, como antes.
    impuestos: Optional[List[int]] = None

    def ids_impuestos(self) -> List[int]:
        if self.impuestos:
            return list(dict.fromkeys(i for i in self.impuestos if i))
        return [self.impuesto_id] if self.impuesto_id else []


class FacturaVentaEntrada(BaseModel):
    """Lo que manda el formulario de nueva factura (y lo que se arma desde el
    `POST` viejo de cartera)."""
    empresa_id: Optional[int] = None
    tipo_documento: Literal["FACTURA_VENTA", "TICKET"] = "FACTURA_VENTA"
    fecha: date = Field(default_factory=date.today)
    fecha_vencimiento: Optional[date] = None
    moneda: str = "COP"
    centro_costo_id: Optional[int] = None
    proyecto_id: Optional[int] = None
    vendedor_id: Optional[int] = None
    forma_pago: Optional[str] = None
    medio_pago: Optional[str] = None
    # Cliente
    tercero_id: Optional[int] = None
    cliente_tipo_identificacion: str = "NIT"
    cliente_identificacion: Optional[str] = Field(None, max_length=30)
    cliente_nombre: str = Field("", max_length=300)
    cliente_email: Optional[str] = Field(None, max_length=200)
    # Contenido
    lineas: List[LineaVentaEntrada] = []
    remision: Optional[str] = Field(None, max_length=100)
    concepto: Optional[str] = Field(None, max_length=500)
    notas: Optional[str] = None                 # se imprimen en el documento
    notas_adicionales: Optional[str] = None     # internas
    firma: Optional[str] = Field(None, max_length=500)
    comentario: Optional[str] = None            # comentario interno inicial
    # Pago registrado al crear (factura de contado). Factura y recaudo van
    # juntos: si el pago es inválido, la factura tampoco se guarda.
    pago: Optional["PagoVentaEntrada"] = None

    @field_validator("moneda")
    @classmethod
    def _moneda(cls, v: str) -> str:
        v = (v or "COP").strip().upper()
        if not re.fullmatch(r"[A-Z]{3}", v):
            raise ValueError("La moneda va con su código ISO de tres letras, por ejemplo COP.")
        return v


def _rechazo(mensaje: str, codigo: int = 422) -> HTTPException:
    return HTTPException(codigo, mensaje)


async def empresa_de(db: AsyncSession, empresa_id: Optional[int]) -> ERPEmpresa:
    """La empresa del documento, o la primera si la pantalla no la manda (las
    pantallas de cartera no tienen selector de empresa)."""
    emp = (await db.get(ERPEmpresa, empresa_id) if empresa_id else
           (await db.execute(select(ERPEmpresa).order_by(ERPEmpresa.id).limit(1))).scalar())
    if emp is None:
        raise _rechazo("Primero hay que crear la empresa en Finanzas → Empresas.")
    return emp


async def historial(db: AsyncSession, factura_id: int, tipo: str, usuario: str,
                    detalle: Optional[str] = None, datos: Optional[dict] = None) -> None:
    db.add(ERPFacturaClienteEvento(factura_id=factura_id, tipo=tipo, usuario=usuario,
                                   detalle=detalle, datos=datos))


async def valor_catalogo(db, tipo: str, valor: Optional[str], etiqueta: str) -> Optional[str]:
    """Valida un valor contra el catálogo ERP/<tipo> y lo devuelve normalizado."""
    if not valor:
        return None
    # Import tardío: el resolvedor vive con los endpoints de catálogos.
    from app.api.v1.endpoints.catalogos import resolver_valor_catalogo
    try:
        return await resolver_valor_catalogo(db, "ERP", tipo, valor, etiqueta=etiqueta)
    except ValueError as e:
        raise _rechazo(str(e))


async def _impuestos(db, emp: ERPEmpresa, lineas: Sequence[LineaVentaEntrada]) -> dict:
    """{id: impuesto} de los impuestos que usan las líneas, validados: que
    existan y sean de la empresa, y que haya un solo impuesto por línea si la
    configuración avanzada está apagada."""
    from app.core import erp_impuestos

    if any(len(l.ids_impuestos()) > 1 for l in lineas) and \
            not await erp_impuestos.multiples_impuestos_habilitados(db):
        raise _rechazo("Una línea lleva varios impuestos y la opción «Varios impuestos por línea» "
                       "está inactiva. Actívela en Tributación → Configuración avanzada.")
    ids = {i for l in lineas for i in l.ids_impuestos()}
    if not ids:
        return {}
    filas = (await db.execute(select(ERPTipoImpuesto).where(ERPTipoImpuesto.id.in_(ids)))).scalars().all()
    impuestos = {t.id: t for t in filas if t.empresa_id in (None, emp.id)}
    faltan = ids - set(impuestos)
    if faltan:
        raise _rechazo(f"No existe el impuesto {sorted(faltan)[0]} en la empresa.")
    return impuestos


async def _cliente(db, emp: ERPEmpresa, datos: FacturaVentaEntrada) -> Optional[ERPTercero]:
    """El tercero del cliente: el indicado, el que ya tiene esa identificación o
    uno nuevo. Sin identificación es consumidor final y no se crea tercero."""
    if datos.tercero_id:
        t = await db.get(ERPTercero, datos.tercero_id)
        if t is None or t.empresa_id != emp.id:
            raise _rechazo("Ese cliente no existe en la empresa.")
    else:
        numero = "".join(c for c in (datos.cliente_identificacion or "") if c.isalnum())
        if not numero:
            return None
        t = (await db.execute(select(ERPTercero).where(
            ERPTercero.empresa_id == emp.id,
            ERPTercero.numero_identificacion == numero))).scalar_one_or_none()
        if t is None:
            es_nit = datos.cliente_tipo_identificacion.upper() == "NIT"
            nuevo = ERPTercero(
                empresa_id=emp.id, tipo_identificacion=datos.cliente_tipo_identificacion.upper(),
                numero_identificacion=numero, razon_social=datos.cliente_nombre.strip(),
                email=(datos.cliente_email or "").strip() or None,
                es_persona_natural=not es_nit, es_cliente=True,
                digito_verificacion=erp_motor.digito_verificacion(numero) if es_nit else None,
                activo=True)
            # Dos facturas a la vez para el mismo cliente nuevo: la segunda choca
            # con la llave única. Se deshace solo el savepoint y se usa el que
            # creó la otra transacción, en vez de tumbar la factura.
            try:
                async with db.begin_nested():
                    db.add(nuevo)
                    await db.flush()
                return nuevo
            except IntegrityError:
                t = (await db.execute(select(ERPTercero).where(
                    ERPTercero.empresa_id == emp.id,
                    ERPTercero.numero_identificacion == numero))).scalar_one()
    if not t.es_cliente:
        t.es_cliente = True
    return t


async def _validar_referencias(db, emp: ERPEmpresa, datos: FacturaVentaEntrada) -> None:
    if datos.centro_costo_id:
        cc = await db.get(ERPCentroCosto, datos.centro_costo_id)
        if cc is None or not cc.activo or (cc.empresa_id not in (None, emp.id)):
            raise _rechazo("El centro de costo no existe o no pertenece a la empresa.")
    if datos.vendedor_id:
        v = await db.get(ERPTercero, datos.vendedor_id)
        if v is None or not v.activo or not v.es_vendedor or v.empresa_id != emp.id:
            raise _rechazo("El vendedor debe ser un tercero activo de la empresa marcado como vendedor.")


async def emitir_factura(db: AsyncSession, datos: FacturaVentaEntrada, usuario: str) -> ERPFacturaCliente:
    """Valida, numera, contabiliza y deja emitida una factura de venta o un ticket.

    No hace commit: quien llama lo hace, y si algo falla después (el asiento, un
    pago incluido) la transacción entera se deshace, incluido el consecutivo
    tomado, así que no quedan huecos ni facturas sin asiento.
    """
    emp = await empresa_de(db, datos.empresa_id)
    p = await _preparar(db, emp, datos)
    tercero, totales = p.tercero, p.totales

    # 2. Número de la resolución, dentro de la misma transacción.
    try:
        res = await dian.resolucion_vigente(db, emp.id, RESOLUCION_DE[datos.tipo_documento])
        numero, res = await dian.tomar_numero(db, res.id)
    except dian.ResolucionInvalida as e:
        raise _rechazo(str(e))
    if (await db.execute(select(ERPFacturaCliente.id).where(
            ERPFacturaCliente.numero == numero))).first():
        raise _rechazo(f"El número {numero} ya está usado por otra factura. Revise el "
                       f"consecutivo de la resolución {res.numero_resolucion}.", 409)

    # 3. El documento.
    fac = ERPFacturaCliente(
        empresa_id=emp.id, numero=numero, numero_electronico=numero,
        tipo_documento=datos.tipo_documento, estado=EstadoFactura.EMITIDA,
        resolucion_id=res.id, origen="ERP", estado_dian="POR_TRANSMITIR",
        retencion_fuente=0, retencion_ica=0, retencion_iva=0)
    _volcar(fac, datos, p)
    fac.saldo = totales.total
    fac.cufe = _cufe(emp, fac, res)
    db.add(fac)
    await db.flush()
    await _crear_lineas(db, fac, p)

    # 4. El asiento. Si el período está cerrado o falta una regla, el motor
    #    levanta ErrorContable (422) y la transacción entera se deshace.
    comp = await contabilizar_factura(db, fac, usuario)
    fac.comprobante_id = comp.id

    nombre = "Ticket" if datos.tipo_documento == "TICKET" else "Factura"
    await historial(db, fac.id, "EMISION", usuario, f"{nombre} {numero} emitida",
                    {"total": str(fac.total), "resolucion": res.numero_resolucion})
    if datos.comentario and datos.comentario.strip():
        await historial(db, fac.id, "COMENTARIO", usuario, datos.comentario.strip())
    if datos.pago is not None:
        await registrar_recaudo(db, fac, datos.pago, usuario)
    return fac


@dataclass
class _Preparado:
    tercero: Optional[ERPTercero]
    forma: Optional[str]
    medio: Optional[str]
    vence: date
    lineas: list
    calculadas: list
    totales: TotalesDocumento
    # Por línea, el detalle de sus impuestos (erp_impuestos.ImpuestoDeLinea).
    detalles: list = field(default_factory=list)


async def _preparar(db: AsyncSession, emp: ERPEmpresa, datos: FacturaVentaEntrada) -> _Preparado:
    """Valida y calcula todo lo que se deriva del formulario, sin escribir el
    documento. Lo usan la emisión y la edición."""
    # 1. Cliente y líneas: lo que se valida sin tocar nada.
    if not datos.cliente_nombre.strip():
        raise _rechazo("Falta el nombre o la razón social del cliente.")
    if datos.cliente_email and not _CORREO.match(datos.cliente_email.strip()):
        raise _rechazo("El correo electrónico del cliente no tiene un formato válido.")
    lineas = [l for l in datos.lineas if linea_valida(l.cantidad, l.precio_unitario)]
    if not lineas:
        raise _rechazo("La factura necesita al menos un ítem con cantidad y precio.")
    if any(not l.descripcion.strip() for l in lineas):
        raise _rechazo("Cada ítem necesita una descripción.")
    if datos.fecha_vencimiento and datos.fecha_vencimiento < datos.fecha:
        raise _rechazo("La fecha de vencimiento no puede ser anterior a la de la factura.")

    from app.core import erp_impuestos

    impuestos = await _impuestos(db, emp, lineas)
    calculadas, detalles = [], []
    try:
        for l in lineas:
            c = erp_impuestos.calcular_linea(
                l.cantidad, l.precio_unitario, l.descuento_pct,
                impuestos=[(i, impuestos[i].porcentaje, impuestos[i].tipo_texto or "IVA")
                           for i in l.ids_impuestos()])
            calculadas.append(LineaCalculada(bruto=c.bruto, descuento=c.descuento,
                                             subtotal=c.subtotal, impuesto=c.impuesto, total=c.total))
            detalles.append(c.impuestos)
    except ValueError as e:
        raise _rechazo(str(e))
    totales = calcular_totales(calculadas)

    await _validar_referencias(db, emp, datos)
    forma = await valor_catalogo(db, "FORMA_PAGO", datos.forma_pago, "forma de pago")
    medio = await valor_catalogo(db, "MEDIO_PAGO", datos.medio_pago, "medio de pago")
    tercero = await _cliente(db, emp, datos)

    vence = datos.fecha_vencimiento
    if vence is None:
        cfg = await db.get(ERPConfigGeneral, 1)
        vence = datos.fecha + timedelta(days=cfg.dias_vencimiento_cxc if cfg else 30)

    return _Preparado(tercero=tercero, forma=forma, medio=medio, vence=vence,
                      lineas=lineas, calculadas=calculadas, totales=totales, detalles=detalles)


def _volcar(fac: ERPFacturaCliente, datos: FacturaVentaEntrada, p: _Preparado) -> None:
    """Copia al documento lo validado. No toca número, estado ni retenciones."""
    t = p.totales
    fac.tercero_id = p.tercero.id if p.tercero else None
    fac.vendedor_id = datos.vendedor_id
    fac.cliente_nombre = datos.cliente_nombre.strip()
    fac.cliente_nit = p.tercero.numero_identificacion if p.tercero else None
    fac.cliente_email = (datos.cliente_email or "").strip() or None
    fac.fecha, fac.fecha_vencimiento = datos.fecha, p.vence
    fac.subtotal, fac.descuento = t.subtotal, t.descuento
    fac.total_impuestos, fac.total = t.impuestos, t.total
    fac.moneda = datos.moneda
    fac.centro_costo_id, fac.proyecto_id = datos.centro_costo_id, datos.proyecto_id
    fac.concepto, fac.observaciones = datos.concepto, datos.notas
    fac.notas_adicionales, fac.remision, fac.firma = datos.notas_adicionales, datos.remision, datos.firma
    fac.forma_pago, fac.medio_pago = p.forma, p.medio


# El detalle de impuestos de una línea de factura de venta en erp_linea_impuestos.
DOC_FACTURA_VENTA = "FV"


async def _crear_lineas(db: AsyncSession, fac: ERPFacturaCliente, p: _Preparado) -> None:
    """Las líneas y, por cada una, una fila de detalle por impuesto (base,
    tarifa y valor). `impuesto_id` de la línea queda como el principal."""
    detalles = p.detalles or [[] for _ in p.lineas]
    creadas = []
    for entrada, calc in zip(p.lineas, p.calculadas):
        ids = entrada.ids_impuestos()
        ln = ERPLineaFacturaCliente(
            factura_id=fac.id, referencia=entrada.referencia, descripcion=entrada.descripcion.strip(),
            cantidad=entrada.cantidad, precio_unitario=entrada.precio_unitario,
            descuento_pct=entrada.descuento_pct, impuesto_id=ids[0] if ids else None,
            subtotal=calc.subtotal, total_impuesto=calc.impuesto, total=calc.total,
            centro_costo_id=fac.centro_costo_id)
        db.add(ln)
        creadas.append(ln)
    await db.flush()
    for ln, detalle in zip(creadas, detalles):
        for d in detalle:
            db.add(ERPLineaImpuesto(documento_tipo=DOC_FACTURA_VENTA, linea_id=ln.id,
                                    impuesto_id=d.impuesto_id, base=d.base, tarifa=d.tarifa,
                                    valor=d.valor))
    # La sesión de la API no hace autoflush: sin esto, el asiento que se arma
    # enseguida no vería el detalle y juntaría todos los impuestos de la línea.
    await db.flush()


async def _borrar_detalle(db: AsyncSession, factura_id: int) -> None:
    await db.execute(delete(ERPLineaImpuesto).where(
        ERPLineaImpuesto.documento_tipo == DOC_FACTURA_VENTA,
        ERPLineaImpuesto.linea_id.in_(select(ERPLineaFacturaCliente.id).where(
            ERPLineaFacturaCliente.factura_id == factura_id))))


async def detalle_impuestos(db: AsyncSession, lineas: Sequence[ERPLineaFacturaCliente]) -> dict:
    """{linea_id: [ImpuestoDeLinea]} de las líneas de una factura.

    Una línea sin filas de detalle —anterior a este cambio, o creada por otro
    módulo— se lee como antes: un solo impuesto, el de su `impuesto_id`, con su
    `total_impuesto` y su subtotal como base.
    """
    from app.core.erp_impuestos import ImpuestoDeLinea

    ids = [l.id for l in lineas]
    filas = (await db.execute(select(ERPLineaImpuesto).where(
        ERPLineaImpuesto.documento_tipo == DOC_FACTURA_VENTA,
        ERPLineaImpuesto.linea_id.in_(ids)).order_by(ERPLineaImpuesto.id))).scalars().all() if ids else []
    por_linea: dict = {}
    for f in filas:
        por_linea.setdefault(f.linea_id, []).append(ImpuestoDeLinea(
            impuesto_id=f.impuesto_id, tarifa=Decimal(str(f.tarifa)), valor=r2(f.valor),
            base=r2(f.base)))
    viejas = [l for l in lineas if l.id not in por_linea and l.impuesto_id]
    if viejas:
        tarifas = dict((await db.execute(select(ERPTipoImpuesto.id, ERPTipoImpuesto.porcentaje).where(
            ERPTipoImpuesto.id.in_({l.impuesto_id for l in viejas})))).all())
        for l in viejas:
            por_linea[l.id] = [ImpuestoDeLinea(
                impuesto_id=l.impuesto_id, tarifa=Decimal(str(tarifas.get(l.impuesto_id) or 0)),
                valor=r2(l.total_impuesto), base=r2(l.subtotal))]
    return por_linea


def _cufe(emp: ERPEmpresa, fac: ERPFacturaCliente, res) -> str:
    """CUFE (factura) o CUDE (ticket) con los valores actuales del documento."""
    return dian.codigo_unico(fac.numero, fac.fecha, dian.hora_colombia(datetime.now(timezone.utc)),
                             fac.subtotal, fac.total_impuestos, 0, 0, fac.total, emp.nit,
                             fac.cliente_nit, res.clave_tecnica, res.ambiente)


# ─── Recaudo ──────────────────────────────────────────────────────────────────

from app.infrastructure.models.erp import (  # noqa: E402
    ERPCuentaBancaria, ERPPago, EstadoPago, TipoPago,
)

# Estados en los que una factura todavía se puede cobrar.
COBRABLES = (EstadoFactura.EMITIDA, EstadoFactura.PARCIALMENTE_PAGADA, EstadoFactura.VENCIDA)


class PagoVentaEntrada(BaseModel):
    monto: Decimal
    cuenta_bancaria_id: Optional[int] = None
    fecha: date = Field(default_factory=date.today)
    metodo_pago: Optional[str] = None       # catálogo ERP/MEDIO_PAGO
    referencia: Optional[str] = Field(None, max_length=200)
    # Ya no se usa: el número sale del talonario de recibos de caja (RCJ).
    numero: Optional[str] = Field(None, max_length=50)


async def registrar_recaudo(db: AsyncSession, fac: ERPFacturaCliente, datos: PagoVentaEntrada,
                            usuario: str) -> ERPPago:
    """Registra el cobro total o parcial de una factura de venta.

    Es el pago rápido del listado, el pago al crear la factura y el `POST
    /erp/pagos` de cobro: todos crean un recibo de caja de una sola línea
    (Pagos recibidos), con su consecutivo, su asiento, su movimiento bancario y
    las mismas validaciones. Un rechazo no deja pago, asiento ni cambio de
    saldo; tampoco hace commit (lo hace quien llama).
    """
    from app.core import erp_recibos

    if r2(datos.monto) <= 0:
        raise _rechazo("El valor del pago debe ser mayor que cero.")
    if not datos.cuenta_bancaria_id:
        raise _rechazo("Elija la cuenta bancaria donde entra el dinero.")
    # Una factura de consumidor final no tiene tercero: su pago se acepta igual,
    # con el nombre de la factura (el formulario de Pagos recibidos sí lo exige).
    tercero = await erp_recibos.tercero_de_factura(db, fac)
    rec = await erp_recibos.crear(db, erp_recibos.ReciboEntrada(
        empresa_id=fac.empresa_id, tipo_ingreso="PAGO_FACTURA",
        tercero_id=tercero.id if tercero else None, cuenta_bancaria_id=datos.cuenta_bancaria_id,
        fecha=datos.fecha, medio_pago=datos.metodo_pago, moneda=fac.moneda or "COP",
        centro_costo_id=fac.centro_costo_id, referencia=datos.referencia,
        facturas=[erp_recibos.AplicacionEntrada(factura_id=fac.id, monto=datos.monto)]),
        usuario, permitir_sin_tercero=True)
    return (await db.execute(select(ERPPago).where(
        ERPPago.recibo_id == rec.id, ERPPago.factura_cliente_id == fac.id))).scalar_one()


FacturaVentaEntrada.model_rebuild()


# ─── Estado visible y matriz de acciones ──────────────────────────────────────
#
# Una sola regla para qué se puede hacer con una factura. El detalle la manda a
# la pantalla y cada endpoint de acción la vuelve a consultar antes de ejecutar:
# el botón oculto no es la defensa, el servidor sí.

ACCIONES = (
    "imprimir", "descargar_pdf", "compartir",
    "agregar_pago", "aplicar_anticipo", "cerrar_sin_pago",
    "nota_credito", "nota_debito", "editar_retenciones",
    "editar", "convertir_borrador", "anular",
    "clonar", "volver_recurrente", "adjuntar",
)

_DIFERIDAS = {
    "volver_recurrente": "Próximamente: las facturas recurrentes llegan en una entrega posterior.",
}


def estado_visible(fac: ERPFacturaCliente, hoy: Optional[date] = None) -> dict:
    """Cómo se muestra el estado: «Por cobrar» / «Cobrada» y si está vencida.

    El vencimiento se calcula al consultar; no hay proceso que lo marque.
    """
    hoy = hoy or date.today()
    e = fac.estado
    if e == EstadoFactura.BORRADOR:
        texto = "Borrador"
    elif e == EstadoFactura.ANULADA:
        texto = "Anulada"
    elif e == EstadoFactura.CASTIGADA:
        texto = "Castigada"
    elif e == EstadoFactura.PAGADA or r2(fac.saldo) <= 0:
        texto = "Cobrada"
    else:
        texto = "Por cobrar"
    vencida = texto == "Por cobrar" and fac.fecha_vencimiento is not None and fac.fecha_vencimiento < hoy
    return {"estado_visible": texto, "vencida": vencida}


def es_libre(fac: ERPFacturaCliente, hay_pagos: bool) -> bool:
    """Emitida, sin pagos y sin transmitir: se puede editar, volver a borrador
    o anular reversando su asiento (decisión 7 del diseño)."""
    return (fac.estado in (EstadoFactura.EMITIDA, EstadoFactura.VENCIDA)
            and not hay_pagos and (fac.estado_dian or "POR_TRANSMITIR") == "POR_TRANSMITIR")


def acciones_permitidas(fac: ERPFacturaCliente, hay_pagos: bool,
                        hay_anticipos: bool = False) -> dict:
    """{acción: {"permitida": bool, "motivo": str | None}} para esta factura.

    `hay_anticipos`: el cliente tiene anticipos por aplicar en la moneda de la
    factura (Pagos recibidos). Una aplicación de anticipo cuenta como pago.
    """
    e = fac.estado
    cobrable = e in COBRABLES and r2(fac.saldo) > 0
    libre = es_libre(fac, hay_pagos)
    emitida = e in (EstadoFactura.EMITIDA, EstadoFactura.PARCIALMENTE_PAGADA,
                    EstadoFactura.VENCIDA, EstadoFactura.PAGADA)
    if e == EstadoFactura.ANULADA:
        sin_cambios = "La factura está anulada."
    elif e == EstadoFactura.CASTIGADA:
        sin_cambios = "La factura se cerró sin pago (castigada)."
    elif e == EstadoFactura.BORRADOR:
        sin_cambios = "La factura está en borrador: emítala primero."
    else:
        sin_cambios = None
    a_nota = ("Tiene pagos aplicados o ya se transmitió a la DIAN: corríjala con una "
              "nota crédito o débito.")

    def regla(ok: bool, motivo: Optional[str]) -> dict:
        return {"permitida": ok, "motivo": None if ok else motivo}

    r = {
        "imprimir": regla(True, None),
        "descargar_pdf": regla(True, None),
        "compartir": regla(True, None),
        "clonar": regla(True, None),
        "adjuntar": regla(True, None),
        "agregar_pago": regla(cobrable, sin_cambios or "La factura no tiene saldo por cobrar."),
        "cerrar_sin_pago": regla(cobrable, sin_cambios or "La factura no tiene saldo por cobrar."),
        "aplicar_anticipo": regla(cobrable and hay_anticipos,
                                  sin_cambios or ("La factura no tiene saldo por cobrar." if not cobrable
                                                  else "El cliente no tiene anticipos por aplicar "
                                                       "en la moneda de la factura.")),
        "nota_credito": regla(emitida, sin_cambios),
        "nota_debito": regla(emitida, sin_cambios),
        "editar_retenciones": regla(libre, sin_cambios or a_nota),
        "editar": regla(libre or e == EstadoFactura.BORRADOR, sin_cambios or a_nota),
        "convertir_borrador": regla(libre, sin_cambios or a_nota),
        "anular": regla(libre, sin_cambios or a_nota),
    }
    for accion, motivo in _DIFERIDAS.items():
        r[accion] = regla(False, motivo)
    return r


async def hay_pagos(db: AsyncSession, factura_id: int) -> bool:
    return (await db.execute(select(ERPPago.id).where(
        ERPPago.factura_cliente_id == factura_id,
        ERPPago.estado == EstadoPago.PROCESADO).limit(1))).first() is not None


async def cliente_con_anticipos(db: AsyncSession, fac: ERPFacturaCliente) -> bool:
    """El cliente de la factura tiene saldo a favor en la moneda de la factura."""
    from app.core import erp_recibos
    tercero = await erp_recibos.tercero_de_factura(db, fac)
    if tercero is None:
        return False
    return r2((await erp_recibos.saldo_a_favor(db, tercero.id)).get(fac.moneda or "COP", 0)) > 0


async def exigir_accion(db: AsyncSession, fac: ERPFacturaCliente, accion: str) -> None:
    """La guardia común: rechaza la acción si la matriz no la permite."""
    anticipos = await cliente_con_anticipos(db, fac) if accion == "aplicar_anticipo" else False
    regla = acciones_permitidas(fac, await hay_pagos(db, fac.id), anticipos)[accion]
    if not regla["permitida"]:
        raise _rechazo(regla["motivo"], 409)


def retenciones_de(fac: ERPFacturaCliente) -> Decimal:
    return r2(fac.retencion_fuente) + r2(fac.retencion_ica) + r2(fac.retencion_iva)


async def lineas_de_ingreso(db: AsyncSession, fac: ERPFacturaCliente) -> list:
    """El ingreso de la factura, una línea por referencia.

    Cada referencia lleva `item_ref = "ERP:<referencia>"` para que el motor use
    su cuenta de ingreso propia si la tiene (erp_cuentas_item). Las líneas sin
    referencia van juntas. Si las líneas no suman el subtotal de la factura —un
    descuento a nivel de factura, por ejemplo— no se parte: una sola línea, para
    no inventar a qué referencia le toca la diferencia.
    """
    detalle = (await db.execute(select(ERPLineaFacturaCliente).where(
        ERPLineaFacturaCliente.factura_id == fac.id))).scalars().all()
    total = r2(fac.subtotal)
    if not detalle or sum((r2(l.subtotal) for l in detalle), Decimal(0)) != total:
        return [erp_motor.Linea("ingreso", credito=total, tercero_id=fac.tercero_id)]
    por_ref: dict = {}
    for l in detalle:
        ref = (l.referencia or "").strip()
        por_ref[ref] = por_ref.get(ref, Decimal(0)) + r2(l.subtotal)
    if any(v < 0 for v in por_ref.values()):
        return [erp_motor.Linea("ingreso", credito=total, tercero_id=fac.tercero_id)]
    return [erp_motor.Linea("ingreso", credito=v, tercero_id=fac.tercero_id,
                            item_ref=f"ERP:{ref}" if ref else None)
            for ref, v in por_ref.items() if v]


async def lineas_de_impuesto(db: AsyncSession, fac: ERPFacturaCliente) -> list:
    """Los impuestos de la factura, una línea por impuesto con su base.

    Cada impuesto va a la cuenta de ventas de su catálogo (nivel TRIBUTARIA del
    motor). Si el detalle no suma el total de impuestos de la factura —una
    factura vieja de otro módulo, por ejemplo— no se parte: una sola línea de
    IVA a la regla general, como antes, para no inventar a qué tarifa le toca.
    """
    from app.core.erp_impuestos import papel_impuesto

    total = r2(fac.total_impuestos)
    lineas = (await db.execute(select(ERPLineaFacturaCliente).where(
        ERPLineaFacturaCliente.factura_id == fac.id))).scalars().all()
    por_imp: dict = {}
    for detalle in (await detalle_impuestos(db, lineas)).values():
        for d in detalle:
            v, b = por_imp.get(d.impuesto_id, (Decimal(0), Decimal(0)))
            por_imp[d.impuesto_id] = (v + r2(d.valor), b + r2(d.base))
    if sum((v for v, _ in por_imp.values()), Decimal(0)) != total:
        return [erp_motor.Linea("iva_generado", credito=total, tercero_id=fac.tercero_id)]
    tipos = dict((await db.execute(select(ERPTipoImpuesto.id, ERPTipoImpuesto.tipo_texto).where(
        ERPTipoImpuesto.id.in_(set(por_imp))))).all()) if por_imp else {}
    return [erp_motor.Linea(papel_impuesto(tipos.get(i) or "IVA", venta=True), credito=v, base=b,
                            impuesto_id=i, tercero_id=fac.tercero_id)
            for i, (v, b) in sorted(por_imp.items()) if v]


async def contabilizar_factura(db: AsyncSession, fac: ERPFacturaCliente, usuario: str):
    """El asiento de venta de una factura: la cartera por lo que el cliente va a
    pagar (total menos retenciones), el ingreso, cada impuesto a su cuenta con su
    base y cada retención a su papel."""
    t = fac.tercero_id
    lineas = [
        erp_motor.Linea("cartera", debito=r2(fac.total) - retenciones_de(fac), tercero_id=t),
        *await lineas_de_ingreso(db, fac),
        *await lineas_de_impuesto(db, fac),
        erp_motor.Linea("retefuente", debito=r2(fac.retencion_fuente), tercero_id=t),
        erp_motor.Linea("reteica", debito=r2(fac.retencion_ica), tercero_id=t),
        erp_motor.Linea("reteiva", debito=r2(fac.retencion_iva), tercero_id=t),
    ]
    return await erp_motor.asentar(
        db, empresa_id=fac.empresa_id, evento="VENTA_FACTURA", tipo=TipoComprobante.DIARIO,
        fecha=fac.fecha, concepto=f"Factura de venta {fac.numero} - {fac.cliente_nombre}",
        lineas=[l for l in lineas if l.debito or l.credito], usuario=usuario,
        documento_tipo="factura_cliente", documento_id=fac.id, documento_numero=fac.numero,
        centro_costo_id=fac.centro_costo_id, moneda=fac.moneda or "COP",
        tasa_cambio=fac.tasa_cambio or 1, permitir_generico=True)


# ─── Ajustes ──────────────────────────────────────────────────────────────────

import uuid  # noqa: E402

from sqlalchemy import delete, func  # noqa: E402

from app.infrastructure.models.erp_facturacion import (  # noqa: E402
    ERPLineaNotaCredito, ERPNotaCreditoCliente, ERPNotaDebitoCliente, ERPResolucionFacturacion,
)


async def saldo_actual(db: AsyncSession, fac: ERPFacturaCliente) -> Decimal:
    """Total − retenciones − pagos − notas crédito + notas débito, desde la base."""
    async def suma(col, *cond):
        return (await db.execute(select(func.coalesce(func.sum(col), 0)).where(*cond))).scalar()
    pagos = await suma(ERPPago.monto, ERPPago.factura_cliente_id == fac.id,
                       ERPPago.estado == EstadoPago.PROCESADO)
    nc = await suma(ERPNotaCreditoCliente.total, ERPNotaCreditoCliente.factura_id == fac.id)
    nd = await suma(ERPNotaDebitoCliente.total, ERPNotaDebitoCliente.factura_id == fac.id)
    return saldo_de(fac.total, retenciones_de(fac), pagos, nc, nd)


def _motivo(motivo: Optional[str], que: str) -> str:
    if not motivo or not motivo.strip():
        raise _rechazo(f"Indique el motivo para {que}.")
    return motivo.strip()


async def _reversar(db: AsyncSession, fac: ERPFacturaCliente, usuario: str, motivo: str) -> None:
    """Reversa el asiento vigente de la factura. El contrario entra hoy; con el
    período de hoy cerrado el motor rechaza y nada cambia."""
    if fac.comprobante_id:
        await erp_motor.reversar(db, fac.comprobante_id, usuario,
                                 f"Factura {fac.numero}: {motivo}")
        fac.comprobante_id = None


async def _recontabilizar(db: AsyncSession, fac: ERPFacturaCliente, usuario: str) -> None:
    comp = await contabilizar_factura(db, fac, usuario)
    fac.comprobante_id = comp.id
    fac.saldo = await saldo_actual(db, fac)


async def convertir_borrador(db: AsyncSession, fac: ERPFacturaCliente, motivo: Optional[str],
                             usuario: str) -> ERPFacturaCliente:
    await exigir_accion(db, fac, "convertir_borrador")
    motivo = _motivo(motivo, "volver la factura a borrador")
    await _reversar(db, fac, usuario, motivo)
    fac.estado, fac.saldo = EstadoFactura.BORRADOR, 0
    await historial(db, fac.id, "BORRADOR", usuario, motivo)
    return fac


async def anular(db: AsyncSession, fac: ERPFacturaCliente, motivo: Optional[str],
                 usuario: str) -> ERPFacturaCliente:
    await exigir_accion(db, fac, "anular")
    motivo = _motivo(motivo, "anular la factura")
    await _reversar(db, fac, usuario, motivo)
    fac.estado, fac.saldo = EstadoFactura.ANULADA, 0
    await historial(db, fac.id, "ANULACION", usuario, motivo)
    return fac


async def _resolucion_de_factura(db, fac: ERPFacturaCliente):
    """La resolución que numeró la factura, o una vigente si todavía no tiene
    número (un borrador clonado)."""
    if fac.resolucion_id:
        return await db.get(ERPResolucionFacturacion, fac.resolucion_id)
    try:
        res = await dian.resolucion_vigente(db, fac.empresa_id, RESOLUCION_DE[fac.tipo_documento])
        numero, res = await dian.tomar_numero(db, res.id)
    except dian.ResolucionInvalida as e:
        raise _rechazo(str(e))
    fac.numero = fac.numero_electronico = numero
    fac.resolucion_id = res.id
    return res


async def emitir_borrador(db: AsyncSession, fac: ERPFacturaCliente, usuario: str) -> ERPFacturaCliente:
    """Emite un borrador: el que se devolvió a borrador conserva su número; el
    clonado toma uno nuevo de la resolución. En ambos casos, asiento nuevo."""
    if fac.estado != EstadoFactura.BORRADOR:
        raise _rechazo("Solo se emite una factura en borrador.", 409)
    emp = await empresa_de(db, fac.empresa_id)
    res = await _resolucion_de_factura(db, fac)
    fac.cufe = _cufe(emp, fac, res)
    fac.estado, fac.estado_dian = EstadoFactura.EMITIDA, "POR_TRANSMITIR"
    await _recontabilizar(db, fac, usuario)
    await historial(db, fac.id, "EMISION", usuario, f"Factura {fac.numero} emitida",
                    {"total": str(fac.total)})
    return fac


async def editar_factura(db: AsyncSession, fac: ERPFacturaCliente, datos: FacturaVentaEntrada,
                         usuario: str) -> ERPFacturaCliente:
    """Edita una factura en borrador o una emitida libre.

    La emitida se reversa, se cambia y se vuelve a contabilizar con su mismo
    número; el borrador solo se cambia y sigue en borrador hasta que se emita.
    """
    await exigir_accion(db, fac, "editar")
    if datos.tipo_documento != fac.tipo_documento:
        raise _rechazo("El tipo de documento no se puede cambiar: define la numeración.")
    emp = await empresa_de(db, fac.empresa_id)
    p = await _preparar(db, emp, datos)
    emitida = fac.estado != EstadoFactura.BORRADOR
    antes = {"total": str(fac.total), "cliente": fac.cliente_nombre}
    if emitida:
        await _reversar(db, fac, usuario, "edición")
    _volcar(fac, datos, p)
    await _borrar_detalle(db, fac.id)
    await db.execute(delete(ERPLineaFacturaCliente).where(ERPLineaFacturaCliente.factura_id == fac.id))
    await _crear_lineas(db, fac, p)
    await db.flush()
    if emitida:
        fac.cufe = _cufe(emp, fac, await db.get(ERPResolucionFacturacion, fac.resolucion_id))
        await _recontabilizar(db, fac, usuario)
    await historial(db, fac.id, "EDICION", usuario, "Factura editada",
                    {"antes": antes, "despues": {"total": str(fac.total), "cliente": fac.cliente_nombre}})
    return fac


class NotaEntrada(BaseModel):
    valor: Decimal = Field(gt=0)                # base, sin impuesto
    tarifa_iva: Decimal = Field(Decimal(0), ge=0, le=100)
    # El impuesto que se devuelve. Sin él, se toma el impuesto de la factura con
    # esa tarifa (o el del catálogo de la empresa), para que la nota vaya a la
    # cuenta de devoluciones de ese impuesto y quede con su base.
    impuesto_id: Optional[int] = None
    motivo: str = ""
    concepto: Optional[str] = None              # código DIAN de la corrección
    fecha: date = Field(default_factory=date.today)


async def _impuesto_de_nota(db, fac: ERPFacturaCliente, datos: NotaEntrada) -> Optional[ERPTipoImpuesto]:
    """El impuesto de la nota: el indicado (de la empresa), o el de la factura
    con esa tarifa, o el del catálogo de la empresa con esa tarifa. Sin tarifa
    no hay impuesto."""
    if datos.impuesto_id:
        t = await db.get(ERPTipoImpuesto, datos.impuesto_id)
        if t is None or t.empresa_id not in (None, fac.empresa_id):
            raise _rechazo("Ese impuesto no existe en la empresa.")
        return t
    tarifa = Decimal(str(datos.tarifa_iva or 0))
    if tarifa <= 0:
        return None
    lineas = (await db.execute(select(ERPLineaFacturaCliente).where(
        ERPLineaFacturaCliente.factura_id == fac.id))).scalars().all()
    ids = {d.impuesto_id for det in (await detalle_impuestos(db, lineas)).values() for d in det}
    candidatos = (await db.execute(select(ERPTipoImpuesto).where(
        ERPTipoImpuesto.porcentaje == tarifa, ERPTipoImpuesto.activo.is_(True),
        ERPTipoImpuesto.empresa_id == fac.empresa_id).order_by(ERPTipoImpuesto.id))).scalars().all()
    de_factura = [t for t in candidatos if t.id in ids]
    iva = [t for t in candidatos if (t.tipo_texto or "IVA") == "IVA"]
    elegido = (de_factura or iva or [None])[0]
    if elegido is None and ids:
        # La factura usa un impuesto sin empresa (anterior a la migración).
        elegido = (await db.execute(select(ERPTipoImpuesto).where(
            ERPTipoImpuesto.id.in_(ids), ERPTipoImpuesto.porcentaje == tarifa))).scalars().first()
    return elegido


async def _numero_nota(db, fac, tipo: str):
    try:
        res = await dian.resolucion_vigente(db, fac.empresa_id, tipo)
        return await dian.tomar_numero(db, res.id)
    except dian.ResolucionInvalida as e:
        raise _rechazo(str(e))


async def aplicar_nota(db: AsyncSession, fac: ERPFacturaCliente, tipo: str, datos: NotaEntrada,
                       usuario: str):
    """Nota crédito (`CREDITO`) o débito (`DEBITO`) sobre una factura emitida.

    La nota crédito no puede dejar la factura por debajo de cero en lo
    facturado; si ya estaba cobrada, lo que sobra queda como saldo a favor del
    cliente, registrado en el historial, y la factura no se reabre.
    """
    credito = tipo == "CREDITO"
    await exigir_accion(db, fac, "nota_credito" if credito else "nota_debito")
    motivo = _motivo(datos.motivo, f"la nota {'crédito' if credito else 'débito'}")
    base = r2(datos.valor)
    impuesto = await _impuesto_de_nota(db, fac, datos)
    tarifa = Decimal(str(impuesto.porcentaje)) if impuesto is not None else datos.tarifa_iva
    datos = datos.model_copy(update={"tarifa_iva": tarifa})
    iva = r2(base * datos.tarifa_iva / 100)
    total = base + iva
    if credito:
        previas = (await db.execute(select(func.coalesce(func.sum(ERPNotaCreditoCliente.total), 0))
                                    .where(ERPNotaCreditoCliente.factura_id == fac.id))).scalar()
        if r2(previas) + total > r2(fac.total):
            raise _rechazo(f"La nota supera lo facturado: se pueden acreditar hasta "
                           f"{r2(fac.total) - r2(previas)}.")
    numero, res = await _numero_nota(db, fac, "NOTA_CREDITO" if credito else "NOTA_DEBITO")
    emp = await empresa_de(db, fac.empresa_id)
    cude = dian.codigo_unico(numero, datos.fecha, dian.hora_colombia(datetime.now(timezone.utc)),
                             base, iva, 0, 0, total, emp.nit, fac.cliente_nit,
                             res.clave_tecnica, res.ambiente)
    comun = dict(empresa_id=fac.empresa_id, numero=numero, resolucion_id=res.id, factura_id=fac.id,
                 fecha=datos.fecha, motivo=motivo, subtotal=base, total_impuestos=iva, total=total,
                 cude=cude, creado_por=usuario)
    if credito:
        nota = ERPNotaCreditoCliente(concepto=datos.concepto or "1", origen="ERP", **comun)
        nota.lineas = [ERPLineaNotaCredito(descripcion=motivo[:300], cantidad=1, precio_unitario=base,
                                           tarifa_iva=datos.tarifa_iva, subtotal=base,
                                           impuesto=iva, total=total)]
    else:
        nota = ERPNotaDebitoCliente(concepto=datos.concepto or "4", **comun)
    db.add(nota)
    await db.flush()

    lineas = [erp_motor.Linea("cartera", **({"credito": total} if credito else {"debito": total}),
                              tercero_id=fac.tercero_id),
              erp_motor.Linea("ingreso", **({"debito": base} if credito else {"credito": base}),
                              tercero_id=fac.tercero_id)]
    if iva:
        from app.core.erp_impuestos import papel_impuesto
        lineas.append(erp_motor.Linea(
            papel_impuesto(impuesto.tipo_texto if impuesto is not None else "IVA", venta=True),
            **({"debito": iva} if credito else {"credito": iva}), tercero_id=fac.tercero_id,
            impuesto_id=impuesto.id if impuesto is not None else None, base=base))
    comp = await erp_motor.asentar(
        db, empresa_id=fac.empresa_id, evento="VENTA_NOTA_CREDITO" if credito else "VENTA_NOTA_DEBITO",
        tipo=TipoComprobante.DIARIO, fecha=datos.fecha,
        concepto=f"Nota {'crédito' if credito else 'débito'} {numero} a la factura {fac.numero}",
        lineas=lineas, usuario=usuario, documento_tipo="nota_credito" if credito else "nota_debito",
        documento_id=nota.id, documento_numero=numero, centro_costo_id=fac.centro_costo_id,
        permitir_generico=True)
    nota.comprobante_id = comp.id

    nuevo = await saldo_actual(db, fac)
    a_favor = -nuevo if nuevo < 0 else Decimal(0)
    fac.saldo = max(nuevo, Decimal(0))
    if not credito and fac.estado == EstadoFactura.PAGADA and fac.saldo > 0:
        fac.estado = EstadoFactura.PARCIALMENTE_PAGADA
    await historial(db, fac.id, "NOTA_CREDITO" if credito else "NOTA_DEBITO", usuario,
                    f"Nota {numero} por {total}: {motivo}",
                    {"nota_id": nota.id, "total": str(total), "saldo": str(fac.saldo),
                     "saldo_a_favor": str(a_favor)})
    return nota


# Conceptos con que se sugieren las retenciones de una venta.
CONCEPTO_RETEFUENTE = "Servicios generales"


async def sugerir_retenciones(db: AsyncSession, fac: ERPFacturaCliente,
                              concepto: str = CONCEPTO_RETEFUENTE) -> dict:
    """Lo que el sistema calcula que el cliente retendría, con el porqué de cada
    valor. Solo hay retención si el cliente es agente de retención."""
    from app.core import erp_impuestos

    tercero = await db.get(ERPTercero, fac.tercero_id) if fac.tercero_id else None
    if tercero is None or not (tercero.agente_retencion or tercero.gran_contribuyente):
        motivo = "El cliente no es agente de retención: no practica retenciones."
        return {k: {"valor": "0.00", "motivo": motivo} for k in ("fuente", "ica", "iva")}
    salida = {}
    for clave, impuesto, conc, base in (("fuente", "RETEFUENTE", concepto, fac.subtotal),
                                        ("ica", "RETEICA", "General", fac.subtotal),
                                        ("iva", "RETEIVA", "General", fac.total_impuestos)):
        r = await erp_impuestos.calcular(db, empresa_id=fac.empresa_id, impuesto=impuesto,
                                         concepto=conc, base=base, fecha=fac.fecha, tercero=tercero,
                                         codigo_municipio=tercero.codigo_municipio)
        salida[clave] = {"valor": str(r2(r.valor)), "motivo": r.motivo}
    return salida


class RetencionesEntrada(BaseModel):
    retencion_fuente: Decimal = Field(Decimal(0), ge=0)
    retencion_ica: Decimal = Field(Decimal(0), ge=0)
    retencion_iva: Decimal = Field(Decimal(0), ge=0)


async def editar_retenciones(db: AsyncSession, fac: ERPFacturaCliente, datos: RetencionesEntrada,
                             usuario: str) -> ERPFacturaCliente:
    """Registra lo que el cliente retuvo. Si difiere de lo sugerido queda marcado
    como editado a mano, con el antes y el después en el historial."""
    await exigir_accion(db, fac, "editar_retenciones")
    nuevas = {k: r2(getattr(datos, k)) for k in ("retencion_fuente", "retencion_ica", "retencion_iva")}
    if sum(nuevas.values()) > r2(fac.total):
        raise _rechazo("Las retenciones no pueden superar el total de la factura.")
    sugeridas = await sugerir_retenciones(db, fac)
    sugerido = {"retencion_fuente": r2(sugeridas["fuente"]["valor"]),
                "retencion_ica": r2(sugeridas["ica"]["valor"]),
                "retencion_iva": r2(sugeridas["iva"]["valor"])}
    antes = {k: str(r2(getattr(fac, k))) for k in nuevas}
    await _reversar(db, fac, usuario, "cambio de retenciones")
    for k, v in nuevas.items():
        setattr(fac, k, v)
    fac.retenciones_editadas = nuevas != sugerido
    await _recontabilizar(db, fac, usuario)
    await historial(db, fac.id, "RETENCIONES", usuario,
                    "Retenciones modificadas a mano" if fac.retenciones_editadas
                    else "Retenciones registradas según el cálculo",
                    {"antes": antes, "despues": {k: str(v) for k, v in nuevas.items()},
                     "sugerido": {k: str(v) for k, v in sugerido.items()}})
    return fac


async def castigar(db: AsyncSession, fac: ERPFacturaCliente, motivo: Optional[str],
                   usuario: str) -> ERPFacturaCliente:
    """«Cerrar sin pago»: el saldo se da por perdido contra el gasto de castigo."""
    await exigir_accion(db, fac, "cerrar_sin_pago")
    motivo = _motivo(motivo, "cerrar la factura sin pago")
    saldo = r2(fac.saldo)
    comp = await erp_motor.asentar(
        db, empresa_id=fac.empresa_id, evento="CASTIGO_CARTERA", tipo=TipoComprobante.DIARIO,
        fecha=date.today(), concepto=f"Castigo de cartera factura {fac.numero}: {motivo}",
        lineas=[erp_motor.Linea("gasto_castigo", debito=saldo, tercero_id=fac.tercero_id),
                erp_motor.Linea("cartera", credito=saldo, tercero_id=fac.tercero_id),
                erp_motor.Linea("control_castigo", debito=saldo, tercero_id=fac.tercero_id),
                erp_motor.Linea("contra_castigo", credito=saldo, tercero_id=fac.tercero_id)],
        usuario=usuario, documento_tipo="castigo", documento_id=fac.id,
        documento_numero=fac.numero, centro_costo_id=fac.centro_costo_id,
        permitir_generico=True)
    fac.estado, fac.saldo = EstadoFactura.CASTIGADA, 0
    fac.cerrada_motivo, fac.cerrada_por = motivo, usuario
    fac.cerrada_en = datetime.now(timezone.utc)
    await historial(db, fac.id, "CASTIGO", usuario, f"Castigo por {saldo}: {motivo}",
                    {"monto": str(saldo), "comprobante_id": comp.id})
    return fac


async def clonar(db: AsyncSession, fac: ERPFacturaCliente, usuario: str) -> ERPFacturaCliente:
    """Un borrador nuevo con los mismos datos y líneas: sin número (toma uno al
    emitirse), sin pagos, sin retenciones y con la fecha de hoy."""
    hoy = date.today()
    plazo = (fac.fecha_vencimiento - fac.fecha) if fac.fecha_vencimiento and fac.fecha else timedelta(0)
    nueva = ERPFacturaCliente(
        empresa_id=fac.empresa_id, numero=f"BORRADOR-{uuid.uuid4().hex[:12]}",
        tipo_documento=fac.tipo_documento, estado=EstadoFactura.BORRADOR,
        tercero_id=fac.tercero_id, vendedor_id=fac.vendedor_id, cliente_nombre=fac.cliente_nombre,
        cliente_nit=fac.cliente_nit, cliente_email=fac.cliente_email, fecha=hoy,
        fecha_vencimiento=hoy + plazo, subtotal=fac.subtotal, descuento=fac.descuento,
        total_impuestos=fac.total_impuestos, total=fac.total, saldo=0, moneda=fac.moneda,
        centro_costo_id=fac.centro_costo_id, proyecto_id=fac.proyecto_id, concepto=fac.concepto,
        observaciones=fac.observaciones, notas_adicionales=fac.notas_adicionales,
        remision=fac.remision, forma_pago=fac.forma_pago, medio_pago=fac.medio_pago,
        retencion_fuente=0, retencion_ica=0, retencion_iva=0, origen="ERP")
    db.add(nueva)
    await db.flush()
    originales = list((await db.execute(select(ERPLineaFacturaCliente).where(
        ERPLineaFacturaCliente.factura_id == fac.id).order_by(ERPLineaFacturaCliente.id))).scalars())
    detalle = await detalle_impuestos(db, originales)
    for l in originales:
        copia = ERPLineaFacturaCliente(
            factura_id=nueva.id, referencia=l.referencia, item_id=l.item_id, descripcion=l.descripcion,
            cantidad=l.cantidad, precio_unitario=l.precio_unitario, descuento_pct=l.descuento_pct,
            impuesto_id=l.impuesto_id, subtotal=l.subtotal, total_impuesto=l.total_impuesto,
            total=l.total, cuenta_id=l.cuenta_id, centro_costo_id=l.centro_costo_id)
        db.add(copia)
        await db.flush()
        for d in detalle.get(l.id, []):
            db.add(ERPLineaImpuesto(documento_tipo=DOC_FACTURA_VENTA, linea_id=copia.id,
                                    impuesto_id=d.impuesto_id, base=d.base, tarifa=d.tarifa,
                                    valor=d.valor))
    await db.flush()
    await historial(db, nueva.id, "CLONACION", usuario, f"Clonada de la factura {fac.numero}",
                    {"origen_id": fac.id})
    return nueva
