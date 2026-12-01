"""
Información exógena: formatos 1001 a 2276 desde los movimientos por tercero.

Cada formato y año tiene sus columnas, su tope de cuantías menores y (cuando se
carga) la plantilla XML y el XSD de la versión que prescriba la DIAN. Los
conceptos dicen qué cuentas alimentan qué columna y con qué fuente del valor.

La estructura XML de cada formato cambia con las resoluciones (versiones del
anexo técnico), así que no está escrita en el código: se configura por año
desde la especificación técnica oficial. Si el formato tiene XSD, el XML se
valida contra él antes de guardarse.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import erp_motor
from app.core.erp_reportes import CERO, Columna, Fila, TablaReporte, cuentas_de, encabezado
from app.infrastructure.models.erp import (
    ERPComprobante, ERPComprobanteLinea, ERPEmpresa, NaturalezaCuenta,
)
from app.infrastructure.models.erp_nucleo import ERPTercero
from app.infrastructure.models.erp_reportes import (
    ERPExogenaConcepto, ERPExogenaEnvio, ERPExogenaFormato,
)


class ErrorExogena(ValueError):
    pass


# ─── Formatos ─────────────────────────────────────────────────────────────────
# Solo nombre y columnas de valor (las que se llenan desde la contabilidad).
# Los conceptos, el tope, la versión y la plantilla XML se configuran por año
# según la resolución vigente.

def _c(clave: str, titulo: str) -> dict:
    return {"clave": clave, "titulo": titulo}


FORMATOS: Dict[str, Tuple[str, List[dict]]] = {
    "1001": ("Pagos o abonos en cuenta y retenciones practicadas", [
        _c("pago_deducible", "Pago o abono en cuenta deducible"),
        _c("pago_no_deducible", "Pago o abono en cuenta no deducible"),
        _c("iva_deducible", "IVA mayor valor del costo o gasto deducible"),
        _c("iva_no_deducible", "IVA mayor valor del costo o gasto no deducible"),
        _c("retfue_practicada", "Retención en la fuente practicada en renta"),
        _c("retfue_asumida", "Retención en la fuente asumida en renta"),
        _c("retiva_practicada", "Retención en la fuente practicada IVA a responsables"),
        _c("retiva_no_domiciliados", "Retención en la fuente practicada IVA a no domiciliados")]),
    "1003": ("Retenciones en la fuente que le practicaron", [
        _c("base", "Valor acumulado del pago o abono sujeto a retención"),
        _c("retencion", "Retención que le practicaron")]),
    "1005": ("Impuesto a las ventas por pagar (descontable)", [
        _c("iva_descontable", "Impuesto descontable"),
        _c("iva_devoluciones", "IVA resultante por devoluciones en ventas")]),
    "1006": ("Impuesto a las ventas por pagar (generado)", [
        _c("iva_generado", "Impuesto generado"),
        _c("iva_recuperado", "IVA recuperado en devoluciones en compras"),
        _c("impoconsumo", "Impuesto nacional al consumo")]),
    "1007": ("Ingresos recibidos", [
        _c("ingresos", "Ingresos brutos recibidos"),
        _c("devoluciones", "Devoluciones, rebajas y descuentos")]),
    "1008": ("Saldo de cuentas por cobrar al 31 de diciembre", [_c("saldo", "Saldo cuentas por cobrar")]),
    "1009": ("Saldo de cuentas por pagar al 31 de diciembre", [_c("saldo", "Saldo cuentas por pagar")]),
    "2276": ("Información de rentas de trabajo y de pensiones", [
        _c("salarios", "Pagos por salarios"),
        _c("prestaciones", "Pagos por prestaciones sociales"),
        _c("otros_pagos", "Otros pagos laborales"),
        _c("retencion", "Retención en la fuente por rentas de trabajo")]),
}

CUANTIAS_MENORES = {"tdoc": "43", "nid": "222222222", "raz": "CUANTIAS MENORES"}

# Tipo de documento del tercero → código DIAN de la exógena.
CODIGOS_DOCUMENTO = {
    "RC": "11", "TI": "12", "CC": "13", "TE": "21", "CE": "22", "NIT": "31", "PASAPORTE": "41", "PA": "41",
    "PP": "41", "DOC_EXTRANJERO": "42", "DIE": "42", "NIT_EXTRANJERO": "42", "PEP": "47", "PPT": "48",
}
PESOS_DV = (3, 7, 13, 17, 19, 23, 29, 37, 41, 43, 47, 53, 59, 67, 71)


def digito_verificacion(nit: str) -> Optional[str]:
    digitos = "".join(ch for ch in (nit or "") if ch.isdigit())
    if not digitos or len(digitos) > len(PESOS_DV):
        return None
    s = sum(int(d) * PESOS_DV[i] for i, d in enumerate(reversed(digitos)))
    r = s % 11
    return str(r if r in (0, 1) else 11 - r)


async def formato_de(db: AsyncSession, empresa_id: int, formato: str, anio: int,
                     crear: bool = True) -> Optional[ERPExogenaFormato]:
    """El formato del año; si falta y se conoce, lo crea con sus columnas
    (sin conceptos, sin tope y sin plantilla)."""
    f = (await db.execute(select(ERPExogenaFormato).where(
        ERPExogenaFormato.empresa_id == empresa_id, ERPExogenaFormato.anio == anio,
        ERPExogenaFormato.formato == formato))).scalar_one_or_none()
    if f is None and crear and formato in FORMATOS:
        nombre, columnas = FORMATOS[formato]
        f = ERPExogenaFormato(empresa_id=empresa_id, anio=anio, formato=formato, nombre=nombre,
                              columnas=columnas, tope_cuantia_menor=0, concepto_envio=1)
        db.add(f)
        await db.flush()
    return f


async def conceptos(db: AsyncSession, empresa_id: int, formato: str, anio: int,
                    solo_activos: bool = False) -> List[ERPExogenaConcepto]:
    q = select(ERPExogenaConcepto).where(
        ERPExogenaConcepto.empresa_id == empresa_id, ERPExogenaConcepto.formato == formato,
        ERPExogenaConcepto.anio == anio)
    if solo_activos:
        q = q.where(ERPExogenaConcepto.activo.is_(True))
    return list((await db.execute(q.order_by(ERPExogenaConcepto.concepto, ERPExogenaConcepto.id))).scalars())


async def copiar_anio(db: AsyncSession, empresa_id: int, desde_anio: int, hacia_anio: int,
                      formatos: Optional[List[str]] = None) -> Dict[str, int]:
    """Copia formatos (tope, versión, columnas, plantilla, XSD) y conceptos de
    un año al siguiente. Lo que ya exista en el destino no se toca."""
    q = select(ERPExogenaFormato).where(ERPExogenaFormato.empresa_id == empresa_id,
                                        ERPExogenaFormato.anio == desde_anio)
    if formatos:
        q = q.where(ERPExogenaFormato.formato.in_(formatos))
    origen = list((await db.execute(q)).scalars())
    if not origen:
        raise ErrorExogena(f"No hay formatos configurados en {desde_anio}.")
    copiados = {"formatos": 0, "conceptos": 0}
    for f in origen:
        if await formato_de(db, empresa_id, f.formato, hacia_anio, crear=False):
            continue
        db.add(ERPExogenaFormato(empresa_id=empresa_id, anio=hacia_anio, formato=f.formato, nombre=f.nombre,
                                 version=f.version, concepto_envio=f.concepto_envio,
                                 tope_cuantia_menor=f.tope_cuantia_menor, columnas=list(f.columnas or []),
                                 plantilla=dict(f.plantilla) if f.plantilla else None, xsd=f.xsd))
        copiados["formatos"] += 1
        for c in await conceptos(db, empresa_id, f.formato, desde_anio):
            db.add(ERPExogenaConcepto(empresa_id=empresa_id, anio=hacia_anio, formato=c.formato,
                                      concepto=c.concepto, columna=c.columna, prefijos=list(c.prefijos or []),
                                      fuente=c.fuente, activo=c.activo))
            copiados["conceptos"] += 1
    await db.flush()
    return copiados


# ─── Generación ───────────────────────────────────────────────────────────────

def _valor(fuente: str, debito: Decimal, credito: Decimal, credito_nat: bool) -> Decimal:
    if fuente == "DEBITOS":
        return debito
    if fuente == "CREDITOS":
        return credito
    # MOVIMIENTO_NETO y SALDO_FINAL: en el sentido de la naturaleza de la cuenta.
    return credito - debito if credito_nat else debito - credito


def validar_tercero(t: ERPTercero) -> List[str]:
    errores = []
    tipo = (t.tipo_identificacion or "").upper().replace(" ", "_")
    tdoc = CODIGOS_DOCUMENTO.get(tipo)
    if tdoc is None:
        errores.append(f"tipo de documento «{t.tipo_identificacion}» sin código DIAN")
    if not (t.numero_identificacion or "").strip():
        errores.append("falta número de identificación")
    if tdoc == "31":
        esperado = digito_verificacion(t.numero_identificacion)
        if not t.digito_verificacion:
            errores.append("falta dígito de verificación")
        elif esperado is not None and t.digito_verificacion != esperado:
            errores.append(f"dígito de verificación {t.digito_verificacion} no corresponde (es {esperado})")
    natural = t.es_persona_natural or (tdoc is not None and tdoc != "31")
    if natural:
        if not (t.primer_apellido or "").strip():
            errores.append("falta primer apellido")
        if not (t.primer_nombre or "").strip():
            errores.append("falta primer nombre")
    elif not (t.razon_social or "").strip():
        errores.append("falta razón social")
    if not (t.direccion or "").strip():
        errores.append("falta dirección")
    nacional = (t.pais or "Colombia").strip().lower() in ("colombia", "co", "169")
    if nacional:
        if not (t.codigo_departamento or "").strip():
            errores.append("falta departamento (código DANE)")
        if not (t.codigo_municipio or "").strip():
            errores.append("falta municipio (código DANE)")
    elif not (t.pais or "").strip():
        errores.append("falta país")
    return errores


def _datos_tercero(t: ERPTercero) -> Dict[str, Any]:
    tdoc = CODIGOS_DOCUMENTO.get((t.tipo_identificacion or "").upper().replace(" ", "_"), "")
    natural = t.es_persona_natural or (tdoc and tdoc != "31")
    nacional = (t.pais or "Colombia").strip().lower() in ("colombia", "co", "169")
    return {"tdoc": tdoc, "nid": (t.numero_identificacion or "").strip(),
            "dv": t.digito_verificacion if tdoc == "31" else "",
            "apl1": (t.primer_apellido or "") if natural else "", "apl2": (t.segundo_apellido or "") if natural else "",
            "nom1": (t.primer_nombre or "") if natural else "", "nom2": (t.otros_nombres or "") if natural else "",
            "raz": "" if natural else (t.razon_social or ""), "dir": t.direccion or "",
            "dpto": (t.codigo_departamento or "") if nacional else "",
            "mun": (t.codigo_municipio or "") if nacional else "",
            "pais": "169" if nacional else (t.pais or "")}


def _nombre(d: Dict[str, Any], respaldo: str = "") -> str:
    """El nombre para mostrar. Si a una persona natural le faltan nombres y
    apellidos, se muestra su razón social: la fila igual sale con su error."""
    return d["raz"] or " ".join(x for x in (d["nom1"], d["nom2"], d["apl1"], d["apl2"]) if x) or respaldo


async def generar(db: AsyncSession, empresa_id: int, formato: str, anio: int) -> dict:
    f = await formato_de(db, empresa_id, formato, anio)
    if f is None:
        raise ErrorExogena(f"El formato {formato} no existe.")
    columnas = [c["clave"] for c in (f.columnas or [])]
    lista = await conceptos(db, empresa_id, formato, anio, solo_activos=True)
    advertencias: List[str] = []
    solo_empleados = formato == "2276"
    if formato == "2276":
        advertencias.append("La nómina no publica sus datos al ERP: el 2276 se generó desde la contabilidad "
                            "(terceros marcados como empleados). Revíselo contra los certificados de ingresos y "
                            "retenciones de la nómina.")
        if not lista:
            lista = [ERPExogenaConcepto(empresa_id=empresa_id, anio=anio, formato="2276", concepto="",
                                        columna="salarios", prefijos=["5105"], fuente="DEBITOS", activo=True)]
            advertencias.append("Sin conceptos configurados: se tomaron los débitos de las cuentas 5105 como salarios.")
    if not lista:
        advertencias.append(f"El formato {formato} de {anio} no tiene conceptos configurados.")

    cuentas = await cuentas_de(db, empresa_id)
    inicio, fin = date(anio, 1, 1), date(anio, 12, 31)
    acumulado: Dict[Tuple[str, Optional[int]], Dict[str, Decimal]] = {}
    sin_tercero: Dict[int, Decimal] = {}
    # Desde qué fecha se miran los movimientos sin tercero de cada cuenta: la
    # del concepto (inicio del año), o ninguna si algún concepto usa el saldo.
    desde_sin_tercero: Dict[int, Optional[date]] = {}
    for c in lista:
        if c.columna not in columnas:
            advertencias.append(f"El concepto {c.concepto} apunta a la columna «{c.columna}», que el formato no tiene.")
            continue
        ids = [x.id for x in cuentas.values() if any(x.codigo.startswith(p) for p in (c.prefijos or []))]
        if not ids:
            continue
        condiciones = [ERPComprobante.empresa_id == empresa_id,
                       ERPComprobante.estado.in_(erp_motor.ESTADOS_EN_LIBROS),
                       ERPComprobante.fecha <= fin, ERPComprobanteLinea.cuenta_id.in_(ids)]
        if c.fuente != "SALDO_FINAL":
            condiciones += [ERPComprobante.fecha >= inicio,
                            func.coalesce(ERPComprobante.periodo, "").notlike("%-13")]
        r = await db.execute(
            select(ERPComprobanteLinea.cuenta_id, ERPComprobanteLinea.tercero_id,
                   func.coalesce(func.sum(ERPComprobanteLinea.debito), 0),
                   func.coalesce(func.sum(ERPComprobanteLinea.credito), 0))
            .join(ERPComprobante, ERPComprobante.id == ERPComprobanteLinea.comprobante_id)
            .where(and_(*condiciones))
            .group_by(ERPComprobanteLinea.cuenta_id, ERPComprobanteLinea.tercero_id))
        for cuenta_id, tercero_id, d, cr in r.all():
            cuenta = cuentas[cuenta_id]
            v = _valor(c.fuente, Decimal(str(d)), Decimal(str(cr)), cuenta.naturaleza == NaturalezaCuenta.CREDITO)
            if v == 0:
                continue
            if tercero_id is None:
                sin_tercero[cuenta_id] = sin_tercero.get(cuenta_id, CERO) + v
                if c.fuente == "SALDO_FINAL" or desde_sin_tercero.get(cuenta_id, inicio) is None:
                    desde_sin_tercero[cuenta_id] = None
                else:
                    desde_sin_tercero[cuenta_id] = inicio
                continue
            fila = acumulado.setdefault((c.concepto, tercero_id), {k: CERO for k in columnas})
            fila[c.columna] += v

    # Movimientos sin tercero: error con los comprobantes que los tienen.
    errores: List[dict] = []
    for cuenta_id, v in sorted(sin_tercero.items(), key=lambda x: cuentas[x[0]].codigo):
        desde_c = desde_sin_tercero.get(cuenta_id)
        rango = ([ERPComprobante.fecha >= desde_c,
                  func.coalesce(ERPComprobante.periodo, "").notlike("%-13")] if desde_c else [])
        comps = (await db.execute(
            select(ERPComprobante.numero).distinct()
            .join(ERPComprobanteLinea, ERPComprobanteLinea.comprobante_id == ERPComprobante.id)
            .where(ERPComprobante.empresa_id == empresa_id, ERPComprobanteLinea.cuenta_id == cuenta_id,
                   ERPComprobanteLinea.tercero_id.is_(None), ERPComprobante.fecha <= fin,
                   ERPComprobante.estado.in_(erp_motor.ESTADOS_EN_LIBROS), *rango)
            .limit(20))).scalars().all()
        codigo = cuentas[cuenta_id].codigo
        errores.append({"cuenta": codigo, "valor": v, "comprobantes": list(comps),
                        "mensaje": f"movimiento sin tercero en la cuenta {codigo}"
                                   + (f" (comprobantes {', '.join(comps)})" if comps else "")})

    terceros = {t.id: t for t in (await db.execute(select(ERPTercero).where(
        ERPTercero.id.in_({t for _, t in acumulado})))).scalars()} if acumulado else {}
    if solo_empleados:
        for clave in [k for k in acumulado if not (terceros.get(k[1]) and terceros[k[1]].es_empleado)]:
            del acumulado[clave]

    # Cuantías menores
    tope = Decimal(str(f.tope_cuantia_menor or 0))
    menores: Dict[str, Dict[str, Decimal]] = {}
    filas: List[dict] = []
    for (concepto, tercero_id), valores in sorted(acumulado.items(), key=lambda x: (x[0][0], x[0][1])):
        total = sum(valores.values(), CERO)
        if tope > 0 and total < tope:
            m = menores.setdefault(concepto, {k: CERO for k in columnas})
            for k in columnas:
                m[k] += valores[k]
            continue
        t = terceros[tercero_id]
        datos = _datos_tercero(t)
        filas.append({"concepto": concepto, "tercero_id": tercero_id, **datos, "nombre": _nombre(datos, t.razon_social or ""),
                      "valores": valores, "errores": validar_tercero(t)})
    emp = await db.get(ERPEmpresa, empresa_id)
    for concepto, valores in sorted(menores.items()):
        filas.append({"concepto": concepto, "tercero_id": None, **CUANTIAS_MENORES, "dv": "", "apl1": "",
                      "apl2": "", "nom1": "", "nom2": "", "dir": (emp.direccion or "") if emp else "",
                      "dpto": "", "mun": "", "pais": "169", "nombre": CUANTIAS_MENORES["raz"],
                      "valores": valores, "errores": []})
    filas.sort(key=lambda x: (x["concepto"], x["tercero_id"] is None, x["nid"]))
    con_error = sum(1 for x in filas if x["errores"])

    tabla = TablaReporte(f"Formato {formato} · {f.nombre}", await encabezado(db, empresa_id),
                         [f"Año gravable {anio}", f"Tope de cuantías menores {tope:,.0f}".replace(",", ".")],
                         [Columna("concepto", "Concepto", "texto"), Columna("tdoc", "Tipo doc.", "texto"),
                          Columna("dv", "DV", "texto"), Columna("dir", "Dirección", "texto"),
                          Columna("dpto", "Dpto.", "texto"), Columna("mun", "Mun.", "texto"),
                          Columna("pais", "País", "texto")]
                         + [Columna(c["clave"], c["titulo"]) for c in (f.columnas or [])]
                         + [Columna("errores", "Errores", "texto")],
                         titulo_concepto="Identificación y nombre")
    for x in filas:
        tabla.filas.append(Fila(x["nombre"], codigo=x["nid"], valores={
            "concepto": x["concepto"], "tdoc": x["tdoc"], "dv": x["dv"], "dir": x["dir"], "dpto": x["dpto"],
            "mun": x["mun"], "pais": x["pais"], **x["valores"], "errores": "; ".join(x["errores"])}))
    return {"formato": formato, "anio": anio, "nombre": f.nombre, "version": f.version,
            "tope_cuantia_menor": tope, "columnas": f.columnas, "filas": filas, "errores": errores,
            "advertencias": advertencias, "filas_con_error": con_error,
            "puede_xml": not errores and con_error == 0, "tiene_plantilla": bool(f.plantilla),
            "tabla": tabla}


# ─── XML ──────────────────────────────────────────────────────────────────────

CAMPOS_FILA = ("concepto", "tdoc", "nid", "dv", "apl1", "apl2", "nom1", "nom2", "raz", "dir", "dpto", "mun", "pais")
NOMBRE_ARCHIVO = "Dmuisca_{concepto_envio:02d}{formato:05d}{version:02d}{anio}{numero_envio:08d}.xml"


def validar_plantilla(p: dict) -> None:
    if not isinstance(p, dict) or not p.get("elemento") or not isinstance(p.get("atributos"), dict):
        raise ErrorExogena("La plantilla necesita «elemento» y «atributos» (atributo → campo).")
    for atributo, campo in p["atributos"].items():
        if not (campo in CAMPOS_FILA or str(campo).startswith("col:")):
            raise ErrorExogena(f"El atributo «{atributo}» apunta a «{campo}»: use {', '.join(CAMPOS_FILA)} "
                               "o col:<clave de columna>.")
    if p.get("cabecera") is not None and not isinstance(p["cabecera"], dict):
        raise ErrorExogena("La cabecera es un diccionario etiqueta → valor.")


def _entero(v: Decimal) -> int:
    return int(Decimal(v).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def construir_xml(plantilla: dict, filas: List[dict], variables: Dict[str, Any]) -> bytes:
    raiz = ET.Element(plantilla.get("raiz") or "mas")
    cab = plantilla.get("cabecera")
    if cab:
        nodo = ET.SubElement(raiz, plantilla.get("etiqueta_cabecera") or "Cab")
        for etiqueta, valor in cab.items():
            ET.SubElement(nodo, etiqueta).text = str(valor).format(**variables)
    for x in filas:
        atributos = {}
        for atributo, campo in plantilla["atributos"].items():
            v = x["valores"].get(campo[4:], CERO) if campo.startswith("col:") else x.get(campo, "")
            if isinstance(v, Decimal):
                atributos[atributo] = str(_entero(v))
            elif v not in (None, ""):
                atributos[atributo] = str(v)
        ET.SubElement(raiz, plantilla["elemento"], atributos)
    return ET.tostring(raiz, encoding="ISO-8859-1", xml_declaration=True)


def validar_xsd(xml: bytes, xsd: str) -> List[str]:
    import xmlschema
    try:
        esquema = xmlschema.XMLSchema(xsd)
    except Exception as e:                                   # noqa: BLE001
        raise ErrorExogena(f"El XSD cargado no es válido: {e}")
    return [f"{e.path}: {e.reason}" for e in esquema.iter_errors(xml.decode("ISO-8859-1"))][:20]


async def generar_xml(db: AsyncSession, empresa_id: int, formato: str, anio: int, usuario: str) -> ERPExogenaEnvio:
    f = await formato_de(db, empresa_id, formato, anio)
    if not f.plantilla:
        raise ErrorExogena(f"Cargue la plantilla XML del formato {formato} para {anio} (versión del anexo "
                           "técnico de la DIAN) antes de generar el XML. El Excel no la necesita.")
    if not f.version:
        raise ErrorExogena(f"Indique la versión del formato {formato} para {anio}.")
    datos = await generar(db, empresa_id, formato, anio)
    if not datos["puede_xml"]:
        raise ErrorExogena(f"El XML no se genera con errores: {len(datos['errores'])} movimientos sin tercero y "
                           f"{datos['filas_con_error']} filas con datos del tercero incompletos. Descargue el "
                           "Excel para verlos.")
    ultimo = (await db.execute(select(func.max(ERPExogenaEnvio.numero_envio)).where(
        ERPExogenaEnvio.empresa_id == empresa_id, ERPExogenaEnvio.anio == anio))).scalar() or 0
    numero = ultimo + 1
    valor_total = sum((_entero(v) for x in datos["filas"] for v in x["valores"].values()), 0)
    variables = {"anio": anio, "formato": int(formato), "version": int(f.version), "numero_envio": numero,
                 "concepto_envio": int(f.concepto_envio or 1),
                 "fecha_envio": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
                 "fecha_inicial": f"{anio}-01-01", "fecha_final": f"{anio}-12-31",
                 "valor_total": valor_total, "cantidad": len(datos["filas"])}
    xml = construir_xml(f.plantilla, datos["filas"], variables)
    if f.xsd:
        problemas = validar_xsd(xml, f.xsd)
        if problemas:
            raise ErrorExogena("El XML no cumple el XSD del formato: " + "; ".join(problemas[:5]))
    nombre = (f.plantilla.get("nombre_archivo") or NOMBRE_ARCHIVO).format(**variables)
    envio = ERPExogenaEnvio(empresa_id=empresa_id, anio=anio, formato=formato, numero_envio=numero,
                            nombre_archivo=nombre, contenido=xml.decode("ISO-8859-1"),
                            cantidad=len(datos["filas"]), valor_total=valor_total, usuario=usuario)
    db.add(envio)
    await db.flush()
    return envio
