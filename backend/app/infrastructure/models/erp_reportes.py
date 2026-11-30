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


# ─── Información exógena ──────────────────────────────────────────────────────

FORMATOS_EXOGENA = ("1001", "1003", "1005", "1006", "1007", "1008", "1009", "2276")
FUENTES_EXOGENA = ("DEBITOS", "CREDITOS", "MOVIMIENTO_NETO", "SALDO_FINAL")


class ERPExogenaFormato(Base, TimestampMixin):
    """Un formato de exógena en un año: sus columnas, el tope de cuantías
    menores y la plantilla XML de la versión que prescriba la DIAN.

    `columnas`: `[{"clave": "pago_deducible", "titulo": "Pago o abono…"}]`.
    `plantilla`: `{"raiz", "cabecera": {etiqueta: "{variable}"}, "elemento",
    "atributos": {atributo: campo|"col:<clave>"}, "nombre_archivo"}`. `xsd` es
    el esquema del formato y versión; si está, el XML se valida contra él.
    """
    __tablename__ = "erp_exogena_formatos"
    __table_args__ = (sa.UniqueConstraint("empresa_id", "anio", "formato", name="uq_erp_exogena_formato"),)

    id = sa.Column(sa.Integer, primary_key=True, index=True)
    empresa_id = sa.Column(sa.Integer, sa.ForeignKey("erp_empresas.id"), nullable=False, index=True)
    anio = sa.Column(sa.Integer, nullable=False)
    formato = sa.Column(sa.String(5), nullable=False)             # FORMATOS_EXOGENA
    nombre = sa.Column(sa.String(200), nullable=False)
    version = sa.Column(sa.Integer, nullable=True)
    concepto_envio = sa.Column(sa.Integer, nullable=False, default=1)   # 1 inserción, 2 reemplazo
    tope_cuantia_menor = sa.Column(sa.Numeric(18, 2), nullable=False, default=0)
    columnas = sa.Column(sa.JSON, nullable=False, default=list)
    plantilla = sa.Column(sa.JSON, nullable=True)
    xsd = sa.Column(sa.Text, nullable=True)


class ERPExogenaConcepto(Base, TimestampMixin):
    """Un concepto DIAN de un formato y año: qué cuentas lo alimentan, en qué
    columna y con qué fuente del valor."""
    __tablename__ = "erp_exogena_conceptos"

    id = sa.Column(sa.Integer, primary_key=True, index=True)
    empresa_id = sa.Column(sa.Integer, sa.ForeignKey("erp_empresas.id"), nullable=False, index=True)
    anio = sa.Column(sa.Integer, nullable=False)
    formato = sa.Column(sa.String(5), nullable=False)
    concepto = sa.Column(sa.String(10), nullable=False)           # código DIAN (5002…); vacío si el formato no lleva
    columna = sa.Column(sa.String(60), nullable=False)
    prefijos = sa.Column(sa.JSON, nullable=False, default=list)
    fuente = sa.Column(sa.String(20), nullable=False)             # FUENTES_EXOGENA
    activo = sa.Column(sa.Boolean, nullable=False, default=True, server_default=sa.true())


class ERPExogenaEnvio(Base, TimestampMixin):
    """Un XML generado. `numero_envio` es consecutivo por empresa y año."""
    __tablename__ = "erp_exogena_envios"

    id = sa.Column(sa.Integer, primary_key=True, index=True)
    empresa_id = sa.Column(sa.Integer, sa.ForeignKey("erp_empresas.id"), nullable=False, index=True)
    anio = sa.Column(sa.Integer, nullable=False)
    formato = sa.Column(sa.String(5), nullable=False)
    numero_envio = sa.Column(sa.Integer, nullable=False)
    nombre_archivo = sa.Column(sa.String(120), nullable=False)
    contenido = sa.Column(sa.Text, nullable=False)
    cantidad = sa.Column(sa.Integer, nullable=False, default=0)
    valor_total = sa.Column(sa.Numeric(20, 2), nullable=False, default=0)
    usuario = sa.Column(sa.String(200), nullable=True)


# ─── Certificados de retención ────────────────────────────────────────────────

class ERPCertificadoEnvio(Base, TimestampMixin):
    """Constancia de cada envío de un certificado por correo (o de que no se
    pudo enviar). Un reenvío es otra fila."""
    __tablename__ = "erp_certificado_envios"

    id = sa.Column(sa.Integer, primary_key=True, index=True)
    empresa_id = sa.Column(sa.Integer, sa.ForeignKey("erp_empresas.id"), nullable=False, index=True)
    tercero_id = sa.Column(sa.Integer, sa.ForeignKey("erp_terceros.id"), nullable=False, index=True)
    tipo = sa.Column(sa.String(15), nullable=False)               # RETEFUENTE, RETEIVA, RETEICA
    desde = sa.Column(sa.Date, nullable=False)
    hasta = sa.Column(sa.Date, nullable=False)
    email = sa.Column(sa.String(200), nullable=True)
    estado = sa.Column(sa.String(15), nullable=False)             # ENVIADO, SIN_CORREO, ERROR
    error = sa.Column(sa.String(500), nullable=True)
    usuario = sa.Column(sa.String(200), nullable=True)
