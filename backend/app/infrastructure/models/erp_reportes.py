"""
Configuración de los reportes financieros.

`ERPFlujoConcepto`: la estructura del estado de flujo de efectivo por el método
indirecto. Cada concepto agrupa cuentas por prefijo; una cuenta cae en el
concepto con el prefijo más largo que la contenga.
"""
import sqlalchemy as sa

from app.core.database import Base
from app.infrastructure.models.base import TimestampMixin

SECCIONES_FLUJO = ("AJUSTE", "CAPITAL_TRABAJO", "INVERSION", "FINANCIACION")


class ERPFlujoConcepto(Base, TimestampMixin):
    __tablename__ = "erp_flujo_conceptos"

    id = sa.Column(sa.Integer, primary_key=True, index=True)
    empresa_id = sa.Column(sa.Integer, sa.ForeignKey("erp_empresas.id"), nullable=False, index=True)
    seccion = sa.Column(sa.String(20), nullable=False)       # SECCIONES_FLUJO
    nombre = sa.Column(sa.String(150), nullable=False)
    orden = sa.Column(sa.Integer, nullable=False, default=0)
    prefijos = sa.Column(sa.JSON, nullable=False, default=list)
    activo = sa.Column(sa.Boolean, nullable=False, default=True, server_default=sa.true())
