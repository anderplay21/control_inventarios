"""Impuestos y retenciones (change `erp-impuestos-y-retenciones`).

Contra PostgreSQL (`URL_PRUEBAS`), con los montajes del núcleo contable.
"""
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import select, text

from app.core import erp_impuestos_migracion, erp_semilla
from app.infrastructure.models.erp import (
    ERPConfigGeneral, ERPEmpresa, ERPFacturaCliente, ERPLineaFacturaCliente,
    ERPTipoImpuesto, EstadoFactura, TipoImpuestoEnum,
)
from app.infrastructure.models.erp_nucleo import ERPReglaImpuesto

from tests.integration.test_erp_contable import (  # noqa: F401
    ANIO, FECHA, _cuenta, db, empresa, motor,
)

asyncio_session = pytest.mark.asyncio(loop_scope="session")


async def _otra_empresa(db) -> ERPEmpresa:
    emp = ERPEmpresa(nit="900654321", razon_social="Segunda SAS", pais="Colombia")
    db.add(emp)
    await db.flush()
    await erp_semilla.sembrar_empresa(db, emp.id)
    await db.flush()
    return emp


async def _migracion_pendiente(db) -> None:
    """Las pruebas comparten `erp_config_general`: se deja la marca en falso."""
    cfg = await db.get(ERPConfigGeneral, 1)
    if cfg is None:
        db.add(ERPConfigGeneral(id=1))
    else:
        cfg.migracion_impuestos_v2 = False
    await db.execute(text("DELETE FROM erp_tipos_impuesto WHERE empresa_id IS NULL "
                          "AND id NOT IN (SELECT impuesto_id FROM erp_lineas_factura_cliente "
                          "WHERE impuesto_id IS NOT NULL)"))
    await db.flush()


async def _factura(db, empresa_id: int, numero: str, impuesto_id: int) -> ERPLineaFacturaCliente:
    fac = ERPFacturaCliente(
        empresa_id=empresa_id, numero=numero, cliente_nombre="Cliente", fecha=FECHA,
        fecha_vencimiento=FECHA + timedelta(days=30), subtotal=100, total_impuestos=16,
        total=116, saldo=116, estado=EstadoFactura.EMITIDA)
    db.add(fac)
    await db.flush()
    linea = ERPLineaFacturaCliente(
        factura_id=fac.id, descripcion="Línea", cantidad=1, precio_unitario=100,
        impuesto_id=impuesto_id, subtotal=100, total_impuesto=16, total=116)
    db.add(linea)
    await db.flush()
    return linea


# ─── 1. Migración impuestos_v2 ────────────────────────────────────────────────

@asyncio_session
async def test_migracion_copia_por_empresa_sin_cambiar_tarifas(db, empresa):
    otra = await _otra_empresa(db)
    await _migracion_pendiente(db)
    viejo = ERPTipoImpuesto(nombre="IVA 16 % (antiguo)", codigo="IVA16-MIG",
                            tipo=TipoImpuestoEnum.IVA, porcentaje=16)
    db.add(viejo)
    await db.flush()
    sufijo = viejo.id
    l1 = await _factura(db, empresa.id, f"MIG-A-{sufijo}", viejo.id)
    l2 = await _factura(db, otra.id, f"MIG-B-{sufijo}", viejo.id)

    assert await erp_impuestos_migracion.migrar(db) is True
    await db.refresh(viejo)
    await db.refresh(l1)
    await db.refresh(l2)
    assert viejo.empresa_id == empresa.id and viejo.tipo_texto == "IVA"
    assert l1.impuesto_id == viejo.id
    copia = await db.get(ERPTipoImpuesto, l2.impuesto_id)
    assert copia.id != viejo.id and copia.empresa_id == otra.id
    assert copia.codigo == "IVA16-MIG" and copia.porcentaje == Decimal("16")

    # Las cuentas salen de las reglas contables de cada empresa.
    assert viejo.cuenta_ventas_id == (await _cuenta(db, empresa.id, "240805")).id
    assert viejo.cuenta_compras_id == (await _cuenta(db, empresa.id, "240810")).id
    assert copia.cuenta_ventas_id == (await _cuenta(db, otra.id, "240805")).id

    # Cambiar la tarifa de una empresa no toca la factura de la otra.
    copia.porcentaje = 19
    await db.flush()
    await db.refresh(viejo)
    assert viejo.porcentaje == Decimal("16")

    # Idempotente: la segunda vez no corre.
    assert await erp_impuestos_migracion.migrar(db) is False


@asyncio_session
async def test_retencion_antigua_pasa_al_catalogo_de_retenciones(db, empresa):
    await _migracion_pendiente(db)
    servicios = await _cuenta(db, empresa.id, "236525")
    vieja = ERPTipoImpuesto(nombre="ReteFuente servicios 4 %", codigo="RF-SERV-MIG",
                            tipo=TipoImpuestoEnum.RETENCION_FUENTE, porcentaje=4,
                            cuenta_credito_id=servicios.id)
    db.add(vieja)
    await db.flush()

    assert await erp_impuestos_migracion.migrar(db) is True
    regla = (await db.execute(select(ERPReglaImpuesto).where(
        ERPReglaImpuesto.empresa_id == empresa.id,
        ERPReglaImpuesto.concepto == "ReteFuente servicios 4 %"))).scalar_one()
    assert regla.impuesto == "RETEFUENTE" and regla.tarifa == Decimal("4")
    assert regla.cuenta_practicada_id == servicios.id
    assert regla.cuenta_soportada_id == (await _cuenta(db, empresa.id, "135515")).id
    await db.refresh(vieja)
    assert vieja.activo is False

    # Volver a correrla (marca en falso) no duplica la regla.
    await _migracion_pendiente(db)
    await erp_impuestos_migracion.migrar(db)
    assert len((await db.execute(select(ERPReglaImpuesto.id).where(
        ERPReglaImpuesto.empresa_id == empresa.id,
        ERPReglaImpuesto.concepto == "ReteFuente servicios 4 %"))).all()) == 1


# ─── 2. Semilla ───────────────────────────────────────────────────────────────

async def _como_semilla_vieja(db, empresa_id):
    """Deja la 2365 como la sembraba la versión anterior."""
    c25, c30 = await _cuenta(db, empresa_id, "236525"), await _cuenta(db, empresa_id, "236530")
    c25.nombre, c30.nombre = "Honorarios", "Servicios"
    for concepto, cuenta in (("Honorarios", c25), ("Servicios generales", c30)):
        regla = (await db.execute(select(ERPReglaImpuesto).where(
            ERPReglaImpuesto.empresa_id == empresa_id,
            ERPReglaImpuesto.concepto == concepto))).scalar_one()
        regla.cuenta_practicada_id = regla.cuenta_id = cuenta.id
    await db.flush()
    return c25, c30


async def _practicada(db, empresa_id, concepto) -> int:
    return (await db.execute(select(ERPReglaImpuesto.cuenta_practicada_id).where(
        ERPReglaImpuesto.empresa_id == empresa_id,
        ERPReglaImpuesto.concepto == concepto))).scalar_one()


@asyncio_session
async def test_2365_sin_movimientos_se_corrige(db, empresa):
    c25, c30 = await _como_semilla_vieja(db, empresa.id)
    r = await erp_semilla.sembrar_empresa(db, empresa.id)
    assert r["revisar_2365"] == []
    assert (c25.nombre, c30.nombre) == ("Servicios", "Arrendamientos")
    assert await _practicada(db, empresa.id, "Honorarios") == (await _cuenta(db, empresa.id, "236515")).id
    assert await _practicada(db, empresa.id, "Servicios generales") == c25.id


@asyncio_session
async def test_2365_con_movimientos_se_reporta_sin_tocar(db, empresa):
    from app.core import erp_motor
    from app.infrastructure.models.erp import TipoComprobante
    from tests.integration.test_erp_contable import _tercero

    c25, c30 = await _como_semilla_vieja(db, empresa.id)
    tercero = await _tercero(db, empresa)
    gasto = await _cuenta(db, empresa.id, "539995")
    await erp_motor.asentar(
        db, empresa_id=empresa.id, evento="MANUAL", tipo=TipoComprobante.DIARIO, fecha=FECHA,
        concepto="Honorarios con retención", usuario="prueba", lineas=[
            erp_motor.Linea("gasto", debito=110, cuenta_id=gasto.id, tercero_id=tercero.id),
            erp_motor.Linea("retefuente", credito=110, cuenta_id=c25.id, tercero_id=tercero.id)])
    r = await erp_semilla.sembrar_empresa(db, empresa.id)
    assert r["revisar_2365"] == ["236525", "236530"]
    assert (c25.nombre, c30.nombre) == ("Honorarios", "Servicios")
    assert await _practicada(db, empresa.id, "Honorarios") == c25.id


@asyncio_session
async def test_siembra_tributaria_completa_e_idempotente(db, empresa):
    impuestos = {t.codigo: t for t in (await db.execute(select(ERPTipoImpuesto).where(
        ERPTipoImpuesto.empresa_id == empresa.id))).scalars()}
    assert set(impuestos) == {"IVA19", "IVA5", "IVAEXE", "IVAEXC", "INC8"}
    for t in impuestos.values():
        assert all((t.cuenta_ventas_id, t.cuenta_compras_id, t.cuenta_dev_ventas_id,
                    t.cuenta_dev_compras_id)), t.codigo
    inc = impuestos["INC8"]
    assert inc.tipo_texto == "INC" and inc.descontable is False
    assert inc.cuenta_ventas_id == (await _cuenta(db, empresa.id, "249505")).id
    assert impuestos["IVA19"].cuenta_dev_ventas_id == (await _cuenta(db, empresa.id, "240815")).id
    assert impuestos["IVA19"].cuenta_dev_compras_id == (await _cuenta(db, empresa.id, "240820")).id

    retenciones = list((await db.execute(select(ERPReglaImpuesto).where(
        ERPReglaImpuesto.empresa_id == empresa.id,
        ERPReglaImpuesto.impuesto.like("RETE%")))).scalars())
    assert len(retenciones) == 13
    asumida = (await _cuenta(db, empresa.id, "531520")).id
    for r in retenciones:
        assert r.cuenta_practicada_id and r.cuenta_soportada_id, r.concepto
        assert r.cuenta_asumida_id == asumida
        assert "Verificar base y tarifa" in r.descripcion
    ica = next(r for r in retenciones if r.impuesto == "RETEICA")
    assert ica.por_mil is True

    # Una tarifa que cambió el contador se conserva al volver a sembrar.
    compras = next(r for r in retenciones if r.concepto == "Compras generales")
    compras.tarifa = Decimal("3")
    await db.flush()
    r = await erp_semilla.sembrar_empresa(db, empresa.id)
    assert (r["impuestos"], r["catalogo_impuestos"], r["cuentas"]) == (0, 0, 0)
    await db.refresh(compras)
    assert compras.tarifa == Decimal("3")


# ─── 3. Motor: nivel tributario ───────────────────────────────────────────────

async def _impuesto(db, empresa_id, codigo) -> ERPTipoImpuesto:
    return (await db.execute(select(ERPTipoImpuesto).where(
        ERPTipoImpuesto.empresa_id == empresa_id,
        ERPTipoImpuesto.codigo == codigo))).scalar_one()


async def _retencion(db, empresa_id, concepto, impuesto="RETEFUENTE") -> ERPReglaImpuesto:
    return (await db.execute(select(ERPReglaImpuesto).where(
        ERPReglaImpuesto.empresa_id == empresa_id, ERPReglaImpuesto.impuesto == impuesto,
        ERPReglaImpuesto.concepto == concepto))).scalars().first()


async def _lineas(db, comprobante_id):
    from app.infrastructure.models.erp import ERPComprobanteLinea
    return list((await db.execute(select(ERPComprobanteLinea).where(
        ERPComprobanteLinea.comprobante_id == comprobante_id))).scalars())


@asyncio_session
async def test_nota_credito_usa_la_cuenta_de_devoluciones_del_impuesto(db, empresa):
    from app.core import erp_motor
    from app.infrastructure.models.erp import TipoComprobante
    from tests.integration.test_erp_contable import _tercero

    cliente = await _tercero(db, empresa)
    iva19 = await _impuesto(db, empresa.id, "IVA19")
    comp = await erp_motor.asentar(
        db, empresa_id=empresa.id, evento="VENTA_NOTA_CREDITO", tipo=TipoComprobante.DIARIO,
        fecha=FECHA, concepto="Devolución", usuario="prueba", lineas=[
            erp_motor.Linea("cartera", credito=238000, tercero_id=cliente.id),
            erp_motor.Linea("ingreso", debito=200000, tercero_id=cliente.id),
            erp_motor.Linea("iva_generado", debito=38000, tercero_id=cliente.id,
                            impuesto_id=iva19.id, base=200000)])
    iva = next(l for l in await _lineas(db, comp.id) if l.papel == "iva_generado")
    assert iva.cuenta_id == (await _cuenta(db, empresa.id, "240815")).id
    assert (iva.debito, iva.base, iva.impuesto_id, iva.cuenta_origen) == (
        Decimal("38000"), Decimal("200000"), iva19.id, "TRIBUTARIA")

    # El reverso conserva el impuesto y la base, con los importes al revés.
    rev = await erp_motor.reversar(db, comp.id, "prueba", "prueba de reverso")
    contra = next(l for l in await _lineas(db, rev.id) if l.impuesto_id == iva19.id)
    assert (contra.credito, contra.base) == (Decimal("38000"), Decimal("200000"))


@asyncio_session
async def test_impuesto_sin_cuenta_cae_a_la_regla_general(db, empresa):
    from app.core import erp_motor
    from app.infrastructure.models.erp import TipoComprobante
    from tests.integration.test_erp_contable import _tercero

    cliente = await _tercero(db, empresa)
    iva5 = await _impuesto(db, empresa.id, "IVA5")
    iva5.cuenta_ventas_id = None
    await db.flush()
    comp = await erp_motor.asentar(
        db, empresa_id=empresa.id, evento="VENTA_FACTURA", tipo=TipoComprobante.DIARIO,
        fecha=FECHA, concepto="Venta", usuario="prueba", lineas=[
            erp_motor.Linea("cartera", debito=105, tercero_id=cliente.id),
            erp_motor.Linea("ingreso", credito=100, tercero_id=cliente.id),
            erp_motor.Linea("iva_generado", credito=5, tercero_id=cliente.id,
                            impuesto_id=iva5.id, base=100)])
    iva = next(l for l in await _lineas(db, comp.id) if l.papel == "iva_generado")
    assert iva.cuenta_id == (await _cuenta(db, empresa.id, "240805")).id
    assert iva.cuenta_origen == "REGLA" and iva.impuesto_id == iva5.id


@asyncio_session
async def test_retencion_soportada_en_recaudo_y_practicada_en_pago(db, empresa):
    from app.core import erp_motor
    from app.infrastructure.models.erp import TipoComprobante
    from tests.integration.test_erp_contable import _tercero

    tercero = await _tercero(db, empresa)
    servicios = await _retencion(db, empresa.id, "Servicios generales")
    banco = (await _cuenta(db, empresa.id, "111005")).id
    recaudo = await erp_motor.asentar(
        db, empresa_id=empresa.id, evento="RECAUDO_CLIENTE", tipo=TipoComprobante.INGRESO,
        fecha=FECHA, concepto="Recaudo", usuario="prueba", lineas=[
            erp_motor.Linea("banco", debito=960000, cuenta_id=banco, tercero_id=tercero.id),
            erp_motor.Linea("retefuente", debito=40000, tercero_id=tercero.id,
                            retencion_id=servicios.id, base=1000000),
            erp_motor.Linea("cartera", credito=1000000, tercero_id=tercero.id)])
    pago = await erp_motor.asentar(
        db, empresa_id=empresa.id, evento="PAGO_PROVEEDOR", tipo=TipoComprobante.EGRESO,
        fecha=FECHA, concepto="Pago", usuario="prueba", lineas=[
            erp_motor.Linea("proveedor", debito=1000000, tercero_id=tercero.id),
            erp_motor.Linea("banco", credito=960000, cuenta_id=banco, tercero_id=tercero.id),
            erp_motor.Linea("retefuente", credito=40000, tercero_id=tercero.id,
                            retencion_id=servicios.id, base=1000000)])
    r1 = next(l for l in await _lineas(db, recaudo.id) if l.papel == "retefuente")
    r2 = next(l for l in await _lineas(db, pago.id) if l.papel == "retefuente")
    assert r1.cuenta_id == (await _cuenta(db, empresa.id, "135515")).id
    assert r2.cuenta_id == (await _cuenta(db, empresa.id, "236525")).id
    assert r1.retencion_id == r2.retencion_id == servicios.id
    assert r1.base == r2.base == Decimal("1000000")


# ─── 3.2 Cálculo ──────────────────────────────────────────────────────────────

async def _vigentes_en_anio(db, empresa_id):
    """Las reglas sembradas rigen desde el 1 de enero del año en curso; las
    pruebas usan un año fijo (con su UVT cargada)."""
    await db.execute(text("UPDATE erp_reglas_impuesto SET vigente_desde = :d WHERE empresa_id = :e"),
                     {"d": date(ANIO, 1, 1), "e": empresa_id})
    await db.flush()


def test_bebida_azucarada_lleva_iva_e_icui_sobre_la_misma_base():
    from app.core import erp_impuestos
    ln = erp_impuestos.calcular_linea(1, 100000, impuestos=[(1, 19), (2, 20, "ICUI")])
    assert ln.subtotal == Decimal("100000")
    assert [d.valor for d in ln.impuestos] == [Decimal("19000.00"), Decimal("20000.00")]
    assert ln.impuesto == Decimal("39000.00") and ln.total == Decimal("139000.00")
    assert [d.base for d in ln.impuestos] == [Decimal("100000")] * 2


@asyncio_session
async def test_inc_no_descontable_va_al_gasto(db, empresa):
    from app.core import erp_impuestos, erp_motor
    from app.infrastructure.models.erp import ERPPlanCuenta, NaturalezaCuenta, TipoCuenta, TipoComprobante
    from tests.integration.test_erp_contable import _tercero

    restaurante = ERPPlanCuenta(empresa_id=empresa.id, codigo="519595", nombre="Otros diversos",
                                tipo=TipoCuenta.EGRESO, naturaleza=NaturalezaCuenta.DEBITO,
                                nivel=6, acepta_movimientos=True, es_auxiliar=True)
    db.add(restaurante)
    await db.flush()
    proveedor = await _tercero(db, empresa)
    inc = await _impuesto(db, empresa.id, "INC8")
    lineas = erp_impuestos.distribuir_impuestos_compra([erp_impuestos.LineaCompra(
        "gasto", base=Decimal("100000"), cuenta_id=restaurante.id, tercero_id=proveedor.id,
        impuestos=[erp_impuestos.ImpuestoCompra(inc.id, Decimal("8000"), descontable=inc.descontable,
                                                tipo=inc.tipo_texto)])])
    comp = await erp_motor.asentar(
        db, empresa_id=empresa.id, evento="COMPRA_FACTURA", tipo=TipoComprobante.DIARIO,
        fecha=FECHA, concepto="Almuerzo", usuario="prueba",
        lineas=lineas + [erp_motor.Linea("proveedor", credito=108000, tercero_id=proveedor.id)])
    asiento = await _lineas(db, comp.id)
    gasto = next(l for l in asiento if l.cuenta_id == restaurante.id)
    assert gasto.debito == Decimal("108000")
    assert not [l for l in asiento if l.papel in ("iva_descontable", "impuesto_descontable")]


@asyncio_session
async def test_debajo_de_la_base_minima_dice_el_motivo_en_pesos(db, empresa):
    await _vigentes_en_anio(db, empresa.id)
    from app.core import erp_impuestos
    compras = await _retencion(db, empresa.id, "Compras generales")
    compras.base_minima_uvt, compras.base_minima_pesos = Decimal("10"), 0
    await db.flush()
    r = await erp_impuestos.calcular(db, empresa_id=empresa.id, impuesto="RETEFUENTE",
                                     concepto="Compras generales", base=400000, fecha=FECHA)
    assert r.valor == 0
    assert "400.000" in r.motivo and "497.990" in r.motivo


@asyncio_session
async def test_autorretenedor_no_se_le_practica(db, empresa):
    await _vigentes_en_anio(db, empresa.id)
    from app.core import erp_impuestos
    from tests.integration.test_erp_contable import _tercero
    auto = await _tercero(db, empresa, autorretenedor=True, razon_social="Autorretenedor SAS")
    r = await erp_impuestos.calcular(db, empresa_id=empresa.id, impuesto="RETEFUENTE",
                                     concepto="Compras generales", base=5000000, fecha=FECHA,
                                     tercero=auto)
    assert r.valor == 0 and "autorretenedor" in r.motivo


@asyncio_session
async def test_reteica_de_otro_municipio_no_se_sugiere(db, empresa):
    await _vigentes_en_anio(db, empresa.id)
    from app.core import erp_impuestos
    general = await _retencion(db, empresa.id, "General", "RETEICA")
    general.activa = False
    db.add(ERPReglaImpuesto(empresa_id=empresa.id, impuesto="RETEICA", concepto="General",
                            tarifa=Decimal("0.966"), por_mil=True, codigo_municipio="11001",
                            vigente_desde=date(ANIO, 1, 1), papel="reteica", activa=True))
    await db.flush()
    medellin = await erp_impuestos.calcular(
        db, empresa_id=empresa.id, impuesto="RETEICA", concepto="General", base=10000000,
        fecha=FECHA, codigo_municipio="05001")
    bogota = await erp_impuestos.calcular(
        db, empresa_id=empresa.id, impuesto="RETEICA", concepto="General", base=10000000,
        fecha=FECHA, codigo_municipio="11001")
    assert medellin.valor == 0 and "05001" in medellin.motivo
    assert bogota.valor == Decimal("96600.00")


@asyncio_session
async def test_retencion_asumida_va_al_gasto_sin_descontarla(db, empresa):
    await _vigentes_en_anio(db, empresa.id)
    from app.core import erp_impuestos, erp_motor
    from app.infrastructure.models.erp import TipoComprobante
    from tests.integration.test_erp_contable import _tercero

    proveedor = await _tercero(db, empresa)
    r = await erp_impuestos.calcular(db, empresa_id=empresa.id, impuesto="RETEFUENTE",
                                     concepto="Servicios generales", base=1000000,
                                     fecha=FECHA, tercero=proveedor, asumida=True)
    assert r.valor == Decimal("40000.00") and r.asumida
    iva19 = await _impuesto(db, empresa.id, "IVA19")
    lineas = erp_impuestos.distribuir_impuestos_compra([erp_impuestos.LineaCompra(
        "gasto", base=Decimal("1000000"), tercero_id=proveedor.id,
        impuestos=[erp_impuestos.ImpuestoCompra(iva19.id, Decimal("190000"))])])
    lineas += erp_impuestos.lineas_retencion(r, tercero_id=proveedor.id)
    # Asumida: el proveedor queda con su total, sin restarle la retención.
    lineas.append(erp_motor.Linea("proveedor", credito=1190000, tercero_id=proveedor.id))
    comp = await erp_motor.asentar(
        db, empresa_id=empresa.id, evento="COMPRA_FACTURA", tipo=TipoComprobante.DIARIO,
        fecha=FECHA, concepto="Servicio", usuario="prueba", lineas=lineas)
    asiento = {l.papel: l for l in await _lineas(db, comp.id)}
    assert asiento["retencion_asumida"].cuenta_id == (await _cuenta(db, empresa.id, "531520")).id
    assert asiento["retencion_asumida"].debito == Decimal("40000")
    assert asiento["retefuente"].cuenta_id == (await _cuenta(db, empresa.id, "236525")).id
    assert asiento["retefuente"].credito == Decimal("40000")
    assert asiento["proveedor"].credito == Decimal("1190000")
    assert asiento["iva_descontable"].base == Decimal("1000000")


# ─── 5.1 API ──────────────────────────────────────────────────────────────────

class _Admin:
    id, rol, rol_id, nombre, username = 1, "ADMINISTRADOR", None, "Prueba", "prueba"


class _Peticion:
    """Las rutas auditan la IP de quien llama; acá no hay petición HTTP."""
    client = None
    headers: dict = {}


@asyncio_session
async def test_mismo_codigo_en_dos_empresas(db, empresa):
    from app.api.v1.endpoints import erp as erp_endpoints
    otra = await _otra_empresa(db)
    for emp in (empresa, otra):
        creado = await erp_endpoints.crear_impuesto(erp_endpoints.TipoImpuestoCreate(
            empresa_id=emp.id, nombre="Impuesto propio", codigo="PROPIO", tipo_texto="IVA",
            porcentaje=19), db=db, current_user=_Admin())
        assert creado.empresa_id == emp.id
    primera = await erp_endpoints.listar_impuestos(empresa_id=empresa.id, incluir_inactivos=False,
                                                    db=db, current_user=_Admin())
    assert {t.empresa_id for t in primera} == {empresa.id}
    assert [t.codigo for t in primera].count("PROPIO") == 1
    with pytest.raises(HTTPException) as exc:
        await erp_endpoints.crear_impuesto(erp_endpoints.TipoImpuestoCreate(
            empresa_id=empresa.id, nombre="Repetido", codigo="propio", tipo_texto="IVA"),
            db=db, current_user=_Admin())
    assert exc.value.status_code == 409


@asyncio_session
async def test_retencion_como_impuesto_se_rechaza(db, empresa):
    from app.api.v1.endpoints import erp as erp_endpoints
    with pytest.raises(HTTPException) as exc:
        await erp_endpoints.crear_impuesto(erp_endpoints.TipoImpuestoCreate(
            empresa_id=empresa.id, nombre="ReteFuente 4 %", codigo="RF4",
            tipo=TipoImpuestoEnum.RETENCION_FUENTE, porcentaje=4), db=db, current_user=_Admin())
    assert exc.value.status_code == 422 and "catálogo de retenciones" in exc.value.detail


@asyncio_session
async def test_cambio_de_tarifa_cierra_la_vigencia_anterior(db, empresa):
    from app.api.v1.endpoints import erp_contable
    from app.core import erp_impuestos

    vieja = await _retencion(db, empresa.id, "Servicios generales")
    vieja.vigente_desde, vieja.base_minima_uvt = date(2026, 1, 1), 0
    await db.flush()
    r = await erp_contable.crear_regla_impuesto(erp_contable.ReglaImpuestoEntrada(
        empresa_id=empresa.id, impuesto="RETEFUENTE", concepto="Servicios generales",
        tarifa=6, vigente_desde=date(2027, 1, 1)), request=_Peticion(), db=db, usuario=_Admin())
    await db.refresh(vieja)
    assert vieja.vigente_hasta == date(2026, 12, 31) and r["cerradas"] == 1
    nueva = await db.get(ERPReglaImpuesto, r["id"])
    # Lo que la nueva no trae lo hereda: sus cuentas siguen siendo las del concepto.
    assert (nueva.cuenta_practicada_id, nueva.cuenta_soportada_id, nueva.papel) == (
        vieja.cuenta_practicada_id, vieja.cuenta_soportada_id, "retefuente")
    for fecha, tarifa in ((date(2026, 12, 15), Decimal("4")), (date(2027, 1, 10), Decimal("6"))):
        calc = await erp_impuestos.calcular(db, empresa_id=empresa.id, impuesto="RETEFUENTE",
                                            concepto="Servicios generales", base=1000000, fecha=fecha)
        assert calc.tarifa == tarifa and calc.valor == tarifa * 10000


@asyncio_session
async def test_reteica_exige_municipio_y_la_configuracion_avanzada_se_guarda(db, empresa):
    from app.api.v1.endpoints import erp as erp_endpoints, erp_contable

    with pytest.raises(HTTPException) as exc:
        await erp_contable.crear_regla_impuesto(erp_contable.ReglaImpuestoEntrada(
            empresa_id=empresa.id, impuesto="RETEICA", concepto="Bogotá", tarifa=0.966,
            por_mil=True, vigente_desde=date(2027, 1, 1)), request=_Peticion(), db=db,
            usuario=_Admin())
    assert exc.value.status_code == 422 and "municipio" in exc.value.detail

    try:
        await erp_endpoints.put_config_general(erp_endpoints.ConfigGeneralUpdate(
            tributacion_multiples_impuestos=True, tributacion_retenciones_asumidas=True),
            db=db, current_user=_Admin())
        cfg = await erp_endpoints.get_config_general(db=db, current_user=_Admin())
        assert cfg["tributacion_multiples_impuestos"] and cfg["tributacion_retenciones_asumidas"]
    finally:
        await erp_endpoints.put_config_general(erp_endpoints.ConfigGeneralUpdate(
            tributacion_multiples_impuestos=False, tributacion_retenciones_asumidas=False),
            db=db, current_user=_Admin())
