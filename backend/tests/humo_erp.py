"""Prueba de humo del ERP contable, contra la app entera y por HTTP interno.

Va por la aplicación —no llamando a las funciones— porque lo que se quiere
comprobar acá es justamente lo que las pruebas de unidad no ven: que las
dependencias de permisos estén bien puestas, que los esquemas de Pydantic acepten
lo que la pantalla envía y que las rutas existan con el nombre que el frontend
usa.

La autenticación se sustituye por un usuario administrador de mentira. Es lo
único que se simula; todo lo demás —base de datos, motor contable, reglas— es el
de verdad.
"""
import asyncio
import os
import sys

os.environ.setdefault("SQLALCHEMY_ECHO", "0")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import httpx
from sqlalchemy import text

import app.main as m
from app.core.database import AsyncSessionLocal, get_db
from app.core.dependencies import get_current_user, require_admin
from app.infrastructure.models.usuario import Usuario

ESQUEMA = os.environ.get("ESQUEMA", "public")


class UsuarioFalso:
    id = 1
    username = "prueba"
    nombre = "Prueba de humo"
    rol_id = 1
    # `rol` es la columna de texto que usa el resto de la plataforma para
    # reconocer al administrador; sin ella el guardia de Finanzas no lo exime.
    rol = "ADMINISTRADOR"
    email = "prueba@local"
    activo = True


async def _db():
    async with AsyncSessionLocal(info={"esquema": ESQUEMA}) as s:
        await s.execute(text('SET search_path TO "%s"' % ESQUEMA))
        # Como el get_db de verdad: confirma al final. Los endpoints que no hacen
        # commit propio (WMS) perderían lo escrito si la prueba no lo hiciera.
        try:
            yield s
            await s.commit()
        except Exception:
            await s.rollback()
            raise


# El token es de verdad y va firmado con la clave de la instancia: hay una
# dependencia global que exige sesión en toda la API, y saltársela dejaría sin
# probar justamente el camino por el que pasan las peticiones reales.
from app.core.sesiones import token_de_herramienta as create_access_token
TOKEN = create_access_token(subject=1, esquema=ESQUEMA, usuario="prueba")

m.app.dependency_overrides[get_current_user] = lambda: UsuarioFalso()
m.app.dependency_overrides[require_admin] = lambda: UsuarioFalso()
m.app.dependency_overrides[get_db] = _db

API = "/api/v1"
fallos = []


def revisar(nombre, r, esperado=(200, 201)):
    ok = r.status_code in esperado
    print(("  ok  " if ok else "FALLA ") + nombre + "  ->  " + str(r.status_code))
    if not ok:
        fallos.append(nombre)
        print("        " + r.text[:300])
    return r


async def principal():
    transporte = httpx.ASGITransport(app=m.app)
    async with httpx.AsyncClient(
        transport=transporte, base_url="http://local",
        headers={"Authorization": "Bearer " + TOKEN},
    ) as c:

        # ── Una empresa sobre la que trabajar ──
        r = await c.get(API + "/erp/empresas")
        revisar("GET  /erp/empresas", r)
        empresas = r.json() if r.status_code == 200 else []
        if empresas:
            eid = empresas[0]["id"]
            print("      usando la empresa existente %s" % eid)
        else:
            r = await c.post(API + "/erp/empresas", json={
                "nit": "900000001", "razon_social": "Empresa de humo",
                "pais": "Colombia", "moneda_base": "COP"})
            revisar("POST /erp/empresas", r)
            if r.status_code not in (200, 201):
                return
            eid = r.json()["id"]

        # ── Sembrar el núcleo ──
        revisar("POST /erp/contabilidad/sembrar",
                await c.post(API + "/erp/contabilidad/sembrar", params={"empresa_id": eid}))

        # ── Terceros ──
        revisar("GET  /erp/terceros/dv/890903938",
                await c.get(API + "/erp/terceros/dv/890903938"))
        r = await c.post(API + "/erp/terceros", json={
            "empresa_id": eid, "numero_identificacion": "800197268",
            "razon_social": "Tercero de humo", "es_cliente": True,
            "codigo_municipio": "05001", "responsabilidades": ["O-13"]})
        revisar("POST /erp/terceros", r, (200, 201, 409))
        revisar("GET  /erp/terceros",
                await c.get(API + "/erp/terceros", params={"empresa_id": eid}))

        # ── Períodos ──
        revisar("GET  /erp/contabilidad/periodos",
                await c.get(API + "/erp/contabilidad/periodos", params={"empresa_id": eid}))

        # ── Reglas ──
        rr = revisar("GET  /erp/contabilidad/reglas",
                     await c.get(API + "/erp/contabilidad/reglas", params={"empresa_id": eid}))
        if rr.status_code == 200:
            n = sum(len(e["reglas"]) for e in rr.json().get("eventos", []))
            print("      %d reglas contables sembradas" % n)
            if n == 0:
                fallos.append("la siembra no dejó reglas contables")

        revisar("GET  /erp/tributacion/reglas",
                await c.get(API + "/erp/tributacion/reglas",
                            params={"empresa_id": eid, "vigentes": False}))
        revisar("GET  /erp/tributacion/parametros",
                await c.get(API + "/erp/tributacion/parametros"))
        revisar("POST /erp/tributacion/simular",
                await c.post(API + "/erp/tributacion/simular",
                             params={"empresa_id": eid, "base": 5000000,
                                     "concepto": "Compras generales"}))

        # ── Lo que la facturación necesita: resoluciones y una cuenta bancaria ──
        import datetime
        hoy = datetime.date.today().isoformat()
        en_un_anio = (datetime.date.today() + datetime.timedelta(days=365)).isoformat()
        r = revisar("GET  /erp/resoluciones",
                    await c.get(API + "/erp/resoluciones", params={"empresa_id": eid}))
        vigentes = {x["tipo_documento"] for x in (r.json() if r.status_code == 200 else [])
                    if x.get("activa") and x.get("vigencia_hasta", "") >= hoy}
        for tipo, prefijo in (("FACTURA_VENTA", "HFV"), ("NOTA_CREDITO", "HNC"),
                              ("DOCUMENTO_SOPORTE", "HDS"), ("NOTA_AJUSTE_DS", "HNA")):
            if tipo not in vigentes:
                revisar("POST /erp/resoluciones (%s)" % tipo, await c.post(API + "/erp/resoluciones", json={
                    "empresa_id": eid, "tipo_documento": tipo, "numero_resolucion": "HUMO-" + prefijo,
                    "fecha_resolucion": hoy, "prefijo": prefijo, "desde": 1, "hasta": 100000,
                    "vigencia_desde": hoy, "vigencia_hasta": en_un_anio, "clave_tecnica": "humo"}))
        r = revisar("GET  /erp/tesoreria/cuentas", await c.get(API + "/erp/tesoreria/cuentas"))
        cuentas = [x for x in (r.json() if r.status_code == 200 else []) if x.get("activo")]
        if cuentas:
            cuenta_id = cuentas[0]["id"]
        else:
            b = revisar("POST /erp/tesoreria/bancos",
                        await c.post(API + "/erp/tesoreria/bancos", json={"nombre": "Banco de humo"}))
            k = revisar("POST /erp/tesoreria/cuentas", await c.post(API + "/erp/tesoreria/cuentas", json={
                "banco_id": b.json()["id"], "numero": "HUMO-001", "tipo": "CORRIENTE", "empresa_id": eid}))
            cuenta_id = k.json()["id"]

        # ── Ruta vieja de cartera: delega en la emisión nueva e ignora el número ──
        r = await c.post(API + "/erp/cxc/facturas", json={
            "empresa_id": eid, "numero": "NUMERO-DIGITADO",
            "cliente_nombre": "Cliente de humo", "fecha": hoy,
            "fecha_vencimiento": hoy, "lineas": [
                {"descripcion": "Servicio", "cantidad": 1,
                 "precio_unitario": 1000000, "descuento_pct": 0}]})
        revisar("POST /erp/cxc/facturas (genera asiento)", r)
        if r.status_code == 201 and r.json()["numero"] == "NUMERO-DIGITADO":
            fallos.append("la ruta vieja guardó el número digitado")

        # ── Ingresos · Factura de venta: emitir, cobrar, corregir, castigar ──
        r = revisar("POST /erp/ingresos/facturas", await c.post(API + "/erp/ingresos/facturas", json={
            "empresa_id": eid, "cliente_identificacion": "800197268", "cliente_nombre": "Tercero de humo",
            "cliente_email": "humo@local.co", "fecha": hoy,
            "lineas": [{"referencia": "H-1", "descripcion": "Servicio de humo", "cantidad": 2,
                        "precio_unitario": 500000, "descuento_pct": 10}]}))
        if r.status_code == 201:
            fid = r.json()["id"]
            print("      factura %s por %s" % (r.json()["numero"], r.json()["total"]))
            rl = revisar("GET  /erp/ingresos/facturas",
                         await c.get(API + "/erp/ingresos/facturas", params={"limite": 5}))
            if rl.status_code == 200 and fid not in [x["id"] for x in rl.json()]:
                fallos.append("la factura nueva no encabeza el listado")
            revisar("POST /erp/ingresos/facturas/{id}/pagos", await c.post(
                API + "/erp/ingresos/facturas/%s/pagos" % fid,
                json={"monto": 300000, "cuenta_bancaria_id": cuenta_id, "fecha": hoy}))
            revisar("POST /erp/ingresos/facturas/{id}/pagos (sobrepago rechazado)", await c.post(
                API + "/erp/ingresos/facturas/%s/pagos" % fid,
                json={"monto": 99999999, "cuenta_bancaria_id": cuenta_id, "fecha": hoy}), (422,))
            revisar("POST /erp/ingresos/facturas/{id}/notas-credito", await c.post(
                API + "/erp/ingresos/facturas/%s/notas-credito" % fid,
                json={"valor": 100000, "motivo": "Rebaja de humo"}), (201,))
            revisar("POST /erp/ingresos/facturas/{id}/anular (con pagos: rechazado)", await c.post(
                API + "/erp/ingresos/facturas/%s/anular" % fid, json={"motivo": "humo"}), (409,))
            d = revisar("POST /erp/ingresos/facturas/{id}/castigar", await c.post(
                API + "/erp/ingresos/facturas/%s/castigar" % fid, json={"motivo": "Castigo de humo"}))
            if d.status_code == 200:
                det = d.json()
                print("      estado %s · saldo %s · %d eventos en el historial"
                      % (det["estado"], det["saldo"], len(det["historial"])))
                if det["estado"] != "CASTIGADA" or float(det["saldo"]) != 0:
                    fallos.append("el castigo no dejó la factura castigada en cero")
            revisar("GET  /erp/ingresos/facturas/{id}/pdf",
                    await c.get(API + "/erp/ingresos/facturas/%s/pdf" % fid))

        # ── Ingresos · Pagos recibidos: anticipo → factura → aplicar → pagar el
        #    resto → anular → otro ingreso con retención ──
        PR = API + "/erp/ingresos/pagos-recibidos"

        async def saldo_banco():
            rc = await c.get(API + "/erp/tesoreria/cuentas")
            fila = next((x for x in rc.json() if x["id"] == cuenta_id), {}) if rc.status_code == 200 else {}
            return float(fila.get("saldo_contable") or 0)

        async def saldo_cuenta(codigo):
            """Saldo débito − crédito de una cuenta del PUC según el balance de prueba."""
            rb = await c.get(API + "/erp/contabilidad/balance-comprobacion",
                             params={"empresa_id": eid, "hasta": hoy})
            fila = next((x for x in rb.json()["filas"] if x["codigo"] == codigo), {}) if rb.status_code == 200 else {}
            return float(fila.get("saldo_final_debito") or 0) - float(fila.get("saldo_final_credito") or 0)

        rc = revisar("GET  /pagos-recibidos/clientes", await c.get(PR + "/clientes", params={"buscar": "800197268"}))
        tid = rc.json()[0]["id"] if rc.status_code == 200 and rc.json() else None
        if tid is None:
            fallos.append("no se encontró el tercero de humo para Pagos recibidos")
        else:
            banco_antes = await saldo_banco()
            anticipos_antes, cartera_antes = await saldo_cuenta("280505"), await saldo_cuenta("130505")
            ra = revisar("POST /pagos-recibidos (anticipo)", await c.post(PR, json={
                "tipo_ingreso": "ANTICIPO", "tercero_id": tid, "cuenta_bancaria_id": cuenta_id,
                "fecha": hoy, "valor": 400000, "notas_adicionales": "Anticipo de humo"}), (201,))
            rf = revisar("POST /erp/ingresos/facturas (para el anticipo)", await c.post(
                API + "/erp/ingresos/facturas", json={
                    "empresa_id": eid, "cliente_identificacion": "800197268",
                    "cliente_nombre": "Tercero de humo", "fecha": hoy,
                    "lineas": [{"descripcion": "Servicio anticipado", "cantidad": 1,
                                "precio_unitario": 1000000}]}), (201,))
            if ra.status_code == 201 and rf.status_code == 201:
                aid, fid2 = ra.json()["id"], rf.json()["id"]
                det = (await c.get(API + "/erp/ingresos/facturas/%s" % fid2)).json()
                if not det["acciones"]["aplicar_anticipo"]["permitida"]:
                    fallos.append("«Aplicar anticipo» no se habilitó con saldo a favor")
                revisar("POST /erp/ingresos/facturas/{id}/anticipos", await c.post(
                    API + "/erp/ingresos/facturas/%s/anticipos" % fid2,
                    json={"recibo_id": aid, "monto": 400000}), (201,))
                saldo = float((await c.get(API + "/erp/ingresos/facturas/%s" % fid2)).json()["saldo"])
                rp = revisar("POST /pagos-recibidos (pago del resto)", await c.post(PR, json={
                    "tipo_ingreso": "PAGO_FACTURA", "tercero_id": tid, "cuenta_bancaria_id": cuenta_id,
                    "fecha": hoy, "facturas": [{"factura_id": fid2, "monto": saldo}]}), (201,))
                det = (await c.get(API + "/erp/ingresos/facturas/%s" % fid2)).json()
                if det["estado"] != "PAGADA" or float(det["saldo"]) != 0:
                    fallos.append("anticipo + recibo no dejaron la factura cobrada")
                ant = (await c.get(PR + "/%s" % aid)).json()
                if ant["estado"] != "APLICADO" or float(ant["saldo_por_aplicar"]) != 0:
                    fallos.append("el anticipo no quedó aplicado del todo")
                if rp.status_code == 201:
                    revisar("POST /pagos-recibidos/{id}/anular", await c.post(
                        PR + "/%s/anular" % rp.json()["id"], json={"motivo": "Anulación de humo"}))
                    det = (await c.get(API + "/erp/ingresos/facturas/%s" % fid2)).json()
                    if abs(float(det["saldo"]) - saldo) > 0.005:
                        fallos.append("anular el recibo no devolvió el saldo a la factura")
                revisar("POST /pagos-recibidos/{id}/anular (anticipo aplicado: rechazado)", await c.post(
                    PR + "/%s/anular" % aid, json={"motivo": "humo"}), (409,))
                # El banco: entró el anticipo; el pago del resto entró y salió al anularlo.
                if abs(await saldo_banco() - banco_antes - 400000) > 0.005:
                    fallos.append("el saldo contable de la cuenta no cuadra con los recibos")
                # Anticipo aplicado completo: la 280505 vuelve a quedar como estaba.
                if abs(await saldo_cuenta("280505") - anticipos_antes) > 0.005:
                    fallos.append("la cuenta de anticipos 280505 no quedó en cero tras aplicarlo")
                # La cartera queda con lo que la factura debe tras el anticipo y la anulación.
                if abs(await saldo_cuenta("130505") - cartera_antes - saldo) > 0.005:
                    fallos.append("la cartera 130505 no cuadra con el saldo de la factura")
            rk = revisar("GET  /pagos-recibidos/cuentas-contables",
                         await c.get(PR + "/cuentas-contables", params={"buscar": "421005"}))
            if rk.status_code == 200 and rk.json():
                ro = revisar("POST /pagos-recibidos (otro ingreso con retención)", await c.post(PR, json={
                    "tipo_ingreso": "OTROS", "tercero_id": tid, "cuenta_bancaria_id": cuenta_id, "fecha": hoy,
                    "lineas": [{"cuenta_id": rk.json()[0]["id"], "descripcion": "Intereses", "valor": 1000000}],
                    "retenciones": [{"tipo": "RETEFUENTE", "concepto": "Servicios generales",
                                     "porcentaje": 4}]}), (201,))
                if ro.status_code == 201 and float(ro.json()["valor_neto"]) != 960000:
                    fallos.append("el otro ingreso no descontó la retención")
                if ro.status_code == 201:
                    revisar("GET  /pagos-recibidos/{id}/pdf", await c.get(PR + "/%s/pdf" % ro.json()["id"]))
            rl = revisar("GET  /pagos-recibidos (filtros)", await c.get(PR, params={
                "identificacion": "800197268", "estado": "ANULADO", "limite": 5}))
            if rl.status_code == 200 and not rl.json():
                fallos.append("el filtro de recibos anulados no encontró el anulado")

        # ── Gastos · Pagos: anticipo a proveedor → factura de proveedor →
        #    aplicar anticipo → egreso que paga el resto → anular el egreso →
        #    pago a cuentas con retención asumida ──
        GP = API + "/erp/gastos/pagos"
        revisar("POST /erp/terceros (proveedor)", await c.post(API + "/erp/terceros", json={
            "empresa_id": eid, "numero_identificacion": "900777666", "razon_social": "Proveedor de humo",
            "es_proveedor": True}), (200, 201, 409))
        rpv = revisar("GET  /gastos/pagos/proveedores", await c.get(GP + "/proveedores",
                                                                    params={"buscar": "900777666"}))
        pid = rpv.json()[0]["id"] if rpv.status_code == 200 and rpv.json() else None
        if pid is None:
            fallos.append("no se encontró el proveedor de humo para Gastos · Pagos")
        else:
            banco_antes = await saldo_banco()
            proveedores_antes, anticipos_antes = await saldo_cuenta("220505"), await saldo_cuenta("133005")
            rea = revisar("POST /gastos/pagos (anticipo)", await c.post(GP, json={
                "tipo_egreso": "ANTICIPO", "tercero_id": pid, "cuenta_bancaria_id": cuenta_id,
                "fecha": hoy, "valor": 500000, "confirmar_sobregiro": True,
                "notas_adicionales": "Anticipo de humo"}), (201,))
            rfp = revisar("POST /erp/cxp/facturas (para el anticipo)", await c.post(
                API + "/erp/cxp/facturas", json={
                    "empresa_id": eid,
                    "numero_proveedor": "HUMO-FP-%s" % datetime.datetime.now().strftime("%H%M%S%f"),
                    "proveedor_nombre": "Proveedor de humo", "proveedor_nit": "900777666", "fecha": hoy,
                    "subtotal": 1000000, "total_impuestos": 190000, "total": 1190000}), (201,))
            if rea.status_code == 201 and rfp.status_code == 201:
                aid, fpid = rea.json()["id"], rfp.json()["id"]
                if rfp.json()["estado"] != "EMITIDA" or not rfp.json().get("tercero_id"):
                    fallos.append("la factura de proveedor nueva no quedó emitida y con tercero")
                det = revisar("GET  /erp/cxp/facturas/{id}",
                              await c.get(API + "/erp/cxp/facturas/%s" % fpid)).json()
                if not det.get("anticipos_por_aplicar"):
                    fallos.append("la factura de proveedor no ofrece el anticipo por aplicar")
                revisar("POST /erp/cxp/facturas/{id}/anticipos", await c.post(
                    API + "/erp/cxp/facturas/%s/anticipos" % fpid,
                    json={"egreso_id": aid, "monto": 500000, "fecha": hoy}), (201,))
                saldo = float((await c.get(API + "/erp/cxp/facturas/%s" % fpid)).json()["saldo"])
                ffp = revisar("GET  /gastos/pagos/facturas-por-pagar", await c.get(
                    GP + "/facturas-por-pagar", params={"tercero_id": pid}))
                if ffp.status_code == 200 and fpid not in [x["id"] for x in ffp.json()]:
                    fallos.append("la factura no aparece en «Facturas por pagar»")
                revisar("POST /gastos/pagos (sobrepago rechazado)", await c.post(GP, json={
                    "tipo_egreso": "PAGO_FACTURA", "tercero_id": pid, "cuenta_bancaria_id": cuenta_id,
                    "fecha": hoy, "confirmar_sobregiro": True,
                    "facturas": [{"factura_id": fpid, "monto": saldo + 1}]}), (422,))
                rpe = revisar("POST /gastos/pagos (pago del resto)", await c.post(GP, json={
                    "tipo_egreso": "PAGO_FACTURA", "tercero_id": pid, "cuenta_bancaria_id": cuenta_id,
                    "fecha": hoy, "confirmar_sobregiro": True,
                    "facturas": [{"factura_id": fpid, "monto": saldo}]}), (201,))
                det = (await c.get(API + "/erp/cxp/facturas/%s" % fpid)).json()
                if det["estado"] != "PAGADA" or float(det["saldo"]) != 0:
                    fallos.append("anticipo + egreso no dejaron pagada la factura de proveedor")
                if rpe.status_code == 201:
                    if not rpe.json()["numero"].startswith("CEG-"):
                        fallos.append("el egreso no tomó el talonario CEG")
                    revisar("POST /gastos/pagos/{id}/anular", await c.post(
                        GP + "/%s/anular" % rpe.json()["id"], json={"motivo": "Anulación de humo"}))
                    det = (await c.get(API + "/erp/cxp/facturas/%s" % fpid)).json()
                    if abs(float(det["saldo"]) - saldo) > 0.005:
                        fallos.append("anular el egreso no devolvió el saldo a la factura de proveedor")
                revisar("POST /gastos/pagos/{id}/anular (anticipo aplicado: rechazado)", await c.post(
                    GP + "/%s/anular" % aid, json={"motivo": "humo"}), (409,))
                # El banco: salió el anticipo; el pago del resto salió y volvió al anularlo.
                if abs(banco_antes - await saldo_banco() - 500000) > 0.005:
                    fallos.append("el saldo contable de la cuenta no cuadra con los egresos")
                # Anticipo aplicado completo: la 133005 vuelve a quedar como estaba.
                if abs(await saldo_cuenta("133005") - anticipos_antes) > 0.005:
                    fallos.append("la cuenta de anticipos a proveedores 133005 no quedó en cero")
                # Proveedores (naturaleza crédito): queda debiendo lo que la
                # factura debe tras el anticipo.
                if abs((proveedores_antes - await saldo_cuenta("220505")) - saldo) > 0.005:
                    fallos.append("la cuenta de proveedores 220505 no cuadra con el saldo de la factura")
            cfg = (await c.get(API + "/erp/config/general")).json()
            asumidas_antes = bool(cfg.get("tributacion_retenciones_asumidas"))
            await c.put(API + "/erp/config/general", json={"tributacion_retenciones_asumidas": True})
            rk = revisar("GET  /gastos/pagos/cuentas-contables",
                         await c.get(GP + "/cuentas-contables", params={"buscar": "511095"}))
            if rk.status_code == 200 and rk.json():
                banco_antes = await saldo_banco()
                rco = revisar("POST /gastos/pagos (cuentas con retención asumida)", await c.post(GP, json={
                    "tipo_egreso": "CUENTAS", "tercero_id": pid, "cuenta_bancaria_id": cuenta_id,
                    "fecha": hoy, "confirmar_sobregiro": True,
                    "lineas": [{"cuenta_id": rk.json()[0]["id"], "descripcion": "Honorarios de humo",
                                "valor_unitario": 1000000}],
                    "retenciones": [{"tipo": "RETEFUENTE", "concepto": "Honorarios", "asumida": True}]}),
                    (201,))
                if rco.status_code == 201:
                    e = rco.json()
                    if float(e["valor_neto"]) != 1000000 or float(e["total_asumidas"]) != 110000:
                        fallos.append("la retención asumida no quedó por fuera del neto")
                    if abs(banco_antes - await saldo_banco() - 1000000) > 0.005:
                        fallos.append("el pago a cuentas no restó el neto al saldo de la cuenta")
                    revisar("GET  /gastos/pagos/{id}/pdf", await c.get(GP + "/%s/pdf" % e["id"]))
            await c.put(API + "/erp/config/general",
                        json={"tributacion_retenciones_asumidas": asumidas_antes})
            rl = revisar("GET  /gastos/pagos (filtros)", await c.get(GP, params={
                "identificacion": "900777666", "estado": "ANULADO", "limite": 5}))
            if rl.status_code == 200 and not rl.json():
                fallos.append("el filtro de egresos anulados no encontró el anulado")

        # ── Gastos · Facturas de compra: importar XML → factura de compra →
        #    nota crédito parcial → documento soporte → nota de ajuste ──
        FC, DS = API + "/erp/gastos/facturas-compra", API + "/erp/gastos/documentos-soporte"
        emp_nit = "".join(ch for ch in ((empresas[0]["nit"] if empresas else "900000001") or "") if ch.isdigit())
        marca_humo = datetime.datetime.now().strftime("%H%M%S%f")
        ns = ('xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2" '
              'xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"')
        invoice = (f'<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2" {ns}>'
                   f'<cbc:ID>HUMO-XML-{marca_humo}</cbc:ID><cbc:UUID>cufe-humo-{marca_humo}</cbc:UUID>'
                   f'<cbc:IssueDate>{hoy}</cbc:IssueDate><cbc:DocumentCurrencyCode>COP</cbc:DocumentCurrencyCode>'
                   '<cac:AccountingSupplierParty><cac:Party><cac:PartyTaxScheme>'
                   '<cbc:RegistrationName>Proveedor XML de humo</cbc:RegistrationName>'
                   '<cbc:CompanyID schemeID="5">900888777</cbc:CompanyID></cac:PartyTaxScheme></cac:Party>'
                   '</cac:AccountingSupplierParty><cac:AccountingCustomerParty><cac:Party><cac:PartyTaxScheme>'
                   f'<cbc:CompanyID>{emp_nit}</cbc:CompanyID></cac:PartyTaxScheme></cac:Party>'
                   '</cac:AccountingCustomerParty><cac:LegalMonetaryTotal>'
                   '<cbc:TaxInclusiveAmount>2380000.00</cbc:TaxInclusiveAmount></cac:LegalMonetaryTotal>'
                   '<cac:InvoiceLine><cbc:ID>1</cbc:ID><cbc:InvoicedQuantity>1</cbc:InvoicedQuantity>'
                   '<cbc:LineExtensionAmount>2000000.00</cbc:LineExtensionAmount><cac:TaxTotal><cac:TaxSubtotal>'
                   '<cbc:TaxAmount>380000.00</cbc:TaxAmount><cac:TaxCategory><cbc:Percent>19.00</cbc:Percent>'
                   '<cac:TaxScheme><cbc:ID>01</cbc:ID></cac:TaxScheme></cac:TaxCategory></cac:TaxSubtotal>'
                   '</cac:TaxTotal><cac:Item><cbc:Description>Energía activa</cbc:Description></cac:Item>'
                   '</cac:InvoiceLine></Invoice>')
        adjunto = (f'<AttachedDocument xmlns="urn:oasis:names:specification:ubl:schema:xsd:AttachedDocument-2" {ns}>'
                   '<cac:Attachment><cac:ExternalReference><cbc:Description><![CDATA['
                   f'{invoice}]]></cbc:Description></cac:ExternalReference></cac:Attachment></AttachedDocument>')
        rk = await c.get(FC + "/cuentas-contables", params={"buscar": "513530"})
        cuenta_energia = rk.json()[0]["id"] if rk.status_code == 200 and rk.json() else None
        proveedores_antes, iva_antes, rete_antes = (await saldo_cuenta("220505"), await saldo_cuenta("240810"),
                                                    await saldo_cuenta("236525"))
        rx = revisar("POST /gastos/importar-xml/previsualizar", await c.post(
            API + "/erp/gastos/importar-xml/previsualizar",
            files={"archivo": ("ad-humo.xml", adjunto.encode("utf-8"), "application/xml")}))
        fcid = None
        if rx.status_code == 200 and cuenta_energia:
            previa = rx.json()
            rf = revisar("POST /gastos/importar-xml/confirmar", await c.post(
                API + "/erp/gastos/importar-xml/confirmar", json={
                    "xml_base64": previa["xml_base64"], "nombre_archivo": "ad-humo.xml",
                    "crear_proveedor": previa["proveedor"]["nuevo"],
                    "lineas": [{"indice": l["indice"], "cuenta_id": cuenta_energia} for l in previa["lineas"]]}), (201,))
            if rf.status_code == 201:
                fcid = rf.json()["id"]
                if rf.json()["origen"] != "XML" or float(rf.json()["saldo"]) != 2380000:
                    fallos.append("la factura importada del XML no quedó con origen XML y saldo 2.380.000")
                revisar("POST /gastos/importar-xml/previsualizar (CUFE repetido)", await c.post(
                    API + "/erp/gastos/importar-xml/previsualizar",
                    files={"archivo": ("ad-humo.xml", adjunto.encode("utf-8"), "application/xml")}), (409,))
        if fcid:
            det = revisar("GET  /gastos/facturas-compra/{id}", await c.get(FC + "/%s" % fcid)).json()
            rn = revisar("POST /gastos/facturas-compra/{id}/notas (nota crédito parcial)", await c.post(
                FC + "/%s/notas" % fcid, json={
                    "tipo": "CREDITO", "numero_proveedor": "HUMO-NC-%s" % marca_humo, "concepto": "DESCUENTO",
                    "fecha": hoy, "lineas": [{"linea_factura_id": det["lineas"][0]["id"], "precio_unitario": 500000}]}),
                (201,))
            if rn.status_code == 201 and float(rn.json()["saldo"]) != 1785000:
                fallos.append("la nota crédito parcial no dejó la factura en 1.785.000")
            revisar("GET  /gastos/facturas-compra/{id}/pdf", await c.get(FC + "/%s/pdf" % fcid))
        revisar("POST /erp/terceros (no obligado a facturar)", await c.post(API + "/erp/terceros", json={
            "empresa_id": eid, "numero_identificacion": "79555444", "razon_social": "Transportador de humo",
            "es_proveedor": True, "es_persona_natural": True, "regimen": "NO_RESPONSABLE"}), (200, 201, 409))
        rt = await c.get(FC + "/proveedores", params={"buscar": "79555444"})
        transportador = rt.json()[0]["id"] if rt.status_code == 200 and rt.json() else None
        rfl = await c.get(FC + "/cuentas-contables", params={"buscar": "539995"})
        cuenta_fletes = rfl.json()[0]["id"] if rfl.status_code == 200 and rfl.json() else None
        if transportador and cuenta_fletes:
            rd = revisar("POST /gastos/documentos-soporte", await c.post(DS, json={
                "tercero_id": transportador, "fecha": hoy, "confirmar_no_obligado": True,
                "lineas": [{"tipo_linea": "CUENTA", "cuenta_id": cuenta_fletes, "descripcion": "Flete de humo",
                            "precio_unitario": 800000, "concepto_retencion": "Transporte de carga"}],
                "retenciones": [{"tipo": "RETEFUENTE", "concepto": "Transporte de carga", "porcentaje": 1}]}), (201,))
            if rd.status_code == 201:
                dsj = rd.json()
                if dsj["estado_dian"] != "POR_TRANSMITIR" or not dsj["cufe"]:
                    fallos.append("el documento soporte no quedó por transmitir con CUDS")
                rna = revisar("POST /gastos/documentos-soporte/{id}/nota-ajuste", await c.post(
                    DS + "/%s/nota-ajuste" % dsj["id"], json={
                        "concepto": "AJUSTE_PRECIO", "motivo": "Ajuste de humo", "fecha": hoy,
                        "lineas": [{"linea_factura_id": dsj["lineas"][0]["id"], "precio_unitario": 100000}]}), (201,))
                if rna.status_code == 201 and float(rna.json()["saldo"]) != 693000:
                    fallos.append("la nota de ajuste no dejó el documento soporte en 693.000")
                revisar("GET  /gastos/documentos-soporte/{id}/pdf", await c.get(DS + "/%s/pdf" % dsj["id"]))
        if fcid and transportador:
            # 220505: +2.380.000 (XML) −595.000 (nota) +792.000 (DS) −99.000 (ajuste) = 2.478.000 al crédito.
            if abs((proveedores_antes - await saldo_cuenta("220505")) - 2478000) > 0.005:
                fallos.append("la 220505 no cuadra con las compras, la nota y el documento soporte")
            if abs((await saldo_cuenta("240810") - iva_antes) - 380000) > 0.005:
                fallos.append("la 240810 no subió por el IVA descontable del XML")
            if abs((rete_antes - await saldo_cuenta("236525")) - 7000) > 0.005:
                fallos.append("la 236525 no quedó con la retención del documento soporte menos su ajuste")
        rl = revisar("GET  /gastos/facturas-compra (filtros)", await c.get(FC, params={"identificacion": "900888777"}))
        if rl.status_code == 200 and fcid and fcid not in [x["id"] for x in rl.json()]:
            fallos.append("el filtro de facturas de compra no encontró la importada")

        # ── Otros módulos siguen facturando: WMS 3PL por su endpoint, y las
        #    facturas de POS, WMS, 3PL y reencauche se ven en el listado nuevo ──
        rd = revisar("GET  /wms/depositantes", await c.get(API + "/wms/depositantes"))
        dep = next((x for x in rd.json() if x.get("codigo") == "HUMO3PL"), None) if rd.status_code == 200 else None
        if dep is None and rd.status_code == 200:
            dep = revisar("POST /wms/depositantes", await c.post(API + "/wms/depositantes", json={
                "codigo": "HUMO3PL", "nombre": "Depositante de humo", "nit": "900555111"}), (201,)).json()
        if dep:
            revisar("PUT  /wms/3pl/tarifas (mínimo mensual)", await c.put(
                API + "/wms/3pl/tarifas", params={"depositante_id": dep["id"]},
                json=[{"concepto": "MINIMO_MES", "valor": 300000, "iva_pct": 19}]))
            # Un mes cerrado que no esté liquidado todavía: cada corrida toma el anterior libre.
            fin = datetime.date.today().replace(day=1) - datetime.timedelta(days=1)
            rl3 = None
            for _ in range(36):
                inicio = fin.replace(day=1)
                rl3 = await c.post(API + "/wms/3pl/liquidaciones", json={
                    "depositante_id": dep["id"], "desde": inicio.isoformat(), "hasta": fin.isoformat()})
                if rl3.status_code != 409:
                    break
                fin = inicio - datetime.timedelta(days=1)
            revisar("POST /wms/3pl/liquidaciones", rl3, (201,))
            if rl3.status_code == 201:
                rf3 = revisar("POST /wms/3pl/liquidaciones/{id}/facturar",
                              await c.post(API + "/wms/3pl/liquidaciones/%s/facturar" % rl3.json()["id"]))
                if rf3.status_code == 200 and not rf3.json().get("factura_id"):
                    fallos.append("la liquidación 3PL no quedó con su factura")

        # La factura de cada origen se abre en la pantalla nueva con la resolución
        # de su tipo (POS con la de POS, el resto con la de factura de venta) y
        # aparece en el listado al buscarla por número.
        async with AsyncSessionLocal() as s:
            await s.execute(text('SET search_path TO "%s"' % ESQUEMA))
            filas = (await s.execute(text(
                "SELECT DISTINCT ON (f.origen) f.id, f.numero, f.origen, r.tipo_documento, r.prefijo "
                "FROM erp_facturas_cliente f JOIN erp_resolucion_facturacion r ON r.id = f.resolucion_id "
                "WHERE f.origen IN ('POS', 'WMS', 'WMS_3PL', 'REENCAUCHE') ORDER BY f.origen, f.id DESC"))).all()
        vistos = {f.origen for f in filas}
        for faltante in sorted({"WMS_3PL"} - vistos):
            fallos.append("no hay factura de %s: el módulo no facturó" % faltante)
        for otro in sorted({"POS", "WMS", "REENCAUCHE"} - vistos):
            print("      sin facturas de %s en esta base (corra humo_reencauche.py antes para cubrirlo)" % otro)
        for f in filas:
            esperado = "POS" if f.origen == "POS" else "FACTURA_VENTA"
            if f.tipo_documento != esperado:
                fallos.append("la factura %s de %s usó una resolución %s" % (f.numero, f.origen, f.tipo_documento))
            det = revisar("GET  /erp/ingresos/facturas/{id} (%s)" % f.origen,
                          await c.get(API + "/erp/ingresos/facturas/%s" % f.id))
            if det.status_code == 200 and (det.json().get("resolucion") or {}).get("prefijo") != f.prefijo:
                fallos.append("el detalle de %s no muestra la resolución %s" % (f.numero, f.prefijo))
            rb = revisar("GET  /erp/ingresos/facturas?buscar (%s)" % f.origen,
                         await c.get(API + "/erp/ingresos/facturas", params={"buscar": f.numero}))
            if rb.status_code == 200 and f.id not in [x["id"] for x in rb.json()]:
                fallos.append("la factura %s de %s no aparece en el listado nuevo" % (f.numero, f.origen))

        # ── Plan de cuentas, saldos iniciales y cuentas por defecto ──
        #
        # Saldos iniciales → factura a un cliente con cuenta CxC propia → se le
        # quita la cuenta → recontabilizar → el balance sigue cuadrando. El humo
        # corre muchas veces sobre la misma empresa: la carga de saldos se aplica
        # la primera vez y después solo se previsualiza.
        revisar("GET  /erp/contabilidad/catalogo/exportar",
                await c.get(API + "/erp/contabilidad/catalogo/exportar", params={"empresa_id": eid}))
        carga = {"empresa_id": eid, "fecha_corte": "2019-12-31", "lineas": [
            {"cuenta_codigo": "111005", "debito": 1000000},
            {"cuenta_codigo": "310505", "credito": 1000000}]}
        vigente = revisar("GET  /erp/contabilidad/saldos-iniciales", await c.get(
            API + "/erp/contabilidad/saldos-iniciales", params={"empresa_id": eid}))
        modo = "previa" if vigente.status_code == 200 and vigente.json()["comprobante"] else "aplicar"
        revisar("POST /erp/contabilidad/saldos-iniciales (%s)" % modo, await c.post(
            API + "/erp/contabilidad/saldos-iniciales", params={"modo": modo}, json=carga))

        r = await c.post(API + "/erp/contabilidad/cuentas", json={
            "codigo": "130520", "nombre": "Clientes de humo (cuenta propia)", "empresa_id": eid})
        revisar("POST /erp/contabilidad/cuentas (130520)", r, (200, 201, 409))
        propia = next((x["id"] for x in (await c.get(API + "/erp/contabilidad/cuentas")).json()
                       if x["codigo"] == "130520" and x.get("empresa_id") == eid), None)
        rt = await c.get(API + "/erp/terceros", params={"empresa_id": eid, "buscar": "800197268"})
        tercero = rt.json()[0] if rt.status_code == 200 and rt.json() else None
        empresa = next((e for e in (await c.get(API + "/erp/empresas")).json() if e["id"] == eid), None)
        if not (propia and tercero and empresa):
            fallos.append("faltan la cuenta 130520, el tercero o la empresa de humo para la jerarquía")
        else:
            async def cxc(cuenta_id):
                return revisar("PUT  /erp/terceros/{id} (CxC propia)", await c.put(
                    API + "/erp/terceros/%s" % tercero["id"],
                    json={**tercero, "empresa_id": eid, "cuenta_cxc_id": cuenta_id}))

            async def vigencia(desde):
                datos = {k: v for k, v in empresa.items() if k not in ("id", "activo")}
                return revisar("PUT  /erp/empresas/{id} (vigencia)", await c.put(
                    API + "/erp/empresas/%s" % eid, json={**datos, "jerarquia_cuentas_desde": desde}))

            await cxc(propia)
            await vigencia(hoy[:4] + "-01-01")
            propia_antes = await saldo_cuenta("130520")
            rf = revisar("POST /erp/ingresos/facturas (cliente con CxC propia)", await c.post(
                API + "/erp/ingresos/facturas", json={
                    "empresa_id": eid, "cliente_identificacion": "800197268",
                    "cliente_nombre": "Tercero de humo", "fecha": hoy,
                    "lineas": [{"descripcion": "Servicio a cuenta propia", "cantidad": 1,
                                "precio_unitario": 500000}]}), (201,))
            propia_despues = await saldo_cuenta("130520")
            if rf.status_code == 201 and propia_despues <= propia_antes:
                fallos.append("la cartera del cliente no fue a su cuenta propia 130520")

            await cxc(None)
            rr = revisar("POST /erp/contabilidad/recontabilizar (previa)", await c.post(
                API + "/erp/contabilidad/recontabilizar", params={"modo": "previa"},
                json={"empresa_id": eid, "desde": hoy[:8] + "01"}))
            if rr.status_code == 200 and not any(
                    x["cuenta_anterior"] == "130520" and x["cuenta_nueva"] == "130505"
                    for x in rr.json()["cambios"]):
                fallos.append("la recontabilización no propone pasar la 130520 a la 130505")
            revisar("POST /erp/contabilidad/recontabilizar (aplicar)", await c.post(
                API + "/erp/contabilidad/recontabilizar", params={"modo": "aplicar"},
                json={"empresa_id": eid, "desde": hoy[:8] + "01"}))
            if abs(await saldo_cuenta("130520") - propia_antes) > 0.01:
                fallos.append("después de recontabilizar, la 130520 no volvió a su saldo anterior")
            rb = await c.get(API + "/erp/contabilidad/balance-comprobacion",
                             params={"empresa_id": eid, "hasta": hoy})
            if rb.status_code != 200 or not rb.json().get("cuadra"):
                fallos.append("el balance de comprobación no cuadra después de recontabilizar")
            await vigencia(None)

        # ── Impuestos y retenciones ──
        #
        # Factura con IVA 19 % y 5 % → nota crédito → recibo con retención
        # soportada → balance cuadrado, con movimiento en 240805, 240815 y 135515.
        ri = revisar("GET  /erp/tributacion/impuestos",
                     await c.get(API + "/erp/tributacion/impuestos", params={"empresa_id": eid}))
        catalogo = {x["codigo"]: x for x in ri.json()} if ri.status_code == 200 else {}
        revisar("GET  /erp/tributacion/reglas (retenciones)", await c.get(
            API + "/erp/tributacion/reglas", params={"empresa_id": eid, "solo_retenciones": True}))
        if not {"IVA19", "IVA5"} <= set(catalogo):
            fallos.append("el catálogo de la empresa no trae IVA19 e IVA5 sembrados")
        else:
            generado_antes, devuelto_antes = await saldo_cuenta("240805"), await saldo_cuenta("240815")
            soportada_antes = await saldo_cuenta("135515")
            rf = revisar("POST /erp/ingresos/facturas (IVA 19 % y 5 %)", await c.post(
                API + "/erp/ingresos/facturas", json={
                    "empresa_id": eid, "cliente_identificacion": "800197268",
                    "cliente_nombre": "Tercero de humo", "fecha": hoy, "lineas": [
                        {"descripcion": "Gravado general", "cantidad": 1, "precio_unitario": 1000000,
                         "impuesto_id": catalogo["IVA19"]["id"]},
                        {"descripcion": "Gravado reducido", "cantidad": 1, "precio_unitario": 500000,
                         "impuesto_id": catalogo["IVA5"]["id"]}]}), (201,))
            if rf.status_code == 201:
                fid = rf.json()["id"]
                det = (await c.get(API + "/erp/ingresos/facturas/%s" % fid)).json()
                if sorted(float(x["valor"]) for x in det.get("desglose_impuestos", [])) != [25000, 190000]:
                    fallos.append("el detalle no desglosa el IVA por tarifa")
                if abs((generado_antes - await saldo_cuenta("240805")) - 215000) > 0.01:
                    fallos.append("la 240805 no recibió los 215.000 de IVA de la factura")
                revisar("POST /erp/ingresos/facturas/{id}/notas-credito (IVA 19 %)", await c.post(
                    API + "/erp/ingresos/facturas/%s/notas-credito" % fid,
                    json={"valor": 200000, "tarifa_iva": 19, "motivo": "Devolución de humo"}), (201,))
                if abs((await saldo_cuenta("240815") - devuelto_antes) - 38000) > 0.01:
                    fallos.append("la nota crédito no debitó 38.000 en la 240815")
            rk = await c.get(PR + "/cuentas-contables", params={"buscar": "421005"})
            if tid and rk.status_code == 200 and rk.json():
                revisar("POST /pagos-recibidos (retención soportada por concepto)", await c.post(PR, json={
                    "tipo_ingreso": "OTROS", "tercero_id": tid, "cuenta_bancaria_id": cuenta_id,
                    "fecha": hoy, "lineas": [{"cuenta_id": rk.json()[0]["id"],
                                              "descripcion": "Servicio de humo", "valor": 1000000}],
                    "retenciones": [{"tipo": "RETEFUENTE", "concepto": "Servicios generales",
                                     "porcentaje": 4}]}), (201,))
                if abs((await saldo_cuenta("135515") - soportada_antes) - 40000) > 0.01:
                    fallos.append("la retención soportada no llegó a la 135515")
            rb = await c.get(API + "/erp/contabilidad/balance-comprobacion",
                             params={"empresa_id": eid, "hasta": hoy})
            if rb.status_code != 200 or not rb.json().get("cuadra"):
                fallos.append("el balance de comprobación no cuadra después de impuestos y retenciones")

        # ── Tipos de comprobante y cierre anual ──
        #
        # En un año viejo sin períodos (cada corrida usa uno distinto): ingreso y
        # gasto manuales → cerrar el año → factura en el año cerrado (rechazo) →
        # reabrir → cerrar otra vez → trasladar. El ESF cuadra en cada paso.
        rt = revisar("GET  /erp/contabilidad/tipos-comprobante", await c.get(
            API + "/erp/contabilidad/tipos-comprobante", params={"empresa_id": eid, "solo_manual": True}))
        tipos = {x["codigo"]: x for x in rt.json()} if rt.status_code == 200 else {}
        revisar("GET  /erp/contabilidad/numeraciones", await c.get(
            API + "/erp/contabilidad/numeraciones", params={"empresa_id": eid}))
        async with AsyncSessionLocal() as s:
            await s.execute(text('SET search_path TO "%s"' % ESQUEMA))
            anio = (await s.execute(text(
                "SELECT y FROM generate_series(2001, 2020) y WHERE NOT EXISTS (SELECT 1 FROM erp_periodos "
                "WHERE empresa_id = :e AND anio IN (y, y + 1)) ORDER BY y LIMIT 1"), {"e": eid})).scalar()
            cuentas = dict((await s.execute(text(
                "SELECT codigo, id FROM erp_plan_cuentas WHERE empresa_id = :e AND codigo IN "
                "('111005', '413500', '539995')"), {"e": eid})).all())
        if anio is None or len(cuentas) < 3 or not {"CD", "AC"} <= set(tipos):
            fallos.append("no hay año libre, cuentas o tipos para la prueba de cierre")
        else:
            corte = "%d-12-31" % anio

            async def esf_cuadra(paso):
                re_ = await c.get(API + "/erp/contabilidad/estado-situacion",
                                  params={"empresa_id": eid, "hasta": corte})
                if re_.status_code != 200 or not re_.json()["actual"].get("cuadra"):
                    fallos.append("el ESF de %d no cuadra %s" % (anio, paso))

            def manual(tipo, fecha, debito, credito, valor):
                return c.post(API + "/erp/contabilidad/comprobantes/v2", json={
                    "empresa_id": eid, "tipo_comprobante_id": tipos[tipo]["id"], "fecha": fecha,
                    "concepto": "Humo de cierre", "lineas": [
                        {"cuenta_id": cuentas[debito], "debito": valor},
                        {"cuenta_id": cuentas[credito], "credito": valor}]})

            revisar("POST /erp/contabilidad/comprobantes/v2 (ingreso CD)",
                    await manual("CD", "%d-05-10" % anio, "111005", "413500", 900000), (201,))
            rg = revisar("POST /erp/contabilidad/comprobantes/v2 (gasto AC)",
                         await manual("AC", "%d-08-20" % anio, "539995", "111005", 250000), (201,))
            if rg.status_code == 201 and not rg.json()["numero"].startswith("AC-%d-" % anio):
                fallos.append("el ajuste manual no se numeró con AC-%d-" % anio)
            revisar("POST /erp/contabilidad/comprobantes/v2 (descuadrado)", await c.post(
                API + "/erp/contabilidad/comprobantes/v2", json={
                    "empresa_id": eid, "tipo_comprobante_id": tipos["AC"]["id"], "fecha": "%d-08-21" % anio,
                    "lineas": [{"cuenta_id": cuentas["539995"], "debito": 100},
                               {"cuenta_id": cuentas["111005"], "credito": 90}]}), (422,))
            await esf_cuadra("antes del cierre")
            CI = API + "/erp/contabilidad/cierre/%d" % anio
            revisar("GET  /erp/contabilidad/cierre/{anio}", await c.get(CI, params={"empresa_id": eid}))
            rc_ = revisar("POST /erp/contabilidad/cierre/{anio}/cerrar",
                          await c.post(CI + "/cerrar", json={"empresa_id": eid}))
            await esf_cuadra("después del cierre")
            rb = await c.get(API + "/erp/contabilidad/balance-comprobacion", params={
                "empresa_id": eid, "desde": "%d-01-01" % anio, "hasta": corte, "cierre_anual": True})
            if rb.status_code == 200:
                final = {x["codigo"]: x["saldo_final_debito"] - x["saldo_final_credito"] for x in rb.json()["filas"]}
                if final.get("413500") or final.get("539995") or abs(final.get("360505", 0) + 650000) > 0.01:
                    fallos.append("el cierre de %d no dejó la utilidad de 650.000 en la 360505" % anio)
            rf = await c.post(API + "/erp/ingresos/facturas", json={
                "empresa_id": eid, "cliente_identificacion": "800197268", "cliente_nombre": "Tercero de humo",
                "fecha": "%d-12-15" % anio, "lineas": [
                    {"descripcion": "En año cerrado", "cantidad": 1, "precio_unitario": 1000}]})
            print(("  ok  " if rf.status_code >= 400 else "FALLA ")
                  + "POST /erp/ingresos/facturas en año cerrado (rechazo)  ->  %s" % rf.status_code)
            if rf.status_code < 400:
                fallos.append("se pudo facturar en el año cerrado %d" % anio)
            revisar("POST /erp/contabilidad/cierre/{anio}/reabrir (sin motivo)",
                    await c.post(CI + "/reabrir", json={"empresa_id": eid}), (422,))
            revisar("POST /erp/contabilidad/cierre/{anio}/reabrir", await c.post(
                CI + "/reabrir", json={"empresa_id": eid, "motivo": "Prueba de humo"}))
            await esf_cuadra("después de reabrir")
            revisar("POST /erp/contabilidad/cierre/{anio}/cerrar (otra vez)",
                    await c.post(CI + "/cerrar", json={"empresa_id": eid}))
            revisar("POST /erp/contabilidad/cierre/{anio}/trasladar",
                    await c.post(CI + "/trasladar", json={"empresa_id": eid}))
            corte = "%d-01-31" % (anio + 1)
            await esf_cuadra("después del traslado")
            revisar("GET  /erp/contabilidad/cierre/{anio}/terceros",
                    await c.get(CI + "/terceros", params={"empresa_id": eid}))
            print("      cierre de prueba en %d: %s" % (anio, rc_.json().get("numero") if rc_.status_code == 200 else "—"))

        # ── Reportes financieros: ER comparativo, ESF, flujo indirecto y por tercero ──
        anio_hoy = hoy[:4]
        rr = revisar("GET  /erp/contabilidad/estado-resultados (comparativo)", await c.get(
            API + "/erp/contabilidad/estado-resultados", params={
                "empresa_id": eid, "desde": anio_hoy + "-01-01", "hasta": hoy, "comparar": "anio_anterior"}))
        if rr.status_code == 200:
            d = rr.json()
            if not d.get("tabla", {}).get("filas") or "utilidad_neta" not in d or d.get("comparativo") is None:
                fallos.append("el ER comparativo no trae tabla, utilidad neta o período comparativo")
        r = await c.get(API + "/erp/contabilidad/estado-resultados", params={
            "empresa_id": eid, "desde": anio_hoy + "-01-01", "hasta": hoy, "formato": "xlsx"})
        revisar("GET  /erp/contabilidad/estado-resultados (Excel)", r)
        if r.status_code == 200 and not r.content.startswith(b"PK"):
            fallos.append("el Excel del ER no es un .xlsx")
        re_ = revisar("GET  /erp/contabilidad/estado-situacion (comparativo)", await c.get(
            API + "/erp/contabilidad/estado-situacion", params={"empresa_id": eid, "hasta": hoy}))
        if re_.status_code == 200 and not re_.json()["actual"].get("cuadra"):
            fallos.append("el ESF de hoy no cuadra")
        revisar("GET  /erp/contabilidad/flujo-conceptos", await c.get(
            API + "/erp/contabilidad/flujo-conceptos", params={"empresa_id": eid}))
        rf = revisar("GET  /erp/contabilidad/flujo-efectivo", await c.get(
            API + "/erp/contabilidad/flujo-efectivo", params={
                "empresa_id": eid, "desde": anio_hoy + "-01-01", "hasta": hoy, "comparar": "periodo_anterior"}))
        if rf.status_code == 200:
            f = rf.json()
            print("      flujo neto %s · variación del disponible %s · sin explicar %s · %d cuentas sin concepto"
                  % (f["neto"], f["variacion_efectivo"], f["diferencia"], len(f["sin_mapear"])))
            if abs(f["neto"] - f["variacion_efectivo"] - f["diferencia"]) > 0.01:
                fallos.append("el flujo no cierra: neto − variación del disponible ≠ diferencia sin explicar")
            if abs(f["diferencia"]) > 0.01 and not f["sin_mapear"]:
                fallos.append("el flujo tiene diferencia sin explicar pero no lista cuentas sin concepto")
        r = await c.get(API + "/erp/contabilidad/flujo-efectivo", params={
            "empresa_id": eid, "desde": anio_hoy + "-01-01", "hasta": hoy, "formato": "xlsx"})
        revisar("GET  /erp/contabilidad/flujo-efectivo (Excel)", r)
        if tid:
            ra = revisar("GET  /erp/contabilidad/auxiliar-tercero", await c.get(
                API + "/erp/contabilidad/auxiliar-tercero", params={
                    "empresa_id": eid, "tercero_id": tid, "desde": anio_hoy + "-01-01", "hasta": hoy}))
            if ra.status_code == 200 and not ra.json()["cuentas"]:
                fallos.append("el auxiliar del tercero de humo salió vacío")
        revisar("GET  /erp/contabilidad/auxiliar-tercero (sin tercero)", await c.get(
            API + "/erp/contabilidad/auxiliar-tercero", params={
                "empresa_id": eid, "desde": anio_hoy + "-01-01", "hasta": hoy}), (422,))
        rbt = revisar("GET  /erp/contabilidad/balance-tercero", await c.get(
            API + "/erp/contabilidad/balance-tercero", params={"empresa_id": eid, "hasta": hoy}))
        rbg = await c.get(API + "/erp/contabilidad/balance-comprobacion",
                          params={"empresa_id": eid, "hasta": hoy})
        if rbt.status_code == 200 and rbg.status_code == 200:
            if abs(rbt.json()["totales"]["debitos"] - rbg.json()["totales"]["mov_d"]) > 0.01:
                fallos.append("el balance por tercero no suma lo mismo que el balance de prueba")
        r = await c.get(API + "/erp/contabilidad/balance-comprobacion",
                        params={"empresa_id": eid, "hasta": hoy, "formato": "pdf"})
        revisar("GET  /erp/contabilidad/balance-comprobacion (PDF)", r)

        # ── Reportes fiscales: impuestos y retenciones, borradores 300 y 350 ──
        anio_n, mes_n = int(hoy[:4]), int(hoy[5:7])
        ri = revisar("GET  /erp/fiscal/impuestos-retenciones", await c.get(
            API + "/erp/fiscal/impuestos-retenciones",
            params={"empresa_id": eid, "desde": anio_hoy + "-01-01", "hasta": hoy}))
        if ri.status_code == 200:
            d = ri.json()
            print("      impuestos: %d filas de ventas, %d de compras · diferencia contra la contabilidad %s"
                  % (len(d["ventas"]), len(d["compras"]), d["diferencia_total"]))
        revisar("GET  /erp/fiscal/configuracion", await c.get(API + "/erp/fiscal/configuracion",
                                                             params={"empresa_id": eid}))
        r350 = revisar("GET  /erp/fiscal/formularios/350", await c.get(
            API + "/erp/fiscal/formularios/350", params={"empresa_id": eid, "anio": anio_n, "periodo": mes_n}))
        if r350.status_code == 200:
            ren = {x["renglon"]: x for x in r350.json()["renglones"]}
            if any(x["valor"] % 1000 for x in ren.values()):
                fallos.append("el 350 tiene renglones sin redondear a miles")
            print("      350 de %s-%02d: total retenciones %s" % (anio_n, mes_n, ren[136]["valor"]))
        r300 = revisar("GET  /erp/fiscal/formularios/300 (por fecha)", await c.get(
            API + "/erp/fiscal/formularios/300", params={"empresa_id": eid, "fecha": hoy}))
        if r300.status_code == 200:
            ren = {x["renglon"]: x for x in r300.json()["renglones"]}
            if ren[82]["valor"] and ren[83]["valor"]:
                fallos.append("el 300 tiene saldo a pagar y saldo a favor a la vez")
        r = await c.get(API + "/erp/fiscal/formularios/350",
                        params={"empresa_id": eid, "anio": anio_n, "periodo": mes_n, "formato": "pdf"})
        revisar("GET  /erp/fiscal/formularios/350 (PDF)", r)
        if r.status_code == 200 and not r.content.startswith(b"%PDF"):
            fallos.append("el PDF del 350 no es un PDF")
        revisar("GET  /erp/fiscal/formularios/350 (año sin estructura)", await c.get(
            API + "/erp/fiscal/formularios/350", params={"empresa_id": eid, "anio": 2001, "periodo": 1}), (422,))

        # ── Exógena y certificados de retención ──
        rf = revisar("GET  /erp/fiscal/exogena/formatos", await c.get(
            API + "/erp/fiscal/exogena/formatos", params={"empresa_id": eid, "anio": anio_n}))
        if rf.status_code == 200 and len(rf.json()) != 8:
            fallos.append("la exógena no lista los 8 formatos")
        rex = revisar("GET  /erp/fiscal/exogena/generar/1001", await c.get(
            API + "/erp/fiscal/exogena/generar/1001", params={"empresa_id": eid, "anio": anio_n}))
        if rex.status_code == 200:
            d = rex.json()
            print("      1001 de %s: %d filas · %d con error · %d movimientos sin tercero · XML %s"
                  % (anio_n, len(d["filas"]), d["filas_con_error"], len(d["errores"]),
                     "posible" if d["puede_xml"] else "bloqueado"))
        r = await c.get(API + "/erp/fiscal/exogena/generar/1001",
                        params={"empresa_id": eid, "anio": anio_n, "formato": "xlsx"})
        revisar("GET  /erp/fiscal/exogena/generar/1001 (Excel)", r)
        revisar("GET  /erp/fiscal/exogena/generar/2276", await c.get(
            API + "/erp/fiscal/exogena/generar/2276", params={"empresa_id": eid, "anio": anio_n}))
        revisar("POST /erp/fiscal/exogena/generar/1001/xml (sin plantilla)", await c.post(
            API + "/erp/fiscal/exogena/generar/1001/xml", json={"empresa_id": eid, "anio": anio_n}), (422,))
        rc = revisar("GET  /erp/fiscal/certificados/terceros", await c.get(
            API + "/erp/fiscal/certificados/terceros", params={
                "empresa_id": eid, "tipo": "RETEFUENTE", "desde": anio_hoy + "-01-01", "hasta": hoy}))
        if rc.status_code == 200:
            certificables = rc.json()
            print("      certificados de retención en la fuente: %d terceros" % len(certificables))
            if certificables:
                r = await c.get(API + "/erp/fiscal/certificados/pdf", params={
                    "empresa_id": eid, "tipo": "RETEFUENTE", "desde": anio_hoy + "-01-01", "hasta": hoy,
                    "tercero_id": certificables[0]["tercero_id"]})
                revisar("GET  /erp/fiscal/certificados/pdf", r)
                if r.status_code == 200 and not r.content.startswith(b"%PDF"):
                    fallos.append("el certificado no es un PDF")

        # ── Libros ──
        revisar("GET  /erp/contabilidad/balance-comprobacion",
                await c.get(API + "/erp/contabilidad/balance-comprobacion",
                            params={"empresa_id": eid, "hasta": hoy}))
        revisar("GET  /erp/contabilidad/libro-diario",
                await c.get(API + "/erp/contabilidad/libro-diario",
                            params={"empresa_id": eid, "desde": hoy, "hasta": hoy}))
        revisar("GET  /erp/contabilidad/estado-situacion",
                await c.get(API + "/erp/contabilidad/estado-situacion",
                            params={"empresa_id": eid, "hasta": hoy}))
        r = revisar("GET  /erp/contabilidad/estado-resultados",
                    await c.get(API + "/erp/contabilidad/estado-resultados",
                                params={"empresa_id": eid,
                                        "desde": hoy[:4] + "-01-01", "hasta": hoy}))
        if r.status_code == 200:
            d = r.json()
            print("      ingresos %s · costos %s · gastos %s"
                  % (d.get("total_ingresos"), d.get("total_costos"), d.get("total_gastos")))

        revisar("GET  /erp/auditoria",
                await c.get(API + "/erp/auditoria", params={"empresa_id": eid}))
        revisar("GET  /erp/contabilidad/eventos",
                await c.get(API + "/erp/contabilidad/eventos", params={"empresa_id": eid}))

    print()
    if fallos:
        print("FALLARON %d:" % len(fallos))
        for f in fallos:
            print("  - " + f)
        sys.exit(1)
    print("todo bien")


asyncio.run(principal())
