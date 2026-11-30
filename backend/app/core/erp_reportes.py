"""
Servicios de los reportes contables y financieros.

Cada reporte devuelve una `TablaReporte`: la pantalla, el Excel y el PDF salen
del mismo resultado, así que ninguno de los tres puede sumar distinto.

Todo se calcula desde `erp_comprobante_lineas` con una consulta agregada por
cuenta (y por tercero cuando se pide). Nunca se traen las líneas a Python para
sumarlas.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import erp_motor
from app.infrastructure.models.erp import (
    ERPComprobante, ERPComprobanteLinea, ERPEmpresa, ERPPlanCuenta,
)

CERO = Decimal(0)


# ─── Tabla de reporte ─────────────────────────────────────────────────────────

@dataclass
class Columna:
    clave: str
    titulo: str
    tipo: str = "moneda"            # texto | moneda | porcentaje

    def dict(self) -> dict:
        return {"clave": self.clave, "titulo": self.titulo, "tipo": self.tipo}


@dataclass
class Fila:
    nombre: str
    valores: Dict[str, Any] = field(default_factory=dict)
    codigo: Optional[str] = None
    nivel: int = 0
    es_total: bool = False
    es_titulo: bool = False
    cuenta_id: Optional[int] = None

    def dict(self) -> dict:
        return {"nombre": self.nombre, "codigo": self.codigo, "nivel": self.nivel,
                "es_total": self.es_total, "es_titulo": self.es_titulo, "cuenta_id": self.cuenta_id,
                "valores": {k: _json(v) for k, v in self.valores.items()}}


@dataclass
class TablaReporte:
    titulo: str
    empresa: Dict[str, str]
    filtros: List[str]
    columnas: List[Columna]
    filas: List[Fila] = field(default_factory=list)
    # Primera columna de texto: el código y el nombre de la fila.
    titulo_concepto: str = "Cuenta"

    def dict(self) -> dict:
        return {"titulo": self.titulo, "empresa": self.empresa, "filtros": self.filtros,
                "titulo_concepto": self.titulo_concepto,
                "columnas": [c.dict() for c in self.columnas], "filas": [f.dict() for f in self.filas]}


def _json(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, date):
        return v.isoformat()
    return v


async def encabezado(db: AsyncSession, empresa_id: int) -> Dict[str, str]:
    e = await db.get(ERPEmpresa, empresa_id)
    return {"razon_social": e.razon_social if e else "", "nit": e.nit if e else ""}


# ─── Saldos ───────────────────────────────────────────────────────────────────

async def saldos(db: AsyncSession, empresa_id: int, hasta: date, desde: Optional[date] = None,
                 centro_costo_id: Optional[int] = None, por_tercero: bool = False,
                 incluir_cierre: bool = True,
                 excluir_eventos: Tuple[str, ...] = ()) -> Dict[Any, Dict[str, Decimal]]:
    """Débitos y créditos por cuenta (o por cuenta y tercero) en un rango.

    `incluir_cierre=False` deja por fuera los comprobantes del período 13 (el
    cierre anual y su reverso): sin eso el resultado de un año ya cerrado
    saldría en cero. Con `por_tercero` la clave es `(cuenta_id, tercero_id)`.
    `excluir_eventos` deja por fuera comprobantes de esos eventos (el flujo de
    efectivo no cuenta el traslado del resultado, que no mueve efectivo).
    """
    condiciones = [
        ERPComprobante.empresa_id == empresa_id,
        ERPComprobante.estado.in_(erp_motor.ESTADOS_EN_LIBROS),
        ERPComprobante.fecha <= hasta,
    ]
    if not incluir_cierre:
        condiciones.append(func.coalesce(ERPComprobante.periodo, "").notlike("%-13"))
    if excluir_eventos:
        condiciones.append(func.coalesce(ERPComprobante.evento, "").notin_(excluir_eventos))
    if desde:
        condiciones.append(ERPComprobante.fecha >= desde)
    if centro_costo_id:
        condiciones.append(ERPComprobanteLinea.centro_costo_id == centro_costo_id)
    claves = [ERPComprobanteLinea.cuenta_id] + ([ERPComprobanteLinea.tercero_id] if por_tercero else [])
    r = await db.execute(
        select(*claves,
               func.coalesce(func.sum(ERPComprobanteLinea.debito), 0),
               func.coalesce(func.sum(ERPComprobanteLinea.credito), 0))
        .join(ERPComprobante, ERPComprobante.id == ERPComprobanteLinea.comprobante_id)
        .where(and_(*condiciones))
        .group_by(*claves))
    salida = {}
    for fila in r.all():
        clave = (fila[0], fila[1]) if por_tercero else fila[0]
        salida[clave] = {"debito": Decimal(str(fila[-2])), "credito": Decimal(str(fila[-1]))}
    return salida


async def cuentas_de(db: AsyncSession, empresa_id: int) -> Dict[int, ERPPlanCuenta]:
    return {c.id: c for c in (await db.execute(select(ERPPlanCuenta).where(
        ERPPlanCuenta.empresa_id == empresa_id))).scalars().all()}


# ─── Niveles: resumido y detallado ────────────────────────────────────────────

NIVELES = (1, 2, 4, 6)


class Niveles:
    """Sube cada cuenta de movimiento a su ancestro del nivel pedido.

    El nivel es la longitud del código en el PUC (1 clase, 2 grupo, 4 cuenta,
    6 subcuenta). Primero por prefijo de código; si el catálogo de la empresa no
    sigue prefijos, por `cuenta_padre_id`. `nivel=0` es la vista detallada: cada
    cuenta queda como está."""

    def __init__(self, cuentas: Dict[int, ERPPlanCuenta], nivel: int):
        self.cuentas, self.nivel = cuentas, nivel
        self.por_codigo = {c.codigo: c for c in cuentas.values()}

    def ancestro(self, cuenta: ERPPlanCuenta) -> Tuple[str, str, Optional[int]]:
        """(código, nombre, cuenta_id) de la fila donde suma la cuenta."""
        if not self.nivel or len(cuenta.codigo) <= self.nivel:
            return cuenta.codigo, cuenta.nombre, cuenta.id
        padre = self.por_codigo.get(cuenta.codigo[:self.nivel])
        if padre is not None:
            return padre.codigo, padre.nombre, padre.id
        actual, vistos = cuenta, set()
        while actual.cuenta_padre_id and actual.cuenta_padre_id not in vistos:
            vistos.add(actual.cuenta_padre_id)
            actual = self.cuentas.get(actual.cuenta_padre_id)
            if actual is None:
                break
            if len(actual.codigo) <= self.nivel:
                return actual.codigo, actual.nombre, actual.id
        return cuenta.codigo, cuenta.nombre, cuenta.id

    def agrupar(self, valores: Dict[int, List[Decimal]]) -> List[Tuple[str, str, Optional[int], List[Decimal]]]:
        """{cuenta_id: [v1, v2…]} → filas ordenadas por código con los valores
        sumados en su ancestro."""
        acumulado: Dict[str, list] = {}
        for cid, vals in valores.items():
            cuenta = self.cuentas.get(cid)
            if cuenta is None:
                continue
            codigo, nombre, aid = self.ancestro(cuenta)
            fila = acumulado.setdefault(codigo, [nombre, aid, [CERO] * len(vals)])
            fila[2] = [a + b for a, b in zip(fila[2], vals)]
        return [(c, n, i, v) for c, (n, i, v) in sorted(acumulado.items())]


# ─── Períodos de comparación ──────────────────────────────────────────────────

def _menos_un_anio(d: date) -> date:
    try:
        return d.replace(year=d.year - 1)
    except ValueError:              # 29 de febrero
        return d.replace(year=d.year - 1, day=28)


def _fin_de_mes(anio: int, mes: int) -> date:
    return date(anio, mes, calendar.monthrange(anio, mes)[1])


def _sumar_meses(anio: int, mes: int, n: int) -> Tuple[int, int]:
    t = anio * 12 + (mes - 1) + n
    return t // 12, t % 12 + 1


def periodo_comparativo(desde: date, hasta: date, comparar: str) -> Optional[Tuple[date, date]]:
    """`anio_anterior`: mismas fechas un año antes. `periodo_anterior`: el rango
    de igual duración inmediatamente anterior; si el rango son meses completos,
    los mismos meses hacia atrás (octubre → septiembre). `ninguno`: None."""
    if comparar == "ninguno":
        return None
    if comparar == "anio_anterior":
        return _menos_un_anio(desde), _menos_un_anio(hasta)
    if comparar != "periodo_anterior":
        raise ValueError(comparar)
    if desde.day == 1 and hasta == _fin_de_mes(hasta.year, hasta.month):
        meses = (hasta.year - desde.year) * 12 + hasta.month - desde.month + 1
        a, m = _sumar_meses(desde.year, desde.month, -meses)
        fa, fm = _sumar_meses(hasta.year, hasta.month, -meses)
        return date(a, m, 1), _fin_de_mes(fa, fm)
    dias = (hasta - desde).days + 1
    fin = desde - timedelta(days=1)
    return fin - timedelta(days=dias - 1), fin


def corte_comparativo(hasta: date, comparar: str) -> Optional[date]:
    """Para el ESF: el corte un año antes o el fin del mes anterior."""
    if comparar == "ninguno":
        return None
    if comparar == "anio_anterior":
        return _menos_un_anio(hasta)
    a, m = _sumar_meses(hasta.year, hasta.month, -1)
    return _fin_de_mes(a, m)


def _pct(valor: Decimal, base: Decimal) -> Optional[Decimal]:
    return None if not base else (valor / base * 100).quantize(Decimal("0.01"))


def _variacion(actual: Decimal, anterior: Decimal) -> Tuple[Decimal, Optional[Decimal]]:
    abs_ = actual - anterior
    rel = None if not anterior else (abs_ / abs(anterior) * 100).quantize(Decimal("0.01"))
    return abs_, rel


def _columnas(comparativo: bool, etiqueta_actual: str, etiqueta_comp: str) -> List[Columna]:
    cols = [Columna("actual", etiqueta_actual), Columna("vertical", "%", "porcentaje")]
    if comparativo:
        cols += [Columna("comparativo", etiqueta_comp), Columna("vertical_comparativo", "%", "porcentaje"),
                 Columna("variacion", "Variación"), Columna("variacion_relativa", "Var. %", "porcentaje")]
    return cols


def _valores(actual: Decimal, comp: Optional[Decimal], base: Decimal, base_comp: Decimal) -> dict:
    v = {"actual": actual, "vertical": _pct(actual, base)}
    if comp is not None:
        abs_, rel = _variacion(actual, comp)
        v.update({"comparativo": comp, "vertical_comparativo": _pct(comp, base_comp),
                  "variacion": abs_, "variacion_relativa": rel})
    return v


def _rango(d: date, h: date) -> str:
    return f"{d.isoformat()} a {h.isoformat()}"


# ─── Estado de resultados ─────────────────────────────────────────────────────

# (clave, título, ¿es ingreso?)
SECCIONES_ER = (
    ("ingresos_operacionales", "Ingresos operacionales", True),
    ("costos", "Costo de ventas y de producción", False),
    ("gastos_administracion", "Gastos operacionales de administración", False),
    ("gastos_ventas", "Gastos operacionales de ventas", False),
    ("ingresos_no_operacionales", "Ingresos no operacionales", True),
    ("gastos_no_operacionales", "Gastos no operacionales", False),
    ("impuesto_renta", "Impuesto de renta y complementarios", False),
)
# (clave, título, después de la sección, fórmula como (sección, signo))
UTILIDADES_ER = (
    ("utilidad_bruta", "Utilidad bruta", "costos",
     (("ingresos_operacionales", 1), ("costos", -1))),
    ("utilidad_operacional", "Utilidad operacional", "gastos_ventas",
     (("utilidad_bruta", 1), ("gastos_administracion", -1), ("gastos_ventas", -1))),
    ("utilidad_antes_impuestos", "Utilidad antes de impuestos", "gastos_no_operacionales",
     (("utilidad_operacional", 1), ("ingresos_no_operacionales", 1), ("gastos_no_operacionales", -1))),
    ("utilidad_neta", "Utilidad neta", "impuesto_renta",
     (("utilidad_antes_impuestos", 1), ("impuesto_renta", -1))),
)


def seccion_er(codigo: str) -> Optional[str]:
    """La sección del ER de una cuenta, por su código PUC."""
    if codigo.startswith("41"):
        return "ingresos_operacionales"
    if codigo.startswith("4"):
        return "ingresos_no_operacionales"
    if codigo[:1] in ("6", "7"):
        return "costos"
    if codigo.startswith("51"):
        return "gastos_administracion"
    if codigo.startswith("52"):
        return "gastos_ventas"
    if codigo.startswith("54"):
        return "impuesto_renta"
    if codigo.startswith("5"):
        return "gastos_no_operacionales"
    return None


async def _valores_er(db, empresa_id, desde, hasta, centro_costo_id, cuentas) -> Dict[int, Decimal]:
    """Valor de cada cuenta de resultado en positivo según su naturaleza:
    ingresos crédito − débito; costos y gastos débito − crédito."""
    movs = await saldos(db, empresa_id, hasta, desde, centro_costo_id, incluir_cierre=False)
    salida = {}
    for cid, m in movs.items():
        c = cuentas.get(cid)
        if c is None or seccion_er(c.codigo) is None:
            continue
        neto = m["debito"] - m["credito"]
        salida[cid] = -neto if c.codigo.startswith("4") else neto
    return salida


async def estado_resultados(db: AsyncSession, empresa_id: int, desde: date, hasta: date,
                            centro_costo_id: Optional[int] = None, comparar: str = "anio_anterior",
                            nivel: int = 4, centro_nombre: Optional[str] = None) -> dict:
    """El ER por secciones, con comparativo, % vertical sobre los ingresos
    operacionales y la vista resumida (nivel 1, 2, 4 o 6) o detallada (0).

    Devuelve las secciones con sus totales, las utilidades y la `tabla`."""
    cuentas = await cuentas_de(db, empresa_id)
    rango_comp = periodo_comparativo(desde, hasta, comparar)
    actual = await _valores_er(db, empresa_id, desde, hasta, centro_costo_id, cuentas)
    comp = (await _valores_er(db, empresa_id, rango_comp[0], rango_comp[1], centro_costo_id, cuentas)
            if rango_comp else {})
    hay_comp = rango_comp is not None
    niveles = Niveles(cuentas, nivel)

    totales: Dict[str, List[Decimal]] = {}
    por_seccion: Dict[str, list] = {}
    for clave, _t, _i in SECCIONES_ER:
        ids = {cid for cid in set(actual) | set(comp) if seccion_er(cuentas[cid].codigo) == clave}
        filas = niveles.agrupar({cid: [actual.get(cid, CERO), comp.get(cid, CERO)] for cid in ids})
        por_seccion[clave] = filas
        totales[clave] = [sum((f[3][0] for f in filas), CERO), sum((f[3][1] for f in filas), CERO)]
    for clave, _t, _d, formula in UTILIDADES_ER:
        totales[clave] = [sum((totales[s][i] * signo for s, signo in formula), CERO) for i in (0, 1)]

    base, base_c = totales["ingresos_operacionales"]
    etq = _rango(desde, hasta)
    etq_c = _rango(*rango_comp) if hay_comp else ""
    filtros = [f"Período: {etq}"]
    if hay_comp:
        filtros.append(f"Comparado con: {etq_c}")
    if centro_costo_id:
        filtros.append(f"Centro de costo: {centro_nombre or centro_costo_id}")
    filtros.append("Vista: detallada" if not nivel else f"Vista: resumida a {nivel} dígitos")
    tabla = TablaReporte("Estado de resultados", await encabezado(db, empresa_id), filtros,
                         _columnas(hay_comp, "Actual", "Comparativo"))

    def valores(par):
        return _valores(par[0], par[1] if hay_comp else None, base, base_c)

    despues = {d: (k, t) for k, t, d, _f in UTILIDADES_ER}
    secciones = []
    for clave, titulo, _ingreso in SECCIONES_ER:
        filas = por_seccion[clave]
        tabla.filas.append(Fila(titulo, es_titulo=True))
        detalle = []
        for codigo, nombre, cid, (va, vc) in filas:
            tabla.filas.append(Fila(nombre, valores((va, vc)), codigo=codigo, nivel=1, cuenta_id=cid))
            detalle.append({"cuenta_id": cid, "codigo": codigo, "nombre": nombre, "valor": float(va),
                            **({"comparativo": float(vc)} if hay_comp else {})})
        tabla.filas.append(Fila(f"Total {titulo.lower()}", valores(totales[clave]), es_total=True))
        secciones.append({"clave": clave, "titulo": titulo, "cuentas": detalle,
                          "total": float(totales[clave][0]),
                          **({"total_comparativo": float(totales[clave][1])} if hay_comp else {})})
        if clave in despues:
            k, t = despues[clave]
            tabla.filas.append(Fila(t, valores(totales[k]), es_total=True, nivel=-1))

    return {
        "desde": desde, "hasta": hasta,
        "comparativo": {"desde": rango_comp[0], "hasta": rango_comp[1]} if hay_comp else None,
        "secciones": secciones,
        **{k: float(totales[k][0]) for k, *_ in UTILIDADES_ER},
        "utilidades_comparativo": {k: float(totales[k][1]) for k, *_ in UTILIDADES_ER} if hay_comp else None,
        "tabla": tabla,
    }


# ─── Estado de situación financiera ───────────────────────────────────────────

SECCIONES_ESF = (("ACTIVO", "Activo"), ("PASIVO", "Pasivo"), ("PATRIMONIO", "Patrimonio"))


def _tipo(cuenta: ERPPlanCuenta) -> str:
    return cuenta.tipo.value if hasattr(cuenta.tipo, "value") else str(cuenta.tipo)


async def _valores_esf(db, empresa_id, corte, centro_costo_id, cuentas):
    """Saldo de cada cuenta de balance en positivo (activo débito, pasivo y
    patrimonio crédito) y el resultado del ejercicio acumulado."""
    movs = await saldos(db, empresa_id, corte, centro_costo_id=centro_costo_id)
    valores, resultado = {}, CERO
    for cid, m in movs.items():
        c = cuentas.get(cid)
        if c is None:
            continue
        neto = m["debito"] - m["credito"]
        tipo = _tipo(c)
        if tipo in ("INGRESO", "EGRESO"):
            resultado -= neto
        elif tipo in ("ACTIVO", "PASIVO", "PATRIMONIO"):
            valores[cid] = neto if tipo == "ACTIVO" else -neto
    return valores, resultado


async def estado_situacion(db: AsyncSession, empresa_id: int, hasta: date,
                           comparar_con: Optional[date] = None, centro_costo_id: Optional[int] = None,
                           nivel: int = 4, centro_nombre: Optional[str] = None) -> dict:
    """El ESF con su corte comparativo, % vertical sobre el activo total,
    variaciones y vista resumida o detallada. El resultado del ejercicio va
    dentro del patrimonio aunque no se haya cerrado el año."""
    cuentas = await cuentas_de(db, empresa_id)
    actual, res_a = await _valores_esf(db, empresa_id, hasta, centro_costo_id, cuentas)
    comp, res_c = (await _valores_esf(db, empresa_id, comparar_con, centro_costo_id, cuentas)
                   if comparar_con else ({}, CERO))
    hay_comp = comparar_con is not None
    niveles = Niveles(cuentas, nivel)

    totales: Dict[str, List[Decimal]] = {}
    por_seccion = {}
    for clave, _t in SECCIONES_ESF:
        ids = {cid for cid in set(actual) | set(comp) if _tipo(cuentas[cid]) == clave}
        filas = niveles.agrupar({cid: [actual.get(cid, CERO), comp.get(cid, CERO)] for cid in ids})
        por_seccion[clave] = filas
        totales[clave] = [sum((f[3][0] for f in filas), CERO), sum((f[3][1] for f in filas), CERO)]
    resultado = [res_a, res_c]
    totales["PATRIMONIO_TOTAL"] = [totales["PATRIMONIO"][i] + resultado[i] for i in (0, 1)]
    totales["PASIVO_PATRIMONIO"] = [totales["PASIVO"][i] + totales["PATRIMONIO_TOTAL"][i] for i in (0, 1)]
    base, base_c = totales["ACTIVO"]

    filtros = [f"Corte: {hasta.isoformat()}"]
    if hay_comp:
        filtros.append(f"Comparado con: {comparar_con.isoformat()}")
    if centro_costo_id:
        filtros.append(f"Centro de costo: {centro_nombre or centro_costo_id}")
    filtros.append("Vista: detallada" if not nivel else f"Vista: resumida a {nivel} dígitos")
    tabla = TablaReporte("Estado de situación financiera", await encabezado(db, empresa_id), filtros,
                         _columnas(hay_comp, hasta.isoformat(), comparar_con.isoformat() if hay_comp else ""))

    def valores(par):
        return _valores(par[0], par[1] if hay_comp else None, base, base_c)

    for clave, titulo in SECCIONES_ESF:
        tabla.filas.append(Fila(titulo, es_titulo=True))
        for codigo, nombre, cid, par in por_seccion[clave]:
            tabla.filas.append(Fila(nombre, valores(par), codigo=codigo, nivel=1, cuenta_id=cid))
        if clave == "PATRIMONIO":
            tabla.filas.append(Fila("Resultado del ejercicio", valores(resultado), nivel=1))
            tabla.filas.append(Fila("Total patrimonio", valores(totales["PATRIMONIO_TOTAL"]), es_total=True))
            tabla.filas.append(Fila("Total pasivo y patrimonio", valores(totales["PASIVO_PATRIMONIO"]),
                                    es_total=True, nivel=-1))
        else:
            tabla.filas.append(Fila(f"Total {titulo.lower()}", valores(totales[clave]), es_total=True))

    def corte(i: int, fecha: date) -> dict:
        def grupo(clave):
            return [{"cuenta_id": cid, "codigo": codigo, "nombre": nombre, "valor": float(par[i])}
                    for codigo, nombre, cid, par in por_seccion[clave] if par[i]]
        diferencia = totales["ACTIVO"][i] - totales["PASIVO_PATRIMONIO"][i]
        return {"corte": fecha,
                "activo": grupo("ACTIVO"), "total_activo": float(totales["ACTIVO"][i]),
                "pasivo": grupo("PASIVO"), "total_pasivo": float(totales["PASIVO"][i]),
                "patrimonio": grupo("PATRIMONIO"), "resultado_ejercicio": float(resultado[i]),
                "total_patrimonio": float(totales["PATRIMONIO_TOTAL"][i]),
                "cuadra": abs(diferencia) < Decimal("0.01"), "diferencia": float(diferencia)}

    return {"actual": corte(0, hasta), "comparativo": corte(1, comparar_con) if hay_comp else None,
            "tabla": tabla}


# ─── Flujo de efectivo indirecto ──────────────────────────────────────────────

# (sección, nombre, prefijos) en el orden en que se siembran.
FLUJO_ESTANDAR = (
    ("AJUSTE", "Depreciación", ["1592"]),
    ("AJUSTE", "Amortizaciones", ["1597", "1698"]),
    ("AJUSTE", "Deterioro de cartera", ["1399"]),
    ("AJUSTE", "Provisiones", ["2610"]),
    ("CAPITAL_TRABAJO", "Deudores comerciales y otras cuentas por cobrar", ["13"]),
    ("CAPITAL_TRABAJO", "Inventarios", ["14"]),
    ("CAPITAL_TRABAJO", "Gastos pagados por anticipado y diferidos", ["17"]),
    ("CAPITAL_TRABAJO", "Proveedores", ["22"]),
    ("CAPITAL_TRABAJO", "Cuentas por pagar", ["23"]),
    ("CAPITAL_TRABAJO", "Impuestos, gravámenes y tasas", ["24"]),
    ("CAPITAL_TRABAJO", "Obligaciones laborales", ["25"]),
    ("CAPITAL_TRABAJO", "Pasivos estimados y provisiones", ["26"]),
    ("CAPITAL_TRABAJO", "Ingresos recibidos por anticipado y diferidos", ["27"]),
    ("CAPITAL_TRABAJO", "Otros pasivos", ["28"]),
    ("INVERSION", "Inversiones", ["12"]),
    ("INVERSION", "Propiedad, planta y equipo", ["15"]),
    ("INVERSION", "Intangibles", ["16"]),
    ("INVERSION", "Otros activos", ["18"]),
    ("INVERSION", "Valorizaciones", ["19"]),
    ("FINANCIACION", "Obligaciones financieras", ["21"]),
    ("FINANCIACION", "Capital social", ["31"]),
    ("FINANCIACION", "Superávit de capital", ["32"]),
    ("FINANCIACION", "Reservas", ["33"]),
    ("FINANCIACION", "Revalorización del patrimonio", ["34"]),
    ("FINANCIACION", "Resultados de ejercicios anteriores", ["37"]),
    ("FINANCIACION", "Superávit por valorizaciones", ["38"]),
)
TITULOS_FLUJO = {"AJUSTE": "Ajustes por partidas que no mueven efectivo",
                 "CAPITAL_TRABAJO": "Cambios en el capital de trabajo",
                 "INVERSION": "Actividades de inversión", "FINANCIACION": "Actividades de financiación"}
TOTALES_FLUJO = {"INVERSION": "Flujo neto de inversión", "FINANCIACION": "Flujo neto de financiación"}
# El disponible es el resultado del flujo, y la 36 ya está en la utilidad neta.
EXCLUIDAS_FLUJO = ("11", "36")
# Mueven patrimonio sin mover efectivo.
EVENTOS_SIN_EFECTIVO = ("TRASLADO_RESULTADO",)


async def sembrar_flujo(db: AsyncSession, empresa_id: int) -> int:
    """La estructura estándar, solo si la empresa todavía no tiene ninguna:
    así no revive conceptos que la empresa borró a propósito."""
    from app.infrastructure.models.erp_reportes import ERPFlujoConcepto
    hay = (await db.execute(select(func.count()).select_from(ERPFlujoConcepto).where(
        ERPFlujoConcepto.empresa_id == empresa_id))).scalar()
    if hay:
        return 0
    for orden, (seccion, nombre, prefijos) in enumerate(FLUJO_ESTANDAR, start=1):
        db.add(ERPFlujoConcepto(empresa_id=empresa_id, seccion=seccion, nombre=nombre,
                                orden=orden * 10, prefijos=list(prefijos), activo=True))
    await db.flush()
    return len(FLUJO_ESTANDAR)


async def conceptos_flujo(db: AsyncSession, empresa_id: int, solo_activos: bool = False):
    from app.infrastructure.models.erp_reportes import ERPFlujoConcepto
    q = select(ERPFlujoConcepto).where(ERPFlujoConcepto.empresa_id == empresa_id)
    if solo_activos:
        q = q.where(ERPFlujoConcepto.activo.is_(True))
    return list((await db.execute(q.order_by(ERPFlujoConcepto.orden, ERPFlujoConcepto.id))).scalars())


async def prefijo_repetido(db: AsyncSession, empresa_id: int, prefijos, excepto_id: Optional[int] = None):
    """(prefijo, concepto) del primer prefijo que ya tiene otro concepto, o None."""
    for c in await conceptos_flujo(db, empresa_id):
        if c.id == excepto_id:
            continue
        for p in prefijos:
            if p in (c.prefijos or []):
                return p, c
    return None


class _Asignador:
    """El concepto de cada cuenta por el prefijo más largo."""

    def __init__(self, conceptos):
        self.prefijos = sorted(((p, c) for c in conceptos for p in (c.prefijos or [])),
                               key=lambda x: -len(x[0]))

    def de(self, codigo: str):
        return next((c for p, c in self.prefijos if codigo.startswith(p)), None)


async def _calcular_flujo(db, empresa_id, desde, hasta, cuentas, conceptos):
    antes = desde - timedelta(days=1)
    kw = dict(incluir_cierre=False, excluir_eventos=EVENTOS_SIN_EFECTIVO)
    ini = await saldos(db, empresa_id, antes, **kw)
    fin = await saldos(db, empresa_id, hasta, **kw)
    asignar = _Asignador(conceptos)
    por_concepto = {c.id: CERO for c in conceptos}
    sin_mapear, utilidad, caja_ini, caja_fin = [], CERO, CERO, CERO
    vacio = {"debito": CERO, "credito": CERO}
    for cid in set(ini) | set(fin):
        cuenta = cuentas.get(cid)
        if cuenta is None:
            continue
        a, b = ini.get(cid, vacio), fin.get(cid, vacio)
        saldo_a, saldo_b = a["debito"] - a["credito"], b["debito"] - b["credito"]
        delta = saldo_b - saldo_a
        clase = cuenta.codigo[:1]
        if clase in ("4", "5", "6", "7"):
            utilidad -= delta
            continue
        if cuenta.codigo.startswith("11"):
            caja_ini += saldo_a
            caja_fin += saldo_b
            continue
        if clase not in ("1", "2", "3") or cuenta.codigo.startswith(EXCLUIDAS_FLUJO) or not delta:
            continue
        concepto = asignar.de(cuenta.codigo)
        if concepto is None:
            sin_mapear.append({"cuenta_id": cid, "codigo": cuenta.codigo, "nombre": cuenta.nombre,
                               "variacion": delta})
            continue
        # Signo de efectivo: el aumento de un activo resta y el de un pasivo o
        # del patrimonio suma; en débito − crédito es siempre −Δ.
        por_concepto[concepto.id] -= delta
    secciones = {s: sum((por_concepto[c.id] for c in conceptos if c.seccion == s), CERO)
                 for s in TITULOS_FLUJO}
    operacion = utilidad + secciones["AJUSTE"] + secciones["CAPITAL_TRABAJO"]
    neto = operacion + secciones["INVERSION"] + secciones["FINANCIACION"]
    variacion = caja_fin - caja_ini
    return {"utilidad_neta": utilidad, "por_concepto": por_concepto, "secciones": secciones,
            "operacion": operacion, "inversion": secciones["INVERSION"],
            "financiacion": secciones["FINANCIACION"], "neto": neto,
            "efectivo_inicial": caja_ini, "efectivo_final": caja_fin, "variacion_efectivo": variacion,
            "diferencia": neto - variacion,
            "sin_mapear": sorted(sin_mapear, key=lambda x: x["codigo"])}


def _resumen_flujo(d: dict) -> dict:
    salida = {k: float(v) for k, v in d.items() if isinstance(v, Decimal)}
    salida["sin_mapear"] = [{**x, "variacion": float(x["variacion"])} for x in d["sin_mapear"]]
    return salida


async def flujo_efectivo(db: AsyncSession, empresa_id: int, desde: date, hasta: date,
                         comparar: str = "ninguno") -> dict:
    """Estado de flujo de efectivo por el método indirecto: utilidad neta del
    período (sin el cierre anual) más la variación de cada concepto con signo
    de efectivo, verificado contra la variación del disponible (clase 11)."""
    await sembrar_flujo(db, empresa_id)
    cuentas = await cuentas_de(db, empresa_id)
    conceptos = await conceptos_flujo(db, empresa_id, solo_activos=True)
    rango_comp = periodo_comparativo(desde, hasta, comparar)
    act = await _calcular_flujo(db, empresa_id, desde, hasta, cuentas, conceptos)
    comp = await _calcular_flujo(db, empresa_id, rango_comp[0], rango_comp[1], cuentas, conceptos) \
        if rango_comp else None
    hay_comp = comp is not None

    columnas = [Columna("actual", _rango(desde, hasta))]
    filtros = [f"Período: {_rango(desde, hasta)}"]
    if hay_comp:
        columnas += [Columna("comparativo", _rango(*rango_comp)), Columna("variacion", "Variación")]
        filtros.append(f"Comparado con: {_rango(*rango_comp)}")
    tabla = TablaReporte("Estado de flujo de efectivo (método indirecto)", await encabezado(db, empresa_id),
                         filtros, columnas, titulo_concepto="Concepto")

    def valores(clave=None, concepto_id=None):
        def tomar(d):
            return d["por_concepto"][concepto_id] if concepto_id else d[clave]
        v = {"actual": tomar(act)}
        if hay_comp:
            v["comparativo"] = tomar(comp)
            v["variacion"] = v["actual"] - v["comparativo"]
        return v

    def conceptos_de(seccion):
        for c in conceptos:
            if c.seccion == seccion and (act["por_concepto"][c.id] or (hay_comp and comp["por_concepto"][c.id])):
                tabla.filas.append(Fila(c.nombre, valores(concepto_id=c.id), nivel=2))

    tabla.filas.append(Fila("Actividades de operación", es_titulo=True))
    tabla.filas.append(Fila("Utilidad neta del período", valores("utilidad_neta"), nivel=1))
    for s in ("AJUSTE", "CAPITAL_TRABAJO"):
        tabla.filas.append(Fila(TITULOS_FLUJO[s], es_titulo=True, nivel=1))
        conceptos_de(s)
    tabla.filas.append(Fila("Flujo neto de operación", valores("operacion"), es_total=True))
    for s, total in (("INVERSION", "inversion"), ("FINANCIACION", "financiacion")):
        tabla.filas.append(Fila(TITULOS_FLUJO[s], es_titulo=True))
        conceptos_de(s)
        tabla.filas.append(Fila(TOTALES_FLUJO[s], valores(total), es_total=True))
    tabla.filas.append(Fila("Flujo neto de efectivo", valores("neto"), es_total=True, nivel=-1))
    tabla.filas.append(Fila("Efectivo al inicio del período", valores("efectivo_inicial")))
    tabla.filas.append(Fila("Efectivo al final del período", valores("efectivo_final")))
    tabla.filas.append(Fila("Variación del efectivo", valores("variacion_efectivo"), es_total=True))
    tabla.filas.append(Fila("Diferencia sin explicar", valores("diferencia"), es_total=True))

    return {"desde": desde, "hasta": hasta,
            "comparativo": ({"desde": rango_comp[0], "hasta": rango_comp[1], **_resumen_flujo(comp)}
                            if hay_comp else None),
            **_resumen_flujo(act), "cuadra": abs(act["diferencia"]) < Decimal("0.01"), "tabla": tabla}


# ─── Reportes por tercero ─────────────────────────────────────────────────────

SIN_TERCERO = "Sin tercero"


async def _terceros(db: AsyncSession, ids) -> Dict[int, Any]:
    from app.infrastructure.models.erp_nucleo import ERPTercero
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {t.id: t for t in (await db.execute(select(ERPTercero).where(ERPTercero.id.in_(ids)))).scalars()}


def _nombre_tercero(t) -> str:
    if t is None:
        return SIN_TERCERO
    dv = f"-{t.digito_verificacion}" if getattr(t, "digito_verificacion", None) else ""
    return f"{t.razon_social} · {t.numero_identificacion}{dv}"


def _en_rango(codigo: str, cuenta_desde: Optional[str], cuenta_hasta: Optional[str]) -> bool:
    """Rango de cuentas por código: 13 a 14 incluye 130505 y 149999."""
    if cuenta_desde and codigo[:len(cuenta_desde)] < cuenta_desde:
        return False
    if cuenta_hasta and codigo[:len(cuenta_hasta)] > cuenta_hasta:
        return False
    return True


def _filtro_lineas(empresa_id, desde, hasta, extra):
    return [ERPComprobante.empresa_id == empresa_id,
            ERPComprobante.estado.in_(erp_motor.ESTADOS_EN_LIBROS),
            ERPComprobante.fecha >= desde, ERPComprobante.fecha <= hasta, *extra]


async def auxiliar_tercero(db: AsyncSession, empresa_id: int, tercero_id: int, desde: date, hasta: date,
                           cuenta_desde: Optional[str] = None, cuenta_hasta: Optional[str] = None,
                           limite: Optional[int] = 500, desplazamiento: int = 0) -> dict:
    """El auxiliar de un tercero: por cuenta, saldo inicial, cada movimiento con
    su saldo corriente y saldo final. Paginado: el saldo de la primera línea de
    una página arrastra lo de las páginas anteriores de esa misma cuenta."""
    from app.infrastructure.models.erp_nucleo import ERPTercero
    tercero = await db.get(ERPTercero, tercero_id)
    if tercero is None or tercero.empresa_id not in (None, empresa_id):
        raise LookupError("Tercero no encontrado en la empresa.")
    cuentas = await cuentas_de(db, empresa_id)
    ids = [cid for cid, c in cuentas.items() if _en_rango(c.codigo, cuenta_desde, cuenta_hasta)]
    previos = await saldos(db, empresa_id, desde - timedelta(days=1), por_tercero=True)
    del_rango = await saldos(db, empresa_id, hasta, desde, por_tercero=True)
    inicial = {cid: v["debito"] - v["credito"] for (cid, tid), v in previos.items()
               if tid == tercero_id and cid in ids}
    movs = {cid: v for (cid, tid), v in del_rango.items() if tid == tercero_id and cid in ids}

    resumen = []
    for cid in sorted(set(inicial) | set(movs), key=lambda i: cuentas[i].codigo):
        ini = inicial.get(cid, CERO)
        m = movs.get(cid, {"debito": CERO, "credito": CERO})
        if not (ini or m["debito"] or m["credito"]):
            continue
        resumen.append({"cuenta_id": cid, "codigo": cuentas[cid].codigo, "nombre": cuentas[cid].nombre,
                        "saldo_inicial": ini, "debitos": m["debito"], "creditos": m["credito"],
                        "saldo_final": ini + m["debito"] - m["credito"]})

    filtro = _filtro_lineas(empresa_id, desde, hasta, [ERPComprobanteLinea.tercero_id == tercero_id,
                                                       ERPComprobanteLinea.cuenta_id.in_(ids or [-1])])
    base = (select(ERPComprobanteLinea, ERPComprobante, ERPPlanCuenta.codigo)
            .join(ERPComprobante, ERPComprobante.id == ERPComprobanteLinea.comprobante_id)
            .join(ERPPlanCuenta, ERPPlanCuenta.id == ERPComprobanteLinea.cuenta_id)
            .where(*filtro)
            .order_by(ERPPlanCuenta.codigo, ERPComprobante.fecha, ERPComprobante.id, ERPComprobanteLinea.id))
    total = (await db.execute(select(func.count()).select_from(ERPComprobanteLinea)
                              .join(ERPComprobante, ERPComprobante.id == ERPComprobanteLinea.comprobante_id)
                              .where(*filtro))).scalar() or 0
    arrastre: Dict[int, Decimal] = {}
    if desplazamiento:
        previas = (select(ERPComprobanteLinea.cuenta_id.label("cuenta_id"),
                          ERPComprobanteLinea.debito.label("debito"),
                          ERPComprobanteLinea.credito.label("credito"))
                   .join(ERPComprobante, ERPComprobante.id == ERPComprobanteLinea.comprobante_id)
                   .join(ERPPlanCuenta, ERPPlanCuenta.id == ERPComprobanteLinea.cuenta_id)
                   .where(*filtro)
                   .order_by(ERPPlanCuenta.codigo, ERPComprobante.fecha, ERPComprobante.id,
                             ERPComprobanteLinea.id)
                   .limit(desplazamiento).subquery())
        for cid, d, c in (await db.execute(select(previas.c.cuenta_id, func.sum(previas.c.debito),
                                                  func.sum(previas.c.credito)).group_by(previas.c.cuenta_id))).all():
            arrastre[cid] = Decimal(str(d)) - Decimal(str(c))
    q = base.offset(desplazamiento)
    if limite:
        q = q.limit(limite)
    corriente: Dict[int, Decimal] = {}
    lineas = []
    for ln, comp, codigo in (await db.execute(q)).all():
        if ln.cuenta_id not in corriente:
            corriente[ln.cuenta_id] = inicial.get(ln.cuenta_id, CERO) + arrastre.get(ln.cuenta_id, CERO)
        corriente[ln.cuenta_id] += Decimal(str(ln.debito)) - Decimal(str(ln.credito))
        lineas.append({"cuenta_id": ln.cuenta_id, "codigo": codigo, "fecha": comp.fecha,
                       "comprobante_id": comp.id, "comprobante": comp.numero,
                       "documento": ln.referencia or comp.referencia,
                       "descripcion": ln.concepto or comp.concepto,
                       "debito": Decimal(str(ln.debito)), "credito": Decimal(str(ln.credito)),
                       "saldo": corriente[ln.cuenta_id]})
    return {"tercero": {"id": tercero.id, "nombre": tercero.razon_social,
                        "identificacion": tercero.numero_identificacion},
            "cuentas": resumen, "lineas": lineas, "total_lineas": total,
            "desplazamiento": desplazamiento, "limite": limite}


async def tabla_auxiliar(db, empresa_id, datos, desde, hasta) -> TablaReporte:
    t = datos["tercero"]
    tabla = TablaReporte("Auxiliar por tercero", await encabezado(db, empresa_id),
                         [f"Tercero: {t['nombre']} · {t['identificacion']}", f"Período: {_rango(desde, hasta)}"],
                         [Columna("fecha", "Fecha", "texto"), Columna("documento", "Documento", "texto"),
                          Columna("debito", "Débito"), Columna("credito", "Crédito"), Columna("saldo", "Saldo")],
                         titulo_concepto="Cuenta / comprobante")
    por_cuenta: Dict[int, list] = {}
    for ln in datos["lineas"]:
        por_cuenta.setdefault(ln["cuenta_id"], []).append(ln)
    for r in datos["cuentas"]:
        tabla.filas.append(Fila(r["nombre"], {"saldo": r["saldo_inicial"]}, codigo=r["codigo"], es_titulo=True,
                                cuenta_id=r["cuenta_id"]))
        for ln in por_cuenta.get(r["cuenta_id"], []):
            tabla.filas.append(Fila(f"{ln['comprobante']} · {ln['descripcion'] or ''}", {
                "fecha": ln["fecha"], "documento": ln["documento"], "debito": ln["debito"],
                "credito": ln["credito"], "saldo": ln["saldo"]}, nivel=1))
        tabla.filas.append(Fila(f"Saldo final {r['codigo']}", {
            "debito": r["debitos"], "credito": r["creditos"], "saldo": r["saldo_final"]}, es_total=True))
    return tabla


async def balance_por_tercero(db: AsyncSession, empresa_id: int, desde: date, hasta: date,
                              centro_costo_id: Optional[int] = None, cierre_anual: bool = False,
                              cuenta_desde: Optional[str] = None, cuenta_hasta: Optional[str] = None) -> dict:
    """El balance de prueba con una fila por tercero dentro de cada cuenta. Lo
    que no tiene tercero va en «Sin tercero»; el subtotal de cada cuenta es el
    del balance general."""
    cuentas = await cuentas_de(db, empresa_id)
    previos = await saldos(db, empresa_id, desde - timedelta(days=1), centro_costo_id=centro_costo_id,
                           por_tercero=True)
    movs = await saldos(db, empresa_id, hasta, desde, centro_costo_id, por_tercero=True,
                        incluir_cierre=cierre_anual)
    terceros = await _terceros(db, {tid for _c, tid in set(previos) | set(movs)})
    vacio = {"debito": CERO, "credito": CERO}
    por_cuenta: Dict[int, list] = {}
    for clave in set(previos) | set(movs):
        cid, tid = clave
        c = cuentas.get(cid)
        if c is None or not _en_rango(c.codigo, cuenta_desde, cuenta_hasta):
            continue
        p, m = previos.get(clave, vacio), movs.get(clave, vacio)
        ini = p["debito"] - p["credito"]
        if not (ini or m["debito"] or m["credito"]):
            continue
        por_cuenta.setdefault(cid, []).append({
            "tercero_id": tid, "tercero": _nombre_tercero(terceros.get(tid)) if tid else SIN_TERCERO,
            "saldo_inicial": ini, "debitos": m["debito"], "creditos": m["credito"],
            "saldo_final": ini + m["debito"] - m["credito"]})
    resultado, totales = [], {k: CERO for k in ("saldo_inicial", "debitos", "creditos", "saldo_final")}
    for cid in sorted(por_cuenta, key=lambda i: cuentas[i].codigo):
        filas = sorted(por_cuenta[cid], key=lambda f: (f["tercero_id"] is None, f["tercero"]))
        sub = {k: sum((f[k] for f in filas), CERO) for k in totales}
        for k in totales:
            totales[k] += sub[k]
        resultado.append({"cuenta_id": cid, "codigo": cuentas[cid].codigo, "nombre": cuentas[cid].nombre,
                          "terceros": filas, "subtotal": sub})
    return {"desde": desde, "hasta": hasta, "cuentas": resultado, "totales": totales}


async def tabla_balance_tercero(db, empresa_id, datos, filtros) -> TablaReporte:
    claves = ("saldo_inicial", "debitos", "creditos", "saldo_final")
    tabla = TablaReporte("Balance de prueba por tercero", await encabezado(db, empresa_id), filtros,
                         [Columna("saldo_inicial", "Saldo inicial"), Columna("debitos", "Débitos"),
                          Columna("creditos", "Créditos"), Columna("saldo_final", "Saldo final")],
                         titulo_concepto="Cuenta / tercero")
    for c in datos["cuentas"]:
        tabla.filas.append(Fila(c["nombre"], codigo=c["codigo"], es_titulo=True, cuenta_id=c["cuenta_id"]))
        for t in c["terceros"]:
            tabla.filas.append(Fila(t["tercero"], {k: t[k] for k in claves}, nivel=1))
        tabla.filas.append(Fila(f"Subtotal {c['codigo']}", dict(c["subtotal"]), es_total=True))
    tabla.filas.append(Fila("Totales", dict(datos["totales"]), es_total=True, nivel=-1))
    return tabla


async def movimientos_por_tercero(db: AsyncSession, empresa_id: int, cuenta_id: int, desde: date,
                                  hasta: date) -> dict:
    """Los movimientos de una cuenta agrupados por tercero, con subtotales."""
    cuenta = await db.get(ERPPlanCuenta, cuenta_id)
    if cuenta is None or cuenta.empresa_id not in (None, empresa_id):
        raise LookupError("Cuenta no encontrada en la empresa.")
    filas = (await db.execute(
        select(ERPComprobanteLinea, ERPComprobante)
        .join(ERPComprobante, ERPComprobante.id == ERPComprobanteLinea.comprobante_id)
        .where(*_filtro_lineas(empresa_id, desde, hasta, [ERPComprobanteLinea.cuenta_id == cuenta_id]))
        .order_by(ERPComprobante.fecha, ERPComprobante.id, ERPComprobanteLinea.id))).all()
    terceros = await _terceros(db, {ln.tercero_id for ln, _c in filas})
    grupos: Dict[Optional[int], dict] = {}
    for ln, comp in filas:
        g = grupos.setdefault(ln.tercero_id, {
            "tercero_id": ln.tercero_id,
            "tercero": _nombre_tercero(terceros.get(ln.tercero_id)) if ln.tercero_id else SIN_TERCERO,
            "lineas": [], "debitos": CERO, "creditos": CERO})
        d, c = Decimal(str(ln.debito)), Decimal(str(ln.credito))
        g["lineas"].append({"fecha": comp.fecha, "comprobante_id": comp.id, "comprobante": comp.numero,
                            "documento": ln.referencia or comp.referencia,
                            "descripcion": ln.concepto or comp.concepto, "debito": d, "credito": c})
        g["debitos"] += d
        g["creditos"] += c
    lista = sorted(grupos.values(), key=lambda g: (g["tercero_id"] is None, g["tercero"]))
    for g in lista:
        g["neto"] = g["debitos"] - g["creditos"]
    total = {"debitos": sum((g["debitos"] for g in lista), CERO),
             "creditos": sum((g["creditos"] for g in lista), CERO)}
    total["neto"] = total["debitos"] - total["creditos"]
    return {"cuenta": {"id": cuenta.id, "codigo": cuenta.codigo, "nombre": cuenta.nombre},
            "desde": desde, "hasta": hasta, "terceros": lista, "total": total}


async def tabla_movimientos_tercero(db, empresa_id, datos) -> TablaReporte:
    c = datos["cuenta"]
    tabla = TablaReporte("Movimientos por cuenta y tercero", await encabezado(db, empresa_id),
                         [f"Cuenta: {c['codigo']} {c['nombre']}", f"Período: {_rango(datos['desde'], datos['hasta'])}"],
                         [Columna("fecha", "Fecha", "texto"), Columna("documento", "Documento", "texto"),
                          Columna("debito", "Débito"), Columna("credito", "Crédito")],
                         titulo_concepto="Tercero / comprobante")
    for g in datos["terceros"]:
        tabla.filas.append(Fila(g["tercero"], es_titulo=True))
        for ln in g["lineas"]:
            tabla.filas.append(Fila(f"{ln['comprobante']} · {ln['descripcion'] or ''}", {
                "fecha": ln["fecha"], "documento": ln["documento"], "debito": ln["debito"],
                "credito": ln["credito"]}, nivel=1))
        tabla.filas.append(Fila(f"Subtotal {g['tercero']}", {"debito": g["debitos"], "credito": g["creditos"]},
                                es_total=True))
    t = datos["total"]
    tabla.filas.append(Fila(f"Total {c['codigo']}", {"debito": t["debitos"], "credito": t["creditos"]},
                            es_total=True, nivel=-1))
    return tabla


def a_json(valor):
    """Decimal → float y fechas → ISO en dicts y listas anidados."""
    if isinstance(valor, dict):
        return {k: a_json(v) for k, v in valor.items()}
    if isinstance(valor, list):
        return [a_json(v) for v in valor]
    return _json(valor)
