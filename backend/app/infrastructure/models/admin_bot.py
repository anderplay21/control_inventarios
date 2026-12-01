"""
Modelos del Asistente IA de la Consola de Administración, automatizaciones de
Telegram/WhatsApp del operador y dispositivos móviles de la APK TittanAdmin.

Todo vive en el esquema `public` (ESQUEMA_PLATAFORMA) junto al registro de
empresas y el equipo de la consola: nunca dentro del esquema de un cliente.
"""
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, JSON, String, Text, func

from app.core.tenant import ESQUEMA_PLATAFORMA
from app.infrastructure.models.base import Base, TimestampMixin


class AdminBotConversacion(Base, TimestampMixin):
    """Conversación de un miembro del equipo de la consola con el Bot IA Admin."""

    __tablename__ = "admin_bot_conversacion"
    __table_args__ = {"schema": ESQUEMA_PLATAFORMA}

    id = Column(Integer, primary_key=True, index=True)
    usuario = Column(String(80), nullable=False, index=True)
    canal = Column(String(20), nullable=False, default="WEB", index=True)  # WEB | APP | TELEGRAM | WHATSAPP
    chat_externo_id = Column(String(120), index=True)
    titulo = Column(String(200))
    ultimo_en = Column(DateTime, server_default=func.now(), index=True)
    # Acción destructiva propuesta que espera confirmación explícita del usuario.
    pendiente = Column(Text)


class AdminBotMensaje(Base, TimestampMixin):
    """Turnos de texto de la conversación del Bot IA Admin."""

    __tablename__ = "admin_bot_mensaje"
    __table_args__ = {"schema": ESQUEMA_PLATAFORMA}

    id = Column(Integer, primary_key=True, index=True)
    conversacion_id = Column(
        Integer,
        ForeignKey(f"{ESQUEMA_PLATAFORMA}.admin_bot_conversacion.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    rol = Column(String(12), nullable=False)  # usuario | asistente
    texto = Column(Text)
    canal = Column(String(20), default="WEB")


class AdminBotAccion(Base, TimestampMixin):
    """Bitácora de cada herramienta consultada o ejecutada por el Bot IA Admin."""

    __tablename__ = "admin_bot_accion"
    __table_args__ = {"schema": ESQUEMA_PLATAFORMA}

    id = Column(Integer, primary_key=True, index=True)
    conversacion_id = Column(
        Integer,
        ForeignKey(f"{ESQUEMA_PLATAFORMA}.admin_bot_conversacion.id", ondelete="SET NULL"),
        index=True,
    )
    usuario = Column(String(80), nullable=False, index=True)
    canal = Column(String(20), default="WEB")
    herramienta = Column(String(80), nullable=False, index=True)
    argumentos = Column(Text)
    confirmada = Column(Boolean, default=False)
    exito = Column(Boolean, default=False)
    resultado = Column(Text)


class AdminMensajeriaCanal(Base, TimestampMixin):
    """Destinatario o grupo del operador para alertas y peticiones por Telegram / WhatsApp.

    Si `usuario_consola` está asignado y `permite_peticiones=True`, esa persona
    puede escribirle directamente al bot desde Telegram o WhatsApp y el servidor
    lo atiende exactamente con los permisos de su rol en `plataforma_miembro`.
    """

    __tablename__ = "admin_mensajeria_canal"
    __table_args__ = {"schema": ESQUEMA_PLATAFORMA}

    id = Column(Integer, primary_key=True, index=True)
    alias = Column(String(120), nullable=False)
    tipo = Column(String(24), nullable=False, default="PERSONA")  # PERSONA | GRUPO_TELEGRAM
    # Username en `plataforma_miembro` para peticiones bidireccionales autenticadas.
    usuario_consola = Column(String(80), index=True)
    telefono = Column(String(40), index=True)
    telegram_usuario = Column(String(80))
    telegram_chat_id = Column(String(64), index=True)
    telegram_titulo = Column(String(160))
    token_vinculo = Column(String(40), unique=True, index=True)
    permite_peticiones = Column(Boolean, default=True, nullable=False)
    activo = Column(Boolean, default=True, nullable=False)


class AdminAutomatizacion(Base, TimestampMixin):
    """Regla programada o de alerta de estatus hacia Telegram / WhatsApp."""

    __tablename__ = "admin_automatizacion"
    __table_args__ = {"schema": ESQUEMA_PLATAFORMA}

    id = Column(Integer, primary_key=True, index=True)
    nombre = Column(String(160), nullable=False)
    descripcion = Column(String(400))
    # RESUMEN_PLATAFORMA | ALERTA_FALLOS | ALERTA_SOPORTE | ALERTA_CARTERA | PROMPT_IA
    tipo = Column(String(32), nullable=False, default="RESUMEN_PLATAFORMA")
    canal = Column(String(20), nullable=False, default="TELEGRAM")  # TELEGRAM | WHATSAPP | AMBOS
    destinatario_ids = Column(JSON, default=list)
    # CADA_HORA | CADA_4_HORAS | DIARIA | SEMANAL | ALERTA_EVENTO
    frecuencia = Column(String(24), nullable=False, default="DIARIA")
    hora_colombia = Column(String(5), default="08:00")  # HH:MM en zona America/Bogota
    dias_semana = Column(JSON, default=list)            # [0..6] (0=lunes)
    prompt_personalizado = Column(Text)
    solo_si_hay_novedades = Column(Boolean, default=False, nullable=False)
    activo = Column(Boolean, default=True, nullable=False, index=True)
    creado_por = Column(String(80), nullable=False)
    ultima_ejecucion = Column(DateTime)
    ultimo_estado = Column(String(24))                  # ENVIADO | ERROR | OMITIDO
    ultimo_error = Column(String(400))


class AdminAutomatizacionLog(Base, TimestampMixin):
    """Registro de cada envío automático o manual desde la consola."""

    __tablename__ = "admin_automatizacion_log"
    __table_args__ = {"schema": ESQUEMA_PLATAFORMA}

    id = Column(Integer, primary_key=True, index=True)
    automatizacion_id = Column(
        Integer,
        ForeignKey(f"{ESQUEMA_PLATAFORMA}.admin_automatizacion.id", ondelete="SET NULL"),
        index=True,
    )
    canal = Column(String(20), nullable=False)
    destinatario_alias = Column(String(120), nullable=False)
    tipo = Column(String(32), nullable=False)
    estado = Column(String(20), nullable=False)  # ENVIADO | ERROR | OMITIDO
    resumen = Column(Text)
    error = Column(String(400))


class AdminMovilDispositivo(Base, TimestampMixin):
    """Teléfono Android vinculado a la APK exclusiva TittanAdmin.

    Sesión de 30 días renovable y revocable en cualquier momento; estrictamente
    para miembros activos de la consola del operador.
    """

    __tablename__ = "admin_movil_dispositivo"
    __table_args__ = {"schema": ESQUEMA_PLATAFORMA}

    id = Column(Integer, primary_key=True, index=True)
    usuario = Column(String(80), nullable=False, index=True)
    empresa_codigo = Column(String(40), nullable=False)
    nombre = Column(String(120), nullable=False)
    modelo = Column(String(120))
    version_app = Column(String(30))
    huella = Column(String(64), unique=True, nullable=False, index=True)
    huella_anterior = Column(String(64), index=True)
    huella_clave = Column(String(16), nullable=False)
    ultimo_uso = Column(DateTime(timezone=True), nullable=False)
    vence = Column(DateTime(timezone=True), nullable=False)
    revocado_en = Column(DateTime(timezone=True))
    motivo = Column(String(200))
