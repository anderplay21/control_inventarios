"""
Gráficas dibujadas directamente en el PDF (fpdf2), con el mismo lenguaje de
los informes de consultoría: tinta sobria, rejilla tenue, una sola escala, y
el dato que importa resaltado.

Se dibujan a mano —sin matplotlib— para que el texto de las gráficas use la
misma fuente que el informe y quede como texto (se puede buscar y copiar), y
para no cargar una librería pesada en los cuatro procesos del servidor.

Piezas:
  · `lineas`   una o varias series contra un eje numérico (km, horas, fecha),
               con la franja típica de la flota (P25–P75 y mediana) y los
               límites de precaución y condena.
  · `medidor`  una barra con tres zonas (normal, precaución, condena) y la
               marca del valor medido: el «dónde está» de un resultado.
  · `barra_estado` una barra apilada de normal / precaución / crítico.
"""
import math
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from app.core.pdf_marca import AZUL_NOCHE, GRIS, GRIS_CLARO, NEGRO, limpio

ROJO = (190, 48, 48)
AMBAR = (196, 122, 16)
VERDE = (39, 136, 74)
TINTA_FLOTA = (148, 163, 184)
FONDO_FLOTA = (226, 232, 240)

# Ocho colores en orden fijo para las series (los mismos del tablero en
# pantalla, validados para daltonismo). El color sigue a la posición del
# equipo en la lista, no a su valor.
SERIES = [(180, 83, 9), (29, 78, 216), (5, 150, 105), (185, 28, 28), (124, 58, 237),
          (8, 145, 178), (202, 138, 4), (219, 39, 119)]

Punto = Tuple[float, float, Optional[str]]          # x, y, estado


def escala(lo: float, hi: float, n: int = 4) -> Tuple[float, float, float]:
    """Límites y paso «redondos» (1, 2, 2,5 o 5 × 10^k) que contienen [lo, hi]."""
    if hi == lo:
        hi = lo + (abs(lo) * 0.1 or 1)
    bruto = (hi - lo) / n
    mag = 10 ** math.floor(math.log10(bruto))
    paso = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= bruto)
    return math.floor(lo / paso) * paso, math.ceil(hi / paso) * paso, paso


def num_corto(v: float) -> str:
    """12.500 → «12,5k»; 1.250.000 → «1,25M»; con coma decimal."""
    a = abs(v)
    if a >= 1_000_000:
        s = f"{v / 1_000_000:.2f}".rstrip("0").rstrip(".") + "M"
    elif a >= 10_000:
        s = f"{v / 1000:.0f}k"
    elif a >= 1000:
        s = f"{v / 1000:.1f}".rstrip("0").rstrip(".") + "k"
    elif a >= 100 or v == int(v):
        s = f"{v:.0f}"
    elif a >= 10:
        s = f"{v:.1f}"
    else:
        s = f"{v:.2f}".rstrip("0").rstrip(".")
    return s.replace(".", ",")


def _texto(pdf, x, y, s, tam, color, w=0, alinear="L", estilo=""):
    pdf.set_font("Helvetica", estilo, tam)
    pdf.set_text_color(*color)
    pdf.set_xy(x, y)
    pdf.cell(w, tam * 0.42, limpio(s), align=alinear)


def lineas(pdf, x: float, y: float, w: float, h: float, *,
           series: Sequence[Dict] = (),
           banda: Sequence[Dict] = (),
           limites: Optional[Dict] = None,
           fmt_x: Callable[[float], str] = num_corto,
           fmt_y: Callable[[float], str] = num_corto,
           x_rango: Optional[Tuple[float, float]] = None,
           vacio: str = "Sin datos para graficar.") -> None:
    """Gráfica de líneas en la caja (x, y, w, h).

    `series`: [{"color": rgb, "puntos": [(x, y, estado)], "grueso": bool}]
    `banda`:  [{"x", "p25", "p50", "p75"}] — lo que hace la flota a esa altura.
    `limites`: {"precaucion", "condena", "direccion"} — líneas punteadas.

    Un límite muy por encima de los datos (más de 6 veces el máximo) no se
    dibuja dentro: aplastaría la curva contra el piso. Se anota en el borde.
    Hasta ese punto sí se dibuja: ver la curva lejos del límite también es
    información —dice que hay margen—.
    """
    izq, abajo = 10.5, 5.5
    px, py, pw, ph = x + izq, y + 1.5, w - izq - 2, h - abajo - 1.5

    xs = [p[0] for s in series for p in s["puntos"]] + [b["x"] for b in banda]
    ys = [p[1] for s in series for p in s["puntos"]] \
        + [b["p75"] for b in banda] + [b["p25"] for b in banda]
    if not xs or not ys:
        pdf.set_draw_color(*GRIS_CLARO)
        pdf.set_line_width(0.2)
        pdf.rect(px, py, pw, ph)
        _texto(pdf, px, py + ph / 2 - 1.5, vacio, 7, GRIS, pw, "C")
        return

    fuera_de_escala = []
    lim = limites or {}
    tope_datos = max(ys)
    for clave in ("precaucion", "condena"):
        v = lim.get(clave)
        if v is None:
            continue
        if v <= max(tope_datos * 6, 1e-9) or tope_datos == 0:
            ys.append(v)
        else:
            fuera_de_escala.append((clave, v))
    y_lo, y_hi, paso_y = escala(min(0.0, min(ys)) if min(ys) >= 0 else min(ys), max(ys))
    x_lo, x_hi = x_rango or (min(xs), max(xs))
    if x_hi == x_lo:
        x_lo, x_hi = x_lo - 1, x_hi + 1
    margen_x = (x_hi - x_lo) * 0.03
    x_lo, x_hi = x_lo - margen_x, x_hi + margen_x

    def X(v):
        return px + (v - x_lo) / (x_hi - x_lo) * pw

    def Y(v):
        return py + ph - (v - y_lo) / (y_hi - y_lo) * ph

    # Rejilla y eje Y.
    pdf.set_line_width(0.15)
    t = y_lo
    while t <= y_hi + paso_y * 0.01:
        pdf.set_draw_color(*GRIS_CLARO)
        pdf.line(px, Y(t), px + pw, Y(t))
        _texto(pdf, x, Y(t) - 1.3, fmt_y(t), 5.8, GRIS, izq - 1.5, "R")
        t += paso_y
    pdf.set_draw_color(*TINTA_FLOTA)
    pdf.set_line_width(0.25)
    pdf.line(px, py + ph, px + pw, py + ph)

    # Eje X: cuatro o cinco marcas redondas.
    a, b, paso_x = escala(x_lo, x_hi, 4)
    t = a
    while t <= b + paso_x * 0.01:
        if x_lo <= t <= x_hi:
            pdf.set_draw_color(*TINTA_FLOTA)
            pdf.line(X(t), py + ph, X(t), py + ph + 0.8)
            _texto(pdf, X(t) - 10, py + ph + 1.4, fmt_x(t), 5.8, GRIS, 20, "C")
        t += paso_x

    # Franja de la flota: P25–P75 y la mediana punteada.
    b_ok = sorted((d for d in banda if x_lo <= d["x"] <= x_hi), key=lambda d: d["x"])
    if len(b_ok) >= 2:
        poligono = [(X(d["x"]), Y(d["p75"])) for d in b_ok] + [(X(d["x"]), Y(d["p25"])) for d in reversed(b_ok)]
        pdf.set_fill_color(*FONDO_FLOTA)
        pdf.polygon(poligono, style="F")
        pdf.set_draw_color(*TINTA_FLOTA)
        pdf.set_line_width(0.3)
        pdf.set_dash_pattern(dash=0.8, gap=0.7)
        pdf.polyline([(X(d["x"]), Y(d["p50"])) for d in b_ok])
        pdf.set_dash_pattern()

    # Límites.
    for clave, color, nombre in (("precaucion", AMBAR, "Precaución"), ("condena", ROJO, "Condena")):
        v = lim.get(clave)
        if v is None or any(c == clave for c, _ in fuera_de_escala):
            continue
        pdf.set_draw_color(*color)
        pdf.set_line_width(0.3)
        pdf.set_dash_pattern(dash=1.4, gap=0.9)
        pdf.line(px, Y(v), px + pw, Y(v))
        pdf.set_dash_pattern()
        # Precaución rotulada a la izquierda y condena a la derecha: cuando las
        # dos líneas van juntas, los rótulos no se pisan.
        if clave == "precaucion":
            _texto(pdf, px + 1, Y(v) - 2.6, f"{nombre} {fmt_y(v)}", 5.4, color, 26, "L", "B")
        else:
            _texto(pdf, px + pw - 26, Y(v) - 2.6, f"{nombre} {fmt_y(v)}", 5.4, color, 26, "R", "B")
    if fuera_de_escala:
        partes = [f"{'precaución' if c == 'precaucion' else 'condena'} {fmt_y(v)}" for c, v in fuera_de_escala]
        _texto(pdf, px + 1, py + 0.4, "Límites muy por encima: " + " · ".join(partes), 5.2, GRIS, pw - 2)

    # Series: la línea, los puntos, y los fuera de rango marcados con su estado.
    for s in series:
        pts = sorted((p for p in s["puntos"] if x_lo <= p[0] <= x_hi), key=lambda p: p[0])
        if not pts:
            continue
        color = s.get("color", AZUL_NOCHE)
        pdf.set_draw_color(*color)
        pdf.set_line_width(0.55 if s.get("grueso") else 0.4)
        if len(pts) >= 2:
            pdf.polyline([(X(p[0]), Y(p[1])) for p in pts])
        for p in pts:
            estado = (p[2] or "").upper()
            malo = estado in ("MARGINAL", "CRITICO", "CONDENA", "PRECAUCION", "ACCION_INMEDIATA")
            relleno = (ROJO if estado in ("CRITICO", "CONDENA", "ACCION_INMEDIATA") else AMBAR) if malo else color
            pdf.set_fill_color(*relleno)
            pdf.set_draw_color(255, 255, 255)
            pdf.set_line_width(0.25)
            r = 0.95 if malo else 0.6
            pdf.circle(X(p[0]), Y(p[1]), r, style="FD")
        if s.get("resaltar_ultimo"):
            p = pts[-1]
            pdf.set_draw_color(*color)
            pdf.set_line_width(0.35)
            pdf.circle(X(p[0]), Y(p[1]), 1.7, style="D")


def medidor(pdf, x: float, y: float, w: float, valor: Optional[float],
            precaucion: Optional[float], condena: Optional[float],
            direccion: str = "ALTO", alto: float = 2.6) -> None:
    """Barra de tres zonas con la marca del valor. Si no hay límites, nada."""
    if valor is None or (precaucion is None and condena is None):
        return
    bajo = (direccion or "ALTO").upper() == "BAJO"
    p = precaucion if precaucion is not None else condena
    c = condena if condena is not None else precaucion
    if bajo:
        tope = max(valor, p, c) * 1.35 or 1
        zonas = [(0, c, ROJO), (c, p, AMBAR), (p, tope, VERDE)]
    else:
        tope = max(valor, c * 1.35, p * 1.35) or 1
        zonas = [(0, p, VERDE), (p, c, AMBAR), (c, tope, ROJO)]
    for a, b, color in zonas:
        if b <= a:
            continue
        pdf.set_fill_color(*_suave(color))
        pdf.rect(x + w * a / tope, y, w * (b - a) / tope, alto, "F")
    mx = x + w * min(valor, tope) / tope
    pdf.set_fill_color(*AZUL_NOCHE)
    pdf.polygon([(mx - 1.1, y - 1.2), (mx + 1.1, y - 1.2), (mx, y + 0.4)], style="F")
    pdf.set_draw_color(*AZUL_NOCHE)
    pdf.set_line_width(0.45)
    pdf.line(mx, y, mx, y + alto)


def barra_estado(pdf, x: float, y: float, w: float, conteos: Sequence[Tuple[str, int, Tuple[int, int, int]]],
                 alto: float = 6.0) -> None:
    """Barra apilada (normal / precaución / crítico) con el porcentaje rotulado
    dentro si cabe, y la leyenda debajo."""
    total = sum(n for _, n, _ in conteos) or 1
    cx = x
    for etiqueta, n, color in conteos:
        if not n:
            continue
        ancho = w * n / total
        pdf.set_fill_color(*color)
        pdf.rect(cx, y, ancho, alto, "F")
        if ancho > 11:
            _texto(pdf, cx, y + alto / 2 - 1.4, f"{round(100 * n / total)} %", 6.5, (255, 255, 255), ancho, "C", "B")
        cx += ancho
    lx = x
    for etiqueta, n, color in conteos:
        pdf.set_fill_color(*color)
        pdf.rect(lx, y + alto + 2.2, 2.4, 2.4, "F")
        s = f"{etiqueta}: {n:,}".replace(",", ".")
        _texto(pdf, lx + 3.4, y + alto + 2.2, s, 6.8, NEGRO)
        pdf.set_font("Helvetica", "", 6.8)
        lx += 3.4 + pdf.get_string_width(limpio(s)) + 6


def _suave(color: Tuple[int, int, int], f: float = 0.55) -> Tuple[int, int, int]:
    """El color mezclado con blanco: zonas de fondo que no compiten con el dato."""
    return tuple(int(c + (255 - c) * f) for c in color)


def leyenda(pdf, x: float, y: float, w: float, items: Sequence[Tuple[str, Tuple[int, int, int]]],
            tam: float = 6.8, flota: bool = True) -> float:
    """Leyenda en línea (se parte en varias si no cabe). Devuelve la y final."""
    lx, ly = x, y
    todos = list(items)
    if flota:
        todos.append(("Flota: mediana y rango típico (P25-P75)", FONDO_FLOTA))
    for etiqueta, color in todos:
        pdf.set_font("Helvetica", "", tam)
        ancho = 4.2 + pdf.get_string_width(limpio(etiqueta)) + 5
        if lx + ancho > x + w and lx > x:
            lx, ly = x, ly + 4
        pdf.set_fill_color(*color)
        if color == FONDO_FLOTA:
            pdf.rect(lx, ly + 0.6, 3.2, 2.2, "F")
        else:
            pdf.rect(lx, ly + 1.2, 3.2, 1.0, "F")
        _texto(pdf, lx + 4.2, ly, etiqueta, tam, NEGRO)
        lx += ancho
    return ly + 4.5
