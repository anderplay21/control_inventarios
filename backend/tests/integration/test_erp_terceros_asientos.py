"""Tercero en los asientos (change `erp-tercero-en-asientos`).

Cada línea contable apunta al maestro de terceros. Estas pruebas cubren lo que
no puede fallar en silencio: una línea de cartera sin tercero, un tercero de otra
empresa, la migración de las líneas viejas que guardaban el tercero como texto,
y el comprobante manual, que antes se saltaba todas las validaciones del motor.

Se corre contra PostgreSQL (`URL_PRUEBAS`), con los mismos montajes del núcleo
contable.
"""
from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select, text

from app.api.v1.endpoints import erp as erp_endpoints
from app.api.v1.endpoints import erp_contable as rep
from app.core import erp_motor, erp_semilla, erp_terceros_lineas
from app.core.erp_motor import ErrorContable, Linea
from app.infrastructure.models.erp import (
    ERPAuditoria, ERPComprobante, ERPComprobanteLinea, ERPEmpresa, ERPPlanCuenta,
    EstadoComprobante, NaturalezaCuenta, TipoComprobante, TipoCuenta,
)
from app.infrastructure.models.erp_nucleo import ERPPeriodo, ERPTercero

# Los montajes (base barrida por prueba, empresa sembrada) son los del núcleo.
from tests.integration.test_erp_contable import (  # noqa: F401
    ANIO, FECHA, _cuenta, db, empresa, motor,
)

asyncio_session = pytest.mark.asyncio(loop_scope="session")


class _Usuario:
    nombre = "prueba"
    username = "prueba"


async def _tercero(db, empresa_id, numero, razon, **extra) -> ERPTercero:
    t = ERPTercero(empresa_id=empresa_id, tipo_identificacion="NIT",
                   numero_identificacion=numero, razon_social=razon, **extra)
    db.add(t)
    await db.flush()
    return t


async def _venta(db, empresa, tercero_id=None, permitir_generico=False, fecha=FECHA):
    return await erp_motor.asentar(
        db, empresa_id=empresa.id, evento="VENTA_FACTURA",
        tipo=TipoComprobante.DIARIO, fecha=fecha, concepto="Factura de venta",
        lineas=[Linea("cartera", debito="1190000", tercero_id=tercero_id),
                Linea("ingreso", credito="1000000", tercero_id=tercero_id),
                Linea("iva_generado", credito="190000", tercero_id=tercero_id)],
        usuario="prueba", permitir_generico=permitir_generico)


async def _contar(db, modelo) -> int:
    return (await db.execute(select(func.count()).select_from(modelo))).scalar()


# ─── Semilla ──────────────────────────────────────────────────────────────────

@asyncio_session
async def test_semilla_marca_las_cuentas_que_exigen_tercero(db, empresa):
    cartera = await _cuenta(db, empresa.id, "130505")
    proveedores = await _cuenta(db, empresa.id, "220505")
    iva = await _cuenta(db, empresa.id, "240805")
    por_facturar = await _cuenta(db, empresa.id, "220510")
    caja = await _cuenta(db, empresa.id, "110505")
    assert cartera.exige_tercero and proveedores.exige_tercero and iva.exige_tercero
    # Transitoria: la recepción sin orden de compra no conoce al proveedor.
    assert not por_facturar.exige_tercero
    assert not caja.exige_tercero


@asyncio_session
async def test_desmarcar_a_mano_no_se_pisa_al_resembrar(db, empresa):
    cartera = await _cuenta(db, empresa.id, "130505")
    cartera.exige_tercero = False
    await db.flush()
    await erp_semilla.sembrar_empresa(db, empresa.id)
    await db.refresh(cartera)
    assert cartera.exige_tercero is False
    marcas = (await db.execute(select(func.count()).select_from(ERPAuditoria).where(
        ERPAuditoria.accion == "MARCA_EXIGE_TERCERO",
        ERPAuditoria.empresa_id == empresa.id))).scalar()
    assert marcas == 1


@asyncio_session
async def test_semilla_crea_el_tercero_generico_una_vez(db, empresa):
    await erp_semilla.sembrar_empresa(db, empresa.id)
    n = (await db.execute(select(func.count()).select_from(ERPTercero).where(
        ERPTercero.empresa_id == empresa.id,
        ERPTercero.numero_identificacion == "222222222222"))).scalar()
    assert n == 1


@asyncio_session
async def test_subcuenta_hereda_exige_tercero(db, empresa):
    datos = erp_endpoints.PlanCuentaCreate(
        codigo="130510", nombre="Clientes grandes superficies",
        tipo=TipoCuenta.ACTIVO, naturaleza=NaturalezaCuenta.DEBITO,
        empresa_id=empresa.id)
    assert await erp_endpoints._exige_tercero_heredado(db, datos) is True
    gasto = erp_endpoints.PlanCuentaCreate(
        codigo="51353001", nombre="Energía sede", tipo=TipoCuenta.EGRESO,
        naturaleza=NaturalezaCuenta.DEBITO, empresa_id=empresa.id)
    assert await erp_endpoints._exige_tercero_heredado(db, gasto) is False


# ─── Motor ────────────────────────────────────────────────────────────────────

@asyncio_session
async def test_asiento_guarda_el_tercero_como_referencia(db, empresa):
    cli = await _tercero(db, empresa.id, "900123456", "Transportes Andinos S.A.S.")
    comp = await _venta(db, empresa, tercero_id=cli.id)
    lineas = (await db.execute(select(ERPComprobanteLinea).where(
        ERPComprobanteLinea.comprobante_id == comp.id))).scalars().all()
    assert {l.tercero_id for l in lineas} == {cli.id}
    # Ya no se escribe el id como texto.
    assert all(l.tercero is None for l in lineas)


@asyncio_session
async def test_cartera_sin_tercero_falla_sin_dejar_nada(db, empresa):
    antes = await _contar(db, ERPComprobante)
    with pytest.raises(ErrorContable) as exc:
        await _venta(db, empresa)
    assert "130505 exige tercero" in exc.value.mensaje
    assert await _contar(db, ERPComprobante) == antes


@asyncio_session
async def test_gasto_sin_tercero_pasa(db, empresa):
    gasto = await _cuenta(db, empresa.id, "513595")
    caja = await _cuenta(db, empresa.id, "110505")
    comp = await erp_motor.asentar(
        db, empresa_id=empresa.id, evento="MANUAL", tipo=TipoComprobante.EGRESO,
        fecha=FECHA, concepto="Otros servicios",
        lineas=[Linea("gasto", debito="50000", cuenta_id=gasto.id),
                Linea("caja", credito="50000", cuenta_id=caja.id)],
        usuario="prueba")
    assert comp.id


@asyncio_session
async def test_tercero_de_otra_empresa_se_rechaza(db, empresa):
    otra = ERPEmpresa(nit="800999111", razon_social="Otra SAS", pais="Colombia")
    db.add(otra)
    await db.flush()
    ajeno = await _tercero(db, otra.id, "900555444", "Cliente ajeno")
    with pytest.raises(ErrorContable) as exc:
        await _venta(db, empresa, tercero_id=ajeno.id)
    assert "no existe en la empresa" in exc.value.mensaje


@asyncio_session
async def test_consumidor_final_usa_el_generico(db, empresa):
    # Una empresa sembrada antes del cambio no tiene el genérico todavía.
    await db.execute(text(
        "DELETE FROM erp_terceros WHERE numero_identificacion = '222222222222'"))
    db.info.pop("erp_tercero_generico", None)
    comp = await _venta(db, empresa, permitir_generico=True)
    generico = (await db.execute(select(ERPTercero).where(
        ERPTercero.empresa_id == empresa.id,
        ERPTercero.numero_identificacion == "222222222222"))).scalar_one()
    assert generico.razon_social == "Consumidores finales"
    # Solo las líneas en cuentas que exigen tercero (cartera 130505, IVA 240805)
    # reciben el genérico; el ingreso no lo exige y queda sin tercero.
    filas = (await db.execute(
        select(ERPPlanCuenta.codigo, ERPComprobanteLinea.tercero_id)
        .join(ERPPlanCuenta, ERPPlanCuenta.id == ERPComprobanteLinea.cuenta_id)
        .where(ERPComprobanteLinea.comprobante_id == comp.id))).all()
    por_cuenta = {codigo: tid for codigo, tid in filas}
    assert por_cuenta["130505"] == generico.id and por_cuenta["240805"] == generico.id
    assert [tid for codigo, tid in filas if codigo.startswith("4")] == [None]
    # La segunda factura no crea otro.
    await _venta(db, empresa, permitir_generico=True)
    n = (await db.execute(select(func.count()).select_from(ERPTercero).where(
        ERPTercero.numero_identificacion == "222222222222"))).scalar()
    assert n == 1


@asyncio_session
async def test_reverso_conserva_el_tercero(db, empresa):
    cli = await _tercero(db, empresa.id, "900123456", "Transportes Andinos S.A.S.")
    hoy = erp_motor.hoy_colombia()
    comp = await _venta(db, empresa, tercero_id=cli.id, fecha=hoy)
    reverso = await erp_motor.reversar(db, comp.id, "prueba", "Error de digitación")
    lineas = (await db.execute(select(ERPComprobanteLinea).where(
        ERPComprobanteLinea.comprobante_id == reverso.id))).scalars().all()
    assert {l.tercero_id for l in lineas} == {cli.id}


@asyncio_session
async def test_reverso_de_linea_antigua_sin_tercero(db, empresa):
    """Una línea de antes de la exigencia se reversa tal como fue."""
    cartera = await _cuenta(db, empresa.id, "130505")
    caja = await _cuenta(db, empresa.id, "110505")
    hoy = erp_motor.hoy_colombia()
    viejo = ERPComprobante(empresa_id=empresa.id, numero="AJ-VIEJO-1",
                           tipo=TipoComprobante.DIARIO, fecha=hoy, concepto="Antiguo",
                           estado=EstadoComprobante.CONTABILIZADO,
                           total_debito=100, total_credito=100)
    db.add(viejo)
    await db.flush()
    db.add_all([
        ERPComprobanteLinea(comprobante_id=viejo.id, cuenta_id=cartera.id,
                            debito=100, credito=0, tercero="Cliente de antes"),
        ERPComprobanteLinea(comprobante_id=viejo.id, cuenta_id=caja.id,
                            debito=0, credito=100),
    ])
    await db.flush()
    reverso = await erp_motor.reversar(db, viejo.id, "prueba", "Prueba")
    lineas = (await db.execute(select(ERPComprobanteLinea).where(
        ERPComprobanteLinea.comprobante_id == reverso.id,
        ERPComprobanteLinea.cuenta_id == cartera.id))).scalars().all()
    assert lineas[0].tercero == "Cliente de antes" and lineas[0].tercero_id is None


# ─── Migración de las líneas antiguas ─────────────────────────────────────────

async def _comprobante_viejo(db, empresa, textos):
    caja = await _cuenta(db, empresa.id, "110505")
    comp = ERPComprobante(empresa_id=empresa.id, numero="VIEJO-1",
                          tipo=TipoComprobante.DIARIO, fecha=FECHA, concepto="Antiguo",
                          estado=EstadoComprobante.CONTABILIZADO,
                          total_debito=len(textos), total_credito=len(textos))
    db.add(comp)
    await db.flush()
    for t in textos:
        db.add(ERPComprobanteLinea(comprobante_id=comp.id, cuenta_id=caja.id,
                                   debito=1, credito=0, tercero=t))
    await db.flush()
    return comp


@asyncio_session
async def test_migracion_resuelve_sin_ambiguedad_y_es_idempotente(db, empresa):
    por_id = await _tercero(db, empresa.id, "800111222", "Proveedor por id")
    por_nit = await _tercero(db, empresa.id, "900123456", "Transportes Andinos S.A.S.")
    por_nombre = await _tercero(db, empresa.id, "79123456", "Juan Pérez")
    await _tercero(db, empresa.id, "811000001", "COMERCIALIZADORA ABC")
    await _tercero(db, empresa.id, "811000002", "Comercializadora ABC")
    comp = await _comprobante_viejo(db, empresa, [
        str(por_id.id), "900.123.456-7", "JUAN PEREZ", "COMERCIALIZADORA ABC",
        "Nadie conocido"])

    r = await erp_terceros_lineas.resolver_lineas(db)
    assert r == {"ID": 1, "IDENTIFICACION": 1, "RAZON_SOCIAL": 1}
    lineas = {l.tercero: l.tercero_id for l in (await db.execute(
        select(ERPComprobanteLinea).where(
            ERPComprobanteLinea.comprobante_id == comp.id))).scalars().all()}
    assert lineas[str(por_id.id)] == por_id.id
    assert lineas["900.123.456-7"] == por_nit.id
    assert lineas["JUAN PEREZ"] == por_nombre.id
    assert lineas["COMERCIALIZADORA ABC"] is None    # homónimos
    assert lineas["Nadie conocido"] is None

    assert await erp_terceros_lineas.resolver_lineas(db) == {
        "ID": 0, "IDENTIFICACION": 0, "RAZON_SOCIAL": 0}


@asyncio_session
async def test_pendientes_y_asociacion_manual(db, empresa):
    juan = await _tercero(db, empresa.id, "79123456", "Juan Carlos Pérez")
    await _comprobante_viejo(db, empresa, ["Juan Pérez"] * 3 + ["Otro"])
    await erp_terceros_lineas.resolver_lineas(db)

    pend = await rep.terceros_pendientes(empresa_id=empresa.id, db=db, usuario=None)
    assert pend[0] == {"texto": "Juan Pérez", "lineas": 3, "debito": 3.0, "credito": 0.0}

    res = await rep.resolver_tercero_pendiente(
        rep.AsociarTexto(empresa_id=empresa.id, texto="Juan Pérez", tercero_id=juan.id),
        db=db, usuario=_Usuario())
    assert res["lineas"] == 3
    pend = await rep.terceros_pendientes(empresa_id=empresa.id, db=db, usuario=None)
    assert [p["texto"] for p in pend] == ["Otro"]
    auditada = (await db.execute(select(func.count()).select_from(ERPAuditoria).where(
        ERPAuditoria.accion == "ASOCIAR_TERCERO"))).scalar()
    assert auditada == 1


# ─── Comprobante manual ───────────────────────────────────────────────────────

def _manual(empresa_id, fecha, lineas):
    return erp_endpoints.ComprobanteCreate(
        numero="AC-1", tipo=TipoComprobante.AJUSTE, fecha=fecha,
        concepto="Ajuste manual", empresa_id=empresa_id,
        lineas=[erp_endpoints.ComprobanteLineaCreate(**l) for l in lineas])


@asyncio_session
async def test_manual_sin_tercero_en_cartera(db, empresa):
    cartera = await _cuenta(db, empresa.id, "130505")
    caja = await _cuenta(db, empresa.id, "110505")
    with pytest.raises(HTTPException) as exc:
        await erp_endpoints.crear_comprobante(_manual(empresa.id, FECHA, [
            {"cuenta_id": cartera.id, "debito": 500000},
            {"cuenta_id": caja.id, "credito": 500000}]), db=db, current_user=_Usuario())
    assert "130505 exige tercero" in str(exc.value.detail)


@asyncio_session
async def test_manual_periodo_cerrado(db, empresa):
    db.add(ERPPeriodo(empresa_id=empresa.id, anio=ANIO, mes=10, estado="CERRADO"))
    await db.flush()
    caja = await _cuenta(db, empresa.id, "110505")
    banco = await _cuenta(db, empresa.id, "111005")
    with pytest.raises(HTTPException) as exc:
        await erp_endpoints.crear_comprobante(_manual(empresa.id, date(ANIO, 10, 15), [
            {"cuenta_id": caja.id, "debito": 1000},
            {"cuenta_id": banco.id, "credito": 1000}]), db=db, current_user=_Usuario())
    assert f"{ANIO}-10" in str(exc.value.detail)


@asyncio_session
async def test_manual_cuenta_agrupadora(db, empresa):
    agrupadora = await _cuenta(db, empresa.id, "1305")
    caja = await _cuenta(db, empresa.id, "110505")
    with pytest.raises(HTTPException) as exc:
        await erp_endpoints.crear_comprobante(_manual(empresa.id, FECHA, [
            {"cuenta_id": agrupadora.id, "debito": 1000},
            {"cuenta_id": caja.id, "credito": 1000}]), db=db, current_user=_Usuario())
    assert "1305 es agrupadora" in str(exc.value.detail)


@asyncio_session
async def test_manual_tercero_en_texto(db, empresa):
    cli = await _tercero(db, empresa.id, "900123456", "Transportes Andinos S.A.S.")
    cartera = await _cuenta(db, empresa.id, "130505")
    caja = await _cuenta(db, empresa.id, "110505")
    comp = await erp_endpoints.crear_comprobante(_manual(empresa.id, FECHA, [
        {"cuenta_id": cartera.id, "debito": 1000, "tercero": "900.123.456-7"},
        {"cuenta_id": caja.id, "credito": 1000}]), db=db, current_user=_Usuario())
    linea = (await db.execute(select(ERPComprobanteLinea).where(
        ERPComprobanteLinea.comprobante_id == comp.id,
        ERPComprobanteLinea.cuenta_id == cartera.id))).scalar_one()
    assert linea.tercero_id == cli.id

    with pytest.raises(HTTPException) as exc:
        await erp_endpoints.crear_comprobante(_manual(empresa.id, FECHA, [
            {"cuenta_id": caja.id, "debito": 1000},
            {"cuenta_id": cartera.id, "credito": 1000, "tercero": "Juan de los Palotes"}]),
            db=db, current_user=_Usuario())
    assert exc.value.status_code == 422
    assert exc.value.detail["linea"] == 2


# ─── Libros ───────────────────────────────────────────────────────────────────

@asyncio_session
async def test_libro_mayor_filtrado_por_tercero(db, empresa):
    a = await _tercero(db, empresa.id, "900123456", "Transportes Andinos S.A.S.")
    b = await _tercero(db, empresa.id, "900777888", "Otro cliente")
    await _venta(db, empresa, tercero_id=a.id, fecha=date(ANIO, 5, 10))   # saldo previo
    await _venta(db, empresa, tercero_id=b.id, fecha=date(ANIO, 5, 11))
    await _venta(db, empresa, tercero_id=a.id, fecha=FECHA)
    await _venta(db, empresa, tercero_id=b.id, fecha=FECHA)
    await db.commit()

    cartera = await _cuenta(db, empresa.id, "130505")
    r = await rep.libro_mayor(
        empresa_id=empresa.id, cuenta_id=cartera.id, desde=date(ANIO, 6, 1),
        hasta=date(ANIO, 6, 30), tercero_id=a.id, limite=100, desplazamiento=0,
        db=db, usuario=None)
    assert r["saldo_inicial"] == 1190000.0
    assert r["total_lineas"] == 1
    assert r["lineas"][0]["tercero_nombre"] == "Transportes Andinos S.A.S."
    assert r["lineas"][0]["tercero_identificacion"] == "900123456"
    assert r["saldo_final"] == 2380000.0

    diario = await rep.libro_diario(
        empresa_id=empresa.id, desde=FECHA, hasta=FECHA, tercero_id=b.id,
        limite=100, db=db, usuario=None)
    assert diario["total_comprobantes"] == 1
    assert diario["comprobantes"][0]["lineas"][0]["tercero"] == "Otro cliente"


# ─── Proveedor del CxP antiguo ────────────────────────────────────────────────

@asyncio_session
async def test_tercero_proveedor_busca_o_crea(db, empresa):
    tid = await erp_terceros_lineas.tercero_proveedor(
        db, empresa.id, "900.444.555-1", "Llantas del Valle")
    t = await db.get(ERPTercero, tid)
    assert t.numero_identificacion == "900444555" and t.es_proveedor
    assert await erp_terceros_lineas.tercero_proveedor(
        db, empresa.id, "900444555", "otro nombre") == tid
    with pytest.raises(ErrorContable):
        await erp_terceros_lineas.tercero_proveedor(db, empresa.id, None, "Sin NIT SAS")
