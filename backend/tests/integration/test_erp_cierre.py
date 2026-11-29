"""Pruebas de tipos de comprobante, numeraciones contables, comprobante manual
y cierre contable del año.

Corren contra un PostgreSQL de verdad (`URL_PRUEBAS`, base DESECHABLE), con
el montaje de `test_erp_ventas.py`. El año del cierre es 2025, fijo, para no
depender del reloj.
"""
from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import select, text

from app.api.v1.endpoints import erp as erp_endpoints
from app.api.v1.endpoints import erp_contable
from app.api.v1.endpoints import erp_contable_cierre as cierre_ep
from app.core import erp_cierre, erp_motor, erp_permisos, erp_semilla, erp_tipos_comprobante
from app.infrastructure.models.erp import (
    ERPComprobante, ERPComprobanteLinea, EstadoComprobante, TipoComprobante,
)
from app.infrastructure.models.erp_nucleo import (
    ERPNumeracionContable, ERPPeriodo, ERPReglaContable, ERPTipoComprobanteCat,
)

from tests.integration.test_erp_ventas import (  # noqa: F401
    HOY, _Admin, _columnas, _cuenta, _lineas_por_cuenta, _perfil, _tercero, _Usuario, db, empresa,
    empresa_sembrada, migracion_en_pruebas, motor,
)

ESQUEMA = "pruebas_cierre"
ANIO = 2025


@pytest.fixture(autouse=True)
def _sin_expirar(db):
    """Las rutas hacen commit: que la empresa y las cuentas sigan legibles."""
    db.sync_session.expire_on_commit = False
    yield


async def _asiento(db, empresa, fecha, movimientos, tipo="CD", **extra):
    """movimientos: (código de cuenta, débito, crédito[, tercero_id])."""
    lineas = []
    for m in movimientos:
        cuenta = await _cuenta(db, empresa.id, m[0])
        lineas.append(erp_motor.Linea("manual", debito=m[1], credito=m[2], cuenta_id=cuenta.id,
                                      tercero_id=m[3] if len(m) > 3 else None))
    return await erp_motor.asentar(db, empresa_id=empresa.id, evento="MANUAL", tipo=tipo, fecha=fecha,
                                   concepto="Movimiento de prueba", lineas=lineas, usuario="prueba",
                                   exigir_tercero=False, **extra)


async def _anio_con_utilidad(db, empresa, anio=ANIO):
    """Ventas 500.000.000, costo 320.000.000 y gasto 110.000.000: utilidad 70.000.000."""
    await _asiento(db, empresa, date(anio, 3, 10), [("111005", 500_000_000, 0), ("413500", 0, 500_000_000)])
    await _asiento(db, empresa, date(anio, 6, 20), [("613500", 320_000_000, 0), ("111005", 0, 320_000_000)])
    await _asiento(db, empresa, date(anio, 9, 5), [("539995", 110_000_000, 0), ("111005", 0, 110_000_000)])


# ─── 1. Esquema, siembra y relleno ────────────────────────────────────────────

@pytest.mark.asyncio(loop_scope="session")
async def test_migracion_idempotente_deja_tablas_columnas_e_indices(motor, migracion_en_pruebas):
    await migracion_en_pruebas(ESQUEMA)
    await migracion_en_pruebas(ESQUEMA)
    assert {"tipo_comprobante_id", "numeracion_id"} <= await _columnas(motor, ESQUEMA, "erp_comprobantes")
    assert await _columnas(motor, ESQUEMA, "erp_tipos_comprobante")
    assert await _columnas(motor, ESQUEMA, "erp_numeraciones_contables")
    async with motor.connect() as cx:
        indices = {n for (n,) in (await cx.execute(text(
            "SELECT indexname FROM pg_indexes WHERE schemaname = :e"), {"e": ESQUEMA})).all()}
    assert {"ux_numeracion_preferida", "uq_comprobante_numero"} <= indices


@pytest.mark.asyncio(loop_scope="session")
async def test_siembra_de_tipos_idempotente_y_respeta_nombres(db, empresa_sembrada):
    tipos = (await db.execute(select(ERPTipoComprobanteCat).where(
        ERPTipoComprobanteCat.empresa_id == empresa_sembrada.id))).scalars().all()
    assert len(tipos) == 21
    ac = next(t for t in tipos if t.codigo == "AC")
    assert ac.nombre == "Ajuste contable"
    ac.nombre = "Ajustes NIIF"
    await db.flush()
    await erp_semilla.sembrar_empresa(db, empresa_sembrada.id)
    await db.flush()
    await db.refresh(ac)
    assert ac.nombre == "Ajustes NIIF"
    assert (await db.execute(text("SELECT count(*) FROM erp_tipos_comprobante WHERE empresa_id = :e"),
                             {"e": empresa_sembrada.id})).scalar() == 21
    assert (await db.execute(text(
        "SELECT count(*) FROM erp_numeraciones_contables WHERE empresa_id = :e AND preferida"),
        {"e": empresa_sembrada.id})).scalar() == 21
    regla = (await db.execute(select(ERPReglaContable).where(
        ERPReglaContable.empresa_id == empresa_sembrada.id, ERPReglaContable.evento == "CIERRE_ANUAL",
        ERPReglaContable.papel == "perdida_ejercicio"))).scalar_one()
    assert regla.cuenta_id == (await _cuenta(db, empresa_sembrada.id, "361005")).id


@pytest.mark.asyncio(loop_scope="session")
async def test_relleno_de_comprobantes_existentes_sin_cambiar_numeros(db, empresa_sembrada):
    for numero, tipo in (("CD-2024-000010", TipoComprobante.DIARIO), ("RC-2024-000315", TipoComprobante.INGRESO),
                         ("CE-2024-000020", TipoComprobante.EGRESO), ("AJ-77", TipoComprobante.AJUSTE)):
        db.add(ERPComprobante(empresa_id=empresa_sembrada.id, numero=numero, tipo=tipo, fecha=date(2024, 5, 1),
                              concepto="Anterior", estado=EstadoComprobante.CONTABILIZADO, periodo="2024-05"))
    await db.flush()
    for _ in range(2):
        await erp_tipos_comprobante.rellenar_comprobantes(db)
    filas = (await db.execute(text("""
        SELECT c.numero, t.codigo, c.numeracion_id IS NOT NULL FROM erp_comprobantes c
        JOIN erp_tipos_comprobante t ON t.id = c.tipo_comprobante_id
        WHERE c.empresa_id = :e AND c.concepto = 'Anterior' ORDER BY c.numero"""),
        {"e": empresa_sembrada.id})).all()
    assert [tuple(f) for f in filas] == [("AJ-77", "AC", False), ("CD-2024-000010", "CD", True),
                                         ("CE-2024-000020", "CE", True), ("RC-2024-000315", "RC", True)]


# ─── 2. Motor por catálogo ────────────────────────────────────────────────────

@pytest.mark.asyncio(loop_scope="session")
async def test_los_documentos_siguen_con_su_prefijo(db, empresa_sembrada):
    await db.execute(text("INSERT INTO erp_consecutivos (empresa_id, prefijo, anio, ultimo) "
                          "VALUES (:e, 'CD', :a, 900) ON CONFLICT (empresa_id, prefijo, anio) "
                          "DO UPDATE SET ultimo = 900"), {"e": empresa_sembrada.id, "a": HOY.year})
    comp = await _asiento(db, empresa_sembrada, HOY, [("111005", 1000, 0), ("413500", 0, 1000)],
                          tipo=TipoComprobante.DIARIO)
    assert comp.numero == f"CD-{HOY.year}-000901" and comp.tipo == TipoComprobante.DIARIO
    cd = await db.get(ERPTipoComprobanteCat, comp.tipo_comprobante_id)
    assert cd.codigo == "CD" and comp.numeracion_id
    rc = await _asiento(db, empresa_sembrada, HOY, [("111005", 500, 0), ("413500", 0, 500)],
                        tipo=TipoComprobante.INGRESO)
    assert rc.numero.startswith(f"RC-{HOY.year}-")


@pytest.mark.asyncio(loop_scope="session")
async def test_asiento_en_el_periodo_13(db, empresa_sembrada):
    comp = await _asiento(db, empresa_sembrada, date(ANIO, 12, 31), [("111005", 100, 0), ("413500", 0, 100)],
                          tipo="CA", periodo_mes=13)
    assert comp.periodo == f"{ANIO}-13" and comp.numero.startswith(f"CA-{ANIO}-")
    p13 = (await db.execute(select(ERPPeriodo).where(ERPPeriodo.empresa_id == empresa_sembrada.id,
                                                     ERPPeriodo.anio == ANIO, ERPPeriodo.mes == 13))).scalar_one()
    p13.estado = "CERRADO"
    await db.flush()
    with pytest.raises(HTTPException) as exc:
        await _asiento(db, empresa_sembrada, date(ANIO, 12, 31), [("111005", 100, 0), ("413500", 0, 100)],
                       tipo="CA", periodo_mes=13)
    assert f"{ANIO}-13" in str(exc.value.detail) and "cerrado" in str(exc.value.detail)


# ─── 3. Tipos, numeraciones y comprobante manual ──────────────────────────────

async def _tipo(db, eid, codigo):
    return (await db.execute(select(ERPTipoComprobanteCat.id).where(
        ERPTipoComprobanteCat.empresa_id == eid, ERPTipoComprobanteCat.codigo == codigo))).scalar_one()


# Ids y no objetos: una ruta que falla hace rollback y expira lo cargado.
def _linea(cuenta_id, debito=0, credito=0, **extra):
    return cierre_ep.LineaManual(cuenta_id=cuenta_id, debito=debito, credito=credito, **extra)


async def _manual(db, eid, codigo, lineas, fecha=HOY, **extra):
    t = await _tipo(db, eid, codigo)
    return await cierre_ep.comprobante_manual(cierre_ep.ComprobanteManualEntrada(
        empresa_id=eid, tipo_comprobante_id=t, fecha=fecha, lineas=lineas, **extra),
        db=db, usuario=_Admin())


@pytest.mark.asyncio(loop_scope="session")
async def test_tipos_creados_por_el_usuario(db, empresa_sembrada):
    eid = empresa_sembrada.id
    lea = await cierre_ep.crear_tipo(cierre_ep.TipoEntrada(empresa_id=eid, codigo="LEA",
                                                           nombre="Leasing"), db=db, usuario=_Admin())
    gasto, caja = (await _cuenta(db, eid, "539995")).id, (await _cuenta(db, eid, "110505")).id
    comp = await _manual(db, eid, "LEA", [_linea(gasto, debito=1000), _linea(caja, credito=1000)])
    assert comp["numero"] == f"LEA-{HOY.year}-000001"
    with pytest.raises(HTTPException) as exc:
        await cierre_ep.crear_tipo(cierre_ep.TipoEntrada(empresa_id=eid, codigo="D",
                                                         nombre="Otro"), db=db, usuario=_Admin())
    assert exc.value.status_code == 409 and "ya existe" in exc.value.detail
    with pytest.raises(HTTPException) as exc:
        await cierre_ep.borrar_tipo(lea.id, db=db, usuario=_Admin())
    assert "Desactívelo" in exc.value.detail
    pv = await _tipo(db, eid, "PV")
    with pytest.raises(HTTPException) as exc:
        await cierre_ep.editar_tipo(pv, cierre_ep.TipoCambio(codigo="PRV"), db=db, usuario=_Admin())
    assert "no el código" in exc.value.detail
    await cierre_ep.editar_tipo(pv, cierre_ep.TipoCambio(activo=False), db=db, usuario=_Admin())
    manuales = {t.codigo for t in await cierre_ep.listar_tipos(eid, solo_manual=True, db=db,
                                                               usuario=_Admin())}
    assert "PV" not in manuales and "CA" not in manuales and "SI" not in manuales and "AC" in manuales
    sin_usar = await cierre_ep.crear_tipo(cierre_ep.TipoEntrada(empresa_id=eid, codigo="TMP",
                                                                nombre="Temporal"), db=db, usuario=_Admin())
    await cierre_ep.borrar_tipo(sin_usar.id, db=db, usuario=_Admin())


@pytest.mark.asyncio(loop_scope="session")
async def test_numeraciones_siguiente_y_preferida(db, empresa_sembrada):
    eid = empresa_sembrada.id
    await db.execute(text("INSERT INTO erp_consecutivos (empresa_id, prefijo, anio, ultimo) "
                          "VALUES (:e, 'AC', :a, 41) ON CONFLICT (empresa_id, prefijo, anio) DO UPDATE SET ultimo = 41"),
                     {"e": eid, "a": HOY.year})
    await db.commit()
    nums = await cierre_ep.listar_numeraciones(eid, db=db, usuario=_Admin())
    ac = next(n for n in nums if n.prefijo == "AC")
    assert ac.siguiente == 42 and ac.tipo_nombre
    with pytest.raises(HTTPException) as exc:
        await cierre_ep.editar_numeracion(ac.id, cierre_ep.NumeracionCambio(siguiente=30), db=db, usuario=_Admin())
    assert exc.value.status_code == 422 and "41" in exc.value.detail
    with pytest.raises(HTTPException) as exc:
        await cierre_ep.editar_numeracion(ac.id, cierre_ep.NumeracionCambio(prefijo="AJU"), db=db, usuario=_Admin())
    assert "ya emitió" in exc.value.detail
    await cierre_ep.editar_numeracion(ac.id, cierre_ep.NumeracionCambio(siguiente=50), db=db, usuario=_Admin())
    niif = await cierre_ep.crear_numeracion(cierre_ep.NumeracionEntrada(
        empresa_id=eid, tipo_comprobante_id=ac.tipo_comprobante_id, nombre="AJ-NIIF",
        prefijo="AJNIIF", preferida=True), db=db, usuario=_Admin())
    assert niif.preferida
    gasto, caja = (await _cuenta(db, eid, "539995")).id, (await _cuenta(db, eid, "110505")).id
    comp = await _manual(db, eid, "AC", [_linea(gasto, debito=1), _linea(caja, credito=1)])
    assert comp["numero"].startswith(f"AJNIIF-{HOY.year}-")
    viejo = next(n for n in await cierre_ep.listar_numeraciones(eid, db=db, usuario=_Admin())
                 if n.prefijo == "AC")
    assert not viejo.preferida and viejo.siguiente == 50
    config = await erp_endpoints.config_numeraciones(db=db, current_user=_Admin())
    assert any(f["prefijo"] == "AC" and f["tipo_documento"] == "Ajuste contable" for f in config)


@pytest.mark.asyncio(loop_scope="session")
async def test_comprobante_manual_y_sus_validaciones(db, empresa_sembrada):
    eid = empresa_sembrada.id
    gasto, caja = (await _cuenta(db, eid, "539995")).id, (await _cuenta(db, eid, "110505")).id
    comp = await _manual(db, eid, "AC", [_linea(gasto, debito=250000, documento="F-12",
                                                             descripcion="Útiles y papelería"),
                                                      _linea(caja, credito=250000)], observaciones="Caja menor")
    assert comp["numero"].startswith(f"AC-{HOY.year}-") and comp["estado"] == "CONTABILIZADO"
    linea = (await db.execute(select(ERPComprobanteLinea).where(
        ERPComprobanteLinea.comprobante_id == comp["id"], ERPComprobanteLinea.cuenta_id == gasto))).scalar_one()
    assert linea.referencia == "F-12" and linea.concepto == "Útiles y papelería"

    with pytest.raises(HTTPException) as exc:
        await _manual(db, eid, "AC", [_linea(gasto, debito=250000), _linea(caja, credito=240000)])
    assert "diferencia de 10000" in str(exc.value.detail)
    agrupadora = (await _cuenta(db, eid, "1105")).id
    with pytest.raises(HTTPException) as exc:
        await _manual(db, eid, "AC", [_linea(agrupadora, debito=1), _linea(caja, credito=1)])
    assert "1105" in str(exc.value.detail) and "no acepta movimientos" in str(exc.value.detail)
    with pytest.raises(HTTPException) as exc:
        await _manual(db, eid, "AC", [_linea(gasto, debito=1, credito=1), _linea(caja, credito=0)])
    assert "no los dos" in str(exc.value.detail)
    cartera = (await _cuenta(db, eid, "130505")).id
    with pytest.raises(HTTPException) as exc:
        await _manual(db, eid, "AC", [_linea(cartera, debito=1), _linea(caja, credito=1)])
    assert "130505 exige tercero" in str(exc.value.detail)
    with pytest.raises(HTTPException) as exc:
        await _manual(db, eid, "CA", [_linea(gasto, debito=1), _linea(caja, credito=1)])
    assert "asistente" in str(exc.value.detail)
    db.add(ERPPeriodo(empresa_id=eid, anio=2024, mes=2, estado="CERRADO"))
    await db.flush()
    with pytest.raises(HTTPException) as exc:
        await _manual(db, eid, "AC", [_linea(gasto, debito=1), _linea(caja, credito=1)],
                      fecha=date(2024, 2, 10))
    assert "2024-02" in str(exc.value.detail)


@pytest.mark.asyncio(loop_scope="session")
async def test_ruta_vieja_del_comprobante_manual_ignora_el_numero(db, empresa_sembrada):
    eid = empresa_sembrada.id
    gasto, caja = (await _cuenta(db, eid, "539995")).id, (await _cuenta(db, eid, "110505")).id
    comp = await erp_endpoints.crear_comprobante(erp_endpoints.ComprobanteCreate(
        numero="DIGITADO-1", tipo=TipoComprobante.AJUSTE, fecha=HOY, concepto="Ajuste", empresa_id=eid,
        lineas=[erp_endpoints.ComprobanteLineaCreate(cuenta_id=gasto, debito=10),
                erp_endpoints.ComprobanteLineaCreate(cuenta_id=caja, credito=10)]), db=db, current_user=_Admin())
    assert comp.numero.startswith(f"AC-{HOY.year}-") and comp.estado == EstadoComprobante.BORRADOR


# ─── 4. Cierre anual ──────────────────────────────────────────────────────────

@pytest.mark.asyncio(loop_scope="session")
async def test_cierre_de_un_anio_con_utilidad(db, empresa_sembrada):
    await _anio_con_utilidad(db, empresa_sembrada)
    ca = await erp_cierre.cerrar_anio(db, empresa_sembrada.id, ANIO, "prueba")
    assert ca.periodo == f"{ANIO}-13" and ca.fecha == date(ANIO, 12, 31) and ca.numero.startswith(f"CA-{ANIO}-")
    assert await _lineas_por_cuenta(db, ca.id) == {
        "413500": (Decimal("500000000"), 0), "613500": (0, Decimal("320000000")),
        "539995": (0, Decimal("110000000")), "360505": (0, Decimal("70000000"))}
    estados = (await db.execute(select(ERPPeriodo.mes, ERPPeriodo.estado).where(
        ERPPeriodo.empresa_id == empresa_sembrada.id, ERPPeriodo.anio == ANIO))).all()
    assert {m: e for m, e in estados} == {m: "CERRADO" for m in range(1, 14)}

    er = await erp_contable.estado_resultados(empresa_sembrada.id, date(ANIO, 1, 1), date(ANIO, 12, 31),
                                              db=db, usuario=_Admin())
    assert er["utilidad_operacional"] == 70_000_000
    bal = await erp_contable.balance_comprobacion(empresa_sembrada.id, date(ANIO, 12, 31), date(ANIO, 1, 1),
                                                  cierre_anual=True, db=db, usuario=_Admin())
    final = {f["codigo"]: f["saldo_final_debito"] - f["saldo_final_credito"] for f in bal["filas"]}
    assert final["413500"] == final["613500"] == final["539995"] == 0 and final["360505"] == -70_000_000
    sin = await erp_contable.balance_comprobacion(empresa_sembrada.id, date(ANIO, 12, 31), date(ANIO, 1, 1),
                                                  db=db, usuario=_Admin())
    assert {f["codigo"]: f["creditos"] for f in sin["filas"]}["413500"] == 500_000_000

    with pytest.raises(HTTPException) as exc:
        await erp_cierre.cerrar_anio(db, empresa_sembrada.id, ANIO, "prueba")
    assert "cierre vigente" in exc.value.detail
    with pytest.raises(HTTPException) as exc:
        await _asiento(db, empresa_sembrada, date(ANIO, 12, 28), [("111005", 1, 0), ("413500", 0, 1)])
    assert "cerrado" in str(exc.value.detail)
    with pytest.raises(HTTPException) as exc:
        await erp_contable.reabrir_periodo(erp_contable.CierreEntrada(
            empresa_id=empresa_sembrada.id, anio=ANIO, mes=12, motivo="Ajuste"), request=_Peticion(), db=db,
            usuario=_Admin())
    assert "reabra primero el año" in exc.value.detail


class _Peticion:
    client = None
    headers = {}


@pytest.mark.asyncio(loop_scope="session")
async def test_cierre_de_un_anio_con_perdida(db, empresa_sembrada):
    await _asiento(db, empresa_sembrada, date(2024, 4, 1), [("111005", 80_000_000, 0), ("413500", 0, 80_000_000)])
    await _asiento(db, empresa_sembrada, date(2024, 8, 1), [("539995", 95_000_000, 0), ("111005", 0, 95_000_000)])
    ca = await erp_cierre.cerrar_anio(db, empresa_sembrada.id, 2024, "prueba")
    assert (await _lineas_por_cuenta(db, ca.id))["361005"] == (Decimal("15000000"), 0)


@pytest.mark.asyncio(loop_scope="session")
async def test_borrador_en_diciembre_impide_el_cierre_sin_cambios(db, empresa_sembrada):
    await _anio_con_utilidad(db, empresa_sembrada)
    await _asiento(db, empresa_sembrada, date(ANIO, 12, 20), [("111005", 1, 0), ("413500", 0, 1)],
                   contabilizar=False)
    with pytest.raises(HTTPException) as exc:
        await erp_cierre.cerrar_anio(db, empresa_sembrada.id, ANIO, "prueba")
    assert exc.value.status_code == 409 and "diciembre: 1 comprobante(s) en borrador" in exc.value.detail["mensaje"]
    assert await erp_cierre.cierre_vigente(db, empresa_sembrada.id, ANIO) is None


@pytest.mark.asyncio(loop_scope="session")
async def test_reabrir_bloquear_y_trasladar(db, empresa_sembrada):
    await _anio_con_utilidad(db, empresa_sembrada)
    with pytest.raises(HTTPException) as exc:
        await erp_cierre.bloquear_anio(db, empresa_sembrada.id, ANIO, "prueba")
    assert "Primero hay que cerrar" in exc.value.detail
    ca = await erp_cierre.cerrar_anio(db, empresa_sembrada.id, ANIO, "prueba")
    with pytest.raises(HTTPException) as exc:
        await erp_cierre.reabrir_anio(db, empresa_sembrada.id, ANIO, " ", "prueba")
    assert exc.value.status_code == 422
    reverso = await erp_cierre.reabrir_anio(
        db, empresa_sembrada.id, ANIO, "Ajuste de provisión de cartera solicitado por revisoría", "prueba")
    await db.refresh(ca)
    assert ca.estado == EstadoComprobante.ANULADO
    assert reverso.periodo == f"{ANIO}-13" and reverso.fecha == date(ANIO, 12, 31)
    assert await erp_cierre.cierre_vigente(db, empresa_sembrada.id, ANIO) is None
    meses = dict((await db.execute(select(ERPPeriodo.mes, ERPPeriodo.estado).where(
        ERPPeriodo.empresa_id == empresa_sembrada.id, ERPPeriodo.anio == ANIO))).all())
    assert all(meses[m] == "CERRADO" for m in range(1, 13)) and meses[13] == "ABIERTO"

    await erp_cierre.cerrar_anio(db, empresa_sembrada.id, ANIO, "prueba")
    tr = await erp_cierre.trasladar_resultado(db, empresa_sembrada.id, ANIO, "prueba")
    assert tr.fecha == date(ANIO + 1, 1, 1)
    assert await _lineas_por_cuenta(db, tr.id) == {"360505": (Decimal("70000000"), 0),
                                                   "370505": (0, Decimal("70000000"))}
    with pytest.raises(HTTPException) as exc:
        await erp_cierre.trasladar_resultado(db, empresa_sembrada.id, ANIO, "prueba")
    assert "ya se trasladó" in exc.value.detail
    with pytest.raises(HTTPException) as exc:
        await erp_cierre.reabrir_anio(db, empresa_sembrada.id, ANIO, "Otra vez", "prueba")
    assert "anule primero el traslado" in exc.value.detail

    await erp_cierre.bloquear_anio(db, empresa_sembrada.id, ANIO, "prueba")
    with pytest.raises(HTTPException) as exc:
        await erp_cierre.reabrir_anio(db, empresa_sembrada.id, ANIO, "Corrección", "prueba")
    assert "bloqueado" in exc.value.detail and "período abierto" in exc.value.detail


@pytest.mark.asyncio(loop_scope="session")
async def test_rutas_de_cierre_tabla_y_permisos(db, empresa_sembrada):
    estado = await cierre_ep.estado_cierre(ANIO, empresa_sembrada.id, db=db, usuario=_Admin())
    assert [f["mes"] for f in estado["filas"]] == list(range(1, 14)) and estado["filas"][12]["nombre"] == "Año"
    assert estado["puede_cerrar"]
    sin = await _perfil(db, "PRUEBA_CIERRE_SIN", {"erp": True, "fin_contabilidad": True})
    with pytest.raises(HTTPException) as exc:
        await erp_permisos.manejar_periodos(_Usuario("CONTADOR", sin.id), db)
    assert exc.value.status_code == 403
    con = await _perfil(db, "PRUEBA_CIERRE_CON", {"erp": True, "fin_periodos": True})
    usuario = _Usuario("CONTADOR", con.id)
    with pytest.raises(HTTPException) as exc:
        await cierre_ep.bloquear(ANIO, cierre_ep.AnioEntrada(empresa_id=empresa_sembrada.id, confirmar=True),
                                 db=db, usuario=usuario)
    assert exc.value.status_code == 403


# ─── 5. Cierre por tercero ────────────────────────────────────────────────────

@pytest.mark.asyncio(loop_scope="session")
async def test_verificacion_y_reclasificacion_por_tercero(db, empresa_sembrada):
    cliente = await _tercero(db, empresa_sembrada, "900111000", "Transportes Andinos S.A.S.", es_cliente=True)
    proveedor = await _tercero(db, empresa_sembrada, "900222000", "Llantas del Norte", es_proveedor=True)
    await _asiento(db, empresa_sembrada, date(ANIO, 5, 1), [("130505", 12_000_000, 0, cliente.id),
                                                            ("413500", 0, 12_000_000)])
    await _asiento(db, empresa_sembrada, date(ANIO, 5, 2), [("130505", 500_000, 0), ("413500", 0, 500_000)])
    await _asiento(db, empresa_sembrada, date(ANIO, 5, 3), [("220505", 3_000_000, 0, proveedor.id),
                                                            ("111005", 0, 3_000_000)])
    filas = {f["codigo"]: f for f in await erp_cierre.verificar_terceros(db, empresa_sembrada.id, ANIO)}
    assert filas["130505"]["saldo_total"] == "12500000.00" and filas["130505"]["sin_tercero"] == "500000.00"
    assert [c["tercero"] for c in filas["220505"]["contrarios"]] == ["Llantas del Norte"]

    cartera = await _cuenta(db, empresa_sembrada.id, "130505")
    ac = await erp_cierre.reclasificar_tercero(db, empresa_sembrada.id, cartera.id, cliente.id, date(ANIO + 1, 1, 31),
                                               "prueba")
    assert ac.numero.startswith(f"AC-{ANIO + 1}-")
    filas = {f["codigo"]: f for f in await erp_cierre.verificar_terceros(db, empresa_sembrada.id, ANIO + 1)}
    assert filas["130505"]["sin_tercero"] == "0.00"
