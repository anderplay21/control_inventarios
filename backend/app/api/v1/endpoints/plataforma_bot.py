"""
Endpoints del Bot IA de la Consola de Administración, automatizaciones por
Telegram/WhatsApp y autenticación/descarga exclusiva de la APK TittanAdmin.

Toda ruta protegida usa `miembro_actual` (permisos de la consola del operador),
nunca `get_current_user` de un cliente común.
"""
import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import desc, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints.auth import _cliente_de_la_peticion, autenticar
from app.api.v1.endpoints.plataforma import _anotar
from app.application.schemas.usuario import LoginRequest
from app.core import mensajeria, sesiones
from app.core.admin_bot import automatizaciones as auto_svc
from app.core.admin_bot import motor
from app.core.admin_bot.herramientas import (
    PERMISOS_AUTOMATIZACION,
    ContextoAdmin,
    construir_resumen_plataforma,
)
from app.core.config import settings
from app.core.database import get_db, get_db_plataforma
from app.core.permisos_consola import Miembro, miembro_actual
from app.core.roles_consola import permisos_de
from app.core.security import create_access_token, decode_token, firmar
from app.infrastructure.models.admin_bot import (
    AdminAutomatizacion,
    AdminAutomatizacionLog,
    AdminBotConversacion,
    AdminBotMensaje,
    AdminMensajeriaCanal,
    AdminMovilDispositivo,
)
from app.infrastructure.models.plataforma import PlataformaMiembro
from app.infrastructure.models.usuario import Usuario

router = APIRouter(prefix="/plataforma", tags=["Consola · Bot IA, Mensajería y APK Admin"])

VIGENCIA_APK = timedelta(days=30)
CARPETA_APK_ADMIN = Path(settings.UPLOAD_DIR) / "movil" / "admin"
_REVOCADO = "Este teléfono ya no tiene acceso a TittanAdmin. Vuelva a ingresar."


def _exigir_gestion_auto(quien: Miembro = Depends(miembro_actual)) -> Miembro:
    if not any(quien.puede(p) for p in PERMISOS_AUTOMATIZACION):
        raise HTTPException(
            403,
            f"Su rol ({quien.rol}) es solo consulta y no puede modificar canales ni automatizaciones.",
        )
    return quien


def _cabeceras(request: Request) -> Dict[str, str]:
    return {"authorization": request.headers.get("authorization") or ""}


# ═════════════════════════════════════════════════════════════════════════════
# 1. BOT IA DE LA CONSOLA DE ADMINISTRACIÓN
# ═════════════════════════════════════════════════════════════════════════════


class BotMensajeIn(BaseModel):
    mensaje: str = Field(..., min_length=1, max_length=4000)
    conversacion_id: Optional[int] = None
    canal: str = "WEB"  # WEB | APP


class BotConfirmarIn(BaseModel):
    conversacion_id: int
    aceptar: bool = True
    canal: str = "WEB"


@router.get("/bot/estado")
async def bot_estado(quien: Miembro = Depends(miembro_actual)):
    info = motor.info_proveedor()
    return {
        **info,
        "usuario": quien.usuario,
        "rol": quien.rol,
        "permisos": list(quien.permisos),
        "canales_mensajeria": mensajeria.canales(),
    }


@router.post("/bot/mensaje")
async def bot_mensaje(
    data: BotMensajeIn,
    request: Request,
    db: AsyncSession = Depends(get_db_plataforma),
    quien: Miembro = Depends(miembro_actual),
):
    canal = "APP" if (data.canal or "").upper() == "APP" else "WEB"
    return await motor.responder(
        db=db,
        miembro=quien,
        headers=_cabeceras(request),
        mensaje=data.mensaje,
        conversacion_id=data.conversacion_id,
        canal=canal,
    )


@router.post("/bot/confirmar")
async def bot_confirmar(
    data: BotConfirmarIn,
    request: Request,
    db: AsyncSession = Depends(get_db_plataforma),
    quien: Miembro = Depends(miembro_actual),
):
    canal = "APP" if (data.canal or "").upper() == "APP" else "WEB"
    return await motor.confirmar(
        db=db,
        miembro=quien,
        headers=_cabeceras(request),
        conversacion_id=data.conversacion_id,
        aceptar=data.aceptar,
        canal=canal,
    )


@router.get("/bot/conversaciones")
async def bot_conversaciones(
    db: AsyncSession = Depends(get_db_plataforma),
    quien: Miembro = Depends(miembro_actual),
):
    filas = (
        await db.execute(
            select(AdminBotConversacion)
            .where(AdminBotConversacion.usuario == quien.usuario)
            .order_by(desc(AdminBotConversacion.ultimo_en))
            .limit(30)
        )
    ).scalars().all()
    return [
        {
            "id": c.id,
            "titulo": c.titulo,
            "canal": c.canal,
            "ultimo_en": c.ultimo_en,
            "tiene_pendiente": bool(c.pendiente),
        }
        for c in filas
    ]


@router.get("/bot/conversaciones/{cid}")
async def bot_conversacion_detalle(
    cid: int,
    db: AsyncSession = Depends(get_db_plataforma),
    quien: Miembro = Depends(miembro_actual),
):
    c = await db.get(AdminBotConversacion, cid)
    if not c or c.usuario != quien.usuario:
        raise HTTPException(404, "Conversación no encontrada.")
    msgs = (
        await db.execute(
            select(AdminBotMensaje)
            .where(AdminBotMensaje.conversacion_id == cid)
            .order_by(AdminBotMensaje.id)
        )
    ).scalars().all()
    pendiente = None
    if c.pendiente:
        try:
            p = json.loads(c.pendiente)
            pendiente = {"herramienta": p.get("herramienta"), "resumen": p.get("resumen")}
        except Exception:
            pendiente = None
    return {
        "id": c.id,
        "titulo": c.titulo,
        "canal": c.canal,
        "pendiente": pendiente,
        "mensajes": [{"rol": m.rol, "texto": m.texto, "canal": m.canal} for m in msgs[-80:]],
    }


@router.delete("/bot/conversaciones/{cid}", status_code=204)
async def bot_conversacion_borrar(
    cid: int,
    db: AsyncSession = Depends(get_db_plataforma),
    quien: Miembro = Depends(miembro_actual),
):
    c = await db.get(AdminBotConversacion, cid)
    if c and c.usuario == quien.usuario:
        await db.delete(c)
        await db.commit()


# ═════════════════════════════════════════════════════════════════════════════
# 2. MENSAJERÍA TELEGRAM / WHATSAPP Y AUTOMATIZACIONES DE LA CONSOLA
# ═════════════════════════════════════════════════════════════════════════════


class CanalAdminIn(BaseModel):
    alias: str = Field(..., min_length=1, max_length=120)
    tipo: str = "PERSONA"  # PERSONA | GRUPO_TELEGRAM
    usuario_consola: Optional[str] = Field(None, max_length=80)
    telefono: Optional[str] = Field(None, max_length=40)
    telegram_usuario: Optional[str] = Field(None, max_length=80)
    permite_peticiones: bool = True
    activo: bool = True


class AutomatizacionIn(BaseModel):
    nombre: str = Field(..., min_length=1, max_length=160)
    descripcion: Optional[str] = Field(None, max_length=400)
    tipo: str = "RESUMEN_PLATAFORMA"
    canal: str = "TELEGRAM"  # TELEGRAM | WHATSAPP | AMBOS
    destinatario_ids: List[int] = Field(default_factory=list)
    frecuencia: str = "DIARIA"  # CADA_HORA | CADA_4_HORAS | DIARIA | SEMANAL | ALERTA_EVENTO
    hora_colombia: str = "08:00"
    dias_semana: List[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4])
    prompt_personalizado: Optional[str] = None
    solo_si_hay_novedades: bool = False
    activo: bool = True


class EnviarEstatusIn(BaseModel):
    canal: str = "TELEGRAM"  # TELEGRAM | WHATSAPP | AMBOS
    destinatario_ids: List[int] = Field(default_factory=list)
    mensaje: Optional[str] = None
    incluir_estatus: bool = True


def _canal_out(d: AdminMensajeriaCanal, bot: Optional[str]) -> Dict[str, Any]:
    grupo = d.tipo == "GRUPO_TELEGRAM"
    param = "startgroup" if grupo else "start"
    return {
        "id": d.id,
        "alias": d.alias,
        "tipo": d.tipo,
        "usuario_consola": d.usuario_consola,
        "telefono": d.telefono,
        "telegram_usuario": d.telegram_usuario,
        "telegram_titulo": d.telegram_titulo,
        "telegram_vinculado": bool(d.telegram_chat_id),
        "enlace_telegram": (
            f"https://t.me/{bot}?{param}=admin-{d.token_vinculo}"
            if bot and d.token_vinculo
            else None
        ),
        "permite_peticiones": d.permite_peticiones,
        "activo": d.activo,
    }


def _auto_out(x: AdminAutomatizacion) -> Dict[str, Any]:
    return {
        "id": x.id,
        "nombre": x.nombre,
        "descripcion": x.descripcion,
        "tipo": x.tipo,
        "canal": x.canal,
        "destinatario_ids": x.destinatario_ids or [],
        "frecuencia": x.frecuencia,
        "hora_colombia": x.hora_colombia,
        "dias_semana": x.dias_semana or [],
        "prompt_personalizado": x.prompt_personalizado,
        "solo_si_hay_novedades": x.solo_si_hay_novedades,
        "activo": x.activo,
        "creado_por": x.creado_por,
        "ultima_ejecucion": x.ultima_ejecucion,
        "ultimo_estado": x.ultimo_estado,
        "ultimo_error": x.ultimo_error,
    }


@router.get("/mensajeria/estado")
async def mensajeria_estado(quien: Miembro = Depends(miembro_actual)):
    return {
        "canales": mensajeria.canales(),
        "bot_telegram": await mensajeria.bot_usuario(),
        "whatsapp_webhook_configurado": bool(settings.WHATSAPP_WEBHOOK_TOKEN),
        "puede_gestionar": any(quien.puede(p) for p in PERMISOS_AUTOMATIZACION),
        "ia_admin": motor.info_proveedor(),
    }


@router.get("/mensajeria/resumen-preview")
async def mensajeria_preview(
    request: Request,
    db: AsyncSession = Depends(get_db_plataforma),
    quien: Miembro = Depends(miembro_actual),
):
    ctx = ContextoAdmin(db=db, miembro=quien, headers=_cabeceras(request), canal="WEB")
    resumen = await construir_resumen_plataforma(ctx, incluir_detalle=True)
    return {"resumen": resumen, "texto": auto_svc.formatear_estatus_texto(resumen)}


@router.get("/mensajeria/canales")
async def listar_canales(
    db: AsyncSession = Depends(get_db_plataforma),
    _: Miembro = Depends(miembro_actual),
):
    bot = await mensajeria.bot_usuario()
    filas = (
        await db.execute(select(AdminMensajeriaCanal).order_by(AdminMensajeriaCanal.alias))
    ).scalars().all()
    return [_canal_out(d, bot) for d in filas]


@router.post("/mensajeria/canales", status_code=201)
async def crear_canal(
    data: CanalAdminIn,
    request: Request,
    db: AsyncSession = Depends(get_db_plataforma),
    quien: Miembro = Depends(_exigir_gestion_auto),
):
    tipo = "GRUPO_TELEGRAM" if (data.tipo or "").upper() == "GRUPO_TELEGRAM" else "PERSONA"
    tg_user = (data.telegram_usuario or "").strip() or None
    if tg_user:
        tg_user = "@" + tg_user.lstrip("@")
    d = AdminMensajeriaCanal(
        alias=data.alias.strip(),
        tipo=tipo,
        usuario_consola=(data.usuario_consola or "").strip().lower() or None,
        telefono=None if tipo == "GRUPO_TELEGRAM" else ((data.telefono or "").strip() or None),
        telegram_usuario=None if tipo == "GRUPO_TELEGRAM" else tg_user,
        token_vinculo=secrets.token_urlsafe(12),
        permite_peticiones=False if tipo == "GRUPO_TELEGRAM" else bool(data.permite_peticiones),
        activo=bool(data.activo),
    )
    db.add(d)
    await _anotar(db, request, "mensajeria.canal.alta", None, f"{d.alias} ({d.tipo})")
    await db.commit()
    await db.refresh(d)
    return _canal_out(d, await mensajeria.bot_usuario())


@router.put("/mensajeria/canales/{cid}")
async def editar_canal(
    cid: int,
    data: CanalAdminIn,
    request: Request,
    db: AsyncSession = Depends(get_db_plataforma),
    _: Miembro = Depends(_exigir_gestion_auto),
):
    d = await db.get(AdminMensajeriaCanal, cid)
    if not d:
        raise HTTPException(404, "Ese canal o destinatario no existe.")
    tipo = "GRUPO_TELEGRAM" if (data.tipo or "").upper() == "GRUPO_TELEGRAM" else "PERSONA"
    tg_user = (data.telegram_usuario or "").strip() or None
    if tg_user:
        tg_user = "@" + tg_user.lstrip("@")
    d.alias = data.alias.strip()
    d.tipo = tipo
    d.usuario_consola = (data.usuario_consola or "").strip().lower() or None
    d.telefono = None if tipo == "GRUPO_TELEGRAM" else ((data.telefono or "").strip() or None)
    d.telegram_usuario = None if tipo == "GRUPO_TELEGRAM" else tg_user
    d.permite_peticiones = False if tipo == "GRUPO_TELEGRAM" else bool(data.permite_peticiones)
    d.activo = bool(data.activo)
    await _anotar(db, request, "mensajeria.canal.edicion", None, f"{d.alias} (#{d.id})")
    await db.commit()
    await db.refresh(d)
    return _canal_out(d, await mensajeria.bot_usuario())


@router.delete("/mensajeria/canales/{cid}", status_code=204)
async def borrar_canal(
    cid: int,
    request: Request,
    db: AsyncSession = Depends(get_db_plataforma),
    _: Miembro = Depends(_exigir_gestion_auto),
):
    d = await db.get(AdminMensajeriaCanal, cid)
    if d:
        alias = d.alias
        await db.delete(d)
        await _anotar(db, request, "mensajeria.canal.baja", None, alias)
        await db.commit()


@router.post("/mensajeria/telegram/revisar")
async def revisar_telegram_admin(_: Miembro = Depends(miembro_actual)):
    try:
        return {"vinculados": await mensajeria.revisar_telegram()}
    except mensajeria.ErrorMensajeria as e:
        raise HTTPException(502, str(e))


@router.post("/mensajeria/enviar-estatus")
async def enviar_estatus_ahora(
    data: EnviarEstatusIn,
    request: Request,
    db: AsyncSession = Depends(get_db_plataforma),
    quien: Miembro = Depends(miembro_actual),
):
    texto = (data.mensaje or "").strip()
    if data.incluir_estatus or not texto:
        ctx = ContextoAdmin(db=db, miembro=quien, headers=_cabeceras(request), canal="WEB")
        resumen = await construir_resumen_plataforma(ctx, incluir_detalle=False)
        bloque = auto_svc.formatear_estatus_texto(resumen)
        texto = f"{texto}\n\n{bloque}".strip() if texto else bloque
    res = await auto_svc.enviar_a_canales(
        db,
        canal=data.canal,
        destinatario_ids=data.destinatario_ids,
        texto=texto,
        tipo="ENVIO_MANUAL",
    )
    await _anotar(db, request, "mensajeria.envio", None, f"{data.canal}: {res['enviados']} enviado(s)")
    await db.commit()
    return {**res, "texto": texto}


@router.get("/mensajeria/automatizaciones")
async def listar_automatizaciones(
    db: AsyncSession = Depends(get_db_plataforma),
    _: Miembro = Depends(miembro_actual),
):
    filas = (
        await db.execute(select(AdminAutomatizacion).order_by(AdminAutomatizacion.id.desc()))
    ).scalars().all()
    return [_auto_out(x) for x in filas]


@router.post("/mensajeria/automatizaciones", status_code=201)
async def crear_automatizacion(
    data: AutomatizacionIn,
    request: Request,
    db: AsyncSession = Depends(get_db_plataforma),
    quien: Miembro = Depends(_exigir_gestion_auto),
):
    x = AdminAutomatizacion(
        nombre=data.nombre.strip(),
        descripcion=(data.descripcion or "").strip() or None,
        tipo=(data.tipo or "RESUMEN_PLATAFORMA").upper(),
        canal=(data.canal or "TELEGRAM").upper(),
        destinatario_ids=[int(i) for i in data.destinatario_ids],
        frecuencia=(data.frecuencia or "DIARIA").upper(),
        hora_colombia=(data.hora_colombia or "08:00")[:5],
        dias_semana=[int(d) for d in data.dias_semana],
        prompt_personalizado=data.prompt_personalizado,
        solo_si_hay_novedades=bool(data.solo_si_hay_novedades),
        activo=bool(data.activo),
        creado_por=quien.usuario,
    )
    db.add(x)
    await _anotar(db, request, "automatizacion.alta", None, f"{x.nombre} ({x.canal} · {x.frecuencia})")
    await db.commit()
    await db.refresh(x)
    return _auto_out(x)


@router.put("/mensajeria/automatizaciones/{aid}")
async def editar_automatizacion(
    aid: int,
    data: AutomatizacionIn,
    request: Request,
    db: AsyncSession = Depends(get_db_plataforma),
    _: Miembro = Depends(_exigir_gestion_auto),
):
    x = await db.get(AdminAutomatizacion, aid)
    if not x:
        raise HTTPException(404, "Automatización no encontrada.")
    x.nombre = data.nombre.strip()
    x.descripcion = (data.descripcion or "").strip() or None
    x.tipo = (data.tipo or "RESUMEN_PLATAFORMA").upper()
    x.canal = (data.canal or "TELEGRAM").upper()
    x.destinatario_ids = [int(i) for i in data.destinatario_ids]
    x.frecuencia = (data.frecuencia or "DIARIA").upper()
    x.hora_colombia = (data.hora_colombia or "08:00")[:5]
    x.dias_semana = [int(d) for d in data.dias_semana]
    x.prompt_personalizado = data.prompt_personalizado
    x.solo_si_hay_novedades = bool(data.solo_si_hay_novedades)
    x.activo = bool(data.activo)
    await _anotar(db, request, "automatizacion.edicion", None, f"{x.nombre} (#{x.id})")
    await db.commit()
    await db.refresh(x)
    return _auto_out(x)


@router.delete("/mensajeria/automatizaciones/{aid}", status_code=204)
async def borrar_automatizacion(
    aid: int,
    request: Request,
    db: AsyncSession = Depends(get_db_plataforma),
    _: Miembro = Depends(_exigir_gestion_auto),
):
    x = await db.get(AdminAutomatizacion, aid)
    if x:
        nombre = x.nombre
        await db.delete(x)
        await _anotar(db, request, "automatizacion.baja", None, nombre)
        await db.commit()


@router.post("/mensajeria/automatizaciones/{aid}/ejecutar")
async def ejecutar_automatizacion_ahora(
    aid: int,
    db: AsyncSession = Depends(get_db_plataforma),
    _: Miembro = Depends(_exigir_gestion_auto),
):
    x = await db.get(AdminAutomatizacion, aid)
    if not x:
        raise HTTPException(404, "Automatización no encontrada.")
    return await auto_svc.ejecutar_automatizacion(db, x, forzar=True)


@router.get("/mensajeria/logs")
async def listar_logs_mensajeria(
    limite: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db_plataforma),
    _: Miembro = Depends(miembro_actual),
):
    filas = (
        await db.execute(
            select(AdminAutomatizacionLog).order_by(desc(AdminAutomatizacionLog.id)).limit(limite)
        )
    ).scalars().all()
    return [
        {
            "id": l.id,
            "automatizacion_id": l.automatizacion_id,
            "canal": l.canal,
            "destinatario_alias": l.destinatario_alias,
            "tipo": l.tipo,
            "estado": l.estado,
            "resumen": l.resumen,
            "error": l.error,
            "fecha": l.created_at,
        }
        for l in filas
    ]


# ─── Webhook entrante de WhatsApp Cloud API (rutas públicas) ─────────────────


@router.get("/mensajeria/whatsapp/webhook")
async def whatsapp_webhook_verificar(
    hub_mode: Optional[str] = Query(None, alias="hub.mode"),
    hub_verify_token: Optional[str] = Query(None, alias="hub.verify_token"),
    hub_challenge: Optional[str] = Query(None, alias="hub.challenge"),
):
    """Verificación del webhook exigida por Meta Cloud API."""
    if not settings.WHATSAPP_WEBHOOK_TOKEN:
        raise HTTPException(503, "WHATSAPP_WEBHOOK_TOKEN no configurado.")
    if hub_mode == "subscribe" and hub_verify_token == settings.WHATSAPP_WEBHOOK_TOKEN and hub_challenge:
        return PlainTextResponse(hub_challenge)
    raise HTTPException(403, "Token de verificación inválido.")


@router.post("/mensajeria/whatsapp/webhook")
async def whatsapp_webhook_recibir(request: Request):
    """Recibe mensajes de texto de WhatsApp y atiende operadores vinculados."""
    cuerpo = await request.json()
    for entry in cuerpo.get("entry") or []:
        for change in entry.get("changes") or []:
            val = change.get("value") or {}
            for msg in val.get("messages") or []:
                if msg.get("type") != "text":
                    continue
                remitente = str(msg.get("from") or "")
                texto = str((msg.get("text") or {}).get("body") or "").strip()
                if remitente and texto:
                    await auto_svc.atender_mensaje_whatsapp(remitente, texto)
    return {"status": "ok"}


# ═════════════════════════════════════════════════════════════════════════════
# 3. APK EXCLUSIVA TITTANADMIN (AUTENTICACIÓN Y DESCARGA SOLO PARA OPERADORES)
# ═════════════════════════════════════════════════════════════════════════════


def _huella(secreto: str) -> str:
    return hashlib.sha256(secreto.encode()).hexdigest()


def _huella_clave(usuario: Usuario) -> str:
    return hashlib.sha256(usuario.hashed_password.encode()).hexdigest()[:16]


def _sin_acceso_admin(detalle: str = _REVOCADO) -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detalle, headers={"WWW-Authenticate": "Bearer"})


class DatosDispositivoAdmin(BaseModel):
    nombre: str = Field(..., min_length=1, max_length=120)
    modelo: Optional[str] = Field(None, max_length=120)
    version_app: Optional[str] = Field(None, max_length=30)


class SesionMovilAdminRequest(LoginRequest):
    dispositivo: DatosDispositivoAdmin


class RenovarAdminRequest(BaseModel):
    renovacion: str = Field(..., min_length=20, max_length=200)


class SesionMovilAdminResponse(BaseModel):
    access_token: str
    renovacion: str
    dispositivo_id: int
    vence: datetime
    usuario: str
    nombre: str
    email: Optional[str] = None
    empresa_codigo: str
    empresa_nombre: str
    rol: str
    permisos: List[str]
    implicito: bool


async def _validar_miembro_operador(
    db_plataforma: AsyncSession, cliente, usuario: Usuario
) -> Miembro:
    if not getattr(cliente, "es_operador", False):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "TittanAdmin es exclusiva para la empresa operadora de la plataforma.",
        )
    fila = (
        await db_plataforma.execute(
            select(PlataformaMiembro).where(PlataformaMiembro.usuario == usuario.username)
        )
    ).scalar_one_or_none()
    if fila:
        if not fila.activo:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "Su acceso a la consola de administración está desactivado.",
            )
        return Miembro(usuario.username, fila.rol, permisos_de(fila.rol))
    from sqlalchemy import func as _func

    hay = (await db_plataforma.execute(select(_func.count()).select_from(PlataformaMiembro))).scalar() or 0
    if hay:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Su usuario no pertenece al equipo de la consola de administración.",
        )
    return Miembro(usuario.username, "PROPIETARIO", permisos_de("PROPIETARIO"), implicito=True)


async def _emitir_tokens_admin(
    cliente, usuario: Usuario, miembro: Miembro, disp: AdminMovilDispositivo, db_plataforma: AsyncSession
) -> SesionMovilAdminResponse:
    secreto = secrets.token_urlsafe(48)
    ahora = datetime.now(timezone.utc)
    disp.huella_anterior = disp.huella
    disp.huella = _huella(secreto)
    disp.ultimo_uso = ahora
    disp.vence = ahora + VIGENCIA_APK
    await db_plataforma.commit()
    sid = await sesiones.crear(usuario.id, cliente.esquema, cliente.codigo)
    return SesionMovilAdminResponse(
        access_token=create_access_token(
            usuario.id,
            cliente=cliente.codigo,
            esquema=cliente.esquema,
            usuario=usuario.username,
            sesion=sid,
        ),
        renovacion=secreto,
        dispositivo_id=disp.id,
        vence=disp.vence,
        usuario=usuario.username,
        nombre=f"{usuario.nombre or ''} {usuario.apellido or ''}".strip() or usuario.username,
        email=usuario.email,
        empresa_codigo=cliente.codigo,
        empresa_nombre=cliente.nombre,
        rol=miembro.rol,
        permisos=list(miembro.permisos),
        implicito=miembro.implicito,
    )


@router.post("/movil/sesion", response_model=SesionMovilAdminResponse)
async def abrir_sesion_movil_admin(
    data: SesionMovilAdminRequest,
    request: Request,
    x_cliente: Optional[str] = Header(None, alias="X-Cliente"),
    db: AsyncSession = Depends(get_db),
    db_plataforma: AsyncSession = Depends(get_db_plataforma),
):
    """Ingreso exclusivo desde la APK TittanAdmin (solo operadores autorizados)."""
    cliente, usuario = await autenticar(data, request, x_cliente, db, db_plataforma)
    miembro = await _validar_miembro_operador(db_plataforma, cliente, usuario)
    ahora = datetime.now(timezone.utc)
    disp = AdminMovilDispositivo(
        usuario=usuario.username,
        empresa_codigo=cliente.codigo,
        nombre=data.dispositivo.nombre.strip(),
        modelo=data.dispositivo.modelo,
        version_app=data.dispositivo.version_app,
        huella=_huella(secrets.token_urlsafe(32)),
        huella_clave=_huella_clave(usuario),
        ultimo_uso=ahora,
        vence=ahora + VIGENCIA_APK,
    )
    db_plataforma.add(disp)
    await db_plataforma.flush()
    return await _emitir_tokens_admin(cliente, usuario, miembro, disp, db_plataforma)


@router.post("/movil/renovar", response_model=SesionMovilAdminResponse)
async def renovar_sesion_movil_admin(
    data: RenovarAdminRequest,
    x_cliente: Optional[str] = Header(None, alias="X-Cliente"),
    x_app_version: Optional[str] = Header(None, alias="X-App-Version"),
    db: AsyncSession = Depends(get_db),
    db_plataforma: AsyncSession = Depends(get_db_plataforma),
):
    cliente = await _cliente_de_la_peticion(x_cliente, db_plataforma)
    if not getattr(cliente, "es_operador", False):
        raise _sin_acceso_admin("Solo la empresa operadora puede usar TittanAdmin.")

    huella = _huella(data.renovacion)
    disp = (
        await db_plataforma.execute(
            select(AdminMovilDispositivo)
            .where(or_(AdminMovilDispositivo.huella == huella, AdminMovilDispositivo.huella_anterior == huella))
            .with_for_update()
        )
    ).scalar_one_or_none()
    if disp is None or disp.empresa_codigo != cliente.codigo:
        raise _sin_acceso_admin()

    ahora = datetime.now(timezone.utc)

    async def revocar(motivo: str):
        disp.revocado_en, disp.motivo = ahora, motivo
        await db_plataforma.commit()
        raise _sin_acceso_admin(motivo if "clave" in motivo else _REVOCADO)

    if disp.revocado_en:
        raise _sin_acceso_admin()
    if disp.huella_anterior == huella and disp.huella != huella:
        await revocar("Se usó un secreto de renovación ya reemplazado.")
    if disp.vence < ahora:
        await revocar("Venció por 30 días sin uso.")

    await db.execute(text(f'SET search_path TO "{cliente.esquema}"'))
    usuario = (
        await db.execute(select(Usuario).where(Usuario.username == disp.usuario))
    ).scalar_one_or_none()
    if usuario is None or not usuario.activo or usuario.bloqueado:
        await revocar("El usuario está inactivo o bloqueado.")
    if _huella_clave(usuario) != disp.huella_clave:
        await revocar("Su clave cambió: vuelva a ingresar con la nueva.")

    try:
        miembro = await _validar_miembro_operador(db_plataforma, cliente, usuario)
    except HTTPException as e:
        await revocar(str(e.detail))

    if x_app_version:
        disp.version_app = x_app_version[:30]
    return await _emitir_tokens_admin(cliente, usuario, miembro, disp, db_plataforma)


@router.get("/movil/dispositivos")
async def listar_dispositivos_admin(
    db: AsyncSession = Depends(get_db_plataforma),
    quien: Miembro = Depends(miembro_actual),
):
    q = select(AdminMovilDispositivo)
    if not quien.puede("equipo.gestionar"):
        q = q.where(AdminMovilDispositivo.usuario == quien.usuario)
    filas = (
        await db.execute(q.order_by(desc(AdminMovilDispositivo.ultimo_uso)).limit(50))
    ).scalars().all()
    return [
        {
            "id": d.id,
            "usuario": d.usuario,
            "nombre": d.nombre,
            "modelo": d.modelo,
            "version_app": d.version_app,
            "ultimo_uso": d.ultimo_uso,
            "vence": d.vence,
            "revocado_en": d.revocado_en,
            "motivo": d.motivo,
        }
        for d in filas
    ]


@router.delete("/movil/dispositivos/{dispositivo_id}", status_code=204)
async def revocar_dispositivo_admin(
    dispositivo_id: int,
    db: AsyncSession = Depends(get_db_plataforma),
    quien: Miembro = Depends(miembro_actual),
):
    disp = await db.get(AdminMovilDispositivo, dispositivo_id)
    if not disp:
        raise HTTPException(404, "Dispositivo no encontrado.")
    if disp.usuario != quien.usuario and not quien.puede("equipo.gestionar"):
        raise HTTPException(403, "Solo puede revocar sus propios dispositivos.")
    if not disp.revocado_en:
        disp.revocado_en = datetime.now(timezone.utc)
        disp.motivo = f"Revocado por {quien.usuario}."
        await db.commit()


def _manifiesto_admin() -> Optional[dict]:
    try:
        datos = json.loads((CARPETA_APK_ADMIN / "version.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return datos if (CARPETA_APK_ADMIN / datos.get("archivo", "")).is_file() else None


@router.get("/movil/version")
async def version_apk_admin():
    """Pública: TittanAdmin consulta si hay actualización disponible."""
    m = _manifiesto_admin()
    if m is None:
        raise HTTPException(404, "Todavía no se ha publicado una versión de TittanAdmin APK.")
    return {
        k: m[k]
        for k in ("version", "codigo", "notas", "publicada", "tamano", "sha256", "minima")
        if k in m
    }


@router.post("/movil/enlace-descarga")
async def enlace_descarga_apk_admin(quien: Miembro = Depends(miembro_actual)):
    """Emite un enlace firmado de 10 min EXCLUSIVO para miembros de la consola."""
    if _manifiesto_admin() is None:
        raise HTTPException(404, "Todavía no se ha publicado una versión de TittanAdmin APK.")
    vence = datetime.now(timezone.utc) + timedelta(minutes=10)
    token = firmar({"sub": quien.usuario, "type": "apk_admin", "exp": vence})
    return {"url": f"/api/v1/plataforma/movil/apk/{token}", "vence": vence}


@router.get("/movil/apk/{token}")
async def descargar_apk_admin_con_enlace(token: str):
    """Sirve el APK firmado de TittanAdmin validando el token de operador."""
    datos = decode_token(token)
    if datos.get("type") != "apk_admin":
        raise HTTPException(401, "El enlace de descarga de TittanAdmin no es válido.")
    m = _manifiesto_admin()
    if m is None:
        raise HTTPException(404, "Todavía no se ha publicado una versión de TittanAdmin APK.")
    return FileResponse(
        CARPETA_APK_ADMIN / m["archivo"],
        media_type="application/vnd.android.package-archive",
        filename=f"TittanAdmin-{m['version']}.apk",
    )
