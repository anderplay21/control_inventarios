"""
La biblioteca técnica de Lubr-IA: libros y manuales de lubricación convertidos
en fragmentos buscables, con su título y su página.

POR QUÉ ASÍ Y NO «ENTRENANDO» EL MODELO
Un modelo de lenguaje no se reentrena con unos PDF; lo que sí se puede es darle
una herramienta que busque en ellos y le devuelva los pasajes pertinentes con su
cita. Así lo que responde Lubr-IA sale de la bibliografía que escogió el asesor
—y dice de dónde—, en lugar de salir de su memoria general.

LOS PDF NO VAN AL REPOSITORIO
Son libros con derechos de autor. Se extraen acá a un archivo de fragmentos
(`.jsonl.gz`) que se carga en la base con `cargar`; ni los PDF ni ese archivo se
suben a git. Lubr-IA devuelve extractos cortos con la cita, no capítulos.

Uso (dentro del contenedor del backend, que trae pdftotext y tesseract):
    python tools/biblioteca_lubricacion.py extraer <carpeta_pdfs> <salida.jsonl.gz>
    python tools/biblioteca_lubricacion.py cargar <salida.jsonl.gz>
    python tools/biblioteca_lubricacion.py buscar "hollín en motor diésel"

La tabla vive en el esquema `public` y la comparten todas las empresas: es
bibliografía, no datos de un cliente.
"""
import asyncio
import gzip
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, Iterator, List, Optional

# Carpetas que no son conocimiento técnico (cotizaciones, certificados).
EXCLUIR = ("5 Cursos y certificados",)

# Títulos legibles para la cita. Lo que no esté acá usa el nombre del archivo.
TITULOS: Dict[str, str] = {
    "12-lubricacion-de-maquinaria": "Lubricación de maquinaria",
    "Friction, wear, lubrication a textbook in tribology (Ajayi, Layo Ludema, K. C)":
        "Ludema y Ajayi — Friction, Wear, Lubrication: A Textbook in Tribology (2.ª ed.)",
    "Friction_Wear_Lubrication_A_Textbook_in_Tribology_ISBN0849326850":
        "Ludema — Friction, Wear, Lubrication: A Textbook in Tribology",
    "Mecánico - MANUAL TECNICO MECANICO LUBRICACION 2 NIVEL INTERMEDIO":
        "Manual técnico mecánico de lubricación, nivel intermedio",
    "TRIBOLOGIA_Y_LUBRICACION_Dictado_a_Servi": "Tribología y lubricación (curso)",
    "lubricacion-industrial-3": "Lubricación industrial",
    "machinery-lubrication-": "Machinery Lubrication",
    "machinery-lubrication-and-reliability (resumen)": "Machinery Lubrication and Reliability (resumen)",
    "machinery-lubrication-and-reliability": "Machinery Lubrication and Reliability",
    "pdf-tribologia-y-lubricacion": "Tribología y lubricación",
    "tribology-friction-and-wear-of-engineering-materials":
        "Hutchings — Tribology: Friction and Wear of Engineering Materials",
    "uf1215-mantenimiento-de-sistemas-de-refrigeracion-y-lubricacion-de-los-motores-termicos":
        "UF1215 — Mantenimiento de sistemas de refrigeración y lubricación de los motores térmicos",
    "BOOK-LUBRICACION_MLTI-MLAI": "Noria — Lubricación MLT I / MLA I",
    "machinery-lubrication-technician-mlt-i-and-ii-certification-exam-guide":
        "Noria — Machinery Lubrication Technician (MLT) I y II, guía de certificación",
    "mla-ii-noria-pdf": "Noria — Machinery Lubrication Analyst (MLA) II",
    "noria-6": "Noria — Lubricación (módulo 6)",
    "noria-lubricacion-2": "Noria — Lubricación (módulo 2)",
    "ANALISIS DE MUESTRAS DE ACEITE": "Análisis de muestras de aceite",
    "ANALISIS DE MUESTRAS DE ACEITE-1": "Análisis de muestras de aceite",
    "ANALISIS DE MUESTRAS DE ACEITE-2": "Análisis de muestras de aceite",
    "APP-application-of-astm-standard-d7720-to-used-oil-data":
        "Aplicación de la norma ASTM D7720 a datos de aceite usado",
    "MUESTREO DE LUBRICANTES": "Muestreo de lubricantes",
    "Oil-Analysis-Handbook": "Oil Analysis Handbook",
    "interpretacion-de-analisis-de-lubricante-diagnostico-y-pronostico-para-la-toma-de-decisiones-sustentadas-2":
        "Interpretación de análisis de lubricante: diagnóstico y pronóstico",
    "oil-analysis-basic-ed2pdf": "Oil Analysis Basics (2.ª ed.)",
    "Lubricantes ECSTAR": "Catálogo de lubricantes ECSTAR",
    "MEC-TL-Aceite": "Ficha técnica: aceites (MEC-TL)",
    "MEC-TL-Grasa": "Ficha técnica: grasas (MEC-TL)",
    "Motor Oil Guide 2020 Spanish": "Guía de aceites de motor 2020",
    "Tutorial para calculo de viscosidad del lubricante": "Tutorial para el cálculo de la viscosidad del lubricante",
}

CATEGORIAS = {
    "1": "Tribología y lubricación", "2": "Certificación MLT/MLA (Noria)",
    "3": "Análisis y muestreo de aceite", "4": "Catálogos, fichas y tutoriales",
}

TAMANO = 1400          # caracteres por fragmento
MINIMO_PAGINA = 120    # menos que esto en una página = escaneada → OCR
ES = (" de ", " la ", " el ", " que ", " los ", " las ", " del ", " en ", " por ", " para ")
EN = (" the ", " of ", " and ", " is ", " to ", " in ", " that ", " for ", " with ", " are ")


def idioma(texto: str) -> str:
    t = f" {texto.lower()} "
    return "en" if sum(t.count(w) for w in EN) > sum(t.count(w) for w in ES) else "es"


def limpiar(texto: str) -> str:
    texto = texto.replace("­", "")
    texto = re.sub(r"(\w)-\n(\w)", r"\1\2", texto)          # palabras partidas al final de línea
    texto = re.sub(r"[ \t]+", " ", texto)
    texto = re.sub(r"\n{2,}", "\n\n", texto)
    return texto.strip()


def paginas_de(pdf: Path) -> List[str]:
    """El texto de cada página; las que vienen escaneadas pasan por OCR."""
    crudo = subprocess.run(["pdftotext", "-q", "-layout", str(pdf), "-"],
                           capture_output=True).stdout.decode("utf-8", "ignore")
    paginas = crudo.split("\f")
    if paginas and not paginas[-1].strip():
        paginas.pop()
    for i, texto in enumerate(paginas):
        if len(texto.strip()) >= MINIMO_PAGINA:
            continue
        with tempfile.TemporaryDirectory() as tmp:
            base = os.path.join(tmp, "p")
            subprocess.run(["pdftoppm", "-q", "-r", "200", "-gray", "-f", str(i + 1), "-l", str(i + 1),
                            "-png", str(pdf), base], capture_output=True)
            imagenes = sorted(Path(tmp).glob("p*.png"))
            if not imagenes:
                continue
            ocr = subprocess.run(["tesseract", str(imagenes[0]), "-", "-l", "spa+eng", "--psm", "3"],
                                 capture_output=True).stdout.decode("utf-8", "ignore")
            if len(ocr.strip()) > len(texto.strip()):
                paginas[i] = ocr
    return [limpiar(p) for p in paginas]


def fragmentos(paginas: List[str]) -> Iterator[dict]:
    """Trozos de ~TAMANO caracteres que respetan los párrafos y saben de qué
    páginas salieron."""
    actual, desde, hasta = "", None, None
    for num, texto in enumerate(paginas, start=1):
        for parrafo in re.split(r"\n\s*\n", texto):
            parrafo = re.sub(r"\s*\n\s*", " ", parrafo).strip()
            if len(parrafo) < 3:
                continue
            while len(parrafo) > TAMANO * 1.5:                   # párrafo enorme: por frases
                corte = parrafo.rfind(". ", 0, TAMANO)
                corte = corte + 1 if corte > TAMANO // 3 else TAMANO
                trozo, parrafo = parrafo[:corte].strip(), parrafo[corte:].strip()
                if actual:
                    yield {"pagina": desde, "pagina_fin": hasta, "texto": actual}
                yield {"pagina": num, "pagina_fin": num, "texto": trozo}
                actual, desde, hasta = "", None, None
            if actual and len(actual) + len(parrafo) > TAMANO:
                yield {"pagina": desde, "pagina_fin": hasta, "texto": actual}
                actual, desde = "", None
            actual = f"{actual}\n{parrafo}" if actual else parrafo
            desde = desde or num
            hasta = num
    if actual:
        yield {"pagina": desde, "pagina_fin": hasta, "texto": actual}


def extraer(carpeta: str, salida: str) -> None:
    raiz = Path(carpeta)
    vistos = set()
    total = 0
    with gzip.open(salida, "wt", encoding="utf-8") as out:
        for pdf in sorted(raiz.rglob("*.pdf")):
            rel = pdf.relative_to(raiz)
            if any(str(rel).startswith(x) for x in EXCLUIR):
                continue
            paginas = paginas_de(pdf)
            titulo = TITULOS.get(pdf.stem, pdf.stem.replace("_", " ").replace("-", " ").strip())
            categoria = CATEGORIAS.get(str(rel)[:1], str(rel.parent))
            lengua = idioma(" ".join(paginas[:30])[:60000])
            n = 0
            for frag in fragmentos(paginas):
                if len(frag["texto"]) < 80:                       # índices, pies de página sueltos
                    continue
                huella = hashlib.md5(re.sub(r"\W+", "", frag["texto"].lower()).encode()).hexdigest()
                if huella in vistos:                               # el mismo texto en otra copia del PDF
                    continue
                vistos.add(huella)
                out.write(json.dumps({"documento": str(rel), "titulo": titulo, "categoria": categoria,
                                      "idioma": lengua, **frag}, ensure_ascii=False) + "\n")
                n += 1
            total += n
            print(f"{len(paginas):5d} págs  {n:5d} fragmentos  {lengua}  {titulo}", flush=True)
    print(f"TOTAL {total} fragmentos → {salida}")


# ── La base ──────────────────────────────────────────────────────────────────

DDL = """
CREATE TABLE IF NOT EXISTS public.lube_biblioteca_fragmento (
    id          SERIAL PRIMARY KEY,
    documento   VARCHAR(300) NOT NULL,
    titulo      VARCHAR(300) NOT NULL,
    categoria   VARCHAR(120),
    idioma      VARCHAR(2) NOT NULL DEFAULT 'es',
    pagina      INTEGER,
    pagina_fin  INTEGER,
    texto       TEXT NOT NULL,
    -- Sin tildes y con el diccionario del idioma del libro: quien pregunta
    -- escribe «lubricacion» y el libro dice «lubricación».
    tsv         TSVECTOR GENERATED ALWAYS AS (
        to_tsvector(CASE WHEN idioma = 'en' THEN 'english'::regconfig ELSE 'spanish'::regconfig END,
                    translate(lower(titulo || ' ' || texto), 'áéíóúüñ', 'aeiouun'))
    ) STORED
);
CREATE INDEX IF NOT EXISTS ix_lube_biblioteca_tsv ON public.lube_biblioteca_fragmento USING GIN (tsv);
"""


async def cargar(archivo: str) -> None:
    from sqlalchemy import text
    from app.core.database import engine
    filas = [json.loads(l) for l in gzip.open(archivo, "rt", encoding="utf-8")]
    async with engine.begin() as con:
        for sentencia in DDL.split(";"):
            if sentencia.strip():
                await con.exec_driver_sql(sentencia)
        # Se reemplaza la biblioteca entera: es una foto de la carpeta.
        await con.exec_driver_sql("TRUNCATE public.lube_biblioteca_fragmento RESTART IDENTITY")
        for i in range(0, len(filas), 500):
            await con.execute(text(
                "INSERT INTO public.lube_biblioteca_fragmento "
                "(documento, titulo, categoria, idioma, pagina, pagina_fin, texto) "
                "VALUES (:documento, :titulo, :categoria, :idioma, :pagina, :pagina_fin, :texto)"),
                filas[i:i + 500])
    print(f"cargados {len(filas)} fragmentos")


async def buscar(consulta: str) -> None:
    import app.main  # noqa: F401  (registra los modelos)
    from app.core.tittanbot.lubria import buscar_en_biblioteca
    from app.core.database import AsyncSessionLocal
    async with AsyncSessionLocal() as db:
        for r in await buscar_en_biblioteca(db, consulta, None, 5):
            print(f"\n[{r['rango']}] {r['titulo']}, p. {r['paginas']}\n  {r['extracto'][:400]}")


if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "extraer":
        extraer(sys.argv[2], sys.argv[3])
    elif len(sys.argv) >= 3 and sys.argv[1] == "cargar":
        asyncio.run(cargar(sys.argv[2]))
    elif len(sys.argv) >= 3 and sys.argv[1] == "buscar":
        asyncio.run(buscar(" ".join(sys.argv[2:])))
    else:
        print(__doc__)
