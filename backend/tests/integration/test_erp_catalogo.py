"""Plan de cuentas, saldos iniciales y cuentas por defecto
(change `erp-catalogo-cuentas-y-saldos-iniciales`).

Contra PostgreSQL (`URL_PRUEBAS`), con los montajes del núcleo contable.
"""
from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.api.v1.endpoints import erp as erp_endpoints
from app.core import erp_catalogo, erp_semilla
from app.infrastructure.models.erp import (
    ERPComprobante, ERPComprobanteLinea, ERPPlanCuenta, EstadoComprobante, TipoComprobante,
)

from tests.integration.test_erp_contable import (  # noqa: F401
    ANIO, FECHA, _cuenta, db, empresa, motor,
)

asyncio_session = pytest.mark.asyncio(loop_scope="session")


class _Usuario:
    nombre = "prueba"
    username = "prueba"


async def _contar_cuentas(db, empresa_id) -> int:
    return (await db.execute(select(func.count()).select_from(ERPPlanCuenta).where(
        ERPPlanCuenta.empresa_id == empresa_id))).scalar()


# ─── 1. Catálogo PUC ──────────────────────────────────────────────────────────

@asyncio_session
async def test_precarga_completa_agrega_sin_pisar(db, empresa):
    cartera = await _cuenta(db, empresa.id, "130505")
    cartera.nombre = "Clientes nacionales (renombrada)"
    await db.flush()
    antes = await _contar_cuentas(db, empresa.id)

    r = await erp_semilla.sembrar_empresa(db, empresa.id, "completo")
    assert r["cuentas"] > 300
    ahorro = await _cuenta(db, empresa.id, "1120")
    mercancias = await _cuenta(db, empresa.id, "1435")
    assert ahorro.acepta_movimientos is False and mercancias.acepta_movimientos is False
    await db.refresh(cartera)
    assert cartera.nombre == "Clientes nacionales (renombrada)"

    despues = await _contar_cuentas(db, empresa.id)
    assert (await erp_semilla.sembrar_empresa(db, empresa.id, "completo"))["cuentas"] == 0
    assert await _contar_cuentas(db, empresa.id) == despues > antes


@asyncio_session
async def test_semilla_trae_370510_con_su_regla_y_padre(db, empresa):
    ajuste = await _cuenta(db, empresa.id, "370510")
    acumuladas = await _cuenta(db, empresa.id, "370505")
    grupo = await _cuenta(db, empresa.id, "3705")
    assert ajuste.acepta_movimientos and ajuste.cuenta_padre_id == grupo.id
    assert acumuladas.cuenta_padre_id == grupo.id


@asyncio_session
async def test_subcuenta_sin_padre_se_rechaza(db, empresa):
    with pytest.raises(HTTPException) as exc:
        await erp_endpoints.crear_cuenta(erp_endpoints.PlanCuentaCreate(
            codigo="41359505", nombre="Sin padre", empresa_id=empresa.id),
            db=db, current_user=_Usuario())
    assert "Falta la cuenta padre" in exc.value.detail


@asyncio_session
async def test_subcuenta_deduce_padre_tipo_y_naturaleza(db, empresa):
    nueva = await erp_endpoints.crear_cuenta(erp_endpoints.PlanCuentaCreate(
        codigo="51353001", nombre="Energía sede norte", empresa_id=empresa.id),
        db=db, current_user=_Usuario())
    padre = await _cuenta(db, empresa.id, "513530")
    assert nueva.cuenta_padre_id == padre.id and nueva.nivel == 8
    assert nueva.tipo.value == "EGRESO" and nueva.naturaleza.value == "DEBITO"


@asyncio_session
async def test_agrupar_una_cuenta_con_movimientos_se_rechaza(db, empresa):
    caja = await _cuenta(db, empresa.id, "110505")
    banco = await _cuenta(db, empresa.id, "111005")
    comp = ERPComprobante(empresa_id=empresa.id, numero="X-1", tipo=TipoComprobante.DIARIO,
                          fecha=FECHA, concepto="mov", estado=EstadoComprobante.CONTABILIZADO,
                          total_debito=1, total_credito=1)
    db.add(comp)
    await db.flush()
    db.add_all([ERPComprobanteLinea(comprobante_id=comp.id, cuenta_id=caja.id, debito=1, credito=0),
                ERPComprobanteLinea(comprobante_id=comp.id, cuenta_id=banco.id, debito=0, credito=1)])
    await db.flush()
    with pytest.raises(HTTPException) as exc:
        await erp_endpoints.editar_cuenta(caja.id, erp_endpoints.PlanCuentaUpdate(
            acepta_movimientos=False), db=db, current_user=_Usuario())
    assert "tiene movimientos" in exc.value.detail


# ─── 2. Importación y exportación ─────────────────────────────────────────────

def _filas(*pares):
    return [{"codigo": c, "nombre": n} for c, n in pares]


@asyncio_session
async def test_vista_previa_con_errores_no_escribe(db, empresa):
    filas = [{"codigo": f"5145{i:02d}", "nombre": f"Mantenimiento {i}"} for i in range(1, 100)]
    filas += [{"codigo": "5160" + f"{i:02d}", "nombre": f"Depreciación {i}"} for i in range(10, 99)]
    filas += [{"codigo": "4135" + f"{i:02d}", "nombre": f"Ventas {i}"} for i in range(10, 99)]
    filas += [{"codigo": "5145", "nombre": "MANTENIMIENTO Y REPARACIONES"}]
    filas = filas[:300]
    filas[39] = {"codigo": "13A505", "nombre": "Mala"}           # fila 41 del archivo
    filas[75] = {"codigo": "110505", "nombre": "Caja general"}   # fila 77
    filas[76] = {"codigo": "110505", "nombre": "Caja general"}   # repite (fila 78)
    antes = await _contar_cuentas(db, empresa.id)

    previa = await erp_catalogo.previa_importacion(db, empresa.id, filas)
    con_error = {r["fila"]: r["errores"] for r in previa["filas"] if r["errores"]}
    assert set(con_error) == {41, 78}
    assert "inválido" in con_error[41][0] and "Repite la cuenta 110505" in con_error[78][0]
    assert await _contar_cuentas(db, empresa.id) == antes

    aplicado = await erp_catalogo.aplicar_importacion(db, empresa.id, filas)
    assert aplicado["aplicado"] is False and aplicado["errores"] == 2
    assert await _contar_cuentas(db, empresa.id) == antes


@asyncio_session
async def test_padre_en_el_mismo_archivo(db, empresa):
    r = await erp_catalogo.aplicar_importacion(db, empresa.id, _filas(
        ("519530", "Útiles, papelería y fotocopias"), ("5195", "DIVERSOS")))
    assert r["aplicado"] and r["crear"] == 2
    grupo = await _cuenta(db, empresa.id, "5195")
    hija = await _cuenta(db, empresa.id, "519530")
    assert hija.cuenta_padre_id == grupo.id
    assert grupo.acepta_movimientos is False and hija.acepta_movimientos is True


@asyncio_session
async def test_ida_y_vuelta_queda_sin_cambio(db, empresa):
    contenido = await erp_catalogo.exportar_catalogo(db, empresa.id)
    filas = erp_catalogo.leer_archivo("plan.xlsx", contenido)
    assert len(filas) == await _contar_cuentas(db, empresa.id)
    previa = await erp_catalogo.previa_importacion(db, empresa.id, filas)
    assert previa["errores"] == 0
    assert previa["sin_cambio"] == len(filas) and previa["crear"] == previa["actualizar"] == 0


# ─── 3. Saldos iniciales ──────────────────────────────────────────────────────

CORTE = date(ANIO, 12, 31)


async def _terceros(db, empresa_id, *nits):
    from app.infrastructure.models.erp_nucleo import ERPTercero
    ts = []
    for nit in nits:
        t = ERPTercero(empresa_id=empresa_id, tipo_identificacion="NIT",
                       numero_identificacion=nit, razon_social=f"Tercero {nit}")
        db.add(t)
        ts.append(t)
    await db.flush()
    return ts


async def _carga_basica(db, empresa_id, capital="60000000"):
    c1, c2, c3, p1, p2 = await _terceros(db, empresa_id, "900000001", "900000002",
                                         "900000003", "800000001", "800000002")
    return [
        {"cuenta_codigo": "111005", "debito": "50000000"},
        {"cuenta_codigo": "130505", "tercero_identificacion": c1.numero_identificacion, "debito": "10000000"},
        {"cuenta_codigo": "130505", "tercero_identificacion": c2.numero_identificacion, "debito": "10000000"},
        {"cuenta_codigo": "130505", "tercero_identificacion": c3.numero_identificacion, "debito": "10000000"},
        {"cuenta_codigo": "220505", "tercero_identificacion": p1.numero_identificacion, "credito": "12000000"},
        {"cuenta_codigo": "220505", "tercero_identificacion": p2.numero_identificacion, "credito": "8000000"},
        {"cuenta_codigo": "310505", "credito": capital},
    ]


async def _saldo_inicial(db, empresa_id, codigo):
    from app.api.v1.endpoints import erp_contable as rep
    balance = await rep.balance_comprobacion(
        empresa_id=empresa_id, hasta=date(ANIO + 1, 1, 31), desde=date(ANIO + 1, 1, 1),
        centro_costo_id=None, solo_con_movimiento=False, db=db, usuario=None)
    fila = next(f for f in balance["filas"] if f["codigo"] == codigo)
    return fila["saldo_inicial_debito"] - fila["saldo_inicial_credito"]


@asyncio_session
async def test_carga_que_cuadra(db, empresa):
    lineas = await _carga_basica(db, empresa.id)
    r = await erp_catalogo.aplicar_saldos(db, empresa.id, CORTE, lineas, "prueba")
    assert r["aplicado"] and r["total_debito"] == r["total_credito"] == 80000000.0
    comp = await db.get(ERPComprobante, r["comprobante_id"])
    assert comp.tipo == TipoComprobante.APERTURA and comp.referencia == f"SI-{CORTE.isoformat()}"
    await db.commit()
    assert await _saldo_inicial(db, empresa.id, "111005") == 50000000.0
    assert await _saldo_inicial(db, empresa.id, "130505") == 30000000.0
    assert await _saldo_inicial(db, empresa.id, "310505") == -60000000.0


@asyncio_session
async def test_cartera_sin_tercero_en_la_carga(db, empresa):
    previa = await erp_catalogo.previa_saldos(db, empresa.id, CORTE, [
        {"cuenta_codigo": "130505", "debito": "1000"},
        {"cuenta_codigo": "310505", "credito": "1000"}])
    assert previa["errores"] == 1
    assert previa["lineas"][0]["errores"] == ["La cuenta 130505 exige tercero."]
    r = await erp_catalogo.aplicar_saldos(db, empresa.id, CORTE, [
        {"cuenta_codigo": "130505", "debito": "1000"},
        {"cuenta_codigo": "310505", "credito": "1000"}], "prueba")
    assert r["aplicado"] is False


@asyncio_session
async def test_carga_descuadrada_va_al_ajuste(db, empresa):
    lineas = await _carga_basica(db, empresa.id, capital="59500000")
    previa = await erp_catalogo.previa_saldos(db, empresa.id, CORTE, lineas)
    assert previa["diferencia"] == 500000.0 and previa["errores"] == 0
    assert "500,000.00" in previa["advertencias"][0]
    r = await erp_catalogo.aplicar_saldos(db, empresa.id, CORTE, lineas, "prueba")
    ajuste = await _cuenta(db, empresa.id, "370510")
    linea = (await db.execute(select(ERPComprobanteLinea).where(
        ERPComprobanteLinea.comprobante_id == r["comprobante_id"],
        ERPComprobanteLinea.cuenta_id == ajuste.id))).scalar_one()
    assert linea.credito == Decimal("500000.00") and linea.debito == 0


@asyncio_session
async def test_el_periodo_de_corte_queda_cerrado(db, empresa):
    from app.core import erp_motor
    from tests.integration.test_erp_contable import _venta
    await erp_catalogo.aplicar_saldos(db, empresa.id, CORTE, await _carga_basica(db, empresa.id), "prueba")
    with pytest.raises(erp_motor.ErrorContable) as exc:
        await _venta(db, empresa, fecha=date(ANIO, 12, 20))
    assert f"{ANIO}-12" in exc.value.mensaje and "cerrado" in exc.value.mensaje


@asyncio_session
async def test_recarga_sin_movimientos_posteriores(db, empresa):
    from app.core import erp_motor
    lineas = await _carga_basica(db, empresa.id)
    primera = await erp_catalogo.aplicar_saldos(db, empresa.id, CORTE, lineas, "prueba")
    lineas[0]["debito"] = "51000000"
    lineas[-1]["credito"] = "61000000"
    segunda = await erp_catalogo.aplicar_saldos(db, empresa.id, CORTE, lineas, "prueba")
    vieja = await db.get(ERPComprobante, primera["comprobante_id"])
    assert vieja.estado == EstadoComprobante.ANULADO
    assert segunda["comprobante_id"] != primera["comprobante_id"]
    periodo = await erp_motor.periodo_de(db, empresa.id, CORTE)
    assert periodo.estado == "CERRADO"
    await db.commit()
    assert await _saldo_inicial(db, empresa.id, "111005") == 51000000.0


@asyncio_session
async def test_recarga_con_movimientos_posteriores_se_rechaza(db, empresa):
    from app.core import erp_motor
    from tests.integration.test_erp_contable import _venta
    lineas = await _carga_basica(db, empresa.id)
    await erp_catalogo.aplicar_saldos(db, empresa.id, CORTE, lineas, "prueba")
    await _venta(db, empresa, fecha=date(ANIO + 1, 1, 5))
    with pytest.raises(erp_motor.ErrorContable) as exc:
        await erp_catalogo.aplicar_saldos(db, empresa.id, CORTE, lineas, "prueba")
    assert "comprobante de ajuste" in exc.value.mensaje


# ─── 4. Jerarquía de cuentas ──────────────────────────────────────────────────

async def _subcuenta(db, empresa_id, codigo, nombre):
    return await erp_endpoints.crear_cuenta(erp_endpoints.PlanCuentaCreate(
        codigo=codigo, nombre=nombre, empresa_id=empresa_id), db=db, current_user=_Usuario())


async def _exito(db, empresa_id, cuenta_cxc_id=None):
    from app.infrastructure.models.erp_nucleo import ERPTercero
    t = ERPTercero(empresa_id=empresa_id, tipo_identificacion="NIT",
                   numero_identificacion="890900608", razon_social="Grupo Éxito",
                   cuenta_cxc_id=cuenta_cxc_id)
    db.add(t)
    await db.flush()
    return t


async def _factura(db, empresa, tercero_id, fecha, item_ref=None):
    from app.core import erp_motor
    from app.core.erp_motor import Linea
    return await erp_motor.asentar(
        db, empresa_id=empresa.id, evento="VENTA_FACTURA", tipo=TipoComprobante.DIARIO,
        fecha=fecha, concepto="Factura", usuario="prueba",
        lineas=[Linea("cartera", debito="1190000", tercero_id=tercero_id),
                Linea("ingreso", credito="1000000", tercero_id=tercero_id, item_ref=item_ref),
                Linea("iva_generado", credito="190000", tercero_id=tercero_id)])


async def _linea(db, comp_id, papel):
    return (await db.execute(select(ERPComprobanteLinea).where(
        ERPComprobanteLinea.comprobante_id == comp_id,
        ERPComprobanteLinea.papel == papel))).scalar_one()


@asyncio_session
async def test_cliente_con_cartera_propia_segun_vigencia(db, empresa):
    propia = await _subcuenta(db, empresa.id, "130510", "Clientes grandes superficies")
    exito = await _exito(db, empresa.id, propia.id)
    empresa.jerarquia_cuentas_desde = date(ANIO, 6, 1)
    await db.flush()
    general = await _cuenta(db, empresa.id, "130505")

    despues = await _factura(db, empresa, exito.id, date(ANIO, 6, 15))
    cartera = await _linea(db, despues.id, "cartera")
    assert cartera.cuenta_id == propia.id and cartera.cuenta_origen == "TERCERO"
    assert despues.evento == "VENTA_FACTURA" and cartera.cuenta_fija is False

    db.info.pop("erp_jerarquia", None)
    antes = await _factura(db, empresa, exito.id, date(ANIO, 5, 20))
    assert (await _linea(db, antes.id, "cartera")).cuenta_id == general.id



@asyncio_session
async def test_consumidor_final_usa_la_cuenta_propia_del_generico(db, empresa):
    """El genérico se asigna después de resolver la cuenta: si tiene CxC
    propia, la línea vuelve a resolverse con ella, igual que al recontabilizar."""
    from app.core import erp_motor
    from app.core.erp_motor import Linea
    from app.infrastructure.models.erp_nucleo import ERPTercero
    propia = await _subcuenta(db, empresa.id, "130515", "Clientes de mostrador")
    generico = await db.get(ERPTercero, await erp_motor.tercero_generico(db, empresa.id))
    generico.cuenta_cxc_id = propia.id
    empresa.jerarquia_cuentas_desde = date(ANIO, 1, 1)
    await db.flush()
    comp = await erp_motor.asentar(
        db, empresa_id=empresa.id, evento="VENTA_FACTURA", tipo=TipoComprobante.DIARIO,
        fecha=FECHA, concepto="Venta de mostrador", usuario="prueba", permitir_generico=True,
        lineas=[Linea("cartera", debito="119000"), Linea("ingreso", credito="100000"),
                Linea("iva_generado", credito="19000")])
    cartera = await _linea(db, comp.id, "cartera")
    assert cartera.tercero_id == generico.id
    assert cartera.cuenta_id == propia.id and cartera.cuenta_origen == "TERCERO"


@asyncio_session
async def test_sin_vigencia_manda_la_regla(db, empresa):
    propia = await _subcuenta(db, empresa.id, "130510", "Clientes grandes superficies")
    exito = await _exito(db, empresa.id, propia.id)
    comp = await _factura(db, empresa, exito.id, FECHA)
    cartera = await _linea(db, comp.id, "cartera")
    assert cartera.cuenta_id == (await _cuenta(db, empresa.id, "130505")).id
    assert cartera.cuenta_origen == "REGLA"


@asyncio_session
async def test_item_con_ingreso_propio(db, empresa):
    from app.infrastructure.models.erp_nucleo import ERPCuentaItem
    transporte = await _subcuenta(db, empresa.id, "415505", "Servicio de transporte de carga")
    db.add(ERPCuentaItem(empresa_id=empresa.id, modulo="ERP", referencia="SERV-TRANSP",
                         cuenta_ingreso_id=transporte.id))
    empresa.jerarquia_cuentas_desde = date(ANIO, 1, 1)
    await db.flush()
    cli = await _exito(db, empresa.id)
    con = await _factura(db, empresa, cli.id, FECHA, item_ref="ERP:SERV-TRANSP")
    ingreso = await _linea(db, con.id, "ingreso")
    assert ingreso.cuenta_id == transporte.id and ingreso.cuenta_origen == "ITEM"
    assert ingreso.item_ref == "ERP:SERV-TRANSP"
    sin = await _factura(db, empresa, cli.id, FECHA, item_ref="ERP:OTRA")
    assert (await _linea(db, sin.id, "ingreso")).cuenta_origen == "REGLA"


@asyncio_session
async def test_item_del_wms(db, empresa):
    from app.core import erp_motor
    from app.core.erp_motor import Linea
    from app.infrastructure.models.erp_nucleo import ERPCuentaItem
    llantas = await _subcuenta(db, empresa.id, "143510", "Llantas")
    costo_llantas = await _subcuenta(db, empresa.id, "613505", "Costo de llantas")
    db.add(ERPCuentaItem(empresa_id=empresa.id, modulo="WMS", referencia="LLANTA-295",
                         cuenta_inventario_id=llantas.id, cuenta_costo_id=costo_llantas.id))
    empresa.jerarquia_cuentas_desde = date(ANIO, 1, 1)
    await db.flush()
    comp = await erp_motor.asentar(
        db, empresa_id=empresa.id, evento="INVENTARIO_SALIDA", tipo=TipoComprobante.DIARIO,
        fecha=FECHA, concepto="Costo del despacho", usuario="prueba",
        lineas=[Linea("costo_venta", debito="800000", item_ref="WMS:LLANTA-295"),
                Linea("inventario", credito="800000", item_ref="WMS:LLANTA-295")])
    assert (await _linea(db, comp.id, "costo_venta")).cuenta_id == costo_llantas.id
    assert (await _linea(db, comp.id, "inventario")).cuenta_id == llantas.id


@asyncio_session
async def test_cuenta_propia_agrupadora_se_rechaza(db, empresa):
    from app.api.v1.endpoints import erp_contable as rep
    agrupadora = await _cuenta(db, empresa.id, "1305")
    ingreso = await _cuenta(db, empresa.id, "413500")
    with pytest.raises(HTTPException) as exc:
        await rep._validar_cuentas_propias(db, empresa.id, agrupadora.id, None)
    assert "agrupadora" in exc.value.detail
    with pytest.raises(HTTPException) as exc:
        await rep._validar_cuentas_propias(db, empresa.id, ingreso.id, None)
    assert "debe ser de activo" in exc.value.detail


def test_el_motor_no_conoce_el_wms():
    import pathlib
    import re
    fuente = pathlib.Path(__file__).resolve().parents[2] / "app" / "core" / "erp_motor.py"
    assert not re.search(r"\bimport\b.*\bwms", fuente.read_text(encoding="utf-8"), re.I)


# ─── 5. Recontabilizar ────────────────────────────────────────────────────────

@asyncio_session
async def test_recontabilizar_solo_periodos_abiertos(db, empresa):
    from app.core import erp_motor
    from app.infrastructure.models.erp_nucleo import ERPPeriodo
    exito = await _exito(db, empresa.id)
    empresa.jerarquia_cuentas_desde = date(ANIO, 1, 1)
    await db.flush()
    octubre = await _factura(db, empresa, exito.id, date(ANIO, 10, 10))
    noviembre = await _factura(db, empresa, exito.id, date(ANIO, 11, 10))
    general = await _cuenta(db, empresa.id, "130505")
    assert (await _linea(db, noviembre.id, "cartera")).cuenta_id == general.id

    propia = await _subcuenta(db, empresa.id, "130510", "Clientes grandes superficies")
    exito.cuenta_cxc_id = propia.id
    periodo = await erp_motor.periodo_de(db, empresa.id, date(ANIO, 10, 10))
    periodo.estado = "CERRADO"
    await db.flush()

    previa = await erp_motor.recontabilizar(db, empresa.id, date(ANIO, 10, 1),
                                            aplicar=False, usuario="prueba")
    assert [(c["numero"], c["papel"], c["cuenta_anterior"], c["cuenta_nueva"])
            for c in previa["cambios"]] == [(noviembre.numero, "cartera", "130505", "130510")]
    assert previa["periodos_omitidos"] == [f"{ANIO}-10"]
    assert (await _linea(db, noviembre.id, "cartera")).cuenta_id == general.id

    r = await erp_motor.recontabilizar(db, empresa.id, date(ANIO, 10, 1),
                                       aplicar=True, usuario="prueba")
    assert r["comprobantes_cambiados"] == 1
    nov = await _linea(db, noviembre.id, "cartera")
    await db.refresh(nov)
    assert nov.cuenta_id == propia.id and nov.cuenta_origen == "TERCERO"
    assert (await _linea(db, octubre.id, "cartera")).cuenta_id == general.id
    await db.refresh(noviembre)
    assert noviembre.total_debito == noviembre.total_credito == Decimal("1190000.00")
    from app.infrastructure.models.erp import ERPAuditoria
    auditados = (await db.execute(select(func.count()).select_from(ERPAuditoria).where(
        ERPAuditoria.accion == "RECONTABILIZAR"))).scalar()
    assert auditados == 1


@asyncio_session
async def test_recontabilizar_no_toca_cuentas_fijas(db, empresa):
    from app.core import erp_motor
    from app.core.erp_motor import Linea
    otros = await _cuenta(db, empresa.id, "421005")
    caja = await _cuenta(db, empresa.id, "110505")
    comp = await erp_motor.asentar(
        db, empresa_id=empresa.id, evento="OTRO_INGRESO", tipo=TipoComprobante.INGRESO,
        fecha=FECHA, concepto="Otro ingreso", usuario="prueba",
        lineas=[Linea("caja", debito="50000", cuenta_id=caja.id),
                Linea("contrapartida", credito="50000", cuenta_id=otros.id)])
    linea = await _linea(db, comp.id, "contrapartida")
    assert linea.cuenta_fija is True and linea.cuenta_origen == "EXPLICITA"
    r = await erp_motor.recontabilizar(db, empresa.id, date(ANIO, 1, 1),
                                       aplicar=True, usuario="prueba")
    assert all(c["comprobante_id"] != comp.id for c in r["cambios"])
