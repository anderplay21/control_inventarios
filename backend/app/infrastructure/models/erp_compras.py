"""
Compras del ERP (Gastos · Facturas de compra y Documento soporte).

La factura de compra sigue siendo `ERPFacturaProveedor` (encabezado, saldo y
pagos); estas tablas le agregan el detalle:

  * líneas a cuenta contable, a inventario o a una recepción de bodega;
  * retenciones separadas por tipo y concepto (antes era un solo total);
  * notas crédito y débito del proveedor, y la nota de ajuste del documento
    soporte, con sus líneas y retenciones;
  * el mapeo que aprende qué cuenta usar para cada ítem de cada proveedor al
    importar XML;
  * los adjuntos (el XML original).

`tipo_linea`, `tipo` y `estado` van en texto y no como enum nativo: agregar un
valor a un enum nativo exige `ALTER TYPE` en cada esquema.
"""
import sqlalchemy as sa

from app.core.database import Base
from app.infrastructure.models.base import TimestampMixin

TIPOS_LINEA = ("CUENTA", "INVENTARIO", "RECEPCION")
TIPOS_NOTA = ("CREDITO", "DEBITO", "AJUSTE_DS")
CONCEPTOS_NOTA = ("DEVOLUCION", "DESCUENTO", "AJUSTE_PRECIO", "OTRO")


class ERPLineaFacturaProveedor(Base):
    __tablename__ = "erp_lineas_factura_proveedor"

    id = sa.Column(sa.Integer, primary_key=True)
    factura_id = sa.Column(sa.Integer, sa.ForeignKey("erp_facturas_proveedor.id", ondelete="CASCADE"),
                           nullable=False, index=True)
    tipo_linea = sa.Column(sa.String(20), nullable=False, default="CUENTA")
    # Obligatoria en CUENTA; en INVENTARIO, vacía toma la regla `inventario`;
    # en RECEPCION es la cuenta de la diferencia de precio (vacía: regla `gasto`).
    cuenta_id = sa.Column(sa.Integer, sa.ForeignKey("erp_plan_cuentas.id"))
    referencia = sa.Column(sa.String(100))
    item_id = sa.Column(sa.Integer)              # sin FK, como en ventas: no hay catálogo de ítems
    bodega = sa.Column(sa.String(100))
    recepcion_ref = sa.Column(sa.Integer)        # id de la recepción de bodega, sin FK
    descripcion = sa.Column(sa.String(500), nullable=False, default="")
    cantidad = sa.Column(sa.Numeric(18, 4), nullable=False, default=1)
    precio_unitario = sa.Column(sa.Numeric(18, 2), nullable=False, default=0)
    descuento_pct = sa.Column(sa.Numeric(5, 2), nullable=False, default=0)
    impuesto_id = sa.Column(sa.Integer, sa.ForeignKey("erp_tipos_impuesto.id"))
    subtotal = sa.Column(sa.Numeric(18, 2), nullable=False, default=0)
    valor_impuesto = sa.Column(sa.Numeric(18, 2), nullable=False, default=0)
    total = sa.Column(sa.Numeric(18, 2), nullable=False, default=0)
    concepto_retencion = sa.Column(sa.String(150))
    centro_costo_id = sa.Column(sa.Integer, sa.ForeignKey("erp_centros_costo.id"))
    orden_compra_linea_id = sa.Column(sa.Integer, sa.ForeignKey("erp_lineas_oc.id"))


class ERPRetencionFacturaProveedor(Base):
    """Retención que practica la empresa sobre una factura de compra."""
    __tablename__ = "erp_retenciones_factura_proveedor"

    id = sa.Column(sa.Integer, primary_key=True)
    factura_id = sa.Column(sa.Integer, sa.ForeignKey("erp_facturas_proveedor.id", ondelete="CASCADE"),
                           nullable=False, index=True)
    tipo = sa.Column(sa.String(20), nullable=False)      # RETEFUENTE, RETEIVA, RETEICA
    concepto = sa.Column(sa.String(150))
    base = sa.Column(sa.Numeric(18, 2), nullable=False, default=0)
    porcentaje = sa.Column(sa.Numeric(8, 4), nullable=False, default=0)
    valor = sa.Column(sa.Numeric(18, 2), nullable=False)
    editada = sa.Column(sa.Boolean, nullable=False, default=False)
    asumida = sa.Column(sa.Boolean, nullable=False, default=False)


class ERPNotaCompra(Base, TimestampMixin):
    """Nota crédito o débito del proveedor sobre una factura de compra, o nota
    de ajuste (AJUSTE_DS) que la empresa emite sobre su documento soporte."""
    __tablename__ = "erp_notas_compra"
    __table_args__ = (sa.Index("ix_erp_notas_compra_factura", "factura_id", "estado"),)

    id = sa.Column(sa.Integer, primary_key=True, index=True)
    empresa_id = sa.Column(sa.Integer, sa.ForeignKey("erp_empresas.id"), nullable=False)
    tipo = sa.Column(sa.String(20), nullable=False)
    factura_id = sa.Column(sa.Integer, sa.ForeignKey("erp_facturas_proveedor.id"), nullable=False)
    numero_proveedor = sa.Column(sa.String(100))    # el número del proveedor, o el de la resolución (AJUSTE_DS)
    concepto = sa.Column(sa.String(30), nullable=False, default="OTRO")
    motivo = sa.Column(sa.Text)
    fecha = sa.Column(sa.Date, nullable=False)
    subtotal = sa.Column(sa.Numeric(18, 2), nullable=False, default=0)
    total_impuestos = sa.Column(sa.Numeric(18, 2), nullable=False, default=0)
    total_retenciones = sa.Column(sa.Numeric(18, 2), nullable=False, default=0)
    total = sa.Column(sa.Numeric(18, 2), nullable=False, default=0)
    # Lo que la nota mueve en lo que se le debe al proveedor: total − retenciones
    # no asumidas.
    valor_neto = sa.Column(sa.Numeric(18, 2), nullable=False, default=0)
    # Parte del neto que afecta el saldo de la factura. En una nota crédito
    # sobre una factura ya pagada, el resto queda como saldo a favor.
    valor_aplicado = sa.Column(sa.Numeric(18, 2), nullable=False, default=0)
    saldo_a_favor_egreso_id = sa.Column(sa.Integer, sa.ForeignKey("erp_comprobantes_egreso.id"))
    estado = sa.Column(sa.String(20), nullable=False, default="VIGENTE")   # VIGENTE, ANULADA
    comprobante_id = sa.Column(sa.Integer, sa.ForeignKey("erp_comprobantes.id"))
    cufe = sa.Column(sa.String(200))            # CUFE/CUDE de la nota del proveedor, o CUDS del ajuste
    resolucion_id = sa.Column(sa.Integer, sa.ForeignKey("erp_resolucion_facturacion.id"))
    estado_dian = sa.Column(sa.String(30))
    creado_por = sa.Column(sa.String(200))
    anulada_motivo = sa.Column(sa.Text)
    anulada_por = sa.Column(sa.String(200))
    anulada_en = sa.Column(sa.DateTime(timezone=True))


class ERPLineaNotaCompra(Base):
    __tablename__ = "erp_lineas_nota_compra"

    id = sa.Column(sa.Integer, primary_key=True)
    nota_id = sa.Column(sa.Integer, sa.ForeignKey("erp_notas_compra.id", ondelete="CASCADE"),
                        nullable=False, index=True)
    linea_factura_id = sa.Column(sa.Integer, sa.ForeignKey("erp_lineas_factura_proveedor.id"))
    tipo_linea = sa.Column(sa.String(20), nullable=False, default="CUENTA")
    cuenta_id = sa.Column(sa.Integer, sa.ForeignKey("erp_plan_cuentas.id"))
    descripcion = sa.Column(sa.String(500), nullable=False, default="")
    cantidad = sa.Column(sa.Numeric(18, 4), nullable=False, default=1)
    precio_unitario = sa.Column(sa.Numeric(18, 2), nullable=False, default=0)
    descuento_pct = sa.Column(sa.Numeric(5, 2), nullable=False, default=0)
    impuesto_id = sa.Column(sa.Integer, sa.ForeignKey("erp_tipos_impuesto.id"))
    subtotal = sa.Column(sa.Numeric(18, 2), nullable=False, default=0)
    valor_impuesto = sa.Column(sa.Numeric(18, 2), nullable=False, default=0)
    total = sa.Column(sa.Numeric(18, 2), nullable=False, default=0)
    centro_costo_id = sa.Column(sa.Integer, sa.ForeignKey("erp_centros_costo.id"))


class ERPRetencionNotaCompra(Base):
    __tablename__ = "erp_retenciones_nota_compra"

    id = sa.Column(sa.Integer, primary_key=True)
    nota_id = sa.Column(sa.Integer, sa.ForeignKey("erp_notas_compra.id", ondelete="CASCADE"),
                        nullable=False, index=True)
    tipo = sa.Column(sa.String(20), nullable=False)
    concepto = sa.Column(sa.String(150))
    base = sa.Column(sa.Numeric(18, 2), nullable=False, default=0)
    porcentaje = sa.Column(sa.Numeric(8, 4), nullable=False, default=0)
    valor = sa.Column(sa.Numeric(18, 2), nullable=False)
    asumida = sa.Column(sa.Boolean, nullable=False, default=False)


class ERPComprasMapeo(Base, TimestampMixin):
    """Qué cuenta y centro de costo se eligió la última vez para un ítem (por
    su código o su descripción normalizada) de un proveedor, al importar XML."""
    __tablename__ = "erp_compras_mapeo"
    __table_args__ = (sa.UniqueConstraint("empresa_id", "tercero_id", "clave", name="uq_erp_compras_mapeo"),)

    id = sa.Column(sa.Integer, primary_key=True)
    empresa_id = sa.Column(sa.Integer, sa.ForeignKey("erp_empresas.id"), nullable=False)
    tercero_id = sa.Column(sa.Integer, sa.ForeignKey("erp_terceros.id"), nullable=False)
    clave = sa.Column(sa.String(300), nullable=False)
    tipo_linea = sa.Column(sa.String(20), nullable=False, default="CUENTA")
    cuenta_id = sa.Column(sa.Integer, sa.ForeignKey("erp_plan_cuentas.id"))
    centro_costo_id = sa.Column(sa.Integer, sa.ForeignKey("erp_centros_costo.id"))


class ERPFacturaProveedorAdjunto(Base, TimestampMixin):
    """Archivo de una factura de compra: el XML importado u otro soporte."""
    __tablename__ = "erp_factura_proveedor_adjunto"

    id = sa.Column(sa.Integer, primary_key=True)
    factura_id = sa.Column(sa.Integer, sa.ForeignKey("erp_facturas_proveedor.id", ondelete="CASCADE"),
                           nullable=False, index=True)
    nombre = sa.Column(sa.String(255), nullable=False)
    ruta = sa.Column(sa.String(500), nullable=False)
    tipo_mime = sa.Column(sa.String(100))
    tamano = sa.Column(sa.Integer)
    subido_por = sa.Column(sa.String(200))
