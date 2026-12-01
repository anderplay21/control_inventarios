"""
Compras del ERP (Gastos · Facturas de compra, notas de compra y documento
soporte).

La factura de compra es `ERPFacturaProveedor` con su detalle: líneas a cuenta
contable, a inventario o a una recepción de bodega; retenciones separadas por
tipo y concepto; y un asiento `COMPRA_FACTURA` armado línea por línea, con el
tercero en cada una. Su saldo lo llevan los egresos (`erp_egresos`) y las notas
de compra.

Las recepciones de bodega no se leen de aquí: el módulo de bodega registra al
arrancar un `ProveedorRecepciones`. Con `MODULOS_SERVIDOR=erp` no hay proveedor
y el tipo de línea RECEPCION se rechaza.

Nada de aquí hace commit: lo hace quien llama, y un rechazo deshace todo.

No importa nada del WMS, del POS ni de reencauche.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Literal, Optional, Protocol, Sequence

from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import erp_impuestos, erp_motor
from app.core.erp_ventas import _rechazo, empresa_de, r2
from app.infrastructure.models.erp import (
    ERPCentroCosto, ERPComprobante, ERPConfigGeneral, ERPEmpresa, ERPFacturaProveedor,
    ERPLineaOrdenCompra, ERPOrdenCompra, ERPPago, ERPPlanCuenta, ERPTipoImpuesto,
    EstadoComprobante, EstadoFactura, EstadoOC, EstadoPago, TipoComprobante,
)
from app.infrastructure.models.erp_compras import (
    ERPLineaFacturaProveedor, ERPNotaCompra, ERPRetencionFacturaProveedor,
)
from app.infrastructure.models.erp_nucleo import ERPTercero

PREFIJO_INTERNO = "FC"
PAPEL_RETENCION = {"RETEFUENTE": "retefuente", "RETEIVA": "reteiva", "RETEICA": "reteica"}
NOMBRE_RETENCION = {"RETEFUENTE": "Retención en la fuente", "RETEIVA": "Retención de IVA",
                    "RETEICA": "Retención de ICA"}
# ReteIVA y ReteICA no dependen de qué se compró: van con el concepto general.
CONCEPTO_GENERAL = "General"
NOMBRE_TIPO_LINEA = {"CUENTA": "Cuenta contable", "INVENTARIO": "Inventario",
                     "RECEPCION": "Recepción por facturar"}


# ─── Recepciones de bodega (interfaz) ─────────────────────────────────────────

class ProveedorRecepciones(Protocol):
    """Lo que la factura de compra necesita de una recepción de bodega. Lo
    implementa el módulo de bodega y lo registra al arrancar."""

    async def valor_por_facturar(self, db: AsyncSession, recepcion_id: int,
                                 factura_id: Optional[int] = None) -> Decimal:
        """Lo que la recepción dejó en «mercancía recibida por facturar».
        Levanta ValueError con el motivo si no existe, no está completa o ya
        tiene otra factura."""

    async def vincular(self, db: AsyncSession, recepcion_id: int, factura_id: int) -> None: ...

    async def desvincular(self, db: AsyncSession, recepcion_id: int) -> None: ...


_recepciones: Optional[ProveedorRecepciones] = None


def registrar_proveedor_recepciones(proveedor: Optional[ProveedorRecepciones]) -> None:
    global _recepciones
    _recepciones = proveedor


def proveedor_recepciones() -> Optional[ProveedorRecepciones]:
    return _recepciones


# ─── Entradas ─────────────────────────────────────────────────────────────────

class LineaCompraEntrada(BaseModel):
    tipo_linea: Literal["CUENTA", "INVENTARIO", "RECEPCION"] = "CUENTA"
    cuenta_id: Optional[int] = None
    referencia: Optional[str] = Field(None, max_length=100)
    bodega: Optional[str] = Field(None, max_length=100)
    recepcion_ref: Optional[int] = None
    descripcion: str = Field("", max_length=500)
    cantidad: Decimal = Decimal(1)
    precio_unitario: Decimal
    descuento_pct: Decimal = Decimal(0)
    impuesto_id: Optional[int] = None
    # Sin `impuesto_id`: un IVA descontable por valor (ruta anterior de CxP, o
    # XML cuya tarifa no está en el catálogo). Con `impuesto_id`: el valor de la
    # factura del proveedor cuando difiere por redondeo (hasta un peso).
    valor_impuesto: Optional[Decimal] = None
    concepto_retencion: Optional[str] = Field(None, max_length=150)
    centro_costo_id: Optional[int] = None
    orden_compra_linea_id: Optional[int] = None


class RetencionCompraEntrada(BaseModel):
    tipo: Literal["RETEFUENTE", "RETEIVA", "RETEICA"]
    concepto: Optional[str] = Field(None, max_length=150)
    base: Optional[Decimal] = None           # por omisión, la base del concepto en el documento
    porcentaje: Optional[Decimal] = None     # por omisión, el de la regla vigente
    valor: Optional[Decimal] = None          # por omisión, base × porcentaje
    asumida: bool = False


class FacturaCompraEntrada(BaseModel):
    """Lo que manda el formulario de factura de compra."""
    empresa_id: Optional[int] = None
    tercero_id: Optional[int] = None
    numero_proveedor: str = Field("", max_length=100)
    fecha: date = Field(default_factory=date.today)
    fecha_vencimiento: Optional[date] = None
    fecha_recepcion: Optional[date] = None
    moneda: str = "COP"
    centro_costo_id: Optional[int] = None
    orden_compra_id: Optional[int] = None
    concepto: Optional[str] = Field(None, max_length=500)
    notas: Optional[str] = None
    cufe: Optional[str] = Field(None, max_length=200)
    origen: Literal["MANUAL", "XML", "API"] = "MANUAL"
    lineas: List[LineaCompraEntrada] = []
    # Vacío (None): se sugieren con las reglas tributarias. Lista (aunque sea
    # vacía): son las que se practican, y las que difieren de la regla quedan
    # marcadas como editadas.
    retenciones: Optional[List[RetencionCompraEntrada]] = None

    @field_validator("moneda")
    @classmethod
    def _moneda(cls, v: str) -> str:
        v = (v or "COP").strip().upper()
        if not re.fullmatch(r"[A-Z]{3}", v):
            raise ValueError("La moneda va con su código ISO de tres letras, por ejemplo COP.")
        return v


# ─── Cálculo ──────────────────────────────────────────────────────────────────

@dataclass
class LineaCalculada:
    entrada: LineaCompraEntrada
    impuesto: Optional[ERPTipoImpuesto]
    subtotal: Decimal
    valor_impuesto: Decimal
    total: Decimal
    valor_recepcion: Decimal = Decimal(0)    # RECEPCION: lo que salda de la 220510
    cuenta_id: Optional[int] = None


@dataclass
class Totales:
    subtotal: Decimal
    impuestos: Decimal
    total: Decimal
    bases_retefuente: Dict[str, Decimal] = field(default_factory=dict)
    iva: Decimal = Decimal(0)


def calcular_totales(lineas: Sequence[LineaCalculada]) -> Totales:
    subtotal = sum((l.subtotal for l in lineas), Decimal(0))
    impuestos = sum((l.valor_impuesto for l in lineas), Decimal(0))
    bases: Dict[str, Decimal] = {}
    for l in lineas:
        if l.entrada.concepto_retencion:
            bases[l.entrada.concepto_retencion] = bases.get(l.entrada.concepto_retencion, Decimal(0)) + l.subtotal
    iva = sum((l.valor_impuesto for l in lineas
               if l.impuesto is None or (l.impuesto.tipo_texto or "IVA") == "IVA"), Decimal(0))
    return Totales(subtotal=subtotal, impuestos=impuestos, total=subtotal + impuestos,
                   bases_retefuente=bases, iva=iva)


def calcular_linea(ln: LineaCompraEntrada, impuesto: Optional[ERPTipoImpuesto]) -> LineaCalculada:
    if Decimal(str(ln.cantidad)) <= 0 or Decimal(str(ln.precio_unitario)) < 0:
        raise _rechazo("La cantidad debe ser mayor que cero y el precio no puede ser negativo.")
    try:
        c = erp_impuestos.calcular_linea(
            ln.cantidad, ln.precio_unitario, ln.descuento_pct,
            impuestos=[(impuesto.id, impuesto.porcentaje, impuesto.tipo_texto or "IVA")] if impuesto else ())
    except ValueError as e:
        raise _rechazo(str(e))
    valor_imp = c.impuesto
    if ln.valor_impuesto is not None and (impuesto is None or ln.valor_impuesto != valor_imp):
        dado = r2(ln.valor_impuesto)
        if dado < 0:
            raise _rechazo("El impuesto de una línea no puede ser negativo.")
        # Con impuesto del catálogo, el valor de la factura del proveedor manda
        # si difiere por redondeo (hasta un peso): cada facturador redondea a
        # su manera y lo que se debe es lo que dice su factura.
        if impuesto is not None and abs(dado - valor_imp) > 1:
            raise _rechazo(f"El impuesto de «{ln.descripcion}» ({dado}) no corresponde a la tarifa de "
                           f"{impuesto.nombre} ({valor_imp}).")
        valor_imp = dado
    return LineaCalculada(entrada=ln, impuesto=impuesto, subtotal=c.subtotal, valor_impuesto=valor_imp,
                          total=c.subtotal + valor_imp, cuenta_id=ln.cuenta_id)


async def _impuestos(db: AsyncSession, emp_id: int, lineas: Sequence) -> Dict[int, ERPTipoImpuesto]:
    ids = {l.impuesto_id for l in lineas if l.impuesto_id}
    if not ids:
        return {}
    filas = {t.id: t for t in (await db.execute(select(ERPTipoImpuesto).where(
        ERPTipoImpuesto.id.in_(ids)))).scalars().all() if t.empresa_id in (None, emp_id)}
    if ids - set(filas):
        raise _rechazo(f"No existe el impuesto {sorted(ids - set(filas))[0]} en la empresa.")
    return filas


async def _cuenta_movimiento(db: AsyncSession, cuenta_id: int, emp_id: int) -> ERPPlanCuenta:
    cta = await db.get(ERPPlanCuenta, cuenta_id)
    if cta is None or cta.empresa_id not in (None, emp_id) or cta.activo is False:
        raise _rechazo("Esa cuenta contable no existe en la empresa.")
    if not cta.acepta_movimientos:
        raise _rechazo(f"La cuenta {cta.codigo} es agrupadora y no recibe movimiento. Elija una subcuenta.")
    return cta


async def _centro_costo(db: AsyncSession, centro_id: Optional[int], emp_id: int) -> None:
    if centro_id:
        cc = await db.get(ERPCentroCosto, centro_id)
        if cc is None or not cc.activo or cc.empresa_id not in (None, emp_id):
            raise _rechazo("El centro de costo no existe o no pertenece a la empresa.")


async def preparar_lineas(db: AsyncSession, emp_id: int, entradas: Sequence[LineaCompraEntrada],
                          factura_id: Optional[int] = None) -> List[LineaCalculada]:
    """Valida y calcula las líneas: cuentas de movimiento, centros de costo,
    impuestos de la empresa y el valor por facturar de cada recepción."""
    if not entradas:
        raise _rechazo("La factura debe tener al menos una línea.")
    impuestos = await _impuestos(db, emp_id, entradas)
    salida = []
    for n, ln in enumerate(entradas, start=1):
        if ln.tipo_linea == "CUENTA" and not ln.cuenta_id:
            raise _rechazo(f"La línea {n} es a cuenta contable: elija la cuenta.")
        if ln.cuenta_id:
            await _cuenta_movimiento(db, ln.cuenta_id, emp_id)
        await _centro_costo(db, ln.centro_costo_id, emp_id)
        calc = calcular_linea(ln, impuestos.get(ln.impuesto_id) if ln.impuesto_id else None)
        if ln.tipo_linea == "RECEPCION":
            proveedor = proveedor_recepciones()
            if proveedor is None:
                raise _rechazo("Las líneas de recepción por facturar necesitan el módulo de bodega, "
                               "que no está activo en este servidor.")
            if not ln.recepcion_ref:
                raise _rechazo(f"La línea {n} es de recepción: indique la recepción.")
            try:
                calc.valor_recepcion = r2(await proveedor.valor_por_facturar(db, ln.recepcion_ref, factura_id))
            except ValueError as e:
                raise _rechazo(str(e))
        salida.append(calc)
    return salida


# ─── Retenciones ──────────────────────────────────────────────────────────────

async def sugerir_retenciones(db: AsyncSession, emp: ERPEmpresa, tercero: Optional[ERPTercero],
                              totales: Totales, fecha: date) -> List[dict]:
    """Las retenciones que piden las reglas vigentes, con su motivo.

    La ReteFuente va por concepto, sobre la suma de las bases de las líneas de
    ese concepto: la base mínima se mide sobre el documento, no por línea. La
    ReteIVA (sobre el IVA) y la ReteICA solo si la empresa es agente de esas
    retenciones.
    """
    pedidas = [("RETEFUENTE", c, b) for c, b in totales.bases_retefuente.items()]
    if emp.agente_reteiva and totales.iva > 0:
        pedidas.append(("RETEIVA", CONCEPTO_GENERAL, totales.iva))
    if emp.agente_reteica and totales.subtotal > 0:
        pedidas.append(("RETEICA", CONCEPTO_GENERAL, totales.subtotal))
    salida = []
    for tipo, concepto, base in pedidas:
        r = await erp_impuestos.calcular(db, empresa_id=emp.id, impuesto=tipo, concepto=concepto,
                                         base=base, fecha=fecha, tercero=tercero,
                                         codigo_municipio=tercero.codigo_municipio if tercero else None)
        salida.append({"tipo": tipo, "concepto": concepto, "base": r2(base),
                       "porcentaje": Decimal(str(r.tarifa or 0)) if r.valor else Decimal(0),
                       "valor": r2(r.valor), "motivo": r.motivo, "bloqueado": r.bloqueado})
    return salida


async def calcular_retenciones(db: AsyncSession, emp: ERPEmpresa, tercero: ERPTercero, totales: Totales,
                               fecha: date, entradas: Optional[Sequence[RetencionCompraEntrada]]) -> list:
    """Las retenciones que se practican, como ERPRetencionFacturaProveedor sin
    factura. Con `entradas=None` son las sugeridas; con una lista, esas, y las
    que difieren de la regla quedan marcadas como editadas."""
    if entradas is None:
        sugeridas = await sugerir_retenciones(db, emp, tercero, totales, fecha)
        bloqueadas = [s for s in sugeridas if s["bloqueado"]]
        if bloqueadas:
            raise _rechazo(" ".join(s["motivo"] for s in bloqueadas if s["motivo"]))
        return [ERPRetencionFacturaProveedor(tipo=s["tipo"], concepto=s["concepto"], base=s["base"],
                                             porcentaje=s["porcentaje"], valor=s["valor"], editada=False,
                                             asumida=False)
                for s in sugeridas if s["valor"] > 0]
    if any(e.asumida for e in entradas) and not await erp_impuestos.asumidas_habilitadas(db):
        raise _rechazo("Las retenciones asumidas están inactivas. Actívelas en Tributación → "
                       "Configuración avanzada.")
    salida = []
    for e in entradas:
        concepto = e.concepto or (CONCEPTO_GENERAL if e.tipo != "RETEFUENTE" else None)
        if e.base is not None:
            base = r2(e.base)
        elif e.tipo == "RETEIVA":
            base = totales.iva
        elif e.tipo == "RETEICA" or not concepto:
            base = totales.subtotal
        else:
            base = totales.bases_retefuente.get(concepto, totales.subtotal)
        if base <= 0:
            raise _rechazo(f"La base de la {NOMBRE_RETENCION[e.tipo].lower()} debe ser mayor que cero.")
        sug_pct = Decimal(0)
        if concepto:
            r = await erp_impuestos.calcular(db, empresa_id=emp.id, impuesto=e.tipo, concepto=concepto,
                                             base=base, fecha=fecha, tercero=tercero,
                                             codigo_municipio=tercero.codigo_municipio)
            if r.bloqueado and e.porcentaje is None and e.valor is None:
                raise _rechazo(r.motivo)
            sug_pct = Decimal(str(r.tarifa or 0)) if r.valor else Decimal(0)
        if e.porcentaje is not None:
            pct = Decimal(str(e.porcentaje))
        elif e.valor is not None:
            pct = (r2(e.valor) * 100 / base).quantize(Decimal("0.0001"))
        else:
            pct = sug_pct
        if pct < 0 or pct > 100:
            raise _rechazo("El porcentaje de una retención debe estar entre 0 % y 100 %.")
        valor = r2(e.valor) if e.valor is not None else r2(base * pct / 100)
        if valor < 0:
            raise _rechazo("Una retención no puede ser negativa.")
        if valor == 0:
            continue
        editada = valor != r2(base * sug_pct / 100)
        salida.append(ERPRetencionFacturaProveedor(tipo=e.tipo, concepto=concepto, base=base, porcentaje=pct,
                                                   valor=valor, editada=editada, asumida=e.asumida))
    return salida


# ─── Asiento ──────────────────────────────────────────────────────────────────

async def lineas_asiento(db: AsyncSession, emp_id: int, fecha: date, tercero_id: int,
                         lineas: Sequence, retenciones: Sequence, neto: Decimal, *,
                         inverso: bool = False, codigo_municipio: Optional[str] = None,
                         centro_costo_id: Optional[int] = None,
                         anticipo: Decimal = Decimal(0)) -> List[erp_motor.Linea]:
    """Las líneas del asiento de una compra (o de su contrario, `inverso`).

    `lineas` son objetos con tipo_linea, cuenta_id, subtotal, valor_impuesto,
    impuesto (o impuesto_id), centro_costo_id, descripcion y valor_recepcion.
    El impuesto descontable va en su propia línea con su base; el no
    descontable se suma a la línea de gasto o inventario. Cada retención va a
    su cuenta (la practicada de su regla) y la asumida, además, al gasto.
    """
    salida: List[erp_motor.Linea] = []

    def mov(papel, valor, **kw):
        valor = r2(valor)
        if not valor:
            return
        debito = valor > 0
        if inverso:
            debito = not debito
        kw.setdefault("tercero_id", tercero_id)
        salida.append(erp_motor.Linea(papel, debito=abs(valor) if debito else 0,
                                      credito=0 if debito else abs(valor), **kw))

    impuestos_por_id: Dict[int, ERPTipoImpuesto] = {}
    for l in lineas:
        imp = getattr(l, "impuesto", None)
        if imp is None and getattr(l, "impuesto_id", None):
            imp = impuestos_por_id.get(l.impuesto_id) or await db.get(ERPTipoImpuesto, l.impuesto_id)
            impuestos_por_id[l.impuesto_id] = imp
        tipo = l.tipo_linea if hasattr(l, "tipo_linea") else l.entrada.tipo_linea
        descripcion = getattr(l, "descripcion", None) or getattr(getattr(l, "entrada", None), "descripcion", None)
        cc = getattr(l, "centro_costo_id", None) or getattr(getattr(l, "entrada", None), "centro_costo_id", None)
        cc = cc or centro_costo_id
        descontable = imp is None or imp.descontable is not False
        al_costo = Decimal(0) if descontable else r2(l.valor_impuesto)
        comun = dict(centro_costo_id=cc, concepto=descripcion or None)
        if tipo == "RECEPCION":
            rec = r2(getattr(l, "valor_recepcion", 0))
            mov("por_facturar", rec, **comun)
            mov("gasto", r2(l.subtotal) - rec + al_costo, cuenta_id=l.cuenta_id, **comun)
        else:
            mov("inventario" if tipo == "INVENTARIO" else "gasto", r2(l.subtotal) + al_costo,
                cuenta_id=l.cuenta_id, **comun)
        if descontable and r2(l.valor_impuesto):
            papel = erp_impuestos.papel_impuesto((imp.tipo_texto if imp else None) or "IVA", venta=False)
            mov(papel, l.valor_impuesto, impuesto_id=imp.id if imp else None, base=l.subtotal,
                centro_costo_id=cc)
    for r in retenciones:
        regla = await erp_impuestos.regla_vigente(db, emp_id, r.tipo, r.concepto, fecha, codigo_municipio)
        comun = dict(retencion_id=regla.id if regla else None, base=r.base)
        mov(PAPEL_RETENCION[r.tipo], -r2(r.valor), **comun)
        if r.asumida:
            mov("retencion_asumida", r2(r.valor), **comun)
    # `anticipo` (solo en notas crédito): la parte del neto que no cabe en el
    # saldo de la factura y queda a favor del proveedor.
    mov("proveedor", -(r2(neto) - r2(anticipo)))
    mov("anticipo", -r2(anticipo))
    return salida


# ─── Factura de compra ────────────────────────────────────────────────────────

async def _tercero(db: AsyncSession, emp_id: int, tercero_id: Optional[int]) -> ERPTercero:
    if not tercero_id:
        raise _rechazo("Elija el proveedor: la factura de compra pertenece a un tercero registrado.")
    t = await db.get(ERPTercero, tercero_id)
    if t is None or t.empresa_id != emp_id or not t.activo:
        raise _rechazo("Ese proveedor no existe en la empresa o está inactivo.")
    return t


async def _exigir_numero_libre(db: AsyncSession, emp_id: int, tercero: ERPTercero, numero: str,
                               excepto: Optional[int] = None) -> None:
    q = select(ERPFacturaProveedor).where(
        ERPFacturaProveedor.empresa_id == emp_id, ERPFacturaProveedor.tercero_id == tercero.id,
        ERPFacturaProveedor.numero_proveedor == numero, ERPFacturaProveedor.activo.is_(True),
        ERPFacturaProveedor.estado != EstadoFactura.ANULADA)
    if excepto:
        q = q.where(ERPFacturaProveedor.id != excepto)
    otra = (await db.execute(q.limit(1))).scalar_one_or_none()
    if otra is not None:
        raise HTTPException(409, f"Ya está registrada la factura {numero} de {tercero.razon_social} "
                                 f"(del {otra.fecha.isoformat()}, interna {otra.numero_interno or otra.id}).")


async def _exigir_cufe_libre(db: AsyncSession, emp_id: int, cufe: Optional[str]) -> None:
    if not cufe:
        return
    otra = (await db.execute(select(ERPFacturaProveedor).where(
        ERPFacturaProveedor.empresa_id == emp_id, ERPFacturaProveedor.cufe == cufe,
        ERPFacturaProveedor.estado != EstadoFactura.ANULADA).limit(1))).scalar_one_or_none()
    if otra is not None:
        raise HTTPException(409, f"Ese CUFE ya está registrado en la factura {otra.numero_proveedor} de "
                                 f"{otra.proveedor_nombre}.")


async def _vencimiento(db: AsyncSession, tercero: ERPTercero, fecha: date, dada: Optional[date]) -> date:
    if dada:
        if dada < fecha:
            raise _rechazo("El vencimiento no puede ser anterior a la fecha de la factura.")
        return dada
    dias = tercero.dias_credito or 0
    if dias <= 0:
        cfg = await db.get(ERPConfigGeneral, 1)
        dias = cfg.dias_vencimiento_cxp if cfg else 30
    return fecha + timedelta(days=dias)


async def _orden_compra(db: AsyncSession, emp_id: int, oc_id: Optional[int],
                        tercero: ERPTercero) -> Optional[ERPOrdenCompra]:
    if not oc_id:
        return None
    oc = await db.get(ERPOrdenCompra, oc_id)
    if oc is None or not oc.activo or oc.empresa_id not in (None, emp_id):
        raise _rechazo("Esa orden de compra no existe en la empresa.")
    if oc.estado in (EstadoOC.BORRADOR, EstadoOC.ANULADA):
        raise _rechazo(f"La orden {oc.numero} está {oc.estado.value.lower()}: solo se factura una orden aprobada.")
    from app.core.erp_recibos import _candidatos_nit, identificacion_normalizada
    if oc.tercero_id and oc.tercero_id != tercero.id:
        raise _rechazo(f"La orden {oc.numero} es de otro proveedor.")
    if not oc.tercero_id and oc.proveedor_nit and \
            identificacion_normalizada(oc.proveedor_nit) not in _candidatos_nit(tercero):
        raise _rechazo(f"La orden {oc.numero} es de otro proveedor ({oc.proveedor_nombre}).")
    return oc


async def _mover_oc(db: AsyncSession, lineas: Sequence, oc: Optional[ERPOrdenCompra], signo: int) -> None:
    """Suma (o resta, al anular) lo facturado en cada línea de la orden."""
    for l in lineas:
        oc_linea_id = getattr(l, "orden_compra_linea_id", None) or getattr(
            getattr(l, "entrada", None), "orden_compra_linea_id", None)
        if not oc_linea_id:
            continue
        lo = (await db.execute(select(ERPLineaOrdenCompra).where(ERPLineaOrdenCompra.id == oc_linea_id)
                               .with_for_update())).scalar_one_or_none()
        if lo is None or (oc is not None and lo.orden_id != oc.id):
            raise _rechazo("Una línea apunta a una línea de otra orden de compra.")
        cantidad = Decimal(str(getattr(l, "cantidad", None) or l.entrada.cantidad))
        lo.cantidad_facturada = max(Decimal(str(lo.cantidad_facturada or 0)) + signo * cantidad, Decimal(0))


@dataclass
class Documento:
    """Lo que distingue a una factura de compra de un documento soporte."""
    tipo_documento: str = "FACTURA"
    evento: str = "COMPRA_FACTURA"
    numero: Optional[str] = None         # documento soporte: el de la resolución
    cufe: Optional[str] = None
    resolucion_id: Optional[int] = None
    estado_dian: Optional[str] = None
    forma_pago: Optional[str] = None
    medio_pago: Optional[str] = None
    no_obligado_confirmado_por: Optional[str] = None
    hora: Optional[datetime] = None


async def crear_factura(db: AsyncSession, datos: FacturaCompraEntrada, usuario: str,
                        doc: Optional[Documento] = None) -> ERPFacturaProveedor:
    """Valida, contabiliza y guarda una factura de compra (o un documento
    soporte, con `doc`). Queda EMITIDA con su asiento y saldo igual al neto."""
    doc = doc or Documento()
    emp = await empresa_de(db, datos.empresa_id)
    tercero = await _tercero(db, emp.id, datos.tercero_id)
    numero = (doc.numero or datos.numero_proveedor or "").strip()
    if not numero:
        raise _rechazo("Indique el número de la factura del proveedor.")
    await _exigir_numero_libre(db, emp.id, tercero, numero)
    cufe = doc.cufe or (datos.cufe or "").strip() or None
    await _exigir_cufe_libre(db, emp.id, cufe)
    await erp_motor.exigir_periodo_abierto(db, emp.id, datos.fecha)
    await _centro_costo(db, datos.centro_costo_id, emp.id)
    oc = await _orden_compra(db, emp.id, datos.orden_compra_id, tercero)

    lineas = await preparar_lineas(db, emp.id, datos.lineas)
    totales = calcular_totales(lineas)
    retenciones = await calcular_retenciones(db, emp, tercero, totales, datos.fecha, datos.retenciones)
    total_ret = sum((r.valor for r in retenciones if not r.asumida), Decimal(0))
    neto = totales.total - total_ret
    if neto <= 0:
        raise _rechazo("Las retenciones no pueden igualar ni superar el total de la factura.")

    fp = ERPFacturaProveedor(
        empresa_id=emp.id, numero_proveedor=numero, tercero_id=tercero.id,
        proveedor_nombre=tercero.razon_social, proveedor_nit=tercero.numero_identificacion,
        fecha=datos.fecha, fecha_vencimiento=await _vencimiento(db, tercero, datos.fecha, datos.fecha_vencimiento),
        fecha_registro=erp_motor.hoy_colombia(), fecha_recepcion=datos.fecha_recepcion,
        subtotal=totales.subtotal, total_impuestos=totales.impuestos, retenciones=total_ret,
        total=totales.total, neto_pagar=neto, saldo=neto, moneda=datos.moneda,
        estado=EstadoFactura.EMITIDA, orden_compra_id=oc.id if oc else None,
        centro_costo_id=datos.centro_costo_id, concepto=datos.concepto, notas=datos.notas,
        tipo_documento=doc.tipo_documento, origen=datos.origen, cufe=cufe,
        numero_interno=await erp_motor.siguiente_numero(db, emp.id, None, datos.fecha.year,
                                                        prefijo=PREFIJO_INTERNO),
        resolucion_id=doc.resolucion_id, estado_dian=doc.estado_dian, forma_pago=doc.forma_pago,
        medio_pago=doc.medio_pago, no_obligado_confirmado_por=doc.no_obligado_confirmado_por)
    db.add(fp)
    await db.flush()
    for l in lineas:
        e = l.entrada
        db.add(ERPLineaFacturaProveedor(
            factura_id=fp.id, tipo_linea=e.tipo_linea, cuenta_id=e.cuenta_id, referencia=e.referencia,
            bodega=e.bodega, recepcion_ref=e.recepcion_ref, descripcion=e.descripcion or "",
            cantidad=e.cantidad, precio_unitario=r2(e.precio_unitario), descuento_pct=e.descuento_pct,
            impuesto_id=l.impuesto.id if l.impuesto else None, subtotal=l.subtotal,
            valor_impuesto=l.valor_impuesto, total=l.total, concepto_retencion=e.concepto_retencion,
            centro_costo_id=e.centro_costo_id, orden_compra_linea_id=e.orden_compra_linea_id))
    for r in retenciones:
        r.factura_id = fp.id
        db.add(r)

    comp = await erp_motor.asentar(
        db, empresa_id=emp.id, evento=doc.evento, tipo=TipoComprobante.DIARIO, fecha=datos.fecha,
        concepto=(f"{'Documento soporte' if doc.tipo_documento == 'DOCUMENTO_SOPORTE' else 'Factura de compra'} "
                  f"{numero} - {tercero.razon_social}"),
        lineas=await lineas_asiento(db, emp.id, datos.fecha, tercero.id, lineas, retenciones, neto,
                                    codigo_municipio=tercero.codigo_municipio,
                                    centro_costo_id=datos.centro_costo_id),
        usuario=usuario, documento_tipo="factura_proveedor", documento_id=fp.id, documento_numero=numero,
        centro_costo_id=datos.centro_costo_id, moneda=datos.moneda)
    fp.comprobante_id = comp.id

    await _mover_oc(db, lineas, oc, +1)
    proveedor = proveedor_recepciones()
    for l in lineas:
        if l.entrada.tipo_linea == "RECEPCION" and proveedor is not None:
            await proveedor.vincular(db, l.entrada.recepcion_ref, fp.id)
    await db.flush()
    return fp


# ─── Orden de compra pendiente ────────────────────────────────────────────────

async def pendiente_de_orden(db: AsyncSession, oc_id: int) -> dict:
    """Las líneas de la orden con lo que falta por facturar, para traerlas a la
    factura (editables)."""
    oc = await db.get(ERPOrdenCompra, oc_id)
    if oc is None or not oc.activo:
        raise _rechazo("Esa orden de compra no existe.", 404)
    filas = (await db.execute(select(ERPLineaOrdenCompra).where(ERPLineaOrdenCompra.orden_id == oc.id)
                              .order_by(ERPLineaOrdenCompra.id))).scalars().all()
    lineas = []
    for lo in filas:
        pendiente = Decimal(str(lo.cantidad or 0)) - Decimal(str(lo.cantidad_facturada or 0))
        if pendiente <= 0:
            continue
        lineas.append({"orden_compra_linea_id": lo.id, "descripcion": lo.descripcion,
                       "cantidad": pendiente, "precio_unitario": r2(lo.precio_unitario),
                       "descuento_pct": Decimal(str(lo.descuento_pct or 0)), "impuesto_id": lo.impuesto_id,
                       "cuenta_id": lo.cuenta_id, "tipo_linea": "CUENTA" if lo.cuenta_id else "INVENTARIO"})
    return {"orden_compra_id": oc.id, "numero": oc.numero, "tercero_id": oc.tercero_id,
            "proveedor_nombre": oc.proveedor_nombre, "proveedor_nit": oc.proveedor_nit,
            "moneda": oc.moneda or "COP", "centro_costo_id": oc.centro_costo_id,
            "estado": oc.estado.value, "lineas": lineas}


# ─── Anular ───────────────────────────────────────────────────────────────────

def _motivo(motivo: Optional[str], que: str) -> str:
    if not motivo or not motivo.strip():
        raise _rechazo(f"Indique el motivo para {que}.")
    return motivo.strip()


async def factura_bloqueada(db: AsyncSession, factura_id: int) -> ERPFacturaProveedor:
    fp = (await db.execute(select(ERPFacturaProveedor).where(ERPFacturaProveedor.id == factura_id)
                           .with_for_update().execution_options(populate_existing=True))).scalar_one_or_none()
    if fp is None or not fp.activo:
        raise _rechazo("Esa factura de compra no existe.", 404)
    return fp


async def anular_factura(db: AsyncSession, factura_id: int, motivo: Optional[str],
                         usuario: str) -> ERPFacturaProveedor:
    """Anula una factura sin pagos ni notas vigentes: reversa su asiento,
    devuelve lo facturado a la orden y libera la recepción y el número."""
    motivo = _motivo(motivo, "anular la factura")
    fp = await factura_bloqueada(db, factura_id)
    if fp.estado == EstadoFactura.ANULADA:
        raise _rechazo(f"La factura {fp.numero_proveedor} ya está anulada.", 409)
    if (await db.execute(select(ERPPago.id).where(
            ERPPago.factura_proveedor_id == fp.id, ERPPago.estado == EstadoPago.PROCESADO).limit(1))).first():
        raise _rechazo(f"La factura {fp.numero_proveedor} tiene pagos vigentes: anule primero el pago "
                       "(o desaplique el anticipo) en Gastos · Pagos.", 409)
    if (await db.execute(select(ERPNotaCompra.id).where(
            ERPNotaCompra.factura_id == fp.id, ERPNotaCompra.estado == "VIGENTE").limit(1))).first():
        raise _rechazo(f"La factura {fp.numero_proveedor} tiene notas vigentes: anúlelas primero.", 409)
    if fp.comprobante_id:
        comp = await db.get(ERPComprobante, fp.comprobante_id)
        if comp is not None and comp.estado != EstadoComprobante.ANULADO:
            await erp_motor.reversar(db, comp.id, usuario, f"Factura de compra {fp.numero_proveedor}: {motivo}")
    lineas = (await db.execute(select(ERPLineaFacturaProveedor).where(
        ERPLineaFacturaProveedor.factura_id == fp.id))).scalars().all()
    oc = await db.get(ERPOrdenCompra, fp.orden_compra_id) if fp.orden_compra_id else None
    await _mover_oc(db, lineas, oc, -1)
    proveedor = proveedor_recepciones()
    for l in lineas:
        if l.tipo_linea == "RECEPCION" and l.recepcion_ref and proveedor is not None:
            await proveedor.desvincular(db, l.recepcion_ref)
    fp.estado, fp.saldo = EstadoFactura.ANULADA, Decimal(0)
    fp.anulada_motivo, fp.anulada_por = motivo, usuario
    fp.anulada_en = datetime.now(timezone.utc)
    await db.flush()
    return fp


# ─── Ruta anterior y datos existentes ─────────────────────────────────────────

async def desde_cuerpo_anterior(db: AsyncSession, emp_id: int, tercero_id: int, *, numero: str, fecha: date,
                                fecha_vencimiento: Optional[date], subtotal, total_impuestos, retenciones,
                                total, moneda: str, centro_costo_id: Optional[int],
                                orden_compra_id: Optional[int], concepto: Optional[str],
                                recepcion_ref: Optional[int]) -> FacturaCompraEntrada:
    """El cuerpo de `POST /erp/cxp/facturas` como factura de una sola línea: a
    la recepción si viene, o a la cuenta de la regla `gasto`; el IVA por valor;
    las retenciones como una ReteFuente por su total."""
    subtotal = r2(subtotal or (Decimal(str(total or 0)) - Decimal(str(total_impuestos or 0))))
    if recepcion_ref:
        linea = LineaCompraEntrada(tipo_linea="RECEPCION", recepcion_ref=recepcion_ref,
                                   descripcion=concepto or "Mercancía recibida", precio_unitario=subtotal,
                                   valor_impuesto=r2(total_impuestos))
    else:
        regla = await erp_motor.cuenta_para(db, emp_id, "COMPRA_FACTURA", "gasto")
        linea = LineaCompraEntrada(tipo_linea="CUENTA", cuenta_id=regla.cuenta_id,
                                   descripcion=concepto or "Compra", precio_unitario=subtotal,
                                   valor_impuesto=r2(total_impuestos))
    rets = [RetencionCompraEntrada(tipo="RETEFUENTE", base=subtotal, valor=r2(retenciones))] \
        if r2(retenciones) > 0 else []
    return FacturaCompraEntrada(
        empresa_id=emp_id, tercero_id=tercero_id, numero_proveedor=numero, fecha=fecha,
        fecha_vencimiento=fecha_vencimiento, moneda=moneda or "COP", centro_costo_id=centro_costo_id,
        orden_compra_id=orden_compra_id, concepto=concepto, origen="API", lineas=[linea], retenciones=rets)


async def convertir_existentes(db: AsyncSession, lote: int = 500) -> int:
    """Le da detalle a cada factura de proveedor anterior a este cambio: una
    línea CUENTA por su subtotal (con la cuenta del débito de su asiento, o la
    regla `gasto`), una ReteFuente por su total de retenciones y el
    `comprobante_id` si su asiento se encuentra. Sin recontabilizar nada.

    Idempotente: solo toma las facturas sin líneas."""
    from app.infrastructure.models.erp import ERPComprobanteLinea

    hechas = 0
    ultimo = 0
    while True:
        facturas = (await db.execute(select(ERPFacturaProveedor).where(
            ERPFacturaProveedor.id > ultimo,
            ~select(ERPLineaFacturaProveedor.id).where(
                ERPLineaFacturaProveedor.factura_id == ERPFacturaProveedor.id).exists())
            .order_by(ERPFacturaProveedor.id).limit(lote))).scalars().all()
        if not facturas:
            return hechas
        for fp in facturas:
            ultimo = fp.id
            comp = None
            if fp.comprobante_id:
                comp = await db.get(ERPComprobante, fp.comprobante_id)
            elif fp.empresa_id:
                comp = (await db.execute(select(ERPComprobante).where(
                    ERPComprobante.empresa_id == fp.empresa_id, ERPComprobante.evento == "COMPRA_FACTURA",
                    ERPComprobante.referencia == fp.numero_proveedor,
                    ERPComprobante.estado != EstadoComprobante.BORRADOR)
                    .order_by(ERPComprobante.id).limit(1))).scalar_one_or_none()
            cuenta_id = None
            if comp is not None:
                fp.comprobante_id = comp.id
                cuenta_id = (await db.execute(select(ERPComprobanteLinea.cuenta_id).where(
                    ERPComprobanteLinea.comprobante_id == comp.id, ERPComprobanteLinea.papel == "gasto",
                    ERPComprobanteLinea.debito > 0).order_by(ERPComprobanteLinea.id).limit(1))).scalar()
            if cuenta_id is None and fp.empresa_id:
                try:
                    cuenta_id = (await erp_motor.cuenta_para(db, fp.empresa_id, "COMPRA_FACTURA", "gasto")).cuenta_id
                except HTTPException:
                    cuenta_id = None
            subtotal = r2(fp.subtotal or (r2(fp.total) - r2(fp.total_impuestos)))
            db.add(ERPLineaFacturaProveedor(
                factura_id=fp.id, tipo_linea="CUENTA", cuenta_id=cuenta_id,
                descripcion=(fp.concepto or "Factura registrada antes del detalle por líneas")[:500],
                cantidad=1, precio_unitario=subtotal, subtotal=subtotal,
                valor_impuesto=r2(fp.total_impuestos), total=subtotal + r2(fp.total_impuestos)))
            if r2(fp.retenciones) > 0:
                db.add(ERPRetencionFacturaProveedor(
                    factura_id=fp.id, tipo="RETEFUENTE", concepto=None, base=subtotal,
                    porcentaje=(r2(fp.retenciones) * 100 / subtotal).quantize(Decimal("0.0001")) if subtotal else 0,
                    valor=r2(fp.retenciones), editada=False, asumida=False))
            hechas += 1
        await db.flush()


# ─── Notas de compra ──────────────────────────────────────────────────────────

class LineaNotaEntrada(BaseModel):
    """Una línea de la nota. Con `linea_factura_id`, lo que falte se toma de
    esa línea de la factura (precio, descuento, impuesto, cuenta)."""
    linea_factura_id: Optional[int] = None
    tipo_linea: Optional[Literal["CUENTA", "INVENTARIO"]] = None
    cuenta_id: Optional[int] = None
    descripcion: Optional[str] = Field(None, max_length=500)
    cantidad: Decimal = Decimal(1)
    precio_unitario: Optional[Decimal] = None
    descuento_pct: Optional[Decimal] = None
    impuesto_id: Optional[int] = None
    sin_impuesto: bool = False                # no tomar el impuesto de la línea de la factura
    concepto_retencion: Optional[str] = Field(None, max_length=150)
    centro_costo_id: Optional[int] = None


class NotaCompraEntrada(BaseModel):
    tipo: Literal["CREDITO", "DEBITO"] = "CREDITO"
    numero_proveedor: str = Field("", max_length=100)
    concepto: Literal["DEVOLUCION", "DESCUENTO", "AJUSTE_PRECIO", "OTRO"] = "OTRO"
    motivo: Optional[str] = None
    fecha: date = Field(default_factory=date.today)
    cufe: Optional[str] = Field(None, max_length=200)
    lineas: List[LineaNotaEntrada] = []
    # Nota débito: como en la factura (None = sugeridas). Nota crédito y de
    # ajuste: no se usan; se reversan en proporción las de la factura.
    retenciones: Optional[List[RetencionCompraEntrada]] = None


@dataclass
class AjusteDS:
    """Lo propio de la nota de ajuste al documento soporte."""
    numero: str
    cuds: str
    resolucion_id: int


NOMBRE_NOTA = {"CREDITO": "Nota crédito", "DEBITO": "Nota débito", "AJUSTE_DS": "Nota de ajuste"}
EVENTO_NOTA = {"CREDITO": "COMPRA_NOTA_CREDITO", "DEBITO": "COMPRA_NOTA_DEBITO",
               "AJUSTE_DS": "COMPRA_NOTA_AJUSTE_DS"}


async def _devuelto(db: AsyncSession, linea_factura_id: int) -> Decimal:
    """Lo que ya se devolvió de una línea en notas crédito o de ajuste vigentes."""
    from app.infrastructure.models.erp_compras import ERPLineaNotaCompra
    return Decimal(str((await db.execute(select(func.coalesce(func.sum(ERPLineaNotaCompra.cantidad), 0)).join(
        ERPNotaCompra, ERPNotaCompra.id == ERPLineaNotaCompra.nota_id).where(
        ERPLineaNotaCompra.linea_factura_id == linea_factura_id, ERPNotaCompra.estado == "VIGENTE",
        ERPNotaCompra.tipo.in_(("CREDITO", "AJUSTE_DS"))))).scalar()))


async def crear_nota(db: AsyncSession, factura_id: int, datos: NotaCompraEntrada, usuario: str,
                     ajuste: Optional[AjusteDS] = None) -> ERPNotaCompra:
    """Registra una nota crédito o débito del proveedor (o, con `ajuste`, la nota
    de ajuste al documento soporte) sobre una factura de compra vigente.

    La nota crédito reversa en proporción las retenciones de la factura y no
    puede dejar su saldo negativo: si la factura ya está pagada, el exceso queda
    como saldo a favor del proveedor (un anticipo por aplicar en 133005).
    """
    from app.core import erp_egresos
    from app.infrastructure.models.erp_compras import ERPLineaNotaCompra, ERPRetencionNotaCompra
    from app.infrastructure.models.erp_egresos import ERPComprobanteEgreso

    tipo = "AJUSTE_DS" if ajuste else datos.tipo
    credito = tipo in ("CREDITO", "AJUSTE_DS")
    fp = await factura_bloqueada(db, factura_id)
    if fp.estado == EstadoFactura.ANULADA:
        raise _rechazo(f"La factura {fp.numero_proveedor} está anulada: no admite notas.", 409)
    if ajuste and fp.tipo_documento != "DOCUMENTO_SOPORTE":
        raise _rechazo("La nota de ajuste solo corrige un documento soporte.")
    if not ajuste and fp.tipo_documento == "DOCUMENTO_SOPORTE":
        raise _rechazo("Un documento soporte se corrige con su nota de ajuste, no con una nota del proveedor.")
    motivo = (datos.motivo or "").strip() or None
    if ajuste and not motivo:
        raise _rechazo("Indique el motivo de la nota de ajuste.")
    numero = ajuste.numero if ajuste else (datos.numero_proveedor or "").strip()
    if not numero:
        raise _rechazo("Indique el número de la nota del proveedor.")
    if not datos.lineas:
        raise _rechazo("La nota debe tener al menos una línea.")
    emp = await empresa_de(db, fp.empresa_id)
    tercero = await db.get(ERPTercero, fp.tercero_id) if fp.tercero_id else None
    if tercero is None:
        raise _rechazo("La factura no tiene proveedor registrado: asígnele un tercero primero.")
    await erp_motor.exigir_periodo_abierto(db, emp.id, datos.fecha)

    # Las líneas: completas con lo de la línea de la factura, y la cantidad
    # devuelta limitada a lo facturado menos lo ya devuelto.
    originales = {l.id: l for l in (await db.execute(select(ERPLineaFacturaProveedor).where(
        ERPLineaFacturaProveedor.factura_id == fp.id))).scalars().all()}
    entradas: List[LineaCompraEntrada] = []
    origen: List[Optional[int]] = []
    for n, ln in enumerate(datos.lineas, start=1):
        base = originales.get(ln.linea_factura_id) if ln.linea_factura_id else None
        if ln.linea_factura_id and base is None:
            raise _rechazo(f"La línea {n} de la nota apunta a una línea que no es de esta factura.")
        cantidad = Decimal(str(ln.cantidad))
        if credito and base is not None:
            maximo = Decimal(str(base.cantidad)) - await _devuelto(db, base.id)
            if cantidad > maximo:
                raise _rechazo(f"Se pueden devolver hasta {maximo.normalize():f} unidades de «{base.descripcion}».")
        if base is not None:
            tipo_base = "CUENTA" if base.tipo_linea == "CUENTA" else "INVENTARIO"
        tipo_linea = ln.tipo_linea or (tipo_base if base is not None else "CUENTA")
        cuenta_id = ln.cuenta_id or (base.cuenta_id if base is not None else None)
        if tipo_linea == "CUENTA" and not cuenta_id:
            raise _rechazo(f"La línea {n} de la nota necesita la cuenta contable.")
        precio = ln.precio_unitario if ln.precio_unitario is not None else (
            base.precio_unitario if base is not None else None)
        if precio is None:
            raise _rechazo(f"Indique el valor de la línea {n} de la nota.")
        descuento = ln.descuento_pct if ln.descuento_pct is not None else (
            base.descuento_pct if base is not None else Decimal(0))
        impuesto_id = None if ln.sin_impuesto else (
            ln.impuesto_id or (base.impuesto_id if base is not None else None))
        entradas.append(LineaCompraEntrada(
            tipo_linea=tipo_linea, cuenta_id=cuenta_id, cantidad=cantidad, precio_unitario=precio,
            descripcion=ln.descripcion or (base.descripcion if base is not None else "") or NOMBRE_NOTA[tipo],
            descuento_pct=descuento or 0, impuesto_id=impuesto_id,
            concepto_retencion=ln.concepto_retencion or (base.concepto_retencion if base is not None else None),
            centro_costo_id=ln.centro_costo_id or (base.centro_costo_id if base is not None else None)))
        origen.append(base.id if base is not None else None)
    lineas = await preparar_lineas(db, emp.id, entradas)
    totales = calcular_totales(lineas)

    # Retenciones: la crédito reversa las de la factura en proporción; la
    # débito practica las suyas, como una compra más. La retención en la fuente
    # de un concepto se reversa en proporción a lo devuelto de ESE concepto:
    # devolver mercancía no toca la retención de los honorarios de la misma
    # factura.
    if credito:
        retenciones = []
        subtotal_fp, iva_fp = r2(fp.subtotal), r2(fp.total_impuestos)
        bases_fp: Dict[str, Decimal] = {}
        for l in originales.values():
            if l.concepto_retencion:
                bases_fp[l.concepto_retencion] = bases_fp.get(l.concepto_retencion, Decimal(0)) + r2(l.subtotal)
        for r in (await db.execute(select(ERPRetencionFacturaProveedor).where(
                ERPRetencionFacturaProveedor.factura_id == fp.id))).scalars().all():
            if r.tipo == "RETEIVA" and iva_fp:
                proporcion = totales.iva / iva_fp
            elif r.tipo == "RETEFUENTE" and r.concepto and bases_fp.get(r.concepto):
                proporcion = totales.bases_retefuente.get(r.concepto, Decimal(0)) / bases_fp[r.concepto]
            else:
                proporcion = totales.subtotal / subtotal_fp if subtotal_fp else Decimal(0)
            proporcion = min(proporcion, Decimal(1))
            valor = r2(r2(r.valor) * proporcion)
            if valor > 0:
                retenciones.append(ERPRetencionNotaCompra(
                    tipo=r.tipo, concepto=r.concepto, base=r2(r2(r.base) * proporcion),
                    porcentaje=r.porcentaje, valor=valor, asumida=r.asumida))
    else:
        calculadas = await calcular_retenciones(db, emp, tercero, totales, datos.fecha, datos.retenciones)
        retenciones = [ERPRetencionNotaCompra(tipo=r.tipo, concepto=r.concepto, base=r.base, porcentaje=r.porcentaje,
                                              valor=r.valor, asumida=r.asumida) for r in calculadas]
    total_ret = sum((r.valor for r in retenciones if not r.asumida), Decimal(0))
    neto = totales.total - total_ret
    if neto <= 0:
        raise _rechazo("El valor neto de la nota debe ser mayor que cero.")

    # Cuánto toca el saldo de la factura.
    saldo = max(await erp_egresos.saldo_proveedor(db, fp), Decimal(0))
    aplicado = min(neto, saldo) if credito else neto
    exceso = neto - aplicado

    nota = ERPNotaCompra(
        empresa_id=emp.id, tipo=tipo, factura_id=fp.id, numero_proveedor=numero, concepto=datos.concepto,
        motivo=motivo, fecha=datos.fecha, subtotal=totales.subtotal, total_impuestos=totales.impuestos,
        total_retenciones=total_ret, total=totales.total, valor_neto=neto, valor_aplicado=aplicado,
        estado="VIGENTE", cufe=ajuste.cuds if ajuste else ((datos.cufe or "").strip() or None),
        resolucion_id=ajuste.resolucion_id if ajuste else None,
        estado_dian="POR_TRANSMITIR" if ajuste else None, creado_por=usuario)
    db.add(nota)
    await db.flush()
    for l, oid in zip(lineas, origen):
        e = l.entrada
        db.add(ERPLineaNotaCompra(nota_id=nota.id, linea_factura_id=oid, tipo_linea=e.tipo_linea,
                                  cuenta_id=e.cuenta_id, descripcion=e.descripcion or "", cantidad=e.cantidad,
                                  precio_unitario=r2(e.precio_unitario), descuento_pct=e.descuento_pct or 0,
                                  impuesto_id=l.impuesto.id if l.impuesto else None, subtotal=l.subtotal,
                                  valor_impuesto=l.valor_impuesto, total=l.total,
                                  centro_costo_id=e.centro_costo_id))
    for r in retenciones:
        r.nota_id = nota.id
        db.add(r)

    comp = await erp_motor.asentar(
        db, empresa_id=emp.id, evento=EVENTO_NOTA[tipo], tipo=TipoComprobante.DIARIO, fecha=datos.fecha,
        concepto=f"{NOMBRE_NOTA[tipo]} {numero} a la factura {fp.numero_proveedor} - {tercero.razon_social}",
        lineas=await lineas_asiento(db, emp.id, datos.fecha, tercero.id, lineas, retenciones, neto,
                                    inverso=credito, codigo_municipio=tercero.codigo_municipio,
                                    centro_costo_id=fp.centro_costo_id, anticipo=exceso),
        usuario=usuario, documento_tipo="nota_compra", documento_id=nota.id, documento_numero=numero,
        centro_costo_id=fp.centro_costo_id, moneda=fp.moneda or "COP")
    nota.comprobante_id = comp.id

    if exceso > 0:
        # Saldo a favor: un anticipo por aplicar, sin banco (el dinero no se
        # movió), que se aplica a otras facturas desde Gastos · Pagos.
        egr = ERPComprobanteEgreso(
            empresa_id=emp.id, numero=await erp_egresos.numero_egreso(db, emp.id, datos.fecha.year),
            tipo_egreso="ANTICIPO", tercero_id=tercero.id, proveedor_nombre=tercero.razon_social,
            proveedor_nit=tercero.numero_identificacion, cuenta_bancaria_id=None, fecha=datos.fecha,
            moneda=fp.moneda or "COP", valor_bruto=exceso, total_retenciones=0, total_asumidas=0,
            valor_neto=exceso, saldo_por_aplicar=exceso, estado="POR_APLICAR",
            referencia=f"{NOMBRE_NOTA[tipo]} {numero}"[:200], comprobante_id=comp.id, creado_por=usuario,
            notas_adicionales=(f"Saldo a favor por la {NOMBRE_NOTA[tipo].lower()} {numero} "
                               f"a la factura {fp.numero_proveedor}."), historico=False)
        db.add(egr)
        await db.flush()
        nota.saldo_a_favor_egreso_id = egr.id

    await db.flush()
    await erp_egresos._actualizar_factura(db, fp)
    await db.flush()
    return nota


async def anular_nota(db: AsyncSession, nota_id: int, motivo: Optional[str], usuario: str) -> ERPNotaCompra:
    """Anula una nota: reversa su asiento y restaura el saldo de la factura,
    siempre que no quede negativo (una nota débito ya pagada no se anula) ni se
    haya aplicado el saldo a favor que dejó."""
    from app.core import erp_egresos
    from app.infrastructure.models.erp_egresos import ERPComprobanteEgreso

    motivo = _motivo(motivo, "anular la nota")
    nota = (await db.execute(select(ERPNotaCompra).where(ERPNotaCompra.id == nota_id).with_for_update()
                             .execution_options(populate_existing=True))).scalar_one_or_none()
    if nota is None:
        raise _rechazo("Esa nota no existe.", 404)
    if nota.estado == "ANULADA":
        raise _rechazo(f"La nota {nota.numero_proveedor} ya está anulada.", 409)
    fp = await factura_bloqueada(db, nota.factura_id)
    egr = await db.get(ERPComprobanteEgreso, nota.saldo_a_favor_egreso_id) if nota.saldo_a_favor_egreso_id else None
    if egr is not None and r2(egr.saldo_por_aplicar) < r2(egr.valor_bruto):
        raise _rechazo(f"El saldo a favor que dejó la nota ({egr.numero}) ya se aplicó a otras facturas: "
                       "desaplíquelo primero.", 409)
    if nota.tipo == "DEBITO":
        saldo = await erp_egresos.saldo_proveedor(db, fp)
        if saldo - r2(nota.valor_aplicado) < 0:
            raise _rechazo(f"El mayor valor de la nota {nota.numero_proveedor} ya se pagó: anularla dejaría la "
                           "factura con saldo negativo. Anule primero el pago.", 409)
    if nota.comprobante_id:
        comp = await db.get(ERPComprobante, nota.comprobante_id)
        if comp is not None and comp.estado != EstadoComprobante.ANULADO:
            await erp_motor.reversar(db, comp.id, usuario,
                                     f"{NOMBRE_NOTA[nota.tipo]} {nota.numero_proveedor}: {motivo}")
    if egr is not None:
        egr.estado, egr.saldo_por_aplicar = "ANULADO", Decimal(0)
        egr.anulado_motivo, egr.anulado_por = f"Nota anulada: {motivo}", usuario
        egr.anulado_en = datetime.now(timezone.utc)
    nota.estado = "ANULADA"
    nota.anulada_motivo, nota.anulada_por = motivo, usuario
    nota.anulada_en = datetime.now(timezone.utc)
    await db.flush()
    await erp_egresos._actualizar_factura(db, fp)
    await db.flush()
    return nota


# ─── Documento soporte ────────────────────────────────────────────────────────

class TransmisorDIAN(Protocol):
    """Transmisión de documentos electrónicos a la DIAN. Declarada sin
    implementación: la hará el proveedor tecnológico que contrate la empresa.
    Mientras no exista, los documentos quedan POR_TRANSMITIR y nunca se
    muestran como transmitidos."""

    async def transmitir(self, db: AsyncSession, documento) -> str: ...


# Responsabilidades del RUT: O-48 es responsable de IVA; R-99-PN, no
# responsable (persona natural no obligada a facturar).
RESPONSABLE_IVA = "O-48"
NO_RESPONSABLE = "R-99-PN"


class DocumentoSoporteEntrada(BaseModel):
    empresa_id: Optional[int] = None
    tercero_id: Optional[int] = None
    fecha: date = Field(default_factory=date.today)
    fecha_vencimiento: Optional[date] = None
    forma_pago: Optional[str] = None
    medio_pago: Optional[str] = None
    moneda: str = "COP"
    centro_costo_id: Optional[int] = None
    orden_compra_id: Optional[int] = None
    concepto: Optional[str] = Field(None, max_length=500)
    notas: Optional[str] = None
    lineas: List[LineaCompraEntrada] = []
    retenciones: Optional[List[RetencionCompraEntrada]] = None
    # El tercero no tiene la marca de no obligado a facturar: quien emite
    # confirma que no lo está (queda registrado quién).
    confirmar_no_obligado: bool = False


def _responsable_iva(t: ERPTercero) -> bool:
    return (t.regimen or "").upper() == "RESPONSABLE_IVA" or RESPONSABLE_IVA in (t.responsabilidades or [])


def _marcado_no_obligado(t: ERPTercero) -> bool:
    return (t.regimen or "").upper() in ("NO_RESPONSABLE", "NO_OBLIGADO") or \
        NO_RESPONSABLE in (t.responsabilidades or [])


def _solo_digitos(valor: Optional[str]) -> str:
    return "".join(c for c in (valor or "") if c.isdigit())


async def _numero_resolucion(db: AsyncSession, emp_id: int, tipo: str):
    from app.core import facturacion_dian
    try:
        res = await facturacion_dian.resolucion_vigente(db, emp_id, tipo)
        return await facturacion_dian.tomar_numero(db, res.id)
    except facturacion_dian.ResolucionInvalida as e:
        raise _rechazo(str(e))


async def emitir_documento_soporte(db: AsyncSession, datos: DocumentoSoporteEntrada,
                                   usuario: str) -> ERPFacturaProveedor:
    """Emite el documento soporte de una compra a un no obligado a facturar:
    número de la resolución vigente (atómico), CUDS, estado POR_TRANSMITIR y
    asiento `COMPRA_DOCUMENTO_SOPORTE`. Se paga como cualquier factura de
    compra."""
    from app.core import facturacion_dian

    emp = await empresa_de(db, datos.empresa_id)
    tercero = await _tercero(db, emp.id, datos.tercero_id)
    if _responsable_iva(tercero):
        raise _rechazo(f"{tercero.razon_social} es responsable de IVA y debe facturar electrónicamente: "
                       "registre su factura de compra en lugar de un documento soporte.")
    confirmado_por = None
    if not _marcado_no_obligado(tercero):
        if not datos.confirmar_no_obligado:
            raise HTTPException(409, {"mensaje": f"{tercero.razon_social} no está marcado como no obligado a "
                                                 "facturar. Confirme que no lo está para emitir el documento soporte.",
                                      "requiere_confirmacion": True})
        confirmado_por = usuario
    # Los totales antes de numerar: el CUDS los lleva.
    lineas = await preparar_lineas(db, emp.id, datos.lineas)
    totales = calcular_totales(lineas)
    numero, res = await _numero_resolucion(db, emp.id, "DOCUMENTO_SOPORTE")
    ahora = datetime.now(timezone.utc)
    cuds = facturacion_dian.codigo_unico_ds(
        numero, datos.fecha, facturacion_dian.hora_colombia(ahora), totales.subtotal, totales.iva, totales.total,
        _solo_digitos(tercero.numero_identificacion), _solo_digitos(emp.nit), res.clave_tecnica or "",
        res.ambiente or "2")
    entrada = FacturaCompraEntrada(
        empresa_id=emp.id, tercero_id=tercero.id, numero_proveedor=numero, fecha=datos.fecha,
        fecha_vencimiento=datos.fecha_vencimiento, moneda=datos.moneda, centro_costo_id=datos.centro_costo_id,
        orden_compra_id=datos.orden_compra_id, concepto=datos.concepto, notas=datos.notas, origen="MANUAL",
        lineas=datos.lineas, retenciones=datos.retenciones)
    return await crear_factura(db, entrada, usuario, Documento(
        tipo_documento="DOCUMENTO_SOPORTE", evento="COMPRA_DOCUMENTO_SOPORTE", numero=numero, cufe=cuds,
        resolucion_id=res.id, estado_dian="POR_TRANSMITIR", forma_pago=datos.forma_pago,
        medio_pago=datos.medio_pago, no_obligado_confirmado_por=confirmado_por, hora=ahora))


async def emitir_nota_ajuste(db: AsyncSession, documento_id: int, datos: NotaCompraEntrada,
                             usuario: str) -> ERPNotaCompra:
    """Nota de ajuste al documento soporte: motivo obligatorio, número de su
    propia resolución, CUDS y asiento contrario por el valor ajustado."""
    from app.core import facturacion_dian

    if not (datos.motivo or "").strip():
        raise _rechazo("Indique el motivo de la nota de ajuste.")
    ds = await factura_bloqueada(db, documento_id)
    if ds.tipo_documento != "DOCUMENTO_SOPORTE":
        raise _rechazo("La nota de ajuste solo corrige un documento soporte.")
    numero, res = await _numero_resolucion(db, ds.empresa_id, "NOTA_AJUSTE_DS")
    nota = await crear_nota(db, ds.id, datos, usuario, AjusteDS(numero=numero, cuds="", resolucion_id=res.id))
    emp = await empresa_de(db, ds.empresa_id)
    nota.cufe = facturacion_dian.codigo_unico_ds(
        numero, nota.fecha, facturacion_dian.hora_colombia(datetime.now(timezone.utc)), nota.subtotal,
        nota.total_impuestos, nota.total, _solo_digitos(ds.proveedor_nit), _solo_digitos(emp.nit),
        res.clave_tecnica or "", res.ambiente or "2")
    await db.flush()
    return nota
