"""
El tercero de cada línea contable: de texto a entidad.

Antes, `erp_comprobante_lineas.tercero` era texto. El motor escribía ahí el id
del tercero convertido a cadena («17») y el comprobante manual, un nombre libre.
Con eso no hay auxiliar por tercero, ni exógena, ni certificados de retención.

Ahora la línea apunta a `erp_terceros` por `tercero_id`. Este módulo concentra
cómo se pasa de un texto a un tercero, para que el arranque (las líneas viejas),
la API del comprobante manual y la pantalla de pendientes resuelvan igual:

  1. el texto es el id de un tercero de la misma empresa (lo que escribía el
     motor);
  2. el texto es una identificación —con puntos, espacios o el DV— que coincide
     con la de un tercero;
  3. el texto es una razón social que coincide con UN solo tercero.

Lo que no se resuelve sin ambigüedad no se adivina: conserva su texto y queda
en la lista de pendientes para que alguien decida.
"""
import re
import unicodedata
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.models.erp_nucleo import ERPTercero

USUARIO_MIGRACION = "sistema (migración de terceros)"

_PREFIJO_TIPO = re.compile(r"^(N\.?\s?I\.?\s?T\.?|C\.?\s?C\.?|C\.?\s?E\.?)\s*[:#.]?\s*")
_IDENTIFICACION = re.compile(r"([0-9][0-9.,\s]*)(-\s*[0-9])?")


def clave_identificacion(valor: Optional[str]) -> Optional[str]:
    """Los dígitos de una identificación escrita a mano, sin el DV.

    «900.123.456-7», «NIT 900123456» y «900 123 456» dan «900123456». Un texto
    que no tiene forma de identificación devuelve None.
    """
    if not valor:
        return None
    t = _PREFIJO_TIPO.sub("", valor.strip().upper())
    m = _IDENTIFICACION.fullmatch(t)
    if not m:
        return None
    digitos = re.sub(r"\D", "", m.group(1))
    return digitos or None


def clave_identificacion_tercero(numero: Optional[str]) -> Optional[str]:
    """La identificación guardada en el maestro, solo en dígitos.

    No se le quita nada más: en el maestro el DV va en su propia columna.
    """
    if not numero:
        return None
    digitos = re.sub(r"\D", "", numero)
    return digitos or None


def clave_nombre(valor: Optional[str]) -> Optional[str]:
    """Una razón social comparable: sin tildes, en mayúsculas, espacios simples."""
    if not valor:
        return None
    sin_tildes = "".join(c for c in unicodedata.normalize("NFKD", valor)
                         if not unicodedata.combining(c))
    t = re.sub(r"\s+", " ", sin_tildes.upper()).strip()
    return t or None


class IndiceTerceros:
    """Los terceros de una empresa, indexados por las tres formas de buscarlos."""

    def __init__(self, terceros: List[Tuple[int, str, str]]):
        self.ids = {t[0] for t in terceros}
        self.por_ident: Dict[str, List[int]] = defaultdict(list)
        self.por_nombre: Dict[str, List[int]] = defaultdict(list)
        for tid, numero, razon in terceros:
            k = clave_identificacion_tercero(numero)
            if k:
                self.por_ident[k].append(tid)
            n = clave_nombre(razon)
            if n:
                self.por_nombre[n].append(tid)

    def resolver(self, texto: Optional[str]) -> Tuple[Optional[int], Optional[str]]:
        """(tercero_id, paso) o (None, None) si no hay un único candidato."""
        if not texto or not texto.strip():
            return None, None
        t = texto.strip()
        if t.isdigit() and int(t) in self.ids:
            return int(t), "ID"
        k = clave_identificacion(t)
        if k and len(self.por_ident.get(k, [])) == 1:
            return self.por_ident[k][0], "IDENTIFICACION"
        n = clave_nombre(t)
        if n and len(self.por_nombre.get(n, [])) == 1:
            return self.por_nombre[n][0], "RAZON_SOCIAL"
        return None, None


async def indice_de(db: AsyncSession, empresa_id: int) -> IndiceTerceros:
    filas = (await db.execute(select(
        ERPTercero.id, ERPTercero.numero_identificacion, ERPTercero.razon_social
    ).where(ERPTercero.empresa_id == empresa_id))).all()
    return IndiceTerceros([tuple(f) for f in filas])


async def resolver_texto_tercero(db: AsyncSession, empresa_id: int,
                                 texto: Optional[str]) -> Optional[int]:
    """El tercero que corresponde a un texto, o None si no hay uno solo."""
    tid, _ = (await indice_de(db, empresa_id)).resolver(texto)
    return tid


async def tercero_proveedor(db: AsyncSession, empresa_id: int, nit: Optional[str],
                            nombre: Optional[str]) -> int:
    """El tercero de un proveedor que solo viene como NIT y nombre (CxP antiguo).

    Lo busca por identificación y, si no existe y hay NIT, lo crea marcado como
    proveedor. Sin NIT intenta por razón social; si tampoco, falla: la cuenta de
    proveedores exige tercero y un proveedor sin identificar no se puede reportar.
    """
    from app.core import erp_motor

    clave = clave_identificacion(nit)
    if clave:
        indice = await indice_de(db, empresa_id)
        ids = indice.por_ident.get(clave, [])
        if ids:
            t = await db.get(ERPTercero, ids[0])
            t.es_proveedor = True
            return t.id
        es_nit = len(clave) >= 9 and clave.startswith(("8", "9"))
        t = ERPTercero(
            empresa_id=empresa_id, tipo_identificacion="NIT" if es_nit else "CC",
            numero_identificacion=clave,
            digito_verificacion=erp_motor.digito_verificacion(clave) if es_nit else None,
            razon_social=(nombre or clave).strip()[:300], es_persona_natural=not es_nit,
            es_proveedor=True, origen="ERP")
        db.add(t)
        await db.flush()
        return t.id
    tid = await resolver_texto_tercero(db, empresa_id, nombre)
    if tid is None:
        raise erp_motor.ErrorContable(
            f"El proveedor «{nombre or ''}» no tiene NIT ni está registrado como "
            f"tercero. Regístrelo en Terceros: la cuenta de proveedores exige tercero.")
    return tid


async def _aplicar(db: AsyncSession, cambios: List[Tuple[int, str, int]]) -> int:
    """Asocia en bloque: (empresa_id, texto exacto, tercero_id)."""
    if not cambios:
        return 0
    res = await db.execute(text("""
        UPDATE erp_comprobante_lineas l
           SET tercero_id = v.tid
          FROM erp_comprobantes c,
               unnest(CAST(:emp AS integer[]), CAST(:txt AS text[]),
                      CAST(:tid AS integer[])) AS v(emp, txt, tid)
         WHERE l.comprobante_id = c.id
           AND c.empresa_id = v.emp
           AND l.tercero = v.txt
           AND l.tercero_id IS NULL
    """), {"emp": [c[0] for c in cambios], "txt": [c[1] for c in cambios],
           "tid": [c[2] for c in cambios]})
    return res.rowcount or 0


async def resolver_lineas(db: AsyncSession) -> Dict[str, int]:
    """Asocia las líneas antiguas a su tercero. Idempotente; no hace commit.

    Solo mira las líneas sin `tercero_id` y con texto, así que después de la
    primera pasada solo quedan las ambiguas y un segundo arranque no cambia nada.
    """
    from app.core import erp_motor   # import diferido: erp_motor importa este módulo

    pendientes = (await db.execute(text("""
        SELECT DISTINCT c.empresa_id, l.tercero
          FROM erp_comprobante_lineas l
          JOIN erp_comprobantes c ON c.id = l.comprobante_id
         WHERE l.tercero_id IS NULL
           AND c.empresa_id IS NOT NULL
           AND coalesce(trim(l.tercero), '') <> ''
    """))).all()

    resultado = {"ID": 0, "IDENTIFICACION": 0, "RAZON_SOCIAL": 0}
    por_empresa: Dict[int, List[str]] = defaultdict(list)
    for empresa_id, texto in pendientes:
        por_empresa[empresa_id].append(texto)

    for empresa_id, textos in por_empresa.items():
        indice = await indice_de(db, empresa_id)
        cambios: Dict[str, List[Tuple[int, str, int]]] = defaultdict(list)
        for texto in textos:
            tid, paso = indice.resolver(texto)
            if tid is not None:
                cambios[paso].append((empresa_id, texto, tid))
        for paso, lista in cambios.items():
            resultado[paso] += await _aplicar(db, lista)
        # La asociación por razón social es la menos segura: queda constancia de
        # qué texto se asoció a qué tercero, por si hay que deshacerla.
        if cambios:
            await erp_motor.auditar(
                db, empresa_id=empresa_id, entidad="comprobante_linea", entidad_id=0,
                accion="MIGRACION_TERCERO", usuario=USUARIO_MIGRACION,
                despues={paso: [{"texto": t, "tercero_id": tid} for _, t, tid in lista]
                         for paso, lista in cambios.items()})
    return resultado


async def pendientes(db: AsyncSession, empresa_id: int) -> List[dict]:
    """Los textos de tercero que siguen sin asociar, con su peso contable."""
    filas = (await db.execute(text("""
        SELECT l.tercero, count(*) AS lineas,
               coalesce(sum(l.debito), 0) AS debito,
               coalesce(sum(l.credito), 0) AS credito
          FROM erp_comprobante_lineas l
          JOIN erp_comprobantes c ON c.id = l.comprobante_id
         WHERE c.empresa_id = :e
           AND l.tercero_id IS NULL
           AND coalesce(trim(l.tercero), '') <> ''
         GROUP BY l.tercero
         ORDER BY count(*) DESC, l.tercero
    """), {"e": empresa_id})).all()
    return [{"texto": f.tercero, "lineas": f.lineas, "debito": float(f.debito),
             "credito": float(f.credito)} for f in filas]


async def asociar_texto(db: AsyncSession, *, empresa_id: int, texto: str,
                        tercero_id: int, usuario: str) -> int:
    """Asocia todas las líneas con ese texto exacto al tercero. No hace commit."""
    from app.core import erp_motor

    tercero = await db.get(ERPTercero, tercero_id)
    if tercero is None or tercero.empresa_id != empresa_id:
        raise erp_motor.ErrorContable(
            "Ese tercero no existe en la empresa.", {"tercero_id": tercero_id})
    n = await _aplicar(db, [(empresa_id, texto, tercero_id)])
    await erp_motor.auditar(
        db, empresa_id=empresa_id, entidad="comprobante_linea", entidad_id=0,
        accion="ASOCIAR_TERCERO", usuario=usuario,
        antes={"texto": texto}, despues={"tercero_id": tercero_id, "lineas": n})
    return n
