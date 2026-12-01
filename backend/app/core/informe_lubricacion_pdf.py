"""
Informes PDF de lubricación para entregarle al cliente, firmados por el asesor.

Dos documentos:

  MUESTRA  Una hoja vertical por muestra, como un boletín de laboratorio pero
           con lo que el laboratorio no dice: qué le está pasando al equipo,
           contra qué norma se juzgó cada parámetro, cómo viene la tendencia y
           qué hacer. Cierra con el diagnóstico y la firma del asesor.

  FLOTA    El informe periódico del programa, en el formato de consultoría de
           los informes de llantas (portada con el logo del cliente, resumen
           ejecutivo, una página por idea con el título como conclusión).

Las cifras llegan ya calculadas por los mismos servicios que ve la pantalla;
aquí solo se redacta y se dibuja. `resumen_ejecutivo` y `estado_legible` son
puros y tienen pruebas.

LA FIRMA ES DE UNA PERSONA
El sistema interpreta con norma, pero el informe lo firma el asesor. Si el
asesor escribió un diagnóstico en la muestra, ese manda sobre la acción
automática y se rotula como suyo; si no, la recomendación se rotula «según el
criterio de norma», para que el cliente sepa quién dice qué.
"""
import io
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.core.pdf_marca import (
    AZUL_NOCHE, FONDO, GRIS, GRIS_CLARO, MARCA, MESES, NEGRO, Encabezado, enlace_web, limpio, marca, medidas_logo,
    portada,
)

ROJO = (190, 48, 48)
AMBAR = (180, 110, 20)
VERDE = (39, 136, 74)
BARRA = (148, 163, 184)

SEVERIDAD = {
    "ACCION_INMEDIATA": ("ACCIÓN INMEDIATA", ROJO),
    "CRITICO": ("CRÍTICO", ROJO),
    "MARGINAL": ("PRECAUCIÓN", AMBAR),
    "ALERTA": ("PRECAUCIÓN", AMBAR),
    "NORMAL": ("NORMAL", VERDE),
    "PENDIENTE": ("SIN RESULTADO", GRIS),
}
UNIDAD = {"KM": "km", "HORAS": "h", "DIAS": "días"}
GRUPOS = (("DESGASTE", "Metales de desgaste"), ("CONTAMINACION", "Contaminantes"),
          ("ADITIVO", "Aditivos"), ("PROPIEDAD", "Propiedades del fluido"))


def num(v, dec: int = 0) -> str:
    """Número con la puntuación colombiana: 1.234.567,89."""
    if v is None:
        return "-"
    s = f"{v:,.{dec}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def cuantos(n, singular: str, plural: str) -> str:
    """«1 equipo», «3 equipos»: sin «equipo(s)», que en un informe para gerencia se lee como borrador."""
    return f"{num(n)} {singular if n == 1 else plural}"


def valor(v) -> str:
    """Un resultado de laboratorio con los decimales que tiene, sin ceros de más."""
    if v is None:
        return "-"
    if abs(v) >= 100:
        return num(v, 0)
    return num(v, 2).rstrip("0").rstrip(",") if abs(v) < 10 else num(v, 1).rstrip("0").rstrip(",")


def fecha(v: Optional[datetime]) -> str:
    if not v:
        return "-"
    if isinstance(v, str):
        v = datetime.fromisoformat(v)
    return f"{v.day} de {MESES[v.month - 1]} de {v.year}"


def fecha_corta(v) -> str:
    if not v:
        return "-"
    if isinstance(v, str):
        v = datetime.fromisoformat(v)
    return f"{v:%d/%m/%Y}"


def estado_legible(estado: Optional[str]) -> Tuple[str, Tuple[int, int, int]]:
    """CONDENA/PRECAUCION/TENDENCIA del criterio de norma, o la severidad del sistema."""
    e = (estado or "").upper()
    if e in ("CONDENA", "CRITICO", "ACCION_INMEDIATA"):
        return "Condena", ROJO
    if e in ("PRECAUCION", "MARGINAL", "ALERTA"):
        return "Precaución", AMBAR
    if e == "TENDENCIA":
        return "Tendencia", AMBAR
    return "Normal", VERDE


@dataclass
class Asesor:
    nombre: Optional[str] = None
    cargo: Optional[str] = None
    credenciales: Optional[str] = None
    empresa: Optional[str] = None
    contacto: Optional[str] = None
    nota: Optional[str] = None
    firma_png: Optional[bytes] = None

    @property
    def completo(self) -> bool:
        return bool(self.nombre)


NOTA_POR_OMISION = (
    "La interpretación se apoya en los resultados del laboratorio tal como fueron reportados y en la "
    "información de operación registrada en el sistema. Los umbrales siguen las normas citadas, los "
    "límites del fabricante cuando existen y la estadística de la propia flota (ASTM D7720). La "
    "recomendación no sustituye la inspección del equipo; confirme el hallazgo antes de intervenir.")


# ─── Resumen ejecutivo (puro) ────────────────────────────────────────────────

def resumen_ejecutivo(d: Dict[str, Any]) -> List[str]:
    """Las frases del resumen del informe de flota, de lo más grave a lo demás.

    `d` trae: total_muestras, criticas, equipos_criticos, cobertura_pct,
    sin_historico, vencidos, proximos, parametros (lista con etiqueta,
    cantidad, origen), drenajes (etiqueta, cantidad, evitable), acierto_pct,
    confirmados, desmentidos.
    """
    frases: List[str] = []
    total = d.get("total_muestras") or 0
    if not total:
        return ["En el periodo no se registraron muestras con resultado: sin muestras no hay "
                "programa que evaluar, y el primer paso es establecer la rutina de toma."]

    criticas = d.get("criticas") or 0
    equipos = d.get("equipos_criticos") or 0
    if criticas:
        frases.append(
            f"{num(criticas)} de {num(total)} muestras ({num(100 * criticas / total, 1)} %) salieron críticas"
            + (f", en {num(equipos)} equipo(s) que requieren intervención" if equipos else "")
            + ". Son la prioridad: el detalle está en la página de equipos que requieren acción.")
    else:
        frases.append(f"Ninguna de las {num(total)} muestras del periodo salió crítica.")

    params = [p for p in (d.get("parametros") or []) if p.get("cantidad")]
    if params:
        p = params[0]
        origen = f" ({p['origen'].lower()})" if p.get("origen") else ""
        frases.append(f"El parámetro que más se sale de rango es {p['etiqueta']}{origen}: "
                      f"{num(p['cantidad'])} hallazgo(s).")

    cobertura = d.get("cobertura_pct")
    if cobertura is not None and cobertura < 80:
        frases.append(f"Solo el {num(cobertura, 1)} % de los compartimentos tiene muestra este año"
                      + (f"; {num(d.get('sin_historico') or 0)} nunca se han muestreado"
                         if d.get("sin_historico") else "")
                      + ". Lo que no se muestrea no se puede proteger: ampliar la cobertura es la "
                        "mejora de mayor retorno.")
    vencidos = d.get("vencidos") or 0
    if vencidos:
        frases.append(f"{num(vencidos)} compartimento(s) ya superaron su frecuencia de muestreo"
                      + (f" y {num(d.get('proximos') or 0)} están por hacerlo" if d.get("proximos") else "")
                      + ".")

    evitables = [x for x in (d.get("drenajes") or []) if x.get("evitable")]
    total_dren = sum(x.get("cantidad") or 0 for x in (d.get("drenajes") or []))
    if evitables and total_dren:
        n = sum(x.get("cantidad") or 0 for x in evitables)
        frases.append(f"{num(n)} de {num(total_dren)} cambios de aceite ({num(100 * n / total_dren)} %) "
                      "se hicieron por un motivo evitable: es aceite que se pudo haber aprovechado.")

    acierto = d.get("acierto_pct")
    verificados = (d.get("confirmados") or 0) + (d.get("desmentidos") or 0)
    if acierto is not None and verificados:
        frases.append(f"De {num(verificados)} diagnóstico(s) verificados al intervenir el equipo, "
                      f"el {num(acierto)} % se confirmó.")
    elif criticas:
        frases.append("Ningún diagnóstico se ha verificado todavía al intervenir el equipo. Registrar lo "
                      "que se encuentra es lo que permite medir si el análisis está acertando.")
    return frases


# ─── Dibujo común ────────────────────────────────────────────────────────────

def _pie(pdf, M: float, fuente: str):
    pdf.set_draw_color(*GRIS_CLARO)
    pdf.set_line_width(0.2)
    pdf.line(M, pdf.h - 12, pdf.w - M, pdf.h - 12)
    pdf.set_xy(M, pdf.h - 10.5)
    pdf.set_font("Helvetica", "", 6.5)
    pdf.set_text_color(*GRIS)
    pdf.cell(pdf.w - 2 * M - 80, 5, limpio(fuente)[:150])
    pdf.set_xy(pdf.w - M - 70, pdf.h - 10.5)
    marca(pdf, 7, GRIS, w=34, alto=5)
    pdf.set_xy(pdf.w - M - 30, pdf.h - 10.5)
    pdf.set_font("Helvetica", "", 6.5)
    pdf.cell(30, 5, limpio(f"{pdf.page_no()} / {{nb}}"), align="R")
    enlace_web(pdf)


def _firma(pdf, x: float, y: float, w: float, asesor: Asesor, cuando: datetime) -> float:
    """El bloque de firma: imagen, raya, nombre, cargo, credenciales, contacto."""
    if asesor.firma_png:
        try:
            ruta = io.BytesIO(asesor.firma_png)
            from PIL import Image
            with Image.open(io.BytesIO(asesor.firma_png)) as img:
                iw, ih = img.size
            alto = 16.0
            ancho = min(w * 0.8, alto * iw / ih)
            alto = ancho * ih / iw
            pdf.image(ruta, x=x, y=y + 16 - alto, w=ancho, h=alto)
        except Exception:   # noqa: BLE001 — una imagen ilegible no impide el informe
            pass
    y += 17
    pdf.set_draw_color(*AZUL_NOCHE)
    pdf.set_line_width(0.4)
    pdf.line(x, y, x + w, y)
    y += 1.5
    lineas = [
        (asesor.nombre or "Asesor de lubricación", "B", 9.5, NEGRO),
        (asesor.cargo, "", 8, GRIS),
        (asesor.credenciales, "", 8, GRIS),
        (asesor.empresa, "", 8, GRIS),
        (asesor.contacto, "", 7.5, GRIS),
        (f"Firmado el {fecha(cuando)}", "I", 7, GRIS),
    ]
    for texto, estilo, tam, color in lineas:
        if not texto:
            continue
        pdf.set_font("Helvetica", estilo, tam)
        pdf.set_text_color(*color)
        pdf.set_xy(x, y)
        pdf.cell(w, tam * 0.48, limpio(texto))
        y += tam * 0.5
    return y


def _logo(pdf, enc: Encabezado, x: float, y: float, ancho: float, alto: float) -> bool:
    if not enc.logo:
        return False
    try:
        lw, lh = medidas_logo(enc.logo, ancho, alto)
        pdf.image(enc.logo, x=x, y=y + (alto - lh) / 2, w=lw, h=lh)
        return True
    except Exception:   # noqa: BLE001
        return False


# ═════════════════════════════════════════════════════════════════════════════
# INFORME DE UNA MUESTRA
#
# Dos lectores, dos páginas. La primera es para decidir: quien no sabe de
# tribología lee el veredicto, qué hacer y con qué prioridad, ve en una barra
# dónde quedó cada valor fuera de rango y en las gráficas cómo viene el equipo.
# La segunda es para el ingeniero: todos los resultados con su límite y su
# criterio, la muestra anterior, el historial, el fundamento y la firma.
#
# NADA SE MONTA SOBRE NADA
# Cada texto se recorta al ancho de su celda y cada bloque mide su alto antes
# de dibujarse: si no cabe, pasa entero a la página siguiente. Un diagnóstico
# partido entre dos hojas, o la firma sola en una hoja en blanco, no se
# vuelven a ver.
# ═════════════════════════════════════════════════════════════════════════════

@dataclass
class DatosMuestra:
    muestra: Dict[str, Any]                       # obtener_muestra
    fila: Optional[Dict[str, Any]] = None         # fila del tablero de interpretación
    historial: List[Dict[str, Any]] = field(default_factory=list)   # filas del mismo compartimento
    diagnostico: Optional[Dict[str, Any]] = None  # el del asesor, si lo escribió
    activo: Dict[str, Any] = field(default_factory=dict)  # placa, nombre, marca, linea, modelo, motor…
    producto: Optional[str] = None
    laboratorio: Optional[str] = None
    unidad_vida: Optional[str] = None
    # Límites vigentes de la familia para TODOS los parámetros (código → límite).
    limites: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    # Las muestras del compartimento, de la más vieja a esta, con sus valores:
    # {muestra_id, numero, fecha, medidor, vida, severidad, valores: {código: valor}}
    serie: List[Dict[str, Any]] = field(default_factory=list)
    compartimento: Dict[str, Any] = field(default_factory=dict)   # tipo, capacidad, frecuencia, critico
    carga: Dict[str, Any] = field(default_factory=dict)           # llenado, intervalo, grado
    metodo: Optional[str] = None


PRIORIDAD = {
    "ACCION_INMEDIATA": ("Inmediata", "Atender antes de seguir operando el equipo."),
    "CRITICO": ("Alta", "Atender antes de la próxima muestra programada."),
    "MARGINAL": ("Media", "Vigilar: confirmar con la próxima muestra."),
    "ALERTA": ("Media", "Vigilar: confirmar con la próxima muestra."),
    "NORMAL": ("Rutina", "Seguir con la frecuencia de muestreo establecida."),
    "PENDIENTE": ("-", ""),
}

# Qué graficar cuando nada salió de rango: lo que mejor cuenta la salud de cada familia.
CLAVE_POR_FAMILIA = {
    "MOT": ("fe", "si", "hollin", "visc100", "tbn", "cu"),
    "HID": ("pq", "fe", "si", "agua", "visc40", "cu"),
}
CLAVE_GENERICA = ("fe", "si", "cu", "visc100", "agua", "pq")
NOMBRE_PARAMETRO = {"fe": "Hierro (Fe)", "si": "Silicio (Si)", "cu": "Cobre (Cu)", "hollin": "Hollín",
                    "visc100": "Viscosidad 100 °C", "visc40": "Viscosidad 40 °C", "tbn": "TBN", "agua": "Agua",
                    "pq": "Índice PQ"}


class _Hoja:
    """Ayudas de dibujo con el control de espacio de la página vertical."""

    def __init__(self, pdf, M: float):
        self.pdf, self.M = pdf, M
        self.W = pdf.w - 2 * M
        self.fondo = pdf.h - 17

    def texto(self, x, y, s, tam=8, estilo="", color=NEGRO, w=0, alinear="L", fuente="Helvetica"):
        self.pdf.set_font(fuente, estilo, tam)
        self.pdf.set_text_color(*color)
        self.pdf.set_xy(x, y)
        self.pdf.cell(w, tam * 0.45, self.recorte(s, w, tam, estilo, fuente) if w else limpio(s), align=alinear)

    def recorte(self, s, w, tam, estilo="", fuente="Helvetica") -> str:
        self.pdf.set_font(fuente, estilo, tam)
        s = limpio(s)
        if self.pdf.get_string_width(s) <= w:
            return s
        while len(s) > 2 and self.pdf.get_string_width(s + "...") > w:
            s = s[:-1]
        return s.rstrip() + "..."

    def alto_parrafo(self, s, w, tam, interlinea) -> float:
        self.pdf.set_font("Helvetica", "", tam)
        return interlinea * len(self.pdf.multi_cell(w, interlinea, limpio(s), dry_run=True, output="LINES",
                                                     align="L"))

    def parrafo(self, x, y, w, s, tam=8.5, interlinea=4.2, color=NEGRO, estilo="") -> float:
        self.pdf.set_font("Helvetica", estilo, tam)
        self.pdf.set_text_color(*color)
        self.pdf.set_xy(x, y)
        # Alineado a la izquierda: justificado, en columnas angostas, abre
        # huecos entre palabras que se leen como errores.
        self.pdf.multi_cell(w, interlinea, limpio(s), align="L")
        return self.pdf.get_y()

    def seccion(self, y, titulo, nota="") -> float:
        self.pdf.set_font("Helvetica", "B", 6.8)
        self.pdf.set_text_color(*MARCA)
        self.pdf.set_char_spacing(1)
        self.pdf.set_xy(self.M, y)
        self.pdf.cell(self.W, 4, limpio(titulo.upper()))
        self.pdf.set_char_spacing(0)
        self.pdf.set_draw_color(*AZUL_NOCHE)
        self.pdf.set_line_width(0.35)
        self.pdf.line(self.M, y + 5, self.M + self.W, y + 5)
        y += 7
        if nota:
            y = self.parrafo(self.M, y, self.W, nota, 7.2, 3.6, GRIS) + 1.5
        return y

    def cabe(self, y, alto) -> bool:
        return y + alto <= self.fondo


def _estado_de(codigo: str, r: Dict[str, Any], detalle: Dict[str, Dict]) -> str:
    h = detalle.get(codigo) or {}
    return h.get("estado") or r.get("estado") or "NORMAL"


def _texto_limite(lim: Dict[str, Any]) -> Tuple[str, str]:
    """(precaución, condena) legibles; glicol «ausente», mínimos con «mín.»."""
    if not lim:
        return "-", "-"
    p, c = lim.get("precaucion"), lim.get("condena")
    if p == 0 and c == 0:
        return "Ausente", "Ausente"
    pre = "mín. " if (lim.get("direccion") or "").upper() == "BAJO" else ""
    return (pre + valor(p) if p is not None else "-"), (pre + valor(c) if c is not None else "-")


def _encabezado_muestra(pdf, hj: _Hoja, enc: Encabezado, titulo: str, subtitulo: str) -> float:
    M, W = hj.M, hj.W
    if not _logo(pdf, enc, M, 9, 46, 14):
        hj.texto(M, 13, enc.empresa, 13, "B", AZUL_NOCHE, 110, fuente="Times")
    pdf.set_xy(pdf.w - M - 60, 11.5)
    marca(pdf, 11, AZUL_NOCHE, w=60, alinear="R")
    hj.texto(pdf.w - M - 80, 17.5, "PROGRAMA DE ANÁLISIS DE ACEITE", 6.2, "", GRIS, 80, "R")
    pdf.set_draw_color(*AZUL_NOCHE)
    pdf.set_line_width(0.6)
    pdf.line(M, 25, M + W, 25)
    hj.texto(M, 29, titulo, 17, "B", AZUL_NOCHE, W, fuente="Times")
    hj.texto(M, 37.2, subtitulo, 8.6, "", GRIS, W)
    return 43


def generar_muestra(d: DatosMuestra, asesor: Asesor, enc: Encabezado) -> bytes:
    from fpdf import FPDF
    from app.core import graficos_pdf as g

    M = 16
    m = d.muestra
    act = d.activo
    fila = d.fila or {}

    class Hoja(FPDF):
        def footer(self):
            _pie(self, M, f"Muestra {m.get('numero')} · {act.get('placa') or m.get('activo_codigo')} · {enc.empresa}")

    pdf = Hoja(orientation="P", unit="mm", format="A4")
    pdf.alias_nb_pages()
    pdf.set_auto_page_break(False)
    hj = _Hoja(pdf, M)
    W = hj.W
    u = UNIDAD.get((d.unidad_vida or "").upper(), (d.unidad_vida or "").lower())
    placa = act.get("placa") or m.get("activo_codigo") or "-"

    # ══ PÁGINA 1: PARA DECIDIR ═══════════════════════════════════════════════
    pdf.add_page()
    y = _encabezado_muestra(
        pdf, hj, enc, "Informe de análisis de aceite",
        f"{placa} · {m.get('compartimento') or '-'} · muestra {m.get('numero')} · tomada el {fecha(m.get('fecha_toma'))}")

    # ── Ficha técnica: rótulo arriba, valor abajo, cada uno en su celda ──────
    comp, carga = d.compartimento, d.carga
    vehiculo = " · ".join(str(x) for x in (act.get("marca"), act.get("linea"), act.get("modelo"), act.get("anio")) if x)
    lubricante = d.producto or "-"
    if carga.get("grado") and carga["grado"] not in lubricante:
        lubricante += f" ({carga['grado']})"
    ficha = [
        ("Equipo", f"{placa}" + (f" · {act['nombre']}" if act.get("nombre") and act.get("nombre") != placa else "")),
        ("Marca · línea · modelo", vehiculo or "-"),
        ("Motor", act.get("motor") or "-"),
        ("Grupo", act.get("tipo") or "-"),
        ("Compartimento", (m.get("compartimento") or "-")
         + (f" · {num(comp['capacidad'], 1)} L" if comp.get("capacidad") else "")),
        ("Lubricante", lubricante),
        ("Laboratorio", d.laboratorio or "-"),
        ("Método de toma", d.metodo or "-"),
        ("Fecha de toma", fecha(m.get("fecha_toma"))),
        ("Lectura del equipo", f"{num(m.get('medidor_equipo'))} {u}" if m.get("medidor_equipo") is not None else "-"),
        ("Vida del aceite", (f"{num(m.get('horas_aceite'))} {u}" if m.get("horas_aceite") is not None else "-")
         + (f" de {num(carga['intervalo'])}" if carga.get("intervalo") else "")),
        ("Frecuencia de muestreo", f"Cada {num(comp['frecuencia'])} {u}" if comp.get("frecuencia") else "-"),
    ]
    col = W / 4
    pdf.set_fill_color(*FONDO)
    alto_ficha = 3 * 10.5 + 2
    pdf.rect(M, y, W, alto_ficha, "F")
    for i, (k, v) in enumerate(ficha):
        x = M + (i % 4) * col + 3
        yy = y + 2.2 + (i // 4) * 10.5
        hj.texto(x, yy, k.upper(), 5.8, "B", GRIS, col - 5)
        hj.texto(x, yy + 3.6, v, 8.2, "B" if i in (0, 4) else "", NEGRO, col - 5)
    y += alto_ficha + 5

    # ── Veredicto: lo que lee el gerente ─────────────────────────────────────
    sev = fila.get("severidad_norma") or m.get("severidad") or "PENDIENTE"
    etiqueta, color = SEVERIDAD.get(sev, (sev, GRIS))
    prioridad, plazo = PRIORIDAD.get(sev, ("-", ""))
    patron = fila.get("patron") or ("Sin hallazgos" if sev == "NORMAL" else "Muestra evaluada")
    lectura = fila.get("lectura") or ("Todos los parámetros medidos están dentro de los límites de referencia y "
                                      "sin cambios bruscos frente a la muestra anterior." if sev == "NORMAL" else "")
    dg = d.diagnostico or {}
    accion = dg.get("recomendacion") or fila.get("accion_sugerida") or plazo
    de_asesor = bool(dg.get("recomendacion"))
    ancho_izq = W * 0.62
    ancho_der = W - ancho_izq - 10
    alto_lectura = hj.alto_parrafo(lectura, ancho_izq - 8, 8.4, 4.1) if lectura else 0
    alto_accion = hj.alto_parrafo(accion, ancho_der, 8.2, 4.0) if accion else 0
    alto_plazo = hj.alto_parrafo(plazo, ancho_der, 7.4, 3.6) if plazo else 0
    alto_v = max(18.5 + alto_lectura, 8.5 + alto_accion + 7.5 + 4 + alto_plazo) + 3.5
    pdf.set_fill_color(*color)
    pdf.rect(M, y, 2.4, alto_v, "F")
    pdf.set_fill_color(*FONDO)
    pdf.rect(M + 2.4, y, W - 2.4, alto_v, "F")
    # La etiqueta de estado como una píldora de color.
    pdf.set_font("Helvetica", "B", 7.2)
    ancho_pildora = pdf.get_string_width(limpio(etiqueta)) + 6
    pdf.set_fill_color(*color)
    pdf.rect(M + 6, y + 3.5, ancho_pildora, 5, "F")
    hj.texto(M + 6, y + 4.4, etiqueta, 7.2, "B", (255, 255, 255), ancho_pildora, "C")
    hj.texto(M + 6, y + 10.5, patron, 13.5, "B", AZUL_NOCHE, ancho_izq - 8, fuente="Times")
    if lectura:
        hj.parrafo(M + 6, y + 17.5, ancho_izq - 8, lectura, 8.4, 4.1)
    xd = M + ancho_izq + 6
    pdf.set_draw_color(*GRIS_CLARO)
    pdf.set_line_width(0.3)
    pdf.line(xd - 4, y + 4, xd - 4, y + alto_v - 4)
    hj.texto(xd, y + 4, "QUÉ HACER" + (" (ASESOR)" if de_asesor else ""), 6.2, "B", GRIS, ancho_der)
    yy = hj.parrafo(xd, y + 8.5, ancho_der, accion or "-", 8.2, 4.0, NEGRO, "B")
    hj.texto(xd, yy + 2.5, "PRIORIDAD", 6.2, "B", GRIS, ancho_der)
    hj.texto(xd, yy + 6.2, prioridad, 8.2, "B", color, ancho_der)
    if plazo:
        hj.parrafo(xd, yy + 10.3, ancho_der, plazo, 7.4, 3.6, GRIS)
    y += alto_v + 5

    # ── Adición de aceite: cambia cómo leer los números ──────────────────────
    ad = m.get("adicion") if m.get("con_adicion") else None
    if ad:
        partes = [f"{ad['cantidad']} adición(es) antes de la toma, {num(ad['litros'], 1)} L"
                  + (f" ({num(ad['pct_capacidad'], 1)} % de la capacidad)" if ad.get("pct_capacidad") is not None else "")]
        texto = "; ".join(partes) + (". El aceite nuevo diluye los metales de desgaste y repone aditivos: "
                                     "los valores pueden verse mejor de lo que están.")
        if ad.get("lubricante_distinto"):
            texto += f" Se completó con otro lubricante ({', '.join(ad['lubricante_distinto'])}): es una mezcla."
        alto = 8 + hj.alto_parrafo(texto, W - 10, 7.8, 3.8)
        pdf.set_fill_color(*AMBAR)
        pdf.rect(M, y, 2.4, alto, "F")
        pdf.set_fill_color(*FONDO)
        pdf.rect(M + 2.4, y, W - 2.4, alto, "F")
        hj.texto(M + 6, y + 2.2, "ESTA MUESTRA TUVO ADICIÓN DE ACEITE", 6.8, "B", AMBAR, W - 10)
        hj.parrafo(M + 6, y + 6, W - 10, texto, 7.8, 3.8)
        y += alto + 5

    # ── Lo que está fuera de rango, con su barra ─────────────────────────────
    detalle = {x["codigo"]: x for x in fila.get("detalle", [])}
    resultados = [r for r in (m.get("resultados") or []) if r.get("valor") is not None or r.get("valor_texto")]
    por_codigo = {r["codigo"]: r for r in resultados}
    orden_estado = {"CONDENA": 0, "CRITICO": 0, "ACCION_INMEDIATA": 0, "PRECAUCION": 1, "MARGINAL": 1,
                    "ALERTA": 1, "TENDENCIA": 2}
    fuera = sorted((r for r in resultados if _estado_de(r["codigo"], r, detalle).upper() in orden_estado),
                   key=lambda r: orden_estado[_estado_de(r["codigo"], r, detalle).upper()])
    y = hj.seccion(y, "Lo que está fuera de rango",
                   "La barra muestra dónde quedó el valor: verde dentro del límite, ámbar en precaución, "
                   "rojo en condena." if fuera else "")
    if not fuera:
        pdf.set_fill_color(*VERDE)
        pdf.rect(M, y + 0.6, 2.4, 2.4, "F")
        hj.texto(M + 5, y, "Ningún parámetro salió de sus límites ni cambió bruscamente frente a la muestra anterior.",
                 8.4, "", NEGRO, W - 5)
        y += 8
    for r in fuera[:6]:
        cod = r["codigo"]
        h = detalle.get(cod) or {}
        lim = h.get("limite") or d.limites.get(cod) or {}
        est = _estado_de(cod, r, detalle)
        et, col_e = estado_legible(est)
        unidad = f" {r['unidad']}" if r.get("unidad") and r.get("unidad") != "—" else ""
        porque = r.get("origen_probable") or ""
        alto = 10.5 if porque else 8
        if not hj.cabe(y, alto):
            break
        hj.texto(M, y, r.get("nombre"), 8.6, "B", NEGRO, 48)
        hj.texto(M, y + 4.3, porque, 6.6, "", GRIS, 50) if porque else None
        hj.texto(M + 52, y, (r.get("valor_texto") or valor(r.get("valor"))) + unidad, 9.5, "B", col_e, 26)
        hj.texto(M + 52, y + 4.3, et, 6.6, "B", col_e, 26)
        if r.get("valor") is not None and (lim.get("precaucion") is not None or lim.get("condena") is not None) \
                and not (lim.get("precaucion") == 0 and lim.get("condena") == 0):
            g.medidor(pdf, M + 82, y + 1.6, 52, float(r["valor"]), lim.get("precaucion"), lim.get("condena"),
                      lim.get("direccion") or "ALTO")
            p_txt, c_txt = _texto_limite(lim)
            hj.texto(M + 82, y + 5.3, f"Precaución {p_txt} · condena {c_txt}", 6.2, "", GRIS, 52)
        else:
            tend = h.get("tendencia") or {}
            hj.texto(M + 82, y + 1, tend.get("lectura") or "Cambio brusco frente a la muestra anterior.",
                     6.8, "", GRIS, 52)
        hj.texto(M + 140, y + 0.5, "Criterio", 5.8, "B", GRIS, W - 140)
        hj.texto(M + 140, y + 3.8, lim.get("criterio") or ("Tendencia (ASTM D7669)" if est == "TENDENCIA" else "-"),
                 6.8, "", NEGRO, W - 140)
        pdf.set_draw_color(*GRIS_CLARO)
        pdf.set_line_width(0.15)
        pdf.line(M, y + alto - 1.2, M + W, y + alto - 1.2)
        y += alto
    if len(fuera) > 6:
        hj.texto(M, y, f"Y {len(fuera) - 6} parámetro(s) más: ver la tabla completa en la página siguiente.",
                 7, "I", GRIS, W)
        y += 4.5
    y += 3

    # ── Cómo viene el equipo: pequeñas gráficas de los que importan ──────────
    serie = d.serie
    if len(serie) >= 2 and hj.cabe(y, 60):
        familia = (comp.get("tipo") or "").upper()
        elegidos: List[str] = [r["codigo"] for r in fuera]
        for c in CLAVE_POR_FAMILIA.get(familia, CLAVE_GENERICA):
            if c not in elegidos:
                elegidos.append(c)
        con_datos = [c for c in elegidos if sum(1 for s in serie if s["valores"].get(c) is not None) >= 2]
        usar_medidor = sum(1 for s in serie if s.get("medidor") is not None) >= 2
        disponible = hj.fondo - y - 12
        filas_g = 2 if disponible >= 92 else 1
        n = min(len(con_datos), 2 * filas_g)
        if n:
            y = hj.seccion(y, "Cómo viene este compartimento",
                           f"Sus últimas {len(serie)} muestras contra "
                           + (f"la lectura del equipo ({u})" if usar_medidor else "la fecha de toma")
                           + ". El círculo marca esta muestra; las líneas punteadas, los límites.")
            ancho_g = (W - 8) / 2
            alto_g = min(44, (hj.fondo - y - 4) / filas_g - 7)
            for i, c in enumerate(con_datos[:n]):
                gx = M + (i % 2) * (ancho_g + 8)
                gy = y + (i // 2) * (alto_g + 8)
                r = por_codigo.get(c) or {}
                nombre = r.get("nombre") or NOMBRE_PARAMETRO.get(c, c.upper())
                unidad = r.get("unidad") if r.get("unidad") and r.get("unidad") != "—" else ""
                hj.texto(gx, gy, nombre, 7.6, "B", NEGRO, ancho_g - 20)
                hj.texto(gx + ancho_g - 20, gy, unidad, 6.4, "", GRIS, 20, "R")
                puntos = []
                for s in serie:
                    v = s["valores"].get(c)
                    if v is None:
                        continue
                    xv = s.get("medidor") if usar_medidor else (s["fecha"].timestamp() if s.get("fecha") else None)
                    if xv is None:
                        continue
                    est = s.get("estados", {}).get(c)
                    puntos.append((float(xv), float(v), est))
                fx = (lambda v: g.num_corto(v)) if usar_medidor else \
                    (lambda v: datetime.fromtimestamp(v).strftime("%m/%y"))
                g.lineas(pdf, gx, gy + 3.8, ancho_g, alto_g,
                         series=[{"color": AZUL_NOCHE, "puntos": puntos, "grueso": True, "resaltar_ultimo": True}],
                         limites=d.limites.get(c), fmt_x=fx)
            y += filas_g * (alto_g + 8) if n > 2 else alto_g + 8
    elif len(serie) < 2:
        if hj.cabe(y, 14):
            y = hj.seccion(y, "Cómo viene este compartimento")
            hj.texto(M, y, "Es la primera muestra con resultado de este compartimento: la tendencia se verá desde "
                           "la próxima.", 8, "", GRIS, W)

    # ══ PÁGINA 2: PARA EL INGENIERO ══════════════════════════════════════════
    pdf.add_page()
    y = _encabezado_muestra(pdf, hj, enc, "Resultados y fundamento",
                            f"{placa} · {m.get('compartimento') or '-'} · muestra {m.get('numero')}")
    anterior = {}
    previas = [s for s in serie if s.get("muestra_id") != m.get("id")]
    if previas:
        anterior = previas[-1]["valores"]
    y = hj.seccion(y, "Resultados del laboratorio",
                   "Cada parámetro con su límite vigente y el criterio que lo fija. «Anterior» es la muestra previa "
                   "de este compartimento.")
    cols = [("Parámetro", 0.25, "L"), ("Resultado", 0.11, "R"), ("Anterior", 0.10, "R"), ("Cambio", 0.08, "R"),
            ("Precaución", 0.10, "R"), ("Condena", 0.10, "R"), ("Criterio", 0.15, "L"), ("Estado", 0.11, "L")]
    anchos = [W * c[1] for c in cols]

    def cabecera(y):
        x = M
        for (t, _, al), a in zip(cols, anchos):
            hj.texto(x + 1, y, t, 6.4, "B", AZUL_NOCHE, a - 2, al)
            x += a
        pdf.set_draw_color(*AZUL_NOCHE)
        pdf.set_line_width(0.35)
        pdf.line(M, y + 3.8, M + W, y + 3.8)
        return y + 4.8

    y = cabecera(y)
    for clave, nombre_grupo in GRUPOS:
        filas = [r for r in resultados if r.get("grupo") == clave]
        if not filas:
            continue
        if not hj.cabe(y, 10):
            pdf.add_page(); y = cabecera(16)
        hj.texto(M + 1, y + 0.6, nombre_grupo.upper(), 5.9, "B", GRIS, W)
        y += 4.2
        for i, r in enumerate(filas):
            if not hj.cabe(y, 4.6):
                pdf.add_page(); y = cabecera(16)
            cod = r["codigo"]
            h = detalle.get(cod) or {}
            lim = h.get("limite") or d.limites.get(cod) or {}
            et, col_e = estado_legible(_estado_de(cod, r, detalle))
            if i % 2:
                pdf.set_fill_color(*FONDO)
                pdf.rect(M, y, W, 4.6, "F")
            unidad = f" {r['unidad']}" if r.get("unidad") and r.get("unidad") != "—" else ""
            res = r.get("valor_texto") or (valor(r.get("valor")) + unidad)
            ant = anterior.get(cod)
            cambio = "-"
            if ant not in (None, 0) and r.get("valor") is not None:
                var = 100 * (float(r["valor"]) - float(ant)) / abs(float(ant))
                cambio = f"{'+' if var > 0 else ''}{num(var)} %"
            p_txt, c_txt = _texto_limite(lim)
            celdas = [(r.get("nombre"), "B", NEGRO), (res, "B" if et != "Normal" else "", col_e if et != "Normal" else NEGRO),
                      (valor(ant) if ant is not None else "-", "", GRIS), (cambio, "", GRIS),
                      (p_txt, "", GRIS), (c_txt, "", GRIS), (lim.get("criterio") or "-", "", GRIS), (et, "B", col_e)]
            x = M
            for (texto, estilo, colr), a, (_, _, al) in zip(celdas, anchos, cols):
                hj.texto(x + 1, y + 0.7, texto, 6.9, estilo, colr, a - 2, al)
                x += a
            y += 4.6
    pdf.set_draw_color(*GRIS_CLARO)
    pdf.set_line_width(0.2)
    pdf.line(M, y, M + W, y)
    y += 6

    # ── Historial ────────────────────────────────────────────────────────────
    hist = [h for h in d.historial if h.get("muestra_id") != m.get("id")][:6]
    if hist and hj.cabe(y, 14 + 4.6 * len(hist)):
        y = hj.seccion(y, "Muestras anteriores de este compartimento")
        hcols = [("Fecha", 0.15), ("Muestra", 0.15), ("Lectura", 0.13), ("Vida aceite", 0.12), ("Estado", 0.13),
                 ("Hallazgo", 0.32)]
        x = M
        for t, c in hcols:
            hj.texto(x + 1, y, t, 6.4, "B", AZUL_NOCHE, W * c - 2)
            x += W * c
        pdf.set_draw_color(*AZUL_NOCHE)
        pdf.set_line_width(0.35)
        pdf.line(M, y + 3.8, M + W, y + 3.8)
        y += 4.8
        lect = {s.get("muestra_id"): s for s in serie}
        for i, h in enumerate(hist):
            et, col_e = SEVERIDAD.get(h.get("severidad_norma") or "", ("-", GRIS))
            s = lect.get(h.get("muestra_id")) or {}
            if i % 2:
                pdf.set_fill_color(*FONDO)
                pdf.rect(M, y, W, 4.6, "F")
            celdas = [(fecha_corta(h.get("fecha_toma")), "", NEGRO), (h.get("numero") or "-", "", NEGRO),
                      (f"{num(s.get('medidor'))} {u}" if s.get("medidor") is not None else "-", "", GRIS),
                      (f"{num(s.get('vida'))} {u}" if s.get("vida") is not None else "-", "", GRIS),
                      (et.capitalize(), "B", col_e), (h.get("patron") or "-", "", GRIS)]
            x = M
            for (texto, estilo, colr), (_, c) in zip(celdas, hcols):
                hj.texto(x + 1, y + 0.7, texto, 6.9, estilo, colr, W * c - 2)
                x += W * c
            y += 4.6
        y += 6

    # ── Diagnóstico, fundamento y firma: un solo bloque que no se parte ──────
    bloques: List[Tuple[str, str]] = []
    if dg.get("modo_falla"):
        bloques.append(("Modo de falla", dg["modo_falla"]))
    if dg.get("conclusion"):
        bloques.append(("Conclusión del asesor", dg["conclusion"]))
    if dg.get("recomendacion"):
        bloques.append(("Recomendación del asesor", dg["recomendacion"]))
    else:
        bloques.append(("Recomendación según el criterio de norma", accion or "-"))
    if fila.get("criterio"):
        bloques.append(("Fundamento", f"{fila['criterio']} ({', '.join(fila.get('fuentes') or [])})"
                        if fila.get("fuentes") else fila["criterio"]))
    alto_bloque = 9 + sum(5 + hj.alto_parrafo(t, W, 8.6, 4.3) + 2 for _, t in bloques) + 48
    if not hj.cabe(y, alto_bloque):
        pdf.add_page(); y = 16
    y = hj.seccion(y, "Diagnóstico y recomendación")
    for titulo, texto in bloques:
        hj.texto(M, y, titulo.upper(), 6.2, "B", GRIS, W)
        y = hj.parrafo(M, y + 3.8, W, texto, 8.6, 4.3) + 2.5
    y += 4
    fin_firma = _firma(pdf, M, y, 78, asesor, enc.generado_en)
    hj.parrafo(M + 92, y + 3, W - 92, asesor.nota or NOTA_POR_OMISION, 6.8, 3.4, GRIS, "I")
    y = max(fin_firma, pdf.get_y()) + 8
    if hj.cabe(y, 30):
        _como_leer(pdf, hj, y)
    return bytes(pdf.output())


COMO_LEER = (
    ("Normal", VERDE, "Dentro de los límites y sin cambios bruscos. Seguir la rutina de muestreo."),
    ("Precaución", AMBAR, "Pasó el primer límite o cambió mucho frente a la muestra anterior. Vigilar y "
                          "confirmar con la próxima muestra antes de intervenir."),
    ("Condena", ROJO, "Pasó el límite de condena. Hay un problema probable: atender según la "
                      "recomendación, sin esperar al cambio de aceite."),
    ("Límites", AZUL_NOCHE, "Los de norma (Tormos, ICML, ASTM) o, en los metales de desgaste, los de la "
                            "propia flota (percentiles ASTM D7720): lo normal para equipos comparables."),
)


def _como_leer(pdf, hj: "_Hoja", y: float) -> float:
    """Un recuadro de cuatro columnas para quien no lee análisis de aceite a diario."""
    M, W = hj.M, hj.W
    y = hj.seccion(y, "Cómo leer este informe")
    ancho = (W - 3 * 5) / 4
    fin = y
    for i, (titulo, color, texto) in enumerate(COMO_LEER):
        x = M + i * (ancho + 5)
        pdf.set_fill_color(*color)
        pdf.rect(x, y, ancho, 0.8, "F")
        hj.texto(x, y + 2, titulo, 7.6, "B", color, ancho)
        fin = max(fin, hj.parrafo(x, y + 6, ancho, texto, 6.8, 3.4, NEGRO))
    return fin

# ═════════════════════════════════════════════════════════════════════════════
# INFORME DE FLOTA
# ═════════════════════════════════════════════════════════════════════════════

@dataclass
class DatosFlota:
    periodo: str
    programa: Dict[str, Any]
    cobertura: Dict[str, Any]
    criticos: List[Dict[str, Any]]          # filas del tablero en CRITICO
    resumen_norma: Dict[str, int]           # CRITICO/ALERTA/NORMAL del tablero
    pendientes: List[Dict[str, Any]]
    descripcion: str = ""
    # Mes a mes: severidad y mediana/P25–P75 de los parámetros clave (evolucion_mensual).
    evolucion: Dict[str, Any] = field(default_factory=dict)


def _datos_resumen(d: DatosFlota) -> Dict[str, Any]:
    p, c = d.programa, d.cobertura
    dg = p.get("diagnostico") or {}
    conteo = {"VENCIDO": 0, "PROXIMO": 0, "SIN_HISTORIA": 0}
    for x in d.pendientes:
        conteo[x.get("estado", "")] = conteo.get(x.get("estado", ""), 0) + 1
    return {
        "total_muestras": p.get("total_muestras"),
        "criticas": p.get("criticas"),
        "equipos_criticos": len({x.get("placa") for x in d.criticos}),
        "cobertura_pct": c.get("cobertura_pct"),
        "sin_historico": len(c.get("sin_historico") or []),
        "vencidos": conteo["VENCIDO"], "proximos": conteo["PROXIMO"],
        "parametros": p.get("parametros") or [],
        "drenajes": p.get("drenajes") or [],
        "acierto_pct": dg.get("acierto_pct"),
        "confirmados": dg.get("confirmados"), "desmentidos": dg.get("desmentidos"),
    }


# Qué significa cada parámetro, en palabras de quien no es tribólogo.
GLOSARIO = (
    ("Hierro (Fe)", "Desgaste de camisas, cigüeñal, árbol de levas y engranajes. Sube con el uso; "
                    "preocupa cuando sube más rápido que en equipos comparables."),
    ("Cromo (Cr)", "Desgaste de los anillos (segmentos) del pistón."),
    ("Cobre, plomo y estaño", "Cojinetes y bujes. El cobre solo, sin los otros, suele ser lavado del "
                              "enfriador de aceite y no desgaste."),
    ("Aluminio (Al)", "Pistones y carcasas. Si sube junto con el silicio, es polvo entrando al motor."),
    ("Silicio (Si)", "Polvo y tierra que entran por la admisión (filtro de aire, mangueras). También lo "
                     "aportan el antiespumante del aceite y los selladores de silicona."),
    ("Sodio y boro (Na, B)", "Rastro del refrigerante: si aparecen en el aceite hay una fuga de "
                             "refrigerante (enfriador, empaque de culata, camisas)."),
    ("Hollín", "Residuo de la combustión incompleta (inyectores, filtro de aire, sobrecarga). Espesa el "
               "aceite y lo vuelve abrasivo."),
    ("Dilución por combustible", "Combustible que pasa al aceite (inyectores, ralentí prolongado). "
                                 "Adelgaza el aceite y le quita protección."),
    ("Viscosidad", "El «espesor» del aceite. Fuera de su grado deja de formar la película que separa "
                   "las piezas."),
    ("TBN", "La reserva alcalina que neutraliza los ácidos de la combustión. Cuando se agota, el aceite "
            "llegó al final de su vida útil."),
    ("Agua", "Condensación o fuga. Corroe, rompe la película lubricante y degrada los aditivos."),
    ("Oxidación y nitración", "El envejecimiento del aceite por temperatura y gases de la combustión."),
)


def _fmt_mes(dias: int):
    """Rótulo del eje de fechas: mes y año, o día y mes si el periodo es corto."""
    def f(v):
        t = datetime.fromtimestamp(v)
        return f"{t.day}/{t.month:02d}" if dias <= 120 else f"{MESES[t.month - 1][:3]} {t:%y}"
    return f


def cambio_en_periodo(meses: Sequence[Dict[str, Any]]) -> Optional[float]:
    """Cuánto cambió la mediana entre los tres primeros y los tres últimos meses
    (en %). None si no hay seis meses con datos: con menos, el «cambio» es ruido."""
    if len(meses) < 6:
        return None
    ini = sum(m["p50"] for m in meses[:3]) / 3
    fin = sum(m["p50"] for m in meses[-3:]) / 3
    if abs(ini) < 1e-9:
        return None
    return 100 * (fin - ini) / abs(ini)


# El sentido en que un parámetro empeora: la mayoría sube; el TBN baja; la viscosidad, ambos.
EMPEORA_BAJANDO = {"tbn"}
SIN_SENTIDO = {"visc100", "visc40"}


def titulo_evolucion(parametros: Sequence[Dict[str, Any]]) -> Tuple[str, Dict[str, Optional[float]]]:
    """El título de la página de evolución: el parámetro que más empeoró, si
    empeoró más de 15 %; si no, que la flota está estable."""
    cambios: Dict[str, Optional[float]] = {p["codigo"]: cambio_en_periodo(p["meses"]) for p in parametros}
    peor, peor_v = None, 15.0
    for p in parametros:
        v = cambios.get(p["codigo"])
        if v is None or p["codigo"] in SIN_SENTIDO:
            continue
        malo = -v if p["codigo"] in EMPEORA_BAJANDO else v
        if malo > peor_v:
            peor, peor_v = p, malo
    if peor:
        v = cambios[peor["codigo"]]
        return (f"{peor['nombre']}: la mediana de la flota {'bajó' if v < 0 else 'subió'} "
                f"{num(abs(v))} % en el periodo", cambios)
    if any(v is not None for v in cambios.values()):
        return "Los parámetros clave de la flota se mantienen estables en el periodo", cambios
    return "Cómo evolucionan los parámetros clave de la flota", cambios


def generar_flota(d: DatosFlota, asesor: Asesor, enc: Encabezado) -> bytes:
    from fpdf import FPDF
    from app.core import graficos_pdf as g
    from app.core.informe_rendimiento_pdf import Lienzo

    M = 16
    fuente = f"Fuente: programa de análisis de aceite · {d.descripcion or d.periodo}"

    class Informe(FPDF):
        def footer(self):
            if self.page_no() == 1:
                return
            _pie(self, M, fuente)

    pdf = Informe(orientation="L", unit="mm", format="A4")
    pdf.set_auto_page_break(False)
    pdf.alias_nb_pages()
    lz = Lienzo(pdf, M)
    W = pdf.w - 2 * M
    p, c = d.programa, d.cobertura
    r = _datos_resumen(d)
    total = p.get("total_muestras") or 0
    ev = d.evolucion or {}
    dias = int(p.get("dias") or 365)
    fx_mes = _fmt_mes(dias)

    portada(pdf, enc, "Programa de análisis de aceite",
            "Estado de la flota, cómo evoluciona, qué requiere acción y la disciplina del muestreo",
            [f"{num(total)} muestras", f"{num(c.get('compartimentos_analizables'))} compartimentos",
             f"Cobertura {num(c.get('cobertura_pct'), 1)} %"],
            etiqueta="INFORME DE ASESORÍA EN LUBRICACIÓN")

    # ── 1. Resumen ejecutivo: cifras, frases y dos gráficas ──────────────────
    frases = resumen_ejecutivo(r)
    y = lz.pagina("Resumen ejecutivo", frases[0] if len(frases[0]) < 140 else "Lo más importante del periodo",
                  d.descripcion or d.periodo)
    pct_crit = f"{num(100 * (p.get('criticas') or 0) / total, 1)} %" if total else "-"
    acierto = (p.get("diagnostico") or {}).get("acierto_pct")
    y = lz.kpis(y, [
        ("Muestras", num(total), d.periodo),
        ("Críticas", num(p.get("criticas")), f"{pct_crit} del total"),
        ("Cobertura", f"{num(c.get('cobertura_pct'), 1)} %", "Compartimentos con muestra este año"),
        ("Muestreo vencido", num(r["vencidos"]), f"y {num(r['proximos'])} por vencer"),
        ("Acierto del diagnóstico", f"{num(acierto)} %" if acierto is not None else "-",
         "Verificado al intervenir" if acierto is not None else "Sin verificaciones aún"),
    ])
    ancho_frases = W * 0.56
    lz.texto(M, y + 1, "Hallazgos clave", 9, "B", AZUL_NOCHE, ancho_frases)
    y_fin = lz.puntos(M, y + 7.5, ancho_frases, frases, tam=8.8)
    grupos = agrupar_por_hallazgo(d.criticos)
    if grupos and y_fin + 22 < lz.fondo:
        lz.texto(M, y_fin + 4, "Qué hacer primero", 9, "B", AZUL_NOCHE, ancho_frases)
        prioridades = []
        for gr in grupos[:3]:
            accion = gr["accion"] if len(gr["accion"]) <= 150 else gr["accion"][:147].rsplit(" ", 1)[0] + "..."
            prioridades.append(f"{gr['patron']} ({cuantos(gr['equipos'], 'equipo', 'equipos')}): {accion}")
        lz.puntos(M, y_fin + 10.5, ancho_frases, prioridades, tam=8.2, numerados=False)
    xg = M + ancho_frases + 12
    wg = W - ancho_frases - 12
    ps = p.get("por_severidad") or {}
    normal = ps.get("NORMAL", 0)
    precaucion = ps.get("MARGINAL", 0) + ps.get("ALERTA", 0)
    criticas = ps.get("CRITICO", 0) + ps.get("ACCION_INMEDIATA", 0)
    lz.texto(xg, y + 1, "Cómo salieron las muestras del periodo", 9, "B", AZUL_NOCHE, wg)
    g.barra_estado(pdf, xg, y + 8, wg, [("Normal", normal, g.VERDE), ("Precaución", precaucion, g.AMBAR),
                                        ("Crítica", criticas, g.ROJO)])
    # Un mes con dos muestras da 50 % con una sola crítica: se grafican los
    # meses con al menos cinco.
    sev = [x for x in (ev.get("severidad") or []) if (x.get("total") or 0) >= 5]
    yg = y + 27
    lz.texto(xg, yg, "Muestras críticas y en precaución, por mes (%)", 9, "B", AZUL_NOCHE, wg)
    if len(sev) >= 2:
        def pct(campo):
            return [(x["mes"].timestamp(), 100 * x[campo] / x["total"], None) for x in sev]
        g.lineas(pdf, xg, yg + 6, wg, lz.fondo - yg - 16,
                 series=[{"color": g.ROJO, "puntos": pct("criticas"), "grueso": True},
                         {"color": g.AMBAR, "puntos": pct("precaucion")}],
                 fmt_x=fx_mes, fmt_y=lambda v: f"{g.num_corto(v)} %")
        g.leyenda(pdf, xg, lz.fondo - 8, wg, [("Críticas", g.ROJO), ("Precaución", g.AMBAR)], flota=False)
    else:
        lz.texto(xg, yg + 8, "Hacen falta al menos dos meses con muestras para ver la evolución.", 7.5, "",
                 GRIS, wg)

    # ── 2. Cómo evoluciona la flota: medianas mensuales con su franja ────────
    params_ev = [x for x in (ev.get("parametros") or []) if len(x.get("meses") or []) >= 2]
    if params_ev:
        titulo, cambios = titulo_evolucion(params_ev)
        sub = (f"Mediana mensual de «{ev.get('familia_nombre') or ev.get('familia')}» con su rango típico "
               f"(la mitad central de las muestras, P25-P75). Las líneas punteadas son los límites vigentes."
               + (" El segmento tiene otras familias de compartimento: se grafica la de más muestras."
                  if (ev.get("familias") or 0) > 1 else ""))
        y = lz.pagina("Cómo evoluciona la flota", titulo, sub)
        cols, filas_g = 3, 2
        sep = 10
        ancho_g = (W - sep * (cols - 1)) / cols
        alto_g = (lz.fondo - y - 10 - (filas_g - 1) * 9) / filas_g
        limites = ev.get("limites") or {}
        for i, prm in enumerate(params_ev[:cols * filas_g]):
            gx = M + (i % cols) * (ancho_g + sep)
            gy = y + (i // cols) * (alto_g + 9)
            unidad = prm.get("unidad") if prm.get("unidad") and prm.get("unidad") != "—" else ""
            lz.texto(gx, gy, prm["nombre"], 8.6, "B", NEGRO, ancho_g - 40)
            v = cambios.get(prm["codigo"])
            if v is not None:
                malo = (-v if prm["codigo"] in EMPEORA_BAJANDO else v) > 15 and prm["codigo"] not in SIN_SENTIDO
                lz.texto(gx + ancho_g - 40, gy, f"{'+' if v > 0 else ''}{num(v)} % en el periodo", 7, "B",
                         g.ROJO if malo else GRIS, 40, "R")
            lz.texto(gx, gy + 4.3, unidad, 6.5, "", GRIS, ancho_g)
            banda = [{"x": m_["mes"].timestamp(), "p25": m_["p25"], "p50": m_["p50"], "p75": m_["p75"]}
                     for m_ in prm["meses"]]
            g.lineas(pdf, gx, gy + 8, ancho_g, alto_g - 8, banda=banda, limites=limites.get(prm["codigo"]),
                     series=[{"color": AZUL_NOCHE, "puntos": [(b["x"], b["p50"], None) for b in banda],
                              "grueso": True}], fmt_x=fx_mes)
        g.leyenda(pdf, M, lz.fondo - 5, W, [("Mediana de la flota", AZUL_NOCHE),
                                            ("Límite de precaución", g.AMBAR), ("Límite de condena", g.ROJO)])

    # ── 3. Equipos que requieren acción ──────────────────────────────────────
    # Agrupado por hallazgo —qué pasa, en cuántos equipos y qué hacer— con la
    # acción una sola vez. El detalle equipo por equipo va en el anexo A.
    crit = d.criticos
    equipos = len({x.get("placa") for x in crit})
    titulo = (f"{cuantos(equipos, 'equipo requiere', 'equipos requieren')} acción: la causa más frecuente es "
              f"«{grupos[0]['patron']}»"
              if crit else "Ningún equipo requiere acción inmediata en el periodo")
    y = lz.pagina("Equipos que requieren acción", titulo,
                  "Equipos cuya última muestra es crítica según el criterio de norma, agrupados por lo que "
                  "está pasando." + (" El detalle por equipo está en el anexo A." if crit else ""))
    if not crit:
        lz.texto(M, y, "Sin muestras críticas en el periodo.", 9, "", GRIS)
    # Dos columnas: cada hallazgo es una tarjeta que va a la columna más corta.
    sep_c = 12
    ancho_c = (W - sep_c) / 2
    y_col = [y, y]
    for gr in grupos:
        placas = gr["placas"]
        txt_placas = "Equipos: " + ", ".join(placas[:30]) + (f" y {len(placas) - 30} más" if len(placas) > 30 else "")
        pdf.set_font("Helvetica", "", 8.2)
        n_acc = len(pdf.multi_cell(ancho_c - 4, 3.9, limpio(f"Qué hacer: {gr['accion']}"), dry_run=True,
                                   output="LINES", align="L"))
        pdf.set_font("Helvetica", "", 7.2)
        n_pl = len(pdf.multi_cell(ancho_c - 4, 3.4, limpio(txt_placas), dry_run=True, output="LINES", align="L"))
        alto = 11.5 + 3.9 * n_acc + 3.4 * n_pl + 5
        k = 0 if y_col[0] <= y_col[1] else 1
        if y_col[k] + alto > lz.fondo:
            k = 1 - k
            if y_col[k] + alto > lz.fondo:
                y = lz.pagina("Equipos que requieren acción", "Equipos que requieren acción (continuación)")
                y_col = [y, y]
                k = 0
        x, yy = M + k * (ancho_c + sep_c), y_col[k]
        pdf.set_fill_color(*ROJO)
        pdf.rect(x, yy, 1.6, 5.5, "F")
        lz.texto(x + 4, yy + 0.6, gr["patron"], 10.5, "B", AZUL_NOCHE, ancho_c - 4, fuente="Times")
        lz.texto(x + 4, yy + 6.3, f"{cuantos(gr['equipos'], 'equipo', 'equipos')} · "
                                  f"{cuantos(gr['muestras'], 'muestra', 'muestras')}",
                 7, "B", ROJO, ancho_c - 4)
        pdf.set_xy(x + 4, yy + 10.5)
        pdf.set_font("Helvetica", "", 8.2)
        pdf.set_text_color(*NEGRO)
        pdf.multi_cell(ancho_c - 4, 3.9, limpio(f"Qué hacer: {gr['accion']}"), align="L")
        pdf.set_xy(x + 4, pdf.get_y() + 0.8)
        pdf.set_font("Helvetica", "", 7.2)
        pdf.set_text_color(*GRIS)
        pdf.multi_cell(ancho_c - 4, 3.4, limpio(txt_placas), align="L")
        y_col[k] = pdf.get_y() + 6

    # ── 4. Qué está fallando ─────────────────────────────────────────────────
    params = [x for x in (p.get("parametros") or []) if x.get("cantidad")]
    titulo = (f"{params[0]['etiqueta']} es el parámetro que más se sale de rango"
              if params else "Ningún parámetro se salió de rango en el periodo")
    y = lz.pagina("Qué está fallando", titulo,
                  "Hallazgos por parámetro y muestras críticas por cada 100, por marca de vehículo.")
    mitad = (W - 10) / 2
    y1 = lz.barras(M, y, mitad, "Hallazgos por parámetro",
                   [(x["etiqueta"], float(x["cantidad"])) for x in params[:14]], lambda v: num(v))
    marcas = (p.get("por_marca") or {}).get("grupos") or []
    y2 = lz.barras(M + mitad + 10, y, mitad, "Muestras críticas por cada 100, por marca",
              [(x["etiqueta"], 100 * (x.get("criticas") or 0) / x["cantidad"])
               for x in sorted(marcas, key=lambda gg: -(gg.get("criticas") or 0) / max(gg["cantidad"], 1))
               if x.get("cantidad")][:14],
              lambda v: num(v, 1), mejor_menor=True)
    # La mitad de abajo: el mismo corte por motor y por línea, que es donde se
    # ve si el problema es de un modelo de motor y no de toda la flota.
    y_abajo = max(y1, y2) + 6
    def tasa(grupos_):
        return [(x["etiqueta"], 100 * (x.get("criticas") or 0) / x["cantidad"])
                for x in sorted(grupos_, key=lambda gg: -(gg.get("criticas") or 0) / max(gg["cantidad"], 1))
                if x.get("cantidad") and x.get("cantidad") >= 5]
    motores = tasa((p.get("por_motor") or {}).get("grupos") or [])
    lineas_v = tasa((p.get("por_linea") or {}).get("grupos") or [])
    filas_abajo = int((lz.fondo - y_abajo - 18) // 5.4)
    cortes = [(t, f) for t, f in (("Muestras críticas por cada 100, por motor", motores),
                                  ("Muestras críticas por cada 100, por línea", lineas_v)) if f]
    if filas_abajo >= 3:
        for i, (t, f_) in enumerate(cortes):
            lz.barras(M + i * (mitad + 10), y_abajo, mitad, t, f_[:filas_abajo], lambda v: num(v, 1),
                      mejor_menor=True)
    if params and params[0].get("origen"):
        lz.nota(M, lz.fondo - 5, W, f"De dónde suele venir {params[0]['etiqueta'].lower()}: {params[0]['origen']}. "
                                     "En las tasas por motor y por línea solo entran grupos con 5 muestras o más.")

    # ── 5. Disciplina del muestreo ───────────────────────────────────────────
    venc = sorted((x for x in d.pendientes if x.get("estado") == "VENCIDO"),
                  key=lambda x: -(x.get("avance_pct") or 0))
    titulo = (f"{cuantos(len(venc), 'compartimento tiene', 'compartimentos tienen')} el muestreo vencido" if venc
              else "El muestreo está al día")
    y = lz.pagina("Disciplina del muestreo", titulo,
                  "Lo que no se muestrea no se puede proteger. Se cuenta desde la última toma de la carga viva "
                  "contra la frecuencia de cada compartimento.")
    y = lz.kpis(y, [
        ("Compartimentos", num(c.get("compartimentos_analizables")), "Con seguimiento"),
        ("Con muestra este año", num(c.get("con_muestra_en_el_anio")), f"{num(c.get('cobertura_pct'), 1)} %"),
        ("Nunca muestreados", num(r["sin_historico"]), "Sin línea base"),
        ("Vencidos", num(r["vencidos"]), "Superaron la frecuencia"),
        ("Por vencer", num(r["proximos"]), "Más del 90 %"),
    ])

    def filas_venc(lista):
        return [[x.get("activo") or "-", x.get("compartimento") or "-",
                 f"{num(x.get('desde_ultima'))} {UNIDAD.get((x.get('unidad') or '').upper(), '')}",
                 f"{num(x.get('frecuencia_muestreo'))}", f"{num(x.get('avance_pct'))} %",
                 fecha_corta(x.get("ultima_muestra")) if x.get("ultima_muestra") else "Nunca"] for x in lista]
    cols_venc = [("Equipo", 14, "L"), ("Compartimento", 22, "L"), ("Desde la última toma", 18, "R"),
                 ("Frecuencia", 12, "R"), ("Avance", 10, "R"), ("Última muestra", 20, "L")]
    if venc:
        cupo = int((lz.fondo - y - 14) // 5.0)
        lz.texto(M, y + 1, "Los más atrasados", 8.5, "B", NEGRO, W)
        y, _ = lz.tabla(M, y + 7, W, cols_venc, filas_venc(venc[:cupo]))
        if len(venc) > cupo:
            lz.nota(M, y + 2, W, f"Se muestran los {cupo} más atrasados de {num(len(venc))}. La lista completa "
                                 "está en el anexo B.")

    # ── 6. Costo y vida del aceite (solo si hay con qué) ─────────────────────
    drenajes = p.get("drenajes") or []
    total_dren = sum(x.get("cantidad") or 0 for x in drenajes)
    evitables = sum(x.get("cantidad") or 0 for x in drenajes if x.get("evitable"))
    costos = p.get("costos") or []
    if total_dren >= 5 or costos:
        titulo = (f"{num(100 * evitables / total_dren)} % de los cambios de aceite fueron por un motivo evitable"
                  if total_dren and evitables else "Costo y vida del aceite")
        y = lz.pagina("Costo y vida del aceite", titulo,
                      "Por qué se cambia el aceite, cuánto rinde, y cuánto cuesta cada unidad de vida lubricada "
                      "(aceite, filtro, mano de obra y rellenos).")
        costo_total = sum(x.get("costo_total") or 0 for x in costos)
        y = lz.kpis(y, [
            ("Cambios de aceite", num(total_dren), d.periodo),
            ("Por motivo evitable", num(evitables), f"{num(100 * evitables / total_dren)} % del total"
             if total_dren else "-"),
            ("Costo registrado", f"${num(costo_total)}", "Aceite, filtro, mano de obra y rellenos"),
        ]) + 2
        lz.barras(M, y, mitad, "Cambios de aceite por motivo",
                  [(x["etiqueta"] + (" (evitable)" if x.get("evitable") else ""), float(x["cantidad"]))
                   for x in drenajes[:12]], lambda v: num(v))
        filas = [[x["etiqueta"], UNIDAD.get((x.get("unidad") or "").upper(), x.get("unidad") or ""),
                  num(x.get("cargas")), f"${num(x.get('costo_total'))}",
                  f"${num(x.get('costo_por_unidad'), 2)}" if x.get("costo_por_unidad") is not None else "-"]
                 for x in costos]
        if filas:
            lz.texto(M + mitad + 10, y, "Costo por unidad de vida", 8.5, "B", NEGRO, mitad)
            lz.tabla(M + mitad + 10, y + 6, mitad, [("Compartimento", 30, "L"), ("Unidad", 10, "L"),
                                                    ("Cargas", 12, "R"), ("Costo total", 22, "R"),
                                                    ("Por unidad", 18, "R")], filas, resaltar=4)

    # ── 7. Cómo leer este informe: estados y glosario ────────────────────────
    y = lz.pagina("Cómo leer este informe", "Qué significa cada estado y cada parámetro",
                  "Para quien no lee análisis de aceite a diario: lo mínimo para entender las páginas anteriores.")
    ancho = (W - 3 * 8) / 4
    fin = y
    for i, (tit, color, texto) in enumerate(COMO_LEER):
        x = M + i * (ancho + 8)
        pdf.set_fill_color(*color)
        pdf.rect(x, y, ancho, 0.9, "F")
        lz.texto(x, y + 2.2, tit, 9, "B", color, ancho)
        pdf.set_xy(x, y + 7)
        pdf.set_font("Helvetica", "", 7.8)
        pdf.set_text_color(*NEGRO)
        pdf.multi_cell(ancho, 3.8, limpio(texto), align="L")
        fin = max(fin, pdf.get_y())
    y = fin + 7
    lz.texto(M, y, "Los parámetros", 9, "B", AZUL_NOCHE, W)
    y += 6
    col_w = (W - 12) / 2
    mitad_g = (len(GLOSARIO) + 1) // 2
    fin_glosario = y
    for j, columna in enumerate((GLOSARIO[:mitad_g], GLOSARIO[mitad_g:])):
        yy = y
        x = M + j * (col_w + 12)
        for nombre, texto in columna:
            lz.texto(x, yy, nombre, 7.8, "B", NEGRO, 44)
            pdf.set_xy(x + 46, yy - 0.4)
            pdf.set_font("Helvetica", "", 7.4)
            pdf.set_text_color(*NEGRO)
            pdf.multi_cell(col_w - 46, 3.6, limpio(texto), align="L")
            yy = max(pdf.get_y(), yy + 4) + 2.2
        fin_glosario = max(fin_glosario, yy)

    # ── 8. Firma y alcance: al pie de la misma página si cabe ────────────────
    y = fin_glosario + 6
    if y + 55 > lz.fondo:
        y = lz.pagina("Firma y alcance", "Responsable del informe",
                      "Quién interpreta, con qué criterio, y hasta dónde llega la recomendación.")
    else:
        lz.texto(M, y, "FIRMA Y ALCANCE", 6.8, "B", MARCA, W)
        pdf.set_draw_color(*AZUL_NOCHE)
        pdf.set_line_width(0.35)
        pdf.line(M, y + 5, M + W, y + 5)
        y += 6
    _firma(pdf, M, y + 4, 90, asesor, enc.generado_en)
    pdf.set_xy(M + 110, y + 6)
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_text_color(*NEGRO)
    pdf.multi_cell(W - 110, 4.4, limpio(asesor.nota or NOTA_POR_OMISION), align="L")
    pdf.set_xy(M + 110, pdf.get_y() + 4)
    pdf.set_font("Helvetica", "I", 7.5)
    pdf.set_text_color(*GRIS)
    pdf.multi_cell(W - 110, 3.8, limpio(
        "Métodos de ensayo y criterios: ASTM D5185 (metales), ASTM D445 (viscosidad), ASTM D2896 / D4739 "
        "(TBN), ASTM D664 (TAN), ASTM D6304 (agua), ASTM D2982 (glicol), ISO 4406 (limpieza), ASTM D7720 "
        "(límites estadísticos de la flota), SAE J300 (grados de viscosidad), y la práctica publicada por "
        "ICML. Los límites ajustados por la empresa se identifican como tales en el sistema."), align="L")

    # ── Anexos: el detalle que el ingeniero consulta y el gerente no necesita ─
    if crit:
        filas = [[x.get("placa") or "-", x.get("compartimento") or "-", fecha_corta(x.get("fecha_toma")),
                  x.get("tipo") or "-", x.get("patron") or "-",
                  SEVERIDAD.get(x.get("severidad_norma") or "", ("-",))[0].capitalize()] for x in crit]
        y = lz.pagina("Anexo A", "Detalle de los equipos que requieren acción",
                      "Cada muestra crítica con su hallazgo, de la más urgente a la menos urgente.")
        TOPE = 150
        resto = filas[:TOPE]
        if len(filas) > TOPE:
            y = 2 + lz.nota(M, y, W, f"Se listan las {TOPE} más urgentes de {num(len(filas))}. La lista "
                                        "completa está en la pantalla de interpretación, pestaña Conclusiones.")
        while resto:
            y, resto = lz.tabla(M, y, W, [("Placa", 12, "L"), ("Compartimento", 18, "L"), ("Fecha", 12, "L"),
                                          ("Hallazgo (parámetros fuera de rango)", 30, "L"),
                                          ("Qué está pasando", 32, "L"), ("Severidad", 16, "L")],
                                resto, alto=5.2, tam=7.2)
            if resto:
                y = lz.pagina("Anexo A", "Detalle de los equipos que requieren acción (continuación)")
    if venc:
        y = lz.pagina("Anexo B", "Compartimentos con el muestreo vencido",
                      "Del más atrasado al menos atrasado.")
        resto = filas_venc(venc)
        while resto:
            y, resto = lz.tabla(M, y, W, cols_venc, resto)
            if resto:
                y = lz.pagina("Anexo B", "Compartimentos con el muestreo vencido (continuación)")
    return bytes(pdf.output())

def agrupar_por_hallazgo(filas: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Las muestras críticas agrupadas por patrón, del que más equipos toca al
    que menos. La acción es la del asesor si la escribió en alguna, y si no la
    del criterio de norma."""
    grupos: Dict[str, Dict[str, Any]] = {}
    for x in filas:
        k = x.get("patron") or "Sin patrón definido"
        g = grupos.setdefault(k, {"patron": k, "muestras": 0, "placas": [], "accion": None,
                                  "de_persona": False})
        g["muestras"] += 1
        if x.get("placa") and x["placa"] not in g["placas"]:
            g["placas"].append(x["placa"])
        if x.get("accion_de_persona") and not g["de_persona"]:
            g["accion"], g["de_persona"] = x.get("accion_sugerida"), True
        elif not g["accion"]:
            g["accion"] = x.get("accion_sugerida")
    salida = []
    for g in grupos.values():
        g["equipos"] = len(g["placas"])
        g["accion"] = g["accion"] or "Revisar el equipo."
        salida.append(g)
    return sorted(salida, key=lambda g: (-g["equipos"], -g["muestras"]))


# ═════════════════════════════════════════════════════════════════════════════
# INFORME DE TENDENCIAS
#
# La pestaña «Tendencias» en papel: una gráfica por variable, una línea por
# equipo, la franja de la flota detrás y los límites. Arranca con lo que un
# gerente necesita —qué equipos se salen y en qué variables— y sigue con las
# gráficas, seis por página, que es lo que mira el ingeniero.
# ═════════════════════════════════════════════════════════════════════════════

UNIDAD_EJE = {"KM": "kilómetros", "HORAS": "horas", "DIAS": "días desde la primera muestra"}


def hallazgos_tendencias(t: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Por equipo dibujado: en qué variables su ÚLTIMA muestra está fuera de
    rango. De lo peor a lo mejor. Puro, para poder probarlo."""
    malos: Dict[int, Dict[str, List[str]]] = {}
    for prm in t.get("parametros") or []:
        for linea in prm.get("lineas") or []:
            if not linea.get("puntos"):
                continue
            ultimo = max(linea["puntos"], key=lambda q: q["x"])
            estado = (ultimo.get("estado") or "NORMAL").upper()
            if estado in ("MARGINAL", "CRITICO"):
                e = malos.setdefault(linea["id"], {"criticas": [], "precaucion": []})
                (e["criticas"] if estado == "CRITICO" else e["precaucion"]).append(prm["nombre"])
    salida = []
    for s in t.get("series") or []:
        e = malos.get(s["id"], {"criticas": [], "precaucion": []})
        salida.append({**s, "criticas": e["criticas"], "precaucion": e["precaucion"]})
    return sorted(salida, key=lambda x: (-len(x["criticas"]), -len(x["precaucion"]), x["equipo"]))


def generar_tendencias(t: Dict[str, Any], asesor: Asesor, enc: Encabezado, descripcion: str) -> bytes:
    from fpdf import FPDF
    from app.core import graficos_pdf as g
    from app.core.informe_rendimiento_pdf import Lienzo

    M = 16
    fuente = f"Fuente: programa de análisis de aceite · tendencias · {descripcion}"

    class Informe(FPDF):
        def footer(self):
            if self.page_no() == 1:
                return
            _pie(self, M, fuente)

    pdf = Informe(orientation="L", unit="mm", format="A4")
    pdf.set_auto_page_break(False)
    pdf.alias_nb_pages()
    lz = Lienzo(pdf, M)
    W = pdf.w - 2 * M
    por_fecha = t.get("eje") == "fecha"
    unidad = t.get("unidad")
    eje_txt = ("la fecha de toma" if por_fecha
               else f"la lectura del equipo ({UNIDAD_EJE.get(unidad or '', unidad or '')})")
    series = t.get("series") or []
    color_de = {s["id"]: g.SERIES[i % len(g.SERIES)] for i, s in enumerate(series)}
    params = t.get("parametros") or []

    def fx(v):
        return datetime.fromtimestamp(v).strftime("%m/%y") if por_fecha else g.num_corto(v)

    def xs(v):          # el eje de fechas llega en milisegundos
        return v / 1000 if por_fecha else v

    portada(pdf, enc, "Tendencias del análisis de aceite",
            f"Cada variable contra {eje_txt}: los equipos, la flota y los límites",
            [f"{num(t.get('muestras'))} muestras", cuantos(len(series), "equipo graficado", "equipos graficados"),
             cuantos(len(params), "variable", "variables")], etiqueta="INFORME DE ASESORÍA EN LUBRICACIÓN")

    # ── Resumen: qué equipos se salen y en qué ──────────────────────────────
    estado = hallazgos_tendencias(t)
    con_critica = [e for e in estado if e["criticas"]]
    titulo = (f"{cuantos(len(con_critica), 'equipo tiene', 'equipos tienen')} su última muestra en condena "
              "en al menos una variable" if con_critica else
              "Ninguno de los equipos graficados tiene su última muestra en condena")
    y = lz.pagina("Resumen", titulo, descripcion)
    y = lz.kpis(y, [
        ("Muestras en el eje", num(t.get("muestras")), "Del segmento filtrado"),
        ("Equipos graficados", num(len(series)), "Los de más muestras, o los escogidos"),
        ("Variables", num(len(params)), "Con datos suficientes"),
        ("Eje horizontal", "Fecha" if por_fecha else (UNIDAD.get(unidad or "", unidad or "-")).capitalize(),
         "Fecha de toma" if por_fecha else "Lectura del equipo"),
    ])
    lz.texto(M, y + 1, "Estado de la última muestra de cada equipo", 9, "B", AZUL_NOCHE, W)
    y += 7
    cols = [("", 3, "L"), ("Equipo", 14, "L"), ("Compartimento", 22, "L"), ("Muestras", 8, "R"),
            ("En condena", 26, "L"), ("En precaución", 27, "L")]
    filas = [["", e["equipo"], e["compartimento"], num(e["muestras"]),
              ", ".join(e["criticas"]) or "-", ", ".join(e["precaucion"]) or "-"] for e in estado]
    y_tabla = y
    y, _ = lz.tabla(M, y, W, cols, filas, alto=5.6)
    total_w = sum(c[1] for c in cols)
    for i, e in enumerate(estado):      # el color de cada equipo, el mismo de las gráficas
        pdf.set_fill_color(*color_de.get(e["id"], AZUL_NOCHE))
        pdf.rect(M + 1, y_tabla + 5.3 + i * 5.6 + 1.5, W * 3 / total_w - 2.5, 2.6, "F")
    notas = []
    if t.get("fuera_de_unidad"):
        notas.append(f"{num(t['fuera_de_unidad'])} muestras son de equipos que se miden en otra unidad y no "
                     "entran en este eje.")
    if t.get("sin_medidor"):
        notas.append(f"{num(t['sin_medidor'])} muestras no tienen lectura del equipo y se excluyen.")
    if t.get("lecturas_atipicas"):
        notas.append(f"{len(t['lecturas_atipicas'])} lecturas del equipo fuera de toda proporción no se "
                     "dibujan: revise el dato.")
    if len(t.get("familias") or []) > 1:
        notas.append("El segmento mezcla familias de compartimento: filtre por una para ver los límites.")
    if notas:
        y = lz.nota(M, y + 3, W, " ".join(notas))
    # Qué variables se salen más en los equipos graficados: la otra mitad de la
    # historia (la tabla dice quién; esto, en qué).
    fuera = []
    for prm in params:
        n = sum(1 for ln in prm.get("lineas") or [] for q in ln["puntos"]
                if (q.get("estado") or "").upper() in ("MARGINAL", "CRITICO"))
        if n:
            fuera.append((prm["nombre"], float(n)))
    fuera.sort(key=lambda x: -x[1])
    filas_max = int((lz.fondo - y - 20) // 5.4)
    if fuera and filas_max >= 3:
        lz.barras(M, y + 8, W * 0.55, "Muestras fuera de rango por variable, en los equipos graficados",
                  fuera[:filas_max], lambda v: num(v))

    # ── Las gráficas: seis por página ───────────────────────────────────────
    leyenda = [(f"{s['equipo']} · {s['compartimento']}", color_de[s["id"]]) for s in series]
    por_pagina, cols_g = 6, 3
    for k in range(0, len(params), por_pagina):
        bloque = params[k:k + por_pagina]
        y = lz.pagina("Tendencias", f"Cada variable contra {eje_txt}" + (" (continuación)" if k else ""),
                      "Una línea por equipo; la franja gris es lo que hace la mitad central de la flota a esa "
                      "misma altura (P25-P75) y la punteada gris, su mediana. Puntos ámbar y rojos: muestras en "
                      "precaución y en condena.")
        alto_leyenda = 4.5 * (1 + len(leyenda) // 4)
        sep = 10
        ancho_g = (W - sep * (cols_g - 1)) / cols_g
        alto_g = (lz.fondo - y - alto_leyenda - 6 - 9) / 2
        for i, prm in enumerate(bloque):
            gx = M + (i % cols_g) * (ancho_g + sep)
            gy = y + (i // cols_g) * (alto_g + 9)
            un = prm.get("unidad") if prm.get("unidad") and prm.get("unidad") != "—" else ""
            lz.texto(gx, gy, prm["nombre"], 8.6, "B", NEGRO, ancho_g - 22)
            lz.texto(gx + ancho_g - 22, gy, un, 6.8, "", GRIS, 22, "R")
            g.lineas(pdf, gx, gy + 4.5, ancho_g, alto_g - 4.5,
                     series=[{"color": color_de.get(ln["id"], AZUL_NOCHE),
                              "puntos": [(xs(q["x"]), q["y"], q.get("estado")) for q in ln["puntos"]]}
                             for ln in prm.get("lineas") or []],
                     banda=[{**b, "x": xs(b["x"])} for b in prm.get("banda") or []],
                     limites=prm.get("limite"), fmt_x=fx)
        g.leyenda(pdf, M, lz.fondo - alto_leyenda, W, leyenda)

    # ── Cómo leer y firma ────────────────────────────────────────────────────
    y = lz.pagina("Cómo leer este informe", "Qué significa cada estado y quién lo firma",
                  "Los límites son los vigentes de la familia de compartimento: norma, ajustes de la empresa y, "
                  "en los metales de desgaste, la estadística de la propia flota.")
    ancho = (W - 3 * 8) / 4
    fin = y
    for i, (tit, color, texto) in enumerate(COMO_LEER):
        x = M + i * (ancho + 8)
        pdf.set_fill_color(*color)
        pdf.rect(x, y, ancho, 0.9, "F")
        lz.texto(x, y + 2.2, tit, 9, "B", color, ancho)
        pdf.set_xy(x, y + 7)
        pdf.set_font("Helvetica", "", 7.8)
        pdf.set_text_color(*NEGRO)
        pdf.multi_cell(ancho, 3.8, limpio(texto), align="L")
        fin = max(fin, pdf.get_y())
    y = fin + 12
    _firma(pdf, M, y, 90, asesor, enc.generado_en)
    pdf.set_xy(M + 110, y + 2)
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_text_color(*NEGRO)
    pdf.multi_cell(W - 110, 4.4, limpio(asesor.nota or NOTA_POR_OMISION), align="L")
    return bytes(pdf.output())
