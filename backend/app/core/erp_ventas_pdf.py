"""
PDF de la factura de venta del ERP.

Lleva lo que el cliente y la DIAN esperan ver: emisor, número, cliente, líneas,
totales, retenciones, la resolución que autoriza la numeración y el CUFE. Las
notas internas no se imprimen; las notas del documento sí.
"""
from decimal import Decimal

from fpdf import FPDF


def _t(texto) -> str:
    """Helvetica solo trae Latin-1: lo que no quepa se reemplaza en vez de fallar."""
    return str(texto if texto is not None else "").encode("latin-1", "replace").decode("latin-1")


def _plata(valor, moneda="COP") -> str:
    v = Decimal(str(valor or 0)).quantize(Decimal("0.01"))
    entero, dec = f"{v:,.2f}".split(".")
    return f"{moneda} {entero.replace(',', '.')},{dec}"


def pdf_factura(det, empresa, firma: str = None) -> bytes:
    """`det` es el detalle de la factura (FacturaDetalle); `empresa`, el emisor;
    `firma`, la ruta de la imagen de la firma si la hay."""
    mon = det.moneda or "COP"
    pdf = FPDF(format="A4", unit="mm")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    titulo = ("DOCUMENTO EQUIVALENTE POS" if det.tipo_documento == "TICKET"
              else "FACTURA ELECTRÓNICA DE VENTA")
    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(0, 7, _t(empresa.razon_social), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(0, 5, _t(f"NIT {empresa.nit}"), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 6, _t(f"{titulo} N.º {det.numero}"), new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "", 9)
    for etiqueta, valor in (
        ("Fecha", det.fecha.isoformat()), ("Vence", det.fecha_vencimiento.isoformat()),
        ("Cliente", det.cliente_nombre), ("Identificación", det.cliente_nit or "Consumidor final"),
        ("Correo", det.cliente_email or ""), ("Forma de pago", det.forma_pago or ""),
        ("Medio de pago", det.medio_pago or ""), ("Remisión", det.remision or ""),
    ):
        if valor:
            pdf.cell(35, 5, _t(etiqueta + ":"))
            pdf.cell(0, 5, _t(valor), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)

    # Líneas
    anchos = (25, 70, 15, 25, 15, 40)
    pdf.set_font("Helvetica", "B", 8)
    for ancho, titulo_col in zip(anchos, ("Referencia", "Descripción", "Cant.", "Precio", "Desc.%", "Total")):
        pdf.cell(ancho, 6, _t(titulo_col), border=1)
    pdf.ln()
    pdf.set_font("Helvetica", "", 8)
    for ln in det.lineas:
        valores = (ln.referencia or "", ln.descripcion[:60], f"{Decimal(ln.cantidad):g}",
                   _plata(ln.precio_unitario, ""), f"{Decimal(ln.descuento_pct or 0):g}",
                   _plata(ln.total, mon))
        for ancho, v in zip(anchos, valores):
            pdf.cell(ancho, 6, _t(v), border=1)
        pdf.ln()
    pdf.ln(2)

    # Totales
    retenciones = Decimal(det.retencion_fuente) + Decimal(det.retencion_ica) + Decimal(det.retencion_iva)
    filas = [("Subtotal", det.subtotal + det.descuento), ("Descuentos", det.descuento),
             ("Impuestos", det.total_impuestos), ("Total", det.total)]
    if retenciones:
        filas += [("Retenciones", retenciones), ("Neto a pagar", det.total - retenciones)]
    pdf.set_font("Helvetica", "", 9)
    for etiqueta, valor in filas:
        pdf.cell(150, 5, _t(etiqueta), align="R")
        pdf.cell(40, 5, _t(_plata(valor, mon)), align="R", new_x="LMARGIN", new_y="NEXT")

    if det.observaciones:
        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(0, 5, "Notas", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9)
        pdf.multi_cell(0, 5, _t(det.observaciones), new_x="LMARGIN", new_y="NEXT")

    if firma:
        import os
        if os.path.isfile(firma):
            pdf.ln(3)
            pdf.image(firma, w=45)
            pdf.set_font("Helvetica", "", 8)
            pdf.cell(0, 4, "Firma", new_x="LMARGIN", new_y="NEXT")

    pdf.ln(4)
    pdf.set_font("Helvetica", "", 7)
    if det.resolucion:
        r = det.resolucion
        pdf.multi_cell(0, 4, _t(
            f"Resolución DIAN {r.numero_resolucion} del {r.fecha_resolucion.isoformat()}, "
            f"numeración {r.prefijo}{r.desde} a {r.prefijo}{r.hasta}, vigente del "
            f"{r.vigencia_desde.isoformat()} al {r.vigencia_hasta.isoformat()}."),
            new_x="LMARGIN", new_y="NEXT")
    if det.cufe:
        pdf.multi_cell(0, 4, _t(f"{'CUDE' if det.tipo_documento == 'TICKET' else 'CUFE'}: {det.cufe}"),
                       new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


TIPO_INGRESO = {"PAGO_FACTURA": "Pago a factura", "ANTICIPO": "Anticipo", "OTROS": "Otros ingresos"}


def pdf_recibo(det, empresa) -> bytes:
    """PDF del recibo de caja. `det` es el detalle del recibo (ReciboDetalle).

    Lleva las notas y detalles adicionales; los comentarios y recordatorios son
    internos y NUNCA se imprimen.
    """
    mon = det.moneda or "COP"
    pdf = FPDF(format="A4", unit="mm")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(0, 7, _t(empresa.razon_social), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(0, 5, _t(f"NIT {empresa.nit}"), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    pdf.set_font("Helvetica", "B", 11)
    titulo = f"RECIBO DE CAJA N.º {det.numero}"
    if det.estado == "ANULADO":
        titulo += "  (ANULADO)"
    pdf.cell(0, 6, _t(titulo), new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "", 9)
    for etiqueta, valor in (
        ("Fecha", det.fecha.isoformat()), ("Recibido de", det.cliente_nombre),
        ("Identificación", det.cliente_nit or ""), ("Tipo de ingreso", TIPO_INGRESO.get(det.tipo_ingreso, "")),
        ("Cuenta", det.cuenta_bancaria or ""), ("Forma de pago", det.forma_pago or ""),
        ("Medio de pago", det.medio_pago or ""), ("Referencia", det.referencia or ""),
    ):
        if valor:
            pdf.cell(35, 5, _t(etiqueta + ":"))
            pdf.cell(0, 5, _t(valor), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)

    def tabla(titulos, anchos, filas):
        pdf.set_font("Helvetica", "B", 8)
        for ancho, t in zip(anchos, titulos):
            pdf.cell(ancho, 6, _t(t), border=1)
        pdf.ln()
        pdf.set_font("Helvetica", "", 8)
        for fila in filas:
            for ancho, v in zip(anchos, fila):
                pdf.cell(ancho, 6, _t(v), border=1)
            pdf.ln()
        pdf.ln(2)

    if det.facturas:
        tabla(("Factura", "Fecha", "Valor aplicado"), (60, 40, 50),
              [(f.factura_numero, f.factura_fecha.isoformat() if f.factura_fecha else "",
                _plata(f.monto, mon)) for f in det.facturas])
    if det.lineas_otros:
        tabla(("Cuenta", "Descripción", "Valor"), (60, 80, 50),
              [(f"{l.cuenta_codigo} {l.cuenta_nombre}"[:40], (l.descripcion or "")[:50],
                _plata(l.valor, mon)) for l in det.lineas_otros])
    if det.tipo_ingreso == "ANTICIPO":
        pdf.cell(0, 5, _t("Anticipo recibido del cliente, a aplicar a facturas futuras."),
                 new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)
    if det.retenciones:
        tabla(("Retención", "Concepto", "Base", "%", "Valor"), (45, 50, 35, 20, 40),
              [(r.nombre, r.concepto or "", _plata(r.base, ""), f"{Decimal(r.porcentaje):g}",
                _plata(r.valor, mon)) for r in det.retenciones])

    pdf.set_font("Helvetica", "", 9)
    filas = [("Valor recibido", det.valor_bruto)]
    if Decimal(det.total_retenciones or 0):
        filas += [("Retenciones", det.total_retenciones), ("Neto recibido", det.valor_neto)]
    for etiqueta, valor in filas:
        pdf.cell(150, 5, _t(etiqueta), align="R")
        pdf.cell(40, 5, _t(_plata(valor, mon)), align="R", new_x="LMARGIN", new_y="NEXT")

    if det.notas_adicionales:
        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(0, 5, "Notas", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9)
        pdf.multi_cell(0, 5, _t(det.notas_adicionales), new_x="LMARGIN", new_y="NEXT")
    if det.estado == "ANULADO" and det.anulado_motivo:
        pdf.ln(2)
        pdf.set_font("Helvetica", "", 8)
        pdf.multi_cell(0, 4, _t(f"Anulado: {det.anulado_motivo}"), new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


TIPO_EGRESO = {"PAGO_FACTURA": "Pago a facturas de proveedor", "ANTICIPO": "Anticipo a proveedor",
               "CUENTAS": "Pago a cuentas contables"}


def pdf_egreso(det, empresa) -> bytes:
    """PDF del comprobante de egreso. `det` es el detalle del egreso
    (EgresoDetalle).

    Lleva las notas para el proveedor y un espacio de firma de recibido; los
    comentarios internos NUNCA se imprimen.
    """
    mon = det.moneda or "COP"
    pdf = FPDF(format="A4", unit="mm")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(0, 7, _t(empresa.razon_social), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(0, 5, _t(f"NIT {empresa.nit}"), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    pdf.set_font("Helvetica", "B", 11)
    titulo = f"COMPROBANTE DE EGRESO N.º {det.numero}"
    if det.estado == "ANULADO":
        titulo += "  (ANULADO)"
    pdf.cell(0, 6, _t(titulo), new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "", 9)
    for etiqueta, valor in (
        ("Fecha", det.fecha.isoformat()), ("Pagado a", det.proveedor_nombre),
        ("Identificación", det.proveedor_nit or ""), ("Tipo de egreso", TIPO_EGRESO.get(det.tipo_egreso, "")),
        ("Cuenta", det.cuenta_bancaria or ""), ("Forma de pago", det.forma_pago or ""),
        ("Medio de pago", det.medio_pago or ""), ("Referencia", det.referencia or ""),
        ("Comprobante contable", det.comprobante_numero or ""),
    ):
        if valor:
            pdf.cell(40, 5, _t(etiqueta + ":"))
            pdf.cell(0, 5, _t(valor), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)

    def tabla(titulos, anchos, filas):
        pdf.set_font("Helvetica", "B", 8)
        for ancho, t in zip(anchos, titulos):
            pdf.cell(ancho, 6, _t(t), border=1)
        pdf.ln()
        pdf.set_font("Helvetica", "", 8)
        for fila in filas:
            for ancho, v in zip(anchos, fila):
                pdf.cell(ancho, 6, _t(v), border=1)
            pdf.ln()
        pdf.ln(2)

    if det.facturas:
        tabla(("Factura", "Fecha", "Valor pagado"), (60, 40, 50),
              [(f.factura_numero, f.factura_fecha.isoformat() if f.factura_fecha else "",
                _plata(f.monto, mon)) for f in det.facturas])
    if det.lineas:
        tabla(("Cuenta", "Descripción", "Cant.", "Subtotal", "IVA"), (55, 60, 15, 30, 30),
              [(f"{l.cuenta_codigo} {l.cuenta_nombre}"[:34], (l.descripcion or "")[:38],
                f"{Decimal(l.cantidad):g}", _plata(l.subtotal, ""), _plata(l.valor_impuesto, ""))
               for l in det.lineas])
    if det.tipo_egreso == "ANTICIPO":
        pdf.cell(0, 5, _t("Anticipo entregado al proveedor, a legalizar con sus facturas."),
                 new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)
    if det.retenciones:
        tabla(("Retención", "Concepto", "Base", "%", "Valor"), (45, 55, 35, 20, 35),
              [(r.nombre + (" (asumida)" if r.asumida else ""), (r.concepto or "")[:32],
                _plata(r.base, ""), f"{Decimal(r.porcentaje):g}", _plata(r.valor, mon))
               for r in det.retenciones])

    pdf.set_font("Helvetica", "", 9)
    filas = [("Valor bruto", det.valor_bruto)]
    if Decimal(det.total_retenciones or 0):
        filas.append(("Retenciones", det.total_retenciones))
    if Decimal(det.total_asumidas or 0):
        filas.append(("Retenciones asumidas por la empresa", det.total_asumidas))
    filas.append(("Neto pagado", det.valor_neto))
    for etiqueta, valor in filas:
        pdf.cell(150, 5, _t(etiqueta), align="R")
        pdf.cell(40, 5, _t(_plata(valor, mon)), align="R", new_x="LMARGIN", new_y="NEXT")

    if det.notas_adicionales:
        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(0, 5, "Notas", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9)
        pdf.multi_cell(0, 5, _t(det.notas_adicionales), new_x="LMARGIN", new_y="NEXT")
    if det.estado == "ANULADO" and det.anulado_motivo:
        pdf.ln(2)
        pdf.set_font("Helvetica", "", 8)
        pdf.multi_cell(0, 4, _t(f"Anulado: {det.anulado_motivo}"), new_x="LMARGIN", new_y="NEXT")

    # Firma de recibido del proveedor.
    pdf.ln(18)
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(80, 5, "_" * 40, new_x="RIGHT")
    pdf.cell(20, 5, "")
    pdf.cell(80, 5, "_" * 40, new_x="LMARGIN", new_y="NEXT")
    pdf.cell(80, 5, _t("Elaboró"), new_x="RIGHT")
    pdf.cell(20, 5, "")
    pdf.cell(80, 5, _t("Recibido (firma, nombre e identificación)"), new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def pdf_documento_compra(det, empresa, nota=None) -> bytes:
    """PDF de la factura de compra (de uso interno), del documento soporte o,
    con `nota`, de su nota de ajuste. `det` es el FacturaDetalle.

    En el documento soporte la empresa es el ADQUIRIENTE y quien emite el
    documento; el proveedor es el vendedor no obligado a facturar. Lleva la
    resolución, el número y el CUDS.
    """
    soporte = det.tipo_documento == "DOCUMENTO_SOPORTE"
    mon = det.moneda or "COP"
    pdf = FPDF(format="A4", unit="mm")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(0, 7, _t(empresa.razon_social), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(0, 5, _t(f"NIT {empresa.nit}" + ("  ·  Adquiriente" if soporte else "")), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    pdf.set_font("Helvetica", "B", 11)
    if nota is not None:
        titulo = f"NOTA DE AJUSTE AL DOCUMENTO SOPORTE N.º {nota.numero_proveedor}"
    elif soporte:
        titulo = (f"DOCUMENTO SOPORTE EN ADQUISICIONES EFECTUADAS A NO OBLIGADOS A FACTURAR "
                  f"N.º {det.numero_proveedor}")
    else:
        titulo = f"FACTURA DE COMPRA {det.numero_proveedor} (registro interno {det.numero_interno or det.id})"
    anulado = (nota.estado if nota is not None else det.estado) in ("ANULADA",)
    pdf.multi_cell(0, 6, _t(titulo + ("  (ANULADO)" if anulado else "")), new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "", 9)
    datos = [("Fecha", (nota.fecha if nota is not None else det.fecha).isoformat()),
             ("Vendedor" if soporte else "Proveedor", det.proveedor_nombre),
             ("Identificación", det.proveedor_nit or "")]
    if nota is not None:
        datos += [("Documento soporte", det.numero_proveedor), ("Motivo", nota.motivo or "")]
    else:
        datos += [("Vence", det.fecha_vencimiento.isoformat()), ("Forma de pago", det.forma_pago or ""),
                  ("Medio de pago", det.medio_pago or "")]
    if soporte:
        datos += [("Resolución", det.resolucion or ""),
                  ("CUDS", (nota.cufe if nota is not None else det.cufe) or ""),
                  ("Estado DIAN", "Por transmitir")]
    elif det.cufe:
        datos.append(("CUFE del proveedor", det.cufe))
    datos.append(("Comprobante contable", (nota.comprobante_numero if nota is not None else det.comprobante_numero) or ""))
    for etiqueta, valor in datos:
        if valor:
            pdf.cell(40, 5, _t(etiqueta + ":"))
            pdf.multi_cell(0, 5, _t(valor), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)

    def tabla(titulos, anchos, filas):
        pdf.set_font("Helvetica", "B", 8)
        for ancho, t in zip(anchos, titulos):
            pdf.cell(ancho, 6, _t(t), border=1)
        pdf.ln()
        pdf.set_font("Helvetica", "", 8)
        for fila in filas:
            for ancho, v in zip(anchos, fila):
                pdf.cell(ancho, 6, _t(v), border=1)
            pdf.ln()
        pdf.ln(2)

    if nota is not None:
        tabla(("Descripción", "Cant.", "Valor unit.", "Subtotal", "Impuesto"), (75, 15, 35, 35, 30),
              [(str(l["descripcion"])[:45], f"{Decimal(l['cantidad']):g}", _plata(l["precio_unitario"], ""),
                _plata(l["subtotal"], ""), _plata(l["valor_impuesto"], "")) for l in nota.lineas])
        retenciones, sub, imp, ret, total = (nota.retenciones, nota.subtotal, nota.total_impuestos,
                                             nota.total_retenciones, nota.valor_neto)
    else:
        tabla(("Descripción", "Cant.", "Valor unit.", "Desc.%", "Subtotal", "Impuesto"), (65, 15, 30, 15, 35, 30),
              [((l.descripcion or "")[:40], f"{Decimal(l.cantidad):g}", _plata(l.precio_unitario, ""),
                f"{Decimal(l.descuento_pct):g}", _plata(l.subtotal, ""), _plata(l.valor_impuesto, ""))
               for l in det.lineas])
        retenciones, sub, imp, ret, total = (det.retenciones, det.subtotal, det.total_impuestos,
                                             det.retenciones_total, det.neto_pagar)
    if retenciones:
        tabla(("Retención", "Concepto", "Base", "%", "Valor"), (45, 55, 35, 20, 35),
              [(r.nombre + (" (asumida)" if r.asumida else ""), (r.concepto or "")[:32], _plata(r.base, ""),
                f"{Decimal(r.porcentaje):g}", _plata(r.valor, mon)) for r in retenciones])

    pdf.set_font("Helvetica", "", 9)
    for etiqueta, valor in (("Subtotal", sub), ("Impuestos", imp), ("Retenciones", ret),
                            ("Neto" if nota is not None else "Neto a pagar", total)):
        if etiqueta in ("Impuestos", "Retenciones") and not Decimal(valor or 0):
            continue
        pdf.cell(150, 5, _t(etiqueta), align="R")
        pdf.cell(40, 5, _t(_plata(valor, mon)), align="R", new_x="LMARGIN", new_y="NEXT")
    if nota is None and det.notas:
        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(0, 5, "Notas", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9)
        pdf.multi_cell(0, 5, _t(det.notas), new_x="LMARGIN", new_y="NEXT")
    if soporte:
        pdf.ln(3)
        pdf.set_font("Helvetica", "", 7)
        pdf.multi_cell(0, 4, _t("Documento soporte (Resolución DIAN 000167 de 2021). Pendiente de transmisión a la "
                                "DIAN por el proveedor tecnológico."), new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())
