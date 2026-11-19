"""
El motor tributario: qué impuestos y retenciones aplican, y por cuánto.

Antes un impuesto era un porcentaje plano en `erp_tipos_impuesto`. Eso alcanza
para el IVA de una factura sencilla y para nada más:

  · Sin **vigencia**, cambiar una tarifa reescribe cómo se calculó lo que ya se
    declaró.
  · Sin **base mínima**, la retención en la fuente se practica sobre compras que
    la norma excluye.
  · Sin **concepto**, no hay forma de saber si algo es honorarios (11 %) o
    compras generales (2,5 %).
  · Sin **municipio**, el ICA no se puede calcular: cada uno tiene su tarifa.
  · Sin las marcas del **tercero**, se le retiene a un autorretenedor.

Todo eso es configuración, no código. Acá va solo el mecanismo: cómo se escoge
la regla vigente y cómo se calcula. Las tarifas viven en `erp_reglas_impuesto` y
se cambian sin desplegar.

Lo que este motor NO hace: decidir si algo es honorarios o compras. Eso lo dice
quien factura, escogiendo el concepto. Adivinarlo desde la descripción sería
adivinar la retención, y equivocarse ahí tiene consecuencias con la DIAN.
"""
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Sequence

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.models.erp_nucleo import (
    ERPParametroFiscal, ERPReglaImpuesto, ERPTercero,
)

CENTAVO = Decimal("0.01")
# Las tarifas van con cuatro decimales: la ReteICA se fija en por mil (9,66 ‰ =
# 0,966 %), y redondearla a centavo la convertía en 0,97 %.
DIEZMILESIMA = Decimal("0.0001")


def _r(valor: Any) -> Decimal:
    if valor is None:
        return Decimal("0")
    return Decimal(str(valor)).quantize(CENTAVO, rounding=ROUND_HALF_UP)


def _tarifa(valor: Any) -> Decimal:
    if valor is None:
        return Decimal("0")
    return Decimal(str(valor)).quantize(DIEZMILESIMA, rounding=ROUND_HALF_UP)


def _pesos(valor: Decimal) -> str:
    """400000 → «400.000»; con centavos solo si los hay."""
    v = _r(valor)
    entero = f"{int(v):,}".replace(",", ".")
    centavos = int((v - int(v)) * 100)
    return f"{entero},{centavos:02d}" if centavos else entero


# ─── Varios impuestos por línea ───────────────────────────────────────────────

@dataclass
class ImpuestoDeLinea:
    """Un impuesto aplicado a una línea: sobre la base de la línea."""
    impuesto_id: Optional[int]
    tarifa: Decimal
    valor: Decimal
    base: Decimal
    tipo: str = "IVA"


@dataclass
class LineaImpuestos:
    bruto: Decimal          # cantidad × precio
    descuento: Decimal      # valor del descuento
    subtotal: Decimal       # base gravable: bruto − descuento
    impuesto: Decimal       # suma de los impuestos
    total: Decimal          # subtotal + impuesto
    impuestos: List[ImpuestoDeLinea] = field(default_factory=list)


def calcular_linea(cantidad, precio_unitario, descuento_pct=0, *,
                   impuestos: Sequence[tuple] = ()) -> LineaImpuestos:
    """Una línea con cero, uno o varios impuestos.

    `impuestos` son tuplas `(impuesto_id, tarifa)` o `(impuesto_id, tarifa,
    tipo)`. Cada impuesto se calcula sobre la base de la línea (no en cascada)
    y se redondea a centavos al calcularlo, para que la suma de las líneas sea
    exactamente el total del documento.
    """
    cantidad, precio = Decimal(str(cantidad or 0)), Decimal(str(precio_unitario or 0))
    pct = Decimal(str(descuento_pct or 0))
    if cantidad < 0 or precio < 0:
        raise ValueError("La cantidad y el precio no pueden ser negativos.")
    if not (0 <= pct <= 100):
        raise ValueError("El descuento debe estar entre 0 % y 100 %.")
    bruto = _r(cantidad * precio)
    descuento = _r(bruto * pct / 100)
    subtotal = bruto - descuento
    detalle = []
    for imp in impuestos:
        impuesto_id, tarifa = imp[0], Decimal(str(imp[1] or 0))
        if tarifa < 0:
            raise ValueError("La tarifa del impuesto no puede ser negativa.")
        detalle.append(ImpuestoDeLinea(impuesto_id=impuesto_id, tarifa=tarifa,
                                       valor=_r(subtotal * tarifa / 100), base=subtotal,
                                       tipo=imp[2] if len(imp) > 2 else "IVA"))
    total_imp = sum((d.valor for d in detalle), Decimal("0"))
    return LineaImpuestos(bruto=bruto, descuento=descuento, subtotal=subtotal,
                          impuesto=total_imp, total=subtotal + total_imp, impuestos=detalle)


def papel_impuesto(tipo: str, venta: bool) -> str:
    """El papel de la línea contable de un impuesto: el IVA tiene los suyos;
    INC, ICUI, ICL y otros van como impuesto generado o descontable."""
    if (tipo or "IVA") == "IVA":
        return "iva_generado" if venta else "iva_descontable"
    return "impuesto_generado" if venta else "impuesto_descontable"


# ─── IVA no descontable en compras ────────────────────────────────────────────

@dataclass
class ImpuestoCompra:
    impuesto_id: Optional[int]
    valor: Decimal
    descontable: bool = True
    tipo: str = "IVA"


@dataclass
class LineaCompra:
    """Una línea de compra antes de contabilizar: su papel (gasto o
    inventario), su base y sus impuestos."""
    papel: str
    base: Decimal
    impuestos: List[ImpuestoCompra] = field(default_factory=list)
    cuenta_id: Optional[int] = None
    condicion: str = ""
    item_ref: Optional[str] = None
    tercero_id: Optional[int] = None
    centro_costo_id: Optional[int] = None
    concepto: Optional[str] = None


def distribuir_impuestos_compra(lineas: Sequence[LineaCompra]) -> list:
    """Las líneas débito del asiento de una compra, ya separadas.

    El impuesto descontable va en su propia línea (`iva_descontable` o
    `impuesto_descontable`) con su base. El no descontable —el INC de un
    restaurante, el IVA de un gasto que no da derecho a descuento— se suma a
    la línea de gasto o inventario y no produce línea de impuesto: es costo.
    """
    from app.core.erp_motor import Linea

    salida = []
    for ln in lineas:
        base = _r(ln.base)
        al_costo = sum((_r(i.valor) for i in ln.impuestos if not i.descontable), Decimal("0"))
        salida.append(Linea(ln.papel, debito=base + al_costo, cuenta_id=ln.cuenta_id,
                            condicion=ln.condicion, item_ref=ln.item_ref,
                            tercero_id=ln.tercero_id, centro_costo_id=ln.centro_costo_id,
                            concepto=ln.concepto))
        for i in ln.impuestos:
            if i.descontable and _r(i.valor):
                salida.append(Linea(papel_impuesto(i.tipo, venta=False), debito=_r(i.valor),
                                    impuesto_id=i.impuesto_id, base=base,
                                    tercero_id=ln.tercero_id,
                                    centro_costo_id=ln.centro_costo_id))
    return salida


def lineas_retencion(r: "ImpuestoCalculado", *, tercero_id: Optional[int] = None,
                     venta: bool = False) -> list:
    """Las líneas contables de una retención ya calculada.

    En ventas y recaudos la retención es soportada (débito); en compras y pagos,
    practicada (crédito). Si es asumida, la empresa la paga: un débito al gasto
    (`retencion_asumida`) contra la practicada, y el valor NO se descuenta de lo
    que se le debe al tercero —quien arma el asiento no lo resta del proveedor—.
    """
    from app.core.erp_motor import Linea

    if not r.valor or not r.papel:
        return []
    comun = dict(tercero_id=tercero_id, retencion_id=r.regla_id, base=r.base)
    if venta:
        return [Linea(r.papel, debito=r.valor, **comun)]
    lineas = [Linea(r.papel, credito=r.valor, **comun)]
    if r.asumida:
        lineas.append(Linea("retencion_asumida", debito=r.valor, **comun))
    return lineas


async def asumidas_habilitadas(db: AsyncSession) -> bool:
    from app.infrastructure.models.erp import ERPConfigGeneral
    cfg = await db.get(ERPConfigGeneral, 1)
    return bool(cfg and cfg.tributacion_retenciones_asumidas)


async def multiples_impuestos_habilitados(db: AsyncSession) -> bool:
    from app.infrastructure.models.erp import ERPConfigGeneral
    cfg = await db.get(ERPConfigGeneral, 1)
    return bool(cfg and cfg.tributacion_multiples_impuestos)


class ImpuestoCalculado:
    """El resultado de aplicar una regla: cuánto, sobre qué y por qué."""

    __slots__ = ("impuesto", "concepto", "papel", "base", "tarifa", "valor",
                 "cuenta_id", "regla_id", "motivo", "bloqueado", "asumida")

    def __init__(self, impuesto: str, concepto: str, papel: Optional[str],
                 base: Decimal, tarifa: Decimal, valor: Decimal,
                 cuenta_id: Optional[int], regla_id: Optional[int],
                 motivo: Optional[str] = None, bloqueado: bool = False,
                 asumida: bool = False):
        self.impuesto = impuesto
        self.concepto = concepto
        self.papel = papel
        self.base = base
        self.tarifa = tarifa
        self.valor = valor
        self.cuenta_id = cuenta_id
        self.regla_id = regla_id
        # Por qué NO se aplicó, cuando el valor es cero. Sin esto, «no se retuvo»
        # es indistinguible de «se olvidó retener».
        self.motivo = motivo
        # Cierto cuando el cero NO es una respuesta sino una falla de
        # configuración: quien liquide debe detenerse, no seguir con cero.
        self.bloqueado = bloqueado
        # La empresa la paga sin descontarla al tercero (compras y pagos). Se
        # reporta igual en el F350 y en el certificado.
        self.asumida = asumida

    def como_dict(self) -> dict:
        return {
            "impuesto": self.impuesto, "concepto": self.concepto,
            "papel": self.papel, "base": str(self.base),
            "tarifa": str(self.tarifa), "valor": str(self.valor),
            "cuenta_id": self.cuenta_id, "regla_id": self.regla_id,
            "motivo": self.motivo, "bloqueado": self.bloqueado,
            "asumida": self.asumida,
        }


async def uvt_de(db: AsyncSession, anio: int) -> Decimal:
    """El valor de la UVT de ese año.

    Va en tabla porque cambia cada enero. Sin valor cargado se devuelve cero, y
    entonces las bases mínimas en UVT no filtran nada: es preferible a inventar
    una cifra, porque una UVT equivocada desplaza todas las retenciones.
    """
    valor = (await db.execute(select(ERPParametroFiscal.valor).where(
        ERPParametroFiscal.anio == anio,
        ERPParametroFiscal.clave == "UVT"))).scalar()
    return _r(valor) if valor is not None else Decimal("0")


async def reglas_vigentes(db: AsyncSession, empresa_id: int, impuesto: str,
                          concepto: str, fecha: date,
                          codigo_municipio: Optional[str] = None) -> List[ERPReglaImpuesto]:
    """Las reglas de ese impuesto y concepto que estaban vigentes en esa fecha.

    Vigente EN LA FECHA DEL DOCUMENTO, no hoy: recontabilizar una factura de
    marzo con la tarifa de agosto produce una cifra que no coincide con la que se
    declaró.

    La ReteICA es municipal: solo valen la regla de ese municipio y la general
    (sin municipio). La de Bogotá no aplica a una compra en Medellín.
    """
    consulta = select(ERPReglaImpuesto).where(
        ERPReglaImpuesto.empresa_id == empresa_id,
        ERPReglaImpuesto.impuesto == impuesto,
        ERPReglaImpuesto.concepto == concepto,
        ERPReglaImpuesto.activa.is_(True),
        ERPReglaImpuesto.vigente_desde <= fecha,
        or_(ERPReglaImpuesto.vigente_hasta.is_(None),
            ERPReglaImpuesto.vigente_hasta >= fecha),
    )
    if impuesto == "RETEICA":
        consulta = consulta.where(or_(ERPReglaImpuesto.codigo_municipio.is_(None),
                                      ERPReglaImpuesto.codigo_municipio == "",
                                      ERPReglaImpuesto.codigo_municipio == codigo_municipio))
    return list((await db.execute(consulta.order_by(
        ERPReglaImpuesto.vigente_desde.desc()))).scalars().all())


async def regla_vigente(db: AsyncSession, empresa_id: int, impuesto: str,
                        concepto: Optional[str], fecha: date,
                        codigo_municipio: Optional[str] = None) -> Optional[ERPReglaImpuesto]:
    """La regla que aplica, sin mirar al tercero: la de su municipio antes que
    la general. Sirve para saber a qué retención pertenece un valor que alguien
    digitó, y así su cuenta y su concepto en el asiento."""
    if not concepto:
        return None
    reglas = await reglas_vigentes(db, empresa_id, impuesto, concepto, fecha, codigo_municipio)
    reglas = [r for r in reglas if not r.codigo_municipio or r.codigo_municipio == codigo_municipio]
    reglas.sort(key=lambda r: (1 if r.codigo_municipio else 0), reverse=True)
    return reglas[0] if reglas else None


async def calcular(
    db: AsyncSession, *, empresa_id: int, impuesto: str, concepto: str,
    base: Any, fecha: date, tercero: Optional[ERPTercero] = None,
    codigo_municipio: Optional[str] = None, asumida: bool = False,
) -> ImpuestoCalculado:
    """Cuánto de este impuesto aplica sobre esta base.

    Devuelve siempre un resultado, aunque sea cero: cuando no se aplica, el
    motivo dice por qué. «No se retuvo» y «se olvidó retener» se ven igual en un
    total, y solo el motivo los distingue en una revisión.

    `asumida` marca una retención que la empresa paga sin descontarla al
    tercero (ver `lineas_retencion`).
    """
    base = _r(base)
    reglas = await reglas_vigentes(db, empresa_id, impuesto, concepto, fecha, codigo_municipio)

    if not reglas:
        if impuesto == "RETEICA" and codigo_municipio:
            motivo = (f"No hay regla de RETEICA para el municipio {codigo_municipio} "
                      f"(«{concepto}», vigente al {fecha.isoformat()}).")
        else:
            motivo = (f"No hay regla vigente de {impuesto} para «{concepto}» "
                      f"al {fecha.isoformat()}.")
        return ImpuestoCalculado(
            impuesto, concepto, None, base, Decimal("0"), Decimal("0"), None, None,
            motivo=motivo)

    # La más específica primero: la que nombra el municipio gana sobre la
    # general. El ICA de Bogotá no es el de Medellín.
    def especificidad(r: ERPReglaImpuesto) -> int:
        return ((1 if r.codigo_municipio else 0)
                + (1 if r.codigo_ciiu else 0)
                + (1 if r.aplica_regimen else 0))

    candidatas = [
        r for r in reglas
        if (not r.codigo_municipio or r.codigo_municipio == codigo_municipio)
        and (not r.codigo_ciiu or (tercero and r.codigo_ciiu == tercero.codigo_ciiu))
        and (not r.aplica_regimen or (tercero and r.aplica_regimen == tercero.regimen))
    ]
    if not candidatas:
        return ImpuestoCalculado(
            impuesto, concepto, None, base, Decimal("0"), Decimal("0"), None, None,
            motivo=f"Hay reglas de {impuesto}/{concepto} pero ninguna aplica a este "
                   f"tercero o municipio.")

    regla = sorted(candidatas, key=especificidad, reverse=True)[0]
    # La cuenta practicada; `cuenta_id` es la columna vieja de la misma cosa.
    cuenta = regla.cuenta_practicada_id or regla.cuenta_id

    # ── Exclusiones por el tercero ──
    if tercero is not None:
        if tercero.exento_retencion and impuesto.startswith("RETE"):
            return ImpuestoCalculado(
                impuesto, concepto, regla.papel, base, Decimal("0"), Decimal("0"),
                cuenta, regla.id,
                motivo=f"{tercero.razon_social} está marcado como exento de retención.")
        if regla.excluye_autorretenedor and tercero.autorretenedor:
            return ImpuestoCalculado(
                impuesto, concepto, regla.papel, base, Decimal("0"), Decimal("0"),
                cuenta, regla.id,
                motivo=f"{tercero.razon_social} es autorretenedor: se autorretiene él.")
        if regla.excluye_gran_contribuyente and tercero.gran_contribuyente:
            return ImpuestoCalculado(
                impuesto, concepto, regla.papel, base, Decimal("0"), Decimal("0"),
                cuenta, regla.id,
                motivo=f"{tercero.razon_social} es gran contribuyente.")

    # ── Base mínima ──
    minimo = _r(regla.base_minima_pesos)
    if regla.base_minima_uvt and float(regla.base_minima_uvt) > 0:
        uvt = await uvt_de(db, fecha.year)
        if uvt <= 0:
            # Sin UVT del año, el mínimo es DESCONOCIDO, no cero. Tratarlo como
            # cero hace retener sobre una compra de diez mil pesos: la regla deja
            # de filtrar y nadie lo nota, porque el documento sale bien formado.
            # Se detiene y se dice qué cargar; es un solo campo.
            return ImpuestoCalculado(
                impuesto, concepto, regla.papel, base, _tarifa(regla.tarifa),
                Decimal("0"), cuenta, regla.id,
                motivo=f"No se puede liquidar {impuesto}/{concepto}: la regla "
                       f"exige una base mínima de {regla.base_minima_uvt} UVT y "
                       f"no hay UVT cargada para {fecha.year}. Cárguela en "
                       f"Configuración → Parámetros fiscales.",
                bloqueado=True)
        # Manda la que resulte mayor: la norma fija el mínimo en UVT y el
        # valor en pesos es solo una comodidad para no recalcular.
        minimo = max(minimo, _r(Decimal(str(regla.base_minima_uvt)) * uvt))

    if minimo > 0 and base < minimo:
        return ImpuestoCalculado(
            impuesto, concepto, regla.papel, base, _tarifa(regla.tarifa), Decimal("0"),
            cuenta, regla.id,
            motivo=f"La base de {_pesos(base)} no alcanza el mínimo de {_pesos(minimo)}.")

    tarifa = _tarifa(regla.tarifa)
    valor = _r(base * tarifa / Decimal("100"))
    return ImpuestoCalculado(impuesto, concepto, regla.papel, base, tarifa, valor,
                             cuenta, regla.id, asumida=asumida and valor > 0)


async def liquidar_documento(
    db: AsyncSession, *, empresa_id: int, fecha: date,
    base_gravada: Any, concepto: str,
    tercero: Optional[ERPTercero] = None,
    impuestos: Optional[List[str]] = None,
    base_exenta: Any = 0,
    estricto: bool = True,
) -> Dict[str, Any]:
    """Liquida todos los impuestos de un documento de una vez.

    Devuelve el detalle además del total. El detalle es lo que permite explicarle
    a alguien —o a la DIAN— por qué se retuvo lo que se retuvo, y es también lo
    que alimenta los papeles de trabajo.

    Las retenciones se calculan sobre la base GRAVADA, no sobre el total: retener
    sobre el total incluiría el IVA en la base, que es un error clásico y caro.

    `estricto` distingue emitir de explicar. Al emitir un documento hay que
    detenerse si una regla no se puede liquidar, porque saldría con una retención
    que no es la que la norma pide. Al simular pasa lo contrario: quien pregunta
    «¿qué se retendría?» necesita ver el renglón bloqueado con su motivo, y
    negarse a responder le esconde justamente la respuesta que buscaba.
    """
    impuestos = impuestos or ["IVA", "RETEFUENTE", "RETEICA", "RETEIVA"]
    base_gravada = _r(base_gravada)

    resultados: List[ImpuestoCalculado] = []
    iva = Decimal("0")

    for nombre in impuestos:
        if nombre == "RETEIVA":
            # ReteIVA se calcula sobre el IVA, no sobre la base. Hay que tener el
            # IVA ya liquidado, así que va después.
            continue
        r = await calcular(
            db, empresa_id=empresa_id, impuesto=nombre, concepto=concepto,
            base=base_gravada, fecha=fecha, tercero=tercero,
            codigo_municipio=tercero.codigo_municipio if tercero else None)
        resultados.append(r)
        if nombre == "IVA":
            iva = r.valor

    if "RETEIVA" in impuestos and iva > 0:
        resultados.append(await calcular(
            db, empresa_id=empresa_id, impuesto="RETEIVA", concepto=concepto,
            base=iva, fecha=fecha, tercero=tercero,
            codigo_municipio=tercero.codigo_municipio if tercero else None))

    # Un impuesto bloqueado no se puede resolver poniendo cero: eso emitiría el
    # documento con una retención que no es la que la norma pide. Se detiene acá,
    # con el motivo puesto, para que se corrija la configuración y se reintente.
    bloqueados = [r for r in resultados if r.bloqueado]
    if bloqueados and estricto:
        from app.core.erp_motor import ErrorContable
        raise ErrorContable(
            " ".join(r.motivo for r in bloqueados if r.motivo),
            {"impuestos_bloqueados": [r.como_dict() for r in bloqueados]})

    # Los papeles del asiento, listos para el motor contable.
    papeles: Dict[str, Decimal] = {}
    for r in resultados:
        if r.valor and r.papel:
            papeles[r.papel] = papeles.get(r.papel, Decimal("0")) + r.valor

    total_impuestos = sum((r.valor for r in resultados
                           if not r.impuesto.startswith("RETE")), Decimal("0"))
    total_retenciones = sum((r.valor for r in resultados
                             if r.impuesto.startswith("RETE")), Decimal("0"))

    return {
        "base_gravada": str(base_gravada),
        "base_exenta": str(_r(base_exenta)),
        "total_impuestos": str(total_impuestos),
        "total_retenciones": str(total_retenciones),
        "total_documento": str(base_gravada + _r(base_exenta) + total_impuestos),
        "neto_a_pagar": str(base_gravada + _r(base_exenta) + total_impuestos
                            - total_retenciones),
        "papeles": {k: str(v) for k, v in papeles.items()},
        "detalle": [r.como_dict() for r in resultados],
        # Con qué reglas NO se pudo. En modo estricto no se llega acá; al simular
        # es la parte más útil de la respuesta.
        "bloqueados": [r.como_dict() for r in bloqueados],
    }
