"""
El plan de cuentas: su jerarquía, el PUC completo, la importación de un catálogo
propio, la exportación y los saldos iniciales.

La jerarquía sale del CÓDIGO: la 130505 es hija de la 1305, que es hija de la 13,
que es hija de la 1. Por eso el padre de una cuenta no se declara, se deduce —el
prefijo existente más largo— y no puede quedar inconsistente con los códigos.

El tipo y la naturaleza también salen del código cuando nadie los dice: la clase
manda (1 activo débito, 2 pasivo crédito…), salvo en las cuentas de orden, donde
manda el grupo —las «por contra» invierten la naturaleza—, y en las cuentas
correctoras (depreciación, provisiones, devoluciones), que el archivo del PUC
marca una por una.
"""
import csv
import io
import os
from decimal import Decimal, InvalidOperation
from typing import Dict, Iterable, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.models.erp import (
    ERPComprobanteLinea, ERPPlanCuenta, NaturalezaCuenta, TipoCuenta,
)

ARCHIVO_PUC = os.path.join(os.path.dirname(__file__), "datos", "puc_colombia.csv")

_TIPO_POR_CLASE = {
    "1": TipoCuenta.ACTIVO, "2": TipoCuenta.PASIVO, "3": TipoCuenta.PATRIMONIO,
    "4": TipoCuenta.INGRESO, "5": TipoCuenta.EGRESO, "6": TipoCuenta.EGRESO,
    "7": TipoCuenta.EGRESO, "8": TipoCuenta.ORDEN, "9": TipoCuenta.ORDEN,
}
_DEBITO, _CREDITO = NaturalezaCuenta.DEBITO, NaturalezaCuenta.CREDITO
# Las de orden «por contra» llevan la naturaleza contraria a su clase.
_CONTRA_DEUDORAS = ("84", "85", "86")
_CONTRA_ACREEDORAS = ("94", "95", "96")


def tipo_por_codigo(codigo: str) -> TipoCuenta:
    return _TIPO_POR_CLASE[codigo[0]]


def naturaleza_por_codigo(codigo: str) -> NaturalezaCuenta:
    clase = codigo[0]
    if clase == "8":
        return _CREDITO if codigo.startswith(_CONTRA_DEUDORAS) else _DEBITO
    if clase == "9":
        return _DEBITO if codigo.startswith(_CONTRA_ACREEDORAS) else _CREDITO
    return _DEBITO if clase in ("1", "5", "6", "7") else _CREDITO


def codigo_valido(codigo: str) -> bool:
    return bool(codigo) and codigo.isdigit() and codigo[0] in _TIPO_POR_CLASE


def padre_por_prefijo(codigo: str, existentes: Iterable[str],
                      minimo: int = 1) -> Optional[str]:
    """El código existente que es el prefijo más largo de `codigo`, de al menos
    `minimo` dígitos."""
    conjunto = existentes if isinstance(existentes, (set, dict)) else set(existentes)
    for largo in range(len(codigo) - 1, max(minimo, 1) - 1, -1):
        if codigo[:largo] in conjunto:
            return codigo[:largo]
    return None


def padre_requerido(codigo: str, existentes: Iterable[str]) -> Optional[str]:
    """El padre de una cuenta nueva: a lo sumo dos dígitos arriba.

    En el PUC cada nivel agrega dos dígitos (clase 1, grupo 2, cuenta 4,
    subcuenta 6, auxiliar 8…). La 41359505 necesita la 413595: que exista la 41
    no basta, porque saltarse niveles deja una subcuenta colgando de un grupo y
    el balance agrupado deja de sumar por cuenta.
    """
    return padre_por_prefijo(codigo, existentes, minimo=max(1, len(codigo) - 2))


def leer_puc() -> List[Tuple[str, str, TipoCuenta, NaturalezaCuenta]]:
    """Clases, grupos y cuentas de 4 dígitos del PUC (Decreto 2650 de 1993)."""
    filas = []
    with open(ARCHIVO_PUC, encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter=";"):
            codigo = r["codigo"].strip()
            nat = (r.get("naturaleza") or "").strip().upper()
            filas.append((codigo, r["nombre"].strip(), tipo_por_codigo(codigo),
                          NaturalezaCuenta(nat) if nat else naturaleza_por_codigo(codigo)))
    return filas


# ─── Reglas al crear o editar una cuenta ──────────────────────────────────────

async def tiene_movimientos(db: AsyncSession, cuenta_id: int) -> bool:
    return (await db.execute(select(ERPComprobanteLinea.id).where(
        ERPComprobanteLinea.cuenta_id == cuenta_id).limit(1))).first() is not None


async def codigos_de(db: AsyncSession, empresa_id: Optional[int]) -> Dict[str, ERPPlanCuenta]:
    q = select(ERPPlanCuenta).where(
        ERPPlanCuenta.empresa_id == empresa_id if empresa_id is not None
        else ERPPlanCuenta.empresa_id.is_(None))
    return {c.codigo: c for c in (await db.execute(q)).scalars().all()}


# ─── Lectura de archivos (CSV o XLSX) ─────────────────────────────────────────

_SI = {"si", "sí", "s", "true", "1", "x", "verdadero", "yes"}
_NO = {"no", "n", "false", "0", "falso"}


def _clave(encabezado) -> str:
    return str(encabezado or "").strip().lower().replace(" ", "_")


def leer_archivo(nombre: str, contenido: bytes) -> List[Dict[str, str]]:
    """Las filas de un CSV (separado por `;` o `,`) o de la primera hoja de un
    XLSX, como diccionarios con los encabezados en minúscula."""
    if (nombre or "").lower().endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook
        hoja = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True).worksheets[0]
        filas = list(hoja.iter_rows(values_only=True))
        if not filas:
            return []
        claves = [_clave(h) for h in filas[0]]
        return [{k: ("" if v is None else str(v).strip()) for k, v in zip(claves, f)}
                for f in filas[1:] if any(v not in (None, "") for v in f)]
    texto = contenido.decode("utf-8-sig", errors="replace")
    primera = texto.splitlines()[0] if texto else ""
    separador = ";" if primera.count(";") >= primera.count(",") else ","
    lector = csv.DictReader(io.StringIO(texto), delimiter=separador)
    return [{_clave(k): (v or "").strip() for k, v in fila.items() if k is not None}
            for fila in lector if any((v or "").strip() for v in fila.values() if v)]


def _booleano(valor: Optional[str]) -> Optional[bool]:
    """SI/NO de una celda. Vacío = no se dijo (None)."""
    v = (valor or "").strip().lower()
    if not v:
        return None
    if v in _SI:
        return True
    if v in _NO:
        return False
    raise ValueError(valor)


# ─── Importación del catálogo ─────────────────────────────────────────────────

async def previa_importacion(db: AsyncSession, empresa_id: int,
                             filas: List[Dict[str, str]]) -> Dict:
    """Qué haría cada fila, sin escribir nada.

    Acciones: CREAR, ACTUALIZAR (nombre o marcas de una existente) o SIN_CAMBIO.
    Las cuentas que no vienen en el archivo no se tocan: importar no es
    sincronizar, y borrar lo que falta borraría cuentas con historia.
    """
    existentes = await codigos_de(db, empresa_id)
    vistos: Dict[str, int] = {}
    del_archivo = {(f.get("codigo") or "").strip() for f in filas}
    universo = set(existentes) | {c for c in del_archivo if codigo_valido(c)}
    resultado = []
    for n, f in enumerate(filas, start=2):   # la fila 1 es el encabezado
        codigo = (f.get("codigo") or "").strip()
        nombre = (f.get("nombre") or "").strip()
        errores: List[str] = []
        if not codigo_valido(codigo):
            errores.append(f"Código «{codigo}» inválido: solo dígitos, empezando por una clase del 1 al 9.")
        elif codigo in vistos:
            errores.append(f"Repite la cuenta {codigo} (fila {vistos[codigo]}).")
        else:
            vistos[codigo] = n
            if len(codigo) > 1 and padre_requerido(codigo, universo) is None:
                errores.append(f"Falta la cuenta padre de {codigo} "
                               f"(la {codigo[:max(1, len(codigo) - 2)]}), ni en el plan ni en el archivo.")
        if not nombre:
            errores.append("Falta el nombre.")
        marcas = {}
        for campo in ("acepta_movimientos", "exige_tercero"):
            try:
                marcas[campo] = _booleano(f.get(campo))
            except ValueError:
                errores.append(f"«{f.get(campo)}» no es SI/NO en {campo}.")
        for campo, enum in (("tipo", TipoCuenta), ("naturaleza", NaturalezaCuenta)):
            v = (f.get(campo) or "").strip().upper()
            if v and v not in enum.__members__:
                errores.append(f"«{f.get(campo)}» no es un valor válido de {campo}.")

        accion = "CREAR"
        actual = existentes.get(codigo)
        if actual is not None and not errores:
            cambios = nombre != actual.nombre or any(
                v is not None and v != bool(getattr(actual, k)) for k, v in marcas.items())
            accion = "ACTUALIZAR" if cambios else "SIN_CAMBIO"
            if marcas.get("acepta_movimientos") is False and actual.acepta_movimientos \
                    and await tiene_movimientos(db, actual.id):
                errores.append(f"La cuenta {codigo} tiene movimientos: no puede pasar a agrupadora.")
        resultado.append({"fila": n, "codigo": codigo, "nombre": nombre,
                          "accion": None if errores else accion, "errores": errores})

    conteo = {a.lower(): sum(1 for r in resultado if r["accion"] == a)
              for a in ("CREAR", "ACTUALIZAR", "SIN_CAMBIO")}
    return {"filas": resultado, "errores": sum(1 for r in resultado if r["errores"]), **conteo}


async def aplicar_importacion(db: AsyncSession, empresa_id: int,
                              filas: List[Dict[str, str]]) -> Dict:
    """Aplica todo o nada. No hace commit: lo hace quien llama.

    Repite la validación —el plan pudo cambiar desde la vista previa— y si hay
    un solo error no escribe ninguna fila. Crea por largo de código para que los
    padres que vienen en el mismo archivo existan antes que sus hijos.
    """
    previa = await previa_importacion(db, empresa_id, filas)
    if previa["errores"]:
        return {**previa, "aplicado": False}
    existentes = await codigos_de(db, empresa_id)
    por_codigo = {(f.get("codigo") or "").strip(): f for f in filas}
    for codigo in sorted(por_codigo, key=lambda c: (len(c), c)):
        f = por_codigo[codigo]
        nombre = f["nombre"].strip()
        mueve = _booleano(f.get("acepta_movimientos"))
        exige = _booleano(f.get("exige_tercero"))
        actual = existentes.get(codigo)
        if actual is not None:
            actual.nombre = nombre
            if mueve is not None:
                actual.acepta_movimientos = mueve
                actual.es_auxiliar = mueve
            if exige is not None:
                actual.exige_tercero = exige
            continue
        codigo_padre = padre_requerido(codigo, existentes) if len(codigo) > 1 else None
        padre = existentes.get(codigo_padre) if codigo_padre else None
        tipo = (f.get("tipo") or "").strip().upper()
        nat = (f.get("naturaleza") or "").strip().upper()
        # Sin decir si mueve: mueve la subcuenta (6 dígitos o más), no la agrupadora.
        mueve = mueve if mueve is not None else len(codigo) >= 6
        cuenta = ERPPlanCuenta(
            empresa_id=empresa_id, codigo=codigo, nombre=nombre,
            tipo=TipoCuenta[tipo] if tipo else tipo_por_codigo(codigo),
            naturaleza=NaturalezaCuenta[nat] if nat else naturaleza_por_codigo(codigo),
            nivel=len(codigo), cuenta_padre_id=padre.id if padre else None,
            es_auxiliar=mueve, acepta_movimientos=mueve, norma="NIIF",
            exige_tercero=exige if exige is not None else bool(padre and padre.exige_tercero))
        db.add(cuenta)
        await db.flush()
        existentes[codigo] = cuenta
    return {**previa, "aplicado": True}


# ─── Exportación ──────────────────────────────────────────────────────────────

COLUMNAS_EXPORTACION = ("codigo", "nombre", "tipo", "naturaleza", "nivel", "cuenta_padre",
                        "acepta_movimientos", "exige_tercero", "estado")


async def exportar_catalogo(db: AsyncSession, empresa_id: int) -> bytes:
    """El plan de cuentas en XLSX, con un formato que se puede volver a importar."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    cuentas = sorted((await codigos_de(db, empresa_id)).values(), key=lambda c: c.codigo)
    por_id = {c.id: c.codigo for c in cuentas}
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Plan de cuentas"
    hoja.append(list(COLUMNAS_EXPORTACION))
    for celda in hoja[1]:
        celda.font = Font(bold=True)
    for c in cuentas:
        hoja.append([c.codigo, c.nombre, c.tipo.value, c.naturaleza.value, c.nivel,
                     por_id.get(c.cuenta_padre_id, ""), "SI" if c.acepta_movimientos else "NO",
                     "SI" if c.exige_tercero else "NO", "ACTIVA" if c.activo else "INACTIVA"])
    hoja.column_dimensions["B"].width = 50
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


# ─── Saldos iniciales ─────────────────────────────────────────────────────────
#
# La carga es un comprobante de APERTURA con la fecha de corte —el último día
# antes de operar en el sistema—. Con eso los reportes no cambian: el saldo
# inicial del 1 de enero ya incluye el comprobante del 31 de diciembre. Después
# de cargar, el período de corte se cierra para que nada más entre antes del
# corte por error.

EVENTO_SALDOS = "SALDOS_INICIALES"
PAPEL_AJUSTE = "ajuste_saldos_iniciales"
MOTIVO_CIERRE = "saldos iniciales"


def _importe(valor) -> Decimal:
    if valor in (None, ""):
        return Decimal("0")
    texto = str(valor).strip().replace(" ", "")
    # 1.234.567,89 (es-CO) o 1234567.89: se acepta lo que el contador pegue.
    if "," in texto and texto.rfind(",") > texto.rfind("."):
        texto = texto.replace(".", "").replace(",", ".")
    else:
        texto = texto.replace(",", "")
    return Decimal(texto).quantize(Decimal("0.01"))


def lineas_de_archivo(filas: List[Dict[str, str]]) -> List[Dict]:
    """Las filas de un archivo de saldos (cuenta, tercero, centro_costo, debito,
    credito) como líneas de carga."""
    return [{"cuenta_codigo": f.get("cuenta") or f.get("codigo") or f.get("cuenta_codigo"),
             "tercero_identificacion": f.get("tercero") or f.get("tercero_identificacion"),
             "centro_costo_codigo": f.get("centro_costo") or f.get("centro_costo_codigo"),
             "debito": f.get("debito"), "credito": f.get("credito")} for f in filas]


async def saldo_inicial_vigente(db: AsyncSession, empresa_id: int):
    from app.infrastructure.models.erp import (
        ERPComprobante, EstadoComprobante, TipoComprobante,
    )
    return (await db.execute(select(ERPComprobante).where(
        ERPComprobante.empresa_id == empresa_id,
        ERPComprobante.tipo == TipoComprobante.APERTURA,
        ERPComprobante.estado == EstadoComprobante.CONTABILIZADO,
        ERPComprobante.referencia.like("SI-%"),
    ).order_by(ERPComprobante.id.desc()).limit(1))).scalar_one_or_none()


async def previa_saldos(db: AsyncSession, empresa_id: int, fecha_corte,
                        lineas: List[Dict]) -> Dict:
    """Valida una carga de saldos iniciales sin escribir nada.

    Cada línea se resuelve por código de cuenta (o id) y por identificación de
    tercero (o id). Devuelve las líneas con sus errores, los totales y la
    diferencia que iría a la cuenta de ajuste.
    """
    from app.core import erp_terceros_lineas
    from app.infrastructure.models.erp import ERPCentroCosto

    cuentas = await codigos_de(db, empresa_id)
    por_id = {c.id: c for c in cuentas.values()}
    indice = await erp_terceros_lineas.indice_de(db, empresa_id)
    centros = {c.codigo: c for c in (await db.execute(select(ERPCentroCosto))).scalars().all()}
    resultado, total_d, total_c = [], Decimal("0"), Decimal("0")
    for n, ln in enumerate(lineas, start=1):
        errores: List[str] = []
        cuenta = (por_id.get(ln.get("cuenta_id")) if ln.get("cuenta_id")
                  else cuentas.get(str(ln.get("cuenta_codigo") or "").strip()))
        if cuenta is None:
            errores.append(f"La cuenta «{ln.get('cuenta_codigo') or ln.get('cuenta_id')}» no existe.")
        elif cuenta.acepta_movimientos is False:
            errores.append(f"La cuenta {cuenta.codigo} es agrupadora: use una subcuenta.")
        tercero_id = ln.get("tercero_id")
        texto = (ln.get("tercero_identificacion") or "").strip()
        if not tercero_id and texto:
            tercero_id, _ = indice.resolver(texto)
            if tercero_id is None:
                errores.append(f"El tercero «{texto}» no está registrado.")
        elif tercero_id and tercero_id not in indice.ids:
            errores.append("El tercero no existe en la empresa.")
        if cuenta is not None and cuenta.exige_tercero and not tercero_id and not texto:
            errores.append(f"La cuenta {cuenta.codigo} exige tercero.")
        centro_id = ln.get("centro_costo_id")
        cc = (ln.get("centro_costo_codigo") or "").strip()
        if not centro_id and cc:
            centro = centros.get(cc)
            if centro is None:
                errores.append(f"El centro de costo «{cc}» no existe.")
            else:
                centro_id = centro.id
        try:
            debito, credito = _importe(ln.get("debito")), _importe(ln.get("credito"))
        except (InvalidOperation, ValueError):
            debito = credito = Decimal("0")
            errores.append("El débito o el crédito no es un número.")
        if debito < 0 or credito < 0:
            errores.append("Los importes no pueden ser negativos.")
        if debito and credito:
            errores.append("Una línea lleva débito o crédito, no los dos.")
        if not debito and not credito and not errores:
            errores.append("La línea no tiene importe.")
        total_d += debito
        total_c += credito
        resultado.append({
            "linea": n, "cuenta_id": cuenta.id if cuenta else None,
            "cuenta": cuenta.codigo if cuenta else ln.get("cuenta_codigo"),
            "nombre": cuenta.nombre if cuenta else None, "tercero_id": tercero_id,
            "centro_costo_id": centro_id, "debito": float(debito), "credito": float(credito),
            "errores": errores})
    diferencia = total_d - total_c
    advertencias = []
    if diferencia:
        advertencias.append(
            f"La carga no cuadra: diferencia de {abs(diferencia):,.2f}. Al aplicar, se "
            f"registra al {'crédito' if diferencia > 0 else 'débito'} de la cuenta de "
            f"ajuste por saldos iniciales.")
    if not lineas:
        advertencias.append("La carga no tiene líneas.")
    return {"fecha_corte": fecha_corte, "lineas": resultado,
            "total_debito": float(total_d), "total_credito": float(total_c),
            "diferencia": float(diferencia),
            "errores": sum(1 for r in resultado if r["errores"]) + (0 if lineas else 1),
            "advertencias": advertencias}


async def _abrir_temporal(db: AsyncSession, empresa_id: int, fecha, usuario: str):
    """Reabre el período de una fecha para recargar sus saldos, con constancia."""
    from datetime import datetime, timezone
    from app.core import erp_motor
    periodo = await erp_motor.periodo_de(db, empresa_id, fecha)
    if periodo.estado == "BLOQUEADO":
        raise erp_motor.ErrorContable(
            f"El período {fecha.year}-{fecha.month:02d} está bloqueado: los saldos "
            f"iniciales ya no se pueden recargar.")
    if periodo.estado != "ABIERTO":
        periodo.estado = "ABIERTO"
        periodo.motivo_reapertura = "Recarga de saldos iniciales"
        periodo.reabierto_por = usuario
        periodo.reabierto_en = datetime.now(timezone.utc)
    return periodo


async def aplicar_saldos(db: AsyncSession, empresa_id: int, fecha_corte,
                         lineas: List[Dict], usuario: str) -> Dict:
    """Crea (o reemplaza) el comprobante de saldos iniciales. No hace commit.

    Reemplazar solo se permite si no hay comprobantes contabilizados después del
    corte, salvo aperturas: si ya se operó, los saldos se corrigen con un
    comprobante de ajuste, no reescribiendo la apertura.
    """
    from datetime import datetime, timezone
    from app.core import erp_motor
    from app.infrastructure.models.erp import (
        ERPComprobante, EstadoComprobante, TipoComprobante,
    )

    previa = await previa_saldos(db, empresa_id, fecha_corte, lineas)
    if previa["errores"]:
        return {**previa, "aplicado": False}

    anterior = await saldo_inicial_vigente(db, empresa_id)
    if anterior is not None:
        desde = min(anterior.fecha, fecha_corte)
        posterior = (await db.execute(select(ERPComprobante.numero).where(
            ERPComprobante.empresa_id == empresa_id,
            ERPComprobante.estado == EstadoComprobante.CONTABILIZADO,
            ERPComprobante.tipo != TipoComprobante.APERTURA,
            ERPComprobante.fecha > desde).limit(1))).scalar()
        if posterior:
            raise erp_motor.ErrorContable(
                f"Ya hay comprobantes contabilizados después del corte (por ejemplo "
                f"{posterior}). Los saldos iniciales no se recargan: corríjalos con un "
                f"comprobante de ajuste.")
        # El contrario va en la fecha del corte anterior, no hoy: anula la
        # apertura en el mismo punto del tiempo en que existía.
        await _abrir_temporal(db, empresa_id, anterior.fecha, usuario)
        viejas = (await db.execute(select(ERPComprobanteLinea).where(
            ERPComprobanteLinea.comprobante_id == anterior.id))).scalars().all()
        await erp_motor.asentar(
            db, empresa_id=empresa_id, evento="REVERSION", tipo=TipoComprobante.APERTURA,
            fecha=anterior.fecha, concepto=f"Reversión de {anterior.numero}: recarga de saldos iniciales",
            lineas=[erp_motor.Linea("reversion", debito=l.credito, credito=l.debito,
                                    cuenta_id=l.cuenta_id, tercero_id=l.tercero_id,
                                    centro_costo_id=l.centro_costo_id) for l in viejas],
            usuario=usuario, documento_tipo="comprobante", documento_id=anterior.id,
            documento_numero=anterior.numero, exigir_tercero=False)
        anterior.estado = EstadoComprobante.ANULADO
        await erp_motor.auditar(
            db, empresa_id=empresa_id, entidad="comprobante", entidad_id=anterior.id,
            accion="ANULAR", usuario=usuario, motivo="Recarga de saldos iniciales",
            antes={"estado": "CONTABILIZADO"}, despues={"estado": "ANULADO"})
    await _abrir_temporal(db, empresa_id, fecha_corte, usuario)

    movs = [erp_motor.Linea("saldo_inicial", debito=l["debito"], credito=l["credito"],
                            cuenta_id=l["cuenta_id"], tercero_id=l["tercero_id"],
                            centro_costo_id=l["centro_costo_id"])
            for l in previa["lineas"]]
    diferencia = Decimal(str(previa["diferencia"]))
    if diferencia:
        movs.append(erp_motor.Linea(
            PAPEL_AJUSTE, debito=-diferencia if diferencia < 0 else 0,
            credito=diferencia if diferencia > 0 else 0))
    referencia = f"SI-{fecha_corte.isoformat()}"
    comp = await erp_motor.asentar(
        db, empresa_id=empresa_id, evento=EVENTO_SALDOS, tipo=TipoComprobante.APERTURA,
        fecha=fecha_corte, concepto=f"Saldos iniciales al {fecha_corte.isoformat()}",
        lineas=movs, usuario=usuario, documento_tipo="saldos_iniciales",
        documento_id=empresa_id, documento_numero=referencia)

    # El corte queda cerrado: nada más entra antes de empezar a operar.
    for fecha in {fecha_corte} | ({anterior.fecha} if anterior is not None else set()):
        periodo = await erp_motor.periodo_de(db, empresa_id, fecha)
        periodo.estado = "CERRADO"
        periodo.cerrado_por = usuario
        periodo.cerrado_en = datetime.now(timezone.utc)
        await erp_motor.auditar(
            db, empresa_id=empresa_id, entidad="periodo", entidad_id=periodo.id,
            accion="CERRAR", usuario=usuario, motivo=MOTIVO_CIERRE)
    await erp_motor.auditar(
        db, empresa_id=empresa_id, entidad="comprobante", entidad_id=comp.id,
        accion="SALDOS_INICIALES", usuario=usuario,
        despues={"numero": comp.numero, "fecha_corte": fecha_corte.isoformat(),
                 "lineas": len(previa["lineas"]), "ajuste": str(diferencia),
                 "reemplaza": anterior.numero if anterior is not None else None})
    return {**previa, "aplicado": True, "comprobante_id": comp.id, "numero": comp.numero}
