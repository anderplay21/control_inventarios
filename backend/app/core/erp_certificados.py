"""
Certificados de retención: lo que la empresa le practicó a cada tercero.

Fuente: las líneas de las cuentas de retención PRACTICADA (2365 en la fuente,
2367 IVA, 2368 ICA) con su tercero y su base. Las soportadas (1355) no entran:
esas las certifica quien retuvo. La autorretención (236575) tampoco: no se le
practica a un tercero.

Por concepto se toma la regla de la línea (`retencion_id`: concepto, tarifa y,
en ICA, el municipio); si la línea no la tiene, el nombre de la cuenta y la
tarifa implícita (valor / base).
"""
from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Dict, List, Optional

from sqlalchemy import and_, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import erp_motor
from app.core.erp_reportes import CERO, cuentas_de
from app.infrastructure.models.erp import ERPComprobante, ERPComprobanteLinea, ERPEmpresa
from app.infrastructure.models.erp_nucleo import ERPReglaImpuesto, ERPTercero
from app.infrastructure.models.erp_reportes import ERPCertificadoEnvio

TIPOS = {
    "RETEFUENTE": ("2365", "Certificado de retención en la fuente a título de renta"),
    "RETEIVA": ("2367", "Certificado de retención en la fuente a título de IVA"),
    "RETEICA": ("2368", "Certificado de retención a título de industria y comercio (ICA)"),
}
EXCLUIDAS = ("236575",)            # autorretenciones
LEYENDA = ("Este certificado no requiere firma autógrafa (artículo 10 del Decreto 836 de 1991; "
           "artículo 1.6.1.12.12 del Decreto 1625 de 2016).")


class ErrorCertificado(ValueError):
    pass


def _ids_cuentas(cuentas, tipo: str) -> List[int]:
    prefijo = TIPOS[tipo][0]
    return [c.id for c in cuentas.values() if c.codigo.startswith(prefijo) and not c.codigo.startswith(EXCLUIDAS)]


async def _agregado(db: AsyncSession, empresa_id: int, tipo: str, desde: date, hasta: date,
                    tercero_id: Optional[int] = None):
    if tipo not in TIPOS:
        raise ErrorCertificado(f"Tipo de certificado desconocido: {tipo}.")
    cuentas = await cuentas_de(db, empresa_id)
    ids = _ids_cuentas(cuentas, tipo)
    if not ids:
        return cuentas, []
    L, C = ERPComprobanteLinea, ERPComprobante
    condiciones = [C.empresa_id == empresa_id, C.estado.in_(erp_motor.ESTADOS_EN_LIBROS),
                   C.fecha >= desde, C.fecha <= hasta, func.coalesce(C.periodo, "").notlike("%-13"),
                   L.cuenta_id.in_(ids), L.tercero_id.isnot(None)]
    if tercero_id:
        condiciones.append(L.tercero_id == tercero_id)
    base_signada = case((L.credito >= L.debito, func.coalesce(L.base, 0)), else_=-func.coalesce(L.base, 0))
    r = await db.execute(
        select(L.tercero_id, L.cuenta_id, L.retencion_id, func.sum(L.debito), func.sum(L.credito),
               func.sum(base_signada))
        .join(C, C.id == L.comprobante_id).where(and_(*condiciones))
        .group_by(L.tercero_id, L.cuenta_id, L.retencion_id))
    return cuentas, [(t, c, rid, Decimal(str(d or 0)), Decimal(str(cr or 0)), Decimal(str(b or 0)))
                     for t, c, rid, d, cr, b in r.all()]


async def terceros_con_retencion(db: AsyncSession, empresa_id: int, tipo: str, desde: date, hasta: date) -> List[dict]:
    _, filas = await _agregado(db, empresa_id, tipo, desde, hasta)
    totales: Dict[int, Decimal] = {}
    for t, _c, _r, d, cr, _b in filas:
        totales[t] = totales.get(t, CERO) + (cr - d)
    ids = [t for t, v in totales.items() if v > 0]
    if not ids:
        return []
    terceros = {t.id: t for t in (await db.execute(select(ERPTercero).where(ERPTercero.id.in_(ids)))).scalars()}
    envios = {}
    for e in (await db.execute(select(ERPCertificadoEnvio).where(
            ERPCertificadoEnvio.empresa_id == empresa_id, ERPCertificadoEnvio.tipo == tipo,
            ERPCertificadoEnvio.desde == desde, ERPCertificadoEnvio.hasta == hasta,
            ERPCertificadoEnvio.tercero_id.in_(ids)).order_by(ERPCertificadoEnvio.id))).scalars():
        envios[e.tercero_id] = e
    salida = []
    for tid in ids:
        t, e = terceros[tid], envios.get(tid)
        salida.append({"tercero_id": tid, "nombre": t.razon_social, "identificacion": t.numero_identificacion,
                       "email": t.email, "total": totales[tid],
                       "ultimo_envio": None if e is None else {"estado": e.estado, "email": e.email,
                                                               "fecha": e.created_at, "error": e.error}})
    return sorted(salida, key=lambda x: x["nombre"])


@dataclass
class Concepto:
    concepto: str
    municipio: Optional[str]
    base: Decimal
    tarifa: Optional[Decimal]
    valor: Decimal


async def datos_certificado(db: AsyncSession, empresa_id: int, tipo: str, desde: date, hasta: date,
                            tercero_id: int, ciudad: Optional[str] = None) -> dict:
    tercero = await db.get(ERPTercero, tercero_id)
    if tercero is None or tercero.empresa_id != empresa_id:
        raise ErrorCertificado("Ese tercero no existe en la empresa.")
    cuentas, filas = await _agregado(db, empresa_id, tipo, desde, hasta, tercero_id)
    reglas = {r.id: r for r in (await db.execute(select(ERPReglaImpuesto).where(
        ERPReglaImpuesto.id.in_({f[2] for f in filas if f[2]})))).scalars()} if filas else {}
    grupos: Dict[tuple, Dict[str, Decimal]] = {}
    tarifas: Dict[tuple, Optional[Decimal]] = {}
    for _t, cuenta_id, rid, d, cr, b in filas:
        regla = reglas.get(rid)
        nombre = regla.concepto if regla else cuentas[cuenta_id].nombre
        municipio = (regla.codigo_municipio or "Sin municipio") if tipo == "RETEICA" and regla else (
            "Sin municipio" if tipo == "RETEICA" else None)
        clave = (municipio or "", nombre)
        g = grupos.setdefault(clave, {"base": CERO, "valor": CERO})
        g["base"] += b
        g["valor"] += cr - d
        if regla is not None:
            tarifas[clave] = Decimal(str(regla.tarifa))
    conceptos = []
    for (municipio, nombre), g in sorted(grupos.items()):
        if g["valor"] == 0 and g["base"] == 0:
            continue
        tarifa = tarifas.get((municipio, nombre))
        if tarifa is None and g["base"]:
            tarifa = (g["valor"] / g["base"] * 100).quantize(Decimal("0.01"))
        conceptos.append(Concepto(nombre, municipio or None, g["base"], tarifa, g["valor"]))
    emp = await db.get(ERPEmpresa, empresa_id)
    return {"tipo": tipo, "titulo": TIPOS[tipo][1], "desde": desde, "hasta": hasta,
            "agente": {"razon_social": emp.razon_social, "nit": emp.nit, "direccion": emp.direccion or "",
                       "ciudad": emp.ciudad or ""},
            "tercero": {"id": tercero.id, "nombre": tercero.razon_social,
                        "identificacion": tercero.numero_identificacion,
                        "dv": tercero.digito_verificacion, "tipo_identificacion": tercero.tipo_identificacion,
                        "direccion": tercero.direccion or "", "email": tercero.email},
            "conceptos": [c.__dict__ for c in conceptos],
            "total_base": sum((c.base for c in conceptos), CERO),
            "total": sum((c.valor for c in conceptos), CERO),
            "ciudad": ciudad or emp.ciudad or "", "fecha_expedicion": date.today(), "leyenda": LEYENDA}


def _pesos(v: Decimal) -> str:
    return f"$ {v:,.0f}".replace(",", ".")


def pdf_certificado(d: dict, leyenda: Optional[str] = None) -> bytes:
    from fpdf import FPDF
    from app.core.erp_exportar import _t

    pdf = FPDF(format="A4", unit="mm")
    pdf.set_auto_page_break(True, margin=15)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 13)
    pdf.multi_cell(0, 7, _t(d["titulo"]), align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(0, 5, _t(f"Período: {d['desde'].isoformat()} a {d['hasta'].isoformat()}"), align="C",
             new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)

    def bloque(titulo, filas):
        pdf.set_font("Helvetica", "B", 9)
        pdf.set_fill_color(226, 232, 240)
        pdf.cell(0, 6, _t(titulo), fill=True, new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9)
        for etiqueta, valor in filas:
            pdf.cell(45, 5, _t(etiqueta))
            pdf.cell(0, 5, _t(valor), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)

    a, t = d["agente"], d["tercero"]
    bloque("Agente retenedor", [("Razón social", a["razon_social"]), ("NIT", a["nit"]),
                                ("Dirección", a["direccion"])])
    ident = t["identificacion"] + (f"-{t['dv']}" if t.get("dv") else "")
    bloque("Retenido", [("Nombre o razón social", t["nombre"]),
                        (t["tipo_identificacion"] or "Identificación", ident), ("Dirección", t["direccion"])])

    ica = d["tipo"] == "RETEICA"
    anchos = [50, 55, 30, 20, 35] if ica else [95, 35, 20, 40]
    titulos = (["Municipio", "Concepto"] if ica else ["Concepto"]) + ["Base", "Tarifa", "Valor retenido"]
    pdf.set_font("Helvetica", "B", 8)
    for ti, an in zip(titulos, anchos):
        pdf.cell(an, 6, _t(ti), border=1, align="C", fill=True)
    pdf.ln()
    pdf.set_font("Helvetica", "", 8)
    for c in d["conceptos"]:
        celdas = ([c["municipio"] or ""] if ica else []) + [c["concepto"], _pesos(c["base"]),
                                                            "" if c["tarifa"] is None else f"{c['tarifa']:g} %",
                                                            _pesos(c["valor"])]
        for i, (v, an) in enumerate(zip(celdas, anchos)):
            texto = v
            while texto and pdf.get_string_width(_t(texto)) > an - 2:
                texto = texto[:-1]
            pdf.cell(an, 5.5, _t(texto), border=1, align="L" if i < (2 if ica else 1) else "R")
        pdf.ln()
    pdf.set_font("Helvetica", "B", 8)
    pdf.cell(sum(anchos[:-3]), 6, "Total", border=1)
    pdf.cell(anchos[-3], 6, _t(_pesos(d["total_base"])), border=1, align="R")
    pdf.cell(anchos[-2], 6, "", border=1)
    pdf.cell(anchos[-1], 6, _t(_pesos(d["total"])), border=1, align="R")
    pdf.ln(10)
    pdf.set_font("Helvetica", "", 9)
    pdf.multi_cell(0, 5, _t(f"Las retenciones se consignaron en la ciudad de {d['ciudad'] or '—'}. "
                           f"Fecha de expedición: {d['fecha_expedicion'].isoformat()}."),
                   new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    pdf.set_font("Helvetica", "I", 8)
    pdf.multi_cell(0, 4.5, _t(leyenda if leyenda is not None else d["leyenda"]), new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def nombre_archivo(d: dict) -> str:
    return f"certificado_{d['tipo'].lower()}_{d['tercero']['identificacion']}_{d['desde']}_{d['hasta']}.pdf"


async def zip_certificados(db: AsyncSession, empresa_id: int, tipo: str, desde: date, hasta: date,
                           terceros: List[int], ciudad: Optional[str] = None,
                           leyenda: Optional[str] = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for tid in terceros:
            d = await datos_certificado(db, empresa_id, tipo, desde, hasta, tid, ciudad)
            z.writestr(nombre_archivo(d), pdf_certificado(d, leyenda))
    return buf.getvalue()


async def enviar(db: AsyncSession, empresa_id: int, tipo: str, desde: date, hasta: date, terceros: List[int],
                 usuario: str, ciudad: Optional[str] = None, leyenda: Optional[str] = None) -> dict:
    """Envía cada certificado al correo del tercero y deja constancia de cada
    intento. Sin correo: «SIN_CORREO»; si el servidor falla: «ERROR»."""
    from app.core import mensajeria

    resumen = {"enviados": 0, "sin_correo": 0, "errores": 0, "detalle": []}
    for tid in terceros:
        d = await datos_certificado(db, empresa_id, tipo, desde, hasta, tid, ciudad)
        email = (d["tercero"]["email"] or "").strip()
        estado, error = "ENVIADO", None
        if not email:
            estado, error = "SIN_CORREO", "El tercero no tiene correo registrado."
        else:
            try:
                await mensajeria.correo(
                    email, f"{d['titulo']} · {d['agente']['razon_social']}",
                    f"Adjuntamos el {d['titulo'].lower()} del período {d['desde']} a {d['hasta']}.\n\n"
                    f"{d['agente']['razon_social']} · NIT {d['agente']['nit']}",
                    pdf_certificado(d, leyenda), nombre_archivo(d), "application/pdf")
            except Exception as e:                           # noqa: BLE001 — se registra y se sigue
                estado, error = "ERROR", str(e)[:500]
        db.add(ERPCertificadoEnvio(empresa_id=empresa_id, tercero_id=tid, tipo=tipo, desde=desde, hasta=hasta,
                                   email=email or None, estado=estado, error=error, usuario=usuario))
        clave = {"ENVIADO": "enviados", "SIN_CORREO": "sin_correo", "ERROR": "errores"}[estado]
        resumen[clave] += 1
        resumen["detalle"].append({"tercero_id": tid, "nombre": d["tercero"]["nombre"], "email": email or None,
                                   "estado": estado, "error": error})
    await db.flush()
    return resumen
