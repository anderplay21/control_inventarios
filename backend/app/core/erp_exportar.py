"""
Exportación de una `TablaReporte` a Excel y PDF.

Los dos archivos salen de la misma tabla que ve la pantalla. En Excel los
importes son números (formato `#,##0`), no texto: se tienen que poder sumar.
"""
from __future__ import annotations

import io
import re
from datetime import datetime
from decimal import Decimal
from typing import Optional

from fastapi import HTTPException
from fastapi.responses import Response

from app.core.erp_reportes import TablaReporte

MAX_FILAS_PDF = 20_000
TIPOS = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
}


def _ahora() -> str:
    """Hora de Bogotá (UTC-5, sin horario de verano)."""
    from datetime import timedelta, timezone
    return (datetime.now(timezone.utc) - timedelta(hours=5)).strftime("%Y-%m-%d %H:%M")


def _numero(v) -> Optional[float]:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float, Decimal)):
        return float(v)
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _concepto(f) -> str:
    sangria = "  " * max(f.nivel, 0)
    return f"{sangria}{f.codigo} {f.nombre}" if f.codigo else f"{sangria}{f.nombre}"


# ─── Excel ────────────────────────────────────────────────────────────────────

def a_xlsx(tabla: TablaReporte) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = re.sub(r"[\[\]\*\?/\\:]", "", tabla.titulo)[:31] or "Reporte"
    negrita = Font(bold=True)
    ws.append([tabla.empresa.get("razon_social", "")])
    ws.append([f"NIT {tabla.empresa.get('nit', '')}"])
    ws.append([tabla.titulo])
    for filtro in tabla.filtros:
        ws.append([filtro])
    ws.append([f"Generado: {_ahora()}"])
    for fila in range(1, 4):
        ws.cell(fila, 1).font = Font(bold=True, size=12 if fila == 3 else 11)
    ws.append([])

    encabezado = [tabla.titulo_concepto] + [c.titulo for c in tabla.columnas]
    ws.append(encabezado)
    fila_enc = ws.max_row
    relleno = PatternFill("solid", fgColor="E2E8F0")
    for col in range(1, len(encabezado) + 1):
        celda = ws.cell(fila_enc, col)
        celda.font, celda.fill = negrita, relleno
        celda.alignment = Alignment(horizontal="center")

    for f in tabla.filas:
        fila = [_concepto(f)]
        for c in tabla.columnas:
            v = f.valores.get(c.clave)
            if c.tipo == "porcentaje":
                n = _numero(v)
                fila.append(None if n is None else n / 100)
            elif c.tipo == "moneda":
                fila.append(_numero(v))
            else:
                fila.append("" if v is None else str(v))
        ws.append(fila)
        r = ws.max_row
        for i, c in enumerate(tabla.columnas, start=2):
            celda = ws.cell(r, i)
            if c.tipo == "moneda":
                celda.number_format = "#,##0;-#,##0"
            elif c.tipo == "porcentaje":
                celda.number_format = "0.0%"
        if f.es_total or f.es_titulo:
            for i in range(1, len(fila) + 1):
                ws.cell(r, i).font = negrita

    ws.freeze_panes = ws.cell(fila_enc + 1, 2)
    ws.column_dimensions["A"].width = 48
    for i, c in enumerate(tabla.columnas, start=2):
        ws.column_dimensions[ws.cell(fila_enc, i).column_letter].width = 10 if c.tipo == "porcentaje" else 18
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ─── PDF ──────────────────────────────────────────────────────────────────────

def _t(texto) -> str:
    return str(texto if texto is not None else "").encode("latin-1", "replace").decode("latin-1")


def _formato(v, tipo: str) -> str:
    if tipo == "texto":
        return "" if v is None else str(v)
    n = _numero(v)
    if n is None:
        return ""
    if tipo == "porcentaje":
        return f"{n:,.1f}%".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{n:,.0f}".replace(",", ".")


def a_pdf(tabla: TablaReporte) -> bytes:
    if len(tabla.filas) > MAX_FILAS_PDF:
        raise HTTPException(422, f"El reporte tiene {len(tabla.filas):,} filas; el PDF admite hasta "
                                 f"{MAX_FILAS_PDF:,}. Descárguelo en Excel.".replace(",", "."))
    from fpdf import FPDF

    horizontal = len(tabla.columnas) > 6
    generado = _ahora()

    class PDF(FPDF):
        def footer(self):
            self.set_y(-10)
            self.set_font("Helvetica", "", 7)
            self.cell(0, 5, _t(f"Generado {generado} · Página {self.page_no()}/{{nb}}"), align="R")

    pdf = PDF(orientation="L" if horizontal else "P", format="A4", unit="mm")
    pdf.alias_nb_pages()
    pdf.set_auto_page_break(True, margin=14)
    pdf.add_page()
    ancho_util = pdf.w - pdf.l_margin - pdf.r_margin
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 6, _t(tabla.empresa.get("razon_social", "")), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(0, 5, _t(f"NIT {tabla.empresa.get('nit', '')}"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 6, _t(tabla.titulo), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 8)
    for filtro in tabla.filtros:
        pdf.cell(0, 4, _t(filtro), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    anchos_num = [14 if c.tipo == "porcentaje" else 28 for c in tabla.columnas]
    concepto = max(ancho_util - sum(anchos_num), 50)
    if concepto + sum(anchos_num) > ancho_util:
        escala = (ancho_util - concepto) / sum(anchos_num)
        anchos_num = [a * escala for a in anchos_num]

    def encabezado():
        pdf.set_font("Helvetica", "B", 7)
        pdf.set_fill_color(226, 232, 240)
        pdf.cell(concepto, 5, _t(tabla.titulo_concepto), border=1, fill=True)
        for c, a in zip(tabla.columnas, anchos_num):
            pdf.cell(a, 5, _t(c.titulo), border=1, align="C", fill=True)
        pdf.ln()

    encabezado()
    for f in tabla.filas:
        if pdf.will_page_break(5):
            pdf.add_page()
            encabezado()
        pdf.set_font("Helvetica", "B" if (f.es_total or f.es_titulo) else "", 7)
        texto = _concepto(f)
        while texto and pdf.get_string_width(_t(texto)) > concepto - 2:
            texto = texto[:-1]
        pdf.cell(concepto, 4.5, _t(texto), border="B")
        for c, a in zip(tabla.columnas, anchos_num):
            pdf.cell(a, 4.5, _t(_formato(f.valores.get(c.clave), c.tipo)), border="B",
                     align="L" if c.tipo == "texto" else "R")
        pdf.ln()
    return bytes(pdf.output())


# ─── Respuesta HTTP ───────────────────────────────────────────────────────────

def respuesta(tabla: TablaReporte, formato: str, nombre: str) -> Response:
    """El archivo del formato pedido (`xlsx` o `pdf`) con su nombre."""
    if formato not in TIPOS:
        raise HTTPException(422, "Formato no soportado: use json, xlsx o pdf.")
    contenido = a_xlsx(tabla) if formato == "xlsx" else a_pdf(tabla)
    archivo = re.sub(r"[^A-Za-z0-9_-]+", "_", nombre).strip("_") or "reporte"
    return Response(contenido, media_type=TIPOS[formato],
                    headers={"Content-Disposition": f'attachment; filename="{archivo}.{formato}"'})
