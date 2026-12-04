from pydantic_settings import BaseSettings
from pydantic import field_validator
from typing import List
from functools import lru_cache


class Settings(BaseSettings):
    PROJECT_NAME: str = "Control de Inventarios"
    VERSION: str = "1.0.0"
    API_V1_PREFIX: str = "/api/v1"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True
    LOG_LEVEL: str = "INFO"

    DATABASE_URL: str = "postgresql+asyncpg://ci_user:ci_pass@localhost:5432/control_inventarios"
    DATABASE_POOL_SIZE: int = 20
    DATABASE_MAX_OVERFLOW: int = 40

    REDIS_URL: str = "redis://localhost:6379/0"
    # Las sesiones van en su propia base lógica de Redis: así una carga de
    # caché nunca puede expulsar la sesión de alguien que está trabajando.
    # Vacío = la misma instancia de REDIS_URL, base 1.
    REDIS_SESIONES_URL: str = ""

    @property
    def redis_sesiones_url(self) -> str:
        if self.REDIS_SESIONES_URL:
            return self.REDIS_SESIONES_URL
        base = self.REDIS_URL.rsplit("/", 1)[0] if self.REDIS_URL.rsplit("/", 1)[-1].isdigit() else self.REDIS_URL.rstrip("/")
        return base + "/1"

    SECRET_KEY: str = "change-me-in-production"
    ALGORITHM: str = "HS256"
    # El token dura lo mismo que el tope absoluto de la sesión; lo que de verdad
    # la cierra antes es la inactividad, que se controla en el servidor
    # (core/sesiones.py).
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 720
    REFRESH_TOKEN_EXPIRE_DAYS: int = 1
    SESION_INACTIVIDAD_MIN: int = 10
    SESION_MAXIMA_HORAS: int = 12

    @field_validator("SECRET_KEY")
    @classmethod
    def clave_de_firma_segura(cls, v):
        # Con la clave de ejemplo o una corta, cualquiera que la adivine firma
        # tokens de administrador de cualquier empresa. En producción no arranca.
        import os
        if os.getenv("ENVIRONMENT", "development") != "development" and (
                v.startswith("change-me-in-production") or len(v) < 32):
            raise ValueError("SECRET_KEY debe ser aleatoria y de al menos 32 caracteres en producción")
        return v

    CORS_ORIGINS: List[str] = ["http://localhost:5173", "http://localhost:3000"]

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, v):
        if isinstance(v, str):
            return [origin.strip() for origin in v.split(",")]
        return v

    UPLOAD_DIR: str = "uploads"
    MAX_UPLOAD_SIZE_MB: int = 10

    # Asistente de reuniones del CRM. Sin clave, la función responde que no
    # está configurada en vez de fallar a mitad de una reunión. Los modelos van
    # en variables porque OpenAI los renombra y retira (los gpt-4o-*transcribe
    # se apagan el 26 de febrero de 2027).
    # «exigir» (por omisión) niega con 403 lo que el perfil no permite;
    # «observar» solo lo anota en el registro. Es el interruptor de emergencia
    # si una pantalla legítima resulta pidiendo algo que su perfil no tiene.
    PERMISOS_PERFIL_MODO: str = "exigir"

    # Módulos que carga este servidor, separados por coma con las claves de
    # core/modulos.py («eam,wms»). Vacío = todos. Ver core/modulos_servidor.py.
    MODULOS_SERVIDOR: str = ""

    # Toda petición que tarde esto o más deja una línea «LENTA» en el registro
    # (core/peticiones_lentas.py). 0 = no medir.
    PETICION_LENTA_MS: int = 1000

    # ── Envío de informes (bots de TittanWare, uno para todos los clientes) ────
    # Sin token el canal queda apagado y la pantalla lo dice; no rompe nada.
    TELEGRAM_BOT_TOKEN: str = ""
    WHATSAPP_TOKEN: str = ""
    WHATSAPP_NUMERO_ID: str = ""
    WHATSAPP_PLANTILLA: str = ""      # plantilla aprobada por Meta con encabezado de documento
    WHATSAPP_PLANTILLA_TEXTO: str = ""  # plantilla aprobada por Meta con 1 parámetro de texto
    WHATSAPP_IDIOMA: str = "es"
    WHATSAPP_WEBHOOK_TOKEN: str = ""  # token de verificación del webhook entrante de Meta Cloud API
    SMTP_HOST: str = ""
    SMTP_PUERTO: int = 587
    SMTP_USUARIO: str = ""
    SMTP_CLAVE: str = ""
    CORREO_REMITENTE: str = ""        # p. ej. no_reply@tittanware.com
    CORREO_NOMBRE: str = "TittanWare"

    # ── TittanBot ────────────────────────────────────────────────────────────
    # Sin clave el bot queda apagado y la burbuja lo dice; no rompe nada.
    TITTANBOT_API_KEY: str = ""
    # Consultar, armar reportes y llevar flujos con confirmación no pide el
    # modelo más capaz: Haiku 5.5 lo hace bien a una fracción del costo
    # (US$0,10 / 0,50 por millón de tokens, frente a 4 / 20 de Opus 5.5).
    # Se sube a claude-sonnet-5-5 desde .env.prod si las respuestas se quedan cortas.
    TITTANBOT_MODELO: str = "claude-haiku-5-5"
    # Esfuerzo de razonamiento: «low» para charla y consultas es suficiente y
    # mucho más barato; se sube si las respuestas se quedan cortas.
    TITTANBOT_ESFUERZO: str = "low"
    # ── ERP · Factura asistida por IA ──
    # Usa la misma clave de Anthropic que TittanBot. Leer una factura y llenar el
    # formulario pide precisión en cifras: va con Opus 5.5 y esfuerzo medio.
    ERP_IA_MODELO: str = "claude-opus-5-5"
    ERP_IA_ESFUERZO: str = "medium"
    # Proveedor de la lectura de facturas: «anthropic» (TITTANBOT_API_KEY y
    # ERP_IA_MODELO) u «openai» (OPENAI_API_KEY y ERP_IA_MODELO_OPENAI; vacío
    # usa OPENAI_MODELO_EXTRACCION, el mismo de las reuniones del CRM).
    ERP_IA_PROVEEDOR: str = "anthropic"
    ERP_IA_MODELO_OPENAI: str = ""
    ERP_IA_MAX_MB: int = 10                 # tamaño máximo del archivo que se lee
    TITTANBOT_TOPE_DIA: int = 120          # mensajes por usuario al día
    TITTANBOT_TOPE_EMPRESA_DIA: int = 2000  # mensajes por empresa al día
    TITTANBOT_MAX_VUELTAS: int = 8          # herramientas encadenadas por mensaje

    # ── Bot IA de la Consola de Administración (multi-proveedor: Gemini / Claude) ──
    # «auto» prioriza Google Gemini si GEMINI_API_KEY está configurada y cae a
    # Anthropic (TITTANBOT_API_KEY) en caso contrario.
    GEMINI_API_KEY: str = ""
    ADMIN_BOT_PROVEEDOR: str = "auto"                   # auto | gemini | anthropic
    ADMIN_BOT_MODELO_GEMINI: str = "gemini-2.5-pro"     # o gemini-2.5-flash, gemini-3-pro
    ADMIN_BOT_MODELO_ANTHROPIC: str = "claude-sonnet-5-5"
    ADMIN_BOT_ESFUERZO: str = "medium"
    ADMIN_BOT_MAX_VUELTAS: int = 10
    ADMIN_BOT_TOPE_DIA: int = 300                       # mensajes por operador al día
    OPENAI_API_KEY: str = ""
    OPENAI_MODELO_TRANSCRIPCION: str = "gpt-transcribe"
    OPENAI_MODELO_VIVO: str = "gpt-live-transcribe"
    OPENAI_MODELO_EXTRACCION: str = "gpt-6-astra"
    # El bot que entra a las reuniones virtuales (Vexa autoalojado, en su propio
    # servidor). Vacío = sin bot: las reuniones virtuales se graban desde la
    # aplicación o se sube la grabación.
    VEXA_URL: str = ""
    VEXA_API_KEY: str = ""
    # Cuánto espera el bot a que lo admitan antes de rendirse (min).
    VEXA_ESPERA_ADMISION_MIN: int = 15

    SAP_HOST: str = ""
    SAP_PORT: int = 443
    SAP_CLIENT: str = "100"
    SAP_USER: str = ""
    SAP_PASSWORD: str = ""
    SAP_ENABLED: bool = False

    # ── TMS · Motor de rutas Valhalla (geocercas en corredor) ────────────────
    # Vacío = apagado sin afectar el resto de la aplicación; los endpoints de
    # generación de trazado responden 503 con mensaje claro.
    VALHALLA_URL: str = ""
    VALHALLA_TIMEOUT_S: float = 15.0

    class Config:
        env_file = ".env"
        case_sensitive = True


@lru_cache()
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
