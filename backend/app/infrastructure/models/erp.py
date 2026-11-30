"""
ERP — Enterprise Resource Planning
Núcleo financiero, administrativo, tributario y contable corporativo.
"""
import enum
from sqlalchemy import (
    Column, Integer, String, Boolean, Float, Date, DateTime,
    Text, ForeignKey, Enum, Numeric, Index, UniqueConstraint
)
from sqlalchemy.orm import relationship
from app.core.database import Base
from app.infrastructure.models.base import TimestampMixin, SoftDeleteMixin


# ── Enums ─────────────────────────────────────────────────────────────────────

class TipoCuenta(str, enum.Enum):
    ACTIVO = "ACTIVO"
    PASIVO = "PASIVO"
    PATRIMONIO = "PATRIMONIO"
    INGRESO = "INGRESO"
    EGRESO = "EGRESO"
    ORDEN = "ORDEN"

class NaturalezaCuenta(str, enum.Enum):
    DEBITO = "DEBITO"
    CREDITO = "CREDITO"

class EstadoComprobante(str, enum.Enum):
    BORRADOR = "BORRADOR"
    CONTABILIZADO = "CONTABILIZADO"
    ANULADO = "ANULADO"

class TipoComprobante(str, enum.Enum):
    DIARIO = "DIARIO"
    INGRESO = "INGRESO"
    EGRESO = "EGRESO"
    AJUSTE = "AJUSTE"
    APERTURA = "APERTURA"
    CIERRE = "CIERRE"
    TRASLADO = "TRASLADO"

class TipoCuentaBancaria(str, enum.Enum):
    CORRIENTE = "CORRIENTE"
    AHORROS = "AHORROS"
    FIDUCIA = "FIDUCIA"
    CDT = "CDT"

class EstadoFactura(str, enum.Enum):
    BORRADOR = "BORRADOR"
    EMITIDA = "EMITIDA"
    PARCIALMENTE_PAGADA = "PARCIALMENTE_PAGADA"
    PAGADA = "PAGADA"
    VENCIDA = "VENCIDA"
    ANULADA = "ANULADA"
    # «Cerrar sin pago»: el saldo se dio por perdido con un asiento de castigo.
    # En bases existentes el valor se agrega con ALTER TYPE (main._migrar_esquema).
    CASTIGADA = "CASTIGADA"

class TipoImpuestoEnum(str, enum.Enum):
    IVA = "IVA"
    RETENCION_FUENTE = "RETENCION_FUENTE"
    RETENCION_IVA = "RETENCION_IVA"
    RETENCION_ICA = "RETENCION_ICA"
    INDUSTRIA_COMERCIO = "INDUSTRIA_COMERCIO"
    TIMBRE = "TIMBRE"
    OTRO = "OTRO"

class TipoPresupuesto(str, enum.Enum):
    OPERATIVO = "OPERATIVO"
    FINANCIERO = "FINANCIERO"
    COMERCIAL = "COMERCIAL"
    INVERSION = "INVERSION"
    CAPITAL = "CAPITAL"

class EstadoPresupuesto(str, enum.Enum):
    BORRADOR = "BORRADOR"
    EN_REVISION = "EN_REVISION"
    APROBADO = "APROBADO"
    CERRADO = "CERRADO"

class MetodoDepreciacion(str, enum.Enum):
    LINEA_RECTA = "LINEA_RECTA"
    SALDO_DECRECIENTE = "SALDO_DECRECIENTE"
    UNIDADES_PRODUCCION = "UNIDADES_PRODUCCION"
    SUM_DIGITOS = "SUM_DIGITOS"

class EstadoActivoFijo(str, enum.Enum):
    EN_USO = "EN_USO"
    EN_MANTENIMIENTO = "EN_MANTENIMIENTO"
    DADO_BAJA = "DADO_BAJA"
    VENDIDO = "VENDIDO"
    REVALORIZADO = "REVALORIZADO"

class EstadoOC(str, enum.Enum):
    BORRADOR = "BORRADOR"
    APROBADA = "APROBADA"
    PARCIALMENTE_RECIBIDA = "PARCIALMENTE_RECIBIDA"
    RECIBIDA = "RECIBIDA"
    ANULADA = "ANULADA"

class EstadoRequisicion(str, enum.Enum):
    PENDIENTE = "PENDIENTE"
    APROBADA = "APROBADA"
    EN_COTIZACION = "EN_COTIZACION"
    CON_OC = "CON_OC"
    RECHAZADA = "RECHAZADA"

class EstadoPago(str, enum.Enum):
    PROGRAMADO = "PROGRAMADO"
    PROCESADO = "PROCESADO"
    FALLIDO = "FALLIDO"
    ANULADO = "ANULADO"

class TipoPago(str, enum.Enum):
    COBRO = "COBRO"
    PAGO = "PAGO"

class EstadoProyecto(str, enum.Enum):
    PLANEACION = "PLANEACION"
    EN_EJECUCION = "EN_EJECUCION"
    PAUSADO = "PAUSADO"
    COMPLETADO = "COMPLETADO"
    CANCELADO = "CANCELADO"

class TipoMovimientoBancario(str, enum.Enum):
    CREDITO = "CREDITO"
    DEBITO = "DEBITO"

class TipoCentroCosto(str, enum.Enum):
    OPERATIVO = "OPERATIVO"
    ADMINISTRATIVO = "ADMINISTRATIVO"
    COMERCIAL = "COMERCIAL"
    FINANCIERO = "FINANCIERO"
    PROYECTO = "PROYECTO"


# ── 1. CONSOLIDACIÓN MULTIEMPRESA ─────────────────────────────────────────────

class ERPEmpresa(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "erp_empresas"

    id              = Column(Integer, primary_key=True, index=True)
    nit             = Column(String(30), unique=True, nullable=False, index=True)
    razon_social    = Column(String(300), nullable=False)
    nombre_comercial= Column(String(300), nullable=True)
    pais            = Column(String(100), nullable=False, default="Colombia")
    ciudad          = Column(String(100), nullable=True)
    direccion       = Column(String(300), nullable=True)
    telefono        = Column(String(50), nullable=True)
    email           = Column(String(200), nullable=True)
    moneda_base     = Column(String(10), nullable=False, default="COP")
    sector          = Column(String(100), nullable=True)
    regimen_fiscal  = Column(String(100), nullable=True)
    es_holding      = Column(Boolean, default=False)
    holding_id      = Column(Integer, ForeignKey("erp_empresas.id"), nullable=True)
    norma_contable  = Column(String(50), default="IFRS")
    logo_url        = Column(String(500), nullable=True)
    observaciones   = Column(Text, nullable=True)
    # Desde qué fecha el motor usa las cuentas propias del ítem y del tercero
    # antes que la parametrización general. Vacío = solo la parametrización.
    jerarquia_cuentas_desde = Column(Date, nullable=True)
    # La empresa es agente de retención de IVA o de ICA: solo así la factura
    # de compra sugiere ReteIVA y ReteICA (siempre se pueden agregar a mano).
    agente_reteiva  = Column(Boolean, nullable=False, default=False, server_default="false")
    agente_reteica  = Column(Boolean, nullable=False, default=False, server_default="false")
    # Periodicidad de la declaración de IVA (casilla 24 del 300): BIMESTRAL, CUATRIMESTRAL o ANUAL.
    periodicidad_iva = Column(String(15), nullable=False, default="BIMESTRAL", server_default="BIMESTRAL")

    filiales = relationship("ERPEmpresa", foreign_keys=[holding_id])


# ── 2. PLAN DE CUENTAS ────────────────────────────────────────────────────────

class ERPPlanCuenta(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "erp_plan_cuentas"

    id              = Column(Integer, primary_key=True, index=True)
    empresa_id      = Column(Integer, ForeignKey("erp_empresas.id"), nullable=True)
    codigo          = Column(String(20), nullable=False, index=True)
    nombre          = Column(String(300), nullable=False)
    tipo            = Column(Enum(TipoCuenta), nullable=False)
    naturaleza      = Column(Enum(NaturalezaCuenta), nullable=False)
    nivel           = Column(Integer, nullable=False, default=1)
    cuenta_padre_id = Column(Integer, ForeignKey("erp_plan_cuentas.id"), nullable=True)
    es_auxiliar     = Column(Boolean, default=False)
    acepta_movimientos = Column(Boolean, default=True)
    # Toda línea en esta cuenta debe llevar tercero: cartera, proveedores,
    # anticipos, retenciones. Sin tercero ahí no hay exógena ni certificados.
    exige_tercero   = Column(Boolean, nullable=False, default=False, server_default="false")
    norma           = Column(String(50), default="IFRS")
    descripcion     = Column(Text, nullable=True)

    cuenta_padre    = relationship("ERPPlanCuenta", remote_side=[id])
    lineas          = relationship("ERPComprobanteLinea", back_populates="cuenta")

    __table_args__ = (UniqueConstraint("codigo", "empresa_id", name="uq_cuenta_empresa"),)


# ── 3. CENTROS DE COSTO / BENEFICIO ───────────────────────────────────────────

class ERPCentroCosto(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "erp_centros_costo"

    id              = Column(Integer, primary_key=True, index=True)
    empresa_id      = Column(Integer, ForeignKey("erp_empresas.id"), nullable=True)
    codigo          = Column(String(20), nullable=False, unique=True, index=True)
    nombre          = Column(String(200), nullable=False)
    tipo            = Column(Enum(TipoCentroCosto), nullable=False, default=TipoCentroCosto.OPERATIVO)
    responsable     = Column(String(200), nullable=True)
    presupuesto_anual = Column(Numeric(18, 2), nullable=True)
    padre_id        = Column(Integer, ForeignKey("erp_centros_costo.id"), nullable=True)
    descripcion     = Column(Text, nullable=True)

    padre           = relationship("ERPCentroCosto", remote_side=[id])


# ── 4. COMPROBANTES CONTABLES ─────────────────────────────────────────────────

class ERPComprobante(Base, TimestampMixin):
    __tablename__ = "erp_comprobantes"

    id              = Column(Integer, primary_key=True, index=True)
    empresa_id      = Column(Integer, ForeignKey("erp_empresas.id"), nullable=True)
    numero          = Column(String(50), nullable=False, index=True)
    tipo            = Column(Enum(TipoComprobante), nullable=False)
    # El tipo del catálogo (erp_tipos_comprobante) y la numeración con que se
    # numeró. `tipo` (enum) queda deprecado: se sigue llenando con el tipo base.
    tipo_comprobante_id = Column(Integer, ForeignKey("erp_tipos_comprobante.id"), nullable=True)
    numeracion_id   = Column(Integer, ForeignKey("erp_numeraciones_contables.id"), nullable=True)
    fecha           = Column(Date, nullable=False)
    concepto        = Column(String(500), nullable=False)
    estado          = Column(Enum(EstadoComprobante), nullable=False, default=EstadoComprobante.BORRADOR)
    total_debito    = Column(Numeric(18, 2), nullable=False, default=0)
    total_credito   = Column(Numeric(18, 2), nullable=False, default=0)
    referencia      = Column(String(200), nullable=True)
    periodo         = Column(String(7), nullable=True)  # YYYY-MM
    creado_por      = Column(String(200), nullable=True)
    contabilizado_por = Column(String(200), nullable=True)
    # Con zona, como `created_at` de esta misma tabla. Sin zona convivían dos
    # significados en la misma columna —un sitio escribía hora local y otro
    # UTC— y no había forma de saber cuál era cuál mirando el dato.
    contabilizado_en  = Column(DateTime(timezone=True), nullable=True)
    observaciones   = Column(Text, nullable=True)
    # El evento del motor que lo produjo (VENTA_FACTURA, SALDOS_INICIALES…).
    # Vacío en los manuales y en los anteriores a este campo.
    evento          = Column(String(60), nullable=True)

    lineas          = relationship("ERPComprobanteLinea", back_populates="comprobante", cascade="all, delete-orphan")

    __table_args__ = (UniqueConstraint("numero", "empresa_id", "tipo", name="uq_comprobante"),)


class ERPComprobanteLinea(Base):
    __tablename__ = "erp_comprobante_lineas"

    id              = Column(Integer, primary_key=True, index=True)
    comprobante_id  = Column(Integer, ForeignKey("erp_comprobantes.id"), nullable=False)
    cuenta_id       = Column(Integer, ForeignKey("erp_plan_cuentas.id"), nullable=False)
    centro_costo_id = Column(Integer, ForeignKey("erp_centros_costo.id"), nullable=True)
    debito          = Column(Numeric(18, 2), nullable=False, default=0)
    credito         = Column(Numeric(18, 2), nullable=False, default=0)
    concepto        = Column(String(300), nullable=True)
    # El tercero de la línea. Índice ix_ecl_tercero (tercero_id, cuenta_id) en main.py.
    tercero_id      = Column(Integer, ForeignKey("erp_terceros.id"), nullable=True)
    # Texto histórico: solo lo tienen las líneas anteriores a `tercero_id` que no
    # se pudieron asociar a un tercero. Ninguna línea nueva escribe acá.
    tercero         = Column(String(300), nullable=True)
    referencia      = Column(String(200), nullable=True)
    # De dónde salió la cuenta, para poder volver a resolverla (recontabilizar):
    # el papel que cumplía la línea, su condición y el ítem, y si la cuenta la
    # puso quien llamó (fija) o la resolvió el motor y desde qué nivel.
    papel           = Column(String(60), nullable=True)
    condicion       = Column(String(60), nullable=True)
    item_ref        = Column(String(120), nullable=True)
    cuenta_fija     = Column(Boolean, nullable=False, default=False, server_default="false")
    cuenta_origen   = Column(String(20), nullable=True)   # EXPLICITA, TRIBUTARIA, ITEM, TERCERO, REGLA_CONDICION, REGLA
    # Lo tributario de la línea: la base gravable y el impuesto o la retención
    # que la produjo. Es la fuente del F300, el F350, la exógena y los certificados.
    base            = Column(Numeric(18, 2), nullable=True)
    impuesto_id     = Column(Integer, ForeignKey("erp_tipos_impuesto.id"), nullable=True)
    retencion_id    = Column(Integer, ForeignKey("erp_reglas_impuesto.id"), nullable=True)

    comprobante     = relationship("ERPComprobante", back_populates="lineas")
    cuenta          = relationship("ERPPlanCuenta", back_populates="lineas")
    tercero_rel     = relationship("ERPTercero", foreign_keys=[tercero_id], lazy="noload")


# ── 5. BANCOS Y TESORERÍA ─────────────────────────────────────────────────────

class ERPBanco(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "erp_bancos"

    id              = Column(Integer, primary_key=True, index=True)
    nombre          = Column(String(200), nullable=False)
    codigo          = Column(String(20), nullable=True)
    swift           = Column(String(20), nullable=True)
    pais            = Column(String(100), default="Colombia")
    activo          = Column(Boolean, default=True)

    cuentas         = relationship("ERPCuentaBancaria", back_populates="banco")


class ERPCuentaBancaria(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "erp_cuentas_bancarias"

    id              = Column(Integer, primary_key=True, index=True)
    empresa_id      = Column(Integer, ForeignKey("erp_empresas.id"), nullable=True)
    banco_id        = Column(Integer, ForeignKey("erp_bancos.id"), nullable=False)
    numero          = Column(String(50), nullable=False, index=True)
    tipo            = Column(Enum(TipoCuentaBancaria), nullable=False)
    moneda          = Column(String(10), default="COP")
    saldo_contable  = Column(Numeric(18, 2), nullable=False, default=0)
    saldo_disponible= Column(Numeric(18, 2), nullable=False, default=0)
    saldo_banco     = Column(Numeric(18, 2), nullable=True)
    cuenta_contable_id = Column(Integer, ForeignKey("erp_plan_cuentas.id"), nullable=True)
    descripcion     = Column(String(300), nullable=True)
    activo          = Column(Boolean, default=True)

    banco           = relationship("ERPBanco", back_populates="cuentas")
    movimientos     = relationship("ERPMovimientoBancario", back_populates="cuenta")


class ERPMovimientoBancario(Base, TimestampMixin):
    __tablename__ = "erp_movimientos_bancarios"

    id              = Column(Integer, primary_key=True, index=True)
    cuenta_id       = Column(Integer, ForeignKey("erp_cuentas_bancarias.id"), nullable=False)
    fecha           = Column(Date, nullable=False)
    tipo            = Column(Enum(TipoMovimientoBancario), nullable=False)
    monto           = Column(Numeric(18, 2), nullable=False)
    concepto        = Column(String(500), nullable=False)
    referencia      = Column(String(200), nullable=True)
    conciliado      = Column(Boolean, default=False)
    comprobante_id  = Column(Integer, ForeignKey("erp_comprobantes.id"), nullable=True)
    saldo_acumulado = Column(Numeric(18, 2), nullable=True)

    cuenta          = relationship("ERPCuentaBancaria", back_populates="movimientos")


# ── 6. IMPUESTOS ──────────────────────────────────────────────────────────────

# Los tipos de impuesto que gravan una línea. Las retenciones NO van acá: viven
# en erp_reglas_impuesto, con su concepto, su base mínima y su vigencia.
TIPOS_IMPUESTO = ("IVA", "INC", "ICUI", "ICL", "OTRO")


class ERPTipoImpuesto(Base, TimestampMixin, SoftDeleteMixin):
    """Un impuesto del catálogo de una empresa (IVA 19 %, INC 8 %…).

    El código es único dentro de la empresa. Cada impuesto lleva sus cuatro
    cuentas; el motor las usa antes que la regla general del evento.
    """
    __tablename__ = "erp_tipos_impuesto"
    __table_args__ = (
        UniqueConstraint("empresa_id", "codigo", name="uq_erp_tipo_impuesto_empresa_codigo"),
    )

    id              = Column(Integer, primary_key=True, index=True)
    empresa_id      = Column(Integer, ForeignKey("erp_empresas.id"), nullable=True, index=True)
    nombre          = Column(String(200), nullable=False)
    codigo          = Column(String(20), nullable=False)
    # Obsoleto: el enum nativo mezclaba impuestos con retenciones. Se sigue
    # llenando (IVA u OTRO) para los clientes viejos de la API; manda `tipo_texto`.
    tipo            = Column(Enum(TipoImpuestoEnum), nullable=False)
    tipo_texto      = Column(String(10), nullable=True)          # IVA, INC, ICUI, ICL, OTRO
    porcentaje      = Column(Numeric(8, 4), nullable=False, default=0)
    pais            = Column(String(100), default="Colombia")
    # Acreditable: en una compra, si es falso, el impuesto va al costo o gasto.
    descontable     = Column(Boolean, nullable=False, default=True, server_default="true")
    cuenta_ventas_id      = Column(Integer, ForeignKey("erp_plan_cuentas.id"), nullable=True)
    cuenta_compras_id     = Column(Integer, ForeignKey("erp_plan_cuentas.id"), nullable=True)
    cuenta_dev_ventas_id  = Column(Integer, ForeignKey("erp_plan_cuentas.id"), nullable=True)
    cuenta_dev_compras_id = Column(Integer, ForeignKey("erp_plan_cuentas.id"), nullable=True)
    # Código del tributo en el anexo técnico de facturación electrónica (01 IVA, 04 INC…).
    codigo_dian     = Column(String(5), nullable=True)
    # Obsoletas: se leen para migrar y no se escriben más.
    cuenta_debito_id  = Column(Integer, ForeignKey("erp_plan_cuentas.id"), nullable=True)
    cuenta_credito_id = Column(Integer, ForeignKey("erp_plan_cuentas.id"), nullable=True)
    descripcion     = Column(Text, nullable=True)
    activo          = Column(Boolean, default=True)


class ERPLineaImpuesto(Base):
    """El detalle de impuestos de una línea de documento: uno por impuesto.

    `documento_tipo` dice de qué tabla es `linea_id`: FV (línea de factura de
    venta), NC, ND, FC… y FV_RET para las retenciones por concepto de una
    factura (ahí `linea_id` es el id de la factura). Una línea sin filas acá
    se lee como antes: un solo impuesto, el de su `impuesto_id`.
    """
    __tablename__ = "erp_linea_impuestos"
    __table_args__ = (Index("ix_erp_linea_impuestos_doc", "documento_tipo", "linea_id"),)

    id              = Column(Integer, primary_key=True, index=True)
    documento_tipo  = Column(String(10), nullable=False)
    linea_id        = Column(Integer, nullable=False)
    impuesto_id     = Column(Integer, ForeignKey("erp_tipos_impuesto.id"), nullable=True)
    retencion_id    = Column(Integer, ForeignKey("erp_reglas_impuesto.id"), nullable=True)
    base            = Column(Numeric(18, 2), nullable=False, default=0)
    tarifa          = Column(Numeric(9, 4), nullable=False, default=0)
    valor           = Column(Numeric(18, 2), nullable=False, default=0)


# ── 7. CUENTAS POR COBRAR ─────────────────────────────────────────────────────

class ERPFacturaCliente(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "erp_facturas_cliente"

    id              = Column(Integer, primary_key=True, index=True)
    empresa_id      = Column(Integer, ForeignKey("erp_empresas.id"), nullable=True)
    numero          = Column(String(50), nullable=False, unique=True, index=True)
    numero_electronico = Column(String(100), nullable=True)
    cliente_nombre  = Column(String(300), nullable=False)
    cliente_nit     = Column(String(50), nullable=True)
    cliente_email   = Column(String(200), nullable=True)
    fecha           = Column(Date, nullable=False)
    fecha_vencimiento = Column(Date, nullable=False)
    subtotal        = Column(Numeric(18, 2), nullable=False, default=0)
    descuento       = Column(Numeric(18, 2), nullable=False, default=0)
    total_impuestos = Column(Numeric(18, 2), nullable=False, default=0)
    total           = Column(Numeric(18, 2), nullable=False, default=0)
    saldo           = Column(Numeric(18, 2), nullable=False, default=0)
    moneda          = Column(String(10), default="COP")
    tasa_cambio     = Column(Numeric(12, 4), default=1)
    estado          = Column(Enum(EstadoFactura), nullable=False, default=EstadoFactura.BORRADOR)
    centro_costo_id = Column(Integer, ForeignKey("erp_centros_costo.id"), nullable=True)
    proyecto_id     = Column(Integer, ForeignKey("erp_proyectos.id"), nullable=True)
    concepto        = Column(String(500), nullable=True)
    observaciones   = Column(Text, nullable=True)
    cufe            = Column(String(200), nullable=True)  # DIAN code
    resolucion_id   = Column(Integer, ForeignKey("erp_resolucion_facturacion.id"), nullable=True)
    origen          = Column(String(20), nullable=True)        # POS, ERP…
    estado_dian     = Column(String(20), nullable=True)        # POR_TRANSMITIR, ACEPTADA, RECHAZADA

    # ── Factura de venta del ERP (Ingresos) ──
    # FACTURA_VENTA o TICKET: decide de qué resolución sale el número.
    tipo_documento  = Column(String(20), nullable=False, default="FACTURA_VENTA",
                             server_default="FACTURA_VENTA")
    # El cliente y el vendedor son terceros. `cliente_nombre/nit/email` se conservan
    # como copia del documento: lo que se imprimió no cambia si el tercero se edita.
    tercero_id      = Column(Integer, ForeignKey("erp_terceros.id"), nullable=True)
    vendedor_id     = Column(Integer, ForeignKey("erp_terceros.id"), nullable=True)
    forma_pago      = Column(String(100), nullable=True)       # catálogo ERP/FORMA_PAGO
    medio_pago      = Column(String(100), nullable=True)       # catálogo ERP/MEDIO_PAGO
    remision        = Column(String(100), nullable=True)       # dato informativo
    notas_adicionales = Column(Text, nullable=True)            # internas, no se imprimen
    firma           = Column(String(500), nullable=True)       # ruta del archivo en UPLOAD_DIR
    # Retenciones que el cliente practica sobre la factura. `saldo` ya las descuenta.
    retencion_fuente = Column(Numeric(18, 2), nullable=False, default=0, server_default="0")
    retencion_ica   = Column(Numeric(18, 2), nullable=False, default=0, server_default="0")
    retencion_iva   = Column(Numeric(18, 2), nullable=False, default=0, server_default="0")
    retenciones_editadas = Column(Boolean, nullable=False, default=False, server_default="false")
    # Castigo de cartera («Cerrar sin pago»).
    cerrada_motivo  = Column(Text, nullable=True)
    cerrada_por     = Column(String(200), nullable=True)
    cerrada_en      = Column(DateTime(timezone=True), nullable=True)
    # El asiento de venta vigente de la factura. El comprobante solo guarda el
    # número como referencia; con esto el reverso encuentra el suyo sin ambigüedad.
    comprobante_id  = Column(Integer, ForeignKey("erp_comprobantes.id"), nullable=True)

    lineas          = relationship("ERPLineaFacturaCliente", back_populates="factura", cascade="all, delete-orphan")
    pagos           = relationship("ERPPago", back_populates="factura_cliente")


class ERPLineaFacturaCliente(Base):
    __tablename__ = "erp_lineas_factura_cliente"

    id              = Column(Integer, primary_key=True, index=True)
    factura_id      = Column(Integer, ForeignKey("erp_facturas_cliente.id"), nullable=False)
    # Referencia en texto libre. `item_id` queda reservado para el catálogo de ítems
    # del inventario del ERP: se llena cuando exista, sin clave foránea todavía.
    referencia      = Column(String(100), nullable=True)
    item_id         = Column(Integer, nullable=True)
    descripcion     = Column(String(500), nullable=False)
    cantidad        = Column(Numeric(12, 4), nullable=False, default=1)
    precio_unitario = Column(Numeric(18, 2), nullable=False, default=0)
    descuento_pct   = Column(Numeric(5, 2), default=0)
    impuesto_id     = Column(Integer, ForeignKey("erp_tipos_impuesto.id"), nullable=True)
    subtotal        = Column(Numeric(18, 2), nullable=False, default=0)
    total_impuesto  = Column(Numeric(18, 2), nullable=False, default=0)
    total           = Column(Numeric(18, 2), nullable=False, default=0)
    cuenta_id       = Column(Integer, ForeignKey("erp_plan_cuentas.id"), nullable=True)
    centro_costo_id = Column(Integer, ForeignKey("erp_centros_costo.id"), nullable=True)

    factura         = relationship("ERPFacturaCliente", back_populates="lineas")


# ── 8. CUENTAS POR PAGAR ──────────────────────────────────────────────────────

class ERPFacturaProveedor(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "erp_facturas_proveedor"

    id              = Column(Integer, primary_key=True, index=True)
    empresa_id      = Column(Integer, ForeignKey("erp_empresas.id"), nullable=True)
    numero_proveedor= Column(String(100), nullable=False)
    proveedor_nombre= Column(String(300), nullable=False)
    proveedor_nit   = Column(String(50), nullable=True)
    # El proveedor en el maestro de terceros (índice ix_efp_tercero, main.py).
    # Nulo en las facturas antiguas que no cruzaron por NIT: conservan el texto.
    tercero_id      = Column(Integer, ForeignKey("erp_terceros.id"), nullable=True)
    fecha           = Column(Date, nullable=False)
    fecha_vencimiento = Column(Date, nullable=False)
    fecha_registro  = Column(Date, nullable=True)
    subtotal        = Column(Numeric(18, 2), nullable=False, default=0)
    total_impuestos = Column(Numeric(18, 2), nullable=False, default=0)
    retenciones     = Column(Numeric(18, 2), nullable=False, default=0)
    total           = Column(Numeric(18, 2), nullable=False, default=0)
    neto_pagar      = Column(Numeric(18, 2), nullable=False, default=0)
    saldo           = Column(Numeric(18, 2), nullable=False, default=0)
    moneda          = Column(String(10), default="COP")
    estado          = Column(Enum(EstadoFactura), nullable=False, default=EstadoFactura.BORRADOR)
    orden_compra_id = Column(Integer, ForeignKey("erp_ordenes_compra.id"), nullable=True)
    centro_costo_id = Column(Integer, ForeignKey("erp_centros_costo.id"), nullable=True)
    concepto        = Column(String(500), nullable=True)
    observaciones   = Column(Text, nullable=True)
    # Gastos · Facturas de compra (líneas en erp_compras.py). Texto y no enum
    # nativo: FACTURA o DOCUMENTO_SOPORTE; MANUAL, XML o API.
    tipo_documento  = Column(String(20), nullable=False, default="FACTURA", server_default="FACTURA")
    origen          = Column(String(10), nullable=False, default="MANUAL", server_default="MANUAL")
    # CUFE de la factura electrónica del proveedor (único por empresa, índice
    # uq_efp_cufe en main.py) o CUDS del documento soporte.
    cufe            = Column(String(200), nullable=True)
    fecha_recepcion = Column(Date, nullable=True)
    comprobante_id  = Column(Integer, ForeignKey("erp_comprobantes.id"), nullable=True)
    notas           = Column(Text, nullable=True)
    numero_interno  = Column(String(50), nullable=True)      # FC-AAAA-NNNNNN
    # Documento soporte: resolución, estado ante la DIAN, forma y medio de pago,
    # y quién confirmó que el proveedor no está obligado a facturar.
    resolucion_id   = Column(Integer, ForeignKey("erp_resolucion_facturacion.id"), nullable=True)
    estado_dian     = Column(String(30), nullable=True)
    forma_pago      = Column(String(100), nullable=True)
    medio_pago      = Column(String(100), nullable=True)
    no_obligado_confirmado_por = Column(String(200), nullable=True)
    anulada_motivo  = Column(Text, nullable=True)
    anulada_por     = Column(String(200), nullable=True)
    anulada_en      = Column(DateTime(timezone=True), nullable=True)

    pagos           = relationship("ERPPago", back_populates="factura_proveedor")


# ── 9. PAGOS ──────────────────────────────────────────────────────────────────

class ERPPago(Base, TimestampMixin):
    __tablename__ = "erp_pagos"

    id              = Column(Integer, primary_key=True, index=True)
    empresa_id      = Column(Integer, ForeignKey("erp_empresas.id"), nullable=True)
    tipo            = Column(Enum(TipoPago), nullable=False)
    numero          = Column(String(50), nullable=False, index=True)
    fecha           = Column(Date, nullable=False)
    factura_cliente_id  = Column(Integer, ForeignKey("erp_facturas_cliente.id"), nullable=True)
    factura_proveedor_id= Column(Integer, ForeignKey("erp_facturas_proveedor.id"), nullable=True)
    cuenta_bancaria_id  = Column(Integer, ForeignKey("erp_cuentas_bancarias.id"), nullable=True)
    monto           = Column(Numeric(18, 2), nullable=False)
    moneda          = Column(String(10), default="COP")
    metodo_pago     = Column(String(100), nullable=True)  # transferencia, cheque, efectivo
    referencia      = Column(String(200), nullable=True)
    estado          = Column(Enum(EstadoPago), nullable=False, default=EstadoPago.PROGRAMADO)
    comprobante_id  = Column(Integer, ForeignKey("erp_comprobantes.id"), nullable=True)
    concepto        = Column(String(300), nullable=True)
    # Pagos recibidos: el recibo de caja al que pertenece este cobro. Con
    # origen ANTICIPO es la aplicación de un anticipo y el recibo es el del
    # anticipo (sin cuenta bancaria: el dinero ya había entrado).
    recibo_id       = Column(Integer, ForeignKey("erp_recibos_caja.id"), nullable=True)   # índice ix_epagos_recibo (main.py)
    # Gastos · Pagos: el comprobante de egreso al que pertenece este pago a
    # proveedor. Con origen ANTICIPO es la aplicación de un anticipo a
    # proveedor y el egreso es el del anticipo.
    egreso_id       = Column(Integer, ForeignKey("erp_comprobantes_egreso.id"), nullable=True)   # índice ix_epagos_egreso (main.py)
    # RECIBO (cobro con recibo de caja), EGRESO (pago con comprobante de
    # egreso) o ANTICIPO (aplicación de un anticipo, de cliente o proveedor).
    origen          = Column(String(20), nullable=False, default="RECIBO", server_default="RECIBO")

    factura_cliente   = relationship("ERPFacturaCliente", back_populates="pagos")
    factura_proveedor = relationship("ERPFacturaProveedor", back_populates="pagos")


# ── 10. PRESUPUESTOS ──────────────────────────────────────────────────────────

class ERPPresupuesto(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "erp_presupuestos"

    id              = Column(Integer, primary_key=True, index=True)
    empresa_id      = Column(Integer, ForeignKey("erp_empresas.id"), nullable=True)
    nombre          = Column(String(300), nullable=False)
    tipo            = Column(Enum(TipoPresupuesto), nullable=False)
    anio            = Column(Integer, nullable=False)
    moneda          = Column(String(10), default="COP")
    estado          = Column(Enum(EstadoPresupuesto), nullable=False, default=EstadoPresupuesto.BORRADOR)
    total_presupuestado = Column(Numeric(18, 2), nullable=False, default=0)
    total_ejecutado     = Column(Numeric(18, 2), nullable=False, default=0)
    responsable     = Column(String(200), nullable=True)
    descripcion     = Column(Text, nullable=True)

    lineas          = relationship("ERPLineaPresupuesto", back_populates="presupuesto", cascade="all, delete-orphan")


class ERPLineaPresupuesto(Base):
    __tablename__ = "erp_lineas_presupuesto"

    id              = Column(Integer, primary_key=True, index=True)
    presupuesto_id  = Column(Integer, ForeignKey("erp_presupuestos.id"), nullable=False)
    cuenta_id       = Column(Integer, ForeignKey("erp_plan_cuentas.id"), nullable=True)
    centro_costo_id = Column(Integer, ForeignKey("erp_centros_costo.id"), nullable=True)
    descripcion     = Column(String(300), nullable=False)
    mes             = Column(Integer, nullable=False)  # 1-12
    monto_presupuestado = Column(Numeric(18, 2), nullable=False, default=0)
    monto_ejecutado     = Column(Numeric(18, 2), nullable=False, default=0)
    monto_comprometido  = Column(Numeric(18, 2), nullable=False, default=0)

    presupuesto     = relationship("ERPPresupuesto", back_populates="lineas")


# ── 11. ACTIVOS FIJOS ─────────────────────────────────────────────────────────

class ERPActivoFijo(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "erp_activos_fijos"

    id                  = Column(Integer, primary_key=True, index=True)
    empresa_id          = Column(Integer, ForeignKey("erp_empresas.id"), nullable=True)
    codigo              = Column(String(50), nullable=False, unique=True, index=True)
    nombre              = Column(String(300), nullable=False)
    descripcion         = Column(Text, nullable=True)
    categoria           = Column(String(100), nullable=False)
    subcategoria        = Column(String(100), nullable=True)
    fecha_adquisicion   = Column(Date, nullable=False)
    valor_adquisicion   = Column(Numeric(18, 2), nullable=False)
    valor_residual      = Column(Numeric(18, 2), nullable=False, default=0)
    vida_util_meses     = Column(Integer, nullable=False, default=60)
    metodo_depreciacion = Column(Enum(MetodoDepreciacion), nullable=False, default=MetodoDepreciacion.LINEA_RECTA)
    depreciacion_acumulada = Column(Numeric(18, 2), nullable=False, default=0)
    valor_libro         = Column(Numeric(18, 2), nullable=False, default=0)
    estado              = Column(Enum(EstadoActivoFijo), nullable=False, default=EstadoActivoFijo.EN_USO)
    ubicacion           = Column(String(200), nullable=True)
    responsable         = Column(String(200), nullable=True)
    centro_costo_id     = Column(Integer, ForeignKey("erp_centros_costo.id"), nullable=True)
    cuenta_activo_id    = Column(Integer, ForeignKey("erp_plan_cuentas.id"), nullable=True)
    cuenta_dep_id       = Column(Integer, ForeignKey("erp_plan_cuentas.id"), nullable=True)
    serie               = Column(String(100), nullable=True)
    proveedor           = Column(String(300), nullable=True)
    garantia_meses      = Column(Integer, nullable=True)
    documento_compra    = Column(String(200), nullable=True)

    depreciaciones      = relationship("ERPDepreciacionActivo", back_populates="activo", cascade="all, delete-orphan")


class ERPDepreciacionActivo(Base, TimestampMixin):
    __tablename__ = "erp_depreciaciones_activo"

    id                  = Column(Integer, primary_key=True, index=True)
    activo_id           = Column(Integer, ForeignKey("erp_activos_fijos.id"), nullable=False)
    periodo             = Column(String(7), nullable=False)  # YYYY-MM
    fecha               = Column(Date, nullable=False)
    valor_depreciacion  = Column(Numeric(18, 2), nullable=False)
    depreciacion_acumulada = Column(Numeric(18, 2), nullable=False)
    valor_libro         = Column(Numeric(18, 2), nullable=False)
    comprobante_id      = Column(Integer, ForeignKey("erp_comprobantes.id"), nullable=True)

    activo              = relationship("ERPActivoFijo", back_populates="depreciaciones")


# ── 12. COMPRAS CORPORATIVAS ──────────────────────────────────────────────────

class ERPRequisicion(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "erp_requisiciones"

    id              = Column(Integer, primary_key=True, index=True)
    empresa_id      = Column(Integer, ForeignKey("erp_empresas.id"), nullable=True)
    numero          = Column(String(50), nullable=False, unique=True, index=True)
    solicitante     = Column(String(200), nullable=False)
    fecha           = Column(Date, nullable=False)
    fecha_requerida = Column(Date, nullable=False)
    estado          = Column(Enum(EstadoRequisicion), nullable=False, default=EstadoRequisicion.PENDIENTE)
    urgente         = Column(Boolean, default=False)
    centro_costo_id = Column(Integer, ForeignKey("erp_centros_costo.id"), nullable=True)
    justificacion   = Column(Text, nullable=True)
    aprobado_por    = Column(String(200), nullable=True)
    fecha_aprobacion= Column(Date, nullable=True)

    lineas          = relationship("ERPLineaRequisicion", back_populates="requisicion", cascade="all, delete-orphan")


class ERPLineaRequisicion(Base):
    __tablename__ = "erp_lineas_requisicion"

    id              = Column(Integer, primary_key=True, index=True)
    requisicion_id  = Column(Integer, ForeignKey("erp_requisiciones.id"), nullable=False)
    descripcion     = Column(String(500), nullable=False)
    unidad          = Column(String(50), nullable=True)
    cantidad        = Column(Numeric(12, 4), nullable=False, default=1)
    precio_estimado = Column(Numeric(18, 2), nullable=True)
    total_estimado  = Column(Numeric(18, 2), nullable=True)
    especificaciones= Column(Text, nullable=True)

    requisicion     = relationship("ERPRequisicion", back_populates="lineas")


class ERPOrdenCompra(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "erp_ordenes_compra"

    id              = Column(Integer, primary_key=True, index=True)
    empresa_id      = Column(Integer, ForeignKey("erp_empresas.id"), nullable=True)
    numero          = Column(String(50), nullable=False, unique=True, index=True)
    proveedor_nombre= Column(String(300), nullable=False)
    proveedor_nit   = Column(String(50), nullable=True)
    fecha           = Column(Date, nullable=False)
    fecha_entrega   = Column(Date, nullable=True)
    estado          = Column(Enum(EstadoOC), nullable=False, default=EstadoOC.BORRADOR)
    subtotal        = Column(Numeric(18, 2), nullable=False, default=0)
    total_impuestos = Column(Numeric(18, 2), nullable=False, default=0)
    total           = Column(Numeric(18, 2), nullable=False, default=0)
    moneda          = Column(String(10), default="COP")
    condiciones_pago= Column(String(200), nullable=True)
    lugar_entrega   = Column(String(300), nullable=True)
    centro_costo_id = Column(Integer, ForeignKey("erp_centros_costo.id"), nullable=True)
    requisicion_id  = Column(Integer, ForeignKey("erp_requisiciones.id"), nullable=True)
    # El proveedor en el maestro de terceros (la factura de compra lo exige).
    tercero_id      = Column(Integer, ForeignKey("erp_terceros.id"), nullable=True)
    aprobado_por    = Column(String(200), nullable=True)
    fecha_aprobacion= Column(Date, nullable=True)
    observaciones   = Column(Text, nullable=True)

    lineas          = relationship("ERPLineaOrdenCompra", back_populates="orden", cascade="all, delete-orphan")
    facturas        = relationship("ERPFacturaProveedor", back_populates=None)


class ERPLineaOrdenCompra(Base):
    __tablename__ = "erp_lineas_oc"

    id              = Column(Integer, primary_key=True, index=True)
    orden_id        = Column(Integer, ForeignKey("erp_ordenes_compra.id"), nullable=False)
    descripcion     = Column(String(500), nullable=False)
    unidad          = Column(String(50), nullable=True)
    cantidad        = Column(Numeric(12, 4), nullable=False, default=1)
    precio_unitario = Column(Numeric(18, 2), nullable=False, default=0)
    descuento_pct   = Column(Numeric(5, 2), default=0)
    impuesto_id     = Column(Integer, ForeignKey("erp_tipos_impuesto.id"), nullable=True)
    subtotal        = Column(Numeric(18, 2), nullable=False, default=0)
    total_impuesto  = Column(Numeric(18, 2), nullable=False, default=0)
    total           = Column(Numeric(18, 2), nullable=False, default=0)
    cantidad_recibida = Column(Numeric(12, 4), nullable=False, default=0)
    # Lo ya facturado por el proveedor (facturas de compra vigentes).
    cantidad_facturada = Column(Numeric(12, 4), nullable=False, default=0, server_default="0")
    cuenta_id       = Column(Integer, ForeignKey("erp_plan_cuentas.id"), nullable=True)

    orden           = relationship("ERPOrdenCompra", back_populates="lineas")


# ── 13. PROYECTOS FINANCIEROS ─────────────────────────────────────────────────

class ERPProyecto(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "erp_proyectos"

    id              = Column(Integer, primary_key=True, index=True)
    empresa_id      = Column(Integer, ForeignKey("erp_empresas.id"), nullable=True)
    codigo          = Column(String(50), nullable=False, unique=True, index=True)
    nombre          = Column(String(300), nullable=False)
    tipo            = Column(String(100), nullable=True)
    cliente         = Column(String(300), nullable=True)
    responsable     = Column(String(200), nullable=True)
    fecha_inicio    = Column(Date, nullable=False)
    fecha_fin       = Column(Date, nullable=True)
    presupuesto_total = Column(Numeric(18, 2), nullable=False, default=0)
    ejecutado_total   = Column(Numeric(18, 2), nullable=False, default=0)
    ingresos_total    = Column(Numeric(18, 2), nullable=False, default=0)
    estado          = Column(Enum(EstadoProyecto), nullable=False, default=EstadoProyecto.PLANEACION)
    centro_costo_id = Column(Integer, ForeignKey("erp_centros_costo.id"), nullable=True)
    descripcion     = Column(Text, nullable=True)

    gastos          = relationship("ERPGastoProyecto", back_populates="proyecto")
    facturas        = relationship("ERPFacturaCliente", back_populates=None)


class ERPGastoProyecto(Base, TimestampMixin):
    __tablename__ = "erp_gastos_proyecto"

    id              = Column(Integer, primary_key=True, index=True)
    proyecto_id     = Column(Integer, ForeignKey("erp_proyectos.id"), nullable=False)
    fecha           = Column(Date, nullable=False)
    descripcion     = Column(String(500), nullable=False)
    categoria       = Column(String(100), nullable=True)
    monto           = Column(Numeric(18, 2), nullable=False)
    proveedor       = Column(String(300), nullable=True)
    cuenta_id       = Column(Integer, ForeignKey("erp_plan_cuentas.id"), nullable=True)
    comprobante_id  = Column(Integer, ForeignKey("erp_comprobantes.id"), nullable=True)

    proyecto        = relationship("ERPProyecto", back_populates="gastos")


# ── 14. TASAS DE CAMBIO ───────────────────────────────────────────────────────

class ERPTasaCambio(Base, TimestampMixin):
    __tablename__ = "erp_tasas_cambio"

    id              = Column(Integer, primary_key=True, index=True)
    moneda_origen   = Column(String(10), nullable=False)
    moneda_destino  = Column(String(10), nullable=False)
    fecha           = Column(Date, nullable=False)
    tasa            = Column(Numeric(16, 6), nullable=False)
    fuente          = Column(String(100), nullable=True)

    __table_args__ = (UniqueConstraint("moneda_origen", "moneda_destino", "fecha", name="uq_tasa_cambio"),)


# ── 15. AUDITORÍA ERP ─────────────────────────────────────────────────────────

class ERPAuditoria(Base, TimestampMixin):
    __tablename__ = "erp_auditoria"

    id              = Column(Integer, primary_key=True, index=True)
    modulo          = Column(String(100), nullable=False)
    entidad         = Column(String(100), nullable=False)
    entidad_id      = Column(Integer, nullable=True)
    accion          = Column(String(50), nullable=False)
    usuario         = Column(String(200), nullable=False)
    ip              = Column(String(50), nullable=True)
    datos_antes     = Column(Text, nullable=True)
    datos_despues   = Column(Text, nullable=True)
    observaciones   = Column(Text, nullable=True)
    # Tres columnas que le faltaban para servir de auditoria financiera: sin
    # empresa no se puede separar el rastro de cada una, y sin saber de que
    # documento salio un asiento la trazabilidad se corta justo donde importa.
    empresa_id      = Column(Integer, nullable=True, index=True)
    documento_origen = Column(String(120), nullable=True)

    __table_args__ = (Index("ix_erp_auditoria_modulo_fecha", "modulo", "created_at"),)


class ERPConfigGeneral(Base, TimestampMixin):
    """Parámetros generales del ERP (fila única id=1)."""
    __tablename__ = "erp_config_general"

    id                     = Column(Integer, primary_key=True, index=True)
    moneda_base            = Column(String(10), nullable=False, default="COP")
    norma_contable         = Column(String(50), nullable=False, default="NIIF")
    metodo_inventario      = Column(String(50), nullable=False, default="PROMEDIO_PONDERADO")
    periodo_fiscal_inicio  = Column(String(10), nullable=False, default="01-01")
    dias_vencimiento_cxc   = Column(Integer, nullable=False, default=30)
    dias_vencimiento_cxp   = Column(Integer, nullable=False, default=30)
    aprobacion_compras     = Column(Boolean, nullable=False, default=True)
    aprobacion_presupuesto = Column(Boolean, nullable=False, default=True)
    # Configuración avanzada de impuestos: varios impuestos por línea (IVA más
    # ICUI, por ejemplo) y retenciones asumidas en compras y pagos.
    tributacion_multiples_impuestos  = Column(Boolean, nullable=False, default=False, server_default="false")
    tributacion_retenciones_asumidas = Column(Boolean, nullable=False, default=False, server_default="false")
    # Migraciones de datos que ya corrieron en este esquema.
    migracion_impuestos_v2 = Column(Boolean, nullable=False, default=False, server_default="false")
