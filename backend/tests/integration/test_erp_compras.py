"""Pruebas de Gastos · Facturas de compra, notas de compra y documento soporte.

Corren contra un PostgreSQL de verdad, como `test_erp_egresos.py`, del que se
reutilizan el montaje y los ayudantes.

Necesitan `URL_PRUEBAS` apuntando a una base DESECHABLE.

Las subcuentas de los ejemplos (514510 mantenimiento, 523550 fletes) no están
en la semilla operativa: las pruebas las crean.
"""
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import select, text

from app.api.v1.endpoints import erp as erp_endpoints
from app.core import erp_compras, erp_egresos, erp_semilla
from app.core.erp_compras import FacturaCompraEntrada, LineaCompraEntrada, RetencionCompraEntrada
from app.infrastructure.models.erp import (
    ERPComprobante, ERPComprobanteLinea, ERPEmpresa, ERPFacturaProveedor, ERPLineaOrdenCompra,
    ERPOrdenCompra, ERPPlanCuenta, EstadoComprobante, EstadoFactura, EstadoOC, NaturalezaCuenta,
    TipoComprobante, TipoCuenta,
)
from app.infrastructure.models.erp_compras import (
    ERPLineaFacturaProveedor, ERPRetencionFacturaProveedor,
)
from app.infrastructure.models.erp_nucleo import ERPParametroFiscal, ERPReglaContable, ERPTercero

from tests.integration.test_erp_egresos import (  # noqa: F401
    _asumidas, _cuenta_con_banco, _pago_a_facturas, _proveedor, PROVEEDOR_NIT,
)
from tests.integration.test_erp_ventas import (  # noqa: F401
    HOY, _Admin, _columnas, _contar, _cuenta, _iva19, _lineas_por_cuenta, _tercero, db, empresa,
    empresa_sembrada, migracion_en_pruebas, motor,
)

ESQUEMA = "pruebas_compras"


async def _uvt(db, valor=40000):
    """UVT de pruebas: con 40.000, la base mínima de compras (27 UVT) es
    1.080.000 y la de servicios (4 UVT) 160.000."""
    fila = (await db.execute(select(ERPParametroFiscal).where(
        ERPParametroFiscal.anio == HOY.year, ERPParametroFiscal.clave == "UVT"))).scalar_one_or_none()
    if fila is None:
        db.add(ERPParametroFiscal(anio=HOY.year, clave="UVT", valor=valor, descripcion="UVT de pruebas"))
    else:
        fila.valor = valor
    await db.flush()


async def _subcuenta(db, empresa, codigo, nombre):
    c = (await db.execute(select(ERPPlanCuenta).where(
        ERPPlanCuenta.empresa_id == empresa.id, ERPPlanCuenta.codigo == codigo))).scalar_one_or_none()
    if c is None:
        c = ERPPlanCuenta(empresa_id=empresa.id, codigo=codigo, nombre=nombre, tipo=TipoCuenta.EGRESO,
                          naturaleza=NaturalezaCuenta.DEBITO, nivel=len(codigo), es_auxiliar=True,
                          acepta_movimientos=True, norma="NIIF")
        db.add(c)
        await db.flush()
    return c


_n = iter(range(1, 100_000))


def _linea(cuenta, precio, **extra):
    return LineaCompraEntrada(tipo_linea="CUENTA", cuenta_id=cuenta.id, descripcion=extra.pop("descripcion", "Compra"),
                              precio_unitario=Decimal(str(precio)), **extra)


async def _factura(db, empresa, *lineas, numero=None, tercero=None, **extra):
    tercero = tercero or await _proveedor(db, empresa)
    return await erp_compras.crear_factura(db, FacturaCompraEntrada(
        tercero_id=tercero.id, numero_proveedor=numero or f"FE-{next(_n)}", fecha=extra.pop("fecha", HOY),
        lineas=list(lineas), **extra), "prueba")


async def _mantenimiento(db, empresa, **extra):
    await _uvt(db)
    gasto = await _subcuenta(db, empresa, "514510", "Mantenimiento de construcciones")
    iva = await _iva19(db)
    return await _factura(db, empresa, _linea(gasto, 1000000, impuesto_id=iva.id,
                                              concepto_retencion="Servicios generales",
                                              descripcion="Mantenimiento"), **extra)


# ─── 1. Esquema, siembra y permisos ───────────────────────────────────────────

@pytest.mark.asyncio(loop_scope="session")
async def test_migracion_idempotente_deja_tablas_columnas_e_indices(motor, migracion_en_pruebas):
    await migracion_en_pruebas(ESQUEMA)
    await migracion_en_pruebas(ESQUEMA)
    columnas = await _columnas(motor, ESQUEMA, "erp_facturas_proveedor")
    assert {"tipo_documento", "origen", "cufe", "comprobante_id", "numero_interno", "resolucion_id",
            "estado_dian", "anulada_motivo"} <= columnas
    assert "tercero_id" in await _columnas(motor, ESQUEMA, "erp_ordenes_compra")
    assert "cantidad_facturada" in await _columnas(motor, ESQUEMA, "erp_lineas_oc")
    assert {"agente_reteiva", "agente_reteica"} <= await _columnas(motor, ESQUEMA, "erp_empresas")
    for tabla in ("erp_lineas_factura_proveedor", "erp_retenciones_factura_proveedor", "erp_notas_compra",
                  "erp_lineas_nota_compra", "erp_retenciones_nota_compra", "erp_compras_mapeo",
                  "erp_factura_proveedor_adjunto"):
        assert await _columnas(motor, ESQUEMA, tabla), tabla
    async with motor.connect() as cx:
        indices = {n for (n,) in (await cx.execute(text(
            "SELECT indexname FROM pg_indexes WHERE schemaname = :e"), {"e": ESQUEMA})).all()}
    assert {"uq_efp_proveedor_numero", "uq_efp_cufe"} <= indices


@pytest.mark.asyncio(loop_scope="session")
async def test_siembra_de_compras_idempotente(db, empresa_sembrada):
    await erp_semilla.sembrar_empresa(db, empresa_sembrada.id)
    await db.flush()
    eventos = ("COMPRA_NOTA_CREDITO", "COMPRA_NOTA_DEBITO", "COMPRA_DOCUMENTO_SOPORTE", "COMPRA_NOTA_AJUSTE_DS")
    reglas = (await db.execute(select(ERPReglaContable).where(
        ERPReglaContable.empresa_id == empresa_sembrada.id, ERPReglaContable.evento.in_(eventos)))).scalars().all()
    assert len(reglas) == len({(r.evento, r.papel) for r in reglas}) == 38
    iva_nc = next(r for r in reglas if r.evento == "COMPRA_NOTA_CREDITO" and r.papel == "iva_descontable")
    assert iva_nc.cuenta_id == (await _cuenta(db, empresa_sembrada.id, "240820")).id


@pytest.mark.asyncio(loop_scope="session")
async def test_fin_cxp_se_hereda_de_fin_pagos_una_vez(db):
    from app.infrastructure.models.rol import Rol
    from app.main import _seed_roles_and_migrate
    await db.execute(text("DELETE FROM roles WHERE nombre LIKE 'PRUEBA_CXP_%'"))
    con = Rol(nombre="PRUEBA_CXP_PAGOS", permisos={"erp": True, "fin_pagos": True})
    decidido = Rol(nombre="PRUEBA_CXP_NO", permisos={"erp": True, "fin_pagos": True, "fin_cxp": False})
    sin = Rol(nombre="PRUEBA_CXP_SIN", permisos={"erp": True})
    db.add_all([con, decidido, sin])
    await db.flush()
    await _seed_roles_and_migrate(db)
    await db.flush()
    assert con.permisos["fin_cxp"] is True
    assert decidido.permisos["fin_cxp"] is False
    assert "fin_cxp" not in sin.permisos


# ─── 2. Factura de compra ─────────────────────────────────────────────────────

@pytest.mark.asyncio(loop_scope="session")
async def test_totales_de_las_lineas(db, empresa_sembrada):
    inventario = await _cuenta(db, empresa_sembrada.id, "143505")
    servicio = await _subcuenta(db, empresa_sembrada, "514510", "Mantenimiento de construcciones")
    iva = await _iva19(db)
    fp = await _factura(db, empresa_sembrada,
                        LineaCompraEntrada(tipo_linea="INVENTARIO", cuenta_id=inventario.id, descripcion="Llantas",
                                           cantidad=10, precio_unitario=100000, descuento_pct=10, impuesto_id=iva.id),
                        _linea(servicio, 500000), retenciones=[])
    assert (fp.subtotal, fp.total_impuestos, fp.total) == (Decimal("1400000"), Decimal("171000"), Decimal("1571000"))
    assert fp.estado == EstadoFactura.EMITIDA and fp.saldo == fp.neto_pagar == Decimal("1571000")
    assert fp.numero_interno.startswith(f"FC-{HOY.year}-") and fp.comprobante_id
    assert await _contar(db, ERPLineaFacturaProveedor) == 2


@pytest.mark.asyncio(loop_scope="session")
async def test_numero_unico_por_proveedor(db, empresa_sembrada):
    gasto = await _cuenta(db, empresa_sembrada.id, "539995")
    await _factura(db, empresa_sembrada, _linea(gasto, 1000), numero="FE-1234", retenciones=[])
    with pytest.raises(HTTPException) as exc:
        await _factura(db, empresa_sembrada, _linea(gasto, 1000), numero="FE-1234", retenciones=[])
    assert exc.value.status_code == 409 and "FE-1234" in exc.value.detail
    otro = await _tercero(db, empresa_sembrada, "900555444", "Otro Proveedor SAS", es_proveedor=True)
    fp = await _factura(db, empresa_sembrada, _linea(gasto, 1000), numero="FE-1234", tercero=otro, retenciones=[])
    assert fp.id


@pytest.mark.asyncio(loop_scope="session")
async def test_vencimiento_por_dias_de_credito_y_cuenta_agrupadora(db, empresa_sembrada):
    t = await _proveedor(db, empresa_sembrada, dias_credito=30)
    gasto = await _cuenta(db, empresa_sembrada.id, "539995")
    fp = await _factura(db, empresa_sembrada, _linea(gasto, 1000), tercero=t, fecha=date(2026, 11, 1),
                        retenciones=[])
    assert fp.fecha_vencimiento == date(2026, 12, 1)
    agrupadora = await _cuenta(db, empresa_sembrada.id, "5135")
    with pytest.raises(HTTPException) as exc:
        await _factura(db, empresa_sembrada, _linea(agrupadora, 1000), retenciones=[])
    assert "agrupadora" in exc.value.detail and "subcuenta" in exc.value.detail
    with pytest.raises(HTTPException) as exc:
        await _factura(db, empresa_sembrada, retenciones=[])
    assert "al menos una línea" in exc.value.detail


@pytest.mark.asyncio(loop_scope="session")
async def test_retefuente_sobre_la_base_sumada_por_concepto(db, empresa_sembrada):
    await _uvt(db)
    inventario = await _cuenta(db, empresa_sembrada.id, "143505")
    lineas = [LineaCompraEntrada(tipo_linea="INVENTARIO", cuenta_id=inventario.id, descripcion=f"Item {i}",
                                 precio_unitario=600000, concepto_retencion="Compras generales") for i in (1, 2)]
    fp = await _factura(db, empresa_sembrada, *lineas)
    rets = (await db.execute(select(ERPRetencionFacturaProveedor).where(
        ERPRetencionFacturaProveedor.factura_id == fp.id))).scalars().all()
    assert [(r.tipo, r.base, r.valor) for r in rets] == [("RETEFUENTE", Decimal("1200000"), Decimal("30000"))]


@pytest.mark.asyncio(loop_scope="session")
async def test_reteiva_solo_si_la_empresa_es_agente(db, empresa_sembrada):
    await _uvt(db)
    servicio = await _subcuenta(db, empresa_sembrada, "514510", "Mantenimiento de construcciones")
    iva = await _iva19(db)
    totales = erp_compras.calcular_totales([erp_compras.calcular_linea(
        _linea(servicio, 1000000, impuesto_id=iva.id), iva)])
    t = await _proveedor(db, empresa_sembrada)
    assert not [s for s in await erp_compras.sugerir_retenciones(db, empresa_sembrada, t, totales, HOY)
                if s["tipo"] == "RETEIVA"]
    empresa_sembrada.agente_reteiva = True
    await db.flush()
    reteiva = [s for s in await erp_compras.sugerir_retenciones(db, empresa_sembrada, t, totales, HOY)
               if s["tipo"] == "RETEIVA"]
    assert reteiva and reteiva[0]["porcentaje"] == Decimal("15") and reteiva[0]["valor"] == Decimal("28500")
    empresa_sembrada.agente_reteiva = False
    await db.flush()


@pytest.mark.asyncio(loop_scope="session")
async def test_asiento_de_una_compra_de_servicios(db, empresa_sembrada):
    fp = await _mantenimiento(db, empresa_sembrada)
    assert fp.neto_pagar == fp.saldo == Decimal("1150000") and fp.estado == EstadoFactura.EMITIDA
    assert await _lineas_por_cuenta(db, fp.comprobante_id) == {
        "514510": (Decimal("1000000"), 0), "240810": (Decimal("190000"), 0),
        "236525": (0, Decimal("40000")), "220505": (0, Decimal("1150000"))}
    terceros = {l.tercero_id for l in (await db.execute(select(ERPComprobanteLinea).where(
        ERPComprobanteLinea.comprobante_id == fp.comprobante_id))).scalars()}
    assert terceros == {fp.tercero_id}


@pytest.mark.asyncio(loop_scope="session")
async def test_retenciones_separadas_en_sus_cuentas(db, empresa_sembrada):
    await _uvt(db)
    empresa_sembrada.agente_reteiva = empresa_sembrada.agente_reteica = True
    await db.flush()
    try:
        fp = await _mantenimiento(db, empresa_sembrada)
        lineas = await _lineas_por_cuenta(db, fp.comprobante_id)
        assert {"236525", "236701", "236801"} <= set(lineas)
        rets = (await db.execute(select(ERPRetencionFacturaProveedor.tipo).where(
            ERPRetencionFacturaProveedor.factura_id == fp.id))).scalars().all()
        assert sorted(rets) == ["RETEFUENTE", "RETEICA", "RETEIVA"]
    finally:
        empresa_sembrada.agente_reteiva = empresa_sembrada.agente_reteica = False
        await db.flush()


@pytest.mark.asyncio(loop_scope="session")
async def test_retencion_editada_y_asumida(db, empresa_sembrada):
    await _uvt(db)
    gasto = await _subcuenta(db, empresa_sembrada, "514510", "Mantenimiento de construcciones")
    await _asumidas(db, True)
    try:
        fp = await _factura(db, empresa_sembrada, _linea(gasto, 1000000, concepto_retencion="Servicios generales"),
                            retenciones=[RetencionCompraEntrada(tipo="RETEFUENTE", concepto="Servicios generales",
                                                                porcentaje=6, asumida=True)])
        r = (await db.execute(select(ERPRetencionFacturaProveedor).where(
            ERPRetencionFacturaProveedor.factura_id == fp.id))).scalar_one()
        assert r.editada and r.asumida and r.valor == Decimal("60000")
        assert fp.neto_pagar == Decimal("1000000")
        assert (await _lineas_por_cuenta(db, fp.comprobante_id))["531520"] == (Decimal("60000"), 0)
    finally:
        await _asumidas(db, False)


class _Recepciones:
    def __init__(self, valor):
        self.valor, self.vinculadas = Decimal(valor), {}

    async def valor_por_facturar(self, db, recepcion_id, factura_id=None):
        if recepcion_id in self.vinculadas and self.vinculadas[recepcion_id] != factura_id:
            raise ValueError("La recepción ya tiene su factura de proveedor.")
        return self.valor

    async def vincular(self, db, recepcion_id, factura_id):
        self.vinculadas[recepcion_id] = factura_id

    async def desvincular(self, db, recepcion_id):
        self.vinculadas.pop(recepcion_id, None)


@pytest.mark.asyncio(loop_scope="session")
async def test_recepcion_sin_y_con_modulo_de_bodega(db, empresa_sembrada):
    linea = LineaCompraEntrada(tipo_linea="RECEPCION", recepcion_ref=7, descripcion="Llantas recibidas",
                               precio_unitario=1050000)
    erp_compras.registrar_proveedor_recepciones(None)
    with pytest.raises(HTTPException) as exc:
        await _factura(db, empresa_sembrada, linea, retenciones=[])
    assert "módulo de bodega" in exc.value.detail
    proveedor = _Recepciones("1000000")
    erp_compras.registrar_proveedor_recepciones(proveedor)
    try:
        fp = await _factura(db, empresa_sembrada, linea, retenciones=[])
        assert await _lineas_por_cuenta(db, fp.comprobante_id) == {
            "220510": (Decimal("1000000"), 0), "539995": (Decimal("50000"), 0),
            "220505": (0, Decimal("1050000"))}
        assert proveedor.vinculadas == {7: fp.id}
        await erp_compras.anular_factura(db, fp.id, "Precio errado", "prueba")
        assert proveedor.vinculadas == {}
    finally:
        erp_compras.registrar_proveedor_recepciones(None)


@pytest.mark.asyncio(loop_scope="session")
async def test_factura_desde_orden_parcialmente_facturada(db, empresa_sembrada):
    t = await _proveedor(db, empresa_sembrada)
    gasto = await _cuenta(db, empresa_sembrada.id, "539995")
    oc = ERPOrdenCompra(empresa_id=empresa_sembrada.id, numero=f"OC-{next(_n)}", proveedor_nombre=t.razon_social,
                        proveedor_nit=t.numero_identificacion, tercero_id=t.id, fecha=HOY, estado=EstadoOC.APROBADA)
    db.add(oc)
    await db.flush()
    lo = ERPLineaOrdenCompra(orden_id=oc.id, descripcion="Guantes", cantidad=100, precio_unitario=5000,
                             cantidad_facturada=60, cuenta_id=gasto.id)
    db.add(lo)
    await db.flush()
    pend = await erp_compras.pendiente_de_orden(db, oc.id)
    assert [(l["descripcion"], l["cantidad"]) for l in pend["lineas"]] == [("Guantes", Decimal("40"))]
    l = pend["lineas"][0]
    await _factura(db, empresa_sembrada, LineaCompraEntrada(
        tipo_linea="CUENTA", cuenta_id=l["cuenta_id"], descripcion=l["descripcion"], cantidad=l["cantidad"],
        precio_unitario=l["precio_unitario"], orden_compra_linea_id=l["orden_compra_linea_id"]),
        orden_compra_id=oc.id, retenciones=[])
    await db.refresh(lo)
    assert lo.cantidad_facturada == Decimal("100")
    assert (await erp_compras.pendiente_de_orden(db, oc.id))["lineas"] == []


@pytest.mark.asyncio(loop_scope="session")
async def test_anulacion_limpia_rechazo_por_pago_y_numero_reutilizable(db, empresa_sembrada):
    fp = await _mantenimiento(db, empresa_sembrada, numero="FE-ANUL")
    await erp_compras.anular_factura(db, fp.id, "Registrada por error", "prueba")
    assert fp.estado == EstadoFactura.ANULADA and fp.anulada_motivo == "Registrada por error"
    assert (await db.get(ERPComprobante, fp.comprobante_id)).estado == EstadoComprobante.ANULADO
    otra = await _mantenimiento(db, empresa_sembrada, numero="FE-ANUL")
    assert otra.id != fp.id

    cta = await _cuenta_con_banco(db, empresa_sembrada)
    await _pago_a_facturas(db, empresa_sembrada, cta, (otra, Decimal("100000")))
    with pytest.raises(HTTPException) as exc:
        await erp_compras.anular_factura(db, otra.id, "Error", "prueba")
    assert exc.value.status_code == 409 and "anule primero el pago" in exc.value.detail
    with pytest.raises(HTTPException) as exc:
        await erp_compras.anular_factura(db, otra.id, "", "prueba")
    assert "motivo" in exc.value.detail


@pytest.mark.asyncio(loop_scope="session")
async def test_ruta_anterior_crea_factura_de_una_linea(db, empresa_sembrada):
    fp = await erp_endpoints.crear_factura_proveedor(erp_endpoints.FacturaProveedorCreate(
        numero_proveedor="INT-1", proveedor_nombre="Integración SAS", proveedor_nit="901222333", fecha=HOY,
        subtotal=1000000, total_impuestos=190000, retenciones=25000, total=1190000,
        empresa_id=empresa_sembrada.id), db=db, current_user=_Admin())
    assert fp.saldo == Decimal("1165000") and fp.estado == EstadoFactura.EMITIDA and fp.tercero_id
    lineas = (await db.execute(select(ERPLineaFacturaProveedor).where(
        ERPLineaFacturaProveedor.factura_id == fp.id))).scalars().all()
    assert [(l.subtotal, l.valor_impuesto) for l in lineas] == [(Decimal("1000000"), Decimal("190000"))]
    rets = (await db.execute(select(ERPRetencionFacturaProveedor).where(
        ERPRetencionFacturaProveedor.factura_id == fp.id))).scalars().all()
    assert [(r.tipo, r.valor) for r in rets] == [("RETEFUENTE", Decimal("25000"))]
    assert await _lineas_por_cuenta(db, fp.comprobante_id) == {
        "539995": (Decimal("1000000"), 0), "240810": (Decimal("190000"), 0),
        "236540": (0, Decimal("25000")), "220505": (0, Decimal("1165000"))}
    with pytest.raises(HTTPException) as exc:
        await erp_endpoints.crear_factura_proveedor(erp_endpoints.FacturaProveedorCreate(
            numero_proveedor="INT-1", proveedor_nombre="Integración SAS", proveedor_nit="901222333", fecha=HOY,
            subtotal=1000, total=1000, empresa_id=empresa_sembrada.id), db=db, current_user=_Admin())
    assert exc.value.status_code == 409


@pytest.mark.asyncio(loop_scope="session")
async def test_conversion_de_facturas_existentes_idempotente(db, empresa_sembrada):
    from app.core import erp_motor
    t = await _proveedor(db, empresa_sembrada)
    fp = ERPFacturaProveedor(empresa_id=empresa_sembrada.id, numero_proveedor="ANT-9", proveedor_nombre="Proveedor SAS",
                             proveedor_nit=PROVEEDOR_NIT, tercero_id=t.id, fecha=HOY, fecha_vencimiento=HOY,
                             subtotal=2000000, total_impuestos=0, retenciones=50000, total=2000000,
                             neto_pagar=1950000, saldo=1950000, estado=EstadoFactura.EMITIDA)
    db.add(fp)
    await db.flush()
    comp = await erp_motor.asentar(
        db, empresa_id=empresa_sembrada.id, evento="COMPRA_FACTURA", tipo=TipoComprobante.DIARIO, fecha=HOY,
        concepto="Factura antigua", usuario="prueba", documento_numero="ANT-9",
        lineas=[erp_motor.Linea("gasto", debito=2000000, tercero_id=t.id),
                erp_motor.Linea("retefuente", credito=50000, tercero_id=t.id),
                erp_motor.Linea("proveedor", credito=1950000, tercero_id=t.id)])
    for _ in range(2):
        await erp_compras.convertir_existentes(db)
        await db.flush()
    await db.refresh(fp)
    lineas = (await db.execute(select(ERPLineaFacturaProveedor).where(
        ERPLineaFacturaProveedor.factura_id == fp.id))).scalars().all()
    rets = (await db.execute(select(ERPRetencionFacturaProveedor).where(
        ERPRetencionFacturaProveedor.factura_id == fp.id))).scalars().all()
    assert [l.subtotal for l in lineas] == [Decimal("2000000")]
    assert lineas[0].cuenta_id == (await _cuenta(db, empresa_sembrada.id, "539995")).id
    assert [(r.tipo, r.valor) for r in rets] == [("RETEFUENTE", Decimal("50000"))]
    assert fp.comprobante_id == comp.id
    assert (await db.get(ERPComprobante, comp.id)).estado == EstadoComprobante.CONTABILIZADO


@pytest.mark.asyncio(loop_scope="session")
async def test_recepcion_real_del_wms_se_vincula_y_libera(db, empresa_sembrada, monkeypatch):
    """La implementación del módulo de bodega: valida la recepción, la vincula
    a la factura y la libera al anular. El valor por facturar sale de
    `wms_contable` (aquí fijo: sus movimientos se prueban en el WMS)."""
    from app.core import wms_contable, wms_recepciones_erp
    from app.infrastructure.models.wms import WMSAlmacen, WMSRecepcion

    async def valor(db, rec):
        return Decimal("800000")
    monkeypatch.setattr(wms_contable, "valor_por_facturar", valor)
    sufijo = next(_n)
    alm = WMSAlmacen(codigo=f"ALM-C{sufijo}", nombre="Bodega de pruebas")
    db.add(alm)
    await db.flush()
    rec = WMSRecepcion(numero_recepcion=f"REC-C{sufijo}", almacen_id=alm.id, fecha_recepcion=HOY, estado="BORRADOR")
    db.add(rec)
    await db.flush()
    wms_recepciones_erp.registrar()
    try:
        linea = LineaCompraEntrada(tipo_linea="RECEPCION", recepcion_ref=rec.id, descripcion="Mercancía",
                                   precio_unitario=800000)
        with pytest.raises(HTTPException) as exc:
            await _factura(db, empresa_sembrada, linea, retenciones=[])
        assert "no está completa" in exc.value.detail
        rec.estado = "COMPLETA"
        await db.flush()
        fp = await _factura(db, empresa_sembrada, linea, retenciones=[])
        await db.refresh(rec)
        assert rec.factura_proveedor_id == fp.id
        assert (await _lineas_por_cuenta(db, fp.comprobante_id))["220510"] == (Decimal("800000"), 0)
        with pytest.raises(HTTPException) as exc:
            await _factura(db, empresa_sembrada, linea, retenciones=[])
        assert "ya tiene su factura" in exc.value.detail
        await erp_compras.anular_factura(db, fp.id, "Error", "prueba")
        await db.refresh(rec)
        assert rec.factura_proveedor_id is None
    finally:
        erp_compras.registrar_proveedor_recepciones(None)


# ─── 3. Notas de compra ───────────────────────────────────────────────────────

from app.core.erp_compras import LineaNotaEntrada, NotaCompraEntrada  # noqa: E402


async def _compra_de_inventario(db, empresa):
    """10 unidades de 100.000 con IVA 19 % a la 143505 y ReteFuente de compras
    2,5 % (25.000): neto 1.165.000."""
    inventario = await _cuenta(db, empresa.id, "143505")
    iva = await _iva19(db)
    return await _factura(db, empresa, LineaCompraEntrada(
        tipo_linea="INVENTARIO", cuenta_id=inventario.id, descripcion="Llantas", cantidad=10,
        precio_unitario=100000, impuesto_id=iva.id, concepto_retencion="Compras generales"),
        retenciones=[RetencionCompraEntrada(tipo="RETEFUENTE", concepto="Compras generales", porcentaje=Decimal("2.5"))])


async def _devolucion(db, fp, cantidad=2, numero=None):
    linea = (await db.execute(select(ERPLineaFacturaProveedor).where(
        ERPLineaFacturaProveedor.factura_id == fp.id))).scalars().first()
    return await erp_compras.crear_nota(db, fp.id, NotaCompraEntrada(
        tipo="CREDITO", numero_proveedor=numero or f"NC-{next(_n)}", concepto="DEVOLUCION", fecha=HOY,
        lineas=[LineaNotaEntrada(linea_factura_id=linea.id, cantidad=cantidad)]), "prueba")


@pytest.mark.asyncio(loop_scope="session")
async def test_nota_credito_devolucion_parcial(db, empresa_sembrada):
    fp = await _compra_de_inventario(db, empresa_sembrada)
    assert fp.saldo == Decimal("1165000")
    nota = await _devolucion(db, fp)
    assert nota.valor_neto == nota.valor_aplicado == Decimal("233000")
    assert await _lineas_por_cuenta(db, nota.comprobante_id) == {
        "220505": (Decimal("233000"), 0), "236540": (Decimal("5000"), 0),
        "143505": (0, Decimal("200000")), "240820": (0, Decimal("38000"))}
    await db.refresh(fp)
    assert fp.saldo == Decimal("932000") and fp.estado == EstadoFactura.EMITIDA

    with pytest.raises(HTTPException) as exc:
        await _devolucion(db, fp, cantidad=9)
    assert "hasta 8 unidades" in exc.value.detail
    with pytest.raises(HTTPException) as exc:
        await erp_compras.anular_factura(db, fp.id, "Error", "prueba")
    assert "notas vigentes" in exc.value.detail


@pytest.mark.asyncio(loop_scope="session")
async def test_nota_credito_solo_reversa_la_retencion_del_concepto_devuelto(db, empresa_sembrada):
    """Factura con honorarios (retención 11 %) y mercancía sin concepto:
    devolver la mercancía no reversa la retención de los honorarios. Hallado en
    la revisión en el navegador: antes se prorrateaba por el subtotal total."""
    await _uvt(db)
    honorarios = await _subcuenta(db, empresa_sembrada, "511095", "Otros honorarios")
    inventario = await _cuenta(db, empresa_sembrada.id, "143505")
    iva = await _iva19(db)
    fp = await _factura(
        db, empresa_sembrada,
        _linea(honorarios, 200000, impuesto_id=iva.id, concepto_retencion="Honorarios", descripcion="Honorarios"),
        LineaCompraEntrada(tipo_linea="INVENTARIO", cuenta_id=inventario.id, descripcion="Mercancía",
                           precio_unitario=100000, impuesto_id=iva.id))
    assert fp.saldo == Decimal("335000")
    lineas = {l.descripcion: l for l in (await db.execute(select(ERPLineaFacturaProveedor).where(
        ERPLineaFacturaProveedor.factura_id == fp.id))).scalars()}
    nota = await erp_compras.crear_nota(db, fp.id, NotaCompraEntrada(
        tipo="CREDITO", numero_proveedor=f"NC-{next(_n)}", concepto="DEVOLUCION", fecha=HOY,
        lineas=[LineaNotaEntrada(linea_factura_id=lineas["Mercancía"].id, cantidad=1)]), "prueba")
    assert nota.valor_neto == Decimal("119000")
    await db.refresh(fp)
    assert fp.saldo == Decimal("216000")
    # Devolver los honorarios sí reversa su retención completa.
    nota = await erp_compras.crear_nota(db, fp.id, NotaCompraEntrada(
        tipo="CREDITO", numero_proveedor=f"NC-{next(_n)}", concepto="DEVOLUCION", fecha=HOY,
        lineas=[LineaNotaEntrada(linea_factura_id=lineas["Honorarios"].id, cantidad=1)]), "prueba")
    assert nota.valor_neto == Decimal("216000")


@pytest.mark.asyncio(loop_scope="session")
async def test_devolver_mas_de_lo_facturado(db, empresa_sembrada):
    fp = await _compra_de_inventario(db, empresa_sembrada)
    with pytest.raises(HTTPException) as exc:
        await _devolucion(db, fp, cantidad=12)
    assert "hasta 10 unidades" in exc.value.detail


@pytest.mark.asyncio(loop_scope="session")
async def test_nota_credito_sobre_factura_pagada_deja_saldo_a_favor(db, empresa_sembrada):
    fp = await _compra_de_inventario(db, empresa_sembrada)
    cta = await _cuenta_con_banco(db, empresa_sembrada)
    await _pago_a_facturas(db, empresa_sembrada, cta, (fp, Decimal("1165000")))
    assert fp.estado == EstadoFactura.PAGADA
    nota = await _devolucion(db, fp)
    await db.refresh(fp)
    assert fp.saldo == 0 and nota.valor_aplicado == 0 and nota.saldo_a_favor_egreso_id
    assert await erp_egresos.saldo_por_legalizar(db, fp.tercero_id) == {"COP": Decimal("233000")}
    lineas = await _lineas_por_cuenta(db, nota.comprobante_id)
    assert lineas["133005"] == (Decimal("233000"), 0) and "220505" not in lineas

    # El saldo a favor se aplica a otra factura con el flujo de anticipos.
    otra = await _compra_de_inventario(db, empresa_sembrada)
    await erp_egresos.aplicar_anticipo(db, otra, erp_egresos.AplicarAnticipoEntrada(
        egreso_id=nota.saldo_a_favor_egreso_id, monto=Decimal("233000"), fecha=HOY), "prueba")
    assert otra.saldo == Decimal("932000")
    with pytest.raises(HTTPException) as exc:
        await erp_compras.anular_nota(db, nota.id, "Error", "prueba")
    assert "ya se aplicó" in exc.value.detail


@pytest.mark.asyncio(loop_scope="session")
async def test_nota_debito_ajuste_de_precio_y_anulacion(db, empresa_sembrada):
    fletes = await _subcuenta(db, empresa_sembrada, "523550", "Fletes")
    iva = await _iva19(db)
    fp = await _factura(db, empresa_sembrada, _linea(fletes, 500000, impuesto_id=iva.id), retenciones=[])
    nota = await erp_compras.crear_nota(db, fp.id, NotaCompraEntrada(
        tipo="DEBITO", numero_proveedor="ND-1", concepto="AJUSTE_PRECIO", fecha=HOY,
        lineas=[LineaNotaEntrada(cuenta_id=fletes.id, descripcion="Ajuste de precio", precio_unitario=100000,
                                 impuesto_id=iva.id)]), "prueba")
    assert await _lineas_por_cuenta(db, nota.comprobante_id) == {
        "523550": (Decimal("100000"), 0), "240810": (Decimal("19000"), 0), "220505": (0, Decimal("119000"))}
    await db.refresh(fp)
    assert fp.saldo == Decimal("714000")

    # Pagada la factura con el mayor valor, la nota ya no se puede anular.
    cta = await _cuenta_con_banco(db, empresa_sembrada)
    await _pago_a_facturas(db, empresa_sembrada, cta, (fp, Decimal("714000")))
    with pytest.raises(HTTPException) as exc:
        await erp_compras.anular_nota(db, nota.id, "Error", "prueba")
    assert exc.value.status_code == 409 and "saldo negativo" in exc.value.detail


@pytest.mark.asyncio(loop_scope="session")
async def test_anular_nota_restaura_el_saldo_y_rechaza_factura_anulada(db, empresa_sembrada):
    fp = await _compra_de_inventario(db, empresa_sembrada)
    nota = await _devolucion(db, fp)
    await erp_compras.anular_nota(db, nota.id, "Nota duplicada", "prueba")
    await db.refresh(fp)
    assert nota.estado == "ANULADA" and fp.saldo == Decimal("1165000")
    assert (await db.get(ERPComprobante, nota.comprobante_id)).estado == EstadoComprobante.ANULADO
    await erp_compras.anular_factura(db, fp.id, "Sin notas vigentes", "prueba")
    with pytest.raises(HTTPException) as exc:
        await _devolucion(db, fp)
    assert "anulada" in exc.value.detail


# ─── 4. Documento soporte ─────────────────────────────────────────────────────

import asyncio  # noqa: E402

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker  # noqa: E402

from app.core.erp_compras import DocumentoSoporteEntrada  # noqa: E402
from tests.integration.test_erp_ventas import _resolucion  # noqa: E402


async def _transportador(db, empresa, **marcas):
    t = await _tercero(db, empresa, f"79{next(_n):06d}", "Transportador Persona Natural",
                       es_proveedor=True, es_persona_natural=True)
    t.regimen = marcas.pop("regimen", "NO_RESPONSABLE")
    for k, v in marcas.items():
        setattr(t, k, v)
    await db.flush()
    return t


async def _documento_soporte(db, empresa, tercero=None, **extra):
    await _uvt(db)
    if not (await db.execute(text(
            "SELECT 1 FROM erp_resolucion_facturacion WHERE tipo_documento = 'DOCUMENTO_SOPORTE'"))).first():
        await _resolucion(db, empresa, tipo="DOCUMENTO_SOPORTE", prefijo="DS")
    fletes = await _subcuenta(db, empresa, "523550", "Fletes")
    tercero = tercero or await _transportador(db, empresa)
    return await erp_compras.emitir_documento_soporte(db, DocumentoSoporteEntrada(
        tercero_id=tercero.id, fecha=HOY, forma_pago=None,
        lineas=[_linea(fletes, 800000, descripcion="Transporte Bogotá–Medellín",
                       concepto_retencion="Transporte de carga")], **extra), "prueba")


@pytest.mark.asyncio(loop_scope="session")
async def test_documento_soporte_a_persona_natural(db, empresa_sembrada):
    ds = await _documento_soporte(db, empresa_sembrada)
    assert ds.tipo_documento == "DOCUMENTO_SOPORTE" and ds.estado_dian == "POR_TRANSMITIR"
    assert ds.numero_proveedor.startswith("DS") and len(ds.cufe) == 96 and ds.resolucion_id
    assert await _lineas_por_cuenta(db, ds.comprobante_id) == {
        "523550": (Decimal("800000"), 0), "236525": (0, Decimal("8000")), "220505": (0, Decimal("792000"))}
    comp = await db.get(ERPComprobante, ds.comprobante_id)
    assert comp.evento == "COMPRA_DOCUMENTO_SOPORTE"
    # Se paga como una factura de compra: aparece entre las facturas por pagar.
    t = await db.get(ERPTercero, ds.tercero_id)
    assert ds.id in {f.id for f in await erp_egresos.facturas_por_pagar(db, empresa_sembrada.id, t, "COP")}


@pytest.mark.asyncio(loop_scope="session")
async def test_documento_soporte_rechaza_responsable_de_iva_y_pide_confirmacion(db, empresa_sembrada):
    responsable = await _transportador(db, empresa_sembrada, regimen="RESPONSABLE_IVA")
    with pytest.raises(HTTPException) as exc:
        await _documento_soporte(db, empresa_sembrada, tercero=responsable)
    assert "responsable de IVA" in exc.value.detail and "factura de compra" in exc.value.detail
    sin_marca = await _transportador(db, empresa_sembrada, regimen=None)
    with pytest.raises(HTTPException) as exc:
        await _documento_soporte(db, empresa_sembrada, tercero=sin_marca)
    assert exc.value.status_code == 409 and exc.value.detail["requiere_confirmacion"]
    ds = await _documento_soporte(db, empresa_sembrada, tercero=sin_marca, confirmar_no_obligado=True)
    assert ds.no_obligado_confirmado_por == "prueba"


@pytest.mark.asyncio(loop_scope="session")
async def test_resolucion_agotada_y_numeracion_concurrente(motor, db, empresa_sembrada):
    res = await _resolucion(db, empresa_sembrada, tipo="DOCUMENTO_SOPORTE", prefijo="DSC", desde=1, hasta=3)
    await db.commit()
    fabrica = async_sessionmaker(motor, class_=AsyncSession, expire_on_commit=False)

    async def tomar():
        async with fabrica() as s:
            n, _ = await erp_compras._numero_resolucion(s, empresa_sembrada.id, "DOCUMENTO_SOPORTE")
            await s.commit()
            return n

    numeros = await asyncio.gather(tomar(), tomar())
    assert sorted(numeros) == ["DSC1", "DSC2"]
    await tomar()
    with pytest.raises(HTTPException) as exc:
        await tomar()
    assert "agotó" in exc.value.detail
    assert res.id


@pytest.mark.asyncio(loop_scope="session")
async def test_nota_de_ajuste_al_documento_soporte(db, empresa_sembrada):
    ds = await _documento_soporte(db, empresa_sembrada)
    await _resolucion(db, empresa_sembrada, tipo="NOTA_AJUSTE_DS", prefijo="NA")
    linea = (await db.execute(select(ERPLineaFacturaProveedor).where(
        ERPLineaFacturaProveedor.factura_id == ds.id))).scalar_one()
    datos = NotaCompraEntrada(concepto="AJUSTE_PRECIO", fecha=HOY,
                              lineas=[LineaNotaEntrada(linea_factura_id=linea.id, precio_unitario=100000)])
    with pytest.raises(HTTPException) as exc:
        await erp_compras.emitir_nota_ajuste(db, ds.id, datos, "prueba")
    assert "motivo" in exc.value.detail
    datos.motivo = "Se cobró de más el trayecto"
    nota = await erp_compras.emitir_nota_ajuste(db, ds.id, datos, "prueba")
    assert nota.tipo == "AJUSTE_DS" and nota.numero_proveedor.startswith("NA") and len(nota.cufe) == 96
    assert nota.estado_dian == "POR_TRANSMITIR"
    assert await _lineas_por_cuenta(db, nota.comprobante_id) == {
        "220505": (Decimal("99000"), 0), "236525": (Decimal("1000"), 0), "523550": (0, Decimal("100000"))}
    await db.refresh(ds)
    assert ds.saldo == Decimal("693000")
    # Una nota del proveedor no corrige un documento soporte.
    with pytest.raises(HTTPException) as exc:
        await erp_compras.crear_nota(db, ds.id, NotaCompraEntrada(
            tipo="CREDITO", numero_proveedor="X", lineas=datos.lineas), "prueba")
    assert "nota de ajuste" in exc.value.detail


# ─── 6. Rutas: listado, permisos, detalle y PDF ───────────────────────────────

import io  # noqa: E402

from app.api.v1.endpoints import erp_compras as compras_endpoints  # noqa: E402
from app.core import erp_permisos  # noqa: E402
from tests.integration.test_erp_ventas import _perfil, _Usuario  # noqa: E402


class _Respuesta:
    def __init__(self):
        self.headers = {}


_SIN_FILTROS = dict(proveedor=None, identificacion=None, numero=None, desde=None, hasta=None, estado=None,
                    vencidas=False, centro_costo_id=None, limite=50, desplazamiento=0)


@pytest.mark.asyncio(loop_scope="session")
async def test_listado_de_facturas_con_filtros_y_vacio(db, empresa_sembrada):
    gasto = await _cuenta(db, empresa_sembrada.id, "539995")
    a = await _factura(db, empresa_sembrada, _linea(gasto, 1000), numero="FE-FILTRO-1", retenciones=[])
    b = await _factura(db, empresa_sembrada, _linea(gasto, 2000), numero="FE-FILTRO-2", retenciones=[],
                       fecha=HOY - timedelta(days=60), fecha_vencimiento=HOY - timedelta(days=30))
    await _documento_soporte(db, empresa_sembrada)
    await erp_compras.anular_factura(db, a.id, "Error", "prueba")
    await db.commit()

    async def listar(**filtros):
        r = _Respuesta()
        filas = await compras_endpoints.listar(r, db=db, usuario=_Admin(), **{**_SIN_FILTROS, **filtros})
        return [f.id for f in filas], r.headers.get("X-Total-Count")

    ids, total = await listar()
    assert set(ids) == {a.id, b.id} and total == "2"           # el documento soporte va aparte
    ids, _ = await listar(vencidas=True, identificacion="800.200.300")
    assert ids == [b.id]
    ids, _ = await listar(estado="ANULADA", numero="FILTRO")
    assert ids == [a.id]
    ids, total = await listar(proveedor="No existe")
    assert ids == [] and total == "0"
    r = _Respuesta()
    ds = await compras_endpoints.listar_ds(r, db=db, usuario=_Admin(), **_SIN_FILTROS)
    assert len(ds) == 1 and ds[0].tipo_documento == "DOCUMENTO_SOPORTE"


@pytest.mark.asyncio(loop_scope="session")
async def test_permisos_de_compras(db):
    cxp = await _perfil(db, "PRUEBA_COMPRAS_CXP", {"erp": True, "fin_cxp": True})
    contable = await _perfil(db, "PRUEBA_COMPRAS_CONTABLE", {"erp": True, "fin_contabilidad": True})
    assert await erp_permisos.registrar_compras(_Usuario("X", cxp.id), db) is not None
    assert await erp_permisos.ver_compras(_Usuario("X", contable.id), db) is not None
    with pytest.raises(HTTPException) as exc:
        await erp_permisos.registrar_compras(_Usuario("X", contable.id), db)
    assert exc.value.status_code == 403


@pytest.mark.asyncio(loop_scope="session")
async def test_detalle_con_lineas_retenciones_notas_y_pagos(db, empresa_sembrada):
    fp = await _compra_de_inventario(db, empresa_sembrada)
    await _devolucion(db, fp)
    cta = await _cuenta_con_banco(db, empresa_sembrada)
    await _pago_a_facturas(db, empresa_sembrada, cta, (fp, Decimal("100000")))
    await db.commit()
    det = await compras_endpoints.ver(fp.id, db=db, usuario=_Admin())
    assert len(det.lineas) == 1 and det.lineas[0].devuelto == Decimal("2") and det.lineas[0].cuenta.startswith("143505")
    assert [(r.tipo, r.valor) for r in det.retenciones] == [("RETEFUENTE", Decimal("25000"))]
    assert [(n.tipo, n.valor_neto) for n in det.notas_compra] == [("CREDITO", Decimal("233000"))]
    assert [(p.origen, p.monto) for p in det.pagos] == [("EGRESO", Decimal("100000"))]
    assert det.saldo == Decimal("832000") and det.comprobante_numero


@pytest.mark.asyncio(loop_scope="session")
async def test_pdf_del_documento_soporte_y_de_la_factura(db, empresa_sembrada):
    import pdfplumber

    ds = await _documento_soporte(db, empresa_sembrada)
    await db.commit()
    respuesta = await compras_endpoints.pdf_ds(ds.id, nota_id=None, db=db, usuario=_Admin())
    with pdfplumber.open(io.BytesIO(respuesta.body)) as doc:
        contenido = "\n".join(p.extract_text() or "" for p in doc.pages).replace("\n", "")
    assert ds.numero_proveedor in contenido and "DOCUMENTO SOPORTE" in contenido
    assert ds.cufe in contenido and "Resolución" in contenido

    fp = await _mantenimiento(db, empresa_sembrada)
    await db.commit()
    respuesta = await compras_endpoints.descargar_pdf(fp.id, db=db, usuario=_Admin())
    with pdfplumber.open(io.BytesIO(respuesta.body)) as doc:
        contenido = "\n".join(p.extract_text() or "" for p in doc.pages)
    assert fp.numero_proveedor in contenido and "Retención en la fuente" in contenido


# ─── 5. Importación de XML ────────────────────────────────────────────────────
#
# XML sintéticos con la estructura UBL 2.1 de la DIAN. La tarea pide además
# probar con tres XML reales anonimizados de proveedores distintos: se agregan
# cuando el área contable los entregue (ver tasks.md, 5.1).

import zipfile  # noqa: E402

from app.core import erp_compras_xml  # noqa: E402
from app.infrastructure.models.erp_compras import ERPComprasMapeo, ERPFacturaProveedorAdjunto  # noqa: E402

_UBL = ('xmlns="urn:oasis:names:specification:ubl:schema:xsd:{raiz}-2" '
        'xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2" '
        'xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"')
EMPRESA_NIT = "900123456"


def _invoice(numero="FE-9001", cufe="cufe-9001", lineas=(("Servicio de energía", None, 1, 2000000, 19),),
             proveedor=("900777888", "2", "Energía del Valle SAS"), cliente=EMPRESA_NIT, total=None,
             raiz="Invoice", codigo_vendedor=False):
    filas, sub, imp = [], Decimal(0), Decimal(0)
    for n, (desc, codigo, cant, ext, pct) in enumerate(lineas, start=1):
        ext, iva = Decimal(str(ext)), r2_(Decimal(str(ext)) * pct / 100)
        sub, imp = sub + ext, imp + iva
        ident = ""
        if codigo:
            etiqueta = "SellersItemIdentification" if codigo_vendedor else "StandardItemIdentification"
            ident = f"<cac:{etiqueta}><cbc:ID>{codigo}</cbc:ID></cac:{etiqueta}>"
        filas.append(f"""<cac:InvoiceLine><cbc:ID>{n}</cbc:ID><cbc:InvoicedQuantity>{cant}</cbc:InvoicedQuantity>
<cbc:LineExtensionAmount currencyID="COP">{ext}</cbc:LineExtensionAmount>
<cac:TaxTotal><cbc:TaxAmount currencyID="COP">{iva}</cbc:TaxAmount><cac:TaxSubtotal><cbc:TaxableAmount>{ext}</cbc:TaxableAmount>
<cbc:TaxAmount>{iva}</cbc:TaxAmount><cac:TaxCategory><cbc:Percent>{pct}.00</cbc:Percent><cac:TaxScheme><cbc:ID>01</cbc:ID>
<cbc:Name>IVA</cbc:Name></cac:TaxScheme></cac:TaxCategory></cac:TaxSubtotal></cac:TaxTotal>
<cac:Item><cbc:Description>{desc}</cbc:Description>{ident}</cac:Item><cac:Price><cbc:PriceAmount>{ext / cant}</cbc:PriceAmount></cac:Price>
</cac:InvoiceLine>""")
    total = sub + imp if total is None else Decimal(str(total))
    nit, dv, nombre = proveedor
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<{raiz} {_UBL.format(raiz=raiz)}>
<cbc:ID>{numero}</cbc:ID><cbc:UUID schemeName="CUFE-SHA384">{cufe}</cbc:UUID>
<cbc:IssueDate>{HOY.isoformat()}</cbc:IssueDate><cbc:DueDate>{(HOY + timedelta(days=30)).isoformat()}</cbc:DueDate>
<cbc:DocumentCurrencyCode>COP</cbc:DocumentCurrencyCode>
<cac:AccountingSupplierParty><cac:Party><cac:PartyTaxScheme><cbc:RegistrationName>{nombre}</cbc:RegistrationName>
<cbc:CompanyID schemeID="{dv}" schemeName="31">{nit}</cbc:CompanyID></cac:PartyTaxScheme></cac:Party></cac:AccountingSupplierParty>
<cac:AccountingCustomerParty><cac:Party><cac:PartyTaxScheme><cbc:RegistrationName>Pruebas SAS</cbc:RegistrationName>
<cbc:CompanyID schemeID="7" schemeName="31">{cliente}</cbc:CompanyID></cac:PartyTaxScheme></cac:Party></cac:AccountingCustomerParty>
<cac:LegalMonetaryTotal><cbc:LineExtensionAmount>{sub}</cbc:LineExtensionAmount><cbc:TaxInclusiveAmount>{total}</cbc:TaxInclusiveAmount>
<cbc:PayableAmount>{total}</cbc:PayableAmount></cac:LegalMonetaryTotal>
{''.join(filas)}
</{raiz}>"""


def r2_(v):
    return v.quantize(Decimal("0.01"))


def _attached(invoice: str) -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<AttachedDocument {_UBL.format(raiz='AttachedDocument')}>
<cbc:ID>AD-1</cbc:ID><cac:Attachment><cac:ExternalReference><cbc:MimeCode>text/xml</cbc:MimeCode>
<cbc:Description><![CDATA[{invoice}]]></cbc:Description></cac:ExternalReference></cac:Attachment>
</AttachedDocument>"""


def _zip(xml: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("ad0900777888.xml", xml)
        z.writestr("ad0900777888.pdf", b"%PDF-1.4 falso")
    return buf.getvalue()


@pytest.mark.asyncio(loop_scope="session")
async def test_xml_tres_formas_de_proveedores_distintos():
    zip_ad = erp_compras_xml.leer_factura(erp_compras_xml.extraer_xml("f.zip", _zip(_attached(_invoice()))))
    assert (zip_ad.numero, zip_ad.cufe, zip_ad.proveedor_nit, zip_ad.proveedor_dv) == ("FE-9001", "cufe-9001", "900777888", "2")
    assert zip_ad.subtotal == Decimal("2000000") and zip_ad.impuestos == Decimal("380000") and zip_ad.total == Decimal("2380000")
    suelto = erp_compras_xml.leer_factura(_invoice(numero="SETT-77", proveedor=("800999111", "4", "Papelería Andina SAS"),
                                                   lineas=(("Resma carta", "7701234", 10, 150000, 19),)).encode())
    assert suelto.lineas[0].cantidad == Decimal("10") and suelto.lineas[0].precio_unitario == Decimal("15000")
    assert suelto.lineas[0].clave == "COD:7701234"
    vendedor = erp_compras_xml.leer_factura(_attached(_invoice(
        numero="FV-3", proveedor=("901444555", "0", "Ferretería Central SAS"), codigo_vendedor=True,
        lineas=(("Tornillo 1/4", "TOR-14", 3, 1000, 19), ("Flete", None, 1, 20000, 0)))).encode())
    assert [l.clave for l in vendedor.lineas] == ["COD:TOR-14", "DES:flete"]
    assert vendedor.lineas[0].cantidad == Decimal("1") and "3 unidades" in vendedor.lineas[0].descripcion


@pytest.mark.asyncio(loop_scope="session")
async def test_xml_con_entidad_externa_y_nota_credito_se_rechazan():
    malicioso = b"""<?xml version="1.0"?><!DOCTYPE x [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>
<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"><ID>&xxe;</ID></Invoice>"""
    with pytest.raises(HTTPException) as exc:
        erp_compras_xml.leer_factura(malicioso)
    assert "entidades" in exc.value.detail
    with pytest.raises(HTTPException) as exc:
        erp_compras_xml.leer_factura(_attached(_invoice(raiz="CreditNote")).encode())
    assert "nota crédito" in exc.value.detail


@pytest.mark.asyncio(loop_scope="session")
async def test_previsualizar_no_escribe_y_valida(db, empresa_sembrada):
    antes = (await _contar(db, ERPFacturaProveedor), await _contar(db, ERPTercero))
    p = await erp_compras_xml.previsualizar(db, empresa_sembrada.id, "f.zip", _zip(_attached(_invoice())))
    assert (await _contar(db, ERPFacturaProveedor), await _contar(db, ERPTercero)) == antes
    assert p["proveedor"]["nuevo"] and p["proveedor"]["numero_identificacion"] == "900777888"
    assert p["total"] == "2380000.00" and p["lineas"][0]["cuenta_id"] is None
    with pytest.raises(HTTPException) as exc:
        await erp_compras_xml.previsualizar(db, empresa_sembrada.id, "f.xml", _invoice(cliente="811000111").encode())
    assert "811000111" in exc.value.detail
    with pytest.raises(HTTPException) as exc:
        await erp_compras_xml.previsualizar(db, empresa_sembrada.id, "f.xml", _invoice(total=2500000).encode())
    assert "no cuadran" in exc.value.detail


async def _confirmar(db, empresa, xml: bytes, cuenta, **extra):
    p = await erp_compras_xml.previsualizar(db, empresa.id, "factura.zip", xml)
    return await erp_compras_xml.confirmar(db, erp_compras_xml.ConfirmarXMLEntrada(
        xml_base64=p["xml_base64"], nombre_archivo="ad0900777888.xml", crear_proveedor=True,
        lineas=[erp_compras_xml.LineaRevisada(indice=l["indice"], cuenta_id=cuenta.id if cuenta else l["cuenta_id"])
                for l in p["lineas"]], **extra), "prueba"), p


@pytest.mark.asyncio(loop_scope="session")
async def test_confirmar_crea_factura_adjunta_el_xml_y_recuerda_la_cuenta(db, empresa_sembrada, monkeypatch, tmp_path):
    from app.core.config import settings
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    energia = await _cuenta(db, empresa_sembrada.id, "513530")
    xml = _zip(_attached(_invoice(lineas=(("Energía activa", None, 1, 2000000, 19),))))

    with pytest.raises(HTTPException) as exc:
        await _confirmar(db, empresa_sembrada, xml, None)
    assert "Elija la cuenta de la línea 1" in exc.value.detail

    fp, _ = await _confirmar(db, empresa_sembrada, xml, energia)
    assert fp.origen == "XML" and fp.cufe == "cufe-9001" and fp.numero_proveedor == "FE-9001"
    assert fp.estado == EstadoFactura.EMITIDA and fp.saldo == Decimal("2380000")
    assert await _lineas_por_cuenta(db, fp.comprobante_id) == {
        "513530": (Decimal("2000000"), 0), "240810": (Decimal("380000"), 0), "220505": (0, Decimal("2380000"))}
    adj = (await db.execute(select(ERPFacturaProveedorAdjunto).where(
        ERPFacturaProveedorAdjunto.factura_id == fp.id))).scalar_one()
    assert adj.ruta.startswith(str(tmp_path)) and open(adj.ruta, "rb").read().startswith(b"<?xml")
    assert (await db.execute(select(ERPComprasMapeo))).scalars().first().cuenta_id == energia.id

    with pytest.raises(HTTPException) as exc:
        await erp_compras_xml.previsualizar(db, empresa_sembrada.id, "f.zip", xml)
    assert exc.value.status_code == 409 and "ya se importó" in exc.value.detail

    # La segunda factura del mismo proveedor propone la cuenta que se eligió.
    segunda = _zip(_attached(_invoice(numero="FE-9002", cufe="cufe-9002", lineas=(("Energía activa", None, 1, 1500000, 19),))))
    p = await erp_compras_xml.previsualizar(db, empresa_sembrada.id, "f.zip", segunda)
    assert not p["proveedor"]["nuevo"] and p["lineas"][0]["cuenta_id"] == energia.id


# ─── 5. XML reales (anonimizados) ─────────────────────────────────────────────
#
# tests/integration/datos/xml_compras/: AttachedDocument tal como lo envía el
# proveedor, con la firma y la respuesta de validación de la DIAN, y los datos
# del comprador reemplazados por los de la empresa de pruebas (NIT 900123456).

import os  # noqa: E402

DATOS_XML = os.path.join(os.path.dirname(__file__), "datos", "xml_compras")


def _real(nombre: str) -> bytes:
    with open(os.path.join(DATOS_XML, nombre), "rb") as f:
        return f.read()


@pytest.mark.asyncio(loop_scope="session")
async def test_xml_real_camiseria_europea_se_lee_completo():
    fx = erp_compras_xml.leer_factura(_real("camiseria_europea_vpv4847.xml"))
    assert (fx.numero, fx.proveedor_nit, fx.proveedor_dv, fx.adquiriente_nit) == ("VPV4847", "901083135", "1", "900123456")
    assert fx.cufe.startswith("5b66b689a232e55d") and fx.fecha == date(2026, 7, 31)
    assert (fx.subtotal, fx.impuestos, fx.total) == (Decimal("88067.23"), Decimal("16732.77"), Decimal("104800.00"))
    assert [(l.clave, l.subtotal, l.valor_impuesto) for l in fx.lineas] == [
        ("COD:C0001", Decimal("58739.50"), Decimal("11160.50")), ("COD:CBA", Decimal("29327.73"), Decimal("5572.27"))]


@pytest.mark.asyncio(loop_scope="session")
async def test_xml_real_confirmado_queda_ligado_al_iva_con_el_valor_del_proveedor(db, empresa_sembrada,
                                                                                   monkeypatch, tmp_path):
    """El proveedor redondea el IVA de la línea distinto (58.739,50 × 19 % =
    11.160,505 → 11.160,50): la línea queda con el IVA 19 % del catálogo y con
    el valor exacto de su factura."""
    from app.core.config import settings
    from app.infrastructure.models.erp import ERPTipoImpuesto
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    ropa = await _cuenta(db, empresa_sembrada.id, "539995")
    fp, _ = await _confirmar(db, empresa_sembrada, _real("camiseria_europea_vpv4847.xml"), ropa)
    assert fp.saldo == Decimal("104800.00") and fp.total_impuestos == Decimal("16732.77")
    assert await _lineas_por_cuenta(db, fp.comprobante_id) == {
        "539995": (Decimal("88067.23"), 0), "240810": (Decimal("16732.77"), 0), "220505": (0, Decimal("104800.00"))}
    lineas = (await db.execute(select(ERPLineaFacturaProveedor).where(
        ERPLineaFacturaProveedor.factura_id == fp.id).order_by(ERPLineaFacturaProveedor.id))).scalars().all()
    iva = await db.get(ERPTipoImpuesto, lineas[0].impuesto_id)
    assert iva is not None and Decimal(str(iva.porcentaje)) == 19 and lineas[0].valor_impuesto == Decimal("11160.50")
    # Ligada al IVA, una devolución reversa también el impuesto.
    nota = await erp_compras.crear_nota(db, fp.id, NotaCompraEntrada(
        tipo="CREDITO", numero_proveedor="NC-VPV4847", concepto="DEVOLUCION", fecha=HOY,
        lineas=[LineaNotaEntrada(linea_factura_id=lineas[1].id, cantidad=1)]), "prueba")
    assert nota.total_impuestos > 0


@pytest.mark.asyncio(loop_scope="session")
async def test_xml_real_novaventa_iva_19_y_5_y_cantidades():
    """Carvajal: siete líneas, IVA 19 % y 5 %, cantidades de 2, y el cargo por
    manejo con código «0» (de relleno: se reconoce por la descripción)."""
    fx = erp_compras_xml.leer_factura(_real("novaventa_84352414.xml"))
    assert (fx.numero, fx.proveedor_nit, fx.proveedor_dv, fx.adquiriente_nit) == ("84352414", "811025289", "1", "900123456")
    assert (fx.subtotal, fx.impuestos, fx.total) == (Decimal("168968.91"), Decimal("29416.09"), Decimal("198385.00"))
    assert fx.vencimiento == date(2026, 12, 3) and len(fx.lineas) == 7
    assert (fx.lineas[0].cantidad, fx.lineas[0].precio_unitario) == (Decimal("2"), Decimal("10646.22"))
    assert fx.lineas[3].impuestos[0]["tarifa"] == Decimal("5.00")
    assert fx.lineas[6].clave == "DES:cargo por manejo"


@pytest.mark.asyncio(loop_scope="session")
async def test_xml_real_credifactory_sin_impuestos():
    """Siigo: una línea de intereses sin TaxTotal (no gravada)."""
    fx = erp_compras_xml.leer_factura(_real("credifactory_cf4197204.xml"))
    assert (fx.numero, fx.proveedor_nit, fx.proveedor_dv) == ("CF4197204", "901578959", "7")
    assert (fx.subtotal, fx.impuestos, fx.total) == (Decimal("1075.98"), Decimal("0"), Decimal("1075.98"))
    assert fx.lineas[0].impuestos == [] and fx.lineas[0].clave == "COD:INTM01"


@pytest.mark.asyncio(loop_scope="session")
async def test_xml_reales_confirmados_cuadran_en_el_asiento(db, empresa_sembrada, monkeypatch, tmp_path):
    from app.core.config import settings
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    gasto = await _cuenta(db, empresa_sembrada.id, "539995")
    nova, _ = await _confirmar(db, empresa_sembrada, _real("novaventa_84352414.xml"), gasto)
    assert nova.saldo == Decimal("198385.00")
    assert await _lineas_por_cuenta(db, nova.comprobante_id) == {
        "539995": (Decimal("168968.91"), 0), "240810": (Decimal("29416.09"), 0), "220505": (0, Decimal("198385.00"))}
    lineas = (await db.execute(select(ERPLineaFacturaProveedor).where(
        ERPLineaFacturaProveedor.factura_id == nova.id))).scalars().all()
    assert all(l.impuesto_id for l in lineas)          # 19 % y 5 % del catálogo
    credi, _ = await _confirmar(db, empresa_sembrada, _real("credifactory_cf4197204.xml"), gasto)
    assert await _lineas_por_cuenta(db, credi.comprobante_id) == {
        "539995": (Decimal("1075.98"), 0), "220505": (0, Decimal("1075.98"))}
