"""
Comprobantes de egreso: el dinero que sale de la empresa (Gastos · Pagos).

Espejo de los recibos de caja. El egreso es el documento; cada factura de
proveedor que paga es un `ERPPago` con `egreso_id` (origen EGRESO). Así la
factura sigue leyendo sus pagos para su saldo sin saber de egresos. Un anticipo
a proveedor es un egreso cuyo dinero no se aplicó a ninguna factura: se aplica
después, y cada aplicación es también un `ERPPago` (origen ANTICIPO) que apunta
al egreso del anticipo.

`tipo_egreso` y `estado` van en texto y no como enum nativo de PostgreSQL:
agregar un valor a un enum nativo exige `ALTER TYPE` en cada esquema.
"""
import sqlalchemy as sa

from app.core.database import Base
from app.infrastructure.models.base import TimestampMixin

TIPOS_EGRESO = ("PAGO_FACTURA", "ANTICIPO", "CUENTAS")
ESTADOS_EGRESO = ("APLICADO", "POR_APLICAR", "ANULADO")


class ERPComprobanteEgreso(Base, TimestampMixin):
    __tablename__ = "erp_comprobantes_egreso"
    __table_args__ = (
        sa.UniqueConstraint("empresa_id", "numero", name="uq_erp_egreso_numero"),
        sa.Index("ix_erp_egresos_empresa_fecha", "empresa_id", "fecha"),
        sa.Index("ix_erp_egresos_tercero_estado", "tercero_id", "estado"),
    )

    id = sa.Column(sa.Integer, primary_key=True, index=True)
    empresa_id = sa.Column(sa.Integer, sa.ForeignKey("erp_empresas.id"), nullable=False)
    numero = sa.Column(sa.String(50), nullable=False)
    tipo_egreso = sa.Column(sa.String(20), nullable=False)
    # Obligatorio para los egresos nuevos (lo exige el servicio); nulo solo en
    # los históricos cuya factura no tenía tercero ni coincide por NIT.
    tercero_id = sa.Column(sa.Integer, sa.ForeignKey("erp_terceros.id"), nullable=True)
    proveedor_nombre = sa.Column(sa.String(300), nullable=False, default="")
    proveedor_nit = sa.Column(sa.String(50))
    cuenta_bancaria_id = sa.Column(sa.Integer, sa.ForeignKey("erp_cuentas_bancarias.id"))
    fecha = sa.Column(sa.Date, nullable=False)
    forma_pago = sa.Column(sa.String(100))
    medio_pago = sa.Column(sa.String(100))
    moneda = sa.Column(sa.String(10), nullable=False, default="COP")
    centro_costo_id = sa.Column(sa.Integer, sa.ForeignKey("erp_centros_costo.id"))
    valor_bruto = sa.Column(sa.Numeric(18, 2), nullable=False, default=0)
    # Solo las que se descuentan al proveedor. Las asumidas van aparte: no
    # bajan lo que se le paga.
    total_retenciones = sa.Column(sa.Numeric(18, 2), nullable=False, default=0)
    total_asumidas = sa.Column(sa.Numeric(18, 2), nullable=False, default=0)
    valor_neto = sa.Column(sa.Numeric(18, 2), nullable=False, default=0)
    # Lo que queda del anticipo por aplicar a facturas. Cero en los demás tipos.
    saldo_por_aplicar = sa.Column(sa.Numeric(18, 2), nullable=False, default=0)
    estado = sa.Column(sa.String(20), nullable=False, default="APLICADO")
    notas_adicionales = sa.Column(sa.Text)       # se imprimen en el PDF
    referencia = sa.Column(sa.String(200))
    comprobante_id = sa.Column(sa.Integer, sa.ForeignKey("erp_comprobantes.id"))
    movimiento_bancario_id = sa.Column(sa.Integer, sa.ForeignKey("erp_movimientos_bancarios.id"))
    creado_por = sa.Column(sa.String(200))
    anulado_motivo = sa.Column(sa.Text)
    anulado_por = sa.Column(sa.String(200))
    anulado_en = sa.Column(sa.DateTime(timezone=True))
    # Egreso armado al arrancar a partir de un pago anterior a este submódulo.
    historico = sa.Column(sa.Boolean, nullable=False, default=False)


class ERPEgresoLinea(Base):
    """Una línea de «Pago a cuentas contables»: la cuenta del débito la elige
    quien registra, con su IVA descontable opcional."""
    __tablename__ = "erp_egreso_lineas"

    id = sa.Column(sa.Integer, primary_key=True)
    egreso_id = sa.Column(sa.Integer, sa.ForeignKey("erp_comprobantes_egreso.id", ondelete="CASCADE"),
                          nullable=False, index=True)
    cuenta_id = sa.Column(sa.Integer, sa.ForeignKey("erp_plan_cuentas.id"), nullable=False)
    descripcion = sa.Column(sa.String(300))
    cantidad = sa.Column(sa.Numeric(18, 4), nullable=False, default=1)
    valor_unitario = sa.Column(sa.Numeric(18, 2), nullable=False, default=0)
    impuesto_id = sa.Column(sa.Integer, sa.ForeignKey("erp_tipos_impuesto.id"))
    valor_impuesto = sa.Column(sa.Numeric(18, 2), nullable=False, default=0)
    subtotal = sa.Column(sa.Numeric(18, 2), nullable=False, default=0)   # cantidad × valor
    centro_costo_id = sa.Column(sa.Integer, sa.ForeignKey("erp_centros_costo.id"))


class ERPEgresoRetencion(Base):
    """Retención que practica la empresa en un anticipo o un pago a cuentas."""
    __tablename__ = "erp_egreso_retenciones"

    id = sa.Column(sa.Integer, primary_key=True)
    egreso_id = sa.Column(sa.Integer, sa.ForeignKey("erp_comprobantes_egreso.id", ondelete="CASCADE"),
                          nullable=False, index=True)
    tipo = sa.Column(sa.String(20), nullable=False)      # RETEFUENTE, RETEIVA, RETEICA
    concepto = sa.Column(sa.String(150))
    base = sa.Column(sa.Numeric(18, 2), nullable=False, default=0)
    porcentaje = sa.Column(sa.Numeric(8, 4), nullable=False, default=0)
    valor = sa.Column(sa.Numeric(18, 2), nullable=False)
    # El porcentaje o el valor no son los que sugirió la configuración fiscal.
    editada = sa.Column(sa.Boolean, nullable=False, default=False)
    # La paga la empresa como gasto y no se descuenta al proveedor.
    asumida = sa.Column(sa.Boolean, nullable=False, default=False)


class ERPEgresoComentario(Base, TimestampMixin):
    """Comentarios internos: nunca salen en el PDF."""
    __tablename__ = "erp_egreso_comentarios"

    id = sa.Column(sa.Integer, primary_key=True)
    egreso_id = sa.Column(sa.Integer, sa.ForeignKey("erp_comprobantes_egreso.id", ondelete="CASCADE"),
                          nullable=False, index=True)
    usuario = sa.Column(sa.String(200))
    texto = sa.Column(sa.Text, nullable=False)
