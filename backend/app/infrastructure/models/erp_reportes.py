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


# ─── Formularios 300 y 350 ────────────────────────────────────────────────────

FORMULARIOS = ("300", "350")
TIPOS_RENGLON = ("BASE", "VALOR", "FORMULA")


class ERPFormularioRenglon(Base, TimestampMixin):
    """Un renglón (casilla) del formulario prescrito de un año.

    `origen` es una lista de fuentes que se suman, cada una con su signo:
    `{"tipo": "impuesto"|"retencion"|"cuenta", "id": …, "prefijo": …,
    "persona": "JURIDICA"|"NATURAL"|null, "devoluciones": "excluir"|"solo"|null,
    "signo": 1|-1}`. Un renglón BASE suma la base gravable de esas líneas; uno
    VALOR, el impuesto o la retención. `formula` (tipo FORMULA) es una expresión
    sobre otros renglones: `r58 + r59 - r80`, con `max0(…)` para los «si el
    resultado es menor a cero escriba 0» del formulario.
    """
    __tablename__ = "erp_formulario_renglones"
    __table_args__ = (
        sa.UniqueConstraint("empresa_id", "formulario", "anio", "renglon",
                            name="uq_erp_formulario_renglon"),
    )

    id = sa.Column(sa.Integer, primary_key=True, index=True)
    empresa_id = sa.Column(sa.Integer, sa.ForeignKey("erp_empresas.id"), nullable=False, index=True)
    formulario = sa.Column(sa.String(5), nullable=False)          # FORMULARIOS
    anio = sa.Column(sa.Integer, nullable=False)
    renglon = sa.Column(sa.Integer, nullable=False)
    seccion = sa.Column(sa.String(120), nullable=True)
    descripcion = sa.Column(sa.String(300), nullable=False)
    tipo = sa.Column(sa.String(10), nullable=False)               # TIPOS_RENGLON
    origen = sa.Column(sa.JSON, nullable=False, default=list)
    formula = sa.Column(sa.String(500), nullable=True)


class ERPFormularioBorrador(Base, TimestampMixin):
    """Instantánea de un borrador calculado, para compararlo con lo que se
    presentó o con un recálculo posterior. No es la declaración."""
    __tablename__ = "erp_formulario_borradores"

    id = sa.Column(sa.Integer, primary_key=True, index=True)
    empresa_id = sa.Column(sa.Integer, sa.ForeignKey("erp_empresas.id"), nullable=False, index=True)
    formulario = sa.Column(sa.String(5), nullable=False)
    anio = sa.Column(sa.Integer, nullable=False)
    periodo = sa.Column(sa.Integer, nullable=False)
    desde = sa.Column(sa.Date, nullable=False)
    hasta = sa.Column(sa.Date, nullable=False)
    valores = sa.Column(sa.JSON, nullable=False)                  # {"58": 9120000, …} redondeados
    usuario = sa.Column(sa.String(200), nullable=True)
    nota = sa.Column(sa.String(300), nullable=True)
