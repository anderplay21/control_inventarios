"""
Cierre contable del año: cierre anual (período 13, comprobante CA),
reapertura, bloqueo definitivo, traslado del resultado a ejercicios anteriores
y verificación de saldos por tercero.

El libro es continuo: los saldos de balance no se «reabren» cada año porque
los reportes acumulan desde el principio. Lo que cierra el año es el CA, que
deja en cero las cuentas de resultado (clases 4 a 7) contra la utilidad o la
pérdida del ejercicio. Mientras el CA esté vigente, los meses del año quedan
cerrados y no se pueden reabrir uno a uno.

Nada de aquí hace commit: lo hace quien llama.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Dict, List, Optional

from fastapi import HTTPException
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import erp_motor
from app.infrastructure.models.erp import (
    ERPComprobante, ERPComprobanteLinea, ERPPlanCuenta, EstadoComprobante, NaturalezaCuenta,
)
from app.infrastructure.models.erp_nucleo import ERPEventoContable, ERPPeriodo, ERPTercero

EVENTO_CIERRE = "CIERRE_ANUAL"
EVENTO_TRASLADO = "TRASLADO_RESULTADO"
CLASES_RESULTADO = ("4", "5", "6", "7")


def _r(v) -> Decimal:
    return erp_motor._redondear(v)


async def _periodos(db: AsyncSession, empresa_id: int, anio: int, bloquear: bool = True) -> Dict[int, ERPPeriodo]:
    """Los períodos 1 a 13 del año, creándolos si faltan y bloqueando sus filas."""
    for mes in range(1, 14):
        await erp_motor.periodo_de(db, empresa_id, date(anio, min(mes, 12), 1), mes)
    q = select(ERPPeriodo).where(ERPPeriodo.empresa_id == empresa_id, ERPPeriodo.anio == anio,
                                 ERPPeriodo.mes.between(1, 13)).order_by(ERPPeriodo.mes)
    if bloquear:
        q = q.with_for_update()
    return {p.mes: p for p in (await db.execute(q.execution_options(populate_existing=True))).scalars()}


async def cierre_vigente(db: AsyncSession, empresa_id: int, anio: int) -> Optional[ERPComprobante]:
    return (await db.execute(select(ERPComprobante).where(
        ERPComprobante.empresa_id == empresa_id, ERPComprobante.evento == EVENTO_CIERRE,
        ERPComprobante.periodo == f"{anio}-13",
        ERPComprobante.estado == EstadoComprobante.CONTABILIZADO).order_by(ERPComprobante.id.desc())
        .limit(1))).scalar_one_or_none()


async def traslado_vigente(db: AsyncSession, empresa_id: int, anio: int) -> Optional[ERPComprobante]:
    return (await db.execute(select(ERPComprobante).where(
        ERPComprobante.empresa_id == empresa_id, ERPComprobante.evento == EVENTO_TRASLADO,
        ERPComprobante.referencia == f"RESULTADO-{anio}",
        ERPComprobante.estado == EstadoComprobante.CONTABILIZADO).limit(1))).scalar_one_or_none()


def _ahora() -> datetime:
    return datetime.now(timezone.utc)


# ─── Estado del año ───────────────────────────────────────────────────────────

async def estado_anio(db: AsyncSession, empresa_id: int, anio: int) -> dict:
    """La tabla de 13 filas: los meses y el «Año», con estado, último cierre y
    última reapertura, más el cierre y el traslado vigentes."""
    periodos = await _periodos(db, empresa_id, anio, bloquear=False)
    ca = await cierre_vigente(db, empresa_id, anio)
    tr = await traslado_vigente(db, empresa_id, anio)
    filas = []
    for mes in range(1, 14):
        p = periodos[mes]
        filas.append({"mes": mes, "nombre": "Año" if mes == 13 else None, "estado": p.estado,
                      "cerrado_por": p.cerrado_por, "cerrado_en": p.cerrado_en,
                      "reabierto_por": p.reabierto_por, "reabierto_en": p.reabierto_en,
                      "motivo_reapertura": p.motivo_reapertura})
    bloqueado = any(p.estado == "BLOQUEADO" for p in periodos.values())
    return {"anio": anio, "filas": filas,
            "cierre": {"comprobante_id": ca.id, "numero": ca.numero} if ca else None,
            "traslado": {"comprobante_id": tr.id, "numero": tr.numero} if tr else None,
            "puede_cerrar": ca is None and not bloqueado,
            "puede_reabrir": ca is not None and not bloqueado,
            "puede_bloquear": ca is not None and not bloqueado,
            "puede_trasladar": ca is not None and tr is None}


# ─── Cerrar el año ────────────────────────────────────────────────────────────

async def _motivos_por_mes(db: AsyncSession, empresa_id: int, anio: int, periodos: Dict[int, ERPPeriodo]) -> List[dict]:
    motivos = []
    for mes in range(1, 13):
        if periodos[mes].estado != "ABIERTO":
            continue
        borradores = (await db.execute(select(func.count()).select_from(ERPComprobante).where(
            ERPComprobante.empresa_id == empresa_id, ERPComprobante.periodo == f"{anio}-{mes:02d}",
            ERPComprobante.estado == EstadoComprobante.BORRADOR))).scalar() or 0
        pendientes = (await db.execute(select(func.count()).select_from(ERPEventoContable).where(
            ERPEventoContable.empresa_id == empresa_id, ERPEventoContable.estado.in_(("PENDIENTE", "FALLIDO")),
            func.extract("year", ERPEventoContable.fecha) == anio,
            func.extract("month", ERPEventoContable.fecha) == mes))).scalar() or 0
        if borradores:
            motivos.append({"mes": mes, "motivo": f"{borradores} comprobante(s) en borrador"})
        if pendientes:
            motivos.append({"mes": mes, "motivo": f"{pendientes} evento(s) contable(s) sin contabilizar"})
    return motivos


async def saldos_resultado(db: AsyncSession, empresa_id: int, anio: int) -> Dict[tuple, Decimal]:
    """Saldo débito − crédito de las cuentas de resultado del año por (cuenta,
    centro de costo), sin el período 13."""
    filas = (await db.execute(
        select(ERPComprobanteLinea.cuenta_id, ERPComprobanteLinea.centro_costo_id,
               func.coalesce(func.sum(ERPComprobanteLinea.debito), 0),
               func.coalesce(func.sum(ERPComprobanteLinea.credito), 0))
        .join(ERPComprobante, ERPComprobante.id == ERPComprobanteLinea.comprobante_id)
        .join(ERPPlanCuenta, ERPPlanCuenta.id == ERPComprobanteLinea.cuenta_id)
        .where(ERPComprobante.empresa_id == empresa_id,
               ERPComprobante.estado.in_(erp_motor.ESTADOS_EN_LIBROS),
               ERPComprobante.fecha.between(date(anio, 1, 1), date(anio, 12, 31)),
               func.coalesce(ERPComprobante.periodo, "").notlike("%-13"),
               func.left(ERPPlanCuenta.codigo, 1).in_(CLASES_RESULTADO))
        .group_by(ERPComprobanteLinea.cuenta_id, ERPComprobanteLinea.centro_costo_id))).all()
    return {(c, cc): _r(d) - _r(k) for c, cc, d, k in filas if _r(d) != _r(k)}


async def cerrar_anio(db: AsyncSession, empresa_id: int, anio: int, usuario: str) -> ERPComprobante:
    """Genera el CA en el período 13 (31 de diciembre) y cierra los períodos 1
    a 13. Si un mes abierto tiene borradores o eventos pendientes, no cambia
    nada y dice qué falta en cada mes."""
    periodos = await _periodos(db, empresa_id, anio)
    if await cierre_vigente(db, empresa_id, anio) is not None:
        raise HTTPException(409, f"El año {anio} ya tiene cierre vigente.")
    if any(p.estado == "BLOQUEADO" for p in periodos.values()):
        raise HTTPException(409, f"El año {anio} tiene períodos bloqueados: no se puede cerrar de nuevo.")
    motivos = await _motivos_por_mes(db, empresa_id, anio, periodos)
    if motivos:
        nombres = ["", "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
                   "octubre", "noviembre", "diciembre"]
        detalle = "; ".join(f"{nombres[m['mes']]}: {m['motivo']}" for m in motivos)
        raise HTTPException(409, {"mensaje": f"No se cerró ningún mes. {detalle}.", "meses": motivos})

    saldos = await saldos_resultado(db, empresa_id, anio)
    if not saldos:
        raise HTTPException(409, f"El año {anio} no tiene saldos en cuentas de resultado: no hay nada que cerrar.")
    lineas = []
    resultado = Decimal(0)              # positivo = utilidad
    for (cuenta_id, cc), saldo in sorted(saldos.items(), key=lambda x: (x[0][0], x[0][1] or 0)):
        resultado -= saldo
        lineas.append(erp_motor.Linea("cierre", debito=-saldo if saldo < 0 else 0, credito=saldo if saldo > 0 else 0,
                                      cuenta_id=cuenta_id, centro_costo_id=cc,
                                      concepto=f"Cierre del ejercicio {anio}"))
    if resultado > 0:
        lineas.append(erp_motor.Linea("utilidad_ejercicio", credito=resultado, concepto=f"Utilidad del ejercicio {anio}"))
    elif resultado < 0:
        lineas.append(erp_motor.Linea("perdida_ejercicio", debito=-resultado, concepto=f"Pérdida del ejercicio {anio}"))
    if periodos[13].estado != "ABIERTO":
        periodos[13].estado = "ABIERTO"
    # Las cuentas de resultado se cancelan por cuenta y centro de costo, no por
    # tercero: el CA no exige tercero en sus líneas.
    ca = await erp_motor.asentar(
        db, empresa_id=empresa_id, evento=EVENTO_CIERRE, tipo="CA", fecha=date(anio, 12, 31),
        concepto=f"Cierre del ejercicio {anio}", lineas=lineas, usuario=usuario,
        documento_tipo="cierre_anual", documento_numero=f"CIERRE-{anio}", periodo_mes=13,
        exigir_tercero=False)
    ahora = _ahora()
    for p in periodos.values():
        p.estado, p.cerrado_por, p.cerrado_en = "CERRADO", usuario, ahora
    await erp_motor.auditar(db, empresa_id=empresa_id, entidad="periodo", entidad_id=periodos[13].id,
                            accion="CERRAR_ANIO", usuario=usuario,
                            despues={"anio": anio, "comprobante": ca.numero, "resultado": str(resultado)})
    await db.flush()
    return ca


# ─── Reabrir, bloquear y trasladar ────────────────────────────────────────────

async def reabrir_anio(db: AsyncSession, empresa_id: int, anio: int, motivo: Optional[str],
                       usuario: str) -> ERPComprobante:
    """Reversa el CA el 31 de diciembre en el período 13. Los meses 1 a 12
    siguen cerrados y se reabren uno a uno."""
    if not motivo or not motivo.strip():
        raise HTTPException(422, "Diga por qué se reabre el año: queda constancia en la auditoría.")
    periodos = await _periodos(db, empresa_id, anio)
    if any(p.estado == "BLOQUEADO" for p in periodos.values()):
        raise HTTPException(409, f"El año {anio} está bloqueado definitivamente. Registre el ajuste en un "
                                 "período abierto en vez de reabrirlo.")
    ca = await cierre_vigente(db, empresa_id, anio)
    if ca is None:
        raise HTTPException(409, f"El año {anio} no tiene cierre vigente.")
    tr = await traslado_vigente(db, empresa_id, anio)
    if tr is not None:
        raise HTTPException(409, f"El resultado de {anio} ya se trasladó ({tr.numero}): anule primero el "
                                 "traslado.")
    periodos[13].estado = "ABIERTO"
    reverso = await erp_motor.reversar(db, ca.id, usuario, motivo.strip(), fecha=date(anio, 12, 31),
                                       periodo_mes=13)
    p13 = periodos[13]
    p13.motivo_reapertura, p13.reabierto_por, p13.reabierto_en = motivo.strip(), usuario, _ahora()
    await erp_motor.auditar(db, empresa_id=empresa_id, entidad="periodo", entidad_id=p13.id,
                            accion="REABRIR_ANIO", usuario=usuario, motivo=motivo.strip(),
                            despues={"anio": anio, "reverso": reverso.numero})
    await db.flush()
    return reverso


async def bloquear_anio(db: AsyncSession, empresa_id: int, anio: int, usuario: str) -> None:
    """Bloqueo definitivo: los 13 períodos quedan BLOQUEADO. Exige el CA."""
    periodos = await _periodos(db, empresa_id, anio)
    if await cierre_vigente(db, empresa_id, anio) is None:
        raise HTTPException(409, f"Primero hay que cerrar el año {anio}.")
    for p in periodos.values():
        p.estado = "BLOQUEADO"
    await erp_motor.auditar(db, empresa_id=empresa_id, entidad="periodo", entidad_id=periodos[13].id,
                            accion="BLOQUEAR_ANIO", usuario=usuario, despues={"anio": anio})
    await db.flush()


async def trasladar_resultado(db: AsyncSession, empresa_id: int, anio: int, usuario: str,
                              fecha: Optional[date] = None) -> ERPComprobante:
    """Pasa la utilidad (3605) o la pérdida (3610) del año cerrado a
    resultados de ejercicios anteriores (3705/3710), una sola vez."""
    ca = await cierre_vigente(db, empresa_id, anio)
    if ca is None:
        raise HTTPException(409, f"Primero hay que cerrar el año {anio}.")
    if await traslado_vigente(db, empresa_id, anio) is not None:
        raise HTTPException(409, f"El resultado de {anio} ya se trasladó.")
    fecha = fecha or date(anio + 1, 1, 1)
    if fecha.year <= anio:
        raise HTTPException(422, "El traslado va en una fecha del año siguiente.")
    lineas = (await db.execute(select(ERPComprobanteLinea).where(
        ERPComprobanteLinea.comprobante_id == ca.id,
        ERPComprobanteLinea.papel.in_(("utilidad_ejercicio", "perdida_ejercicio"))))).scalars().all()
    utilidad = sum((_r(l.credito) - _r(l.debito) for l in lineas), Decimal(0))
    if utilidad > 0:
        asiento = [erp_motor.Linea("utilidad_ejercicio", debito=utilidad),
                   erp_motor.Linea("utilidades_acumuladas", credito=utilidad)]
    elif utilidad < 0:
        asiento = [erp_motor.Linea("perdidas_acumuladas", debito=-utilidad),
                   erp_motor.Linea("perdida_ejercicio", credito=-utilidad)]
    else:
        raise HTTPException(409, f"El resultado de {anio} es cero: no hay nada que trasladar.")
    comp = await erp_motor.asentar(
        db, empresa_id=empresa_id, evento=EVENTO_TRASLADO, tipo="CA", fecha=fecha,
        concepto=f"Traslado del resultado del ejercicio {anio}", lineas=asiento, usuario=usuario,
        documento_tipo="traslado_resultado", documento_numero=f"RESULTADO-{anio}", exigir_tercero=False)
    await db.flush()
    return comp


async def exigir_mes_reabrible(db: AsyncSession, empresa_id: int, anio: int, mes: int) -> None:
    """Un mes no se reabre suelto mientras el año tenga cierre vigente: el CA
    no cancelaría lo que entre después."""
    if mes == 13:
        raise HTTPException(409, "El período 13 se reabre desde Cierre contable → Reabrir año.")
    if await cierre_vigente(db, empresa_id, anio) is not None:
        raise HTTPException(409, f"El año {anio} tiene cierre vigente: reabra primero el año en Cierre contable.")


# ─── Cierre de cuentas por tercero ────────────────────────────────────────────

async def verificar_terceros(db: AsyncSession, empresa_id: int, anio: int) -> List[dict]:
    """Por cada cuenta que exige tercero y tiene saldo al cierre del año: saldo
    total, suma por tercero, saldo sin tercero y los terceros con saldo
    contrario a la naturaleza de la cuenta."""
    hasta = date(anio, 12, 31)
    filas = (await db.execute(
        select(ERPComprobanteLinea.cuenta_id, ERPComprobanteLinea.tercero_id,
               func.coalesce(func.sum(ERPComprobanteLinea.debito), 0),
               func.coalesce(func.sum(ERPComprobanteLinea.credito), 0))
        .join(ERPComprobante, ERPComprobante.id == ERPComprobanteLinea.comprobante_id)
        .join(ERPPlanCuenta, ERPPlanCuenta.id == ERPComprobanteLinea.cuenta_id)
        .where(ERPComprobante.empresa_id == empresa_id, ERPComprobante.estado.in_(erp_motor.ESTADOS_EN_LIBROS),
               ERPComprobante.fecha <= hasta, ERPPlanCuenta.exige_tercero.is_(True))
        .group_by(ERPComprobanteLinea.cuenta_id, ERPComprobanteLinea.tercero_id))).all()
    por_cuenta: Dict[int, Dict[Optional[int], Decimal]] = defaultdict(dict)
    for cuenta_id, tercero_id, d, k in filas:
        por_cuenta[cuenta_id][tercero_id] = _r(d) - _r(k)
    if not por_cuenta:
        return []
    cuentas = {c.id: c for c in (await db.execute(select(ERPPlanCuenta).where(
        ERPPlanCuenta.id.in_(list(por_cuenta))))).scalars()}
    ids_t = {t for v in por_cuenta.values() for t in v if t}
    terceros = {t.id: t for t in (await db.execute(select(ERPTercero).where(ERPTercero.id.in_(ids_t)))).scalars()} \
        if ids_t else {}
    salida = []
    for cuenta_id, saldos in sorted(por_cuenta.items(), key=lambda x: cuentas[x[0]].codigo):
        c = cuentas[cuenta_id]
        total = sum(saldos.values(), Decimal(0))
        sin_tercero = saldos.get(None, Decimal(0))
        con_tercero = total - sin_tercero
        debito = c.naturaleza == NaturalezaCuenta.DEBITO
        contrarios = [{"tercero_id": t, "tercero": terceros[t].razon_social if t in terceros else str(t),
                       "saldo": str(v)} for t, v in saldos.items()
                      if t and v and ((v < 0) if debito else (v > 0))]
        if not total and not sin_tercero and not contrarios:
            continue
        salida.append({"cuenta_id": c.id, "codigo": c.codigo, "nombre": c.nombre,
                       "naturaleza": c.naturaleza.value if hasattr(c.naturaleza, "value") else str(c.naturaleza),
                       "saldo_total": str(total), "suma_terceros": str(con_tercero),
                       "sin_tercero": str(sin_tercero), "contrarios": contrarios})
    return salida


async def reclasificar_tercero(db: AsyncSession, empresa_id: int, cuenta_id: int, tercero_id: int,
                               fecha: date, usuario: str, valor: Optional[Decimal] = None) -> ERPComprobante:
    """Comprobante AC que pasa el saldo sin tercero de una cuenta al tercero
    elegido. Requiere período abierto en la fecha."""
    cuenta = await db.get(ERPPlanCuenta, cuenta_id)
    tercero = await db.get(ERPTercero, tercero_id)
    if cuenta is None or cuenta.empresa_id not in (None, empresa_id):
        raise HTTPException(404, "Esa cuenta no existe.")
    if tercero is None or tercero.empresa_id != empresa_id:
        raise HTTPException(404, "Ese tercero no existe en la empresa.")
    saldo = (await db.execute(
        select(func.coalesce(func.sum(ERPComprobanteLinea.debito - ERPComprobanteLinea.credito), 0))
        .join(ERPComprobante, ERPComprobante.id == ERPComprobanteLinea.comprobante_id)
        .where(ERPComprobante.empresa_id == empresa_id, ERPComprobante.estado.in_(erp_motor.ESTADOS_EN_LIBROS),
               ERPComprobante.fecha <= fecha, ERPComprobanteLinea.cuenta_id == cuenta_id,
               ERPComprobanteLinea.tercero_id.is_(None)))).scalar()
    monto = _r(valor if valor is not None else saldo)
    if not monto:
        raise HTTPException(409, f"La cuenta {cuenta.codigo} no tiene saldo sin tercero a esa fecha.")
    # Saldo débito sin tercero: se acredita sin tercero y se debita con él (y
    # al revés si el saldo es crédito).
    sin = erp_motor.Linea("reclasificacion", debito=0 if monto > 0 else -monto, credito=monto if monto > 0 else 0,
                          cuenta_id=cuenta_id, concepto=f"Reclasificación del saldo sin tercero de {cuenta.codigo}")
    con = erp_motor.Linea("reclasificacion", debito=monto if monto > 0 else 0, credito=0 if monto > 0 else -monto,
                          cuenta_id=cuenta_id, tercero_id=tercero_id,
                          concepto=f"Reclasificación a {tercero.razon_social}")
    return await erp_motor.asentar(
        db, empresa_id=empresa_id, evento="RECLASIFICACION_TERCERO", tipo="AC", fecha=fecha,
        concepto=f"Reclasificación del saldo sin tercero de {cuenta.codigo} a {tercero.razon_social}",
        lineas=[sin, con], usuario=usuario, documento_tipo="reclasificacion_tercero", exigir_tercero=False)
