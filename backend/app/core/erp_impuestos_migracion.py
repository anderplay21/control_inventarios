"""
Migración `impuestos_v2`: del catálogo global de impuestos al catálogo por
empresa, y de las retenciones mezcladas en él al catálogo de retenciones.

Antes `erp_tipos_impuesto` no tenía empresa, su código era único global y su
enum mezclaba el IVA con las retenciones. Esta migración, una sola vez por
esquema (`erp_config_general.migracion_impuestos_v2`):

  1. copia cada impuesto sin empresa a cada empresa, con su tarifa original: la
     fila original queda para la primera empresa y las demás reciben copias;
  2. reapunta las líneas de factura de cada empresa a su copia, por código, de
     modo que ninguna factura cambia de tarifa;
  3. lleva las filas de retención (`RETENCION_*`, ICA, timbre) a
     `erp_reglas_impuesto` cuando no hay ya una regla con ese concepto, y las
     desactiva en el catálogo de impuestos;
  4. llena las cuatro cuentas de cada impuesto desde las reglas contables de la
     empresa, y las cuentas practicada y soportada de cada retención.

No borra nada ni toca `porcentaje` ni `impuesto_id` de una línea más allá del
reapunte: el código anterior sigue leyendo lo que leía.
"""
from __future__ import annotations

from datetime import date
from typing import Dict, Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.models.erp import (
    ERPConfigGeneral, ERPEmpresa, ERPFacturaCliente, ERPLineaFacturaCliente,
    ERPTipoImpuesto, TipoImpuestoEnum,
)
from app.infrastructure.models.erp_nucleo import ERPReglaContable, ERPReglaImpuesto

# Tipo antiguo de retención → (impuesto en erp_reglas_impuesto, papel).
RETENCIONES_ANTIGUAS: Dict[str, tuple] = {
    "RETENCION_FUENTE": ("RETEFUENTE", "retefuente"),
    "RETENCION_IVA": ("RETEIVA", "reteiva"),
    "RETENCION_ICA": ("RETEICA", "reteica"),
    "INDUSTRIA_COMERCIO": ("ICA", None),
    "TIMBRE": ("TIMBRE", None),
}

# Papel de la retención en la regla contable de venta (la soportada).
PAPEL_DE_RETENCION = {"RETEFUENTE": "retefuente", "RETEIVA": "reteiva", "RETEICA": "reteica"}


def _valor_tipo(t: ERPTipoImpuesto) -> str:
    return t.tipo.value if hasattr(t.tipo, "value") else str(t.tipo)


async def _regla_contable(db: AsyncSession, empresa_id: int, evento: str,
                          papel: str) -> Optional[int]:
    return (await db.execute(select(ERPReglaContable.cuenta_id).where(
        ERPReglaContable.empresa_id == empresa_id, ERPReglaContable.evento == evento,
        ERPReglaContable.papel == papel, ERPReglaContable.condicion == "",
        ERPReglaContable.activa.is_(True)))).scalar()


async def llenar_cuentas(db: AsyncSession, empresa_id: int) -> None:
    """Las cuentas vacías de los impuestos y retenciones de la empresa, desde
    sus reglas contables. Solo llena lo vacío: lo configurado no se pisa."""
    ventas_iva = await _regla_contable(db, empresa_id, "VENTA_FACTURA", "iva_generado")
    compras_iva = await _regla_contable(db, empresa_id, "COMPRA_FACTURA", "iva_descontable")
    dev_ventas = (await _regla_contable(db, empresa_id, "VENTA_NOTA_CREDITO", "iva_generado")
                  or ventas_iva)
    for t in (await db.execute(select(ERPTipoImpuesto).where(
            ERPTipoImpuesto.empresa_id == empresa_id))).scalars():
        # El INC, el ICUI y el ICL no son IVA: sus cuentas no salen de la regla
        # del IVA. Se configuran en el catálogo (la semilla trae las del INC).
        if (t.tipo_texto or "IVA") != "IVA":
            continue
        t.cuenta_ventas_id = t.cuenta_ventas_id or ventas_iva
        t.cuenta_compras_id = t.cuenta_compras_id or compras_iva
        t.cuenta_dev_ventas_id = t.cuenta_dev_ventas_id or dev_ventas
        t.cuenta_dev_compras_id = t.cuenta_dev_compras_id or t.cuenta_compras_id

    soportadas: Dict[str, Optional[int]] = {}
    for impuesto, papel in PAPEL_DE_RETENCION.items():
        soportadas[impuesto] = await _regla_contable(db, empresa_id, "VENTA_FACTURA", papel)
    for r in (await db.execute(select(ERPReglaImpuesto).where(
            ERPReglaImpuesto.empresa_id == empresa_id,
            ERPReglaImpuesto.impuesto.in_(tuple(PAPEL_DE_RETENCION))))).scalars():
        r.cuenta_practicada_id = r.cuenta_practicada_id or r.cuenta_id
        r.cuenta_soportada_id = r.cuenta_soportada_id or soportadas.get(r.impuesto)


async def _a_retencion(db: AsyncSession, t: ERPTipoImpuesto, empresa_id: int) -> None:
    """Una fila de retención del catálogo antiguo → regla de retención."""
    impuesto, papel = RETENCIONES_ANTIGUAS[_valor_tipo(t)]
    ya = (await db.execute(select(ERPReglaImpuesto.id).where(
        ERPReglaImpuesto.empresa_id == empresa_id, ERPReglaImpuesto.impuesto == impuesto,
        ERPReglaImpuesto.concepto == t.nombre).limit(1))).first()
    if ya:
        return
    creado = getattr(t, "created_at", None)
    db.add(ERPReglaImpuesto(
        empresa_id=empresa_id, impuesto=impuesto, concepto=t.nombre[:120],
        codigo_concepto=t.codigo, tarifa=t.porcentaje or 0,
        base_minima_uvt=0, base_minima_pesos=0,
        vigente_desde=creado.date() if creado else date(date.today().year, 1, 1),
        papel=papel, cuenta_practicada_id=t.cuenta_credito_id or t.cuenta_debito_id,
        cuenta_id=t.cuenta_credito_id or t.cuenta_debito_id,
        excluye_autorretenedor=True, activa=True,
        descripcion=(t.descripcion or f"Migrada del catálogo de impuestos ({t.codigo})")[:300]))


async def migrar(db: AsyncSession) -> bool:
    """Corre la migración una vez por esquema. Devuelve si corrió.

    Sin empresas no corre: no hay a quién asignar los impuestos, y queda para
    el siguiente arranque. No hace commit.
    """
    cfg = await db.get(ERPConfigGeneral, 1)
    if cfg is not None and cfg.migracion_impuestos_v2:
        return False
    empresas = list((await db.execute(select(ERPEmpresa.id).order_by(ERPEmpresa.id))).scalars())
    if not empresas:
        return False

    globales = list((await db.execute(select(ERPTipoImpuesto).where(
        ERPTipoImpuesto.empresa_id.is_(None)).order_by(ERPTipoImpuesto.id))).scalars())
    for t in globales:
        tipo = _valor_tipo(t)
        es_retencion = tipo in RETENCIONES_ANTIGUAS
        t.tipo_texto = t.tipo_texto or ("IVA" if tipo == "IVA" else "OTRO")
        dueno: Optional[int] = None
        for empresa_id in empresas:
            if es_retencion:
                await _a_retencion(db, t, empresa_id)
            # El impuesto de esta empresa: el que ya tenga ese código, la fila
            # original (para la primera que no lo tenga) o una copia nueva.
            copia = (await db.execute(select(ERPTipoImpuesto).where(
                ERPTipoImpuesto.empresa_id == empresa_id, ERPTipoImpuesto.id != t.id,
                ERPTipoImpuesto.codigo == t.codigo))).scalar_one_or_none()
            if copia is None and dueno is None:
                dueno = empresa_id
                t.empresa_id = empresa_id
                continue
            if copia is None:
                copia = ERPTipoImpuesto(
                    empresa_id=empresa_id, nombre=t.nombre, codigo=t.codigo, tipo=t.tipo,
                    tipo_texto=t.tipo_texto, porcentaje=t.porcentaje, pais=t.pais,
                    descontable=t.descontable if t.descontable is not None else True,
                    cuenta_debito_id=t.cuenta_debito_id, cuenta_credito_id=t.cuenta_credito_id,
                    descripcion=t.descripcion, activo=t.activo and not es_retencion)
                db.add(copia)
                await db.flush()
            await db.execute(update(ERPLineaFacturaCliente).where(
                ERPLineaFacturaCliente.impuesto_id == t.id,
                ERPLineaFacturaCliente.factura_id.in_(select(ERPFacturaCliente.id).where(
                    ERPFacturaCliente.empresa_id == empresa_id))).values(impuesto_id=copia.id))
        # Sin dueño (todas tenían ya ese código), la fila queda sin empresa y
        # solo la siguen leyendo las facturas sin empresa que apunten a ella.
        if es_retencion or dueno is None:
            t.activo = False
    await db.flush()

    for empresa_id in empresas:
        await llenar_cuentas(db, empresa_id)

    if cfg is None:
        cfg = ERPConfigGeneral(id=1)
        db.add(cfg)
    cfg.migracion_impuestos_v2 = True
    await db.flush()
    return True
