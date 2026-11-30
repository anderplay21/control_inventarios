"""Pruebas de los reportes fiscales: impuestos y retenciones, renglones
configurables y borradores de los formularios 300 y 350.

Corren contra un PostgreSQL de verdad (`URL_PRUEBAS`, base DESECHABLE), con
el montaje de `test_erp_ventas.py`. Los escenarios usan 2026, el año cuya
estructura de formularios se validó contra los formularios de la DIAN.
"""
from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select

from app.api.v1.endpoints import erp_fiscal as rutas
from app.core import erp_fiscal, erp_motor
from app.infrastructure.models.erp import ERPComprobanteLinea, ERPTipoImpuesto
from app.infrastructure.models.erp_nucleo import ERPTercero

from tests.integration.test_erp_reportes import _asegurar
from tests.integration.test_erp_ventas import (  # noqa: F401
    _Admin, _cuenta, db, empresa, empresa_sembrada, migracion_en_pruebas, motor,
)


@pytest.fixture(autouse=True)
def _sin_expirar(db):
    db.sync_session.expire_on_commit = False
    yield


async def _iva(db, eid, codigo="IVA19") -> int:
    return (await db.execute(select(ERPTipoImpuesto.id).where(
        ERPTipoImpuesto.empresa_id == eid, ERPTipoImpuesto.codigo == codigo))).scalar_one()


async def _tercero(db, eid, nit, natural=False) -> int:
    t = ERPTercero(empresa_id=eid, tipo_identificacion="CC" if natural else "NIT",
                   numero_identificacion=nit, razon_social=f"Tercero {nit}", es_persona_natural=natural)
    db.add(t)
    await db.flush()
    return t.id


async def _asiento(db, eid, fecha, evento, movimientos, tercero_id=None):
    """movimientos: (código, débito, crédito) o (código, débito, crédito, extras)."""
    lineas = []
    for m in movimientos:
        codigo, d, c = m[:3]
        extras = m[3] if len(m) > 3 else {}
        cuenta = await _asegurar(db, eid, codigo)
        lineas.append(erp_motor.Linea("manual", debito=d, credito=c, cuenta_id=cuenta.id,
                                      tercero_id=extras.pop("tercero_id", tercero_id), **extras))
    return await erp_motor.asentar(db, empresa_id=eid, evento=evento, tipo="CD", fecha=fecha,
                                   concepto=f"{evento} de prueba", lineas=lineas, usuario="prueba",
                                   exigir_tercero=False)


def _renglon(datos, n):
    return next(r for r in datos["renglones"] if r["renglon"] == n)


def _fila(lista, nombre):
    return next(x for x in lista if x["nombre"] == nombre)


# ─── 6.1 Lo tributario en la línea ────────────────────────────────────────────

@pytest.mark.asyncio(loop_scope="session")
async def test_linea_de_iva_guarda_base_e_impuesto(db, empresa_sembrada):
    eid = empresa_sembrada.id
    iva = await _iva(db, eid)
    comp = await _asiento(db, eid, date(2026, 11, 3), "VENTA_FACTURA", [
        ("130505", 1_190_000, 0), ("413595", 0, 1_000_000),
        ("240805", 0, 190_000, {"impuesto_id": iva, "base": 1_000_000})])
    linea = (await db.execute(select(ERPComprobanteLinea).where(
        ERPComprobanteLinea.comprobante_id == comp.id,
        ERPComprobanteLinea.impuesto_id.isnot(None)))).scalar_one()
    assert linea.base == Decimal("1000000") and linea.impuesto_id == iva
    assert (await _cuenta(db, eid, "240805")).id == linea.cuenta_id


# ─── 6.2 Impuestos y retenciones ──────────────────────────────────────────────

async def _ventas_noviembre(db, eid):
    iva = await _iva(db, eid)
    fac = await _asiento(db, eid, date(2026, 11, 5), "VENTA_FACTURA", [
        ("130505", 59_500_000, 0), ("413595", 0, 50_000_000),
        ("240805", 0, 9_500_000, {"impuesto_id": iva, "base": 50_000_000})])
    await _asiento(db, eid, date(2026, 11, 20), "VENTA_NOTA_CREDITO", [
        ("417505", 2_000_000, 0), ("240815", 380_000, 0, {"impuesto_id": iva, "base": 2_000_000}),
        ("130505", 0, 2_380_000)])
    return fac


@pytest.mark.asyncio(loop_scope="session")
async def test_iva_generado_con_devolucion(db, empresa_sembrada):
    eid = empresa_sembrada.id
    await _ventas_noviembre(db, eid)
    datos = await erp_fiscal.impuestos_retenciones(db, eid, date(2026, 11, 1), date(2026, 11, 30))
    fila = _fila(datos["ventas"], "IVA 19%") if any(x["nombre"] == "IVA 19%" for x in datos["ventas"]) \
        else next(x for x in datos["ventas"] if x["clase"] == "impuesto")
    assert (fila["base"], fila["impuesto"], fila["base_dev"], fila["impuesto_dev"], fila["saldo"]) == (
        Decimal("50000000"), Decimal("9500000"), Decimal("2000000"), Decimal("380000"), Decimal("9120000"))
    assert datos["compras"] == []
    assert datos["diferencia_total"] == 0


@pytest.mark.asyncio(loop_scope="session")
async def test_diferencia_contra_la_contabilidad(db, empresa_sembrada):
    eid = empresa_sembrada.id
    await _ventas_noviembre(db, eid)
    await _asiento(db, eid, date(2026, 11, 25), "MANUAL", [("530505", 100_000, 0), ("240805", 0, 100_000)])
    datos = await erp_fiscal.impuestos_retenciones(db, eid, date(2026, 11, 1), date(2026, 11, 30))
    generado = next(c for c in datos["conciliacion"] if c["codigo"] == "240805")
    assert generado["segun_impuestos"] == Decimal("9500000")
    assert generado["saldo_contable"] == Decimal("9600000")
    assert generado["diferencia"] == Decimal("100000")
    # Por la ruta, en JSON y en Excel.
    r = await rutas.impuestos_retenciones(eid, date(2026, 11, 1), date(2026, 11, 30), db=db, usuario=_Admin())
    assert r["diferencia_total"] == 100000.0 and r["tabla"]["filas"]
    x = await rutas.impuestos_retenciones(eid, date(2026, 11, 1), date(2026, 11, 30), formato="xlsx",
                                          parte="conciliacion", db=db, usuario=_Admin())
    assert x.body.startswith(b"PK")


@pytest.mark.asyncio(loop_scope="session")
async def test_anulacion_es_devolucion_y_netea(db, empresa_sembrada):
    eid = empresa_sembrada.id
    fac = await _ventas_noviembre(db, eid)
    await erp_motor.reversar(db, fac.id, "prueba", "Factura mal emitida", fecha=date(2026, 11, 28))
    datos = await erp_fiscal.impuestos_retenciones(db, eid, date(2026, 11, 1), date(2026, 11, 30))
    fila = next(x for x in datos["ventas"] if x["clase"] == "impuesto")
    assert fila["impuesto"] == Decimal("9500000")
    assert fila["impuesto_dev"] == Decimal("9880000")            # anulación + nota crédito
    assert fila["base_dev"] == Decimal("52000000")
    assert fila["saldo"] == Decimal("-380000")


@pytest.mark.asyncio(loop_scope="session")
async def test_retenciones_practicadas_en_compras(db, empresa_sembrada):
    eid = empresa_sembrada.id
    from app.infrastructure.models.erp_nucleo import ERPReglaImpuesto
    regla = (await db.execute(select(ERPReglaImpuesto).where(
        ERPReglaImpuesto.empresa_id == eid, ERPReglaImpuesto.concepto == "Honorarios"))).scalars().first()
    t = await _tercero(db, eid, "800100200")
    await _asiento(db, eid, date(2026, 10, 10), "COMPRA_FACTURA", [
        ("511025", 10_000_000, 0), ("236515", 0, 1_100_000, {"retencion_id": regla.id, "base": 10_000_000}),
        ("220505", 0, 8_900_000)], tercero_id=t)
    datos = await erp_fiscal.impuestos_retenciones(db, eid, date(2026, 10, 1), date(2026, 10, 31))
    fila = next(x for x in datos["compras"] if x["clase"] == "retencion")
    assert (fila["nombre"], fila["tipo"], fila["base"], fila["impuesto"]) == (
        "Honorarios", "RETEFUENTE", Decimal("10000000"), Decimal("1100000"))


# ─── 6.3 Renglones configurables ──────────────────────────────────────────────

@pytest.mark.asyncio(loop_scope="session")
async def test_siembra_validada_y_renglon_sin_configurar(db, empresa_sembrada):
    eid = empresa_sembrada.id
    r300 = await rutas.listar_renglones("300", 2026, eid, db=db, usuario=_Admin())
    numeros = [r.renglon for r in r300]
    assert numeros[:2] == [27, 28] and 93 in numeros and 100 in numeros
    r350 = await rutas.listar_renglones("350", 2026, eid, db=db, usuario=_Admin())
    assert [r.renglon for r in r350] == list(range(29, 139))
    # Una segunda consulta no vuelve a sembrar.
    assert await erp_fiscal.sembrar_formulario(db, eid, "300", 2026) == 0

    datos = await erp_fiscal.calcular_formulario(db, eid, "300", 2026, 6)
    importaciones = _renglon(datos, 69)
    assert importaciones["descripcion"] == "Por importaciones gravadas a la tarifa general"
    assert importaciones["valor"] == 0 and importaciones["sin_configurar"] is True
    assert _renglon(datos, 67)["sin_configurar"] is False             # las fórmulas no


@pytest.mark.asyncio(loop_scope="session")
async def test_anio_sin_estructura_y_copia(db, empresa_sembrada):
    eid = empresa_sembrada.id
    with pytest.raises(erp_fiscal.ErrorFiscal) as exc:
        await erp_fiscal.calcular_formulario(db, eid, "350", 2027, 1)
    assert "2026" in str(exc.value)
    copia = await rutas.copiar_renglones("350", rutas.Copia(empresa_id=eid, desde_anio=2026, hacia_anio=2027),
                                         db=db, usuario=_Admin())
    assert copia["copiados"] == 110
    assert (await erp_fiscal.calcular_formulario(db, eid, "350", 2027, 1))["renglones"]
    with pytest.raises(HTTPException) as exc:
        await rutas.copiar_renglones("350", rutas.Copia(empresa_id=eid, desde_anio=2026, hacia_anio=2027),
                                     db=db, usuario=_Admin())
    assert exc.value.status_code == 409


@pytest.mark.asyncio(loop_scope="session")
async def test_crud_de_renglones_y_formulas(db, empresa_sembrada):
    eid = empresa_sembrada.id
    with pytest.raises(ValidationError):
        rutas.RenglonEntrada(empresa_id=eid, anio=2026, renglon=500, descripcion="x", tipo="FORMULA",
                             formula="r1 + __import__('os')")
    with pytest.raises(ValidationError):
        rutas.RenglonEntrada(empresa_id=eid, anio=2026, renglon=500, descripcion="x", tipo="VALOR",
                             origen=[{"tipo": "cuenta", "prefijo": "abc"}])
    await rutas.listar_renglones("300", 2026, eid, db=db, usuario=_Admin())
    with pytest.raises(HTTPException) as exc:
        await rutas.crear_renglon("300", rutas.RenglonEntrada(
            empresa_id=eid, anio=2026, renglon=84, descripcion="Repetido", tipo="VALOR"), db=db, usuario=_Admin())
    assert exc.value.status_code == 409
    # El saldo a favor anterior (84) se configura con una cuenta y entra en el 86.
    r84 = next(r for r in await erp_fiscal.renglones(db, eid, "300", 2026) if r.renglon == 84)
    await rutas.editar_renglon(r84.id, rutas.RenglonCambio(origen=[{"tipo": "cuenta", "prefijo": "135595"}]),
                               db=db, usuario=_Admin())
    with pytest.raises(HTTPException):
        await rutas.editar_renglon(r84.id, rutas.RenglonCambio(formula="r1 + r2"), db=db, usuario=_Admin())
    assert erp_fiscal._evaluar("max0(r1 - r2) + 3", {1: Decimal(5), 2: Decimal(9)}) == 3


# ─── 6.4 Borradores ───────────────────────────────────────────────────────────

@pytest.mark.asyncio(loop_scope="session")
async def test_300_saldo_a_pagar(db, empresa_sembrada):
    eid = empresa_sembrada.id
    iva = await _iva(db, eid)
    await _asiento(db, eid, date(2026, 11, 10), "VENTA_FACTURA", [
        ("130505", 57_122_505, 0), ("413595", 0, 48_002_105),
        ("240805", 0, 9_120_400, {"impuesto_id": iva, "base": 48_002_105})])
    await _asiento(db, eid, date(2026, 12, 2), "COMPRA_FACTURA", [
        ("143505", 22_898_421, 0), ("240810", 4_350_700, 0, {"impuesto_id": iva, "base": 22_898_421}),
        ("220505", 0, 27_249_121)])
    datos = await erp_fiscal.calcular_formulario(db, eid, "300", 2026, 6)
    assert (datos["desde"], datos["hasta"]) == (date(2026, 11, 1), date(2026, 12, 31))
    assert _renglon(datos, 59)["valor"] == Decimal("9120000")
    assert _renglon(datos, 59)["sin_redondear"] == Decimal("9120400")
    assert _renglon(datos, 72)["valor"] == Decimal("4351000")
    assert _renglon(datos, 67)["valor"] == Decimal("9120000")
    assert _renglon(datos, 81)["valor"] == Decimal("4351000")
    assert _renglon(datos, 82)["valor"] == Decimal("4769000")
    assert _renglon(datos, 83)["valor"] == 0
    assert _renglon(datos, 28)["valor"] == Decimal("48002000")
    pdf = await rutas.borrador("300", eid, 2026, 6, formato="pdf", db=db, usuario=_Admin())
    assert pdf.body.startswith(b"%PDF")


@pytest.mark.asyncio(loop_scope="session")
async def test_300_devoluciones_en_ventas(db, empresa_sembrada):
    eid = empresa_sembrada.id
    await _ventas_noviembre(db, eid)
    datos = await erp_fiscal.calcular_formulario(db, eid, "300", 2026, 6)
    assert _renglon(datos, 59)["valor"] == Decimal("9500000")
    assert _renglon(datos, 42)["valor"] == Decimal("2000000")
    assert _renglon(datos, 79)["valor"] == Decimal("380000")
    assert _renglon(datos, 82)["valor"] == Decimal("9120000")


@pytest.mark.asyncio(loop_scope="session")
async def test_periodicidad_cuatrimestral(db, empresa_sembrada):
    eid = empresa_sembrada.id
    await rutas.cambiar_configuracion(rutas.ConfigFiscal(empresa_id=eid, periodicidad_iva="CUATRIMESTRAL"),
                                      db=db, usuario=_Admin())
    r = await rutas.borrador("300", eid, fecha=date(2026, 11, 15), db=db, usuario=_Admin())
    assert (r["periodo"], r["desde"], r["hasta"], r["periodicidad"]) == (
        3, "2026-09-01", "2026-12-31", "CUATRIMESTRAL")
    # El 350 sigue siendo mensual.
    r = await rutas.borrador("350", eid, fecha=date(2026, 11, 15), db=db, usuario=_Admin())
    assert (r["periodo"], r["desde"], r["hasta"]) == (11, "2026-11-01", "2026-11-30")
    with pytest.raises(HTTPException) as exc:
        await rutas.borrador("300", eid, 2026, 4, db=db, usuario=_Admin())
    assert exc.value.status_code == 422


async def _retenciones_octubre(db, eid):
    pj = await _tercero(db, eid, "900555111")
    await _asiento(db, eid, date(2026, 10, 8), "COMPRA_FACTURA", [
        ("511025", 10_000_000, 0), ("236515", 0, 1_100_000, {"base": 10_000_000}),
        ("220505", 0, 8_900_000)], tercero_id=pj)
    await _asiento(db, eid, date(2026, 10, 15), "COMPRA_FACTURA", [
        ("143505", 40_000_000, 0), ("236540", 0, 1_000_000, {"base": 40_000_000}),
        ("220505", 0, 39_000_000)], tercero_id=pj)
    return pj


@pytest.mark.asyncio(loop_scope="session")
async def test_350_honorarios_y_compras(db, empresa_sembrada):
    eid = empresa_sembrada.id
    await _retenciones_octubre(db, eid)
    pn = await _tercero(db, eid, "79111222", natural=True)
    await _asiento(db, eid, date(2026, 10, 20), "COMPRA_FACTURA", [
        ("511025", 2_000_000, 0), ("236515", 0, 200_000, {"base": 2_000_000}),
        ("220505", 0, 1_800_000)], tercero_id=pn)
    datos = await erp_fiscal.calcular_formulario(db, eid, "350", 2026, 10)
    assert (_renglon(datos, 29)["valor"], _renglon(datos, 42)["valor"]) == (Decimal("10000000"), Decimal("1100000"))
    assert (_renglon(datos, 36)["valor"], _renglon(datos, 49)["valor"]) == (Decimal("40000000"), Decimal("1000000"))
    assert (_renglon(datos, 79)["valor"], _renglon(datos, 95)["valor"]) == (Decimal("2000000"), Decimal("200000"))
    assert _renglon(datos, 130)["valor"] == Decimal("2300000")
    assert _renglon(datos, 136)["valor"] == Decimal("2300000")
    assert _renglon(datos, 138)["valor"] == Decimal("2300000")


@pytest.mark.asyncio(loop_scope="session")
async def test_350_total_del_escenario_y_devolucion_en_129(db, empresa_sembrada):
    eid = empresa_sembrada.id
    pj = await _retenciones_octubre(db, eid)
    datos = await erp_fiscal.calcular_formulario(db, eid, "350", 2026, 10)
    assert _renglon(datos, 130)["valor"] == Decimal("2100000")
    await _asiento(db, eid, date(2026, 10, 28), "COMPRA_NOTA_CREDITO", [
        ("220505", 3_900_000, 0), ("236540", 100_000, 0, {"base": 4_000_000}),
        ("143505", 0, 4_000_000)], tercero_id=pj)
    datos = await erp_fiscal.calcular_formulario(db, eid, "350", 2026, 10)
    assert _renglon(datos, 49)["valor"] == Decimal("1000000")      # la retención del mes queda igual
    assert _renglon(datos, 129)["valor"] == Decimal("100000")
    assert _renglon(datos, 130)["valor"] == Decimal("2000000")


@pytest.mark.asyncio(loop_scope="session")
async def test_comparar_con_lo_presentado(db, empresa_sembrada):
    eid = empresa_sembrada.id
    pj = await _retenciones_octubre(db, eid)
    b = await rutas.guardar_borrador("350", rutas.BorradorEntrada(empresa_id=eid, anio=2026, periodo=10,
                                                                   nota="Presentado"), db=db, usuario=_Admin())
    assert b.valores["130"] == 2100000 and b.usuario == "prueba"
    await _asiento(db, eid, date(2026, 10, 30), "COMPRA_FACTURA", [
        ("511025", 1_000_000, 0), ("236515", 0, 110_000, {"base": 1_000_000}),
        ("220505", 0, 890_000)], tercero_id=pj)
    r = await rutas.borrador("350", eid, 2026, 10, db=db, usuario=_Admin())
    assert r["comparacion"]["borrador_id"] == b.id
    assert r["comparacion"]["diferencias"][42] == 110000.0
    assert r["comparacion"]["diferencias"][130] == 110000.0
    assert _renglon(r, 130)["guardado"] == 2100000.0 and _renglon(r, 130)["diferencia"] == 110000.0
    listado = await rutas.listar_borradores("350", eid, 2026, db=db, usuario=_Admin())
    assert [x.id for x in listado] == [b.id]
