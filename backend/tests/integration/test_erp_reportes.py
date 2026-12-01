"""Pruebas de los reportes financieros: base común, exportación, estados
comparativos y flujo de efectivo indirecto.

Corren contra un PostgreSQL de verdad (`URL_PRUEBAS`, base DESECHABLE), con
el montaje de `test_erp_ventas.py`. Los años son fijos (2024–2025) para no
depender del reloj.
"""
import io
from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import text

from app.api.v1.endpoints import erp_contable
from app.core import erp_exportar, erp_motor, erp_reportes
from app.infrastructure.models.erp import (
    ERPCentroCosto, ERPPlanCuenta, NaturalezaCuenta, TipoCuenta,
)

from tests.integration.test_erp_ventas import (  # noqa: F401
    _Admin, _cuenta, db, empresa, empresa_sembrada, migracion_en_pruebas, motor,
)


@pytest.fixture(autouse=True)
def _sin_expirar(db):
    db.sync_session.expire_on_commit = False
    yield


TIPO_POR_CLASE = {"1": TipoCuenta.ACTIVO, "2": TipoCuenta.PASIVO, "3": TipoCuenta.PATRIMONIO,
                  "4": TipoCuenta.INGRESO, "5": TipoCuenta.EGRESO, "6": TipoCuenta.EGRESO}


async def _asegurar(db, eid, codigo, nombre=None):
    """La cuenta (y sus ancestros por prefijo) si la semilla no la trae."""
    from sqlalchemy import select
    existente = (await db.execute(select(ERPPlanCuenta).where(
        ERPPlanCuenta.empresa_id == eid, ERPPlanCuenta.codigo == codigo))).scalar_one_or_none()
    if existente:
        return existente
    padre = None
    for largo in (6, 4, 2, 1):
        if largo < len(codigo):
            padre = (await db.execute(select(ERPPlanCuenta).where(
                ERPPlanCuenta.empresa_id == eid, ERPPlanCuenta.codigo == codigo[:largo]))).scalar_one_or_none()
            if padre is None and largo in (4, 2):
                padre = await _asegurar(db, eid, codigo[:largo], f"Cuenta {codigo[:largo]}")
            if padre is not None:
                break
    tipo = TIPO_POR_CLASE[codigo[0]]
    debito = codigo[0] in ("1", "5", "6")
    c = ERPPlanCuenta(empresa_id=eid, codigo=codigo, nombre=nombre or f"Cuenta {codigo}", tipo=tipo,
                      naturaleza=NaturalezaCuenta.DEBITO if debito else NaturalezaCuenta.CREDITO,
                      nivel=len(codigo), cuenta_padre_id=padre.id if padre else None,
                      acepta_movimientos=len(codigo) >= 6)
    db.add(c)
    await db.flush()
    return c


async def _asiento(db, eid, fecha, movimientos, centro=None):
    """movimientos: (código, débito, crédito)."""
    lineas = []
    for codigo, d, c in movimientos:
        cuenta = await _asegurar(db, eid, codigo)
        lineas.append(erp_motor.Linea("manual", debito=d, credito=c, cuenta_id=cuenta.id,
                                      centro_costo_id=centro))
    return await erp_motor.asentar(db, empresa_id=eid, evento="MANUAL", tipo="CD", fecha=fecha,
                                   concepto="Reporte de prueba", lineas=lineas, usuario="prueba",
                                   exigir_tercero=False)


def _texto_pdf(pdf: bytes) -> bytes:
    """El contenido de las páginas del PDF, con los streams descomprimidos."""
    import re
    import zlib
    salida = b""
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", pdf, re.S):
        try:
            salida += zlib.decompress(m.group(1))
        except zlib.error:
            salida += m.group(1)
    return salida


def _fila(tabla, nombre=None, codigo=None):
    for f in tabla["filas"] if isinstance(tabla, dict) else tabla.filas:
        n, c = (f["nombre"], f["codigo"]) if isinstance(f, dict) else (f.nombre, f.codigo)
        if (nombre and n == nombre) or (codigo and c == codigo):
            return f["valores"] if isinstance(f, dict) else f.valores
    raise AssertionError(f"No está la fila {nombre or codigo}")


async def _er(db, eid, desde, hasta, **kw):
    kw.setdefault("comparar", "ninguno")
    return await erp_contable.estado_resultados(eid, desde, hasta, db=db, usuario=_Admin(), **kw)


# ─── 1. Base común ────────────────────────────────────────────────────────────

@pytest.mark.asyncio(loop_scope="session")
async def test_saldos_por_tercero_y_delegacion(db, empresa_sembrada):
    eid = empresa_sembrada.id
    await _asiento(db, eid, date(2025, 3, 1), [("111005", 1000, 0), ("413500", 0, 1000)])
    viejo = await erp_contable._saldos(db, eid, date(2025, 12, 31))
    nuevo = await erp_reportes.saldos(db, eid, date(2025, 12, 31))
    assert viejo == nuevo
    por_tercero = await erp_reportes.saldos(db, eid, date(2025, 12, 31), por_tercero=True)
    caja = (await _cuenta(db, eid, "111005")).id
    assert por_tercero[(caja, None)]["debito"] == Decimal("1000")


@pytest.mark.asyncio(loop_scope="session")
async def test_excel_con_numeros_y_pdf_con_nit(db, empresa_sembrada):
    from openpyxl import load_workbook
    eid = empresa_sembrada.id
    await _asiento(db, eid, date(2025, 3, 1), [("111005", 1000, 0), ("413500", 0, 1000)])
    datos = await erp_reportes.estado_resultados(db, eid, date(2025, 1, 1), date(2025, 12, 31),
                                                 comparar="ninguno")
    tabla = datos["tabla"]
    ws = load_workbook(io.BytesIO(erp_exportar.a_xlsx(tabla))).active
    valores = {ws.cell(r, 1).value.strip(): ws.cell(r, 2).value for r in range(1, ws.max_row + 1)
               if ws.cell(r, 1).value}
    assert valores["Utilidad neta"] == 1000 and isinstance(valores["Utilidad neta"], (int, float))
    pdf = erp_exportar.a_pdf(tabla)
    assert pdf.startswith(b"%PDF") and len(pdf) > 1000
    assert empresa_sembrada.nit.encode() in _texto_pdf(pdf)

    tabla.filas = tabla.filas * (erp_exportar.MAX_FILAS_PDF // len(tabla.filas) + 1)
    with pytest.raises(HTTPException) as exc:
        erp_exportar.a_pdf(tabla)
    assert exc.value.status_code == 422 and "Excel" in exc.value.detail


@pytest.mark.asyncio(loop_scope="session")
async def test_formatos_de_balance_mayor_y_diario(db, empresa_sembrada):
    eid = empresa_sembrada.id
    await _asiento(db, eid, date(2025, 3, 1), [("111005", 1000, 0), ("413500", 0, 1000)])
    caja = (await _cuenta(db, eid, "111005")).id
    rango = dict(desde=date(2025, 1, 1), hasta=date(2025, 12, 31))
    bal = await erp_contable.balance_comprobacion(eid, db=db, usuario=_Admin(), **rango)
    assert {"filas", "totales", "cuadra"} <= set(bal)
    for formato, tipo in (("xlsx", "spreadsheetml"), ("pdf", "pdf")):
        for r in (await erp_contable.balance_comprobacion(eid, formato=formato, db=db, usuario=_Admin(), **rango),
                  await erp_contable.libro_mayor(eid, caja, formato=formato, limite=500, desplazamiento=0, db=db,
                                                usuario=_Admin(), **rango),
                  await erp_contable.libro_diario(eid, formato=formato, limite=500, db=db, usuario=_Admin(), **rango)):
            assert tipo in r.media_type and r.body and "attachment" in r.headers["content-disposition"]
    mayor = await erp_contable.libro_mayor(eid, caja, limite=500, desplazamiento=0, db=db, usuario=_Admin(),
                                           **rango)
    assert {"lineas", "saldo_inicial", "saldo_final", "total_lineas"} <= set(mayor)


# ─── 2. Estados comparativos ──────────────────────────────────────────────────

@pytest.mark.asyncio(loop_scope="session")
async def test_resumida_y_detallada_dan_los_mismos_subtotales(db, empresa_sembrada):
    eid = empresa_sembrada.id
    await _asegurar(db, eid, "513505", "Aseo y vigilancia")
    await _asiento(db, eid, date(2025, 4, 1), [("513505", 4_000_000, 0), ("513525", 1_500_000, 0),
                                               ("111005", 0, 5_500_000)])
    resumida = await _er(db, eid, date(2025, 1, 1), date(2025, 12, 31))
    detallada = await _er(db, eid, date(2025, 1, 1), date(2025, 12, 31), nivel=0)
    assert _fila(resumida["tabla"], codigo="5135")["actual"] == 5_500_000
    assert _fila(detallada["tabla"], codigo="513505")["actual"] == 4_000_000
    nombre = "Total gastos operacionales de administración"
    assert _fila(resumida["tabla"], nombre)["actual"] == _fila(detallada["tabla"], nombre)["actual"] == 5_500_000
    clase = await _er(db, eid, date(2025, 1, 1), date(2025, 12, 31), nivel=1)
    assert _fila(clase["tabla"], codigo="5")["actual"] == 5_500_000
    with pytest.raises(HTTPException):
        await _er(db, eid, date(2025, 1, 1), date(2025, 12, 31), nivel=3)


@pytest.mark.asyncio(loop_scope="session")
async def test_gasto_financiero_fuera_de_la_operacion(db, empresa_sembrada):
    eid = empresa_sembrada.id
    await _asiento(db, eid, date(2025, 5, 1), [("111005", 100_000_000, 0), ("413500", 0, 100_000_000)])
    await _asiento(db, eid, date(2025, 5, 2), [("613500", 60_000_000, 0), ("510506", 15_000_000, 0),
                                               ("530505", 5_000_000, 0), ("111005", 0, 80_000_000)])
    er = await _er(db, eid, date(2025, 1, 1), date(2025, 12, 31))
    assert er["utilidad_operacional"] == 25_000_000 and er["utilidad_antes_impuestos"] == 20_000_000
    assert er["utilidad_neta"] == 20_000_000 and er["total_ingresos"] == 100_000_000
    assert er["margen_bruto"] == 40.0
    # % vertical: costo sobre ingresos.
    assert _fila(er["tabla"], "Total costo de ventas y de producción")["vertical"] == 60.0


@pytest.mark.asyncio(loop_scope="session")
async def test_comparativo_cuenta_nueva_y_sin_ingresos(db, empresa_sembrada):
    eid = empresa_sembrada.id
    await _asiento(db, eid, date(2024, 3, 1), [("111005", 100_000_000, 0), ("413500", 0, 100_000_000)])
    await _asiento(db, eid, date(2025, 3, 1), [("111005", 120_000_000, 0), ("413500", 0, 120_000_000)])
    await _asegurar(db, eid, "425005", "Recuperaciones")
    await _asiento(db, eid, date(2025, 4, 1), [("111005", 3_000_000, 0), ("425005", 0, 3_000_000)])
    er = await _er(db, eid, date(2025, 1, 1), date(2025, 6, 30), comparar="anio_anterior")
    assert er["comparativo"] == {"desde": date(2024, 1, 1), "hasta": date(2024, 6, 30)}
    ing = _fila(er["tabla"], "Total ingresos operacionales")
    assert ing["variacion"] == 20_000_000 and ing["variacion_relativa"] == 20.0
    nueva = _fila(er["tabla"], codigo="4250")
    assert nueva["variacion"] == 3_000_000 and nueva["variacion_relativa"] is None

    sin = await _er(db, eid, date(2025, 8, 1), date(2025, 8, 31))
    assert all(f["valores"].get("vertical") is None for f in sin["tabla"]["filas"])


def test_periodos_de_comparacion():
    p = erp_reportes.periodo_comparativo
    assert p(date(2026, 10, 1), date(2026, 10, 31), "periodo_anterior") == (date(2026, 9, 1), date(2026, 9, 30))
    assert p(date(2026, 1, 1), date(2026, 3, 31), "periodo_anterior") == (date(2025, 10, 1), date(2025, 12, 31))
    assert p(date(2026, 3, 5), date(2026, 3, 14), "periodo_anterior") == (date(2026, 2, 23), date(2026, 3, 4))
    assert p(date(2024, 2, 1), date(2024, 2, 29), "anio_anterior") == (date(2023, 2, 1), date(2023, 2, 28))
    assert p(date(2026, 1, 1), date(2026, 1, 31), "ninguno") is None
    assert erp_reportes.corte_comparativo(date(2026, 3, 31), "periodo_anterior") == date(2026, 2, 28)


@pytest.mark.asyncio(loop_scope="session")
async def test_centro_de_costo_en_las_dos_columnas(db, empresa_sembrada):
    eid = empresa_sembrada.id
    await db.execute(text("DELETE FROM erp_centros_costo WHERE codigo = 'CC-FUNZA'"))
    cc = ERPCentroCosto(empresa_id=eid, codigo="CC-FUNZA", nombre="Bodega Funza")
    db.add(cc)
    await db.flush()
    for anio, valor in ((2024, 7_000_000), (2025, 9_000_000)):
        await _asiento(db, eid, date(anio, 2, 1), [("510506", valor, 0), ("111005", 0, valor)], centro=cc.id)
        await _asiento(db, eid, date(anio, 2, 2), [("510506", 1_000_000, 0), ("111005", 0, 1_000_000)])
    er = await _er(db, eid, date(2025, 1, 1), date(2025, 12, 31), comparar="anio_anterior",
                   centro_costo_id=cc.id)
    total = _fila(er["tabla"], "Total gastos operacionales de administración")
    assert total["actual"] == 9_000_000 and total["comparativo"] == 7_000_000
    assert any("Bodega Funza" in f for f in er["tabla"]["filtros"])


@pytest.mark.asyncio(loop_scope="session")
async def test_esf_dos_cortes_y_vertical(db, empresa_sembrada):
    eid = empresa_sembrada.id
    await _asiento(db, eid, date(2024, 6, 1), [("111005", 40_000_000, 0), ("130505", 60_000_000, 0),
                                               ("413500", 0, 100_000_000)])
    await _asiento(db, eid, date(2025, 6, 1), [("111005", 50_000_000, 0), ("220505", 0, 50_000_000)])
    esf = await erp_contable.estado_situacion_financiera(eid, date(2025, 12, 31), comparar="anio_anterior",
                                                         db=db, usuario=_Admin())
    assert esf["actual"]["cuadra"] and esf["comparativo"]["cuadra"]
    assert esf["comparativo"]["corte"] == date(2024, 12, 31)
    caja = _fila(esf["tabla"], codigo="1110")
    assert caja["actual"] == 90_000_000 and caja["comparativo"] == 40_000_000
    assert caja["vertical"] == 60.0 and caja["variacion"] == 50_000_000
    assert _fila(esf["tabla"], "Total activo")["vertical"] == 100.0
    assert _fila(esf["tabla"], "Total pasivo y patrimonio")["actual"] == 150_000_000


@pytest.mark.asyncio(loop_scope="session")
async def test_excel_del_er_comparativo(db, empresa_sembrada):
    from openpyxl import load_workbook
    eid = empresa_sembrada.id
    await _asiento(db, eid, date(2024, 3, 1), [("111005", 80, 0), ("413500", 0, 80)])
    await _asiento(db, eid, date(2025, 3, 1), [("111005", 100, 0), ("413500", 0, 100)])
    r = await _er(db, eid, date(2025, 1, 1), date(2025, 12, 31), comparar="anio_anterior", formato="xlsx")
    ws = load_workbook(io.BytesIO(r.body)).active
    filas = {ws.cell(i, 1).value.strip(): [ws.cell(i, j).value for j in range(2, 8)]
             for i in range(1, ws.max_row + 1) if ws.cell(i, 1).value}
    actual, _v, comp, _vc, var, rel = filas["Utilidad neta"]
    assert (actual, comp, var) == (100, 80, 20) and abs(rel - 0.25) < 1e-9
    pantalla = await _er(db, eid, date(2025, 1, 1), date(2025, 12, 31), comparar="anio_anterior")
    nombres = [("  " * max(f["nivel"], 0) + (f"{f['codigo']} " if f["codigo"] else "") + f["nombre"]).strip()
               for f in pantalla["tabla"]["filas"]]
    assert all(n in filas for n in nombres)


# ─── 3. Flujo de efectivo indirecto ───────────────────────────────────────────

from app.api.v1.endpoints import erp_contable_reportes as flujo_ep  # noqa: E402


async def _anio_flujo(db, eid):
    """Utilidad 70M, depreciación +12M, clientes +20M, proveedores +8M,
    maquinaria +30M y obligaciones financieras +15M: el disponible sube 55M."""
    await _asiento(db, eid, date(2025, 3, 1), [("130505", 20_000_000, 0), ("111005", 62_000_000, 0),
                                               ("413500", 0, 82_000_000)])
    await _asiento(db, eid, date(2025, 6, 30), [("516005", 12_000_000, 0), ("159205", 0, 12_000_000)])
    await _asiento(db, eid, date(2025, 7, 1), [("152005", 30_000_000, 0), ("111005", 0, 22_000_000),
                                               ("220505", 0, 8_000_000)])
    await _asiento(db, eid, date(2025, 8, 1), [("111005", 15_000_000, 0), ("210505", 0, 15_000_000)])


async def _flujo(db, eid, desde=date(2025, 1, 1), hasta=date(2025, 12, 31), **kw):
    return await flujo_ep.flujo_efectivo(eid, desde, hasta, db=db, usuario=_Admin(), **kw)


@pytest.mark.asyncio(loop_scope="session")
async def test_siembra_del_flujo_idempotente_y_prefijos(db, empresa_sembrada):
    eid = empresa_sembrada.id
    conceptos = await erp_reportes.conceptos_flujo(db, eid)
    assert len(conceptos) == len(erp_reportes.FLUJO_ESTANDAR)
    assert await erp_reportes.sembrar_flujo(db, eid) == 0
    clientes = await flujo_ep.crear_concepto(flujo_ep.ConceptoEntrada(
        empresa_id=eid, seccion="CAPITAL_TRABAJO", nombre="Clientes", prefijos=["1305"]), db=db, usuario=_Admin())
    with pytest.raises(HTTPException) as exc:
        await flujo_ep.crear_concepto(flujo_ep.ConceptoEntrada(
            empresa_id=eid, seccion="CAPITAL_TRABAJO", nombre="Otros deudores", prefijos=["1305", "1380"]),
            db=db, usuario=_Admin())
    assert exc.value.status_code == 409 and "Clientes" in exc.value.detail
    with pytest.raises(HTTPException) as exc:
        await flujo_ep.editar_concepto(clientes.id, flujo_ep.ConceptoCambio(prefijos=["13"]), db=db,
                                       usuario=_Admin())
    assert "Deudores comerciales" in exc.value.detail
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        flujo_ep.ConceptoEntrada(seccion="AJUSTE", nombre="Caja", prefijos=["1105"])
    assert {c.nombre for c in await flujo_ep.listar_conceptos(eid, db=db, usuario=_Admin())} >= {"Clientes"}


@pytest.mark.asyncio(loop_scope="session")
async def test_flujo_del_anio_cuadrado(db, empresa_sembrada):
    eid = empresa_sembrada.id
    await _anio_flujo(db, eid)
    f = await _flujo(db, eid)
    assert f["utilidad_neta"] == 70_000_000
    assert (f["operacion"], f["inversion"], f["financiacion"], f["neto"]) == (
        70_000_000, -30_000_000, 15_000_000, 55_000_000)
    assert f["variacion_efectivo"] == 55_000_000 and f["diferencia"] == 0 and f["cuadra"]
    assert f["sin_mapear"] == []
    assert _fila(f["tabla"], "Depreciación")["actual"] == 12_000_000
    assert _fila(f["tabla"], "Deudores comerciales y otras cuentas por cobrar")["actual"] == -20_000_000
    r = await _flujo(db, eid, formato="xlsx")
    assert "spreadsheetml" in r.media_type


@pytest.mark.asyncio(loop_scope="session")
async def test_flujo_con_cuenta_sin_mapear(db, empresa_sembrada):
    eid = empresa_sembrada.id
    valorizaciones = next(c for c in await erp_reportes.conceptos_flujo(db, eid) if c.nombre == "Valorizaciones")
    await flujo_ep.borrar_concepto(valorizaciones.id, db=db, usuario=_Admin())
    await _asiento(db, eid, date(2025, 9, 1), [("191005", 5_000_000, 0), ("380505", 0, 5_000_000)])
    f = await _flujo(db, eid)
    assert f["diferencia"] == 5_000_000 and not f["cuadra"]
    assert [x["codigo"] for x in f["sin_mapear"]] == ["191005"]
    assert _fila(f["tabla"], "Diferencia sin explicar")["actual"] == 5_000_000


@pytest.mark.asyncio(loop_scope="session")
async def test_flujo_mes_contra_mes_y_cierre_sin_efecto(db, empresa_sembrada):
    eid = empresa_sembrada.id
    await _asiento(db, eid, date(2025, 9, 10), [("111005", 4_000_000, 0), ("413500", 0, 4_000_000)])
    await _asiento(db, eid, date(2025, 10, 10), [("111005", 6_000_000, 0), ("413500", 0, 6_000_000)])
    f = await _flujo(db, eid, date(2025, 10, 1), date(2025, 10, 31), comparar="periodo_anterior")
    assert (f["comparativo"]["desde"], f["comparativo"]["hasta"]) == (date(2025, 9, 1), date(2025, 9, 30))
    assert f["neto"] == 6_000_000 and f["comparativo"]["neto"] == 4_000_000
    assert _fila(f["tabla"], "Flujo neto de efectivo")["variacion"] == 2_000_000

    # Cerrar el año y trasladar el resultado no cambian el flujo.
    from app.core import erp_cierre
    antes = await _flujo(db, eid)
    await erp_cierre.cerrar_anio(db, eid, 2025, "prueba")
    await erp_cierre.trasladar_resultado(db, eid, 2025, "prueba")
    despues = await _flujo(db, eid)
    assert (despues["utilidad_neta"], despues["neto"], despues["diferencia"]) == (
        antes["utilidad_neta"], antes["neto"], 0)
    enero = await _flujo(db, eid, date(2026, 1, 1), date(2026, 1, 31))
    assert enero["neto"] == 0 and enero["diferencia"] == 0


# ─── 5. Reportes por tercero ──────────────────────────────────────────────────

from tests.integration.test_erp_ventas import _tercero  # noqa: E402


async def _asiento_t(db, eid, fecha, movimientos):
    """movimientos: (código, débito, crédito, tercero_id o None)."""
    lineas = []
    for codigo, d, c, tid in movimientos:
        cuenta = await _asegurar(db, eid, codigo)
        lineas.append(erp_motor.Linea("manual", debito=d, credito=c, cuenta_id=cuenta.id, tercero_id=tid))
    return await erp_motor.asentar(db, empresa_id=eid, evento="MANUAL", tipo="CD", fecha=fecha,
                                   concepto="Tercero de prueba", lineas=lineas, usuario="prueba",
                                   exigir_tercero=False)


@pytest.mark.asyncio(loop_scope="session")
async def test_auxiliar_de_un_cliente(db, empresa_sembrada):
    eid = empresa_sembrada.id
    cliente = await _tercero(db, empresa_sembrada, "900111222", "Transportes Andinos S.A.S.", es_cliente=True)
    otro = await _tercero(db, empresa_sembrada, "900333444", "Otro cliente", es_cliente=True)
    await _asiento_t(db, eid, date(2025, 9, 15), [("130505", 5_000_000, 0, cliente.id),
                                                  ("413500", 0, 5_000_000, None)])
    await _asiento_t(db, eid, date(2025, 10, 5), [("130505", 2_380_000, 0, cliente.id),
                                                  ("130505", 999, 0, otro.id), ("413500", 0, 2_380_999, None)])
    await _asiento_t(db, eid, date(2025, 10, 20), [("111005", 4_000_000, 0, None),
                                                   ("130505", 0, 4_000_000, cliente.id)])
    aux = await flujo_ep.auxiliar_tercero(eid, date(2025, 10, 1), date(2025, 10, 31), tercero_id=cliente.id,
                                          db=db, usuario=_Admin())
    cartera = next(c for c in aux["cuentas"] if c["codigo"] == "130505")
    assert (cartera["saldo_inicial"], cartera["saldo_final"]) == (5_000_000, 3_380_000)
    assert [ln["saldo"] for ln in aux["lineas"]] == [7_380_000, 3_380_000]
    assert aux["total_lineas"] == 2

    # Segunda página: el saldo arrastra la primera.
    pagina = await flujo_ep.auxiliar_tercero(eid, date(2025, 10, 1), date(2025, 10, 31), tercero_id=cliente.id,
                                             limite=1, desplazamiento=1, db=db, usuario=_Admin())
    assert [ln["saldo"] for ln in pagina["lineas"]] == [3_380_000]
    # Rango de cuentas que no incluye la cartera.
    fuera = await flujo_ep.auxiliar_tercero(eid, date(2025, 10, 1), date(2025, 10, 31), tercero_id=cliente.id,
                                            cuenta_desde="14", db=db, usuario=_Admin())
    assert fuera["cuentas"] == [] and fuera["lineas"] == []

    with pytest.raises(HTTPException) as exc:
        await flujo_ep.auxiliar_tercero(eid, date(2025, 10, 1), date(2025, 10, 31), db=db, usuario=_Admin())
    assert exc.value.status_code == 422 and "Elija el tercero" in exc.value.detail
    r = await flujo_ep.auxiliar_tercero(eid, date(2025, 10, 1), date(2025, 10, 31), tercero_id=cliente.id,
                                        formato="pdf", db=db, usuario=_Admin())
    assert r.media_type == "application/pdf"


@pytest.mark.asyncio(loop_scope="session")
async def test_balance_por_tercero_con_sin_tercero(db, empresa_sembrada):
    eid = empresa_sembrada.id
    a = await _tercero(db, empresa_sembrada, "800100100", "Llantas del Norte", es_proveedor=True)
    b = await _tercero(db, empresa_sembrada, "800200200", "Repuestos Sabana", es_proveedor=True)
    await _asiento_t(db, eid, date(2025, 4, 1), [("613500", 18_000_000, 0, None),
                                                 ("220505", 0, 10_000_000, a.id), ("220505", 0, 7_400_000, b.id),
                                                 ("220505", 0, 600_000, None)])
    datos = await flujo_ep.balance_tercero(eid, date(2025, 12, 31), date(2025, 1, 1), db=db, usuario=_Admin())
    prov = next(c for c in datos["cuentas"] if c["codigo"] == "220505")
    nombres = [t["tercero"] for t in prov["terceros"]]
    assert nombres[-1] == "Sin tercero" and len(nombres) == 3
    assert next(t for t in prov["terceros"] if t["tercero"] == "Sin tercero")["saldo_final"] == -600_000
    assert prov["subtotal"]["saldo_final"] == -18_000_000
    general = await erp_contable.balance_comprobacion(eid, date(2025, 12, 31), date(2025, 1, 1), db=db,
                                                      usuario=_Admin())
    fila = next(f for f in general["filas"] if f["codigo"] == "220505")
    assert fila["saldo_final_credito"] == -prov["subtotal"]["saldo_final"]
    assert datos["totales"]["debitos"] == general["totales"]["mov_d"]


@pytest.mark.asyncio(loop_scope="session")
async def test_movimientos_de_retenciones_por_tercero(db, empresa_sembrada):
    eid = empresa_sembrada.id
    a = await _tercero(db, empresa_sembrada, "800300300", "Asesorías Contables", es_proveedor=True)
    b = await _tercero(db, empresa_sembrada, "800400400", "Abogados Asociados", es_proveedor=True)
    for tid, valor in ((a.id, 110_000), (b.id, 220_000), (a.id, 55_000)):
        await _asiento_t(db, eid, date(2025, 5, 1), [("511010", valor * 10, 0, tid),
                                                     ("236515", 0, valor, tid),
                                                     ("220505", 0, valor * 9, tid)])
    datos = await flujo_ep.movimientos_tercero(eid, date(2025, 1, 1), date(2025, 12, 31),
                                               cuenta_id=(await _asegurar(db, eid, "236515")).id,
                                               db=db, usuario=_Admin())
    subtotales = {g["tercero"].split(" · ")[0]: g["creditos"] for g in datos["terceros"]}
    assert subtotales == {"Abogados Asociados": 220_000, "Asesorías Contables": 165_000}
    assert datos["total"]["creditos"] == 385_000
    with pytest.raises(HTTPException) as exc:
        await flujo_ep.movimientos_tercero(eid, date(2025, 1, 1), date(2025, 12, 31), db=db, usuario=_Admin())
    assert "Elija la cuenta" in exc.value.detail
