"""
Las recepciones de bodega vistas desde la factura de compra del ERP.

Implementa `erp_compras.ProveedorRecepciones`. Se registra al arrancar solo si
el módulo de bodega está cargado (`main.lifespan`): así el ERP no importa nada
del WMS y, con `MODULOS_SERVIDOR=erp`, el tipo de línea RECEPCION no existe.
"""
from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


class RecepcionesWMS:
    async def _recepcion(self, db: AsyncSession, recepcion_id: int):
        from app.infrastructure.models.wms import WMSRecepcion
        return (await db.execute(select(WMSRecepcion).where(WMSRecepcion.id == recepcion_id)
                                 .with_for_update())).scalar_one_or_none()

    async def valor_por_facturar(self, db: AsyncSession, recepcion_id: int,
                                 factura_id: Optional[int] = None) -> Decimal:
        from app.core import wms_contable
        rec = await self._recepcion(db, recepcion_id)
        if rec is None or rec.estado != "COMPLETA":
            raise ValueError("La recepción no existe o no está completa.")
        if rec.factura_proveedor_id and rec.factura_proveedor_id != factura_id:
            raise ValueError(f"La recepción {rec.numero_recepcion} ya tiene su factura de proveedor.")
        return Decimal(str(await wms_contable.valor_por_facturar(db, rec)))

    async def vincular(self, db: AsyncSession, recepcion_id: int, factura_id: int) -> None:
        rec = await self._recepcion(db, recepcion_id)
        if rec is not None:
            rec.factura_proveedor_id = factura_id

    async def desvincular(self, db: AsyncSession, recepcion_id: int) -> None:
        rec = await self._recepcion(db, recepcion_id)
        if rec is not None:
            rec.factura_proveedor_id = None


def registrar() -> None:
    from app.core import erp_compras
    erp_compras.registrar_proveedor_recepciones(RecepcionesWMS())
