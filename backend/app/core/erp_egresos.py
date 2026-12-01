"""
Comprobantes de egreso del ERP (Gastos · Pagos).

Un solo lugar para todo el dinero que sale de la empresa hacia proveedores y
gastos:

  * **Pago a facturas**: el dinero se reparte entre una o varias facturas de
    proveedor (pagos totales o abonos). Las retenciones viven en la factura.
  * **Anticipo a proveedor**: dinero entregado antes de recibir la factura. Es
    un ACTIVO (133005), no un gasto; deja un saldo por legalizar que después se
    aplica a sus facturas.
  * **Pago a cuentas contables**: un gasto sin factura causada (honorarios,
    arriendo, servicios); la cuenta del débito la elige quien registra, con IVA
    descontable opcional y retenciones practicadas.

`POST /erp/pagos` de tipo pago también termina aquí, así que todo pago a
proveedor tiene su egreso, su consecutivo, su asiento y su movimiento bancario.

Cada factura pagada es un `ERPPago` con `egreso_id`: la factura sigue leyendo
sus pagos para su saldo sin saber de egresos.

Es el espejo de `erp_recibos.py`: mismo modelo, mismas reglas de bloqueo,
mismo patrón de anulación. Orden de bloqueo en todo el módulo: egreso → cuenta
bancaria → facturas (por id ascendente), para no cruzarse en un interbloqueo.

Nada de aquí hace commit: lo hace quien llama, y un rechazo deshace todo
(egreso, asiento, movimiento, consecutivo y saldos).

No importa nada del WMS, del POS ni de reencauche.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Dict, List, Literal, Optional, Sequence

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import erp_impuestos, erp_motor
from app.core.erp_recibos import _candidatos_nit, identificacion_normalizada
from app.core.erp_ventas import _rechazo, empresa_de, r2, valor_catalogo
from app.infrastructure.models.erp import (
    ERPCentroCosto, ERPComprobante, ERPCuentaBancaria, ERPFacturaProveedor,
    ERPMovimientoBancario, ERPPlanCuenta, ERPPago, ERPTipoImpuesto, EstadoComprobante,
    EstadoFactura, EstadoPago, TipoComprobante, TipoMovimientoBancario, TipoPago,
)
from app.infrastructure.models.erp_egresos import (
    ERPComprobanteEgreso, ERPEgresoComentario, ERPEgresoLinea, ERPEgresoRetencion,
)
from app.infrastructure.models.erp_nucleo import ERPTercero

# Talonario propio. No es el «CE» de los comprobantes contables de egreso: ese
# lo consumen también los reversos y otros documentos, y los egresos quedarían
# con huecos.
PREFIJO_EGRESO = "CEG"

# Tipo de retención → papel del motor contable.
PAPEL_RETENCION = {"RETEFUENTE": "retefuente", "RETEIVA": "reteiva", "RETEICA": "reteica"}
# El concepto cuando quien registra no elige uno.
CONCEPTO_POR_DEFECTO = {"RETEFUENTE": "Servicios generales", "RETEIVA": "General", "RETEICA": "General"}
NOMBRE_RETENCION = {"RETEFUENTE": "Retención en la fuente", "RETEIVA": "Retención de IVA",
                    "RETEICA": "Retención de ICA"}

EVENTO_DE = {"PAGO_FACTURA": "PAGO_PROVEEDOR", "ANTICIPO": "ANTICIPO_PROVEEDOR",
             "CUENTAS": "OTRO_EGRESO"}
NOMBRE_TIPO = {"PAGO_FACTURA": "Pago a facturas de proveedor", "ANTICIPO": "Anticipo a proveedor",
               "CUENTAS": "Pago a cuentas contables"}

# Facturas de proveedor que admiten pagos. BORRADOR también, si ya está
# contabilizada: así quedaban las que creaba `POST /erp/cxp/facturas` antes de
# este submódulo (el arranque las corrige; ver `corregir_estados_borrador`).
PAGABLES = (EstadoFactura.EMITIDA, EstadoFactura.PARCIALMENTE_PAGADA, EstadoFactura.VENCIDA)


async def numero_egreso(db: AsyncSession, empresa_id: int, anio: int) -> str:
    """El siguiente número del talonario de egresos (CEG-AAAA-NNNNNN)."""
    return await erp_motor.siguiente_numero(db, empresa_id, None, anio, prefijo=PREFIJO_EGRESO)


# ─── Factura de proveedor: tercero, saldo y estado ────────────────────────────

def _misma_parte(fp: ERPFacturaProveedor, tercero: Optional[ERPTercero]) -> bool:
    if tercero is None:
        return False
    if fp.tercero_id is not None:
        return fp.tercero_id == tercero.id
    return identificacion_normalizada(fp.proveedor_nit) in _candidatos_nit(tercero)


def _asiento_de_compra(fp_numero, fp_empresa):
    """La condición «esta factura tiene su asiento de compra». La factura de
    proveedor todavía no guarda `comprobante_id`: el asiento se reconoce por su
    evento y su referencia, que es el número del proveedor."""
    return exists().where(
        ERPComprobante.evento == "COMPRA_FACTURA",
        ERPComprobante.referencia == fp_numero,
        ERPComprobante.empresa_id == fp_empresa,
        ERPComprobante.estado != EstadoComprobante.BORRADOR)


async def _contabilizada(db: AsyncSession, fp: ERPFacturaProveedor) -> bool:
    if fp.comprobante_id:
        return True
    return bool((await db.execute(select(
        _asiento_de_compra(fp.numero_proveedor, fp.empresa_id)))).scalar())


async def _pagable(db: AsyncSession, fp: ERPFacturaProveedor) -> bool:
    if fp.estado in PAGABLES:
        return True
    return fp.estado == EstadoFactura.BORRADOR and await _contabilizada(db, fp)


async def saldo_proveedor(db: AsyncSession, fp: ERPFacturaProveedor) -> Decimal:
    """Neto a pagar − pagos vigentes (de egresos y de anticipos) − notas
    crédito y de ajuste vigentes + notas débito vigentes.

    Se calcula desde los pagos y las notas, no se lee de `saldo`: la ruta
    anterior truncaba un sobrepago a cero y la columna dejó de coincidir con lo
    pagado. De cada nota cuenta la parte aplicada a la factura (`valor_aplicado`);
    lo que una nota crédito excede queda como saldo a favor del proveedor.
    """
    from sqlalchemy import case
    from app.infrastructure.models.erp_compras import ERPNotaCompra

    pagado = (await db.execute(select(func.coalesce(func.sum(ERPPago.monto), 0)).where(
        ERPPago.factura_proveedor_id == fp.id, ERPPago.estado == EstadoPago.PROCESADO))).scalar()
    notas = (await db.execute(select(func.coalesce(func.sum(case(
        (ERPNotaCompra.tipo == "DEBITO", ERPNotaCompra.valor_aplicado),
        else_=-ERPNotaCompra.valor_aplicado)), 0)).where(
        ERPNotaCompra.factura_id == fp.id, ERPNotaCompra.estado == "VIGENTE"))).scalar()
    return r2(fp.neto_pagar) - r2(pagado) + r2(notas)


def _texto_estado(fp: ERPFacturaProveedor) -> str:
    return fp.estado.value.lower().replace("_", " ")


async def _actualizar_factura(db: AsyncSession, fp: ERPFacturaProveedor) -> None:
    """Saldo y estado de pago de la factura según sus pagos vigentes. Una
    anulada o castigada no cambia de estado por un pago."""
    if fp.estado in (EstadoFactura.ANULADA, EstadoFactura.CASTIGADA):
        return
    fp.saldo = max(await saldo_proveedor(db, fp), Decimal(0))
    if fp.saldo <= 0:
        fp.estado = EstadoFactura.PAGADA
    else:
        con_pagos = (await db.execute(select(ERPPago.id).where(
            ERPPago.factura_proveedor_id == fp.id,
            ERPPago.estado == EstadoPago.PROCESADO).limit(1))).first() is not None
        fp.estado = EstadoFactura.PARCIALMENTE_PAGADA if con_pagos else EstadoFactura.EMITIDA


async def tercero_de_factura(db: AsyncSession, fp: ERPFacturaProveedor) -> Optional[ERPTercero]:
    """El tercero de la factura o, si es antigua y no lo tiene, el de su NIT."""
    if fp.tercero_id:
        return await db.get(ERPTercero, fp.tercero_id)
    nit = identificacion_normalizada(fp.proveedor_nit)
    if not nit or fp.empresa_id is None:
        return None
    # El NIT en la factura puede traer el dígito de verificación pegado.
    return (await db.execute(select(ERPTercero).where(
        ERPTercero.empresa_id == fp.empresa_id, ERPTercero.activo.is_(True),
        or_(ERPTercero.numero_identificacion == nit,
            func.concat(ERPTercero.numero_identificacion,
                        func.coalesce(ERPTercero.digito_verificacion, "")) == nit))
        .order_by(ERPTercero.id).limit(1))).scalar_one_or_none()


# ─── Entradas ─────────────────────────────────────────────────────────────────

class AplicacionEntrada(BaseModel):
    factura_id: int
    monto: Optional[Decimal] = None          # vacío o cero: no se paga nada


class LineaCuentaEntrada(BaseModel):
    cuenta_id: int
    descripcion: Optional[str] = Field(None, max_length=300)
    cantidad: Decimal = Decimal(1)
    valor_unitario: Decimal
    impuesto_id: Optional[int] = None        # IVA descontable, opcional
    centro_costo_id: Optional[int] = None


class RetencionEntrada(BaseModel):
    tipo: Literal["RETEFUENTE", "RETEIVA", "RETEICA"]
    concepto: Optional[str] = Field(None, max_length=150)
    base: Optional[Decimal] = None           # por omisión, la base del egreso
    porcentaje: Optional[Decimal] = None     # por omisión, el de la regla vigente
    valor: Optional[Decimal] = None          # por omisión, base × porcentaje
    asumida: bool = False


class EgresoEntrada(BaseModel):
    """Lo que manda el formulario «+ Nuevo pago»."""
    empresa_id: Optional[int] = None
    tipo_egreso: Literal["PAGO_FACTURA", "ANTICIPO", "CUENTAS"]
    tercero_id: Optional[int] = None
    cuenta_bancaria_id: Optional[int] = None
    fecha: date = Field(default_factory=date.today)
    forma_pago: Optional[str] = None
    medio_pago: Optional[str] = None
    moneda: str = "COP"
    centro_costo_id: Optional[int] = None
    referencia: Optional[str] = Field(None, max_length=200)
    notas_adicionales: Optional[str] = None      # se imprimen en el PDF
    comentario: Optional[str] = None             # interno, no se imprime
    facturas: List[AplicacionEntrada] = []       # PAGO_FACTURA
    valor: Optional[Decimal] = None              # ANTICIPO: valor bruto entregado
    lineas: List[LineaCuentaEntrada] = []        # CUENTAS
    retenciones: List[RetencionEntrada] = []     # ANTICIPO y CUENTAS
    # El egreso deja la cuenta en negativo: se guarda solo si quien registra lo
    # confirmó. Un sobregiro real no se puede bloquear, pero tampoco debe pasar
    # sin que nadie lo vea.
    confirmar_sobregiro: bool = False

    @field_validator("moneda")
    @classmethod
    def _moneda(cls, v: str) -> str:
        v = (v or "COP").strip().upper()
        if not re.fullmatch(r"[A-Z]{3}", v):
            raise ValueError("La moneda va con su código ISO de tres letras, por ejemplo COP.")
        return v


# ─── Validaciones comunes ─────────────────────────────────────────────────────

async def _tercero(db: AsyncSession, empresa_id: int, tercero_id: Optional[int]) -> ERPTercero:
    if not tercero_id:
        raise _rechazo("Elija el proveedor: todo egreso pertenece a un tercero registrado.")
    t = await db.get(ERPTercero, tercero_id)
    if t is None or t.empresa_id != empresa_id or not t.activo:
        raise _rechazo("Ese proveedor no existe en la empresa o está inactivo. Elija un tercero "
                       "registrado.")
    return t


async def _cuenta_bloqueada(db: AsyncSession, cuenta_id: Optional[int],
                            empresa_id: int) -> ERPCuentaBancaria:
    if not cuenta_id:
        raise _rechazo("Elija la cuenta bancaria o caja de donde sale el dinero.")
    cuenta = (await db.execute(select(ERPCuentaBancaria).where(
        ERPCuentaBancaria.id == cuenta_id).with_for_update()
        .execution_options(populate_existing=True))).scalar_one_or_none()
    if cuenta is None or not cuenta.activo or cuenta.empresa_id not in (None, empresa_id):
        raise _rechazo("La cuenta bancaria no existe o no pertenece a la empresa.")
    return cuenta


async def _centro_costo(db: AsyncSession, centro_id: Optional[int], empresa_id: int) -> None:
    if centro_id:
        cc = await db.get(ERPCentroCosto, centro_id)
        if cc is None or not cc.activo or cc.empresa_id not in (None, empresa_id):
            raise _rechazo("El centro de costo no existe o no pertenece a la empresa.")


async def _facturas_bloqueadas(db: AsyncSession, ids: Sequence[int]) -> Dict[int, ERPFacturaProveedor]:
    """Bloquea las facturas en orden ascendente de id: dos egresos que pagan las
    mismas facturas las toman en el mismo orden y no se bloquean mutuamente."""
    salida: Dict[int, ERPFacturaProveedor] = {}
    for fid in sorted(set(ids)):
        fp = (await db.execute(select(ERPFacturaProveedor).where(
            ERPFacturaProveedor.id == fid).with_for_update()
            .execution_options(populate_existing=True))).scalar_one_or_none()
        if fp is None or not fp.activo:
            raise _rechazo(f"La factura de proveedor {fid} no existe.")
        salida[fid] = fp
    return salida


# ─── Retenciones ──────────────────────────────────────────────────────────────

async def sugerir_retencion(db: AsyncSession, empresa_id: int, tercero: Optional[ERPTercero],
                            tipo: str, concepto: Optional[str], base, fecha: date) -> dict:
    """Lo que la configuración fiscal dice que la empresa debe retener al
    proveedor sobre esa base, con el porqué (base mínima, autorretenedor,
    exento, municipio)."""
    base = r2(base)
    conc = concepto or CONCEPTO_POR_DEFECTO[tipo]
    r = await erp_impuestos.calcular(db, empresa_id=empresa_id, impuesto=tipo, concepto=conc,
                                     base=base, fecha=fecha, tercero=tercero,
                                     codigo_municipio=tercero.codigo_municipio if tercero else None)
    return {"porcentaje": Decimal(str(r.tarifa or 0)) if r.valor else Decimal(0),
            "valor": r2(r.valor), "motivo": r.motivo, "regla_id": r.regla_id,
            "bloqueado": r.bloqueado}


async def conceptos_retencion(db: AsyncSession, empresa_id: int) -> Dict[str, List[str]]:
    from app.core.erp_recibos import conceptos_retencion as conceptos
    return await conceptos(db, empresa_id)


async def _calcular_retenciones(db: AsyncSession, empresa_id: int, tercero: ERPTercero,
                                entradas: Sequence[RetencionEntrada], bases: Dict[str, Decimal],
                                fecha: date) -> List[ERPEgresoRetencion]:
    """`bases` es la base por omisión de cada tipo: el subtotal sin IVA para
    ReteFuente y ReteICA, el IVA para ReteIVA."""
    if any(e.asumida for e in entradas) and not await erp_impuestos.asumidas_habilitadas(db):
        raise _rechazo("Las retenciones asumidas están inactivas. Actívelas en Tributación → "
                       "Configuración avanzada.")
    salida = []
    for e in entradas:
        base = r2(e.base if e.base is not None else bases.get(e.tipo, Decimal(0)))
        if base <= 0:
            raise _rechazo(f"La base de la {NOMBRE_RETENCION[e.tipo].lower()} debe ser mayor que cero.")
        sugerida = await sugerir_retencion(db, empresa_id, tercero, e.tipo, e.concepto, base, fecha)
        if sugerida["bloqueado"] and e.porcentaje is None and e.valor is None:
            # La regla no se puede liquidar (p. ej., falta la UVT del año):
            # guardar cero sería practicar una retención que no es la de la norma.
            raise _rechazo(sugerida["motivo"])
        pct = Decimal(str(e.porcentaje)) if e.porcentaje is not None else sugerida["porcentaje"]
        if pct < 0 or pct > 100:
            raise _rechazo("El porcentaje de una retención debe estar entre 0 % y 100 %.")
        valor = r2(e.valor) if e.valor is not None else r2(base * pct / 100)
        if valor < 0:
            raise _rechazo("Una retención no puede ser negativa.")
        if valor == 0:
            continue
        editada = (pct != sugerida["porcentaje"]) or (valor != r2(base * sugerida["porcentaje"] / 100))
        salida.append(ERPEgresoRetencion(tipo=e.tipo, concepto=e.concepto, base=base,
                                         porcentaje=pct, valor=valor, editada=editada,
                                         asumida=e.asumida))
    return salida


# ─── Crear ────────────────────────────────────────────────────────────────────

async def _lineas_cuentas(db: AsyncSession, emp_id: int, entradas: Sequence[LineaCuentaEntrada]):
    """Valida las líneas de «Pago a cuentas contables» y calcula su IVA.
    Devuelve (líneas, impuestos por id)."""
    if not entradas:
        raise _rechazo("Agregue al menos una cuenta contable con su valor.")
    ids_imp = {ln.impuesto_id for ln in entradas if ln.impuesto_id}
    impuestos: Dict[int, ERPTipoImpuesto] = {}
    if ids_imp:
        impuestos = {t.id: t for t in (await db.execute(select(ERPTipoImpuesto).where(
            ERPTipoImpuesto.id.in_(ids_imp)))).scalars().all() if t.empresa_id in (None, emp_id)}
        if ids_imp - set(impuestos):
            raise _rechazo(f"No existe el impuesto {sorted(ids_imp - set(impuestos))[0]} en la empresa.")
    salida = []
    for ln in entradas:
        cantidad, unitario = Decimal(str(ln.cantidad)), r2(ln.valor_unitario)
        if cantidad <= 0 or unitario <= 0:
            raise _rechazo("La cantidad y el valor de cada línea deben ser mayores que cero.")
        cta = await db.get(ERPPlanCuenta, ln.cuenta_id)
        if cta is None or cta.empresa_id not in (None, emp_id) or cta.activo is False:
            raise _rechazo("Esa cuenta contable no existe en la empresa.")
        if not cta.acepta_movimientos:
            raise _rechazo(f"La cuenta {cta.codigo} es agrupadora y no recibe movimiento. "
                           f"Elija una subcuenta.")
        await _centro_costo(db, ln.centro_costo_id, emp_id)
        subtotal = r2(cantidad * unitario)
        imp = impuestos.get(ln.impuesto_id) if ln.impuesto_id else None
        valor_imp = r2(subtotal * Decimal(str(imp.porcentaje or 0)) / 100) if imp else Decimal(0)
        salida.append(ERPEgresoLinea(cuenta_id=cta.id, descripcion=ln.descripcion, cantidad=cantidad,
                                     valor_unitario=unitario, impuesto_id=imp.id if imp else None,
                                     valor_impuesto=valor_imp, subtotal=subtotal,
                                     centro_costo_id=ln.centro_costo_id))
    return salida, impuestos


async def crear(db: AsyncSession, datos: EgresoEntrada, usuario: str) -> ERPComprobanteEgreso:
    """Valida, numera, contabiliza y guarda un comprobante de egreso.

    Si el egreso deja la cuenta en negativo y no viene `confirmar_sobregiro`,
    responde 409 con `requiere_confirmacion`; confirmado, se guarda y el egreso
    lleva la advertencia en `advertencias`.
    """
    emp = await empresa_de(db, datos.empresa_id)
    tipo = datos.tipo_egreso

    # 1. Proveedor, período y datos generales.
    tercero = await _tercero(db, emp.id, datos.tercero_id)
    if not datos.cuenta_bancaria_id:
        raise _rechazo("Elija la cuenta bancaria o caja de donde sale el dinero.")
    await erp_motor.exigir_periodo_abierto(db, emp.id, datos.fecha)
    forma = await valor_catalogo(db, "FORMA_PAGO", datos.forma_pago, "forma de pago")
    medio = await valor_catalogo(db, "MEDIO_PAGO", datos.medio_pago, "medio de pago")
    await _centro_costo(db, datos.centro_costo_id, emp.id)

    # 2. La cuenta, bloqueada antes que las facturas.
    cuenta = await _cuenta_bloqueada(db, datos.cuenta_bancaria_id, emp.id)
    if (cuenta.moneda or "COP") != datos.moneda:
        raise _rechazo(f"La cuenta {cuenta.numero} maneja {cuenta.moneda}; el egreso es en {datos.moneda}.")

    # 3. Lo que depende del tipo.
    aplicaciones: List[tuple] = []          # (factura, monto)
    lineas_cuentas: List[ERPEgresoLinea] = []
    impuestos: Dict[int, ERPTipoImpuesto] = {}
    bases: Dict[str, Decimal] = {}
    if tipo == "PAGO_FACTURA":
        if datos.lineas or datos.valor:
            raise _rechazo("Un pago a facturas solo lleva facturas con su monto a pagar.")
        if datos.retenciones:
            raise _rechazo("En un pago a facturas las retenciones se registran en la factura de "
                           "compra, no en el egreso.")
        con_monto = [a for a in datos.facturas if a.monto is not None and r2(a.monto) != 0]
        if not con_monto:
            raise _rechazo("Indique el monto a pagar de al menos una factura.")
        ids = [a.factura_id for a in con_monto]
        if len(ids) != len(set(ids)):
            raise _rechazo("Una factura aparece dos veces en el egreso.")
        facturas = await _facturas_bloqueadas(db, ids)
        for a in con_monto:
            fp, monto = facturas[a.factura_id], r2(a.monto)
            if monto <= 0:
                raise _rechazo(f"El monto a pagar de la factura {fp.numero_proveedor} debe ser mayor "
                               "que cero.")
            if fp.empresa_id != emp.id:
                raise _rechazo(f"La factura {fp.numero_proveedor} no es de esta empresa.")
            if not await _pagable(db, fp):
                raise _rechazo(f"La factura {fp.numero_proveedor} está {_texto_estado(fp)}: no admite "
                               "pagos.")
            if not _misma_parte(fp, tercero):
                raise _rechazo(f"La factura {fp.numero_proveedor} no es de {tercero.razon_social}.")
            if (fp.moneda or "COP") != datos.moneda:
                raise _rechazo(f"La factura {fp.numero_proveedor} está en {fp.moneda}; el egreso es en "
                               f"{datos.moneda}.")
            saldo = await saldo_proveedor(db, fp)
            if monto > saldo:
                raise _rechazo(f"El pago supera el saldo de la factura {fp.numero_proveedor}. "
                               f"Se pueden pagar hasta {max(saldo, Decimal(0))}.")
            aplicaciones.append((fp, monto))
        bruto = sum((m for _, m in aplicaciones), Decimal(0))
    elif tipo == "ANTICIPO":
        if datos.facturas or datos.lineas:
            raise _rechazo("Un anticipo no se cruza con facturas al entregarlo: se aplica después "
                           "desde la factura de compra.")
        bruto = r2(datos.valor)
        if bruto <= 0:
            raise _rechazo("El valor del anticipo debe ser mayor que cero.")
        bases = {"RETEFUENTE": bruto, "RETEICA": bruto}
    else:   # CUENTAS
        if datos.facturas or datos.valor:
            raise _rechazo("Un pago a cuentas contables se registra con sus cuentas, no con facturas.")
        lineas_cuentas, impuestos = await _lineas_cuentas(db, emp.id, datos.lineas)
        subtotal = sum((l.subtotal for l in lineas_cuentas), Decimal(0))
        iva = sum((l.valor_impuesto for l in lineas_cuentas), Decimal(0))
        bruto = subtotal + iva
        bases = {"RETEFUENTE": subtotal, "RETEICA": subtotal, "RETEIVA": iva}

    # 4. Retenciones y neto.
    retenciones = (await _calcular_retenciones(db, emp.id, tercero, datos.retenciones, bases, datos.fecha)
                   if tipo != "PAGO_FACTURA" else [])
    total_ret = sum((r.valor for r in retenciones if not r.asumida), Decimal(0))
    total_asum = sum((r.valor for r in retenciones if r.asumida), Decimal(0))
    neto = bruto - total_ret
    if neto <= 0:
        raise _rechazo("Las retenciones no pueden igualar ni superar el valor del egreso.")

    # 5. Sobregiro: se advierte y se guarda solo con confirmación.
    saldo_nuevo = r2(cuenta.saldo_contable) - neto
    advertencias: List[str] = []
    if saldo_nuevo < 0:
        aviso = (f"La cuenta {cuenta.numero} queda con saldo contable de {saldo_nuevo} "
                 f"después de este egreso.")
        if not datos.confirmar_sobregiro:
            from fastapi import HTTPException
            raise HTTPException(409, {"mensaje": aviso + " Confirme para guardarlo.",
                                      "requiere_confirmacion": True,
                                      "saldo_resultante": str(saldo_nuevo)})
        advertencias.append(aviso)

    # 6. El documento.
    egr = ERPComprobanteEgreso(
        empresa_id=emp.id, numero=await numero_egreso(db, emp.id, datos.fecha.year),
        tipo_egreso=tipo, tercero_id=tercero.id, proveedor_nombre=tercero.razon_social or "",
        proveedor_nit=tercero.numero_identificacion, cuenta_bancaria_id=cuenta.id,
        fecha=datos.fecha, forma_pago=forma, medio_pago=medio, moneda=datos.moneda,
        centro_costo_id=datos.centro_costo_id, valor_bruto=bruto, total_retenciones=total_ret,
        total_asumidas=total_asum, valor_neto=neto,
        saldo_por_aplicar=bruto if tipo == "ANTICIPO" else Decimal(0),
        estado="POR_APLICAR" if tipo == "ANTICIPO" else "APLICADO",
        notas_adicionales=(datos.notas_adicionales or "").strip() or None,
        referencia=datos.referencia, creado_por=usuario, historico=False)
    db.add(egr)
    await db.flush()
    for x in (*lineas_cuentas, *retenciones):
        x.egreso_id = egr.id
        db.add(x)

    # 7. El asiento: un solo comprobante por egreso, todas las líneas con el
    # tercero del egreso.
    t_id = tercero.id
    lineas = [erp_motor.Linea("banco", credito=neto, tercero_id=t_id, cuenta_id=cuenta.cuenta_contable_id)]
    for r in retenciones:
        # Cada retención con su concepto: va a la cuenta practicada de esa
        # retención (nivel TRIBUTARIA del motor) y queda con su base para el
        # certificado y el F350. La asumida se debita al gasto por lo mismo.
        regla = await erp_impuestos.regla_vigente(
            db, emp.id, r.tipo, r.concepto or CONCEPTO_POR_DEFECTO[r.tipo], datos.fecha,
            tercero.codigo_municipio)
        comun = dict(tercero_id=t_id, retencion_id=regla.id if regla else None, base=r.base)
        lineas.append(erp_motor.Linea(PAPEL_RETENCION[r.tipo], credito=r.valor, **comun))
        if r.asumida:
            lineas.append(erp_motor.Linea("retencion_asumida", debito=r.valor, **comun))
    if tipo == "PAGO_FACTURA":
        lineas += [erp_motor.Linea("proveedor", debito=m, tercero_id=f.tercero_id or t_id,
                                   concepto=f"Factura {f.numero_proveedor}") for f, m in aplicaciones]
    elif tipo == "ANTICIPO":
        lineas.append(erp_motor.Linea("anticipo", debito=bruto, tercero_id=t_id))
    else:
        for l in lineas_cuentas:
            imp = impuestos.get(l.impuesto_id) if l.impuesto_id else None
            descontable = imp is None or imp.descontable is not False
            # El impuesto no descontable es costo: va con la línea, no aparte.
            lineas.append(erp_motor.Linea(
                "contrapartida", debito=l.subtotal + (Decimal(0) if descontable else l.valor_impuesto),
                tercero_id=t_id, cuenta_id=l.cuenta_id, concepto=l.descripcion,
                centro_costo_id=l.centro_costo_id))
            if imp is not None and descontable and l.valor_impuesto:
                lineas.append(erp_motor.Linea(
                    erp_impuestos.papel_impuesto(imp.tipo_texto or "IVA", venta=False),
                    debito=l.valor_impuesto, tercero_id=t_id, impuesto_id=imp.id, base=l.subtotal,
                    centro_costo_id=l.centro_costo_id))
    comp = await erp_motor.asentar(
        db, empresa_id=emp.id, evento=EVENTO_DE[tipo], tipo=TipoComprobante.EGRESO,
        fecha=datos.fecha, concepto=f"Egreso {egr.numero} - {NOMBRE_TIPO[tipo]} - {egr.proveedor_nombre}",
        lineas=lineas, usuario=usuario, documento_tipo="comprobante_egreso", documento_id=egr.id,
        documento_numero=egr.numero, centro_costo_id=datos.centro_costo_id, moneda=datos.moneda)
    egr.comprobante_id = comp.id

    # 8. El banco: movimiento de salida por lo que realmente salió.
    cuenta.saldo_contable = saldo_nuevo
    mov = ERPMovimientoBancario(
        cuenta_id=cuenta.id, fecha=datos.fecha, tipo=TipoMovimientoBancario.DEBITO, monto=neto,
        concepto=f"Egreso {egr.numero} - {egr.proveedor_nombre}"[:500],
        referencia=egr.numero, conciliado=False, comprobante_id=comp.id,
        saldo_acumulado=cuenta.saldo_contable)
    db.add(mov)
    await db.flush()
    egr.movimiento_bancario_id = mov.id

    # 9. Las facturas.
    for fp, monto in aplicaciones:
        db.add(ERPPago(
            empresa_id=emp.id, tipo=TipoPago.PAGO, numero=egr.numero, fecha=datos.fecha,
            factura_proveedor_id=fp.id, cuenta_bancaria_id=cuenta.id, monto=monto,
            moneda=datos.moneda, metodo_pago=medio, referencia=datos.referencia,
            estado=EstadoPago.PROCESADO, comprobante_id=comp.id,
            concepto=f"Pago factura {fp.numero_proveedor}", egreso_id=egr.id, origen="EGRESO"))
        await db.flush()
        if fp.tercero_id is None:
            fp.tercero_id = tercero.id
        await _actualizar_factura(db, fp)

    if datos.comentario and datos.comentario.strip():
        db.add(ERPEgresoComentario(egreso_id=egr.id, usuario=usuario, texto=datos.comentario.strip()))
    egr.advertencias = advertencias     # solo para la respuesta; no es columna
    return egr


# ─── Anular ───────────────────────────────────────────────────────────────────

async def _egreso_bloqueado(db: AsyncSession, egreso_id: int) -> ERPComprobanteEgreso:
    egr = (await db.execute(select(ERPComprobanteEgreso).where(ERPComprobanteEgreso.id == egreso_id)
                            .with_for_update().execution_options(populate_existing=True))
           ).scalar_one_or_none()
    if egr is None:
        raise _rechazo("Ese egreso no existe.", 404)
    return egr


def _motivo(motivo: Optional[str], que: str) -> str:
    if not motivo or not motivo.strip():
        raise _rechazo(f"Indique el motivo para {que}.")
    return motivo.strip()


async def anular(db: AsyncSession, egreso_id: int, motivo: Optional[str],
                 usuario: str) -> ERPComprobanteEgreso:
    """Anula el egreso: reversa su asiento y su movimiento bancario y devuelve a
    cada factura lo que se le había pagado. El egreso queda, anulado.

    El asiento contrario entra en la fecha de hoy (regla de `erp_motor.reversar`):
    si hoy cae en un período cerrado, la anulación se rechaza.
    """
    motivo = _motivo(motivo, "anular el egreso")
    egr = await _egreso_bloqueado(db, egreso_id)
    if egr.estado == "ANULADO":
        raise _rechazo(f"El egreso {egr.numero} ya está anulado.", 409)

    pagos = (await db.execute(select(ERPPago).where(
        ERPPago.egreso_id == egr.id, ERPPago.estado == EstadoPago.PROCESADO))).scalars().all()
    if egr.tipo_egreso == "ANTICIPO" and any(p.origen == "ANTICIPO" for p in pagos):
        raise _rechazo(f"El anticipo {egr.numero} ya se aplicó a facturas: desaplíquelo primero "
                       "desde cada factura.", 409)
    cuenta = (await _cuenta_bloqueada(db, egr.cuenta_bancaria_id, egr.empresa_id)
              if egr.movimiento_bancario_id and egr.cuenta_bancaria_id else None)
    propios = [p for p in pagos if p.origen == "EGRESO"]
    facturas = await _facturas_bloqueadas(db, [p.factura_proveedor_id for p in propios
                                               if p.factura_proveedor_id])
    for fp in facturas.values():
        if fp.estado in (EstadoFactura.CASTIGADA, EstadoFactura.ANULADA):
            raise _rechazo(f"La factura {fp.numero_proveedor} está {_texto_estado(fp)}: el egreso no "
                           "se puede anular.", 409)

    reverso = None
    if egr.comprobante_id:
        comp = await db.get(ERPComprobante, egr.comprobante_id)
        if comp is not None and comp.estado != EstadoComprobante.ANULADO:
            reverso = await erp_motor.reversar(db, comp.id, usuario, f"Egreso {egr.numero}: {motivo}")

    for p in propios:
        p.estado = EstadoPago.ANULADO
    await db.flush()
    for fp in facturas.values():
        await _actualizar_factura(db, fp)

    if cuenta is not None:
        cuenta.saldo_contable = r2(cuenta.saldo_contable) + r2(egr.valor_neto)
        db.add(ERPMovimientoBancario(
            cuenta_id=cuenta.id, fecha=reverso.fecha if reverso else erp_motor.hoy_colombia(),
            tipo=TipoMovimientoBancario.CREDITO, monto=r2(egr.valor_neto),
            concepto=f"Anulación del egreso {egr.numero}: {motivo}"[:500],
            referencia=egr.numero, conciliado=False,
            comprobante_id=reverso.id if reverso else None,
            saldo_acumulado=cuenta.saldo_contable))

    egr.estado, egr.saldo_por_aplicar = "ANULADO", Decimal(0)
    egr.anulado_motivo, egr.anulado_por = motivo, usuario
    egr.anulado_en = datetime.now(timezone.utc)
    return egr


async def comentar(db: AsyncSession, egreso_id: int, texto: Optional[str], usuario: str) -> ERPEgresoComentario:
    if not texto or not texto.strip():
        raise _rechazo("El comentario está vacío.")
    egr = await db.get(ERPComprobanteEgreso, egreso_id)
    if egr is None:
        raise _rechazo("Ese egreso no existe.", 404)
    com = ERPEgresoComentario(egreso_id=egr.id, usuario=usuario, texto=texto.strip())
    db.add(com)
    await db.flush()
    return com


# ─── Anticipos a proveedores ──────────────────────────────────────────────────

async def saldo_por_legalizar(db: AsyncSession, tercero_id: Optional[int]) -> Dict[str, Decimal]:
    """Lo entregado al proveedor en anticipos sin aplicar, por moneda."""
    if not tercero_id:
        return {}
    filas = (await db.execute(select(ERPComprobanteEgreso.moneda,
                                     func.sum(ERPComprobanteEgreso.saldo_por_aplicar))
                              .where(ERPComprobanteEgreso.tercero_id == tercero_id,
                                     ERPComprobanteEgreso.tipo_egreso == "ANTICIPO",
                                     ERPComprobanteEgreso.estado == "POR_APLICAR")
                              .group_by(ERPComprobanteEgreso.moneda))).all()
    return {m: r2(v) for m, v in filas if v and r2(v) > 0}


async def anticipos_por_aplicar(db: AsyncSession, tercero_id: Optional[int],
                                moneda: str) -> List[ERPComprobanteEgreso]:
    if not tercero_id:
        return []
    return list((await db.execute(select(ERPComprobanteEgreso).where(
        ERPComprobanteEgreso.tercero_id == tercero_id, ERPComprobanteEgreso.tipo_egreso == "ANTICIPO",
        ERPComprobanteEgreso.estado == "POR_APLICAR", ERPComprobanteEgreso.moneda == moneda,
        ERPComprobanteEgreso.saldo_por_aplicar > 0)
        .order_by(ERPComprobanteEgreso.fecha, ERPComprobanteEgreso.id))).scalars().all())


class AplicarAnticipoEntrada(BaseModel):
    egreso_id: int
    monto: Decimal
    fecha: date = Field(default_factory=date.today)


async def aplicar_anticipo(db: AsyncSession, fp: ERPFacturaProveedor, datos: AplicarAnticipoEntrada,
                           usuario: str) -> ERPPago:
    """Cruza parte o todo un anticipo contra lo que se le debe al proveedor por
    una factura: debita proveedores y acredita anticipos. El banco no se mueve,
    el dinero ya había salido. Bloquea primero el anticipo y luego la factura."""
    egr = await _egreso_bloqueado(db, datos.egreso_id)
    fp = (await _facturas_bloqueadas(db, [fp.id]))[fp.id]
    monto = r2(datos.monto)
    if egr.tipo_egreso != "ANTICIPO" or egr.estado != "POR_APLICAR":
        raise _rechazo(f"El egreso {egr.numero} no es un anticipo con saldo por aplicar.", 409)
    if egr.empresa_id != fp.empresa_id:
        raise _rechazo("El anticipo y la factura son de empresas distintas.")
    tercero = await db.get(ERPTercero, egr.tercero_id) if egr.tercero_id else None
    if not _misma_parte(fp, tercero):
        raise _rechazo(f"El anticipo {egr.numero} es de otro proveedor.")
    if (fp.moneda or "COP") != egr.moneda:
        raise _rechazo(f"El anticipo está en {egr.moneda} y la factura en {fp.moneda}.")
    if not await _pagable(db, fp):
        raise _rechazo(f"La factura {fp.numero_proveedor} está {_texto_estado(fp)}: no admite pagos.", 409)
    if monto <= 0:
        raise _rechazo("El valor a aplicar debe ser mayor que cero.")
    saldo = max(await saldo_proveedor(db, fp), Decimal(0))
    maximo = min(saldo, r2(egr.saldo_por_aplicar))
    if monto > maximo:
        raise _rechazo(f"Se pueden aplicar hasta {maximo}: el saldo de la factura es {saldo} y el "
                       f"del anticipo {r2(egr.saldo_por_aplicar)}.")

    pago = ERPPago(
        empresa_id=fp.empresa_id, tipo=TipoPago.PAGO, numero=egr.numero, fecha=datos.fecha,
        factura_proveedor_id=fp.id, cuenta_bancaria_id=None, monto=monto, moneda=egr.moneda,
        metodo_pago="Anticipo", estado=EstadoPago.PROCESADO,
        concepto=f"Aplicación del anticipo {egr.numero} a la factura {fp.numero_proveedor}",
        egreso_id=egr.id, origen="ANTICIPO")
    db.add(pago)
    await db.flush()
    comp = await erp_motor.asentar(
        db, empresa_id=fp.empresa_id, evento="APLICACION_ANTICIPO_PROVEEDOR", tipo=TipoComprobante.DIARIO,
        fecha=datos.fecha,
        concepto=f"Aplicación del anticipo {egr.numero} a la factura {fp.numero_proveedor}",
        lineas=[erp_motor.Linea("proveedor", debito=monto, tercero_id=fp.tercero_id or egr.tercero_id),
                erp_motor.Linea("anticipo", credito=monto, tercero_id=egr.tercero_id)],
        usuario=usuario, documento_tipo="aplicacion_anticipo_proveedor", documento_id=pago.id,
        documento_numero=egr.numero, centro_costo_id=fp.centro_costo_id, moneda=egr.moneda)
    pago.comprobante_id = comp.id

    egr.saldo_por_aplicar = r2(egr.saldo_por_aplicar) - monto
    egr.estado = "POR_APLICAR" if egr.saldo_por_aplicar > 0 else "APLICADO"
    if fp.tercero_id is None:
        fp.tercero_id = egr.tercero_id
    await _actualizar_factura(db, fp)
    return pago


async def desaplicar_anticipo(db: AsyncSession, fp: ERPFacturaProveedor, pago_id: int,
                              motivo: Optional[str], usuario: str) -> ERPPago:
    """Deshace una aplicación: reversa su asiento y devuelve el valor a la
    factura y al anticipo."""
    motivo = _motivo(motivo, "desaplicar el anticipo")
    pago = await db.get(ERPPago, pago_id)
    if (pago is None or pago.factura_proveedor_id != fp.id or pago.origen != "ANTICIPO"
            or pago.estado != EstadoPago.PROCESADO or not pago.egreso_id):
        raise _rechazo("Esa aplicación de anticipo no existe en la factura.", 404)
    egr = await _egreso_bloqueado(db, pago.egreso_id)
    fp = (await _facturas_bloqueadas(db, [fp.id]))[fp.id]
    if fp.estado in (EstadoFactura.CASTIGADA, EstadoFactura.ANULADA):
        raise _rechazo(f"La factura {fp.numero_proveedor} está {_texto_estado(fp)}: no se puede "
                       "desaplicar.", 409)
    if pago.comprobante_id:
        await erp_motor.reversar(db, pago.comprobante_id, usuario,
                                 f"Desaplicación del anticipo {egr.numero}: {motivo}")
    pago.estado = EstadoPago.ANULADO
    await db.flush()
    egr.saldo_por_aplicar = r2(egr.saldo_por_aplicar) + r2(pago.monto)
    egr.estado = "POR_APLICAR"
    await _actualizar_factura(db, fp)
    return pago


async def retenciones_anticipo(db: AsyncSession, factura_id: int) -> List[dict]:
    """Las retenciones practicadas en los anticipos aplicados a la factura, en
    proporción a lo aplicado. Solo informativas: ya se contabilizaron al
    entregar el anticipo y no deben practicarse otra vez al causar."""
    filas = (await db.execute(select(ERPPago, ERPComprobanteEgreso).join(
        ERPComprobanteEgreso, ERPComprobanteEgreso.id == ERPPago.egreso_id).where(
        ERPPago.factura_proveedor_id == factura_id, ERPPago.origen == "ANTICIPO",
        ERPPago.estado == EstadoPago.PROCESADO))).all()
    salida = []
    for pago, egr in filas:
        if not r2(egr.valor_bruto):
            continue
        for ret in (await db.execute(select(ERPEgresoRetencion).where(
                ERPEgresoRetencion.egreso_id == egr.id))).scalars():
            salida.append({"egreso_id": egr.id, "egreso_numero": egr.numero, "tipo": ret.tipo,
                           "concepto": ret.concepto, "asumida": bool(ret.asumida),
                           "valor": r2(r2(ret.valor) * r2(pago.monto) / r2(egr.valor_bruto))})
    return salida


# ─── Facturas por pagar del proveedor ─────────────────────────────────────────

def _condicion_pagable():
    return or_(ERPFacturaProveedor.estado.in_(PAGABLES),
               and_(ERPFacturaProveedor.estado == EstadoFactura.BORRADOR,
                    or_(ERPFacturaProveedor.comprobante_id.is_not(None),
                        _asiento_de_compra(ERPFacturaProveedor.numero_proveedor,
                                           ERPFacturaProveedor.empresa_id))))


async def facturas_por_pagar(db: AsyncSession, empresa_id: int, tercero: ERPTercero,
                             moneda: str) -> List[ERPFacturaProveedor]:
    """Las facturas pagables con saldo del proveedor en esa moneda, incluidas
    las antiguas que solo guardan su NIT."""
    nit_factura = func.regexp_replace(func.coalesce(ERPFacturaProveedor.proveedor_nit, ""),
                                      "[^0-9A-Za-z]", "", "g")
    del_proveedor = or_(ERPFacturaProveedor.tercero_id == tercero.id,
                        and_(ERPFacturaProveedor.tercero_id.is_(None),
                             nit_factura.in_(_candidatos_nit(tercero) or ["-"])))
    return list((await db.execute(select(ERPFacturaProveedor).where(
        ERPFacturaProveedor.empresa_id == empresa_id, ERPFacturaProveedor.activo.is_(True),
        _condicion_pagable(), ERPFacturaProveedor.saldo > 0,
        func.coalesce(ERPFacturaProveedor.moneda, "COP") == moneda, del_proveedor)
        .order_by(ERPFacturaProveedor.fecha_vencimiento, ERPFacturaProveedor.id))).scalars().all())


# ─── Datos anteriores a este submódulo (arranque, idempotente) ────────────────

async def rellenar_terceros_facturas(db: AsyncSession) -> int:
    """`tercero_id` de las facturas de proveedor que no lo tienen, por NIT
    normalizado (con y sin dígito de verificación) contra los terceros de la
    misma empresa. Las que no cruzan, o cruzan con más de uno, quedan nulas y
    conservan su texto."""
    from sqlalchemy import text
    res = await db.execute(text("""
        WITH candidatos AS (
            SELECT fp.id AS fp_id, min(t.id) AS tercero_id, count(DISTINCT t.id) AS n
            FROM erp_facturas_proveedor fp
            JOIN erp_terceros t
              ON t.empresa_id = fp.empresa_id AND t.activo
             AND regexp_replace(coalesce(fp.proveedor_nit, ''), '[^0-9A-Za-z]', '', 'g') <> ''
             AND regexp_replace(coalesce(fp.proveedor_nit, ''), '[^0-9A-Za-z]', '', 'g')
                 IN (regexp_replace(t.numero_identificacion, '[^0-9A-Za-z]', '', 'g'),
                     regexp_replace(t.numero_identificacion, '[^0-9A-Za-z]', '', 'g')
                       || coalesce(t.digito_verificacion, ''))
            WHERE fp.tercero_id IS NULL
            GROUP BY fp.id
        )
        UPDATE erp_facturas_proveedor fp SET tercero_id = c.tercero_id
        FROM candidatos c WHERE c.fp_id = fp.id AND c.n = 1
    """))
    return res.rowcount or 0


async def corregir_estados_borrador(db: AsyncSession) -> int:
    """Las facturas de proveedor que quedaron en BORRADOR aunque ya tenían su
    asiento de compra pasan a EMITIDA, PARCIALMENTE_PAGADA o PAGADA según sus
    pagos."""
    filas = (await db.execute(select(ERPFacturaProveedor).where(
        ERPFacturaProveedor.estado == EstadoFactura.BORRADOR,
        _asiento_de_compra(ERPFacturaProveedor.numero_proveedor, ERPFacturaProveedor.empresa_id))
    )).scalars().all()
    for fp in filas:
        await _actualizar_factura(db, fp)
    await db.flush()
    return len(filas)


async def agrupar_historicos(db: AsyncSession, lote: int = 500) -> int:
    """Le da un egreso a cada pago a proveedor que se registró antes de existir
    los egresos.

    Idempotente: solo toma los pagos sin `egreso_id`. Conserva el número, la
    fecha, la cuenta y el comprobante del pago; no consume consecutivo ni crea
    asiento ni movimiento bancario (ya pasó, o no, cuando se registró).
    """
    hechos = 0
    while True:
        filas = (await db.execute(select(ERPPago, ERPFacturaProveedor).join(
            ERPFacturaProveedor, ERPFacturaProveedor.id == ERPPago.factura_proveedor_id,
            isouter=True).where(
            ERPPago.tipo == TipoPago.PAGO, ERPPago.egreso_id.is_(None),
            func.coalesce(ERPPago.empresa_id, ERPFacturaProveedor.empresa_id).is_not(None))
            .order_by(ERPPago.id).limit(lote))).all()
        if not filas:
            return hechos
        for pago, fp in filas:
            empresa_id = pago.empresa_id or fp.empresa_id
            tercero = await tercero_de_factura(db, fp) if fp is not None else None
            numero = pago.numero or f"PAGO-{pago.id}"
            if (await db.execute(select(ERPComprobanteEgreso.id).where(
                    ERPComprobanteEgreso.empresa_id == empresa_id,
                    ERPComprobanteEgreso.numero == numero))).first():
                numero = f"{numero}-{pago.id}"[:50]
            anulado = pago.estado == EstadoPago.ANULADO
            egr = ERPComprobanteEgreso(
                empresa_id=empresa_id, numero=numero, tipo_egreso="PAGO_FACTURA",
                tercero_id=tercero.id if tercero else None,
                proveedor_nombre=(tercero.razon_social if tercero else (fp.proveedor_nombre if fp else "")) or "",
                proveedor_nit=tercero.numero_identificacion if tercero else (fp.proveedor_nit if fp else None),
                cuenta_bancaria_id=pago.cuenta_bancaria_id, fecha=pago.fecha,
                medio_pago=pago.metodo_pago, moneda=pago.moneda or (fp.moneda if fp else None) or "COP",
                valor_bruto=r2(pago.monto), total_retenciones=0, total_asumidas=0,
                valor_neto=r2(pago.monto), saldo_por_aplicar=0,
                estado="ANULADO" if anulado else "APLICADO",
                referencia=pago.referencia, comprobante_id=pago.comprobante_id,
                creado_por="migración", historico=True)
            db.add(egr)
            await db.flush()
            pago.egreso_id, pago.origen = egr.id, "EGRESO"
            hechos += 1
        await db.flush()
