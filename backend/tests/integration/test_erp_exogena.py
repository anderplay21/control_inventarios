"""Pruebas de información exógena y certificados de retención.

Corren contra un PostgreSQL de verdad (`URL_PRUEBAS`, base DESECHABLE), con
el montaje de `test_erp_ventas.py`. El XML se prueba con una plantilla y un XSD
de prueba: la estructura real de cada formato se carga por año desde la
especificación técnica de la DIAN.
"""
import io
import zipfile
from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.api.v1.endpoints import erp_exogena as rutas
from app.core import erp_certificados, erp_exogena
from app.infrastructure.models.erp_nucleo import ERPReglaImpuesto, ERPTercero
from app.infrastructure.models.erp_reportes import ERPCertificadoEnvio

from tests.integration.test_erp_fiscal import _asiento
from tests.integration.test_erp_ventas import (  # noqa: F401
    _Admin, _cuenta, db, empresa, empresa_sembrada, migracion_en_pruebas, motor,
)

XSD = """<?xml version="1.0" encoding="UTF-8"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:element name="mas"><xs:complexType><xs:sequence>
    <xs:element name="Cab"><xs:complexType><xs:sequence>
      <xs:element name="Ano" type="xs:int"/><xs:element name="NumEnvio" type="xs:int"/>
      <xs:element name="CantReg" type="xs:int"/>
    </xs:sequence></xs:complexType></xs:element>
    <xs:element name="pagos" maxOccurs="unbounded"><xs:complexType>
      <xs:attribute name="cpt" type="xs:int" use="required"/>
      <xs:attribute name="nid" type="xs:string" use="required"/>
      <xs:attribute name="pago" type="xs:long" use="required"/>
      <xs:attribute name="ret" type="xs:long"/>
    </xs:complexType></xs:element>
  </xs:sequence></xs:complexType></xs:element>
</xs:schema>"""
PLANTILLA = {"raiz": "mas", "cabecera": {"Ano": "{anio}", "NumEnvio": "{numero_envio}", "CantReg": "{cantidad}"},
             "elemento": "pagos",
             "atributos": {"cpt": "concepto", "nid": "nid", "pago": "col:pago_deducible", "ret": "col:retfue_practicada"}}


@pytest.fixture(autouse=True)
def _sin_expirar(db):
    db.sync_session.expire_on_commit = False
    yield


async def _tercero(db, eid, nid, nombre, natural=False, **extra):
    datos = dict(empresa_id=eid, tipo_identificacion="CC" if natural else "NIT", numero_identificacion=nid,
                 razon_social=nombre, es_persona_natural=natural, direccion="Calle 1 # 2-3",
                 codigo_departamento="11", codigo_municipio="11001", pais="Colombia",
                 email=f"{nid}@ejemplo.com")
    if not natural:
        datos["digito_verificacion"] = erp_exogena.digito_verificacion(nid)
    datos.update(extra)
    t = ERPTercero(**datos)
    db.add(t)
    await db.flush()
    return t.id


async def _concepto(db, eid, formato, concepto, columna, prefijos, fuente, anio=2026):
    return await rutas.crear_concepto(rutas.ConceptoEntrada(
        empresa_id=eid, anio=anio, formato=formato, concepto=concepto, columna=columna, prefijos=prefijos,
        fuente=fuente), db=db, usuario=_Admin())


async def _honorarios_abc(db, eid):
    abc = await _tercero(db, eid, "900373115", "Consultores ABC S.A.S.")
    await _asiento(db, eid, date(2026, 3, 10), "COMPRA_FACTURA", [
        ("511025", 24_000_000, 0), ("236515", 0, 2_640_000, {"base": 24_000_000}),
        ("220505", 0, 21_360_000)], tercero_id=abc)
    await _concepto(db, eid, "1001", "5002", "pago_deducible", ["5110"], "DEBITOS")
    await _concepto(db, eid, "1001", "5002", "retfue_practicada", ["236515"], "CREDITOS")
    return abc


async def _formato(db, eid, codigo, anio=2026):
    return await erp_exogena.formato_de(db, eid, codigo, anio)


# ─── 7.1 Configuración ────────────────────────────────────────────────────────

@pytest.mark.asyncio(loop_scope="session")
async def test_formatos_del_anio_y_digito_de_verificacion(db, empresa_sembrada):
    eid = empresa_sembrada.id
    formatos = await rutas.listar_formatos(2026, eid, db=db, usuario=_Admin())
    assert [f.formato for f in formatos] == ["1001", "1003", "1005", "1006", "1007", "1008", "1009", "2276"]
    assert formatos[0].plantilla is None and formatos[0].conceptos == 0
    assert erp_exogena.digito_verificacion("900373115") == "3"
    assert erp_exogena.digito_verificacion("800197268") == "4"
    with pytest.raises(HTTPException) as exc:
        await _concepto(db, eid, "1001", "5002", "no_existe", ["5110"], "DEBITOS")
    assert exc.value.status_code == 422


@pytest.mark.asyncio(loop_scope="session")
async def test_honorarios_y_retencion_en_el_1001(db, empresa_sembrada):
    eid = empresa_sembrada.id
    abc = await _honorarios_abc(db, eid)
    datos = await erp_exogena.generar(db, eid, "1001", 2026)
    fila = next(x for x in datos["filas"] if x["tercero_id"] == abc)
    assert fila["concepto"] == "5002" and fila["tdoc"] == "31" and fila["raz"] == "Consultores ABC S.A.S."
    assert fila["valores"]["pago_deducible"] == Decimal("24000000")
    assert fila["valores"]["retfue_practicada"] == Decimal("2640000")
    assert fila["errores"] == [] and datos["puede_xml"]


@pytest.mark.asyncio(loop_scope="session")
async def test_copiar_al_anio_siguiente(db, empresa_sembrada):
    eid = empresa_sembrada.id
    await _honorarios_abc(db, eid)
    f = await _formato(db, eid, "1001")
    await rutas.editar_formato(f.id, rutas.FormatoCambio(tope_cuantia_menor=100_000, version=10), db=db,
                               usuario=_Admin())
    r = await rutas.copiar(rutas.Copia(empresa_id=eid, desde_anio=2026, hacia_anio=2027), db=db, usuario=_Admin())
    assert r == {"formatos": 1, "conceptos": 2}
    f27 = await _formato(db, eid, "1001", 2027)
    assert f27.tope_cuantia_menor == 100_000 and f27.version == 10
    c27 = await erp_exogena.conceptos(db, eid, "1001", 2027)
    assert sorted((c.concepto, c.columna, tuple(c.prefijos)) for c in c27) == [
        ("5002", "pago_deducible", ("5110",)), ("5002", "retfue_practicada", ("236515",))]
    await rutas.editar_concepto(c27[0].id, rutas.ConceptoCambio(prefijos=["5111"]), db=db, usuario=_Admin())
    c26 = await erp_exogena.conceptos(db, eid, "1001", 2026)
    assert all(c.prefijos != ["5111"] for c in c26)


# ─── 7.2 Generación y cuantías menores ────────────────────────────────────────

@pytest.mark.asyncio(loop_scope="session")
async def test_pago_pequeno_va_a_cuantias_menores(db, empresa_sembrada):
    eid = empresa_sembrada.id
    f = await _formato(db, eid, "1001")
    f.tope_cuantia_menor = 100_000
    chico = await _tercero(db, eid, "860000123", "Servicios Pequeños SAS")
    otro = await _tercero(db, eid, "830000456", "Servicios Grandes SAS")
    await _asiento(db, eid, date(2026, 5, 2), "COMPRA_FACTURA", [
        ("513595", 80_000, 0), ("220505", 0, 80_000)], tercero_id=chico)
    await _asiento(db, eid, date(2026, 5, 3), "COMPRA_FACTURA", [
        ("513595", 500_000, 0), ("220505", 0, 500_000)], tercero_id=otro)
    await _concepto(db, eid, "1001", "5004", "pago_deducible", ["5135"], "DEBITOS")
    datos = await erp_exogena.generar(db, eid, "1001", 2026)
    assert all(x["tercero_id"] != chico for x in datos["filas"])
    menores = next(x for x in datos["filas"] if x["nid"] == "222222222")
    assert menores["concepto"] == "5004" and menores["raz"] == "CUANTIAS MENORES"
    assert menores["valores"]["pago_deducible"] == Decimal("80000")
    assert next(x for x in datos["filas"] if x["tercero_id"] == otro)["valores"]["pago_deducible"] == 500_000


# ─── 7.3 Validaciones ─────────────────────────────────────────────────────────

@pytest.mark.asyncio(loop_scope="session")
async def test_persona_natural_sin_apellido_bloquea_el_xml(db, empresa_sembrada):
    eid = empresa_sembrada.id
    pn = await _tercero(db, eid, "79555666", "Juan Pérez", natural=True, primer_nombre=None, primer_apellido=None)
    await _asiento(db, eid, date(2026, 6, 1), "COMPRA_FACTURA", [
        ("511025", 3_000_000, 0), ("220505", 0, 3_000_000)], tercero_id=pn)
    await _concepto(db, eid, "1001", "5002", "pago_deducible", ["5110"], "DEBITOS")
    f = await _formato(db, eid, "1001")
    f.plantilla, f.version = PLANTILLA, 10
    datos = await erp_exogena.generar(db, eid, "1001", 2026)
    fila = next(x for x in datos["filas"] if x["tercero_id"] == pn)
    assert "falta primer apellido" in fila["errores"] and fila["tdoc"] == "13"
    assert fila["nombre"] == "Juan Pérez"      # sin nombres ni apellidos, se muestra la razón social
    assert datos["puede_xml"] is False
    with pytest.raises(erp_exogena.ErrorExogena):
        await erp_exogena.generar_xml(db, eid, "1001", 2026, "prueba")
    # El Excel sí sale, con la columna de errores.
    x = await rutas.generar("1001", eid, 2026, formato="xlsx", db=db, usuario=_Admin())
    assert x.body.startswith(b"PK")


@pytest.mark.asyncio(loop_scope="session")
async def test_movimiento_sin_tercero(db, empresa_sembrada):
    eid = empresa_sembrada.id
    comp = await _asiento(db, eid, date(2026, 2, 1), "MANUAL", [("511025", 1_200_000, 0), ("111005", 0, 1_200_000)])
    # Un comprobante de otro año en la misma cuenta no se lista en el error de 2026.
    viejo = await _asiento(db, eid, date(2025, 3, 1), "MANUAL", [("511025", 50_000, 0), ("111005", 0, 50_000)])
    await _concepto(db, eid, "1001", "5002", "pago_deducible", ["5110"], "DEBITOS")
    datos = await erp_exogena.generar(db, eid, "1001", 2026)
    error = datos["errores"][0]
    assert "movimiento sin tercero en la cuenta 5110" in error["mensaje"]
    assert error["valor"] == Decimal("1200000") and comp.numero in error["comprobantes"]
    assert viejo.numero not in error["comprobantes"]
    assert datos["puede_xml"] is False


# ─── 7.4 XML ──────────────────────────────────────────────────────────────────

@pytest.mark.asyncio(loop_scope="session")
async def test_segundo_envio_y_validacion_xsd(db, empresa_sembrada):
    eid = empresa_sembrada.id
    await _honorarios_abc(db, eid)
    fid = (await _formato(db, eid, "1001")).id
    await db.commit()               # la ruta hace rollback al fallar
    with pytest.raises(HTTPException) as exc:
        await rutas.generar_xml("1001", rutas.EnvioEntrada(empresa_id=eid, anio=2026), db=db, usuario=_Admin())
    assert "plantilla" in exc.value.detail
    await rutas.editar_formato(fid, rutas.FormatoCambio(plantilla=PLANTILLA, xsd=XSD, version=10), db=db,
                               usuario=_Admin())
    e1 = await rutas.generar_xml("1001", rutas.EnvioEntrada(empresa_id=eid, anio=2026), db=db, usuario=_Admin())
    e2 = await rutas.generar_xml("1001", rutas.EnvioEntrada(empresa_id=eid, anio=2026), db=db, usuario=_Admin())
    assert (e1.numero_envio, e2.numero_envio) == (1, 2)
    assert e2.nombre_archivo == "Dmuisca_010100110202600000002.xml"
    assert e1.valor_total == 26_640_000 and e1.cantidad == 1
    historial = await rutas.listar_envios(eid, 2026, db=db, usuario=_Admin())
    assert [x.numero_envio for x in historial] == [2, 1]
    archivo = await rutas.descargar_envio(e1.id, db=db, usuario=_Admin())
    assert b'pago="24000000"' in archivo.body and b"<NumEnvio>1</NumEnvio>" in archivo.body
    # Un atributo que el XSD no admite: el XML no se guarda.
    await rutas.editar_formato(fid, rutas.FormatoCambio(plantilla={**PLANTILLA, "atributos": {
        **PLANTILLA["atributos"], "dv": "dv"}}), db=db, usuario=_Admin())
    with pytest.raises(HTTPException) as exc:
        await rutas.generar_xml("1001", rutas.EnvioEntrada(empresa_id=eid, anio=2026), db=db, usuario=_Admin())
    assert "XSD" in exc.value.detail
    with pytest.raises(HTTPException):
        await rutas.editar_formato(fid, rutas.FormatoCambio(plantilla={"elemento": "x", "atributos": {"a": "otro"}}),
                                   db=db, usuario=_Admin())


# ─── 7.5 2276 sin nómina ──────────────────────────────────────────────────────

@pytest.mark.asyncio(loop_scope="session")
async def test_2276_desde_la_contabilidad_con_advertencia(db, empresa_sembrada):
    eid = empresa_sembrada.id
    emp = await _tercero(db, eid, "52111222", "Ana Pérez", natural=True, primer_nombre="Ana",
                         primer_apellido="Pérez", es_empleado=True)
    contratista = await _tercero(db, eid, "80111222", "Luis Gómez", natural=True, primer_nombre="Luis",
                                 primer_apellido="Gómez")
    await _asiento(db, eid, date(2026, 1, 31), "MANUAL", [("510506", 3_000_000, 0), ("250505", 0, 3_000_000)],
                   tercero_id=emp)
    await _asiento(db, eid, date(2026, 1, 31), "MANUAL", [("510506", 1_000_000, 0), ("250505", 0, 1_000_000)],
                   tercero_id=contratista)
    datos = await erp_exogena.generar(db, eid, "2276", 2026)
    assert any("nómina" in a for a in datos["advertencias"])
    assert [(x["tercero_id"], x["valores"]["salarios"]) for x in datos["filas"]] == [(emp, Decimal("3000000"))]


# ─── 7.6 Certificados ─────────────────────────────────────────────────────────

async def _regla(db, eid, concepto, impuesto="RETEFUENTE"):
    return (await db.execute(select(ERPReglaImpuesto).where(
        ERPReglaImpuesto.empresa_id == eid, ERPReglaImpuesto.impuesto == impuesto,
        ERPReglaImpuesto.concepto == concepto))).scalars().first()


@pytest.mark.asyncio(loop_scope="session")
async def test_certificado_anual_de_retencion_en_la_fuente(db, empresa_sembrada):
    eid = empresa_sembrada.id
    abc = await _tercero(db, eid, "900373115", "Consultores ABC S.A.S.")
    hon, com = await _regla(db, eid, "Honorarios"), await _regla(db, eid, "Compras generales")
    await _asiento(db, eid, date(2026, 3, 10), "COMPRA_FACTURA", [
        ("511025", 24_000_000, 0), ("236515", 0, 2_640_000, {"base": 24_000_000, "retencion_id": hon.id}),
        ("220505", 0, 21_360_000)], tercero_id=abc)
    await _asiento(db, eid, date(2026, 8, 10), "COMPRA_FACTURA", [
        ("143505", 3_000_000, 0), ("236540", 0, 75_000, {"base": 3_000_000, "retencion_id": com.id}),
        ("220505", 0, 2_925_000)], tercero_id=abc)
    # Una retención que le practicaron a la empresa (soportada) no entra.
    await _asiento(db, eid, date(2026, 9, 1), "VENTA_FACTURA", [
        ("135515", 100_000, 0), ("130505", 0, 100_000)], tercero_id=abc)
    d = await erp_certificados.datos_certificado(db, eid, "RETEFUENTE", date(2026, 1, 1), date(2026, 12, 31), abc)
    assert [(c["concepto"], c["base"], c["tarifa"], c["valor"]) for c in d["conceptos"]] == [
        ("Compras generales", Decimal("3000000"), Decimal("2.5"), Decimal("75000")),
        ("Honorarios", Decimal("24000000"), Decimal("11"), Decimal("2640000"))]
    assert d["total"] == Decimal("2715000")
    pdf = await rutas.certificado_pdf(eid, "RETEFUENTE", date(2026, 1, 1), date(2026, 12, 31), abc,
                                      db=db, usuario=_Admin())
    assert pdf.body.startswith(b"%PDF")
    lista = await erp_certificados.terceros_con_retencion(db, eid, "RETEFUENTE", date(2026, 1, 1), date(2026, 12, 31))
    assert [(x["tercero_id"], x["total"]) for x in lista] == [(abc, Decimal("2715000"))]


@pytest.mark.asyncio(loop_scope="session")
async def test_certificado_de_reteica_por_municipio(db, empresa_sembrada):
    eid = empresa_sembrada.id
    prov = await _tercero(db, eid, "811000999", "Proveedor Nacional SAS")
    reglas = {}
    for mun in ("11001", "05001"):
        r = ERPReglaImpuesto(empresa_id=eid, impuesto="RETEICA", concepto="Servicios", tarifa=Decimal("0.966"),
                             codigo_municipio=mun, vigente_desde=date(2026, 1, 1), papel="reteica")
        db.add(r)
        await db.flush()
        reglas[mun] = r.id
    for mun, base in (("11001", 1_000_000), ("05001", 2_000_000)):
        await _asiento(db, eid, date(2026, 4, 1), "COMPRA_FACTURA", [
            ("513595", base, 0), ("236805", 0, base * 966 // 100_000, {"base": base, "retencion_id": reglas[mun]}),
            ("220505", 0, base - base * 966 // 100_000)], tercero_id=prov)
    d = await erp_certificados.datos_certificado(db, eid, "RETEICA", date(2026, 1, 1), date(2026, 12, 31), prov)
    assert [(c["municipio"], c["valor"]) for c in d["conceptos"]] == [
        ("05001", Decimal("19320")), ("11001", Decimal("9660"))]
    assert erp_certificados.pdf_certificado(d).startswith(b"%PDF")


# ─── 7.7 Envío masivo ─────────────────────────────────────────────────────────

@pytest.mark.asyncio(loop_scope="session")
async def test_tercero_sin_correo_y_reenvio(db, empresa_sembrada, monkeypatch):
    from app.core import mensajeria
    enviados = []

    async def falso_correo(para, asunto, texto, contenido, nombre, tipo):
        assert contenido.startswith(b"%PDF") and tipo == "application/pdf"
        enviados.append(para)

    monkeypatch.setattr(mensajeria, "correo", falso_correo)
    eid = empresa_sembrada.id
    hon = await _regla(db, eid, "Honorarios")
    ids = []
    for i, email in enumerate(("a@ejemplo.com", "b@ejemplo.com", None)):
        t = await _tercero(db, eid, f"90010020{i}", f"Tercero {i}", email=email)
        ids.append(t)
        await _asiento(db, eid, date(2026, 7, 1), "COMPRA_FACTURA", [
            ("511025", 1_000_000, 0), ("236515", 0, 110_000, {"base": 1_000_000, "retencion_id": hon.id}),
            ("220505", 0, 890_000)], tercero_id=t)
    lote = rutas.Lote(empresa_id=eid, tipo="RETEFUENTE", desde=date(2026, 1, 1), hasta=date(2026, 12, 31),
                      terceros=ids)
    r = await rutas.certificados_enviar(lote, db=db, usuario=_Admin())
    assert (r["enviados"], r["sin_correo"], r["errores"]) == (2, 1, 0)
    assert enviados == ["a@ejemplo.com", "b@ejemplo.com"]
    sin = next(x for x in r["detalle"] if x["estado"] == "SIN_CORREO")
    assert sin["tercero_id"] == ids[2] and "correo" in sin["error"]
    z = await rutas.certificados_zip(lote, db=db, usuario=_Admin())
    assert len(zipfile.ZipFile(io.BytesIO(z.body)).namelist()) == 3
    # Reenvío: otro registro, el primero queda.
    await rutas.certificados_enviar(rutas.Lote(**{**lote.model_dump(), "terceros": [ids[0]]}), db=db, usuario=_Admin())
    registros = (await db.execute(select(ERPCertificadoEnvio).where(
        ERPCertificadoEnvio.tercero_id == ids[0]))).scalars().all()
    assert [x.estado for x in registros] == ["ENVIADO", "ENVIADO"]
    lista = await erp_certificados.terceros_con_retencion(db, eid, "RETEFUENTE", date(2026, 1, 1), date(2026, 12, 31))
    assert next(x for x in lista if x["tercero_id"] == ids[2])["ultimo_envio"]["estado"] == "SIN_CORREO"
