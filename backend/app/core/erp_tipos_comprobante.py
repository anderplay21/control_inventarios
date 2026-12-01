"""
Tipos de comprobante y numeraciones contables por empresa.

Lo comparten la semilla, el motor contable y las pantallas:
  * el catálogo inicial (los 17 tipos de Alegra, los tres talonarios que ya usa
    el motor —CD, RC, CE— y TR por compatibilidad con el enum viejo);
  * la siembra idempotente (no pisa nombres editados);
  * la resolución «código → tipo y numeración preferida», con memoria por
    sesión, que usa `erp_motor.asentar`;
  * el relleno de `tipo_comprobante_id` en los comprobantes existentes.

El contador de cada numeración sigue en `erp_consecutivos (empresa_id,
prefijo, anio)`: ningún número ya emitido cambia.
"""
from __future__ import annotations

from typing import Dict, Optional, Tuple

from sqlalchemy import inspect, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.models.erp import TipoComprobante
from app.infrastructure.models.erp_nucleo import ERPNumeracionContable, ERPTipoComprobanteCat

# (código, nombre, tipo_base, es_sistema)
TIPOS: Tuple[tuple, ...] = (
    ("CD", "Comprobante de diario", "DIARIO", True),
    ("RC", "Comprobante de ingreso", "INGRESO", True),
    ("CE", "Comprobante de egreso", "EGRESO", True),
    ("AC", "Ajuste contable", "AJUSTE", True),
    ("SI", "Saldos iniciales", "APERTURA", True),
    ("CA", "Cierre de periodos contables", "CIERRE", True),
    ("TR", "Traslado", "TRASLADO", True),
    ("CSC", "Ajustes por cierre sin pago en compras", "DIARIO", True),
    ("CSV", "Ajustes por cierre sin pago en ventas", "DIARIO", True),
    ("DTB", "Ajustes por diferencia en tasa de bancos", "DIARIO", True),
    ("A", "Amortizaciones", "DIARIO", True),
    ("AE", "Avances y anticipos entregados", "DIARIO", True),
    ("AR", "Avances y anticipos recibidos", "DIARIO", True),
    ("CPC", "Cuentas por cobrar", "DIARIO", True),
    ("CPP", "Cuentas por pagar", "DIARIO", True),
    ("D", "Depreciaciones", "DIARIO", True),
    ("IMP", "Impuestos", "DIARIO", True),
    ("ING", "Ingresos", "DIARIO", True),
    ("NO", "Nómina", "DIARIO", True),
    ("PV", "Provisiones", "DIARIO", True),
    ("RET", "Retenciones", "DIARIO", True),
)
# Los que genera su propio asistente: no van en el comprobante manual.
SOLO_ASISTENTE = ("CA", "SI")

# El enum viejo → el código con que numeraba el motor: INGRESO con RC, EGRESO
# con CE y todo lo demás con CD. Así ningún documento cambia de prefijo.
CODIGO_DEL_ENUM = {TipoComprobante.INGRESO: "RC", TipoComprobante.EGRESO: "CE"}


def codigo_de_enum(tipo: TipoComprobante) -> str:
    return CODIGO_DEL_ENUM.get(tipo, "CD")


async def sembrar(db: AsyncSession, empresa_id: int) -> int:
    """Los tipos que falten (por código) y una numeración preferida para cada
    tipo que no tenga ninguna (prefijo = código). No pisa nombres ni
    numeraciones existentes."""
    existentes = {t.codigo: t for t in (await db.execute(select(ERPTipoComprobanteCat).where(
        ERPTipoComprobanteCat.empresa_id == empresa_id))).scalars()}
    nuevos = 0
    for codigo, nombre, base, sistema in TIPOS:
        if codigo in existentes:
            continue
        t = ERPTipoComprobanteCat(empresa_id=empresa_id, codigo=codigo, nombre=nombre, tipo_base=base,
                                  es_sistema=sistema, activo=True)
        db.add(t)
        existentes[codigo] = t
        nuevos += 1
    await db.flush()
    con_numeracion = {tid for (tid,) in (await db.execute(select(ERPNumeracionContable.tipo_comprobante_id).where(
        ERPNumeracionContable.empresa_id == empresa_id))).all()}
    prefijos = {p for (p,) in (await db.execute(select(ERPNumeracionContable.prefijo).where(
        ERPNumeracionContable.empresa_id == empresa_id))).all()}
    for t in existentes.values():
        if t.id in con_numeracion or t.codigo in prefijos:
            continue
        db.add(ERPNumeracionContable(empresa_id=empresa_id, tipo_comprobante_id=t.id, nombre=t.nombre,
                                     prefijo=t.codigo, preferida=True, activa=True))
        prefijos.add(t.codigo)
    await db.flush()
    return nuevos


async def resolver(db: AsyncSession, empresa_id: int, codigo: str,
                   numeracion_id: Optional[int] = None) -> Tuple[ERPTipoComprobanteCat, ERPNumeracionContable]:
    """El tipo de ese código y su numeración (la indicada o la preferida). Si
    la empresa no tiene el catálogo sembrado (esquema viejo), lo siembra en la
    misma transacción antes de fallar."""
    memoria: Dict = db.info.setdefault("erp_tipos_comprobante", {})
    clave = (empresa_id, codigo, numeracion_id)
    if clave in memoria:
        # Un rollback expira lo cargado; entonces se vuelve a buscar.
        if not any(inspect(o).expired for o in memoria[clave]):
            return memoria[clave]
        memoria.clear()

    async def buscar():
        tipo = (await db.execute(select(ERPTipoComprobanteCat).where(
            ERPTipoComprobanteCat.empresa_id == empresa_id,
            ERPTipoComprobanteCat.codigo == codigo))).scalar_one_or_none()
        if tipo is None:
            return None, None
        q = select(ERPNumeracionContable).where(ERPNumeracionContable.tipo_comprobante_id == tipo.id)
        q = q.where(ERPNumeracionContable.id == numeracion_id) if numeracion_id else \
            q.where(ERPNumeracionContable.preferida.is_(True))
        return tipo, (await db.execute(q)).scalar_one_or_none()

    tipo, num = await buscar()
    if tipo is None and not numeracion_id:
        await sembrar(db, empresa_id)
        tipo, num = await buscar()
    from app.core.erp_motor import ErrorContable
    if tipo is None:
        raise ErrorContable(f"El tipo de comprobante «{codigo}» no existe en la empresa.")
    if num is None:
        raise ErrorContable(f"El tipo de comprobante {tipo.codigo} no tiene "
                            + ("esa numeración." if numeracion_id else "numeración preferida."))
    memoria[clave] = (tipo, num)
    return tipo, num


def olvidar(db: AsyncSession) -> None:
    """Tras editar tipos o numeraciones: la memoria de la sesión ya no vale."""
    db.info.pop("erp_tipos_comprobante", None)


async def rellenar_comprobantes(db: AsyncSession) -> int:
    """`tipo_comprobante_id` y `numeracion_id` de los comprobantes anteriores al
    catálogo, sin cambiar ningún número. Primero por prefijo (CD-, RC-, CE-, o
    cualquier prefijo de una numeración de la empresa); si no, por el enum:
    AJUSTE→AC, APERTURA→SI, CIERRE→CA, TRASLADO→TR y el resto→CD.
    Idempotente: solo toma los que no tienen tipo."""
    por_prefijo = await db.execute(text("""
        UPDATE erp_comprobantes c
           SET tipo_comprobante_id = n.tipo_comprobante_id, numeracion_id = n.id
          FROM erp_numeraciones_contables n
         WHERE c.tipo_comprobante_id IS NULL AND n.empresa_id = c.empresa_id
           AND n.prefijo = split_part(c.numero, '-', 1) AND c.numero LIKE '%-%'
    """))
    por_tipo = await db.execute(text("""
        UPDATE erp_comprobantes c
           SET tipo_comprobante_id = t.id
          FROM erp_tipos_comprobante t
         WHERE c.tipo_comprobante_id IS NULL AND t.empresa_id = c.empresa_id
           AND t.codigo = CASE c.tipo::text WHEN 'AJUSTE' THEN 'AC' WHEN 'APERTURA' THEN 'SI'
                                            WHEN 'CIERRE' THEN 'CA' WHEN 'TRASLADO' THEN 'TR'
                                            WHEN 'INGRESO' THEN 'RC' WHEN 'EGRESO' THEN 'CE'
                                            ELSE 'CD' END
    """))
    return (por_prefijo.rowcount or 0) + (por_tipo.rowcount or 0)


# ─── Comprobante contable manual ──────────────────────────────────────────────

CODIGO_DE_TIPO_VIEJO = {"AJUSTE": "AC", "APERTURA": "SI", "CIERRE": "CA", "TRASLADO": "TR",
                        "INGRESO": "RC", "EGRESO": "CE", "DIARIO": "CD"}


async def comprobante_manual(db: AsyncSession, *, empresa_id: int, codigo_tipo: str, fecha, concepto: str,
                             lineas: list, usuario: str, numeracion_id: Optional[int] = None,
                             observaciones: Optional[str] = None, codigo: Optional[str] = None,
                             contabilizar: bool = True):
    """Un comprobante escrito a mano, numerado por el sistema con el tipo y la
    numeración elegidos. `lineas` son dicts con cuenta_id, tercero_id,
    centro_costo_id, documento, descripcion, debito y credito.

    Lo demás lo valida el motor como en cualquier asiento: período abierto,
    cuentas de movimiento, tercero donde la cuenta lo exige (nunca el genérico)
    y cuadre."""
    from decimal import Decimal

    from app.core import erp_motor
    from app.infrastructure.models.erp import ERPComprobanteLinea

    if codigo_tipo in SOLO_ASISTENTE:
        raise erp_motor.ErrorContable(f"Los comprobantes {codigo_tipo} los genera su asistente "
                                      "(cierre anual o saldos iniciales), no el formulario manual.")
    tipo, numeracion = await resolver(db, empresa_id, codigo_tipo, numeracion_id)
    if not tipo.activo:
        raise erp_motor.ErrorContable(f"El tipo de comprobante {tipo.codigo} está inactivo.")
    if not numeracion.activa:
        raise erp_motor.ErrorContable(f"La numeración {numeracion.prefijo} está inactiva.")
    if len(lineas) < 2:
        raise erp_motor.ErrorContable("El comprobante necesita al menos dos líneas.")
    movimientos, documentos = [], []
    for n, l in enumerate(lineas, start=1):
        debito, credito = erp_motor._redondear(l.get("debito")), erp_motor._redondear(l.get("credito"))
        if (debito > 0) == (credito > 0) or debito < 0 or credito < 0:
            raise erp_motor.ErrorContable(f"La línea {n} debe tener débito o crédito, no los dos ni ninguno.",
                                          {"linea": n})
        descripcion = (l.get("descripcion") or "").strip() or None
        movimientos.append(erp_motor.Linea(
            "manual", debito=debito, credito=credito, cuenta_id=l["cuenta_id"],
            tercero_id=l.get("tercero_id"), centro_costo_id=l.get("centro_costo_id"),
            concepto=descripcion or concepto))
        documentos.append((l.get("documento") or "").strip() or None)
    total_d = sum((m.debito for m in movimientos), Decimal(0))
    total_c = sum((m.credito for m in movimientos), Decimal(0))
    if abs(total_d - total_c) > erp_motor.TOLERANCIA:
        raise erp_motor.ErrorContable(
            f"El comprobante no cuadra: débitos {total_d} contra créditos {total_c}, diferencia de "
            f"{abs(total_d - total_c)}.", {"diferencia": str(abs(total_d - total_c))})
    comp = await erp_motor.asentar(
        db, empresa_id=empresa_id, evento="MANUAL", tipo=tipo.codigo, fecha=fecha, concepto=concepto,
        lineas=movimientos, usuario=usuario, documento_tipo="comprobante_manual",
        documento_numero=codigo, numeracion_id=numeracion.id, contabilizar=contabilizar)
    comp.observaciones = observaciones
    if any(documentos):
        filas = (await db.execute(select(ERPComprobanteLinea).where(
            ERPComprobanteLinea.comprobante_id == comp.id).order_by(ERPComprobanteLinea.id))).scalars().all()
        for fila, doc in zip(filas, documentos):
            fila.referencia = doc
    await db.flush()
    return comp
