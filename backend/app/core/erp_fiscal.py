"""
Reportes fiscales: impuestos y retenciones del período y borradores de los
formularios 300 (IVA) y 350 (retención en la fuente).

Todo sale de las líneas de `erp_comprobante_lineas` que llevan `impuesto_id`,
`retencion_id` y `base` (los escribe el motor; ver `erp_motor.Linea`), más las
cuentas que los renglones configuren por prefijo. La consulta agrupa en SQL por
cuenta, impuesto, retención, evento y tipo de persona; acá solo se clasifican
esos grupos.

Clasificación de un grupo:
- El evento del comprobante dice el lado (ventas o compras) y si es una
  devolución (nota crédito de venta o de compra). Un comprobante de REVERSION
  toma el evento del original (su `referencia` es el número del original) y
  pasa al balde contrario: anular una factura es una «operación anulada», que
  el formulario declara como devolución (casillas 42, 56, 66, 79, 129 y 133).
- El valor va en el sentido normal del impuesto (generado y retención
  practicada: crédito − débito; descontable y retención soportada: débito −
  crédito). En una devolución se invierte, para que salga positivo.

Los borradores NO se presentan ante la DIAN: se calculan, se exportan y se
guardan como instantánea para comparar.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Dict, Iterable, List, Optional, Tuple

from sqlalchemy import and_, case, func, literal_column, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core import erp_motor
from app.core.erp_reportes import (
    CERO, Columna, Fila, TablaReporte, _fin_de_mes, cuentas_de, encabezado, saldos,
)
from app.infrastructure.models.erp import (
    ERPComprobante, ERPComprobanteLinea, ERPEmpresa, ERPTipoImpuesto, NaturalezaCuenta,
)
from app.infrastructure.models.erp_nucleo import ERPReglaImpuesto, ERPTercero
from app.infrastructure.models.erp_reportes import ERPFormularioBorrador, ERPFormularioRenglon


class ErrorFiscal(ValueError):
    pass


# ─── Clasificación de las líneas ──────────────────────────────────────────────

DEV_VENTA = frozenset({"VENTA_NOTA_CREDITO", "POS_DEVOLUCION"})
DEV_COMPRA = frozenset({"COMPRA_NOTA_CREDITO", "COMPRA_NOTA_AJUSTE_DS"})
DEVOLUCIONES = DEV_VENTA | DEV_COMPRA
EV_IMP_VENTA = frozenset({"VENTA_FACTURA", "VENTA_NOTA_DEBITO", "POS_VENTA", "SERVICIO_EJECUTADO"}) | DEV_VENTA
EV_IMP_COMPRA = frozenset({"COMPRA_FACTURA", "COMPRA_NOTA_DEBITO", "COMPRA_DOCUMENTO_SOPORTE",
                           "OTRO_EGRESO"}) | DEV_COMPRA
EV_RET_SOPORTADA = frozenset(erp_motor.EVENTOS_RETENCION_SOPORTADA)
EV_RET_PRACTICADA = frozenset(erp_motor.EVENTOS_RETENCION_PRACTICADA)


@dataclass
class Grupo:
    cuenta_id: int
    impuesto_id: Optional[int]
    retencion_id: Optional[int]
    evento: Optional[str]
    reversion: bool
    natural: Optional[bool]          # tercero persona natural; None sin tercero
    debito: Decimal
    credito: Decimal
    base: Decimal
    # Calculados por `_clasificar`
    lado: Optional[str] = None       # ventas | compras (solo impuestos y retenciones)
    dev: bool = False
    valor: Decimal = CERO            # en el sentido del impuesto o la retención
    valor_cuenta: Decimal = CERO     # en el sentido de la naturaleza de la cuenta
    base_signada: Decimal = CERO

    @property
    def persona(self) -> Optional[str]:
        return None if self.natural is None else ("NATURAL" if self.natural else "JURIDICA")


def _filtro_periodo(empresa_id: int, desde: date, hasta: date):
    return [ERPComprobante.empresa_id == empresa_id,
            ERPComprobante.estado.in_(erp_motor.ESTADOS_EN_LIBROS),
            ERPComprobante.fecha >= desde, ERPComprobante.fecha <= hasta,
            # El cierre anual (período 13) no es una operación del período.
            func.coalesce(ERPComprobante.periodo, "").notlike("%-13")]


async def _grupos(db: AsyncSession, empresa_id: int, desde: date, hasta: date,
                  cuentas_extra: Iterable[int] = ()) -> List[Grupo]:
    """Las líneas tributarias del período (y las de `cuentas_extra`),
    agregadas por cuenta, impuesto, retención, evento efectivo y persona."""
    L, C = ERPComprobanteLinea, ERPComprobante
    Orig = aliased(ERPComprobante)
    evento_original = (select(Orig.evento)
                       .where(Orig.empresa_id == C.empresa_id, Orig.numero == C.referencia,
                              Orig.id != C.id)
                       .order_by(Orig.id).limit(1).correlate(C).scalar_subquery())
    es_rev = func.coalesce(C.evento, "") == "REVERSION"
    evento = case((es_rev, evento_original), else_=C.evento).label("evento_ef")
    rev = es_rev.label("es_rev")
    cuentas_extra = list(set(cuentas_extra))
    donde = [L.impuesto_id.isnot(None), L.retencion_id.isnot(None)]
    if cuentas_extra:
        donde.append(L.cuenta_id.in_(cuentas_extra))
    r = await db.execute(
        select(L.cuenta_id, L.impuesto_id, L.retencion_id, evento, rev, ERPTercero.es_persona_natural,
               func.coalesce(func.sum(L.debito), 0), func.coalesce(func.sum(L.credito), 0),
               func.coalesce(func.sum(L.base), 0))
        .join(C, C.id == L.comprobante_id)
        .outerjoin(ERPTercero, ERPTercero.id == L.tercero_id)
        .where(and_(*_filtro_periodo(empresa_id, desde, hasta)), or_(*donde))
        .group_by(L.cuenta_id, L.impuesto_id, L.retencion_id, literal_column("evento_ef"),
                  literal_column("es_rev"), ERPTercero.es_persona_natural))
    return [Grupo(f[0], f[1], f[2], f[3], bool(f[4]), f[5],
                  Decimal(str(f[6])), Decimal(str(f[7])), Decimal(str(f[8]))) for f in r.all()]


def _signo(v: Decimal) -> int:
    return (v > 0) - (v < 0)


async def _clasificar(db: AsyncSession, empresa_id: int, grupos: List[Grupo]):
    """Lado, devolución y valores de cada grupo. Devuelve (impuestos, reglas,
    cuentas) para no volver a consultarlos."""
    imp_ids = {g.impuesto_id for g in grupos if g.impuesto_id}
    ret_ids = {g.retencion_id for g in grupos if g.retencion_id}
    impuestos = {i.id: i for i in (await db.execute(select(ERPTipoImpuesto).where(
        ERPTipoImpuesto.id.in_(imp_ids)))).scalars()} if imp_ids else {}
    reglas = {r.id: r for r in (await db.execute(select(ERPReglaImpuesto).where(
        ERPReglaImpuesto.id.in_(ret_ids)))).scalars()} if ret_ids else {}
    cuentas = await cuentas_de(db, empresa_id)
    for g in grupos:
        # El gasto de una retención asumida lleva la retención pero no es la
        # retención: cuenta como movimiento de su cuenta, nada más.
        regla = reglas.get(g.retencion_id)
        if regla is not None and regla.cuenta_asumida_id and g.cuenta_id == regla.cuenta_asumida_id:
            g.retencion_id = None
            regla = None
        neto_c = g.credito - g.debito
        g.dev = (g.evento in DEVOLUCIONES) != g.reversion
        flip = -1 if g.dev else 1
        cuenta = cuentas.get(g.cuenta_id)
        credito_nat = cuenta is not None and cuenta.naturaleza == NaturalezaCuenta.CREDITO
        g.valor_cuenta = flip * (neto_c if credito_nat else -neto_c)
        normal = None
        if g.impuesto_id:
            imp = impuestos.get(g.impuesto_id)
            if g.evento in EV_IMP_VENTA:
                g.lado = "ventas"
            elif g.evento in EV_IMP_COMPRA:
                g.lado = "compras"
            elif imp is not None and g.cuenta_id in (imp.cuenta_ventas_id, imp.cuenta_dev_ventas_id):
                g.lado = "ventas"
            else:
                g.lado = "compras"
            normal = neto_c if g.lado == "ventas" else -neto_c
        elif g.retencion_id:
            if g.evento in EV_RET_SOPORTADA:
                g.lado = "ventas"
            elif g.evento in EV_RET_PRACTICADA:
                g.lado = "compras"
            elif regla is not None and g.cuenta_id == regla.cuenta_soportada_id:
                g.lado = "ventas"
            else:
                g.lado = "compras"
            # Soportada (ventas): activo; practicada (compras): pasivo.
            normal = -neto_c if g.lado == "ventas" else neto_c
        g.valor = flip * normal if normal is not None else g.valor_cuenta
        g.base_signada = g.base * _signo(g.valor)
    return impuestos, reglas, cuentas


# ─── Reporte de impuestos y retenciones ───────────────────────────────────────

TITULOS_SECCION = {
    ("ventas", "impuesto"): "Impuestos generados",
    ("ventas", "retencion"): "Retenciones que le practicaron",
    ("compras", "impuesto"): "Impuestos descontables",
    ("compras", "retencion"): "Retenciones practicadas",
}


def _columnas_impuestos() -> List[Columna]:
    return [Columna("tipo", "Tipo", "texto"), Columna("tarifa", "Tarifa", "porcentaje"),
            Columna("base", "Base"), Columna("impuesto", "Impuesto"),
            Columna("base_dev", "Base devoluciones"), Columna("impuesto_dev", "Impuesto devoluciones"),
            Columna("saldo", "Saldo")]


async def impuestos_retenciones(db: AsyncSession, empresa_id: int, desde: date, hasta: date) -> dict:
    grupos = await _grupos(db, empresa_id, desde, hasta)
    impuestos, reglas, cuentas = await _clasificar(db, empresa_id, grupos)

    filas: Dict[Tuple[str, str, int], Dict[str, Any]] = {}
    etiquetado: Dict[int, Decimal] = {}             # crédito − débito etiquetado por cuenta
    for g in grupos:
        if not (g.impuesto_id or g.retencion_id):
            continue
        etiquetado[g.cuenta_id] = etiquetado.get(g.cuenta_id, CERO) + (g.credito - g.debito)
        clase = "impuesto" if g.impuesto_id else "retencion"
        ident = g.impuesto_id or g.retencion_id
        f = filas.setdefault((g.lado, clase, ident), {
            "base": CERO, "impuesto": CERO, "base_dev": CERO, "impuesto_dev": CERO})
        if g.dev:
            f["base_dev"] += g.base_signada
            f["impuesto_dev"] += g.valor
        else:
            f["base"] += g.base_signada
            f["impuesto"] += g.valor

    def describir(clase, ident):
        if clase == "impuesto":
            i = impuestos.get(ident)
            return (i.nombre if i else f"Impuesto {ident}", (i.tipo_texto or "IVA") if i else "",
                    Decimal(str(i.porcentaje)) if i else None)
        r = reglas.get(ident)
        return (r.concepto if r else f"Retención {ident}", r.impuesto if r else "",
                Decimal(str(r.tarifa)) if r else None)

    pestanas = {"ventas": [], "compras": []}
    for (lado, clase, ident), v in filas.items():
        nombre, tipo, tarifa = describir(clase, ident)
        pestanas[lado].append({
            "clase": clase, "id": ident, "nombre": nombre, "tipo": tipo, "tarifa": tarifa,
            **v, "saldo": v["impuesto"] - v["impuesto_dev"]})
    for lista in pestanas.values():
        lista.sort(key=lambda x: (x["clase"], x["tipo"], x["nombre"]))

    # Conciliación: lo etiquetado contra el movimiento total de cada cuenta
    # tributaria (las del período y las configuradas en impuestos y reglas).
    configuradas = set(etiquetado)
    for i in (await db.execute(select(ERPTipoImpuesto).where(
            ERPTipoImpuesto.empresa_id == empresa_id))).scalars():
        configuradas |= {i.cuenta_ventas_id, i.cuenta_compras_id, i.cuenta_dev_ventas_id,
                         i.cuenta_dev_compras_id}
    for r in (await db.execute(select(ERPReglaImpuesto).where(
            ERPReglaImpuesto.empresa_id == empresa_id))).scalars():
        configuradas |= {r.cuenta_practicada_id, r.cuenta_soportada_id}
    configuradas.discard(None)
    movimiento = await saldos(db, empresa_id, hasta, desde, incluir_cierre=False)
    conciliacion = []
    for cid in configuradas:
        s = movimiento.get(cid, {"debito": CERO, "credito": CERO})
        total_c = s["credito"] - s["debito"]
        if total_c == 0 and cid not in etiquetado:
            continue
        cuenta = cuentas.get(cid)
        nat = 1 if cuenta is not None and cuenta.naturaleza == NaturalezaCuenta.CREDITO else -1
        reporte, contable = nat * etiquetado.get(cid, CERO), nat * total_c
        conciliacion.append({"cuenta_id": cid, "codigo": cuenta.codigo if cuenta else "",
                             "nombre": cuenta.nombre if cuenta else "", "segun_impuestos": reporte,
                             "saldo_contable": contable, "diferencia": contable - reporte})
    conciliacion.sort(key=lambda x: x["codigo"])

    emp = await encabezado(db, empresa_id)
    filtros = [f"Del {desde.isoformat()} al {hasta.isoformat()}"]
    tabla = TablaReporte("Impuestos y retenciones", emp, filtros, _columnas_impuestos(),
                         titulo_concepto="Impuesto o retención")
    for lado, titulo_lado in (("ventas", "Ventas"), ("compras", "Compras")):
        tabla.filas.append(Fila(titulo_lado, es_titulo=True))
        for clase in ("impuesto", "retencion"):
            filas_clase = [x for x in pestanas[lado] if x["clase"] == clase]
            if not filas_clase:
                continue
            tabla.filas.append(Fila(TITULOS_SECCION[(lado, clase)], es_titulo=True, nivel=1))
            for x in filas_clase:
                tabla.filas.append(Fila(x["nombre"], nivel=2, valores={
                    k: x[k] for k in ("tipo", "tarifa", "base", "impuesto", "base_dev", "impuesto_dev", "saldo")}))
    tabla_conc = TablaReporte("Conciliación de impuestos con la contabilidad", emp, filtros,
                              [Columna("segun_impuestos", "Según impuestos"),
                               Columna("saldo_contable", "Movimiento contable"),
                               Columna("diferencia", "Diferencia")])
    for c in conciliacion:
        tabla_conc.filas.append(Fila(c["nombre"], codigo=c["codigo"], cuenta_id=c["cuenta_id"], valores={
            k: c[k] for k in ("segun_impuestos", "saldo_contable", "diferencia")}))
    return {"desde": desde, "hasta": hasta, "ventas": pestanas["ventas"], "compras": pestanas["compras"],
            "conciliacion": conciliacion,
            "diferencia_total": sum((c["diferencia"] for c in conciliacion), CERO),
            "tabla": tabla, "tabla_conciliacion": tabla_conc}


# ─── Estructura de los formularios ────────────────────────────────────────────
#
# Transcrita de los formularios prescritos que publica la DIAN para 2026
# («Formulario_300_2026.pdf» y «Formulario_350_2026.pdf», este último
# prescrito por la Resolución 000031 de 2024). Solo se siembran años cuya
# estructura se validó contra el formulario oficial; para otro año se copia una
# estructura existente y se valida a mano (ver `copiar_anio`).
#
# El origen es una sugerencia editable. Lo que el sistema no sabe distinguir
# (importaciones, bienes frente a servicios, AIU, exterior con o sin convenio,
# sanciones, saldos a favor anteriores) queda sin origen: en cero y marcado
# «sin configurar».

def _suma(*renglones) -> str:
    return " + ".join(f"r{n}" for n in renglones)


def _rango(a: int, b: int) -> List[int]:
    return list(range(a, b + 1))


def _iva(tarifa: int, lado: str, devoluciones: str) -> dict:
    return {"tipo": "iva_tarifa", "tarifa": tarifa, "lado": lado, "devoluciones": devoluciones, "signo": 1}


def _cta(prefijo: str, persona: Optional[str] = None, devoluciones: Optional[str] = "excluir") -> dict:
    return {"tipo": "cuenta", "prefijo": prefijo, "persona": persona, "devoluciones": devoluciones, "signo": 1}


def _estructura_300() -> List[tuple]:
    """(renglón, sección, descripción, tipo, origen, fórmula)."""
    S_ING, S_IMP, S_NAC = "Ingresos", "Compras · Importaciones", "Compras · Nacionales"
    S_COMP, S_GEN, S_DESC = "Compras", "Impuesto generado", "Impuesto descontable"
    S_LIQ, S_CTRL, S_SIMPLE = "Liquidación privada", "Control de saldos", "Anticipos IVA Régimen Simple"
    r = [
        (27, S_ING, "Por operaciones gravadas al 5%", "BASE", [_iva(5, "ventas", "excluir")], None),
        (28, S_ING, "Por operaciones gravadas a la tarifa general", "BASE", [_iva(19, "ventas", "excluir")], None),
        (29, S_ING, "A.I.U. por operaciones gravadas (base gravable especial)", "BASE", [], None),
        (30, S_ING, "Por exportación de bienes", "BASE", [], None),
        (31, S_ING, "Por exportación de servicios", "BASE", [], None),
        (32, S_ING, "Por ventas a sociedades de comercialización internacional", "BASE", [], None),
        (33, S_ING, "Por ventas a Zonas Francas", "BASE", [], None),
        (34, S_ING, "Por juegos de suerte y azar", "BASE", [], None),
        (35, S_ING, "Por operaciones exentas", "BASE", [], None),
        (36, S_ING, "Por venta de cerveza de producción nacional o importada", "BASE", [], None),
        (37, S_ING, "Por venta de gaseosas y similares", "BASE", [], None),
        (38, S_ING, "Por venta de licores, aperitivos, vinos y similares", "BASE", [], None),
        (39, S_ING, "Por operaciones excluidas", "BASE", [], None),
        (40, S_ING, "Por operaciones no gravadas", "BASE", [], None),
        (41, S_ING, "Total ingresos brutos (Sume 27 a 40)", "FORMULA", [], _suma(*_rango(27, 40))),
        (42, S_ING, "Devoluciones en ventas anuladas, rescindidas o resueltas", "BASE",
         [_iva(5, "ventas", "solo"), _iva(19, "ventas", "solo")], None),
        (43, S_ING, "Total ingresos netos recibidos durante el período (41 - 42)", "FORMULA", [], "max0(r41 - r42)"),
        (44, S_IMP, "De bienes gravados a la tarifa del 5%", "BASE", [], None),
        (45, S_IMP, "De bienes gravados a la tarifa general", "BASE", [], None),
        (46, S_IMP, "De bienes y servicios gravados provenientes de zonas francas", "BASE", [], None),
        (47, S_IMP, "De bienes no gravados", "BASE", [], None),
        (48, S_IMP, "De bienes excluidos, exentos y no gravados provenientes de zonas francas", "BASE", [], None),
        (49, S_IMP, "De servicios", "BASE", [], None),
        (50, S_NAC, "De bienes gravados a la tarifa del 5%", "BASE", [_iva(5, "compras", "excluir")], None),
        (51, S_NAC, "De bienes gravados a la tarifa general", "BASE", [_iva(19, "compras", "excluir")], None),
        (52, S_NAC, "De servicios gravados a la tarifa del 5%", "BASE", [], None),
        (53, S_NAC, "De servicios gravados a la tarifa general", "BASE", [], None),
        (54, S_NAC, "De bienes y servicios excluidos, exentos y no gravados", "BASE", [], None),
        (55, S_COMP, "Total compras e importaciones brutas (Sume 44 a 54)", "FORMULA", [], _suma(*_rango(44, 54))),
        (56, S_COMP, "Devoluciones en compras anuladas, rescindidas o resueltas en este período", "BASE",
         [_iva(5, "compras", "solo"), _iva(19, "compras", "solo")], None),
        (57, S_COMP, "Total compras netas realizadas durante el período (55 - 56)", "FORMULA", [], "max0(r55 - r56)"),
        (58, S_GEN, "A la tarifa del 5%", "VALOR", [_iva(5, "ventas", "excluir")], None),
        (59, S_GEN, "A la tarifa general", "VALOR", [_iva(19, "ventas", "excluir")], None),
        (60, S_GEN, "Sobre A.I.U. en operaciones gravadas (base gravable especial)", "VALOR", [], None),
        (61, S_GEN, "En juegos de suerte y azar", "VALOR", [], None),
        (62, S_GEN, "En venta cerveza de producción nacional o importada", "VALOR", [], None),
        (63, S_GEN, "En venta de gaseosas y similares", "VALOR", [], None),
        (64, S_GEN, "En venta de licores, aperitivos, vinos y similares 5%", "VALOR", [], None),
        (65, S_GEN, "En retiro de inventario para activos fijos, consumo, muestras gratis o donaciones",
         "VALOR", [], None),
        (66, S_GEN, "IVA recuperado en devoluciones en compras anuladas, rescindidas o resueltas", "VALOR",
         [_iva(5, "compras", "solo"), _iva(19, "compras", "solo")], None),
        (67, S_GEN, "Total impuesto generado por operaciones gravadas (Sume 58 a 66)", "FORMULA", [],
         _suma(*_rango(58, 66))),
        (68, S_DESC, "Por importaciones gravadas a la tarifa del 5%", "VALOR", [], None),
        (69, S_DESC, "Por importaciones gravadas a la tarifa general", "VALOR", [], None),
        (70, S_DESC, "De bienes y servicios gravados provenientes de zonas francas", "VALOR", [], None),
        (71, S_DESC, "Por compras de bienes gravados a la tarifa del 5%", "VALOR", [_iva(5, "compras", "excluir")], None),
        (72, S_DESC, "Por compras de bienes gravados a la tarifa general", "VALOR",
         [_iva(19, "compras", "excluir")], None),
        (73, S_DESC, "Por licores, aperitivos, vinos y similares", "VALOR", [], None),
        (74, S_DESC, "Por servicios gravados a la tarifa del 5%", "VALOR", [], None),
        (75, S_DESC, "Por servicios gravados a la tarifa general", "VALOR", [], None),
        (76, S_DESC, "Descuento IVA exploración hidrocarburos Art. 485-2 E.T.", "VALOR", [], None),
        (77, S_DESC, "Total impuesto pagado o facturado (Sume 68 a 76)", "FORMULA", [], _suma(*_rango(68, 76))),
        (78, S_DESC, "IVA retenido por servicios prestados en Colombia por no domiciliados o no residentes",
         "VALOR", [], None),
        (79, S_DESC, "IVA resultante por devoluciones en ventas anuladas, rescindidas o resueltas", "VALOR",
         [_iva(5, "ventas", "solo"), _iva(19, "ventas", "solo")], None),
        (80, S_DESC, "Ajuste impuestos descontables (pérdidas, hurto o castigo de inventarios)", "VALOR", [], None),
        (81, S_DESC, "Total impuestos descontables (Sume 77 a 79 y reste 80)", "FORMULA", [],
         "max0(r77 + r78 + r79 - r80)"),
        (82, S_LIQ, "Saldo a pagar por el período fiscal (67 - 81)", "FORMULA", [], "max0(r67 - r81)"),
        (83, S_LIQ, "Saldo a favor del período fiscal (81 - 67)", "FORMULA", [], "max0(r81 - r67)"),
        (84, S_LIQ, "Saldo a favor del período fiscal anterior", "VALOR", [], None),
        (85, S_LIQ, "Retenciones por IVA que le practicaron", "VALOR", [_cta("135517", devoluciones=None)], None),
        (86, S_LIQ, "Saldo a pagar por impuesto (82 - 84 - 85)", "FORMULA", [], "max0(r82 - r84 - r85)"),
        (87, S_LIQ, "Sanciones", "VALOR", [], None),
        (88, S_LIQ, "Total saldo a pagar (82 - 84 - 85 + 87)", "FORMULA", [], "max0(r82 - r84 - r85 + r87)"),
        (89, S_LIQ, "Total saldo a favor (83 + 84 + 85 - 87)", "FORMULA", [], "max0(r83 + r84 + r85 - r87)"),
        (90, S_CTRL, "Saldo a favor susceptible de devolución y/o compensación por el presente período",
         "VALOR", [], None),
        (91, S_CTRL, "Saldo a favor susceptible de ser devuelto y/o compensado a imputar en el período siguiente",
         "VALOR", [], None),
        (92, S_CTRL, "Saldo a favor sin derecho a devolución y/o compensación susceptible de ser imputado "
                     "en el siguiente período", "VALOR", [], None),
        (93, S_CTRL, "Total saldo a favor a imputar al período siguiente (89 - 90)", "FORMULA", [],
         "max0(r89 - r90)"),
        (100, S_SIMPLE, "Total anticipos IVA Régimen Simple", "VALOR", [], None),
    ]
    return r


# (concepto, base PJ, retención PJ, base PN, retención PN, prefijo PUC de la retención)
CONCEPTOS_350 = [
    ("Rentas de trabajo", None, None, 77, 93, "236505"),
    ("Rentas de pensiones", None, None, 78, 94, None),
    ("Honorarios", 29, 42, 79, 95, "236515"),
    ("Comisiones", 30, 43, 80, 96, "236520"),
    ("Servicios", 31, 44, 81, 97, "236525"),
    ("Rendimientos financieros e intereses", 32, 45, 82, 98, "236535"),
    ("Arrendamientos (Muebles e inmuebles)", 33, 46, 83, 99, "236530"),
    ("Regalías y explotación de la propiedad intelectual", 34, 47, 84, 100, None),
    ("Dividendos y participaciones", 35, 48, 85, 101, "236510"),
    ("Compras", 36, 49, 86, 102, "236540"),
    ("Transacciones con tarjetas débito y crédito", 37, 50, 87, 103, None),
    ("Contratos de construcción", 38, 51, 88, 104, None),
    ("Enajenación de activos fijos de per. naturales ante notarios y autoridades de tránsito",
     None, None, 89, 105, None),
    ("Loterías, rifas, apuestas y similares", 39, 52, 90, 106, "236545"),
    ("Hidrocarburos, carbón y demás productos mineros", 40, 53, 91, 107, None),
    ("Otros pagos sujetos a retención", 41, 54, 92, 108, ("236570", "236595")),
    ("Pagos o abonos en cuenta al exterior a países sin convenio", 55, 57, 109, 111, None),
    ("Pagos o abonos en cuenta al exterior a países con convenio vigente", 56, 58, 110, 112, None),
]
# (concepto, base PJ, autorretención PJ, base PN, autorretención PN, prefijo)
AUTORRETENCIONES_350 = [
    ("Contribuyentes exonerados de aportes (art. 114-1 E.T.)", 59, 68, None, None, "236575"),
    ("Ventas", 60, 69, 113, 121, None),
    ("Honorarios", 61, 70, 114, 122, None),
    ("Comisiones", 62, 71, 115, 123, None),
    ("Servicios", 63, 72, 116, 124, None),
    ("Rendimientos financieros", 64, 73, 117, 125, None),
    ("Pagos mensuales provisionales de carácter voluntario (hidrocarburos y demás productos mineros)",
     65, 74, 118, 126, None),
    ("Exportación de hidrocarburos, carbón y demás productos mineros", 66, 75, 119, 127, None),
    ("Otros conceptos", 67, 76, 120, 128, None),
]
# Casillas que suma el renglón 130 (instructivo del formulario), sin la 129.
SUMA_130 = [42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 57, 58, 68, 69, 70, 71, 72, 73, 74, 75, 76,
            93, 94, 95, 96, 97, 98, 99, 100, 101, 102, 103, 104, 105, 106, 107, 108, 111, 112,
            121, 122, 123, 124, 125, 126, 127, 128]


def _estructura_350() -> List[tuple]:
    filas = []

    def origen(prefijos, persona):
        if not prefijos:
            return []
        prefijos = (prefijos,) if isinstance(prefijos, str) else prefijos
        return [_cta(p, persona) for p in prefijos]

    for nombre, bpj, rpj, bpn, rpn, pref in CONCEPTOS_350:
        exterior = "exterior" in nombre
        sec_j = "Pagos al exterior · Personas jurídicas" if exterior else "Retenciones a título de renta · Personas jurídicas"
        sec_n = "Pagos al exterior · Personas naturales" if exterior else "Retenciones a título de renta · Personas naturales"
        if bpj:
            filas.append((bpj, sec_j, f"{nombre} · base", "BASE", origen(pref, "JURIDICA"), None))
            filas.append((rpj, sec_j, f"{nombre} · retención", "VALOR", origen(pref, "JURIDICA"), None))
        if bpn:
            filas.append((bpn, sec_n, f"{nombre} · base", "BASE", origen(pref, "NATURAL"), None))
            filas.append((rpn, sec_n, f"{nombre} · retención", "VALOR", origen(pref, "NATURAL"), None))
    for nombre, bpj, rpj, bpn, rpn, pref in AUTORRETENCIONES_350:
        if bpj:
            filas.append((bpj, "Autorretenciones · Personas jurídicas", f"{nombre} · base", "BASE",
                          origen(pref, None), None))
            filas.append((rpj, "Autorretenciones · Personas jurídicas", f"{nombre} · autorretención", "VALOR",
                          origen(pref, None), None))
        if bpn:
            filas.append((bpn, "Autorretenciones · Personas naturales", f"{nombre} · base", "BASE", [], None))
            filas.append((rpn, "Autorretenciones · Personas naturales", f"{nombre} · autorretención", "VALOR",
                          [], None))
    prefijos_renta = sorted({p for *_, pr in CONCEPTOS_350 + AUTORRETENCIONES_350 if pr
                             for p in ((pr,) if isinstance(pr, str) else pr)})
    T = "Totales"
    filas += [
        (129, T, "Menos retenciones practicadas en exceso o indebidas o por operaciones anuladas, "
                 "rescindidas o resueltas", "VALOR", [_cta(p, None, "solo") for p in prefijos_renta], None),
        (130, T, "Total retenciones renta y complementario", "FORMULA", [], f"{_suma(*SUMA_130)} - r129"),
        (131, "Retenciones a título de IVA", "A responsables del impuesto sobre las ventas", "VALOR",
         [_cta("2367", None, "excluir")], None),
        (132, "Retenciones a título de IVA", "Practicadas por servicios a no residentes o no domiciliados",
         "VALOR", [], None),
        (133, "Retenciones a título de IVA", "Menos retenciones practicadas en exceso o indebidas o por "
                                             "operaciones anuladas, rescindidas o resueltas", "VALOR",
         [_cta("2367", None, "solo")], None),
        (134, "Retenciones a título de IVA", "Total retenciones IVA", "FORMULA", [], "r131 + r132 - r133"),
        (135, T, "Retenciones impuesto timbre nacional", "VALOR", [_cta("236565", None, None)], None),
        (136, T, "Total retenciones", "FORMULA", [], "r130 + r134 + r135"),
        (137, T, "Sanciones", "VALOR", [], None),
        (138, T, "Total retenciones más sanciones", "FORMULA", [], "r136 + r137"),
    ]
    return sorted(filas, key=lambda f: f[0])


ESTRUCTURAS = {
    ("300", 2026): _estructura_300,
    ("350", 2026): _estructura_350,
}


async def renglones(db: AsyncSession, empresa_id: int, formulario: str, anio: int) -> List[ERPFormularioRenglon]:
    return list((await db.execute(select(ERPFormularioRenglon).where(
        ERPFormularioRenglon.empresa_id == empresa_id, ERPFormularioRenglon.formulario == formulario,
        ERPFormularioRenglon.anio == anio).order_by(ERPFormularioRenglon.renglon))).scalars())


async def sembrar_formulario(db: AsyncSession, empresa_id: int, formulario: str, anio: int) -> int:
    """Siembra la estructura validada del año si la empresa no tiene ningún
    renglón para ese formulario y año. Devuelve cuántos sembró."""
    if await renglones(db, empresa_id, formulario, anio):
        return 0
    estructura = ESTRUCTURAS.get((formulario, anio))
    if estructura is None:
        return 0
    filas = estructura()
    for renglon, seccion, descripcion, tipo, origen, formula in filas:
        db.add(ERPFormularioRenglon(empresa_id=empresa_id, formulario=formulario, anio=anio, renglon=renglon,
                                    seccion=seccion, descripcion=descripcion, tipo=tipo, origen=origen,
                                    formula=formula))
    await db.flush()
    return len(filas)


async def asegurar_renglones(db: AsyncSession, empresa_id: int, formulario: str, anio: int):
    await sembrar_formulario(db, empresa_id, formulario, anio)
    filas = await renglones(db, empresa_id, formulario, anio)
    if not filas:
        validados = sorted(a for f, a in ESTRUCTURAS if f == formulario)
        raise ErrorFiscal(
            f"No hay renglones del formulario {formulario} para {anio}. La estructura validada contra la "
            f"DIAN es la de {', '.join(map(str, validados))}: cópiela a {anio} desde la configuración de "
            "renglones y revísela contra el formulario prescrito para ese año.")
    return filas


async def copiar_anio(db: AsyncSession, empresa_id: int, formulario: str, desde_anio: int, hacia_anio: int) -> int:
    if await renglones(db, empresa_id, formulario, hacia_anio):
        raise ErrorFiscal(f"El formulario {formulario} ya tiene renglones en {hacia_anio}.")
    origen = await asegurar_renglones(db, empresa_id, formulario, desde_anio)
    for r in origen:
        db.add(ERPFormularioRenglon(empresa_id=empresa_id, formulario=formulario, anio=hacia_anio,
                                    renglon=r.renglon, seccion=r.seccion, descripcion=r.descripcion,
                                    tipo=r.tipo, origen=list(r.origen or []), formula=r.formula))
    await db.flush()
    return len(origen)


# ─── Fórmulas ─────────────────────────────────────────────────────────────────

_FORMULA_OK = re.compile(r"^[\sr0-9+\-*().]*$")
_REF = re.compile(r"r(\d+)")


def referencias(formula: str) -> List[int]:
    return [int(n) for n in _REF.findall(formula or "")]


def validar_formula(formula: str) -> None:
    """Solo `rNN`, números, + - *, paréntesis y `max0(…)`."""
    limpio = (formula or "").replace("max0", "")
    if not formula or not _FORMULA_OK.match(limpio):
        raise ErrorFiscal("La fórmula solo admite renglones (r58), números, + - *, paréntesis y max0(…).")
    try:
        _evaluar(formula, {n: CERO for n in referencias(formula)})
    except Exception:
        raise ErrorFiscal(f"La fórmula «{formula}» no se puede evaluar.")


def _evaluar(formula: str, valores: Dict[int, Decimal]) -> Decimal:
    expr = _REF.sub(lambda m: f"_v[{m.group(1)}]", formula)
    expr = re.sub(r"(?<![\w\[\]])(\d+(?:\.\d+)?)(?![\w\]])", r"_D('\1')", expr)
    return Decimal(eval(expr, {"__builtins__": {}},                        # noqa: S307 — validada
                        {"_v": valores, "_D": Decimal, "max0": lambda x: max(x, CERO)}))


# ─── Cálculo del borrador ─────────────────────────────────────────────────────

PERIODICIDADES = ("BIMESTRAL", "CUATRIMESTRAL", "ANUAL")
MESES_POR_PERIODO = {"BIMESTRAL": 2, "CUATRIMESTRAL": 4, "ANUAL": 12}


def redondear_mil(v: Decimal) -> Decimal:
    """Al múltiplo de mil más cercano, como pide el instructivo de la DIAN."""
    return (v / 1000).quantize(Decimal(1), rounding=ROUND_HALF_UP) * 1000


def meses_por_periodo(formulario: str, periodicidad: str) -> int:
    return 1 if formulario == "350" else MESES_POR_PERIODO[periodicidad]


def periodo_de(formulario: str, periodicidad: str, fecha: date) -> int:
    return (fecha.month - 1) // meses_por_periodo(formulario, periodicidad) + 1


def rango_periodo(formulario: str, periodicidad: str, anio: int, periodo: int) -> Tuple[date, date]:
    n = meses_por_periodo(formulario, periodicidad)
    if not 1 <= periodo <= 12 // n:
        raise ErrorFiscal(f"El período del formulario {formulario} ({periodicidad.lower() if formulario == '300' else 'mensual'}) "
                          f"va de 1 a {12 // n}.")
    primer_mes = (periodo - 1) * n + 1
    return date(anio, primer_mes, 1), _fin_de_mes(anio, primer_mes + n - 1)


def _coincide(o: dict, g: Grupo, cuentas, ivas: Dict[int, Decimal]) -> bool:
    tipo = o.get("tipo")
    if tipo == "impuesto":
        ok = g.impuesto_id == o.get("id")
    elif tipo == "retencion":
        ok = g.retencion_id is not None and g.retencion_id == o.get("id")
    elif tipo == "iva_tarifa":
        ok = g.impuesto_id in ivas and ivas[g.impuesto_id] == Decimal(str(o.get("tarifa")))
    elif tipo == "cuenta":
        c = cuentas.get(g.cuenta_id)
        ok = c is not None and c.codigo.startswith(str(o.get("prefijo") or "~"))
    else:
        return False
    if not ok:
        return False
    if o.get("lado") and tipo != "cuenta" and g.lado != o["lado"]:
        return False
    if o.get("persona") and g.persona != o["persona"]:
        return False
    dev = o.get("devoluciones")
    if dev == "excluir" and g.dev or dev == "solo" and not g.dev:
        return False
    return True


async def calcular_formulario(db: AsyncSession, empresa_id: int, formulario: str, anio: int,
                              periodo: int) -> dict:
    emp = await db.get(ERPEmpresa, empresa_id)
    periodicidad = (emp.periodicidad_iva if emp is not None else None) or "BIMESTRAL"
    desde, hasta = rango_periodo(formulario, periodicidad, anio, periodo)
    filas = await asegurar_renglones(db, empresa_id, formulario, anio)

    cuentas = await cuentas_de(db, empresa_id)
    prefijos = {str(o.get("prefijo")) for r in filas for o in (r.origen or [])
                if o.get("tipo") == "cuenta" and o.get("prefijo")}
    extra = [c.id for c in cuentas.values() if any(c.codigo.startswith(p) for p in prefijos)]
    grupos = await _grupos(db, empresa_id, desde, hasta, extra)
    await _clasificar(db, empresa_id, grupos)
    ivas = {i.id: Decimal(str(i.porcentaje)) for i in (await db.execute(select(ERPTipoImpuesto).where(
        ERPTipoImpuesto.empresa_id == empresa_id,
        func.coalesce(ERPTipoImpuesto.tipo_texto, "IVA") == "IVA"))).scalars()}

    crudo: Dict[int, Decimal] = {}
    redondo: Dict[int, Decimal] = {}
    for r in filas:
        if r.tipo == "FORMULA":
            continue
        total = CERO
        for o in r.origen or []:
            signo = -1 if o.get("signo") == -1 else 1
            for g in grupos:
                if _coincide(o, g, cuentas, ivas):
                    if r.tipo == "BASE":
                        total += signo * g.base_signada
                    else:
                        total += signo * (g.valor_cuenta if o.get("tipo") == "cuenta" else g.valor)
        crudo[r.renglon] = total
        redondo[r.renglon] = redondear_mil(total)

    # Las fórmulas se evalúan sobre los renglones ya redondeados, como en el
    # formulario; el «sin redondear» de una fórmula usa los valores crudos.
    formulas = {r.renglon: r.formula for r in filas if r.tipo == "FORMULA"}
    pendientes = dict(formulas)
    while pendientes:
        avance = False
        for n, f in list(pendientes.items()):
            refs = referencias(f)
            if all(x in redondo or x not in formulas for x in refs):
                for x in refs:
                    redondo.setdefault(x, CERO)
                    crudo.setdefault(x, CERO)
                redondo[n] = redondear_mil(_evaluar(f, redondo))
                crudo[n] = _evaluar(f, crudo)
                del pendientes[n]
                avance = True
        if not avance:
            raise ErrorFiscal("Las fórmulas de los renglones " + ", ".join(map(str, sorted(pendientes)))
                              + " se refieren unas a otras en círculo.")

    salida = [{"renglon": r.renglon, "seccion": r.seccion, "descripcion": r.descripcion, "tipo": r.tipo,
               "formula": r.formula, "valor": redondo.get(r.renglon, CERO),
               "sin_redondear": crudo.get(r.renglon, CERO),
               "sin_configurar": r.tipo != "FORMULA" and not r.origen} for r in filas]

    ultimo = (await db.execute(select(ERPFormularioBorrador).where(
        ERPFormularioBorrador.empresa_id == empresa_id, ERPFormularioBorrador.formulario == formulario,
        ERPFormularioBorrador.anio == anio, ERPFormularioBorrador.periodo == periodo)
        .order_by(ERPFormularioBorrador.id.desc()).limit(1))).scalar_one_or_none()
    comparacion = None
    if ultimo is not None:
        guardado = {int(k): Decimal(str(v)) for k, v in (ultimo.valores or {}).items()}
        diferencias = {x["renglon"]: x["valor"] - guardado.get(x["renglon"], CERO) for x in salida
                       if x["valor"] != guardado.get(x["renglon"], CERO)}
        comparacion = {"borrador_id": ultimo.id, "usuario": ultimo.usuario, "nota": ultimo.nota,
                       "fecha": ultimo.created_at, "guardado": guardado, "diferencias": diferencias}
        for x in salida:
            x["guardado"] = guardado.get(x["renglon"], CERO)
            x["diferencia"] = x["valor"] - x["guardado"]

    nombres = {"300": "Formulario 300 · Declaración del impuesto sobre las ventas (borrador)",
               "350": "Formulario 350 · Declaración de retenciones en la fuente (borrador)"}
    columnas = [Columna("valor", "Valor"), Columna("sin_redondear", "Sin redondear")]
    if comparacion:
        columnas += [Columna("guardado", "Instantánea"), Columna("diferencia", "Diferencia")]
    etiqueta = f"Año {anio} · período {periodo:02d} ({desde.isoformat()} a {hasta.isoformat()})"
    if formulario == "300":
        etiqueta += f" · {periodicidad.lower()}"
    tabla = TablaReporte(nombres[formulario], await encabezado(db, empresa_id),
                         [etiqueta, "Borrador: no reemplaza la declaración presentada ante la DIAN."],
                         columnas, titulo_concepto="Renglón")
    seccion = None
    for x in salida:
        if x["seccion"] != seccion:
            seccion = x["seccion"]
            tabla.filas.append(Fila(seccion or "", es_titulo=True))
        nombre = x["descripcion"] + (" · sin configurar" if x["sin_configurar"] else "")
        tabla.filas.append(Fila(nombre, codigo=str(x["renglon"]), nivel=1, es_total=x["tipo"] == "FORMULA",
                                valores={c.clave: x.get(c.clave) for c in columnas}))
    return {"formulario": formulario, "anio": anio, "periodo": periodo, "periodicidad": periodicidad,
            "desde": desde, "hasta": hasta, "renglones": salida, "comparacion": comparacion, "tabla": tabla}


async def guardar_borrador(db: AsyncSession, empresa_id: int, formulario: str, anio: int, periodo: int,
                           usuario: str, nota: Optional[str] = None) -> ERPFormularioBorrador:
    datos = await calcular_formulario(db, empresa_id, formulario, anio, periodo)
    b = ERPFormularioBorrador(empresa_id=empresa_id, formulario=formulario, anio=anio, periodo=periodo,
                              desde=datos["desde"], hasta=datos["hasta"], usuario=usuario, nota=nota,
                              valores={str(x["renglon"]): float(x["valor"]) for x in datos["renglones"]})
    db.add(b)
    await db.flush()
    return b
