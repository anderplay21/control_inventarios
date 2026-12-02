"""
Prospección: la base de datos de posibles clientes que arma el equipo comercial
de la operadora (listados comprados, ferias, directorios, búsquedas en internet).

No es lo mismo que `landing_prospecto`. Aquel es alguien que escribió por su
cuenta desde la página; este es alguien a quien NOSOTROS vamos a buscar. El
primero llega caliente y pide respuesta; el segundo llega frío y hay que
trabajarlo llamada a llamada, que es lo que estas tablas registran.

Viven en `public`, junto al registro de clientes: son de la operadora, no de
ninguna empresa cliente, y nadie fuera de la consola las ve.

EL CICLO
    NUEVO ──(primera gestión)──► EN_TRAMITE ──► CONVERTIDO (pasó al CRM como lead)
       └──────────────┬──────────────┘
                      └──► RECHAZADO (con motivo) ──(reabrir)──► EN_TRAMITE

Todo cambio de estado deja una gestión: la historia de un prospecto es su lista
de gestiones, y de ahí sale cuándo se llamó, quién, qué contestó y por qué se
descartó.
"""
import sqlalchemy as sa
from app.infrastructure.models.base import Base, TimestampMixin
from app.core.tenant import ESQUEMA_PLATAFORMA

ESTADOS_PROSPECCION = ("NUEVO", "EN_TRAMITE", "CONVERTIDO", "RECHAZADO")

MOTIVOS_RECHAZO = (
    "No le interesa",
    "Sin presupuesto",
    "Ya tiene proveedor",
    "No es el perfil de cliente",
    "Datos errados o no se pudo contactar",
    "Empresa cerrada o inactiva",
    "Otro",
)

TIPOS_GESTION = ("LLAMADA", "CORREO", "WHATSAPP", "REUNION", "VISITA", "NOTA",
                 "CAMBIO_ESTADO", "IMPORTACION")

RESULTADOS_GESTION = ("CONTESTO", "NO_CONTESTO", "BUZON", "VOLVER_A_LLAMAR", "INTERESADO",
                      "NO_INTERESADO", "NUMERO_ERRADO", "ENVIO_INFORMACION", "AGENDO_REUNION")

FUENTES = ("MANUAL", "EXCEL", "IA", "WEB", "REFERIDO", "FERIA", "OTRA")


class ProspeccionContacto(Base, TimestampMixin):
    """Un posible cliente de la base de prospección."""

    __tablename__ = "prospeccion_contacto"
    __table_args__ = (
        sa.Index("ix_prospeccion_estado_proxima", "estado", "proxima_accion_en"),
        {"schema": ESQUEMA_PLATAFORMA},
    )

    id          = sa.Column(sa.Integer, primary_key=True, index=True)
    # La empresa
    empresa     = sa.Column(sa.String(200), nullable=False)
    nit         = sa.Column(sa.String(30), index=True)
    sector      = sa.Column(sa.String(120))
    ciudad      = sa.Column(sa.String(120))
    departamento = sa.Column(sa.String(120))
    pais        = sa.Column(sa.String(80), default="Colombia")
    direccion   = sa.Column(sa.String(250))
    sitio_web   = sa.Column(sa.String(250))
    tamano      = sa.Column(sa.String(80))          # «45 vehículos», «200 empleados»…
    # La persona
    contacto    = sa.Column(sa.String(160))
    cargo       = sa.Column(sa.String(120))
    telefono    = sa.Column(sa.String(60))
    correo      = sa.Column(sa.String(200), index=True)
    # De dónde salió: «IA» y el lote permiten saber qué búsqueda trajo qué.
    fuente      = sa.Column(sa.String(20), nullable=False, default="MANUAL", index=True)
    lote        = sa.Column(sa.String(120), index=True)
    referencia_externa = sa.Column(sa.String(300))   # URL o id donde se encontró
    datos_extra = sa.Column(sa.JSON)                 # lo que la fuente traiga y no tenga columna
    notas       = sa.Column(sa.Text)
    # El trabajo
    estado      = sa.Column(sa.String(20), nullable=False, default="NUEVO", index=True)
    asignado_a  = sa.Column(sa.String(80), index=True)
    prioridad   = sa.Column(sa.String(10), nullable=False, default="MEDIA")   # ALTA | MEDIA | BAJA
    proxima_accion    = sa.Column(sa.String(200))
    proxima_accion_en = sa.Column(sa.DateTime)
    ultima_gestion_en = sa.Column(sa.DateTime)
    gestiones   = sa.Column(sa.Integer, nullable=False, default=0)
    motivo_rechazo = sa.Column(sa.String(120))
    lead_codigo = sa.Column(sa.String(30))           # el lead del CRM, si se convirtió
    # Huella para no cargar dos veces la misma empresa: NIT, correo o teléfono
    # normalizados (ver endpoints/prospeccion.py · huellas).
    huella_nit      = sa.Column(sa.String(30), index=True)
    huella_correo   = sa.Column(sa.String(200), index=True)
    huella_telefono = sa.Column(sa.String(20), index=True)
    creado_por  = sa.Column(sa.String(80))


class ProspeccionGestion(Base, TimestampMixin):
    """Una acción sobre un prospecto: llamada, correo, cambio de estado…"""

    __tablename__ = "prospeccion_gestion"
    __table_args__ = {"schema": ESQUEMA_PLATAFORMA}

    id           = sa.Column(sa.Integer, primary_key=True, index=True)
    prospecto_id = sa.Column(sa.Integer, sa.ForeignKey(f"{ESQUEMA_PLATAFORMA}.prospeccion_contacto.id",
                                                        ondelete="CASCADE"), nullable=False, index=True)
    tipo         = sa.Column(sa.String(20), nullable=False)
    resultado    = sa.Column(sa.String(30))
    nota         = sa.Column(sa.Text)
    estado_antes = sa.Column(sa.String(20))
    estado_despues = sa.Column(sa.String(20))
    autor        = sa.Column(sa.String(80))
    cuando       = sa.Column(sa.DateTime, nullable=False)


class ProspeccionLlave(Base, TimestampMixin):
    """Una llave de API para cargar prospectos sin sesión (el buscador con IA).

    Solo abre `POST /prospeccion/entrada`: no lee nada ni toca nada más. Se
    guarda la huella SHA-256, nunca la llave; se muestra una sola vez al crearla.
    """

    __tablename__ = "prospeccion_llave"
    __table_args__ = {"schema": ESQUEMA_PLATAFORMA}

    id         = sa.Column(sa.Integer, primary_key=True, index=True)
    nombre     = sa.Column(sa.String(80), nullable=False)
    prefijo    = sa.Column(sa.String(16), nullable=False)      # para reconocerla en la lista
    huella     = sa.Column(sa.String(64), nullable=False, unique=True)
    activa     = sa.Column(sa.Boolean, nullable=False, default=True)
    creada_por = sa.Column(sa.String(80))
    ultimo_uso = sa.Column(sa.DateTime)
    usos       = sa.Column(sa.Integer, nullable=False, default=0)
    filas_cargadas = sa.Column(sa.Integer, nullable=False, default=0)
    revocada_por = sa.Column(sa.String(80))
    revocada_en  = sa.Column(sa.DateTime)

