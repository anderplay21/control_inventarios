"""
El motor contable: de un hecho económico a un asiento que cuadra.

Reemplaza a `_generar_asiento`, que tenía tres defectos que hacían la
contabilidad poco confiable:

  1. **Fallaba en silencio.** `if no cuadra: return None`. La factura se
     guardaba, el asiento no se creaba, y nadie se enteraba hasta que el balance
     no cuadraba meses después. Acá un asiento que no cuadra levanta una
     excepción y tumba la transacción entera: mejor que la factura no se guarde
     a que se guarde sin contabilizar.

  2. **Toleraba un descuadre de un peso.** `abs(d - c) > 1.0`. Un peso por
     documento, mil documentos al mes, y el balance se va sin que nadie sepa por
     qué. La tolerancia ahora es de medio centavo, que es solo el error de
     redondeo del `round(x, 2)`.

  3. **Numeraba con `count(*) + 1`.** Dos comprobantes simultáneos reciben el
     mismo número. Ahora sale de un contador con bloqueo de fila, por empresa y
     por tipo.

Y añade lo que faltaba: comprueba que el período esté abierto, resuelve las
cuentas por REGLA en vez de tenerlas escritas en el código, y deja constancia en
la auditoría.
"""
import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Sequence

from fastapi import HTTPException
from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.models.erp import (
    EstadoComprobante, TipoComprobante,
    ERPAuditoria, ERPComprobante, ERPComprobanteLinea, ERPPlanCuenta,
)
from app.infrastructure.models.erp_nucleo import (
    ERPEventoContable, ERPPeriodo, ERPReglaContable, ERPTercero,
)

# Medio centavo. Es el error que puede dejar `round(x, 2)` sobre unas pocas
# líneas, y nada más. Cualquier diferencia mayor es un error de cálculo, no de
# redondeo, y tiene que doler.
TOLERANCIA = Decimal("0.005")

CENTAVO = Decimal("0.01")


def _redondear(valor: Any) -> Decimal:
    """A dos decimales, con redondeo bancario al alza en el medio.

    Se hace en Decimal y no en float: `0.1 + 0.2` en float no es `0.3`, y esa
    diferencia acumulada sobre cien líneas es exactamente el descuadre que nadie
    logra explicar.
    """
    if valor is None:
        return Decimal("0")
    return Decimal(str(valor)).quantize(CENTAVO, rounding=ROUND_HALF_UP)


class Linea:
    """Una línea del asiento, antes de saber en qué cuenta cae.

    Se nombra por su PAPEL —«cartera», «ingreso», «iva_generado»— y no por un
    número de cuenta. Quien llama al motor no sabe de cuentas; la regla contable
    decide cuál cumple cada papel.
    """

    __slots__ = ("papel", "debito", "credito", "tercero_id", "centro_costo_id",
                 "concepto", "condicion", "base", "cuenta_id", "tercero_texto",
                 "item_ref", "impuesto_id", "retencion_id")

    def __init__(self, papel: str, debito: Any = 0, credito: Any = 0, *,
                 tercero_id: Optional[int] = None,
                 centro_costo_id: Optional[int] = None,
                 concepto: Optional[str] = None,
                 condicion: str = "",
                 base: Any = None,
                 cuenta_id: Optional[int] = None,
                 tercero_texto: Optional[str] = None,
                 item_ref: Optional[str] = None,
                 impuesto_id: Optional[int] = None,
                 retencion_id: Optional[int] = None):
        self.papel = papel
        self.debito = _redondear(debito)
        self.credito = _redondear(credito)
        self.tercero_id = tercero_id
        self.centro_costo_id = centro_costo_id
        self.concepto = concepto
        self.condicion = condicion
        self.base = _redondear(base) if base is not None else None
        # Cuando quien llama ya sabe la cuenta —un pago que sale de una cuenta
        # bancaria concreta— se pasa directa y no se busca regla.
        self.cuenta_id = cuenta_id
        # Solo para reversar líneas antiguas cuyo tercero quedó como texto sin
        # asociar: el contrario conserva ese texto en vez de quedar sin tercero.
        self.tercero_texto = tercero_texto
        # «MODULO:REFERENCIA» del ítem, para buscar sus cuentas propias
        # (erp_cuentas_item): «ERP:SERV-TRANSP», «WMS:LLANTA-295».
        self.item_ref = item_ref
        # El impuesto (erp_tipos_impuesto) o la retención (erp_reglas_impuesto)
        # de la línea: su cuenta manda sobre la regla general (nivel TRIBUTARIA)
        # y quedan en la línea contable, con `base`, para el F300 y el F350.
        self.impuesto_id = impuesto_id
        self.retencion_id = retencion_id


class ErrorContable(HTTPException):
    """Un problema que impide contabilizar, con el motivo puesto.

    Es una excepción y no un `return None` a propósito: lo segundo deja el
    documento guardado sin asiento, que es la forma más cara de fallar porque no
    se nota hasta el cierre.
    """

    def __init__(self, mensaje: str, detalle: Optional[dict] = None):
        super().__init__(422, {"contabilidad": mensaje, **(detalle or {})})
        self.mensaje = mensaje


# ─── Períodos ─────────────────────────────────────────────────────────────────

async def periodo_de(db: AsyncSession, empresa_id: int, fecha: date,
                     mes: Optional[int] = None) -> ERPPeriodo:
    """El período de esa fecha, creándolo abierto si es el primero.

    Se crea al vuelo en vez de exigir que alguien abra cada mes a mano: obligar a
    abrir el período antes de poder facturar el día 1 es fricción que no protege
    de nada. Lo que sí protege es que no se pueda contabilizar en uno CERRADO, y
    eso es una decisión explícita de alguien.

    `mes` explícito solo para el 0 (apertura) y el 13 (cierre anual); por
    omisión, el mes de la fecha.
    """
    mes = fecha.month if mes is None else mes

    def _buscar():
        return db.execute(select(ERPPeriodo).where(
            ERPPeriodo.empresa_id == empresa_id,
            ERPPeriodo.anio == fecha.year,
            ERPPeriodo.mes == mes))

    periodo = (await _buscar()).scalar_one_or_none()
    if periodo is not None:
        return periodo

    # Leer-y-si-no-crear es una carrera: dos peticiones simultáneas no encuentran
    # el período, las dos lo insertan, y la segunda choca contra `uq_erp_periodo`.
    # Pasa de verdad —el día 1 de cada mes, con cuatro workers— y el usuario ve un
    # 500 al facturar. `ON CONFLICT DO NOTHING` deja que gane cualquiera de las
    # dos sin que la otra falle.
    await db.execute(text(
        "INSERT INTO erp_periodos (empresa_id, anio, mes, estado, created_at, updated_at) "
        "VALUES (:e, :a, :m, 'ABIERTO', now(), now()) "
        "ON CONFLICT (empresa_id, anio, mes) DO NOTHING"),
        {"e": empresa_id, "a": fecha.year, "m": mes})

    # Se relee en vez de confiar en lo insertado: si ganó la otra transacción, el
    # período existente es el que manda —y podría estar CERRADO—.
    periodo = (await _buscar()).scalar_one_or_none()
    if periodo is None:
        raise ErrorContable(
            f"No se pudo abrir el período {fecha.year}-{mes:02d}.")
    return periodo


async def exigir_periodo_abierto(db: AsyncSession, empresa_id: int,
                                 fecha: date, mes: Optional[int] = None) -> ERPPeriodo:
    periodo = await periodo_de(db, empresa_id, fecha, mes)
    if periodo.estado != "ABIERTO":
        raise ErrorContable(
            f"El período {fecha.year}-{periodo.mes:02d} está "
            f"{periodo.estado.lower()}. Reábralo si de verdad hay que registrar "
            f"algo ahí; quedará constancia de quién lo hizo y por qué.")
    return periodo


def hoy_colombia() -> date:
    """Fecha de Bogotá (UTC-5, sin horario de verano).

    La fecha UTC ya es «mañana» desde las 7 p. m.: una anulación hecha esa
    noche quedaba con fecha del día siguiente y, el último día del mes, en el
    período siguiente.
    """
    return (datetime.now(timezone.utc) - timedelta(hours=5)).date()


# ─── Qué cuenta en los libros ─────────────────────────────────────────────────
# Un comprobante ANULADO sigue en los libros: `reversar` lo deja con ese estado
# y asienta su contrario, CONTABILIZADO. Los dos juntos suman cero. Si un saldo
# contara solo los CONTABILIZADOS, tomaría la reversión sin el original y cada
# anulación quedaría contada dos veces. Solo el BORRADOR queda por fuera.
ESTADOS_EN_LIBROS = (EstadoComprobante.CONTABILIZADO, EstadoComprobante.ANULADO)


# ─── Consecutivos ─────────────────────────────────────────────────────────────

PREFIJOS = {
    TipoComprobante.INGRESO: "RC",
    TipoComprobante.EGRESO: "CE",
    TipoComprobante.DIARIO: "CD",
}


async def siguiente_numero(db: AsyncSession, empresa_id: int,
                           tipo: Optional[TipoComprobante], anio: int,
                           prefijo: Optional[str] = None) -> str:
    """El consecutivo del comprobante, sin carreras y en tiempo constante.

    El número lleva el año porque los consecutivos contables se reinician cada
    ejercicio.

    POR QUÉ UNA TABLA DE CONSECUTIVOS
    Antes se calculaba con `max(substring(numero from '[0-9]+$')::int)` sobre las
    filas del talonario. Ningún índice sirve para eso, así que cada comprobante
    nuevo releía TODOS los del año: con mil comprobantes se nota, con cien mil el
    sistema se arrastra, y el costo crece con el uso. Es el peor tipo de lentitud
    porque aparece cuando el cliente ya depende del sistema.

    `UPDATE ... RETURNING` sobre una fila resuelve las dos cosas a la vez: es
    O(1) y el propio bloqueo de fila serializa a quienes numeran el mismo
    talonario, sin cerrojo aparte y sin estorbar a los demás.
    """
    # Un talonario que no es de comprobantes (el de recibos de caja, «RCJ») pasa
    # su prefijo explícito y comparte la misma mecánica.
    prefijo = prefijo or PREFIJOS.get(tipo, "CD")

    # `ON CONFLICT DO NOTHING` para el primer comprobante del talonario; dos
    # peticiones simultáneas ahí no chocan, y la de después toma el bloqueo.
    await db.execute(text(
        "INSERT INTO erp_consecutivos (empresa_id, prefijo, anio, ultimo) "
        "VALUES (:e, :p, :a, 0) ON CONFLICT (empresa_id, prefijo, anio) DO NOTHING"),
        {"e": empresa_id, "p": prefijo, "a": anio})

    siguiente = (await db.execute(text(
        "UPDATE erp_consecutivos SET ultimo = ultimo + 1 "
        "WHERE empresa_id = :e AND prefijo = :p AND anio = :a "
        "RETURNING ultimo"),
        {"e": empresa_id, "p": prefijo, "a": anio})).scalar()

    return f"{prefijo}-{anio}-{siguiente:06d}"


# ─── Reglas contables ─────────────────────────────────────────────────────────

async def cuenta_para(db: AsyncSession, empresa_id: int, evento: str,
                      papel: str, condicion: str = "") -> ERPReglaContable:
    """Qué cuenta cumple ese papel en ese evento.

    Busca primero la regla específica de la condición y cae a la general. Si no
    hay ninguna, **falla con un mensaje que dice qué configurar**: antes esto
    creaba la cuenta al vuelo con `_get_or_create_cuenta`, y así un error de
    tipeo en un código producía una cuenta nueva que nadie había definido.
    """
    # Una memoria por sesión. Un asiento corriente pide tres o cuatro papeles y
    # un proceso de cierre contabiliza cientos de documentos seguidos: sin esto,
    # cada línea de cada uno vuelve a preguntar por la misma regla. Dentro de una
    # transacción la configuración no cambia, así que releerla no aporta nada.
    memoria = db.info.setdefault("erp_reglas", {})
    clave = (empresa_id, evento, papel, condicion)
    if clave in memoria:
        return memoria[clave]

    reglas = (await db.execute(select(ERPReglaContable).where(
        ERPReglaContable.empresa_id == empresa_id,
        ERPReglaContable.evento == evento,
        ERPReglaContable.papel == papel,
        ERPReglaContable.activa.is_(True),
        or_(ERPReglaContable.condicion == condicion,
            ERPReglaContable.condicion == "")))).scalars().all()

    # La específica manda sobre la general.
    especifica = next((r for r in reglas if r.condicion == condicion and condicion), None)
    regla = especifica or next((r for r in reglas if r.condicion == ""), None)

    if regla is None:
        raise ErrorContable(
            f"No hay regla contable para «{papel}» en el evento «{evento}». "
            f"Defínala en Configuración → Reglas contables, indicando qué cuenta "
            f"del plan cumple ese papel.",
            {"evento": evento, "papel": papel})

    # Solo se memoriza el acierto: si falta la regla y alguien la crea, el
    # siguiente intento debe encontrarla en vez de repetir el error.
    memoria[clave] = regla
    return regla


# ─── Jerarquía de cuentas ─────────────────────────────────────────────────────
#
# Para cada línea manda la primera cuenta que exista, en este orden:
#   1. la explícita de la línea (quien llama ya sabe la cuenta);
#   2. la del ítem para ese papel (erp_cuentas_item);
#   3. la del tercero para ese papel (cuenta CxC / CxP propias);
#   4. la regla de la condición;
#   5. la regla general.
# Los niveles 2 y 3 solo desde la fecha de vigencia de la empresa
# (`jerarquia_cuentas_desde`): sin fecha, el motor se comporta como antes.

# Qué columna de erp_cuentas_item cumple cada papel.
PAPELES_ITEM: Dict[str, str] = {
    "ingreso": "cuenta_ingreso_id",
    "inventario": "cuenta_inventario_id",
    "costo_venta": "cuenta_costo_id",
    "devolucion": "cuenta_devolucion_id",
}
# Qué cuenta propia del tercero cumple cada papel.
PAPELES_TERCERO: Dict[str, str] = {
    "cartera": "cuenta_cxc_id",
    "proveedor": "cuenta_cxp_id",
}


async def _jerarquia_desde(db: AsyncSession, empresa_id: int) -> Optional[date]:
    memoria = db.info.setdefault("erp_jerarquia", {})
    if empresa_id not in memoria:
        from app.infrastructure.models.erp import ERPEmpresa
        memoria[empresa_id] = (await db.execute(select(ERPEmpresa.jerarquia_cuentas_desde)
                                                .where(ERPEmpresa.id == empresa_id))).scalar()
    return memoria[empresa_id]


async def _cuenta_del_item(db: AsyncSession, empresa_id: int, item_ref: str,
                           papel: str) -> Optional[int]:
    from app.infrastructure.models.erp_nucleo import ERPCuentaItem
    columna = PAPELES_ITEM.get(papel)
    if not columna or ":" not in item_ref:
        return None
    modulo, referencia = item_ref.split(":", 1)
    memoria = db.info.setdefault("erp_cuentas_item", {})
    clave = (empresa_id, modulo.upper(), referencia)
    if clave not in memoria:
        memoria[clave] = (await db.execute(select(ERPCuentaItem).where(
            ERPCuentaItem.empresa_id == empresa_id, ERPCuentaItem.modulo == clave[1],
            ERPCuentaItem.referencia == referencia))).scalar_one_or_none()
    fila = memoria[clave]
    return getattr(fila, columna) if fila is not None else None


async def _cuenta_del_tercero(db: AsyncSession, tercero_id: int, papel: str) -> Optional[int]:
    columna = PAPELES_TERCERO.get(papel)
    if not columna:
        return None
    memoria = db.info.setdefault("erp_cuentas_tercero", {})
    if tercero_id not in memoria:
        memoria[tercero_id] = (await db.execute(select(
            ERPTercero.cuenta_cxc_id, ERPTercero.cuenta_cxp_id).where(
            ERPTercero.id == tercero_id))).first()
    fila = memoria[tercero_id]
    return getattr(fila, columna) if fila is not None else None


# ─── Nivel tributario ─────────────────────────────────────────────────────────
#
# Una línea con impuesto o retención usa la cuenta del impuesto o de la
# retención, según el documento. Va después de la explícita y antes de la del
# ítem: para un papel tributario, la cuenta del impuesto es más específica. Si
# la columna está vacía se sigue con los demás niveles, como antes.

_IMP_VENTA = ("iva_generado", "impuesto_generado")
_IMP_COMPRA = ("iva_descontable", "impuesto_descontable")
_RETENCIONES = ("retefuente", "reteiva", "reteica")
# Ventas y recaudos: a la empresa le retienen (soportada, activo).
EVENTOS_RETENCION_SOPORTADA = ("VENTA_FACTURA", "VENTA_NOTA_CREDITO", "VENTA_NOTA_DEBITO",
                               "RECAUDO_CLIENTE", "ANTICIPO_CLIENTE", "OTRO_INGRESO",
                               "POS_VENTA", "SERVICIO_EJECUTADO")
# Compras y pagos: la empresa retiene (practicada, pasivo).
EVENTOS_RETENCION_PRACTICADA = ("COMPRA_FACTURA", "COMPRA_NOTA_CREDITO", "COMPRA_NOTA_DEBITO",
                                "COMPRA_DOCUMENTO_SOPORTE", "COMPRA_NOTA_AJUSTE_DS",
                                "PAGO_PROVEEDOR", "OTRO_EGRESO", "ANTICIPO_PROVEEDOR")


def _tabla_tributaria() -> Dict[str, Dict[str, str]]:
    t: Dict[str, Dict[str, str]] = {}
    for ev in ("VENTA_FACTURA", "VENTA_NOTA_DEBITO", "POS_VENTA", "SERVICIO_EJECUTADO"):
        t.setdefault(ev, {}).update({p: "cuenta_ventas_id" for p in _IMP_VENTA})
    for ev in ("VENTA_NOTA_CREDITO", "POS_DEVOLUCION"):
        t.setdefault(ev, {}).update({p: "cuenta_dev_ventas_id" for p in _IMP_VENTA})
    for ev in ("COMPRA_FACTURA", "COMPRA_NOTA_DEBITO", "COMPRA_DOCUMENTO_SOPORTE", "OTRO_EGRESO"):
        t.setdefault(ev, {}).update({p: "cuenta_compras_id" for p in _IMP_COMPRA})
    for ev in ("COMPRA_NOTA_CREDITO", "COMPRA_NOTA_AJUSTE_DS"):
        t.setdefault(ev, {}).update({p: "cuenta_dev_compras_id" for p in _IMP_COMPRA})
    for ev in EVENTOS_RETENCION_SOPORTADA:
        t.setdefault(ev, {}).update({p: "cuenta_soportada_id" for p in _RETENCIONES})
    for ev in EVENTOS_RETENCION_PRACTICADA:
        t.setdefault(ev, {}).update({p: "cuenta_practicada_id" for p in _RETENCIONES})
        t[ev]["retencion_asumida"] = "cuenta_asumida_id"
    return t


# {evento: {papel: columna}}: la columna de erp_tipos_impuesto (impuestos) o de
# erp_reglas_impuesto (retenciones) que da la cuenta de esa línea.
CUENTA_TRIBUTARIA: Dict[str, Dict[str, str]] = _tabla_tributaria()


async def _cuenta_tributaria(db: AsyncSession, evento: Optional[str],
                             linea: "Linea") -> Optional[int]:
    columna = CUENTA_TRIBUTARIA.get(evento or "", {}).get(linea.papel)
    if not columna:
        return None
    if linea.papel in _IMP_VENTA + _IMP_COMPRA:
        if not linea.impuesto_id:
            return None
        from app.infrastructure.models.erp import ERPTipoImpuesto as modelo
        clave = ("I", linea.impuesto_id)
    else:
        if not linea.retencion_id:
            return None
        from app.infrastructure.models.erp_nucleo import ERPReglaImpuesto as modelo
        clave = ("R", linea.retencion_id)
    memoria = db.info.setdefault("erp_cuentas_tributarias", {})
    if clave not in memoria:
        memoria[clave] = await db.get(modelo, clave[1])
    fila = memoria[clave]
    return getattr(fila, columna, None) if fila is not None else None


async def resolver_cuenta(db: AsyncSession, empresa_id: int, evento: Optional[str],
                          linea: "Linea", fecha: date) -> tuple:
    """(cuenta_id, origen) de una línea. `origen` dice qué nivel la dio:
    EXPLICITA, TRIBUTARIA, ITEM, TERCERO, REGLA_CONDICION o REGLA."""
    if linea.cuenta_id is not None:
        return linea.cuenta_id, "EXPLICITA"
    if linea.impuesto_id or linea.retencion_id:
        cuenta_id = await _cuenta_tributaria(db, evento, linea)
        if cuenta_id:
            return cuenta_id, "TRIBUTARIA"
    desde = await _jerarquia_desde(db, empresa_id)
    if desde is not None and fecha >= desde:
        if linea.item_ref:
            cuenta_id = await _cuenta_del_item(db, empresa_id, linea.item_ref, linea.papel)
            if cuenta_id:
                return cuenta_id, "ITEM"
        if linea.tercero_id:
            cuenta_id = await _cuenta_del_tercero(db, linea.tercero_id, linea.papel)
            if cuenta_id:
                return cuenta_id, "TERCERO"
    regla = await cuenta_para(db, empresa_id, evento, linea.papel, linea.condicion)
    return regla.cuenta_id, ("REGLA_CONDICION" if regla.condicion else "REGLA")


# ─── El tercero de las líneas ─────────────────────────────────────────────────

# El tercero de los documentos sin cliente identificado (consumidor final, POS).
# Es el NIT genérico que la DIAN acepta para consumidores finales.
IDENTIFICACION_GENERICA = "222222222222"
NOMBRE_GENERICO = "Consumidores finales"


async def tercero_generico(db: AsyncSession, empresa_id: int) -> int:
    """El id del tercero «Consumidores finales» de la empresa, creándolo si falta.

    Se inserta con `ON CONFLICT DO NOTHING` por la misma razón que los
    períodos: dos facturas de consumidor final simultáneas en una empresa recién
    actualizada no deben chocar entre sí.
    """
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    memoria = db.info.setdefault("erp_tercero_generico", {})
    if empresa_id in memoria:
        return memoria[empresa_id]

    await db.execute(pg_insert(ERPTercero).values(
        empresa_id=empresa_id, tipo_identificacion="SIN_IDENTIFICACION",
        numero_identificacion=IDENTIFICACION_GENERICA, razon_social=NOMBRE_GENERICO,
        es_cliente=True, origen="ERP",
    ).on_conflict_do_nothing(constraint="uq_erp_tercero_ident"))
    tid = (await db.execute(select(ERPTercero.id).where(
        ERPTercero.empresa_id == empresa_id,
        ERPTercero.numero_identificacion == IDENTIFICACION_GENERICA))).scalar_one()
    memoria[empresa_id] = tid
    return tid


async def validar_lineas(db: AsyncSession, empresa_id: int,
                         resueltas: Sequence[tuple], *,
                         permitir_generico: bool = False,
                         exigir_tercero: bool = True) -> None:
    """Lo que toda línea debe cumplir antes de escribirse.

    `resueltas` son pares (Linea, cuenta_id). Comprueba que la cuenta exista, sea
    de la empresa y acepte movimientos, y que lleve tercero —de la empresa—
    cuando la cuenta lo exige. Con `permitir_generico`, la línea sin tercero en
    una cuenta que lo exige recibe el tercero genérico en vez de fallar: es lo
    que piden los documentos de consumidor final. Sin él, falla: un servicio que
    olvidó pasar el tercero debe notarse, no esconderse en el genérico.

    Carga cuentas y terceros en una consulta cada uno, no una por línea.
    """
    ids_cuenta = {c for _, c in resueltas}
    cuentas = {c.id: c for c in (await db.execute(select(ERPPlanCuenta).where(
        ERPPlanCuenta.id.in_(ids_cuenta)))).scalars().all()}

    ids_tercero = {ln.tercero_id for ln, _ in resueltas if ln.tercero_id}
    terceros = {}
    if ids_tercero:
        terceros = {t.id: t.empresa_id for t in (await db.execute(
            select(ERPTercero.id, ERPTercero.empresa_id).where(
                ERPTercero.id.in_(ids_tercero)))).all()}

    for n, (ln, cuenta_id) in enumerate(resueltas, start=1):
        cuenta = cuentas.get(cuenta_id)
        if cuenta is None or (cuenta.empresa_id is not None
                              and cuenta.empresa_id != empresa_id):
            raise ErrorContable(
                f"La cuenta de la línea {n} no existe en la empresa.",
                {"linea": n, "cuenta_id": cuenta_id})
        if cuenta.acepta_movimientos is False:
            raise ErrorContable(
                f"La cuenta {cuenta.codigo} es agrupadora y no acepta "
                f"movimientos. Use una de sus subcuentas.",
                {"linea": n, "cuenta": cuenta.codigo, "papel": ln.papel})
        if ln.tercero_id:
            if terceros.get(ln.tercero_id) != empresa_id:
                raise ErrorContable(
                    f"El tercero de la línea {n} no existe en la empresa.",
                    {"linea": n, "tercero_id": ln.tercero_id})
        elif exigir_tercero and cuenta.exige_tercero and not ln.tercero_texto:
            if permitir_generico:
                ln.tercero_id = await tercero_generico(db, empresa_id)
            else:
                raise ErrorContable(
                    f"La cuenta {cuenta.codigo} exige tercero.",
                    {"linea": n, "cuenta": cuenta.codigo, "papel": ln.papel})


# ─── El asiento ───────────────────────────────────────────────────────────────

async def asentar(
    db: AsyncSession, *,
    empresa_id: int,
    evento: str,
    tipo: Any,
    fecha: date,
    concepto: str,
    lineas: Sequence[Linea],
    usuario: str,
    documento_tipo: Optional[str] = None,
    documento_id: Optional[int] = None,
    documento_numero: Optional[str] = None,
    centro_costo_id: Optional[int] = None,
    moneda: str = "COP",
    tasa_cambio: Any = 1,
    contabilizar: bool = True,
    permitir_generico: bool = False,
    exigir_tercero: bool = True,
    numeracion_id: Optional[int] = None,
    periodo_mes: Optional[int] = None,
) -> ERPComprobante:
    """Convierte un hecho económico en un comprobante contable.

    Comprueba, en este orden y antes de escribir nada:
      1. que haya líneas con importe;
      2. que el período esté abierto;
      3. que cada papel tenga su cuenta configurada;
      4. que débitos y créditos cuadren;
      5. que cada cuenta acepte movimientos y tenga su tercero si lo exige
         (`permitir_generico`: ver `validar_lineas`).

    Cualquier fallo levanta `ErrorContable` y tumba la transacción de quien
    llama. Eso es lo que impide que quede un documento sin su asiento.

    `tipo` es un código del catálogo de tipos de comprobante («CD», «AC»,
    «CA»…) o, por compatibilidad, un `TipoComprobante`: INGRESO numera con RC,
    EGRESO con CE y el resto con CD, como siempre. `numeracion_id` elige otra
    numeración del tipo (por omisión, la preferida). `periodo_mes` solo para el
    13 (cierre anual) y el 0 (apertura).
    """
    from app.core import erp_tipos_comprobante as tipos_cat
    if isinstance(tipo, TipoComprobante):
        tipo_cat, numeracion = await tipos_cat.resolver(
            db, empresa_id, tipos_cat.codigo_de_enum(tipo), numeracion_id)
        tipo_enum = tipo
    else:
        tipo_cat, numeracion = await tipos_cat.resolver(db, empresa_id, str(tipo), numeracion_id)
        tipo_enum = TipoComprobante(tipo_cat.tipo_base)
    mes = fecha.month if periodo_mes is None else periodo_mes

    vivas = [ln for ln in lineas if ln.debito or ln.credito]
    if not vivas:
        raise ErrorContable(
            f"El asiento de «{concepto}» no tiene ninguna línea con importe. "
            f"Un documento en cero no produce contabilidad.")

    await exigir_periodo_abierto(db, empresa_id, fecha, mes)

    # Se resuelven TODAS las cuentas antes de escribir. Si falta una regla, se
    # falla sin haber dejado medio comprobante.
    resueltas: List[tuple] = []
    origenes: List[str] = []
    for ln in vivas:
        cuenta_id, origen = await resolver_cuenta(db, empresa_id, evento, ln, fecha)
        resueltas.append((ln, cuenta_id))
        origenes.append(origen)

    total_debito = sum((ln.debito for ln in vivas), Decimal("0"))
    total_credito = sum((ln.credito for ln in vivas), Decimal("0"))
    diferencia = abs(total_debito - total_credito)

    if diferencia > TOLERANCIA:
        # El detalle va en el error: sin ver las líneas, «no cuadra» obliga a
        # reproducir el cálculo a mano para encontrar cuál sobra.
        raise ErrorContable(
            f"El asiento no cuadra: débitos {total_debito} contra créditos "
            f"{total_credito}, diferencia de {diferencia}.",
            {"lineas": [
                {"papel": ln.papel, "debito": str(ln.debito),
                 "credito": str(ln.credito)} for ln in vivas
            ]})

    # Después del cuadre: un asiento descuadrado es el error más grave y el que
    # debe verse primero. `exigir_tercero=False` solo lo usa `reversar`: el
    # contrario refleja la línea original tal como fue.
    sin_tercero = {id(ln) for ln, _ in resueltas if not ln.tercero_id}
    await validar_lineas(db, empresa_id, resueltas,
                         permitir_generico=permitir_generico,
                         exigir_tercero=exigir_tercero)
    # Las líneas que recibieron el tercero genérico se resolvieron sin tercero:
    # si el genérico tiene cuenta propia para ese papel, manda la suya, igual que
    # mandaría al recontabilizar.
    regeneradas = False
    for i, (ln, cuenta_id) in enumerate(resueltas):
        if id(ln) in sin_tercero and ln.tercero_id and ln.cuenta_id is None:
            nueva, origen = await resolver_cuenta(db, empresa_id, evento, ln, fecha)
            if nueva != cuenta_id:
                resueltas[i], origenes[i] = (ln, nueva), origen
                regeneradas = True
    if regeneradas:
        await validar_lineas(db, empresa_id, resueltas, exigir_tercero=exigir_tercero)

    numero = await siguiente_numero(db, empresa_id, None, fecha.year, prefijo=numeracion.prefijo)
    ahora = datetime.now(timezone.utc)

    comp = ERPComprobante(
        empresa_id=empresa_id,
        numero=numero,
        tipo=tipo_enum,
        tipo_comprobante_id=tipo_cat.id,
        numeracion_id=numeracion.id,
        fecha=fecha,
        concepto=concepto,
        referencia=documento_numero,
        estado=(EstadoComprobante.CONTABILIZADO if contabilizar
                else EstadoComprobante.BORRADOR),
        total_debito=total_debito,
        total_credito=total_credito,
        periodo=f"{fecha.year}-{mes:02d}",
        creado_por=usuario,
        contabilizado_por=usuario if contabilizar else None,
        contabilizado_en=ahora if contabilizar else None,
        evento=evento,
    )
    db.add(comp)
    await db.flush()

    for (ln, cuenta_id), origen in zip(resueltas, origenes):
        db.add(ERPComprobanteLinea(
            papel=ln.papel, condicion=ln.condicion or None, item_ref=ln.item_ref,
            cuenta_fija=origen == "EXPLICITA", cuenta_origen=origen,
            base=ln.base, impuesto_id=ln.impuesto_id, retencion_id=ln.retencion_id,
            comprobante_id=comp.id,
            cuenta_id=cuenta_id,
            debito=ln.debito,
            credito=ln.credito,
            concepto=ln.concepto or concepto,
            tercero_id=ln.tercero_id,
            # Solo el reverso de una línea antigua sin asociar trae texto.
            tercero=None if ln.tercero_id else ln.tercero_texto,
            centro_costo_id=ln.centro_costo_id or centro_costo_id,
        ))

    await auditar(db, empresa_id=empresa_id, entidad="comprobante",
                  entidad_id=comp.id, accion="CONTABILIZAR" if contabilizar else "CREAR",
                  usuario=usuario,
                  documento_origen=f"{documento_tipo}:{documento_numero}"
                  if documento_tipo else None,
                  despues={"numero": numero, "total": str(total_debito),
                           "evento": evento})
    return comp


async def reversar(db: AsyncSession, comprobante_id: int, usuario: str,
                   motivo: str, fecha: Optional[date] = None,
                   periodo_mes: Optional[int] = None) -> ERPComprobante:
    """Anula un comprobante creando su contrario, no borrándolo.

    Un asiento contabilizado no se modifica ni se borra: se reversa. Borrarlo
    dejaría un hueco en el consecutivo y haría imposible explicar por qué el
    libro de un mes cerrado cambió. El contrario entra en la fecha de HOY y no en
    la del original, porque revertir en un período ya cerrado volvería a
    invalidar una declaración presentada.

    `fecha` y `periodo_mes` explícitos solo para reabrir el año: el reverso
    del cierre anual va el 31 de diciembre en el período 13.
    """
    original = await db.get(ERPComprobante, comprobante_id)
    if original is None:
        raise ErrorContable("Ese comprobante no existe.")
    if original.estado == EstadoComprobante.ANULADO:
        raise ErrorContable("Ese comprobante ya está anulado.")
    if not motivo or not motivo.strip():
        raise ErrorContable(
            "Una anulación sin motivo no se puede auditar. Diga por qué se anula.")

    lineas = list((await db.execute(select(ERPComprobanteLinea).where(
        ERPComprobanteLinea.comprobante_id == comprobante_id))).scalars().all())
    if not lineas:
        raise ErrorContable("Ese comprobante no tiene líneas que reversar.")

    hoy = fecha or hoy_colombia()
    await exigir_periodo_abierto(db, original.empresa_id, hoy, periodo_mes)

    contrarias = [
        Linea("reversion", debito=ln.credito, credito=ln.debito,
              cuenta_id=ln.cuenta_id, centro_costo_id=ln.centro_costo_id,
              tercero_id=ln.tercero_id,
              tercero_texto=None if ln.tercero_id else ln.tercero,
              concepto=f"Reversión de {original.numero}",
              # El contrario de un impuesto también es de ese impuesto: así
              # el F300 y el F350 netean lo anulado.
              base=ln.base, impuesto_id=ln.impuesto_id, retencion_id=ln.retencion_id)
        for ln in lineas
    ]

    # El contrario va con el mismo tipo del catálogo (un CA se reversa con un
    # CA); los anteriores al catálogo, con su enum, como siempre.
    tipo_reverso = original.tipo
    if original.tipo_comprobante_id:
        from app.infrastructure.models.erp_nucleo import ERPTipoComprobanteCat
        cat = await db.get(ERPTipoComprobanteCat, original.tipo_comprobante_id)
        if cat is not None:
            tipo_reverso = cat.codigo
    reverso = await asentar(
        db, empresa_id=original.empresa_id, evento="REVERSION",
        tipo=tipo_reverso, fecha=hoy, periodo_mes=periodo_mes,
        concepto=f"Reversión de {original.numero}: {motivo.strip()}",
        lineas=contrarias, usuario=usuario,
        documento_tipo="comprobante", documento_id=original.id,
        documento_numero=original.numero, exigir_tercero=False)

    original.estado = EstadoComprobante.ANULADO

    await auditar(db, empresa_id=original.empresa_id, entidad="comprobante",
                  entidad_id=original.id, accion="ANULAR", usuario=usuario,
                  motivo=motivo.strip(),
                  antes={"estado": "CONTABILIZADO"},
                  despues={"estado": "ANULADO", "reversado_por": reverso.numero})
    return reverso


# ─── Recontabilizar ───────────────────────────────────────────────────────────

_MEMORIAS = ("erp_reglas", "erp_jerarquia", "erp_cuentas_item", "erp_cuentas_tercero",
             "erp_cuentas_tributarias")
LOTE_RECONTABILIZAR = 500


async def recontabilizar(db: AsyncSession, empresa_id: int, desde: date, *,
                         aplicar: bool, usuario: str,
                         commit_por_lote: bool = False) -> Dict[str, Any]:
    """Vuelve a resolver las cuentas de los asientos automáticos desde una fecha.

    Solo toca períodos ABIERTOS, solo líneas que guardaron su papel (las
    anteriores a ese dato no se pueden volver a resolver) y nunca una cuenta
    que puso quien llamó (`cuenta_fija`). Los importes no cambian: solo la
    cuenta. Con `aplicar=False` es la vista previa.

    Va por lotes de comprobantes; con `commit_por_lote` confirma cada lote, para
    no tener bloqueada la tabla en una recontabilización grande. Es idempotente:
    volver a resolver da la misma cuenta, así que se puede reintentar.
    """
    for clave in _MEMORIAS:
        db.info.pop(clave, None)

    cerrados = {(p.anio, p.mes) for p in (await db.execute(select(ERPPeriodo).where(
        ERPPeriodo.empresa_id == empresa_id, ERPPeriodo.estado != "ABIERTO"))).scalars()}
    cambios: List[Dict[str, Any]] = []
    omitidos = set()
    revisados = 0
    ultimo_id = 0
    while True:
        lote = list((await db.execute(select(ERPComprobante).where(
            ERPComprobante.empresa_id == empresa_id,
            ERPComprobante.estado == EstadoComprobante.CONTABILIZADO,
            ERPComprobante.evento.isnot(None),
            ERPComprobante.fecha >= desde,
            ERPComprobante.id > ultimo_id,
        ).order_by(ERPComprobante.id).limit(LOTE_RECONTABILIZAR))).scalars().all())
        if not lote:
            break
        ultimo_id = lote[-1].id
        abiertos = []
        for comp in lote:
            if (comp.fecha.year, comp.fecha.month) in cerrados:
                omitidos.add(f"{comp.fecha.year}-{comp.fecha.month:02d}")
            else:
                abiertos.append(comp)
        if not abiertos:
            continue
        lineas = (await db.execute(select(ERPComprobanteLinea).where(
            ERPComprobanteLinea.comprobante_id.in_([c.id for c in abiertos]),
            ERPComprobanteLinea.papel.isnot(None),
            ERPComprobanteLinea.cuenta_fija.is_(False)))).scalars().all()
        por_comp: Dict[int, list] = {}
        for ln in lineas:
            por_comp.setdefault(ln.comprobante_id, []).append(ln)
        for comp in abiertos:
            revisados += 1
            propios = []
            for ln in por_comp.get(comp.id, []):
                linea = Linea(ln.papel, tercero_id=ln.tercero_id, condicion=ln.condicion or "",
                              item_ref=ln.item_ref, impuesto_id=ln.impuesto_id,
                              retencion_id=ln.retencion_id)
                cuenta_id, origen = await resolver_cuenta(db, empresa_id, comp.evento,
                                                          linea, comp.fecha)
                if cuenta_id != ln.cuenta_id:
                    propios.append((ln, cuenta_id, origen))
            if not propios:
                continue
            # La cuenta nueva tiene que poder recibir el movimiento.
            await validar_lineas(db, empresa_id, [
                (Linea(ln.papel, tercero_id=ln.tercero_id), c) for ln, c, _ in propios],
                exigir_tercero=False)
            detalle = [{"comprobante_id": comp.id, "numero": comp.numero, "fecha": comp.fecha,
                        "linea_id": ln.id, "papel": ln.papel,
                        "cuenta_anterior_id": ln.cuenta_id, "cuenta_nueva_id": c,
                        "origen": o, "debito": float(ln.debito), "credito": float(ln.credito)}
                       for ln, c, o in propios]
            cambios += detalle
            if aplicar:
                for ln, c, o in propios:
                    ln.cuenta_id, ln.cuenta_origen = c, o
                await auditar(
                    db, empresa_id=empresa_id, entidad="comprobante", entidad_id=comp.id,
                    accion="RECONTABILIZAR", usuario=usuario,
                    antes={"lineas": [{"id": d["linea_id"], "cuenta_id": d["cuenta_anterior_id"]}
                                      for d in detalle]},
                    despues={"lineas": [{"id": d["linea_id"], "cuenta_id": d["cuenta_nueva_id"],
                                         "origen": d["origen"]} for d in detalle]})
        if aplicar and commit_por_lote:
            await db.commit()

    # Los códigos de cuenta, para mostrar.
    ids = {d["cuenta_anterior_id"] for d in cambios} | {d["cuenta_nueva_id"] for d in cambios}
    codigos = dict((await db.execute(select(ERPPlanCuenta.id, ERPPlanCuenta.codigo).where(
        ERPPlanCuenta.id.in_(ids)))).all()) if ids else {}
    for d in cambios:
        d["cuenta_anterior"] = codigos.get(d["cuenta_anterior_id"])
        d["cuenta_nueva"] = codigos.get(d["cuenta_nueva_id"])
    return {"desde": desde, "aplicado": aplicar, "comprobantes_revisados": revisados,
            "comprobantes_cambiados": len({d["comprobante_id"] for d in cambios}),
            "cambios": cambios, "periodos_omitidos": sorted(omitidos)}


# ─── Auditoría ────────────────────────────────────────────────────────────────

async def auditar(db: AsyncSession, *, empresa_id: int, entidad: str,
                  entidad_id: int, accion: str, usuario: str,
                  antes: Optional[dict] = None, despues: Optional[dict] = None,
                  motivo: Optional[str] = None, ip: Optional[str] = None,
                  documento_origen: Optional[str] = None) -> None:
    """Deja constancia. No hace commit: va dentro de la transacción de quien llama.

    Es deliberado: una auditoría que se guarda aunque la operación falle
    registraría cosas que no pasaron, y una que se guarda por su cuenta podría
    perderse si la operación se revierte.
    """
    # Se reutiliza la tabla que ya existía, con sus nombres: `datos_antes` y
    # `datos_despues` son texto, así que el detalle va serializado. Crear una
    # segunda tabla de auditoría para el mismo módulo habría dejado dos versiones
    # de la verdad, y nadie sabría cuál mirar.
    db.add(ERPAuditoria(
        empresa_id=empresa_id, modulo="FINANZAS", entidad=entidad,
        entidad_id=entidad_id, accion=accion, usuario=usuario, ip=ip,
        datos_antes=json.dumps(antes, default=str) if antes else None,
        datos_despues=json.dumps(despues, default=str) if despues else None,
        observaciones=motivo, documento_origen=documento_origen))


# ─── La cola de eventos ───────────────────────────────────────────────────────

async def registrar_evento(
    db: AsyncSession, *, empresa_id: int, modulo: str, evento: str,
    documento_tipo: str, documento_id: int, fecha: date,
    importes: Dict[str, Any],
    documento_numero: Optional[str] = None,
    tercero_id: Optional[int] = None,
    centro_costo_id: Optional[int] = None,
    moneda: str = "COP", tasa_cambio: Any = 1,
) -> ERPEventoContable:
    """Anota un hecho económico venido de otro módulo.

    El módulo de origen no sabe de cuentas: dice cuánto va en cada PAPEL
    —`{"ingreso": 1000000, "iva_generado": 190000}`— y el motor decide en qué
    cuenta cae. Eso es lo que permite cambiar el plan de cuentas sin tocar
    ventas, inventarios ni nómina.

    El evento se guarda aunque su contabilización falle. Perder el hecho porque
    faltaba configurar una regla sería perder información real por un problema de
    parametrización.
    """
    # El mismo documento no se anota dos veces: reintentar una operación no debe
    # duplicar el asiento.
    ya = (await db.execute(select(ERPEventoContable).where(
        ERPEventoContable.modulo == modulo,
        ERPEventoContable.evento == evento,
        ERPEventoContable.documento_tipo == documento_tipo,
        ERPEventoContable.documento_id == documento_id))).scalar_one_or_none()
    if ya is not None:
        return ya

    ev = ERPEventoContable(
        empresa_id=empresa_id, modulo=modulo, evento=evento,
        documento_tipo=documento_tipo, documento_id=documento_id,
        documento_numero=documento_numero, fecha=fecha,
        tercero_id=tercero_id, centro_costo_id=centro_costo_id,
        importes={k: str(_redondear(v)) for k, v in importes.items()},
        moneda=moneda, tasa_cambio=tasa_cambio, estado="PENDIENTE")
    db.add(ev)
    await db.flush()
    return ev


# Qué naturaleza tiene cada papel y con qué tipo de comprobante se contabiliza.
# Vive acá y no en la base porque es la gramática del motor —qué significa cada
# papel—, no configuración del negocio: la CUENTA sí se configura, el hecho de
# que la cartera se debite al facturar, no.
# El primer elemento es el código del tipo de comprobante (catálogo
# erp_tipos_comprobante). APERTURA sigue como enum: los saldos iniciales
# numeran con CD desde antes del catálogo.
NATURALEZA_POR_EVENTO: Dict[str, tuple] = {
    # `impuesto_generado` / `impuesto_descontable` son los impuestos que no son
    # IVA (INC, ICUI, ICL): su cuenta sale del catálogo de impuestos.
    "VENTA_FACTURA": ("CD", {
        "cartera": "D", "ingreso": "C", "iva_generado": "C", "impuesto_generado": "C",
        "retefuente": "D", "reteica": "D", "reteiva": "D",
        "descuento": "D", "anticipo_aplicado": "D",
    }),
    "VENTA_NOTA_CREDITO": ("CD", {
        "cartera": "C", "ingreso": "D", "iva_generado": "D", "impuesto_generado": "D",
    }),
    # Espejo de la nota crédito: aumenta lo que el cliente debe por una factura.
    "VENTA_NOTA_DEBITO": ("CD", {
        "cartera": "D", "ingreso": "C", "iva_generado": "C", "impuesto_generado": "C",
    }),
    # «Cerrar sin pago»: el saldo de la factura se da por perdido. La cartera sale
    # contra un gasto, no contra la provisión: si la empresa provisiona, el
    # tratamiento es otro y se configura con su propia regla. El mismo valor
    # queda en cuentas de orden (control / por contra) para seguir la gestión de
    # cobro de lo castigado.
    "CASTIGO_CARTERA": ("CD", {
        "gasto_castigo": "D", "cartera": "C",
        "control_castigo": "D", "contra_castigo": "C",
    }),
    # `retencion_asumida`: el gasto de una retención que la empresa paga sin
    # descontarla al proveedor; la contrapartida es la retención practicada.
    "COMPRA_FACTURA": ("CD", {
        "gasto": "D", "inventario": "D", "iva_descontable": "D", "impuesto_descontable": "D",
        "proveedor": "C", "retefuente": "C", "reteica": "C", "reteiva": "C",
        "retencion_asumida": "D", "por_facturar": "D",
    }),
    # Gastos · Facturas de compra. La nota débito y el documento soporte son una
    # compra más; la nota crédito y la nota de ajuste del documento soporte, su
    # contrario (incluidas las retenciones que se reversan).
    "COMPRA_NOTA_DEBITO": ("CD", {
        "gasto": "D", "inventario": "D", "iva_descontable": "D", "impuesto_descontable": "D",
        "proveedor": "C", "retefuente": "C", "reteica": "C", "reteiva": "C",
        "retencion_asumida": "D", "por_facturar": "D",
    }),
    "COMPRA_DOCUMENTO_SOPORTE": ("CD", {
        "gasto": "D", "inventario": "D", "iva_descontable": "D", "impuesto_descontable": "D",
        "proveedor": "C", "retefuente": "C", "reteica": "C", "reteiva": "C",
        "retencion_asumida": "D", "por_facturar": "D",
    }),
    "COMPRA_NOTA_CREDITO": ("CD", {
        # `anticipo`: lo que la nota excede del saldo de una factura ya pagada
        # queda como saldo a favor del proveedor (133005).
        "proveedor": "D", "anticipo": "D", "gasto": "C", "inventario": "C", "iva_descontable": "C",
        "impuesto_descontable": "C", "por_facturar": "C",
        "retefuente": "D", "reteica": "D", "reteiva": "D", "retencion_asumida": "C",
    }),
    "COMPRA_NOTA_AJUSTE_DS": ("CD", {
        # `anticipo`: lo que la nota excede del saldo de una factura ya pagada
        # queda como saldo a favor del proveedor (133005).
        "proveedor": "D", "anticipo": "D", "gasto": "C", "inventario": "C", "iva_descontable": "C",
        "impuesto_descontable": "C", "por_facturar": "C",
        "retefuente": "D", "reteica": "D", "reteiva": "D", "retencion_asumida": "C",
    }),
    "RECAUDO_CLIENTE": ("RC", {
        "banco": "D", "caja": "D", "cartera": "C",
        "descuento": "D", "retefuente": "D", "reteiva": "D", "reteica": "D",
    }),
    # Pagos recibidos. El anticipo es un pasivo: el dinero entra pero todavía
    # no es venta. Se convierte en cobro de cartera al aplicarlo a una factura,
    # y la venta la reconoce la factura, nunca el anticipo.
    "ANTICIPO_CLIENTE": ("RC", {
        "banco": "D", "caja": "D", "retefuente": "D", "reteiva": "D", "reteica": "D",
        "anticipo": "C",
    }),
    # Dinero que no viene de una venta. La cuenta del crédito la elige quien
    # registra (`contrapartida` va siempre con `cuenta_id`).
    "OTRO_INGRESO": ("RC", {
        "banco": "D", "caja": "D", "retefuente": "D", "reteiva": "D", "reteica": "D",
        "contrapartida": "C",
    }),
    "APLICACION_ANTICIPO": ("CD", {
        "anticipo": "D", "cartera": "C",
    }),
    "PAGO_PROVEEDOR": ("CE", {
        "proveedor": "D", "banco": "C", "caja": "C", "descuento": "C",
        "retefuente": "C", "reteica": "C", "reteiva": "C", "retencion_asumida": "D",
    }),
    # Gastos · Pagos. El anticipo a proveedor es un ACTIVO (133005): el dinero
    # sale pero todavía no es gasto. Se cruza contra proveedores al aplicarlo a
    # una factura de compra, y el gasto lo reconoce la factura.
    "ANTICIPO_PROVEEDOR": ("CE", {
        "anticipo": "D", "banco": "C", "caja": "C",
        "retefuente": "C", "reteiva": "C", "reteica": "C", "retencion_asumida": "D",
    }),
    # Pago directo a cuentas contables (un gasto sin factura causada). La
    # cuenta del débito la elige quien registra (`contrapartida` va siempre
    # con `cuenta_id`).
    "OTRO_EGRESO": ("CE", {
        "contrapartida": "D", "iva_descontable": "D", "impuesto_descontable": "D",
        "banco": "C", "caja": "C",
        "retefuente": "C", "reteiva": "C", "reteica": "C", "retencion_asumida": "D",
    }),
    "APLICACION_ANTICIPO_PROVEEDOR": ("CD", {
        "proveedor": "D", "anticipo": "C",
    }),
    # La carga de saldos de apertura. Sus líneas van con cuenta explícita; el
    # único papel es el ajuste cuando la carga no cuadra, que puede caer a
    # cualquier lado: «*» = positivo al crédito, negativo al débito.
    "SALDOS_INICIALES": (TipoComprobante.APERTURA, {
        "ajuste_saldos_iniciales": "*",
    }),
    # Cierre anual (período 13): las cuentas de resultado van con cuenta
    # explícita; la diferencia, a la utilidad o a la pérdida del ejercicio.
    "CIERRE_ANUAL": ("CA", {
        "utilidad_ejercicio": "C", "perdida_ejercicio": "D",
    }),
    # Traslado del resultado a ejercicios anteriores.
    "TRASLADO_RESULTADO": ("CA", {
        "utilidad_ejercicio": "D", "utilidades_acumuladas": "C",
        "perdidas_acumuladas": "D", "perdida_ejercicio": "C",
    }),
    "INVENTARIO_SALIDA": ("CD", {
        "costo_venta": "D", "inventario": "C",
    }),
    "INVENTARIO_ENTRADA": ("CD", {
        "inventario": "D", "proveedor": "C", "gasto": "C", "por_facturar": "C",
    }),
    # La mercancía vendida que el cliente devuelve y vuelve a la bodega.
    "INVENTARIO_DEVOLUCION": ("CD", {
        "inventario": "D", "costo_venta": "C",
    }),
    # Lo que el conteo o un ajuste encuentra de menos (o da de baja) y de más.
    "INVENTARIO_MERMA": ("CD", {
        "merma": "D", "inventario": "C",
    }),
    "INVENTARIO_SOBRANTE": ("CD", {
        "inventario": "D", "sobrante": "C",
    }),
    "NOMINA_LIQUIDACION": ("CD", {
        "gasto_nomina": "D", "salud": "C", "pension": "C", "retefuente": "C",
        "neto_pagar": "C", "prestaciones": "C", "parafiscales": "C",
    }),
    "ACTIVO_DEPRECIACION": ("CD", {
        "gasto_depreciacion": "D", "depreciacion_acumulada": "C",
    }),
    "SERVICIO_EJECUTADO": ("CD", {
        "cartera": "D", "ingreso": "C", "iva_generado": "C", "costo": "D",
    }),
    # Venta de contado en mostrador: un solo comprobante con el cobro (caja o
    # banco según el medio), el ingreso, el IVA y el costo de lo que salió.
    "POS_VENTA": ("RC", {
        "caja": "D", "banco": "D", "ingreso": "C", "iva_generado": "C",
        "impuesto_generado": "C", "costo_venta": "D", "inventario": "C",
    }),
    # Su inverso: se devuelve el dinero y la mercancía vuelve al inventario.
    "POS_DEVOLUCION": ("CE", {
        "caja": "C", "banco": "C", "devolucion": "D", "iva_generado": "D",
        "impuesto_generado": "D", "costo_venta": "C", "inventario": "D",
    }),
}


async def contabilizar_evento(db: AsyncSession, evento_id: int,
                              usuario: str) -> Optional[ERPComprobante]:
    """Convierte un evento pendiente en su asiento.

    Si falla, el evento queda marcado con el motivo en vez de desaparecer: así se
    puede ver qué falta configurar y volver a intentarlo, en lugar de descubrir
    meses después que un mes entero no se contabilizó.
    """
    ev = await db.get(ERPEventoContable, evento_id)
    if ev is None:
        raise ErrorContable("Ese evento no existe.")
    if ev.estado == "CONTABILIZADO":
        return await db.get(ERPComprobante, ev.comprobante_id) if ev.comprobante_id else None

    gramatica = NATURALEZA_POR_EVENTO.get(ev.evento)
    if gramatica is None:
        ev.estado = "FALLIDO"
        ev.error = (f"El evento «{ev.evento}» no está en la gramática del motor. "
                    f"Hay que declarar qué naturaleza tiene cada papel.")
        ev.intentos = (ev.intentos or 0) + 1
        return None

    tipo, naturalezas = gramatica
    lineas: List[Linea] = []
    for papel, importe in (ev.importes or {}).items():
        valor = _redondear(importe)
        if not valor:
            continue
        naturaleza = naturalezas.get(papel)
        if naturaleza is None:
            ev.estado = "FALLIDO"
            ev.error = (f"El papel «{papel}» no está declarado para el evento "
                        f"«{ev.evento}».")
            ev.intentos = (ev.intentos or 0) + 1
            return None
        if naturaleza == "*":
            naturaleza, valor = ("C", valor) if valor > 0 else ("D", -valor)
        lineas.append(Linea(
            papel,
            debito=valor if naturaleza == "D" else 0,
            credito=valor if naturaleza == "C" else 0,
            tercero_id=ev.tercero_id, centro_costo_id=ev.centro_costo_id))

    try:
        comp = await asentar(
            db, empresa_id=ev.empresa_id, evento=ev.evento, tipo=tipo,
            fecha=ev.fecha,
            concepto=f"{ev.documento_tipo} {ev.documento_numero or ev.documento_id}",
            lineas=lineas, usuario=usuario,
            documento_tipo=ev.documento_tipo, documento_id=ev.documento_id,
            documento_numero=ev.documento_numero,
            centro_costo_id=ev.centro_costo_id,
            moneda=ev.moneda, tasa_cambio=ev.tasa_cambio)
    except HTTPException as e:
        ev.estado = "FALLIDO"
        d = e.detail
        ev.error = str(d.get("contabilidad") if isinstance(d, dict) else d)[:2000]
        ev.intentos = (ev.intentos or 0) + 1
        return None

    ev.estado = "CONTABILIZADO"
    ev.comprobante_id = comp.id
    ev.error = None
    ev.procesado = datetime.now(timezone.utc)
    return comp


# ─── Dígito de verificación ───────────────────────────────────────────────────

# Los pesos del algoritmo de la DIAN. Van en orden desde el dígito menos
# significativo hacia el más significativo.
_PESOS_DV = [3, 7, 13, 17, 19, 23, 29, 37, 41, 43, 47, 53, 59, 67, 71]


def digito_verificacion(nit: str) -> Optional[str]:
    """El DV de un NIT, calculado.

    Se calcula y no se pide: pedirlo invita a que alguien lo escriba mal, y un DV
    equivocado hace rechazar la información exógena entera. El algoritmo es el de
    la DIAN —suma ponderada módulo 11— y no cambia.
    """
    limpio = "".join(c for c in str(nit or "") if c.isdigit())
    if not limpio or len(limpio) > len(_PESOS_DV):
        return None
    suma = sum(int(d) * _PESOS_DV[i]
               for i, d in enumerate(reversed(limpio)))
    resto = suma % 11
    return str(resto if resto < 2 else 11 - resto)
