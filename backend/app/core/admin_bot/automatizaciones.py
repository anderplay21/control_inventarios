"""
Automatizaciones programadas y atención bidireccional por Telegram y WhatsApp
para la Consola de Administración.

Dos capacidades clave:
  1. Saliente (proactivo): ejecuta reportes programados de estatus de la
     plataforma, alertas de fallos/soporte/cartera o prompts IA personalizados
     y los despacha a los destinatarios/grupos configurados en Telegram/WhatsApp.
  2. Entrante (bidireccional): recibe mensajes y botones de confirmación desde
     Telegram y WhatsApp, valida que el chat/teléfono esté vinculado a un
     `PlataformaMiembro` activo con `permite_peticiones=True`, y atiende con
     sus permisos exactos mediante `admin_bot.motor`.
"""
import asyncio
import json
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import mensajeria, sesiones
from app.core.admin_bot import motor
from app.core.admin_bot.herramientas import ContextoAdmin, construir_resumen_plataforma
from app.core.database import AsyncSessionLocal
from app.core.permisos_consola import Miembro
from app.core.roles_consola import permisos_de
from app.core.tenant import ESQUEMA_PLATAFORMA
from app.infrastructure.models.admin_bot import (
    AdminAutomatizacion,
    AdminAutomatizacionLog,
    AdminBotConversacion,
    AdminMensajeriaCanal,
)
from app.infrastructure.models.plataforma import PlataformaMiembro

log = logging.getLogger(__name__)
TZ_COLOMBIA = timezone(timedelta(hours=-5))


# ─── Resolución de miembro de la consola para automatizaciones y chats ───────


async def resolver_miembro_usuario(db: AsyncSession, usuario: str) -> Optional[Miembro]:
    """Construye el objeto `Miembro` activo para un username de la consola."""
    u = (usuario or "").strip().lower()
    if not u:
        return None
    fila = (
        await db.execute(select(PlataformaMiembro).where(PlataformaMiembro.usuario == u))
    ).scalar_one_or_none()
    if fila:
        if not fila.activo:
            return None
        return Miembro(fila.usuario, fila.rol, permisos_de(fila.rol))
    # Si el equipo aún no se ha formalizado, se concede propietario implícito
    # igual que en `permisos_consola.miembro_actual`.
    hay = (await db.execute(select(func.count()).select_from(PlataformaMiembro))).scalar() or 0
    if hay == 0:
        return Miembro(u, "PROPIETARIO", permisos_de("PROPIETARIO"), implicito=True)
    return None


# ─── Formateo ejecutivo del estatus de la plataforma ─────────────────────────


def _fmt_cop(valor: Any) -> str:
    try:
        n = float(str(valor).replace(",", ""))
        return f"${n:,.0f}".replace(",", ".")
    except Exception:
        return str(valor)


def formatear_estatus_texto(resumen: Dict[str, Any], titulo: str = "Estatus TittanWare") -> str:
    """Genera un bloque limpio y fácil de leer en Telegram y WhatsApp."""
    lineas = [f"📊 {titulo} · {resumen.get('fecha_hora', '')}"]

    emp = resumen.get("empresas")
    if isinstance(emp, dict):
        lineas.append(
            f"🏢 Empresas: {emp.get('activas', 0)} activas / {emp.get('total', 0)} total"
            + (f" ({emp.get('suspendidas', 0)} suspendidas)" if emp.get("suspendidas") else "")
        )

    sop = resumen.get("soporte")
    if isinstance(sop, dict):
        lineas.append(
            f"🎫 Soporte: {sop.get('abiertos', 0)} abiertos · "
            f"{sop.get('sin_responder', 0)} sin responder · "
            f"{sop.get('criticos', 0)} críticos"
        )

    prosp = resumen.get("prospectos_nuevos")
    if isinstance(prosp, dict) and prosp.get("total"):
        lineas.append(f"🌱 Prospectos nuevos en landing: {prosp['total']}")

    cont = resumen.get("contabilidad")
    if isinstance(cont, dict):
        lineas.append(
            f"💰 Cartera: por cobrar {_fmt_cop(cont.get('por_cobrar', 0))} · "
            f"MRR {_fmt_cop(cont.get('ingreso_recurrente', 0))} · "
            f"{cont.get('empresas_en_mora', 0)} en mora"
        )
        for c in (cont.get("top_mora") or [])[:3]:
            lineas.append(f"   • {c.get('nombre')} ({c.get('dias_mora')} días · {_fmt_cop(c.get('saldo'))})")

    fallos = resumen.get("fallos_7d")
    if isinstance(fallos, dict):
        lineas.append(
            f"🚨 Fallos UI (7d): {fallos.get('grupos_abiertos', 0)} grupos abiertos "
            f"({fallos.get('ocurrencias', 0)} ocurrencias)"
        )
        for f in (fallos.get("principales") or [])[:3]:
            lineas.append(f"   • ({f.get('veces')}x) {f.get('mensaje')}")

    proys = resumen.get("proyectos")
    if isinstance(proys, dict):
        lineas.append(
            f"🗂️ Proyectos: {proys.get('total', 0)} activos · "
            f"{proys.get('incidencias_abiertas', 0)} incidencias abiertas"
        )

    return "\n".join(lineas)


# ─── Envío multi-canal (Telegram + WhatsApp) ─────────────────────────────────


async def enviar_a_canales(
    db: AsyncSession,
    *,
    canal: str,
    destinatario_ids: List[int],
    texto: str,
    tipo: str = "MANUAL",
    automatizacion_id: Optional[int] = None,
) -> Dict[str, Any]:
    canal_u = (canal or "TELEGRAM").upper()
    q = select(AdminMensajeriaCanal).where(AdminMensajeriaCanal.activo == True)  # noqa: E712
    if destinatario_ids:
        q = q.where(AdminMensajeriaCanal.id.in_(destinatario_ids))
    dests = (await db.execute(q.order_by(AdminMensajeriaCanal.alias))).scalars().all()

    if not dests:
        return {"enviados": 0, "errores": 1, "detalles": ["No hay destinatarios activos seleccionados."]}

    canales_srv = mensajeria.canales()
    enviados = 0
    errores = 0
    detalles: List[str] = []

    for d in dests:
        objetivos: List[str] = []
        if canal_u in ("TELEGRAM", "AMBOS"):
            if d.telegram_chat_id:
                objetivos.append("TELEGRAM")
            elif canal_u == "TELEGRAM":
                errores += 1
                msg_err = f"{d.alias}: Telegram aún no vinculado"
                detalles.append(msg_err)
                db.add(AdminAutomatizacionLog(
                    automatizacion_id=automatizacion_id, canal="TELEGRAM",
                    destinatario_alias=d.alias, tipo=tipo, estado="ERROR",
                    resumen=texto[:500], error=msg_err[:400],
                ))
        if canal_u in ("WHATSAPP", "AMBOS") and d.tipo != "GRUPO_TELEGRAM":
            if d.telefono:
                objetivos.append("WHATSAPP")
            elif canal_u == "WHATSAPP":
                errores += 1
                msg_err = f"{d.alias}: sin teléfono de WhatsApp"
                detalles.append(msg_err)
                db.add(AdminAutomatizacionLog(
                    automatizacion_id=automatizacion_id, canal="WHATSAPP",
                    destinatario_alias=d.alias, tipo=tipo, estado="ERROR",
                    resumen=texto[:500], error=msg_err[:400],
                ))

        for ch in objetivos:
            if not canales_srv.get(ch):
                errores += 1
                msg_err = f"Canal {ch} no está configurado en el servidor"
                detalles.append(f"{d.alias}: {msg_err}")
                db.add(AdminAutomatizacionLog(
                    automatizacion_id=automatizacion_id, canal=ch,
                    destinatario_alias=d.alias, tipo=tipo, estado="ERROR",
                    resumen=texto[:500], error=msg_err[:400],
                ))
                continue
            try:
                if ch == "TELEGRAM":
                    await mensajeria.telegram_texto(d.telegram_chat_id, texto[:4000])
                else:
                    await mensajeria.whatsapp_texto(d.telefono, texto[:3500])
                enviados += 1
                detalles.append(f"{d.alias} ({ch}): enviado")
                db.add(AdminAutomatizacionLog(
                    automatizacion_id=automatizacion_id, canal=ch,
                    destinatario_alias=d.alias, tipo=tipo, estado="ENVIADO",
                    resumen=texto[:500],
                ))
            except mensajeria.ErrorMensajeria as e:
                if ch == "TELEGRAM" and e.migrar_a:
                    d.telegram_chat_id = e.migrar_a
                    try:
                        await mensajeria.telegram_texto(e.migrar_a, texto[:4000])
                        enviados += 1
                        detalles.append(f"{d.alias} (TELEGRAM migrado): enviado")
                        db.add(AdminAutomatizacionLog(
                            automatizacion_id=automatizacion_id, canal=ch,
                            destinatario_alias=d.alias, tipo=tipo, estado="ENVIADO",
                            resumen=texto[:500],
                        ))
                        continue
                    except Exception as e2:  # noqa: BLE001
                        e = mensajeria.ErrorMensajeria(str(e2))
                errores += 1
                detalles.append(f"{d.alias} ({ch}): {e}")
                db.add(AdminAutomatizacionLog(
                    automatizacion_id=automatizacion_id, canal=ch,
                    destinatario_alias=d.alias, tipo=tipo, estado="ERROR",
                    resumen=texto[:500], error=str(e)[:400],
                ))
            except Exception as e:  # noqa: BLE001
                errores += 1
                detalles.append(f"{d.alias} ({ch}): {type(e).__name__}")
                db.add(AdminAutomatizacionLog(
                    automatizacion_id=automatizacion_id, canal=ch,
                    destinatario_alias=d.alias, tipo=tipo, estado="ERROR",
                    resumen=texto[:500], error=str(e)[:400],
                ))

    await db.flush()
    return {"enviados": enviados, "errores": errores, "detalles": detalles}


# ─── Ejecución de una automatización programada ──────────────────────────────


async def _construir_contenido_automatizacion(
    db: AsyncSession, auto: AdminAutomatizacion, miembro: Miembro
) -> Tuple[str, bool]:
    """Devuelve `(texto, tiene_novedades)` según el tipo de automatización."""
    ctx = ContextoAdmin(db=db, miembro=miembro, headers={}, canal="AUTO")
    tipo = (auto.tipo or "RESUMEN_PLATAFORMA").upper()

    if tipo == "PROMPT_IA" and auto.prompt_personalizado:
        texto = await motor.generar_reporte_ia(db, miembro, auto.prompt_personalizado)
        return f"🤖 {auto.nombre}\n\n{texto}", True

    resumen = await construir_resumen_plataforma(ctx, incluir_detalle=False)

    if tipo == "ALERTA_FALLOS":
        fallos = resumen.get("fallos_7d") or {}
        grupos = int(fallos.get("grupos_abiertos") or 0)
        if grupos == 0:
            return f"✅ {auto.nombre}: sin fallos abiertos en los últimos 7 días.", False
        lineas = [f"🚨 {auto.nombre} ({grupos} grupos abiertos · {fallos.get('ocurrencias', 0)} ocurrencias)"]
        for f in (fallos.get("principales") or [])[:5]:
            lineas.append(f"• ({f.get('veces')}x) {f.get('mensaje')}")
        return "\n".join(lineas), True

    if tipo == "ALERTA_SOPORTE":
        sop = resumen.get("soporte") or {}
        crit = int(sop.get("criticos") or 0)
        sin_resp = int(sop.get("sin_responder") or 0)
        abiertos = int(sop.get("abiertos") or 0)
        hay = (crit > 0 or sin_resp > 0)
        texto = (
            f"🎫 {auto.nombre}\n"
            f"• Tickets abiertos: {abiertos}\n"
            f"• Sin primera respuesta: {sin_resp}\n"
            f"• Críticos: {crit}"
        )
        return texto, hay

    if tipo == "ALERTA_CARTERA":
        cont = resumen.get("contabilidad") or {}
        mora = int(cont.get("empresas_en_mora") or 0)
        if mora == 0:
            return f"✅ {auto.nombre}: todas las empresas se encuentran al día.", False
        lineas = [
            f"💰 {auto.nombre} ({mora} empresa(s) en mora · por cobrar {_fmt_cop(cont.get('por_cobrar', 0))})"
        ]
        for c in (cont.get("top_mora") or [])[:5]:
            lineas.append(f"• {c.get('nombre')} · {c.get('dias_mora')} días · {_fmt_cop(c.get('saldo'))}")
        return "\n".join(lineas), True

    # RESUMEN_PLATAFORMA (por defecto)
    texto = formatear_estatus_texto(resumen, titulo=auto.nombre)
    if auto.prompt_personalizado:
        texto += f"\n\n📝 Nota: {auto.prompt_personalizado}"
    return texto, True


async def ejecutar_automatizacion(
    db: AsyncSession, auto: AdminAutomatizacion, forzar: bool = False
) -> Dict[str, Any]:
    miembro = await resolver_miembro_usuario(db, auto.creado_por)
    if not miembro:
        auto.ultimo_estado = "ERROR"
        auto.ultimo_error = f"El creador ({auto.creado_por}) ya no es miembro activo de la consola."
        auto.ultima_ejecucion = datetime.utcnow()
        await db.commit()
        return {"estado": "ERROR", "error": auto.ultimo_error}

    texto, hay_novedades = await _construir_contenido_automatizacion(db, auto, miembro)
    if auto.solo_si_hay_novedades and not hay_novedades and not forzar:
        auto.ultima_ejecucion = datetime.utcnow()
        auto.ultimo_estado = "OMITIDO"
        auto.ultimo_error = None
        db.add(AdminAutomatizacionLog(
            automatizacion_id=auto.id, canal=auto.canal, destinatario_alias="(omitido sin novedades)",
            tipo=auto.tipo, estado="OMITIDO", resumen=texto[:300],
        ))
        await db.commit()
        return {"estado": "OMITIDO", "resumen": texto}

    res = await enviar_a_canales(
        db,
        canal=auto.canal,
        destinatario_ids=[int(i) for i in (auto.destinatario_ids or [])],
        texto=texto,
        tipo=auto.tipo,
        automatizacion_id=auto.id,
    )
    auto.ultima_ejecucion = datetime.utcnow()
    auto.ultimo_estado = "ENVIADO" if res["enviados"] > 0 else "ERROR"
    auto.ultimo_error = None if res["errores"] == 0 else "; ".join(res["detalles"])[:400]
    await db.commit()
    return {"estado": auto.ultimo_estado, **res, "texto": texto}


def _debe_ejecutarse(auto: AdminAutomatizacion, ahora_co: datetime) -> bool:
    """Evalúa si una automatización está vencida para ejecutarse en este minuto."""
    frec = (auto.frecuencia or "DIARIA").upper()
    ultima_utc = auto.ultima_ejecucion
    ultima_co = (
        ultima_utc.replace(tzinfo=timezone.utc).astimezone(TZ_COLOMBIA)
        if ultima_utc else None
    )

    if frec == "CADA_HORA":
        return not ultima_co or (ahora_co - ultima_co) >= timedelta(minutes=58)
    if frec == "CADA_4_HORAS":
        return not ultima_co or (ahora_co - ultima_co) >= timedelta(hours=4)
    if frec == "ALERTA_EVENTO":
        return not ultima_co or (ahora_co - ultima_co) >= timedelta(minutes=30)

    # DIARIA o SEMANAL: revisa día de semana y hora en Colombia.
    try:
        hh, mm = [int(x) for x in (auto.hora_colombia or "08:00").split(":")]
    except Exception:
        hh, mm = 8, 0
    if ahora_co.hour < hh or (ahora_co.hour == hh and ahora_co.minute < mm):
        return False
    if frec == "SEMANAL":
        dias = [int(d) for d in (auto.dias_semana or [0])]
        if ahora_co.weekday() not in dias:
            return False
    elif auto.dias_semana:
        if ahora_co.weekday() not in [int(d) for d in auto.dias_semana]:
            return False

    # Ya corrió hoy después de la hora programada.
    if ultima_co and ultima_co.date() == ahora_co.date():
        return False
    return True


async def revisar_automatizaciones() -> int:
    """Revisa las reglas activas y dispara las que correspondan (con candado Redis)."""
    r = sesiones._r()
    if not await r.set("tw:admin:auto:candado", "1", nx=True, ex=55):
        return 0
    ejecutadas = 0
    try:
        ahora_co = datetime.now(TZ_COLOMBIA)
        async with AsyncSessionLocal(info={"esquema": ESQUEMA_PLATAFORMA}) as db:
            autos = (
                await db.execute(
                    select(AdminAutomatizacion).where(AdminAutomatizacion.activo == True)  # noqa: E712
                )
            ).scalars().all()
            for auto in autos:
                if _debe_ejecutarse(auto, ahora_co):
                    try:
                        await ejecutar_automatizacion(db, auto, forzar=False)
                        ejecutadas += 1
                    except Exception as e:  # noqa: BLE001
                        log.warning("Automatización admin #%s falló: %s", auto.id, e)
    finally:
        await r.delete("tw:admin:auto:candado")
    return ejecutadas


async def ciclo_automatizaciones() -> None:
    """Bucle permanente del servidor: evalúa automatizaciones cada 60 segundos."""
    await asyncio.sleep(20)  # espera breve tras el arranque
    while True:
        try:
            await revisar_automatizaciones()
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            log.warning("Ciclo automatizaciones admin: %s", e)
        await asyncio.sleep(60)


# ─── Vinculación y chat bidireccional en Telegram y WhatsApp ─────────────────


async def vincular_telegram_admin(token: str, chat_id: str, chat: Optional[dict] = None) -> Optional[str]:
    """Vincula un chat o grupo de Telegram a un canal de la Consola de Administración."""
    async with AsyncSessionLocal(info={"esquema": ESQUEMA_PLATAFORMA}) as db:
        d = (
            await db.execute(
                select(AdminMensajeriaCanal).where(AdminMensajeriaCanal.token_vinculo == token)
            )
        ).scalar_one_or_none()
        if d is None:
            return None
        es_grupo = (chat or {}).get("type") in ("group", "supergroup")
        if (d.tipo == "GRUPO_TELEGRAM") != es_grupo:
            return (
                "Este enlace es para vincular un grupo de administración: agréguelo a su grupo."
                if d.tipo == "GRUPO_TELEGRAM"
                else "Este enlace es personal: ábralo en un chat directo con el bot."
            )
        d.telegram_chat_id = chat_id
        if es_grupo:
            d.telegram_titulo = ((chat or {}).get("title") or "")[:160] or None
            d.token_vinculo = secrets.token_urlsafe(12)
        alias = d.alias
        puede_chat = bool(d.permite_peticiones and d.usuario_consola and not es_grupo)
        await db.commit()
    if es_grupo:
        return f"✅ Listo: este grupo recibirá los reportes y alertas de la Consola de Administración ({alias})."
    extra = (
        " También puede escribirme aquí directamente para consultar estatus o hacer peticiones con sus permisos de consola (ej. /estatus)."
        if puede_chat
        else ""
    )
    return f"✅ Listo, {alias}: quedó vinculado a la Consola de Administración de TittanWare.{extra}"


async def desvincular_telegram_admin(chat_id: str, nuevo: Optional[str] = None) -> int:
    async with AsyncSessionLocal(info={"esquema": ESQUEMA_PLATAFORMA}) as db:
        filas = (
            await db.execute(
                select(AdminMensajeriaCanal).where(AdminMensajeriaCanal.telegram_chat_id == chat_id)
            )
        ).scalars().all()
        for f in filas:
            f.telegram_chat_id = nuevo
        await db.commit()
        return len(filas)


def _es_confirmacion(texto: str) -> Optional[bool]:
    t = (texto or "").strip().lower()
    if t in ("si", "sí", "confirmar", "confirmo", "ok", "dale", "aceptar", "ejecutar"):
        return True
    if t in ("no", "cancelar", "cancelo", "anular"):
        return False
    return None


async def _procesar_turno_canal(
    *,
    db: AsyncSession,
    canal_obj: AdminMensajeriaCanal,
    canal_nombre: str,
    chat_externo_id: str,
    texto: str,
) -> Tuple[str, Optional[dict]]:
    """Procesa un mensaje entrante (Telegram o WhatsApp) con los permisos exactos del operador."""
    if not canal_obj.activo or not canal_obj.permite_peticiones or not canal_obj.usuario_consola:
        return "Este canal solo está habilitado para recibir notificaciones (sin peticiones interactivas).", None

    miembro = await resolver_miembro_usuario(db, canal_obj.usuario_consola)
    if not miembro:
        return "Su usuario ya no está activo en el equipo de la Consola de Administración.", None

    limpio = (texto or "").strip()
    if limpio.lower() in ("/estatus", "estatus", "/status", "status"):
        ctx = ContextoAdmin(db=db, miembro=miembro, headers={}, canal=canal_nombre)
        resumen = await construir_resumen_plataforma(ctx, incluir_detalle=False)
        return formatear_estatus_texto(resumen), None

    if limpio.lower() in ("/ayuda", "/help", "ayuda"):
        return (
            f"👋 Hola {canal_obj.alias} (Rol: {miembro.rol}).\n"
            "Puede escribirme en lenguaje natural para consultar o gestionar la consola de administración "
            "(con sus mismos permisos).\n\n"
            "Ejemplos:\n"
            "• /estatus — resumen inmediato de la plataforma\n"
            "• ¿Qué empresas están en mora?\n"
            "• Muéstrame los tickets críticos sin responder\n"
            "• Envía el estatus actual al grupo de gerencia\n"
            "• Programa un resumen diario a las 8:00 am por Telegram"
        ), None

    # ¿Hay una acción pendiente de confirmación en la conversación de este chat?
    conv = (
        await db.execute(
            select(AdminBotConversacion)
            .where(
                AdminBotConversacion.usuario == miembro.usuario,
                AdminBotConversacion.canal == canal_nombre,
                AdminBotConversacion.chat_externo_id == chat_externo_id,
            )
            .order_by(desc(AdminBotConversacion.ultimo_en))
            .limit(1)
        )
    ).scalar_one_or_none()

    decision = _es_confirmacion(limpio)
    if conv and conv.pendiente and decision is not None:
        r = await motor.confirmar(
            db=db, miembro=miembro, headers={}, conversacion_id=conv.id, aceptar=decision, canal=canal_nombre
        )
        return r["texto"], None

    if not motor.configurado():
        # Si no hay API Key de IA aún, al menos ofrecemos /estatus.
        return (
            "El motor IA de la consola aún no tiene clave configurada (GEMINI_API_KEY o TITTANBOT_API_KEY). "
            "Mientras tanto puede escribir /estatus para recibir el resumen de la plataforma."
        ), None

    resp = await motor.responder(
        db=db,
        miembro=miembro,
        headers={},
        mensaje=limpio,
        conversacion_id=conv.id if conv else None,
        canal=canal_nombre,
        chat_externo_id=chat_externo_id,
    )
    accion = resp.get("accion")
    if accion:
        accion = {**accion, "conversacion_id": resp["conversacion_id"]}
    return resp["texto"], accion


async def atender_mensaje_telegram(
    chat_id: str,
    texto: str,
    es_grupo: bool = False,
) -> bool:
    """Atiende mensajes entrantes de Telegram si el chat pertenece a un operador vinculado.

    Devuelve True si el chat correspondía a un canal admin (manejado), False si no.
    """
    async with AsyncSessionLocal(info={"esquema": ESQUEMA_PLATAFORMA}) as db:
        canal_obj = (
            await db.execute(
                select(AdminMensajeriaCanal).where(
                    AdminMensajeriaCanal.telegram_chat_id == chat_id,
                    AdminMensajeriaCanal.activo == True,  # noqa: E712
                )
            )
        ).scalar_one_or_none()
        if not canal_obj:
            return False

        # En grupos solo respondemos si mencionan /estatus o empiezan con /admin
        if es_grupo:
            t = (texto or "").strip()
            if not (t.startswith("/estatus") or t.startswith("/admin")):
                return True
            texto = t.replace("/admin", "", 1).strip() or "/estatus"

        try:
            respuesta, accion = await _procesar_turno_canal(
                db=db,
                canal_obj=canal_obj,
                canal_nombre="TELEGRAM",
                chat_externo_id=chat_id,
                texto=texto,
            )
        except Exception as e:  # noqa: BLE001
            log.warning("Telegram AdminBot error: %s", e)
            await mensajeria.telegram_texto(chat_id, f"⚠️ No pude procesar tu solicitud: {getattr(e, 'detail', e)}")
            return True

        if accion:
            cid = accion["conversacion_id"]
            cuerpo = f"{respuesta}\n\n🔐 Confirmar acción:\n{accion['resumen']}"
            botones = [[
                {"text": "✅ Confirmar", "callback_data": f"admin_ok:{cid}"},
                {"text": "❌ Cancelar", "callback_data": f"admin_no:{cid}"},
            ]]
            await mensajeria.telegram_texto_con_botones(chat_id, cuerpo[:4000], botones)
        else:
            await mensajeria.telegram_texto(chat_id, respuesta[:4000])
        return True


async def atender_callback_telegram(chat_id: str, data: str, callback_id: str) -> bool:
    """Procesa los botones inline ✅ Confirmar / ❌ Cancelar en Telegram."""
    if not (data.startswith("admin_ok:") or data.startswith("admin_no:")):
        return False
    aceptar = data.startswith("admin_ok:")
    try:
        cid = int(data.split(":", 1)[1])
    except ValueError:
        return True

    async with AsyncSessionLocal(info={"esquema": ESQUEMA_PLATAFORMA}) as db:
        canal_obj = (
            await db.execute(
                select(AdminMensajeriaCanal).where(
                    AdminMensajeriaCanal.telegram_chat_id == chat_id,
                    AdminMensajeriaCanal.activo == True,  # noqa: E712
                )
            )
        ).scalar_one_or_none()
        if not canal_obj or not canal_obj.usuario_consola:
            await mensajeria.telegram_responder_callback(callback_id, "No autorizado")
            return True
        miembro = await resolver_miembro_usuario(db, canal_obj.usuario_consola)
        if not miembro:
            await mensajeria.telegram_responder_callback(callback_id, "Miembro inactivo")
            return True
        try:
            r = await motor.confirmar(
                db=db, miembro=miembro, headers={}, conversacion_id=cid, aceptar=aceptar, canal="TELEGRAM"
            )
            await mensajeria.telegram_responder_callback(callback_id, "Listo" if aceptar else "Cancelado")
            await mensajeria.telegram_texto(chat_id, r["texto"][:4000])
        except Exception as e:  # noqa: BLE001
            await mensajeria.telegram_responder_callback(callback_id, "Ya no está pendiente")
            await mensajeria.telegram_texto(chat_id, f"⚠️ {getattr(e, 'detail', e)}")
    return True


async def atender_mensaje_whatsapp(telefono_remitente: str, texto: str) -> bool:
    """Atiende un mensaje entrante del webhook de WhatsApp Cloud API."""
    norm = mensajeria.numero_whatsapp(telefono_remitente)
    if not norm:
        return False
    async with AsyncSessionLocal(info={"esquema": ESQUEMA_PLATAFORMA}) as db:
        canales_wa = (
            await db.execute(
                select(AdminMensajeriaCanal).where(
                    AdminMensajeriaCanal.activo == True,  # noqa: E712
                    AdminMensajeriaCanal.telefono.isnot(None),
                )
            )
        ).scalars().all()
        canal_obj = next(
            (c for c in canales_wa if mensajeria.numero_whatsapp(c.telefono or "") == norm),
            None,
        )
        if not canal_obj:
            return False

        try:
            respuesta, accion = await _procesar_turno_canal(
                db=db,
                canal_obj=canal_obj,
                canal_nombre="WHATSAPP",
                chat_externo_id=norm,
                texto=texto,
            )
        except Exception as e:  # noqa: BLE001
            log.warning("WhatsApp AdminBot error: %s", e)
            await mensajeria.whatsapp_texto(norm, f"⚠️ No pude procesar tu solicitud: {getattr(e, 'detail', e)}")
            return True

        if accion:
            cuerpo = (
                f"{respuesta}\n\n🔐 *Confirmar acción:*\n{accion['resumen']}\n\n"
                "Responde *SI* para confirmar o *NO* para cancelar."
            )
            await mensajeria.whatsapp_texto(norm, cuerpo[:3500])
        else:
            await mensajeria.whatsapp_texto(norm, respuesta[:3500])
        return True
