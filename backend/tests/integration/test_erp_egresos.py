"""Pruebas de Gastos · Pagos (comprobantes de egreso, anticipos a proveedores
y pagos a cuentas contables).

Corren contra un PostgreSQL de verdad, como `test_erp_recibos.py`, del que se
reutilizan el montaje y los ayudantes: los bloqueos `FOR UPDATE`, los
consecutivos y la migración no se comportan igual en SQLite.

Necesitan `URL_PRUEBAS` apuntando a una base DESECHABLE.

Cuentas: la semilla vigente lleva los honorarios en la 511095 (gasto) y su
retención practicada en la 236515 (corrección de la 2365 en
`erp-impuestos-y-retenciones`); los ejemplos del diseño hablaban de la 511035 y
la 236525, anteriores a esa corrección.
"""
import asyncio
import io
from datetime import timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.v1.endpoints import erp as erp_endpoints
from app.api.v1.endpoints import erp_egresos as egresos_endpoints
from app.core import erp_egresos, erp_motor, erp_permisos, erp_semilla
from app.core.erp_egresos import (
    AplicacionEntrada, AplicarAnticipoEntrada, EgresoEntrada, LineaCuentaEntrada, RetencionEntrada,
)
from app.infrastructure.models.erp import (
    ERPComprobante, ERPComprobanteLinea, ERPConfigGeneral, ERPFacturaProveedor,
    ERPMovimientoBancario, ERPPago, EstadoComprobante, EstadoFactura, EstadoPago,
    TipoComprobante, TipoPago,
)
from app.infrastructure.models.erp_egresos import ERPComprobanteEgreso
from app.infrastructure.models.erp_nucleo import ERPParametroFiscal, ERPPeriodo, ERPReglaContable

# Montaje y ayudantes de la factura de venta. Se importan por nombre (no con
# `*`) para no volver a recolectar sus pruebas aquí.
from tests.integration.test_erp_ventas import (  # noqa: F401
    HOY, _Admin, _columnas, _contar, _cuenta, _cuenta_bancaria, _iva19, _lineas_por_cuenta, _perfil,
    _tercero, _Usuario, db, empresa, empresa_sembrada, migracion_en_pruebas, motor,
)

ESQUEMA = "pruebas_pagos_egresos"
PROVEEDOR_NIT = "800200300"


async def _proveedor(db, empresa, **marcas):
    from app.infrastructure.models.erp_nucleo import ERPTercero
    t = (await db.execute(select(ERPTercero).where(
        ERPTercero.empresa_id == empresa.id,
        ERPTercero.numero_identificacion == PROVEEDOR_NIT))).scalar_one_or_none()
    if t is None:
        t = await _tercero(db, empresa, PROVEEDOR_NIT, "Proveedor SAS", es_proveedor=True)
        t.tipo_identificacion, t.digito_verificacion = "NIT", "1"
    for k, v in marcas.items():
        setattr(t, k, v)
    await db.flush()
    return t


async def _cuenta_con_banco(db, empresa, saldo=Decimal("10000000")):
    c = await _cuenta_bancaria(db, empresa, cuenta_contable=(await _cuenta(db, empresa.id, "111005")).id)
    c.saldo_contable = saldo
    await db.flush()
    return c


async def _uvt(db):
    if not (await db.execute(select(ERPParametroFiscal).where(
            ERPParametroFiscal.anio == HOY.year, ERPParametroFiscal.clave == "UVT"))).scalar():
        db.add(ERPParametroFiscal(anio=HOY.year, clave="UVT", valor=50000, descripcion="UVT de pruebas"))
        await db.flush()


async def _asumidas(db, activas: bool):
    cfg = await db.get(ERPConfigGeneral, 1)
    if cfg is None:
        cfg = ERPConfigGeneral(id=1)
        db.add(cfg)
    cfg.tributacion_retenciones_asumidas = activas
    await db.flush()


_n = iter(range(500, 10_000))


async def _factura_proveedor(db, empresa, neto, *, numero=None, tercero=True, nit=None,
                             moneda="COP", estado=EstadoFactura.EMITIDA) -> ERPFacturaProveedor:
    """Una factura de proveedor ya causada (sin asiento: el pago no lo necesita)."""
    t = await _proveedor(db, empresa) if tercero else None
    neto = Decimal(str(neto))
    fp = ERPFacturaProveedor(
        empresa_id=empresa.id, numero_proveedor=numero or f"FC-{next(_n)}",
        proveedor_nombre="Proveedor SAS", proveedor_nit=nit or PROVEEDOR_NIT,
        tercero_id=t.id if t else None, fecha=HOY, fecha_vencimiento=HOY + timedelta(days=30),
        subtotal=neto, total=neto, neto_pagar=neto, saldo=neto, moneda=moneda, estado=estado)
    db.add(fp)
    await db.flush()
    return fp


async def _pago_a_facturas(db, empresa, cuenta, *aplicaciones, **extra) -> ERPComprobanteEgreso:
    t = await _proveedor(db, empresa)
    return await erp_egresos.crear(db, EgresoEntrada(
        tipo_egreso="PAGO_FACTURA", tercero_id=t.id, cuenta_bancaria_id=cuenta.id, fecha=HOY,
        facturas=[AplicacionEntrada(factura_id=f.id, monto=m) for f, m in aplicaciones], **extra),
        "prueba")


async def _anticipo(db, empresa, cuenta, valor, retenciones=()) -> ERPComprobanteEgreso:
    t = await _proveedor(db, empresa)
    return await erp_egresos.crear(db, EgresoEntrada(
        tipo_egreso="ANTICIPO", tercero_id=t.id, cuenta_bancaria_id=cuenta.id, fecha=HOY,
        valor=valor, retenciones=list(retenciones)), "prueba")


async def _honorarios(db, empresa, cuenta, asumida=False, **extra) -> ERPComprobanteEgreso:
    t = await _proveedor(db, empresa)
    gasto = await _cuenta(db, empresa.id, "511095")
    return await erp_egresos.crear(db, EgresoEntrada(
        tipo_egreso="CUENTAS", tercero_id=t.id, cuenta_bancaria_id=cuenta.id, fecha=HOY,
        lineas=[LineaCuentaEntrada(cuenta_id=gasto.id, descripcion="Asesoría jurídica",
                                   valor_unitario=Decimal("1000000"))],
        retenciones=[RetencionEntrada(tipo="RETEFUENTE", concepto="Honorarios", asumida=asumida)],
        **extra), "prueba")


async def _sin_cambios(db, fp, cuenta, saldo_fp, saldo_cuenta):
    await db.refresh(fp)
    await db.refresh(cuenta)
    assert fp.saldo == saldo_fp and Decimal(cuenta.saldo_contable) == saldo_cuenta
    assert await _contar(db, ERPComprobanteEgreso) == 0


# ─── 1. Esquema, consecutivo y siembra ────────────────────────────────────────

@pytest.mark.asyncio(loop_scope="session")
async def test_migracion_idempotente_deja_egresos_y_columnas(motor, migracion_en_pruebas):
    await migracion_en_pruebas(ESQUEMA)
    await migracion_en_pruebas(ESQUEMA)
    assert "egreso_id" in await _columnas(motor, ESQUEMA, "erp_pagos")
    assert "tercero_id" in await _columnas(motor, ESQUEMA, "erp_facturas_proveedor")
    for tabla in ("erp_comprobantes_egreso", "erp_egreso_lineas", "erp_egreso_retenciones",
                  "erp_egreso_comentarios"):
        assert await _columnas(motor, ESQUEMA, tabla), tabla
    async with motor.connect() as cx:
        indices = {n for (n,) in (await cx.execute(text(
            "SELECT indexname FROM pg_indexes WHERE schemaname = :e"), {"e": ESQUEMA})).all()}
    assert {"ix_epagos_egreso", "ix_efp_tercero"} <= indices


@pytest.mark.asyncio(loop_scope="session")
async def test_consecutivo_de_egresos_sin_repetir_y_aparte_de_comprobantes(motor, db, empresa_sembrada):
    await db.commit()
    fabrica = async_sessionmaker(motor, class_=AsyncSession, expire_on_commit=False)

    async def tomar():
        async with fabrica() as s:
            n = await erp_egresos.numero_egreso(s, empresa_sembrada.id, 2026)
            await s.commit()
            return n

    numeros = await asyncio.gather(*(tomar() for _ in range(5)))
    assert sorted(numeros) == [f"CEG-2026-{i:06d}" for i in range(1, 6)]
    assert (await erp_motor.siguiente_numero(db, empresa_sembrada.id, TipoComprobante.EGRESO, 2026)
            ).startswith("CE-2026-")


@pytest.mark.asyncio(loop_scope="session")
async def test_siembra_de_egresos_idempotente_y_respeta_lo_editado(db, empresa_sembrada):
    regla = (await db.execute(select(ERPReglaContable).where(
        ERPReglaContable.empresa_id == empresa_sembrada.id,
        ERPReglaContable.evento == "ANTICIPO_PROVEEDOR",
        ERPReglaContable.papel == "anticipo"))).scalar_one()
    assert regla.cuenta_id == (await _cuenta(db, empresa_sembrada.id, "133005")).id
    otra = await _cuenta(db, empresa_sembrada.id, "539995")
    regla.cuenta_id = otra.id
    await db.flush()
    await erp_semilla.sembrar_empresa(db, empresa_sembrada.id)
    await db.flush()
    reglas = (await db.execute(select(ERPReglaContable).where(
        ERPReglaContable.empresa_id == empresa_sembrada.id,
        ERPReglaContable.evento.in_(("ANTICIPO_PROVEEDOR", "OTRO_EGRESO",
                                     "APLICACION_ANTICIPO_PROVEEDOR"))))).scalars().all()
    assert len(reglas) == len({(r.evento, r.papel) for r in reglas}) == 16
    await db.refresh(regla)
    assert regla.cuenta_id == otra.id


# ─── 2. Pago a facturas ───────────────────────────────────────────────────────

@pytest.mark.asyncio(loop_scope="session")
async def test_pago_total_y_abono_en_el_mismo_egreso(db, empresa_sembrada):
    fc501 = await _factura_proveedor(db, empresa_sembrada, 2380000, numero="FC-501")
    fc507 = await _factura_proveedor(db, empresa_sembrada, 3570000, numero="FC-507")
    cta = await _cuenta_con_banco(db, empresa_sembrada)
    egr = await _pago_a_facturas(db, empresa_sembrada, cta, (fc501, Decimal("2380000")),
                                 (fc507, Decimal("1000000")))
    assert egr.valor_bruto == egr.valor_neto == Decimal("3380000")
    assert egr.estado == "APLICADO" and egr.numero.startswith(f"CEG-{HOY.year}-")
    assert fc501.estado == EstadoFactura.PAGADA and fc501.saldo == 0
    assert fc507.estado == EstadoFactura.PARCIALMENTE_PAGADA and fc507.saldo == Decimal("2570000")

    comp = await db.get(ERPComprobante, egr.comprobante_id)
    assert comp.numero.startswith("CE-") and comp.evento == "PAGO_PROVEEDOR"
    assert await _lineas_por_cuenta(db, comp.id) == {
        "220505": (Decimal("3380000"), 0), "111005": (0, Decimal("3380000"))}
    terceros = {l.tercero_id for l in (await db.execute(select(ERPComprobanteLinea).where(
        ERPComprobanteLinea.comprobante_id == comp.id))).scalars()}
    assert terceros == {egr.tercero_id}

    assert Decimal(cta.saldo_contable) == Decimal("6620000")
    mov = await db.get(ERPMovimientoBancario, egr.movimiento_bancario_id)
    assert mov.tipo.value == "DEBITO" and mov.monto == Decimal("3380000") and mov.conciliado is False
    pagos = (await db.execute(select(ERPPago).where(ERPPago.egreso_id == egr.id))).scalars().all()
    assert {p.factura_proveedor_id for p in pagos} == {fc501.id, fc507.id}
    assert {(p.tipo, p.origen) for p in pagos} == {(TipoPago.PAGO, "EGRESO")}


@pytest.mark.asyncio(loop_scope="session")
async def test_sobrepago_rechazado_sin_cambios(db, empresa_sembrada):
    fp = await _factura_proveedor(db, empresa_sembrada, 3570000)
    cta = await _cuenta_con_banco(db, empresa_sembrada)
    with pytest.raises(HTTPException) as exc:
        await _pago_a_facturas(db, empresa_sembrada, cta, (fp, Decimal("4000000")))
    assert exc.value.status_code == 422 and "3570000" in exc.value.detail
    await _sin_cambios(db, fp, cta, Decimal("3570000"), Decimal("10000000"))


@pytest.mark.asyncio(loop_scope="session")
async def test_periodo_cerrado_rechaza_sin_cambios(db, empresa_sembrada):
    fp = await _factura_proveedor(db, empresa_sembrada, 1000000)
    cta = await _cuenta_con_banco(db, empresa_sembrada)
    db.add(ERPPeriodo(empresa_id=empresa_sembrada.id, anio=HOY.year, mes=HOY.month, estado="CERRADO"))
    await db.flush()
    with pytest.raises(HTTPException) as exc:
        await _pago_a_facturas(db, empresa_sembrada, cta, (fp, Decimal("1000")))
    assert exc.value.status_code == 422 and "cerrado" in str(exc.value.detail)
    await _sin_cambios(db, fp, cta, Decimal("1000000"), Decimal("10000000"))


@pytest.mark.asyncio(loop_scope="session")
async def test_tercero_y_cuenta_obligatorios(db, empresa_sembrada):
    t = await _proveedor(db, empresa_sembrada)
    cta = await _cuenta_con_banco(db, empresa_sembrada)
    with pytest.raises(HTTPException) as exc:
        await erp_egresos.crear(db, EgresoEntrada(tipo_egreso="ANTICIPO", cuenta_bancaria_id=cta.id,
                                                  valor=1000), "prueba")
    assert "tercero registrado" in exc.value.detail
    with pytest.raises(HTTPException) as exc:
        await erp_egresos.crear(db, EgresoEntrada(tipo_egreso="ANTICIPO", tercero_id=t.id,
                                                  valor=1000), "prueba")
    assert "cuenta bancaria" in exc.value.detail


@pytest.mark.asyncio(loop_scope="session")
async def test_facturas_por_pagar_incluye_las_antiguas_por_nit_y_filtra_moneda(db, empresa_sembrada):
    t = await _proveedor(db, empresa_sembrada)
    antigua = await _factura_proveedor(db, empresa_sembrada, 500000, tercero=False, nit="800.200.300")
    con_dv = await _factura_proveedor(db, empresa_sembrada, 400000, tercero=False, nit="800200300-1")
    await _factura_proveedor(db, empresa_sembrada, 100, moneda="USD")
    await _factura_proveedor(db, empresa_sembrada, 300, tercero=False, nit="999888777")
    ids = {f.id for f in await erp_egresos.facturas_por_pagar(db, empresa_sembrada.id, t, "COP")}
    assert ids == {antigua.id, con_dv.id}

    cta = await _cuenta_con_banco(db, empresa_sembrada)
    await _pago_a_facturas(db, empresa_sembrada, cta, (antigua, Decimal("500000")))
    assert antigua.tercero_id == t.id and antigua.estado == EstadoFactura.PAGADA


# ─── 3. Pago a cuentas contables y retenciones ────────────────────────────────

@pytest.mark.asyncio(loop_scope="session")
async def test_pago_a_cuentas_con_iva_descontable_y_cuenta_agrupadora(db, empresa_sembrada):
    t = await _proveedor(db, empresa_sembrada)
    cta = await _cuenta_con_banco(db, empresa_sembrada)
    arriendo = await _cuenta(db, empresa_sembrada.id, "512010")
    iva = await _iva19(db)
    egr = await erp_egresos.crear(db, EgresoEntrada(
        tipo_egreso="CUENTAS", tercero_id=t.id, cuenta_bancaria_id=cta.id, fecha=HOY,
        lineas=[LineaCuentaEntrada(cuenta_id=arriendo.id, descripcion="Arriendo bodega",
                                   valor_unitario=Decimal("2000000"), impuesto_id=iva.id)]), "prueba")
    assert egr.valor_bruto == egr.valor_neto == Decimal("2380000")
    lineas = await _lineas_por_cuenta(db, egr.comprobante_id)
    assert lineas["512010"] == (Decimal("2000000"), 0)
    assert lineas["240810"] == (Decimal("380000"), 0)
    assert lineas["111005"] == (0, Decimal("2380000"))

    agrupadora = await _cuenta(db, empresa_sembrada.id, "5120")
    with pytest.raises(HTTPException) as exc:
        await erp_egresos.crear(db, EgresoEntrada(
            tipo_egreso="CUENTAS", tercero_id=t.id, cuenta_bancaria_id=cta.id, fecha=HOY,
            lineas=[LineaCuentaEntrada(cuenta_id=agrupadora.id, valor_unitario=1000)]), "prueba")
    assert "agrupadora" in exc.value.detail and "subcuenta" in exc.value.detail


@pytest.mark.asyncio(loop_scope="session")
async def test_honorarios_con_retencion_normal(db, empresa_sembrada):
    cta = await _cuenta_con_banco(db, empresa_sembrada)
    sug = await erp_egresos.sugerir_retencion(db, empresa_sembrada.id, await _proveedor(db, empresa_sembrada),
                                              "RETEFUENTE", "Honorarios", Decimal("1000000"), HOY)
    assert sug["porcentaje"] == Decimal("11") and sug["valor"] == Decimal("110000")
    egr = await _honorarios(db, empresa_sembrada, cta)
    assert egr.valor_neto == Decimal("890000") and egr.total_retenciones == Decimal("110000")
    assert await _lineas_por_cuenta(db, egr.comprobante_id) == {
        "511095": (Decimal("1000000"), 0), "236515": (0, Decimal("110000")),
        "111005": (0, Decimal("890000"))}
    linea_ret = (await db.execute(select(ERPComprobanteLinea).where(
        ERPComprobanteLinea.comprobante_id == egr.comprobante_id,
        ERPComprobanteLinea.papel == "retefuente"))).scalar_one()
    assert linea_ret.base == Decimal("1000000") and linea_ret.retencion_id is not None


@pytest.mark.asyncio(loop_scope="session")
async def test_honorarios_con_retencion_asumida(db, empresa_sembrada):
    cta = await _cuenta_con_banco(db, empresa_sembrada)
    await _asumidas(db, False)
    with pytest.raises(HTTPException) as exc:
        await _honorarios(db, empresa_sembrada, cta, asumida=True)
    assert "asumidas" in exc.value.detail
    await _asumidas(db, True)
    try:
        egr = await _honorarios(db, empresa_sembrada, cta, asumida=True)
        assert egr.valor_neto == Decimal("1000000") and egr.total_asumidas == Decimal("110000")
        assert egr.total_retenciones == 0
        assert await _lineas_por_cuenta(db, egr.comprobante_id) == {
            "511095": (Decimal("1000000"), 0), "531520": (Decimal("110000"), 0),
            "236515": (0, Decimal("110000")), "111005": (0, Decimal("1000000"))}
    finally:
        await _asumidas(db, False)


@pytest.mark.asyncio(loop_scope="session")
async def test_autorretenedor_y_base_minima_no_sugieren_retefuente(db, empresa_sembrada):
    await _uvt(db)
    t = await _proveedor(db, empresa_sembrada)
    # Compras generales: 27 UVT × 50.000 = 1.350.000 de base mínima.
    poco = await erp_egresos.sugerir_retencion(db, empresa_sembrada.id, t, "RETEFUENTE",
                                               "Compras generales", Decimal("500000"), HOY)
    assert poco["valor"] == 0 and "mínimo" in poco["motivo"]
    t.autorretenedor = True
    await db.flush()
    auto = await erp_egresos.sugerir_retencion(db, empresa_sembrada.id, t, "RETEFUENTE",
                                               "Honorarios", Decimal("1000000"), HOY)
    assert auto["valor"] == 0 and "autorretenedor" in auto["motivo"]
    cta = await _cuenta_con_banco(db, empresa_sembrada)
    egr = await _honorarios(db, empresa_sembrada, cta)
    assert egr.total_retenciones == 0 and egr.valor_neto == Decimal("1000000")
    t.autorretenedor = False
    await db.flush()


@pytest.mark.asyncio(loop_scope="session")
async def test_neto_debe_ser_positivo_y_sobregiro_pide_confirmacion(db, empresa_sembrada):
    t = await _proveedor(db, empresa_sembrada)
    cta = await _cuenta_con_banco(db, empresa_sembrada, saldo=Decimal("2500000"))
    with pytest.raises(HTTPException) as exc:
        await erp_egresos.crear(db, EgresoEntrada(
            tipo_egreso="ANTICIPO", tercero_id=t.id, cuenta_bancaria_id=cta.id, fecha=HOY, valor=100000,
            retenciones=[RetencionEntrada(tipo="RETEFUENTE", base=100000, porcentaje=100)]), "prueba")
    assert "igualar ni superar" in exc.value.detail

    datos = dict(tipo_egreso="ANTICIPO", tercero_id=t.id, cuenta_bancaria_id=cta.id, fecha=HOY,
                 valor=3000000)
    with pytest.raises(HTTPException) as exc:
        await erp_egresos.crear(db, EgresoEntrada(**datos), "prueba")
    assert exc.value.status_code == 409 and exc.value.detail["requiere_confirmacion"]
    assert exc.value.detail["saldo_resultante"] == "-500000.00"
    egr = await erp_egresos.crear(db, EgresoEntrada(**datos, confirmar_sobregiro=True), "prueba")
    assert egr.advertencias and Decimal(cta.saldo_contable) == Decimal("-500000")


# ─── 4. Anticipos a proveedores ───────────────────────────────────────────────

@pytest.mark.asyncio(loop_scope="session")
async def test_anticipo_aplicacion_parcial_retenciones_y_desaplicacion(db, empresa_sembrada):
    await _uvt(db)
    cta = await _cuenta_con_banco(db, empresa_sembrada)
    ant = await _anticipo(db, empresa_sembrada, cta, Decimal("5000000"),
                          [RetencionEntrada(tipo="RETEFUENTE", concepto="Compras generales")])
    assert ant.estado == "POR_APLICAR" and ant.saldo_por_aplicar == Decimal("5000000")
    assert ant.valor_neto == Decimal("4875000")
    assert await _lineas_por_cuenta(db, ant.comprobante_id) == {
        "133005": (Decimal("5000000"), 0), "236540": (0, Decimal("125000")),
        "111005": (0, Decimal("4875000"))}

    fp = await _factura_proveedor(db, empresa_sembrada, 4760000)
    with pytest.raises(HTTPException) as exc:
        await erp_egresos.aplicar_anticipo(db, fp, AplicarAnticipoEntrada(
            egreso_id=ant.id, monto=Decimal("6000000"), fecha=HOY), "prueba")
    assert "hasta 4760000" in exc.value.detail

    pago = await erp_egresos.aplicar_anticipo(db, fp, AplicarAnticipoEntrada(
        egreso_id=ant.id, monto=Decimal("3000000"), fecha=HOY), "prueba")
    assert fp.saldo == Decimal("1760000") and fp.estado == EstadoFactura.PARCIALMENTE_PAGADA
    assert ant.saldo_por_aplicar == Decimal("2000000") and ant.estado == "POR_APLICAR"
    assert await _lineas_por_cuenta(db, pago.comprobante_id) == {
        "220505": (Decimal("3000000"), 0), "133005": (0, Decimal("3000000"))}
    rets = await erp_egresos.retenciones_anticipo(db, fp.id)
    assert [(r["tipo"], r["valor"]) for r in rets] == [("RETEFUENTE", Decimal("75000"))]

    with pytest.raises(HTTPException) as exc:
        await erp_egresos.anular(db, ant.id, "Error", "prueba")
    assert exc.value.status_code == 409 and "desaplíquelo" in exc.value.detail

    await erp_egresos.desaplicar_anticipo(db, fp, pago.id, "Se aplicó a la factura equivocada", "prueba")
    assert fp.saldo == Decimal("4760000") and fp.estado == EstadoFactura.EMITIDA
    assert ant.saldo_por_aplicar == Decimal("5000000") and ant.estado == "POR_APLICAR"


@pytest.mark.asyncio(loop_scope="session")
async def test_saldo_por_legalizar_y_anticipo_consumido(db, empresa_sembrada):
    cta = await _cuenta_con_banco(db, empresa_sembrada)
    await _anticipo(db, empresa_sembrada, cta, Decimal("5000000"))
    otro = await _anticipo(db, empresa_sembrada, cta, Decimal("2000000"))
    fp = await _factura_proveedor(db, empresa_sembrada, 1500000)
    await erp_egresos.aplicar_anticipo(db, fp, AplicarAnticipoEntrada(
        egreso_id=otro.id, monto=Decimal("1500000"), fecha=HOY), "prueba")
    assert await erp_egresos.saldo_por_legalizar(db, otro.tercero_id) == {"COP": Decimal("5500000")}

    fp2 = await _factura_proveedor(db, empresa_sembrada, 900000)
    await erp_egresos.aplicar_anticipo(db, fp2, AplicarAnticipoEntrada(
        egreso_id=otro.id, monto=Decimal("500000"), fecha=HOY), "prueba")
    assert otro.estado == "APLICADO" and otro.saldo_por_aplicar == 0


# ─── 5. Anulación ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio(loop_scope="session")
async def test_anular_pago_a_dos_facturas(db, empresa_sembrada):
    fc501 = await _factura_proveedor(db, empresa_sembrada, 2380000)
    fc507 = await _factura_proveedor(db, empresa_sembrada, 3570000)
    cta = await _cuenta_con_banco(db, empresa_sembrada)
    egr = await _pago_a_facturas(db, empresa_sembrada, cta, (fc501, Decimal("2380000")),
                                 (fc507, Decimal("1000000")))
    with pytest.raises(HTTPException) as exc:
        await erp_egresos.anular(db, egr.id, "  ", "prueba")
    assert "motivo" in exc.value.detail

    await erp_egresos.anular(db, egr.id, "Pago duplicado", "prueba")
    assert egr.estado == "ANULADO" and egr.anulado_motivo == "Pago duplicado"
    assert fc501.saldo == Decimal("2380000") and fc501.estado == EstadoFactura.EMITIDA
    assert fc507.saldo == Decimal("3570000") and fc507.estado == EstadoFactura.EMITIDA
    assert Decimal(cta.saldo_contable) == Decimal("10000000")
    movs = (await db.execute(select(ERPMovimientoBancario).where(
        ERPMovimientoBancario.cuenta_id == cta.id))).scalars().all()
    assert sorted(m.tipo.value for m in movs) == ["CREDITO", "DEBITO"]
    assert (await db.get(ERPComprobante, egr.comprobante_id)).estado == EstadoComprobante.ANULADO
    pagos = (await db.execute(select(ERPPago).where(ERPPago.egreso_id == egr.id))).scalars().all()
    assert {p.estado for p in pagos} == {EstadoPago.ANULADO}
    with pytest.raises(HTTPException) as exc:
        await erp_egresos.anular(db, egr.id, "Otra vez", "prueba")
    assert exc.value.status_code == 409


# ─── 6. Integración con CxP y pagos existentes ────────────────────────────────

def _pago_api(factura_id, monto, cuenta_id):
    return erp_endpoints.PagoCreate(tipo=TipoPago.PAGO, numero="X-1", fecha=HOY,
                                    factura_proveedor_id=factura_id, cuenta_bancaria_id=cuenta_id,
                                    monto=monto)


@pytest.mark.asyncio(loop_scope="session")
async def test_post_pagos_crea_egreso_y_rechaza_sobrepago(db, empresa_sembrada):
    fp = await _factura_proveedor(db, empresa_sembrada, 3000000)
    cta = await _cuenta_con_banco(db, empresa_sembrada)
    await db.commit()
    # El 422 hace rollback y expira los objetos: los ids se guardan antes.
    fp_id, cta_id = fp.id, cta.id
    with pytest.raises(HTTPException) as exc:
        await erp_endpoints.registrar_pago(_pago_api(fp_id, 5000000, cta_id), db=db, current_user=_Admin())
    assert exc.value.status_code == 422
    await db.refresh(fp)
    assert fp.saldo == Decimal("3000000") and await _contar(db, ERPComprobanteEgreso) == 0

    pago = await erp_endpoints.registrar_pago(_pago_api(fp_id, 1000000, cta_id), db=db, current_user=_Admin())
    assert pago.numero.startswith(f"CEG-{HOY.year}-") and pago.egreso_id is not None
    await db.refresh(fp)
    assert fp.saldo == Decimal("2000000")

    with pytest.raises(HTTPException) as exc:
        await erp_endpoints.registrar_pago(erp_endpoints.PagoCreate(
            tipo=TipoPago.PAGO, numero="X-2", fecha=HOY, cuenta_bancaria_id=cta_id, monto=10),
            db=db, current_user=_Admin())
    assert exc.value.status_code == 422 and "/erp/gastos/pagos" in exc.value.detail


@pytest.mark.asyncio(loop_scope="session")
async def test_factura_de_proveedor_nueva_queda_con_tercero_y_emitida(db, empresa_sembrada):
    fp = await erp_endpoints.crear_factura_proveedor(erp_endpoints.FacturaProveedorCreate(
        numero_proveedor="FP-900", proveedor_nombre="Proveedor Nuevo SAS", proveedor_nit="901555444",
        fecha=HOY, subtotal=1000000, total_impuestos=190000, total=1190000,
        empresa_id=empresa_sembrada.id), db=db, current_user=_Admin())
    assert fp.tercero_id is not None and fp.estado == EstadoFactura.EMITIDA


@pytest.mark.asyncio(loop_scope="session")
async def test_arranque_agrupa_pagos_antiguos_rellena_tercero_y_corrige_borradores(db, empresa_sembrada):
    t = await _proveedor(db, empresa_sembrada)
    fp = await _factura_proveedor(db, empresa_sembrada, 1000000, tercero=False, nit="800200300-1",
                                  estado=EstadoFactura.BORRADOR)
    # El asiento que dejaba `POST /erp/cxp/facturas`: COMPRA_FACTURA con el
    # número del proveedor como referencia.
    await erp_motor.asentar(
        db, empresa_id=empresa_sembrada.id, evento="COMPRA_FACTURA", tipo=TipoComprobante.DIARIO,
        fecha=HOY, concepto="Factura antigua", usuario="prueba", documento_tipo="factura_proveedor",
        documento_id=fp.id, documento_numero=fp.numero_proveedor,
        lineas=[erp_motor.Linea("gasto", debito=1000000, tercero_id=t.id),
                erp_motor.Linea("proveedor", credito=1000000, tercero_id=t.id)])
    db.add(ERPPago(empresa_id=empresa_sembrada.id, tipo=TipoPago.PAGO, numero="PAGO-ANT-7", fecha=HOY,
                   factura_proveedor_id=fp.id, monto=Decimal("400000"), estado=EstadoPago.PROCESADO))
    await db.flush()

    for _ in range(2):
        await erp_egresos.rellenar_terceros_facturas(db)
        await erp_egresos.corregir_estados_borrador(db)
        await erp_egresos.agrupar_historicos(db)
        await db.flush()

    await db.refresh(fp)
    assert fp.tercero_id == t.id
    assert fp.estado == EstadoFactura.PARCIALMENTE_PAGADA and fp.saldo == Decimal("600000")
    egresos = (await db.execute(select(ERPComprobanteEgreso))).scalars().all()
    assert len(egresos) == 1
    assert egresos[0].numero == "PAGO-ANT-7" and egresos[0].historico and egresos[0].tercero_id == t.id
    consecutivos = (await db.execute(text(
        "SELECT count(*) FROM erp_consecutivos WHERE prefijo = 'CEG'"))).scalar()
    assert consecutivos == 0


# ─── 7. Rutas: listado, detalle, permisos y PDF ───────────────────────────────

class _Respuesta:
    def __init__(self):
        self.headers = {}


_SIN_FILTROS = dict(identificacion=None, proveedor=None, desde=None, hasta=None, cuenta_bancaria_id=None,
                    estado=None, tipo_egreso=None, monto_min=None, monto_max=None, limite=50,
                    desplazamiento=0)


@pytest.mark.asyncio(loop_scope="session")
async def test_listado_con_filtros_combinados_y_vacio(db, empresa_sembrada):
    cta = await _cuenta_con_banco(db, empresa_sembrada)
    otra = await _cuenta_con_banco(db, empresa_sembrada)
    a = await _anticipo(db, empresa_sembrada, cta, Decimal("3000000"))
    await _anticipo(db, empresa_sembrada, otra, Decimal("3000000"))
    fp = await _factura_proveedor(db, empresa_sembrada, 900000)
    await _pago_a_facturas(db, empresa_sembrada, cta, (fp, Decimal("500000")))
    await db.commit()

    async def listar(**filtros):
        r = _Respuesta()
        filas = await egresos_endpoints.listar(r, db=db, usuario=_Admin(), **{**_SIN_FILTROS, **filtros})
        return [f.id for f in filas], r.headers.get("X-Total-Count")

    ids, total = await listar(cuenta_bancaria_id=cta.id, estado="POR_APLICAR",
                              monto_min=Decimal("1000000"), monto_max=Decimal("5000000"))
    assert ids == [a.id] and total == "1"
    ids, _ = await listar(identificacion="800.200.300", proveedor="proveedor")
    assert len(ids) == 3
    ids, total = await listar(proveedor="No existe")
    assert ids == [] and total == "0"


@pytest.mark.asyncio(loop_scope="session")
async def test_permisos_de_pagos(db):
    pagos = await _perfil(db, "PRUEBA_EGRESOS_PAGOS", {"erp": True, "fin_pagos": True})
    tesoreria = await _perfil(db, "PRUEBA_EGRESOS_TESORERIA", {"erp": True, "fin_tesoreria": True})
    nada = await _perfil(db, "PRUEBA_EGRESOS_CARTERA", {"erp": True, "fin_cartera": True})
    assert await erp_permisos.registrar_pagos(_Usuario("X", pagos.id), db) is not None
    assert await erp_permisos.ver_pagos(_Usuario("X", tesoreria.id), db) is not None
    with pytest.raises(HTTPException) as exc:
        await erp_permisos.registrar_pagos(_Usuario("X", tesoreria.id), db)
    assert exc.value.status_code == 403
    with pytest.raises(HTTPException) as exc:
        await erp_permisos.ver_pagos(_Usuario("X", nada.id), db)
    assert exc.value.status_code == 403


@pytest.mark.asyncio(loop_scope="session")
async def test_detalle_de_factura_con_pagos_y_egreso(db, empresa_sembrada):
    fp = await _factura_proveedor(db, empresa_sembrada, 2000000)
    cta = await _cuenta_con_banco(db, empresa_sembrada)
    egr = await _pago_a_facturas(db, empresa_sembrada, cta, (fp, Decimal("800000")))
    await _anticipo(db, empresa_sembrada, cta, Decimal("300000"))
    await db.commit()
    det = await egresos_endpoints.ver_factura(fp.id, db=db, usuario=_Admin())
    assert [(p.egreso_id, p.egreso_numero, p.origen, p.monto) for p in det.pagos] == [
        (egr.id, egr.numero, "EGRESO", Decimal("800000"))]
    assert det.saldo == Decimal("1200000") and det.saldo_por_legalizar == {"COP": Decimal("300000")}
    assert len(det.anticipos_por_aplicar) == 1


@pytest.mark.asyncio(loop_scope="session")
async def test_pdf_lleva_notas_y_no_comentarios(db, empresa_sembrada):
    import pdfplumber

    cta = await _cuenta_con_banco(db, empresa_sembrada)
    t = await _proveedor(db, empresa_sembrada)
    egr = await erp_egresos.crear(db, EgresoEntrada(
        tipo_egreso="ANTICIPO", tercero_id=t.id, cuenta_bancaria_id=cta.id, fecha=HOY, valor=250000,
        notas_adicionales="Transferencia ref. 4471", comentario="Pago autorizado por gerencia"),
        "prueba")
    await db.commit()
    await egresos_endpoints.comentar(egr.id, egresos_endpoints.ComentarioEntrada(texto="Otro interno"),
                                     db=db, usuario=_Admin())
    respuesta = await egresos_endpoints.descargar_pdf(egr.id, db=db, usuario=_Admin())
    with pdfplumber.open(io.BytesIO(respuesta.body)) as doc:
        contenido = "\n".join(p.extract_text() or "" for p in doc.pages)
    assert egr.numero in contenido and "ref. 4471" in contenido and "Recibido" in contenido
    assert "autorizado por gerencia" not in contenido and "Otro interno" not in contenido
    detalle = await egresos_endpoints.ver(egr.id, db=db, usuario=_Admin())
    assert [c.texto for c in detalle.comentarios] == ["Pago autorizado por gerencia", "Otro interno"]
    assert [c.usuario for c in detalle.comentarios] == ["prueba", "Prueba"]
