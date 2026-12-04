"""Centro de alertas TMS: modelo DDL, motor de reglas SQL agregadas, escalamiento y notificaciones.

Principios de diseño:
- Una sola consulta SQL agregada por regla (nunca recorre viajes en Python) para
  responder en < 5 s incluso con miles de viajes y eventos.
- Las plantillas sugeridas se siembran DESACTIVADAS (`activa = false`) en empresas
  existentes: no generan alertas sorpresa hasta que el administrador las activa.
- Deduplicación por `clave_dedup` + ventana `silencio_min`.
- Cierre automático cuando la condición desaparece solo para alertas en estado `NUEVA`
  (una alerta ya reconocida por un operador no se cierra sola).
- Escalamiento automático al vencer `vence_sla_en`.
- Notificaciones reutilizando `app.core.mensajeria` (correo, Telegram, WhatsApp con
  plantilla aprobada) + campana in-app.
- Ciclo cada 60 s con candado en Redis para ejecutarse en un único proceso entre
  los 4 workers de Uvicorn.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

log = logging.getLogger(__name__)

INTERVALO_ALERTAS_S = 60
CANDADO_REDIS_CLAVE = "tw:tms:alertas:candado"
CANDADO_REDIS_TTL_S = 55

ESTADOS_ALERTA = ("NUEVA", "RECONOCIDA", "EN_GESTION", "CERRADA", "DESCARTADA")
ESTADOS_ABIERTOS = ("NUEVA", "RECONOCIDA", "EN_GESTION")

TIPOS_ALERTA_NUEVOS = (
    "SOSPECHA_DESVIO",
    "DESVIO_CONFIRMADO",
    "REINCORPORACION",
    "RETROCESO",
    "GPS_SIN_COMUNICACION",
    "DETENCION_PROLONGADA",
    "SIN_POD",
    "DOCUMENTOS_INCOMPLETOS",
)

# Plantillas sugeridas: nacen SIEMPRE con activa = false en empresas existentes.
PLANTILLAS_REGLAS: Tuple[Dict[str, Any], ...] = (
    {
        "tipo": "RETRASO_VIAJE",
        "nombre": "Retraso sobre hora programada de entrega",
        "severidad": "ALTA",
        "umbral": {"tolerancia_min": 30},
        "silencio_min": 60,
        "sla_reconocer_min": 20,
        "sla_cerrar_min": 120,
        "nota_disponibilidad": None,
    },
    {
        "tipo": "SIN_GPS",
        "nombre": "Sin reporte GPS ni eventos recientes",
        "severidad": "ALTA",
        "umbral": {"minutos_sin_senal": 30},
        "silencio_min": 30,
        "sla_reconocer_min": 15,
        "sla_cerrar_min": 90,
        "nota_disponibilidad": "Unificado con GPS_SIN_COMUNICACION de geocercas.",
    },
    {
        "tipo": "VELOCIDAD_EXCESIVA",
        "nombre": "Exceso de velocidad sostenido",
        "severidad": "MEDIA",
        "umbral": {"velocidad_max_kmh": 85, "min_posiciones": 2, "ventana_min": 15},
        "silencio_min": 30,
        "sla_reconocer_min": 15,
        "sla_cerrar_min": 60,
        "nota_disponibilidad": None,
    },
    {
        "tipo": "VENCIMIENTO_DOCUMENTO",
        "nombre": "Licencias y documentos próximos a vencer o vencidos",
        "severidad": "ALTA",
        "umbral": {"dias_anticipacion": 15, "bloquear_despacho": False},
        "silencio_min": 720,
        "sla_reconocer_min": 120,
        "sla_cerrar_min": 1440,
        "nota_disponibilidad": None,
    },
    {
        "tipo": "VEHICULO_FUERA_SERVICIO",
        "nombre": "Vehículo asignado fuera de servicio o con OT crítica en GA",
        "severidad": "CRITICA",
        "umbral": {"incluir_ot_critica_ga": True},
        "silencio_min": 120,
        "sla_reconocer_min": 15,
        "sla_cerrar_min": 120,
        "nota_disponibilidad": "Cruza tms_vehiculo con eam_orden_trabajo (prioridad CRITICA/EMERGENCIA).",
    },
    {
        "tipo": "CONDUCTOR_SIN_DESCANSO",
        "nombre": "Exceso de horas continuas de conducción",
        "severidad": "ALTA",
        "umbral": {"horas_continuas_max": 8, "horas_diarias_max": 10},
        "silencio_min": 120,
        "sla_reconocer_min": 30,
        "sla_cerrar_min": 120,
        "nota_disponibilidad": (
            "Desactivada por falta de registro de jornada del conductor en el sistema "
            "(ver TMSPlaneacion). Se activará cuando exista telemetría continua de conducción."
        ),
    },
    {
        "tipo": "DETENCION_PROLONGADA",
        "nombre": "Detención prolongada fuera de parada autorizada",
        "severidad": "MEDIA",
        "umbral": {"minutos_detencion": 45, "velocidad_max_kmh": 3},
        "silencio_min": 60,
        "sla_reconocer_min": 20,
        "sla_cerrar_min": 120,
        "nota_disponibilidad": None,
    },
    {
        "tipo": "SIN_POD",
        "nombre": "Viaje entregado sin prueba de entrega (POD)",
        "severidad": "MEDIA",
        "umbral": {"horas_limite": 24},
        "silencio_min": 360,
        "sla_reconocer_min": 120,
        "sla_cerrar_min": 720,
        "nota_disponibilidad": None,
    },
    {
        "tipo": "DOCUMENTOS_INCOMPLETOS",
        "nombre": "Viaje despachado sin remesa o manifiesto adjunto",
        "severidad": "ALTA",
        "umbral": {"requeridos": ["REMESA", "MANIFIESTO"]},
        "silencio_min": 180,
        "sla_reconocer_min": 30,
        "sla_cerrar_min": 180,
        "nota_disponibilidad": None,
    },
)

CAUSAS_CIERRE_BASE: Tuple[Tuple[Optional[str], str, str], ...] = (
    (None, "FALSA_ALARMA", "Falsa alarma / ruido de telemetría"),
    (None, "SOLUCIONADO_OPERACION", "Situación resuelta por operación"),
    ("RETRASO_VIAJE", "TRAFICO_CLIMA", "Tráfico pesado o condiciones climáticas"),
    ("RETRASO_VIAJE", "ESPERA_CARGUE_DESCARGUE", "Demora en planta de cargue o descargue"),
    ("SIN_GPS", "ZONA_SIN_COBERTURA", "Zona sin cobertura celular"),
    ("SIN_GPS", "EQUIPO_REINICIADO", "Equipo GPS reiniciado o reportando nuevamente"),
    ("DESVIO_CONFIRMADO", "DESVIO_AUTORIZADO", "Desvío autorizado por tráfico o cierre vial"),
    ("VEHICULO_FUERA_SERVICIO", "VEHICULO_REASIGNADO", "Vehículo reasignado o liberado por mantenimiento"),
    ("VENCIMIENTO_DOCUMENTO", "DOCUMENTO_RENOVADO", "Documento renovado y cargado al sistema"),
    ("SIN_POD", "POD_CARGADO", "Prueba de entrega cargada"),
)


async def asegurar_tablas_centro_alertas(conn: AsyncConnection) -> None:
    """Migración idempotente del Centro de Alertas TMS (funciona con o sin PostGIS)."""
    enum_existe = (await conn.execute(text(
        "SELECT 1 FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace "
        "WHERE t.typname = 'tms_tipo_alerta_enum' AND n.nspname = current_schema()"
    ))).scalar_one_or_none()
    if enum_existe:
        for val in TIPOS_ALERTA_NUEVOS:
            await conn.execute(text(
                f"ALTER TYPE tms_tipo_alerta_enum ADD VALUE IF NOT EXISTS '{val}'"
            ))

    # Columnas nuevas en `tms_alerta` (no destructivo; mantiene `leida`)
    alerta_existe = (await conn.execute(text("SELECT to_regclass('tms_alerta')"))).scalar_one_or_none()
    if alerta_existe is not None:
        for sql in (
            "ALTER TABLE tms_alerta ADD COLUMN IF NOT EXISTS estado VARCHAR(20) NOT NULL DEFAULT 'NUEVA'",
            "ALTER TABLE tms_alerta ADD COLUMN IF NOT EXISTS responsable_id INTEGER REFERENCES usuarios(id)",
            "ALTER TABLE tms_alerta ADD COLUMN IF NOT EXISTS reconocida_en TIMESTAMPTZ",
            "ALTER TABLE tms_alerta ADD COLUMN IF NOT EXISTS reconocida_por_id INTEGER REFERENCES usuarios(id)",
            "ALTER TABLE tms_alerta ADD COLUMN IF NOT EXISTS cerrada_en TIMESTAMPTZ",
            "ALTER TABLE tms_alerta ADD COLUMN IF NOT EXISTS cerrada_por_id INTEGER REFERENCES usuarios(id)",
            "ALTER TABLE tms_alerta ADD COLUMN IF NOT EXISTS causa_cierre_id INTEGER",
            "ALTER TABLE tms_alerta ADD COLUMN IF NOT EXISTS comentario_cierre TEXT",
            "ALTER TABLE tms_alerta ADD COLUMN IF NOT EXISTS regla_id INTEGER",
            "ALTER TABLE tms_alerta ADD COLUMN IF NOT EXISTS clave_dedup VARCHAR(160)",
            "ALTER TABLE tms_alerta ADD COLUMN IF NOT EXISTS vence_sla_en TIMESTAMPTZ",
            "ALTER TABLE tms_alerta ADD COLUMN IF NOT EXISTS escalada BOOLEAN NOT NULL DEFAULT false",
            "ALTER TABLE tms_alerta ADD COLUMN IF NOT EXISTS nivel_escalamiento INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE tms_alerta ADD COLUMN IF NOT EXISTS datos TEXT",
            "CREATE INDEX IF NOT EXISTS ix_tms_alerta_estado ON tms_alerta (estado)",
            "CREATE INDEX IF NOT EXISTS ix_tms_alerta_dedup ON tms_alerta (clave_dedup)",
            "CREATE INDEX IF NOT EXISTS ix_tms_alerta_sla ON tms_alerta (vence_sla_en)",
        ):
            await conn.execute(text(sql))

    await conn.execute(text("""
        CREATE TABLE IF NOT EXISTS tms_regla_alerta (
            id                  SERIAL PRIMARY KEY,
            tipo                VARCHAR(40) NOT NULL,
            nombre              VARCHAR(200) NOT NULL,
            activa              BOOLEAN NOT NULL DEFAULT false,
            severidad           VARCHAR(20) NOT NULL DEFAULT 'MEDIA',
            umbral              JSONB NOT NULL DEFAULT '{}'::jsonb,
            alcance             JSONB NOT NULL DEFAULT '{}'::jsonb,
            horario             JSONB NOT NULL DEFAULT '{}'::jsonb,
            silencio_min        INTEGER NOT NULL DEFAULT 30,
            sla_reconocer_min   INTEGER NOT NULL DEFAULT 20,
            sla_cerrar_min      INTEGER NOT NULL DEFAULT 120,
            escalar_a           JSONB NOT NULL DEFAULT '[]'::jsonb,
            canales             JSONB NOT NULL DEFAULT '{"app": true}'::jsonb,
            es_plantilla        BOOLEAN NOT NULL DEFAULT false,
            nota_disponibilidad TEXT,
            created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at          TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """))
    await conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_tms_regla_alerta_tipo ON tms_regla_alerta (tipo, activa)"
    ))

    await conn.execute(text("""
        CREATE TABLE IF NOT EXISTS tms_causa_cierre (
            id          SERIAL PRIMARY KEY,
            tipo_alerta VARCHAR(40),
            codigo      VARCHAR(60) NOT NULL UNIQUE,
            nombre      VARCHAR(200) NOT NULL,
            activo      BOOLEAN NOT NULL DEFAULT true,
            created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """))

    await conn.execute(text("""
        CREATE TABLE IF NOT EXISTS tms_alerta_gestion (
            id         BIGSERIAL PRIMARY KEY,
            alerta_id  INTEGER NOT NULL REFERENCES tms_alerta(id) ON DELETE CASCADE,
            usuario_id INTEGER REFERENCES usuarios(id),
            accion     VARCHAR(35) NOT NULL,
            texto      TEXT,
            adjunto_id INTEGER,
            creado_en  TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """))
    await conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_tms_alerta_gestion_alerta ON tms_alerta_gestion (alerta_id, creado_en DESC)"
    ))

    await conn.execute(text("""
        CREATE TABLE IF NOT EXISTS tms_alerta_preferencia_usuario (
            usuario_id       INTEGER PRIMARY KEY REFERENCES usuarios(id) ON DELETE CASCADE,
            severidades      JSONB NOT NULL DEFAULT '["CRITICA","ALTA","MEDIA"]'::jsonb,
            canales          JSONB NOT NULL DEFAULT '{"app": true, "correo": false, "telegram": false, "whatsapp": false}'::jsonb,
            resumen_baja_min INTEGER NOT NULL DEFAULT 0,
            updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """))

    # Siembra idempotente de causas de cierre y plantillas de reglas DESACTIVADAS
    cnt_causas = (await conn.execute(text("SELECT count(*) FROM tms_causa_cierre"))).scalar() or 0
    if cnt_causas == 0:
        for tipo_a, cod, nom in CAUSAS_CIERRE_BASE:
            await conn.execute(
                text("""
                    INSERT INTO tms_causa_cierre (tipo_alerta, codigo, nombre, activo)
                    VALUES (:tipo, :cod, :nom, true)
                    ON CONFLICT (codigo) DO NOTHING
                """),
                {"tipo": tipo_a, "cod": cod, "nom": nom},
            )

    cnt_reglas = (await conn.execute(text("SELECT count(*) FROM tms_regla_alerta"))).scalar() or 0
    if cnt_reglas == 0:
        for p in PLANTILLAS_REGLAS:
            await conn.execute(
                text("""
                    INSERT INTO tms_regla_alerta (
                        tipo, nombre, activa, severidad, umbral, alcance, horario,
                        silencio_min, sla_reconocer_min, sla_cerrar_min,
                        escalar_a, canales, es_plantilla, nota_disponibilidad
                    )
                    VALUES (
                        :tipo, :nombre, false, :sev, CAST(:umbral AS jsonb), '{}'::jsonb, '{}'::jsonb,
                        :sil, :sla_r, :sla_c, '[]'::jsonb, '{"app": true}'::jsonb, true, :nota
                    )
                """),
                {
                    "tipo": p["tipo"],
                    "nombre": p["nombre"],
                    "sev": p["severidad"],
                    "umbral": json.dumps(p["umbral"]),
                    "sil": p["silencio_min"],
                    "sla_r": p["sla_reconocer_min"],
                    "sla_c": p["sla_cerrar_min"],
                    "nota": p["nota_disponibilidad"],
                },
            )


def dentro_de_horario(horario: Optional[Dict[str, Any]], ahora: datetime) -> bool:
    """Verifica si `ahora` cae dentro del horario configurado (`dias`, `hora_inicio`, `hora_fin`)."""
    if not horario or not isinstance(horario, dict):
        return True
    # Convertir a hora Colombia (UTC-5) si viene en UTC
    local = ahora.astimezone(timezone(timedelta(hours=-5)))
    dias = horario.get("dias")
    if isinstance(dias, list) and len(dias) > 0:
        if local.weekday() not in [int(d) for d in dias]:
            return False
    h_ini = horario.get("hora_inicio")
    h_fin = horario.get("hora_fin")
    if h_ini and h_fin:
        actual_hm = local.strftime("%H:%M")
        if h_ini <= h_fin:
            return h_ini <= actual_hm <= h_fin
        # Horario nocturno que cruza medianoche (ej. 22:00 a 06:00)
        return actual_hm >= h_ini or actual_hm <= h_fin
    return True


async def _notificar_alerta(
    db: AsyncSession,
    *,
    alerta_id: int,
    tipo: str,
    nivel: str,
    mensaje: str,
    canales: Optional[Dict[str, Any]],
    escalada: bool = False,
) -> Dict[str, Any]:
    """Despacha notificaciones por los canales activos de la regla usando `core/mensajeria`."""
    from app.core import mensajeria
    from app.core.config import settings

    canales_eff = canales or {"app": True}
    enlace = f"/tms/alertas?alerta={alerta_id}"
    prefijo = "[ESCALAMIENTO TMS]" if escalada else f"[TMS · {nivel}]"
    cuerpo = f"{prefijo} {tipo.replace('_', ' ')}\n{mensaje}\nVer detalle: {enlace}"
    resultado: Dict[str, Any] = {"enviados": [], "omitidos": []}

    # 1. Correo SMTP
    if canales_eff.get("correo"):
        correos = canales_eff.get("destinatarios_correo") or []
        if not correos:
            resultado["omitidos"].append({"canal": "correo", "motivo": "sin_destinatarios"})
        elif not mensajeria.canales()["CORREO"]:
            resultado["omitidos"].append({"canal": "correo", "motivo": "smtp_no_configurado"})
        else:
            for dest in correos:
                try:
                    await mensajeria.correo_texto(dest, f"{prefijo} {tipo}", cuerpo)
                    resultado["enviados"].append({"canal": "correo", "destino": dest})
                except Exception as exc:
                    resultado["omitidos"].append({"canal": "correo", "destino": dest, "motivo": str(exc)})

    # 2. Telegram
    if canales_eff.get("telegram"):
        chats = canales_eff.get("destinatarios_telegram") or []
        if not chats:
            resultado["omitidos"].append({"canal": "telegram", "motivo": "sin_destinatarios"})
        elif not mensajeria.canales()["TELEGRAM"]:
            resultado["omitidos"].append({"canal": "telegram", "motivo": "bot_no_configurado"})
        else:
            for cid in chats:
                try:
                    await mensajeria.telegram_texto(str(cid), cuerpo)
                    resultado["enviados"].append({"canal": "telegram", "destino": str(cid)})
                except Exception as exc:
                    resultado["omitidos"].append({"canal": "telegram", "destino": str(cid), "motivo": str(exc)})

    # 3. WhatsApp (solo si existe plantilla aprobada `WHATSAPP_PLANTILLA_TEXTO`)
    if canales_eff.get("whatsapp"):
        tels = canales_eff.get("destinatarios_whatsapp") or []
        if not settings.WHATSAPP_PLANTILLA_TEXTO:
            resultado["omitidos"].append({
                "canal": "whatsapp",
                "motivo": "Sin plantilla aprobada configurada (WHATSAPP_PLANTILLA_TEXTO)",
            })
        elif not mensajeria.canales()["WHATSAPP"]:
            resultado["omitidos"].append({"canal": "whatsapp", "motivo": "whatsapp_no_configurado"})
        else:
            for tel in tels:
                try:
                    await mensajeria.whatsapp_texto(str(tel), cuerpo)
                    resultado["enviados"].append({"canal": "whatsapp", "destino": str(tel)})
                except Exception as exc:
                    resultado["omitidos"].append({"canal": "whatsapp", "destino": str(tel), "motivo": str(exc)})

    return resultado


async def crear_alerta_gestionada(
    db: AsyncSession,
    *,
    tipo: str,
    nivel: str,
    mensaje: str,
    clave_dedup: Optional[str] = None,
    viaje_id: Optional[int] = None,
    vehiculo_id: Optional[int] = None,
    conductor_id: Optional[int] = None,
    regla_id: Optional[int] = None,
    silencio_min: int = 30,
    sla_reconocer_min: int = 20,
    datos: Optional[Dict[str, Any]] = None,
    canales: Optional[Dict[str, Any]] = None,
    ahora: Optional[datetime] = None,
    notificar: bool = True,
) -> Tuple[Optional[int], bool]:
    """Crea una alerta en `tms_alerta` con deduplicación, silencio, SLA y bitácora.

    Devuelve `(alerta_id, creada_nueva)`.
    """
    existe = (await db.execute(text("SELECT to_regclass('tms_alerta')"))).scalar_one_or_none()
    if existe is None:
        return None, False

    ref = ahora or datetime.now(timezone.utc)
    if clave_dedup:
        # 1. ¿Ya hay una alerta abierta con la misma clave?
        abierta = (await db.execute(
            text("""
                SELECT id FROM tms_alerta
                WHERE clave_dedup = :clave
                  AND estado IN ('NUEVA', 'RECONOCIDA', 'EN_GESTION')
                LIMIT 1
            """),
            {"clave": clave_dedup},
        )).scalar_one_or_none()
        if abierta is not None:
            return int(abierta), False

        # 2. ¿Se cerró dentro de la ventana de silencio?
        if silencio_min > 0:
            corte = ref - timedelta(minutes=int(silencio_min))
            reciente = (await db.execute(
                text("""
                    SELECT id FROM tms_alerta
                    WHERE clave_dedup = :clave
                      AND COALESCE(cerrada_en, fecha_alerta) >= :corte
                    LIMIT 1
                """),
                {"clave": clave_dedup, "corte": corte},
            )).scalar_one_or_none()
            if reciente is not None:
                return int(reciente), False

    vence_sla = ref + timedelta(minutes=max(1, int(sla_reconocer_min))) if sla_reconocer_min else None

    alerta_id = (await db.execute(
        text("""
            INSERT INTO tms_alerta (
                tipo, nivel, mensaje, viaje_id, vehiculo_id, conductor_id,
                leida, fecha_alerta, estado, regla_id, clave_dedup,
                vence_sla_en, escalada, nivel_escalamiento, datos
            )
            VALUES (
                CAST(:tipo AS tms_tipo_alerta_enum),
                CAST(:nivel AS tms_nivel_alerta_enum),
                :msg, :vid, :veh, :cond,
                false, :ref, 'NUEVA', :rid, :dedup,
                :sla, false, 0, :datos
            )
            RETURNING id
        """),
        {
            "tipo": tipo,
            "nivel": nivel,
            "msg": mensaje[:500],
            "vid": viaje_id,
            "veh": vehiculo_id,
            "cond": conductor_id,
            "ref": ref,
            "rid": regla_id,
            "dedup": clave_dedup,
            "sla": vence_sla,
            "datos": json.dumps(datos or {}, ensure_ascii=False),
        },
    )).scalar_one()
    alerta_id = int(alerta_id)

    await db.execute(
        text("""
            INSERT INTO tms_alerta_gestion (alerta_id, usuario_id, accion, texto, creado_en)
            VALUES (:aid, NULL, 'CREADA', :txt, :ref)
        """),
        {"aid": alerta_id, "txt": mensaje[:400], "ref": ref},
    )

    if notificar and canales:
        await _notificar_alerta(
            db, alerta_id=alerta_id, tipo=tipo, nivel=nivel, mensaje=mensaje, canales=canales
        )

    return alerta_id, True


async def _tabla_existe(db: AsyncSession, nombre: str) -> bool:
    return (await db.execute(text("SELECT to_regclass(:n)"), {"n": nombre})).scalar_one_or_none() is not None


async def evaluar_regla_sql(
    db: AsyncSession,
    regla: Dict[str, Any],
    *,
    ahora: Optional[datetime] = None,
    simular: bool = False,
    dias_sim: int = 7,
) -> Dict[str, Any]:
    """Evalúa una regla con UNA consulta SQL agregada. En `simular=True` no inserta nada."""
    ref = ahora or datetime.now(timezone.utc)
    tipo = str(regla["tipo"])
    umbral = regla.get("umbral") or {}
    if isinstance(umbral, str):
        umbral = json.loads(umbral)
    horario = regla.get("horario") or {}
    if isinstance(horario, str):
        horario = json.loads(horario)

    if not simular and not dentro_de_horario(horario, ref):
        return {"regla_id": regla["id"], "tipo": tipo, "fuera_de_horario": True, "hallazgos": 0, "creadas": 0, "cerradas": 0}

    ventana_sim = ref - timedelta(days=max(1, int(dias_sim)))
    hallazgos: List[Dict[str, Any]] = []

    # ── 1. RETRASO_VIAJE ───────────────────────────────────────────────────────
    if tipo == "RETRASO_VIAJE":
        tol_min = int(umbral.get("tolerancia_min", 30))
        tiene_rest = await _tabla_existe(db, "tms_viaje_ruta_restante")
        join_rest = "LEFT JOIN tms_viaje_ruta_restante rr ON rr.viaje_id = v.id" if tiene_rest else ""
        eta_expr = (
            "COALESCE(rr.calculado_en + make_interval(secs => rr.duracion_s), :ref)"
            if tiene_rest else ":ref"
        )
        filtro_est = (
            "v.estado IN ('EN_TRANSITO', 'ENTREGADO') AND v.created_at >= :vsim"
            if simular else "v.estado = 'EN_TRANSITO'"
        )
        rows = (await db.execute(
            text(f"""
                SELECT v.id, v.codigo, v.vehiculo_id, v.conductor_hcm_id,
                       v.fecha_programada_entrega,
                       ROUND(EXTRACT(EPOCH FROM (
                           COALESCE(v.fecha_real_entrega, {eta_expr}) - v.fecha_programada_entrega
                       )) / 60.0) AS retraso_min
                FROM tms_viaje v
                {join_rest}
                WHERE v.deleted_at IS NULL
                  AND {filtro_est}
                  AND v.fecha_programada_entrega IS NOT NULL
                  AND COALESCE(v.fecha_real_entrega, {eta_expr}) > v.fecha_programada_entrega + make_interval(mins => :tol)
                LIMIT 200
            """),
            {"ref": ref, "tol": tol_min, "vsim": ventana_sim},
        )).all()
        for r in rows:
            hallazgos.append({
                "clave_dedup": f"RETRASO_VIAJE:viaje:{r[0]}",
                "viaje_id": int(r[0]),
                "vehiculo_id": r[2],
                "conductor_id": r[3],
                "mensaje": f"Viaje {r[1]} con retraso estimado de {int(r[5] or 0)} min (tolerancia {tol_min} min).",
                "datos": {"retraso_min": int(r[5] or 0), "umbral_min": tol_min, "codigo": r[1]},
            })

    # ── 2. SIN_GPS (unificado con GPS_SIN_COMUNICACION) ────────────────────────
    elif tipo in ("SIN_GPS", "GPS_SIN_COMUNICACION"):
        mins = int(umbral.get("minutos_sin_senal", 30))
        tiene_pos = await _tabla_existe(db, "tms_posicion_gps")
        sub_pos = (
            "(SELECT MAX(p.timestamp_dispositivo) FROM tms_posicion_gps p WHERE p.viaje_id = v.id AND p.calidad = 'VALIDO')"
            if tiene_pos else "NULL::timestamptz"
        )
        filtro_est = "v.estado IN ('EN_TRANSITO') AND v.created_at >= :vsim" if simular else "v.estado = 'EN_TRANSITO'"
        rows = (await db.execute(
            text(f"""
                WITH ult AS (
                    SELECT v.id, v.codigo, v.vehiculo_id, v.conductor_hcm_id,
                           GREATEST(
                               COALESCE({sub_pos}, '1970-01-01'::timestamptz),
                               COALESCE((SELECT MAX(e.timestamp) FROM tms_evento e WHERE e.viaje_id = v.id), '1970-01-01'::timestamptz),
                               COALESCE(v.fecha_real_cargue, v.created_at, '1970-01-01'::timestamptz)
                           ) AS ultimo_ts
                    FROM tms_viaje v
                    WHERE v.deleted_at IS NULL AND {filtro_est}
                )
                SELECT id, codigo, vehiculo_id, conductor_hcm_id,
                       ROUND(EXTRACT(EPOCH FROM (:ref - ultimo_ts)) / 60.0) AS mins_sin
                FROM ult
                WHERE ultimo_ts < :ref - make_interval(mins => :mins)
                LIMIT 200
            """),
            {"ref": ref, "mins": mins, "vsim": ventana_sim},
        )).all()
        for r in rows:
            hallazgos.append({
                "clave_dedup": f"SIN_GPS:viaje:{r[0]}",
                "viaje_id": int(r[0]),
                "vehiculo_id": r[2],
                "conductor_id": r[3],
                "mensaje": f"Viaje {r[1]} sin posición GPS ni eventos hace {int(r[4] or mins)} min (umbral {mins} min).",
                "datos": {"minutos_sin_senal": int(r[4] or mins), "umbral_min": mins, "codigo": r[1]},
            })

    # ── 3. VELOCIDAD_EXCESIVA ──────────────────────────────────────────────────
    elif tipo == "VELOCIDAD_EXCESIVA":
        vmax = float(umbral.get("velocidad_max_kmh", 85))
        min_pos = int(umbral.get("min_posiciones", 2))
        vent = int(umbral.get("ventana_min", 15))
        desde = ventana_sim if simular else ref - timedelta(minutes=vent)
        tiene_pos = await _tabla_existe(db, "tms_posicion_gps")
        if tiene_pos:
            sql_vel = """
                SELECT p.viaje_id, v.codigo, p.vehiculo_id, v.conductor_hcm_id,
                       COUNT(*) AS n_exc, MAX(p.velocidad_kmh) AS max_vel
                FROM tms_posicion_gps p
                JOIN tms_viaje v ON v.id = p.viaje_id
                WHERE p.calidad = 'VALIDO'
                  AND p.timestamp_dispositivo >= :desde
                  AND p.velocidad_kmh > :vmax
                  AND v.deleted_at IS NULL
                GROUP BY p.viaje_id, v.codigo, p.vehiculo_id, v.conductor_hcm_id
                HAVING COUNT(*) >= :min_pos
                LIMIT 200
            """
        else:
            sql_vel = """
                SELECT e.viaje_id, v.codigo, v.vehiculo_id, v.conductor_hcm_id,
                       COUNT(*) AS n_exc, MAX(e.velocidad_kmh) AS max_vel
                FROM tms_evento e
                JOIN tms_viaje v ON v.id = e.viaje_id
                WHERE e.timestamp >= :desde
                  AND e.velocidad_kmh > :vmax
                  AND v.deleted_at IS NULL
                GROUP BY e.viaje_id, v.codigo, v.vehiculo_id, v.conductor_hcm_id
                HAVING COUNT(*) >= :min_pos
                LIMIT 200
            """
        rows = (await db.execute(
            text(sql_vel), {"desde": desde, "vmax": vmax, "min_pos": min_pos}
        )).all()
        for r in rows:
            hallazgos.append({
                "clave_dedup": f"VELOCIDAD_EXCESIVA:viaje:{r[0]}",
                "viaje_id": int(r[0]),
                "vehiculo_id": r[2],
                "conductor_id": r[3],
                "mensaje": f"Viaje {r[1]} registró {float(r[5]):.0f} km/h ({int(r[4])} reportes > {vmax:.0f} km/h).",
                "datos": {"velocidad_max_medida": float(r[5]), "umbral_kmh": vmax, "reportes": int(r[4]), "codigo": r[1]},
            })

    # ── 4. VENCIMIENTO_DOCUMENTO (licencias HCM + docs conductor) ──────────────
    elif tipo == "VENCIMIENTO_DOCUMENTO":
        dias = int(umbral.get("dias_anticipacion", 15))
        limite = (ref + timedelta(days=dias)).date()
        if await _tabla_existe(db, "hcm_conductor"):
            rows = (await db.execute(
                text("""
                    SELECT c.id, c.num_licencia, c.fecha_vencimiento_licencia
                    FROM hcm_conductor c
                    WHERE c.activo = true
                      AND c.fecha_vencimiento_licencia IS NOT NULL
                      AND c.fecha_vencimiento_licencia <= :lim
                    LIMIT 200
                """),
                {"lim": limite},
            )).all()
            for r in rows:
                dias_rest = (r[2] - ref.date()).days
                est_txt = f"vencida hace {abs(dias_rest)} d" if dias_rest < 0 else f"vence en {dias_rest} d"
                hallazgos.append({
                    "clave_dedup": f"VENCIMIENTO_DOCUMENTO:licencia:{r[0]}",
                    "viaje_id": None,
                    "vehiculo_id": None,
                    "conductor_id": int(r[0]),
                    "mensaje": f"Licencia {r[1]} ({est_txt}, fecha {r[2]}).",
                    "datos": {"documento": "LICENCIA", "numero": r[1], "fecha_vencimiento": str(r[2]), "dias_restantes": dias_rest},
                })
        if await _tabla_existe(db, "hcm_conductor_documento"):
            rows_d = (await db.execute(
                text("""
                    SELECT d.id, d.conductor_id, d.tipo_documento, d.fecha_vencimiento
                    FROM hcm_conductor_documento d
                    WHERE d.fecha_vencimiento IS NOT NULL
                      AND d.fecha_vencimiento <= :lim
                    LIMIT 200
                """),
                {"lim": limite},
            )).all()
            for r in rows_d:
                dias_rest = (r[3] - ref.date()).days
                hallazgos.append({
                    "clave_dedup": f"VENCIMIENTO_DOCUMENTO:cond_doc:{r[0]}",
                    "viaje_id": None,
                    "vehiculo_id": None,
                    "conductor_id": int(r[1]),
                    "mensaje": f"Documento {r[2]} de conductor #{r[1]} vence {r[3]} ({dias_rest} d).",
                    "datos": {"documento": str(r[2]), "fecha_vencimiento": str(r[3]), "dias_restantes": dias_rest},
                })

    # ── 5. VEHICULO_FUERA_SERVICIO (tms_vehiculo + cruce OT crítica en GA) ─────
    elif tipo == "VEHICULO_FUERA_SERVICIO":
        incluir_ga = bool(umbral.get("incluir_ot_critica_ga", True))
        tiene_eam = incluir_ga and await _tabla_existe(db, "eam_orden_trabajo") and await _tabla_existe(db, "eam_activo")
        cond_ga = (
            """
            OR EXISTS (
                SELECT 1
                FROM eam_activo a
                JOIN eam_orden_trabajo ot ON ot.activo_id = a.id
                WHERE UPPER(TRIM(COALESCE(a.placa, ''))) = UPPER(TRIM(veh.placa))
                  AND ot.estado NOT IN ('COMPLETADA', 'CERRADA', 'CANCELADA')
                  AND UPPER(COALESCE(ot.prioridad, '')) IN ('CRITICA', 'EMERGENCIA')
            )
            """
            if tiene_eam else ""
        )
        rows = (await db.execute(
            text(f"""
                SELECT v.id, v.codigo, veh.id AS veh_id, veh.placa, veh.estado::text
                FROM tms_viaje v
                JOIN tms_vehiculo veh ON veh.id = v.vehiculo_id
                WHERE v.deleted_at IS NULL
                  AND v.estado IN ('PROGRAMADO', 'ASIGNADO', 'EN_TRANSITO')
                  AND (
                      veh.estado::text IN ('FUERA_SERVICIO', 'EN_MANTENIMIENTO')
                      {cond_ga}
                  )
                LIMIT 200
            """),
        )).all()
        for r in rows:
            hallazgos.append({
                "clave_dedup": f"VEHICULO_FUERA_SERVICIO:viaje:{r[0]}:veh:{r[2]}",
                "viaje_id": int(r[0]),
                "vehiculo_id": int(r[2]),
                "conductor_id": None,
                "mensaje": f"Viaje {r[1]} tiene asignado vehículo {r[3]} ({r[4]} o con OT crítica abierta en GA).",
                "datos": {"placa": r[3], "estado_vehiculo": r[4], "codigo": r[1]},
            })

    # ── 6. CONDUCTOR_SIN_DESCANSO (sin registro de jornada: no inventa horas) ──
    elif tipo == "CONDUCTOR_SIN_DESCANSO":
        return {
            "regla_id": regla["id"],
            "tipo": tipo,
            "hallazgos": 0,
            "creadas": 0,
            "cerradas": 0,
            "ejemplos": [],
            "nota": "Sin registro de jornada de conducción disponible; no se generan alertas estimadas.",
        }

    # ── 7. DETENCION_PROLONGADA ────────────────────────────────────────────────
    elif tipo == "DETENCION_PROLONGADA":
        mins_det = int(umbral.get("minutos_detencion", 45))
        vmax_det = float(umbral.get("velocidad_max_kmh", 3))
        if await _tabla_existe(db, "tms_posicion_gps"):
            rows = (await db.execute(
                text("""
                    WITH mov AS (
                        SELECT p.viaje_id, v.codigo, v.vehiculo_id, v.conductor_hcm_id,
                               MAX(p.timestamp_dispositivo) FILTER (WHERE COALESCE(p.velocidad_kmh, 0) > :vmax) AS ult_mov,
                               MAX(p.timestamp_dispositivo) AS ult_pos,
                               MIN(p.timestamp_dispositivo) AS pri_pos
                        FROM tms_posicion_gps p
                        JOIN tms_viaje v ON v.id = p.viaje_id
                        WHERE v.estado = 'EN_TRANSITO' AND v.deleted_at IS NULL AND p.calidad = 'VALIDO'
                        GROUP BY p.viaje_id, v.codigo, v.vehiculo_id, v.conductor_hcm_id
                    )
                    SELECT viaje_id, codigo, vehiculo_id, conductor_hcm_id,
                           ROUND(EXTRACT(EPOCH FROM (ult_pos - COALESCE(ult_mov, pri_pos))) / 60.0) AS mins_det
                    FROM mov
                    WHERE EXTRACT(EPOCH FROM (ult_pos - COALESCE(ult_mov, pri_pos))) / 60.0 >= :mins
                    LIMIT 200
                """),
                {"vmax": vmax_det, "mins": mins_det},
            )).all()
            for r in rows:
                hallazgos.append({
                    "clave_dedup": f"DETENCION_PROLONGADA:viaje:{r[0]}",
                    "viaje_id": int(r[0]),
                    "vehiculo_id": r[2],
                    "conductor_id": r[3],
                    "mensaje": f"Viaje {r[1]} detenido {int(r[4] or mins_det)} min (umbral {mins_det} min).",
                    "datos": {"minutos_detenido": int(r[4] or mins_det), "umbral_min": mins_det, "codigo": r[1]},
                })

    # ── 8. SIN_POD ─────────────────────────────────────────────────────────────
    elif tipo == "SIN_POD":
        horas = int(umbral.get("horas_limite", 24))
        rows = (await db.execute(
            text("""
                SELECT v.id, v.codigo, v.vehiculo_id, v.conductor_hcm_id,
                       ROUND(EXTRACT(EPOCH FROM (:ref - COALESCE(v.fecha_real_entrega, v.updated_at))) / 3600.0) AS hrs
                FROM tms_viaje v
                LEFT JOIN tms_pod pod ON pod.viaje_id = v.id
                WHERE v.deleted_at IS NULL
                  AND v.estado = 'ENTREGADO'
                  AND pod.id IS NULL
                  AND COALESCE(v.fecha_real_entrega, v.updated_at) < :ref - make_interval(hours => :hrs)
                LIMIT 200
            """),
            {"ref": ref, "hrs": horas},
        )).all()
        for r in rows:
            hallazgos.append({
                "clave_dedup": f"SIN_POD:viaje:{r[0]}",
                "viaje_id": int(r[0]),
                "vehiculo_id": r[2],
                "conductor_id": r[3],
                "mensaje": f"Viaje {r[1]} entregado hace {int(r[4] or horas)} h sin prueba de entrega (POD).",
                "datos": {"horas_sin_pod": int(r[4] or horas), "umbral_horas": horas, "codigo": r[1]},
            })

    # ── 9. DOCUMENTOS_INCOMPLETOS ──────────────────────────────────────────────
    elif tipo == "DOCUMENTOS_INCOMPLETOS":
        reqs = umbral.get("requeridos") or ["REMESA", "MANIFIESTO"]
        reqs = [str(x).upper() for x in reqs]
        rows = (await db.execute(
            text("""
                SELECT v.id, v.codigo, v.vehiculo_id, v.conductor_hcm_id,
                       COUNT(DISTINCT d.tipo_documento) FILTER (
                           WHERE d.tipo_documento::text = ANY(:reqs) AND d.estado::text <> 'ANULADO'
                       ) AS presentes
                FROM tms_viaje v
                LEFT JOIN tms_documento d ON d.viaje_id = v.id
                WHERE v.deleted_at IS NULL
                  AND v.estado IN ('ASIGNADO', 'EN_TRANSITO')
                GROUP BY v.id, v.codigo, v.vehiculo_id, v.conductor_hcm_id
                HAVING COUNT(DISTINCT d.tipo_documento) FILTER (
                    WHERE d.tipo_documento::text = ANY(:reqs) AND d.estado::text <> 'ANULADO'
                ) < :req_count
                LIMIT 200
            """),
            {"reqs": reqs, "req_count": len(reqs)},
        )).all()
        for r in rows:
            hallazgos.append({
                "clave_dedup": f"DOCUMENTOS_INCOMPLETOS:viaje:{r[0]}",
                "viaje_id": int(r[0]),
                "vehiculo_id": r[2],
                "conductor_id": r[3],
                "mensaje": f"Viaje {r[1]} sin documentación obligatoria completa ({', '.join(reqs)}).",
                "datos": {"requeridos": reqs, "presentes": int(r[4] or 0), "codigo": r[1]},
            })

    if simular:
        return {
            "regla_id": regla["id"],
            "tipo": tipo,
            "dias": dias_sim,
            "total": len(hallazgos),
            "ejemplos": hallazgos[:25],
        }

    # Modo real: crear alertas nuevas y cerrar automáticamente las `NUEVA` ya resueltas
    creadas = 0
    claves_activas = {h["clave_dedup"] for h in hallazgos}
    tipo_real = "SIN_GPS" if tipo == "GPS_SIN_COMUNICACION" else tipo
    canales = regla.get("canales") or {"app": True}
    if isinstance(canales, str):
        canales = json.loads(canales)

    for h in hallazgos:
        _, es_nueva = await crear_alerta_gestionada(
            db,
            tipo=tipo_real,
            nivel=str(regla.get("severidad") or "MEDIA"),
            mensaje=h["mensaje"],
            clave_dedup=h["clave_dedup"],
            viaje_id=h.get("viaje_id"),
            vehiculo_id=h.get("vehiculo_id"),
            conductor_id=h.get("conductor_id"),
            regla_id=int(regla["id"]),
            silencio_min=int(regla.get("silencio_min") or 30),
            sla_reconocer_min=int(regla.get("sla_reconocer_min") or 20),
            datos=h.get("datos"),
            canales=canales,
            ahora=ref,
        )
        if es_nueva:
            creadas += 1

    # Cierre automático solo para alertas `NUEVA` de esta regla cuya condición desapareció
    cerradas = await cerrar_alertas_resueltas(db, int(regla["id"]), claves_activas, ahora=ref)
    return {
        "regla_id": regla["id"],
        "tipo": tipo,
        "hallazgos": len(hallazgos),
        "creadas": creadas,
        "cerradas": cerradas,
    }


async def cerrar_alertas_resueltas(
    db: AsyncSession,
    regla_id: int,
    claves_activas: set[str],
    *,
    ahora: Optional[datetime] = None,
) -> int:
    """Cierra alertas en estado `NUEVA` de `regla_id` cuya condición ya no aplica."""
    ref = ahora or datetime.now(timezone.utc)
    abiertas = (await db.execute(
        text("""
            SELECT id, clave_dedup
            FROM tms_alerta
            WHERE regla_id = :rid AND estado = 'NUEVA' AND clave_dedup IS NOT NULL
        """),
        {"rid": regla_id},
    )).all()
    cerradas = 0
    for aid, clave in abiertas:
        if clave not in claves_activas:
            await db.execute(
                text("""
                    UPDATE tms_alerta
                    SET estado = 'CERRADA', leida = true, cerrada_en = :ref,
                        comentario_cierre = 'Cerrada automáticamente: la condición desapareció.'
                    WHERE id = :aid
                """),
                {"aid": int(aid), "ref": ref},
            )
            await db.execute(
                text("""
                    INSERT INTO tms_alerta_gestion (alerta_id, usuario_id, accion, texto, creado_en)
                    VALUES (:aid, NULL, 'CERRADA_SISTEMA', 'Condición resuelta automáticamente', :ref)
                """),
                {"aid": int(aid), "ref": ref},
            )
            cerradas += 1
    return cerradas


async def procesar_escalamientos(
    db: AsyncSession,
    *,
    ahora: Optional[datetime] = None,
) -> int:
    """Escala alertas abiertas cuyo `vence_sla_en` venció."""
    ref = ahora or datetime.now(timezone.utc)
    rows = (await db.execute(
        text("""
            SELECT a.id, a.tipo::text, a.nivel::text, a.mensaje, a.nivel_escalamiento,
                   r.sla_reconocer_min, r.escalar_a, r.canales
            FROM tms_alerta a
            LEFT JOIN tms_regla_alerta r ON r.id = a.regla_id
            WHERE a.estado IN ('NUEVA', 'RECONOCIDA', 'EN_GESTION')
              AND a.vence_sla_en IS NOT NULL
              AND a.vence_sla_en < :ref
            LIMIT 100
        """),
        {"ref": ref},
    )).all()

    escaladas = 0
    for r in rows:
        aid, tipo, nivel, msg, niv_esc, sla_min, esc_a, canales = r
        nuevo_niv = int(niv_esc or 0) + 1
        prox_sla = ref + timedelta(minutes=max(10, int(sla_min or 30)))
        await db.execute(
            text("""
                UPDATE tms_alerta
                SET escalada = true,
                    nivel_escalamiento = :niv,
                    vence_sla_en = :prox
                WHERE id = :aid
            """),
            {"niv": nuevo_niv, "prox": prox_sla, "aid": int(aid)},
        )
        await db.execute(
            text("""
                INSERT INTO tms_alerta_gestion (alerta_id, usuario_id, accion, texto, creado_en)
                VALUES (:aid, NULL, 'ESCALADA', :txt, :ref)
            """),
            {
                "aid": int(aid),
                "txt": f"SLA vencido: escalada a nivel {nuevo_niv}",
                "ref": ref,
            },
        )
        if canales:
            can_dict = canales if isinstance(canales, dict) else json.loads(canales)
            await _notificar_alerta(
                db, alerta_id=int(aid), tipo=tipo, nivel=nivel, mensaje=msg,
                canales=can_dict, escalada=True,
            )
        escaladas += 1
    return escaladas


async def evaluar_todas_las_reglas_esquema(
    db: AsyncSession, *, ahora: Optional[datetime] = None
) -> Dict[str, Any]:
    """Evalúa todas las reglas activas de un esquema y procesa escalamientos."""
    ref = ahora or datetime.now(timezone.utc)
    rows = (await db.execute(
        text("""
            SELECT id, tipo, nombre, severidad, umbral, alcance, horario,
                   silencio_min, sla_reconocer_min, sla_cerrar_min, escalar_a, canales
            FROM tms_regla_alerta
            WHERE activa = true
            ORDER BY id
        """)
    )).all()

    resultados = []
    for r in rows:
        regla = {
            "id": int(r[0]), "tipo": r[1], "nombre": r[2], "severidad": r[3],
            "umbral": r[4], "alcance": r[5], "horario": r[6],
            "silencio_min": r[7], "sla_reconocer_min": r[8], "sla_cerrar_min": r[9],
            "escalar_a": r[10], "canales": r[11],
        }
        resultados.append(await evaluar_regla_sql(db, regla, ahora=ref, simular=False))

    escaladas = await procesar_escalamientos(db, ahora=ref)
    return {"reglas_evaluadas": len(resultados), "resultados": resultados, "escaladas": escaladas}


async def _adquirir_candado_redis() -> Optional[Any]:
    try:
        from redis.asyncio import Redis
        from app.core.config import settings
        r = Redis.from_url(settings.REDIS_URL, decode_responses=True)
        ok = await r.set(CANDADO_REDIS_CLAVE, "1", nx=True, ex=CANDADO_REDIS_TTL_S)
        if ok:
            return r
        await r.aclose()
        return None
    except Exception:
        return None


async def ciclo_alertas_tms() -> None:
    """Ciclo cada 60 s con candado en Redis para evaluar reglas TMS en todos los esquemas."""
    from app.core.database import AsyncSessionLocal
    from app.core.tenant import ESQUEMA_POR_DEFECTO

    while True:
        try:
            await asyncio.sleep(INTERVALO_ALERTAS_S)
            r_lock = await _adquirir_candado_redis()
            if r_lock is None:
                continue
            try:
                esquemas = [ESQUEMA_POR_DEFECTO]
                try:
                    async with AsyncSessionLocal(info={"esquema": ESQUEMA_POR_DEFECTO}) as db:
                        existe = (await db.execute(text("SELECT to_regclass('public.plataforma_cliente')"))).scalar()
                        if existe:
                            filas = (await db.execute(text(
                                "SELECT esquema FROM public.plataforma_cliente WHERE activo = true"
                            ))).all()
                            for (e,) in filas:
                                if e and e not in esquemas:
                                    esquemas.append(e)
                except Exception:
                    pass

                for esq in esquemas:
                    try:
                        async with AsyncSessionLocal(info={"esquema": esq}) as db:
                            if await _tabla_existe(db, "tms_regla_alerta"):
                                await evaluar_todas_las_reglas_esquema(db)
                                await db.commit()
                    except Exception as exc:
                        log.debug("Motor alertas TMS omitido en %s: %s", esq, exc)
            finally:
                try:
                    await r_lock.delete(CANDADO_REDIS_CLAVE)
                    await r_lock.aclose()
                except Exception:
                    pass
        except asyncio.CancelledError:
            break
        except Exception as exc:
            log.warning("Error en ciclo_alertas_tms: %s", exc)
            await asyncio.sleep(15)
