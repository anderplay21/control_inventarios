"""
Motor de IA de alto nivel para la Consola de Administración (multi-proveedor).

Soporta de forma nativa:
  1. Google Gemini (GEMINI_API_KEY, cuenta de Google AI Studio) vía REST
     `generateContent` con Function Calling nativo y systemInstruction.
  2. Anthropic Claude (TITTANBOT_API_KEY) vía AsyncAnthropic con Tool Use y
     caché de sistema.

Reglas de seguridad:
  - El bot actúa SIEMPRE con el objeto `Miembro` del usuario autenticado (sea en
    consola web, APK TittanAdmin, Telegram o WhatsApp).
  - Las herramientas de consulta se ejecutan dentro del bucle.
  - La primera herramienta mutadora (`destructiva=True`) detiene el bucle,
    guarda la acción pendiente en `admin_bot_conversacion.pendiente` y devuelve
    una tarjeta de confirmación. Solo `confirmar()` ejecuta lo guardado.
"""
import json
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import httpx
from fastapi import HTTPException
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import sesiones
from app.core.admin_bot.herramientas import (
    POR_NOMBRE,
    ContextoAdmin,
    HerramientaAdmin,
    disponibles,
    puede_miembro,
)
from app.core.config import settings
from app.core.permisos_consola import Miembro
from app.infrastructure.models.admin_bot import (
    AdminBotAccion,
    AdminBotConversacion,
    AdminBotMensaje,
)

log = logging.getLogger(__name__)

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"

PROMPT_ADMIN = """Eres el Copiloto IA de la Consola de Administración de TittanWare (administrador.tittanware.com).
Eres un asistente ejecutivo y operativo de alto nivel que acompaña al equipo que opera la plataforma completa.

Principios:
1. Permisos exactos: actúas estrictamente en nombre del miembro conectado y con sus mismos permisos de consola. Solo tienes habilitadas las herramientas que su rol autoriza. Si pide algo fuera de su rol, indícale claramente qué rol o permiso se requiere y no inventes datos.
2. Cero invenciones: nunca inventes cifras, saldos, tickets, empresas ni IDs. Consulta primero con tus herramientas (`resumen_plataforma`, `listar_empresas`, `detalle_empresa`, `cola_soporte`, `estado_contabilidad`, `ver_fallos_recientes`, `listar_canales_mensajeria`, `listar_automatizaciones`, etc.).
3. Confirmación obligatoria: cuando el usuario te pida una acción que modifica datos o envía mensajes (suspender/reactivar empresa, crear usuario, restablecer clave, responder/clasificar ticket, registrar pago, enviar un mensaje por Telegram/WhatsApp, crear o pausar una automatización), consulta primero los IDs necesarios y llama a la herramienta directamente en cuanto tengas los datos obligatorios. El sistema mostrará una tarjeta/botón de Confirmar o Cancelar antes de ejecutar nada; no pidas confirmación por texto aparte.
4. Automatización Telegram y WhatsApp: puedes consultar destinatarios y grupos, enviar reportes inmediatos de estatus por Telegram y/o WhatsApp (`enviar_mensaje_canal`), y programar automatizaciones periódicas o por alertas (`crear_automatizacion`, `alternar_automatizacion`).
5. Estilo ejecutivo: responde en español claro de Colombia, conciso, estructurado con viñetas cortas y resaltando en **negrita** las cifras, alertas críticas o acciones recomendadas. Cuando estés atendiendo por Telegram o WhatsApp, sé aún más compacto y fácil de leer en celular."""


def info_proveedor() -> Dict[str, Any]:
    """Determina qué proveedor y modelo de IA están activos para la consola."""
    pref = (settings.ADMIN_BOT_PROVEEDOR or "auto").strip().lower()
    tiene_gemini = bool(settings.GEMINI_API_KEY)
    tiene_anthropic = bool(settings.TITTANBOT_API_KEY)

    if pref == "gemini" and tiene_gemini:
        return {"activo": True, "proveedor": "gemini", "modelo": settings.ADMIN_BOT_MODELO_GEMINI}
    if pref == "anthropic" and tiene_anthropic:
        return {"activo": True, "proveedor": "anthropic", "modelo": settings.ADMIN_BOT_MODELO_ANTHROPIC}
    if pref == "auto":
        if tiene_gemini:
            return {"activo": True, "proveedor": "gemini", "modelo": settings.ADMIN_BOT_MODELO_GEMINI}
        if tiene_anthropic:
            return {"activo": True, "proveedor": "anthropic", "modelo": settings.ADMIN_BOT_MODELO_ANTHROPIC}
    return {
        "activo": False,
        "proveedor": None,
        "modelo": None,
        "detalle": "Configure GEMINI_API_KEY (Google AI Studio) o TITTANBOT_API_KEY (Anthropic) en el servidor.",
    }


def configurado() -> bool:
    return bool(info_proveedor()["activo"])


async def _consumir_cupo(usuario: str) -> None:
    hoy = datetime.now().strftime("%Y%m%d")
    try:
        r = sesiones._r()
        n = await r.incr(f"tw:adminbot:{usuario}:{hoy}")
        if n == 1:
            await r.expire(f"tw:adminbot:{usuario}:{hoy}", 36 * 3600)
    except Exception:  # noqa: BLE001
        return
    if n > settings.ADMIN_BOT_TOPE_DIA:
        raise HTTPException(
            429,
            f"Alcanzó el límite diario de {settings.ADMIN_BOT_TOPE_DIA} mensajes del asistente admin.",
        )


async def _conversacion(
    db: AsyncSession,
    usuario: str,
    cid: Optional[int],
    primer_mensaje: str,
    canal: str = "WEB",
    chat_externo_id: Optional[str] = None,
) -> AdminBotConversacion:
    if cid:
        c = await db.get(AdminBotConversacion, cid)
        if c and c.usuario == usuario:
            return c
    if chat_externo_id:
        c = (
            await db.execute(
                select(AdminBotConversacion)
                .where(
                    AdminBotConversacion.usuario == usuario,
                    AdminBotConversacion.canal == canal,
                    AdminBotConversacion.chat_externo_id == chat_externo_id,
                )
                .order_by(desc(AdminBotConversacion.ultimo_en))
                .limit(1)
            )
        ).scalar_one_or_none()
        if c:
            return c
    c = AdminBotConversacion(
        usuario=usuario,
        canal=canal,
        chat_externo_id=chat_externo_id,
        titulo=primer_mensaje[:120],
        ultimo_en=datetime.utcnow(),
    )
    db.add(c)
    await db.flush()
    return c


async def _historia(db: AsyncSession, cid: int, limite: int = 20) -> List[Dict[str, str]]:
    filas = (
        await db.execute(
            select(AdminBotMensaje)
            .where(AdminBotMensaje.conversacion_id == cid)
            .order_by(AdminBotMensaje.id.desc())
            .limit(limite)
        )
    ).scalars().all()
    msgs = [
        {"role": "assistant" if m.rol == "asistente" else "user", "content": m.texto}
        for m in reversed(filas)
        if m.texto
    ]
    salida: List[Dict[str, str]] = []
    for m in msgs:
        if salida and salida[-1]["role"] == m["role"]:
            salida[-1]["content"] += "\n\n" + m["content"]
        elif salida or m["role"] == "user":
            salida.append(dict(m))
    if salida and salida[-1]["role"] == "user":
        salida.pop()
    return salida


def _contexto_sistema(miembro: Miembro, canal: str) -> str:
    ahora = datetime.now()
    permisos_txt = ", ".join(miembro.permisos) if miembro.permisos else "(ninguno)"
    return (
        f"Operador conectado: {miembro.usuario} · Rol: {miembro.rol} · Canal: {canal}.\n"
        f"Permisos activos: {permisos_txt}.\n"
        f"Fecha y hora actual (Colombia): {ahora:%Y-%m-%d %H:%M}."
    )


async def _anotar(
    ctx: ContextoAdmin,
    herramienta: str,
    args: dict,
    res: dict,
    confirmada: bool,
) -> None:
    try:
        ctx.db.add(
            AdminBotAccion(
                conversacion_id=ctx.conversacion_id,
                usuario=ctx.miembro.usuario,
                canal=ctx.canal,
                herramienta=herramienta,
                argumentos=json.dumps(args or {}, ensure_ascii=False, default=str)[:2000],
                confirmada=confirmada,
                exito=bool(res.get("exito")),
                resultado=str(res.get("resultado", ""))[:2000],
            )
        )
        await ctx.db.flush()
    except Exception:  # noqa: BLE001
        log.warning("AdminBot: no se pudo anotar %s", herramienta)


async def _correr_consulta(h: HerramientaAdmin, args: dict, ctx: ContextoAdmin) -> Dict[str, Any]:
    if not puede_miembro(ctx.miembro, h):
        res = {"exito": False, "resultado": "Su rol en la consola no tiene permiso para esta consulta."}
    else:
        try:
            datos = await h.consultar(ctx, args or {})  # type: ignore[misc]
            ok = not (isinstance(datos, dict) and "error" in datos)
            txt = json.dumps(datos, ensure_ascii=False, default=str)
            if len(txt) > 9000:
                txt = txt[:9000] + "… [recortado]"
            res = {"exito": ok, "resultado": txt}
        except Exception as e:  # noqa: BLE001
            log.exception("AdminBot: falló consulta %s", h.nombre)
            try:
                await ctx.db.rollback()
            except Exception:
                pass
            res = {"exito": False, "resultado": f"Error al consultar: {type(e).__name__}"}
    await _anotar(ctx, h.nombre, args, res, confirmada=False)
    return res


async def _correr_accion(h: HerramientaAdmin, args: dict, ctx: ContextoAdmin) -> Dict[str, Any]:
    if not puede_miembro(ctx.miembro, h):
        res = {"exito": False, "resultado": "Su rol en la consola no tiene permiso para ejecutar esta acción."}
        await _anotar(ctx, h.nombre, args, res, confirmada=True)
        return res
    try:
        res = await h.accion(ctx, args or {})  # type: ignore[misc]
    except (KeyError, ValueError, TypeError) as e:
        res = {"exito": False, "resultado": f"Datos incompletos o inválidos: {e}"}
    except Exception as e:  # noqa: BLE001
        log.exception("AdminBot: falló acción %s", h.nombre)
        res = {"exito": False, "resultado": f"Error ejecutando acción: {type(e).__name__}"}
    await _anotar(ctx, h.nombre, args, res, confirmada=True)
    return res


# ═════════════════════════════════════════════════════════════════════════════
# ADAPTADOR GOOGLE GEMINI (REST API v1beta · Function Calling nativo)
# ═════════════════════════════════════════════════════════════════════════════


def _schema_para_gemini(schema: dict) -> dict:
    """Convierte un JSON Schema estándar al subconjunto OpenAPI de Gemini."""
    if not isinstance(schema, dict):
        return {"type": "STRING"}
    mapa = {
        "object": "OBJECT",
        "string": "STRING",
        "integer": "INTEGER",
        "number": "NUMBER",
        "boolean": "BOOLEAN",
        "array": "ARRAY",
    }
    tipo = mapa.get(str(schema.get("type", "string")).lower(), "STRING")
    out: Dict[str, Any] = {"type": tipo}
    if schema.get("description"):
        out["description"] = schema["description"]
    if schema.get("enum"):
        out["enum"] = list(schema["enum"])
    if tipo == "OBJECT":
        props = {k: _schema_para_gemini(v) for k, v in (schema.get("properties") or {}).items()}
        out["properties"] = props
        if schema.get("required"):
            out["required"] = list(schema["required"])
    elif tipo == "ARRAY":
        out["items"] = _schema_para_gemini(schema.get("items") or {"type": "string"})
    return out


def _declaraciones_gemini(abiertas: List[HerramientaAdmin]) -> List[dict]:
    return [
        {
            "name": h.nombre,
            "description": h.descripcion,
            "parameters": _schema_para_gemini(h.esquema),
        }
        for h in abiertas
    ]


async def _bucle_gemini(
    ctx: ContextoAdmin,
    modelo: str,
    historia: List[Dict[str, str]],
    mensaje: str,
    abiertas: List[HerramientaAdmin],
) -> Tuple[str, Optional[dict]]:
    url = f"{GEMINI_API_BASE}/{modelo}:generateContent"
    declaraciones = _declaraciones_gemini(abiertas)
    sistema_txt = f"{PROMPT_ADMIN}\n\n{_contexto_sistema(ctx.miembro, ctx.canal)}"

    contents: List[dict] = [
        {"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
        for m in historia
    ]
    contents.append({"role": "user", "parts": [{"text": mensaje}]})

    async with httpx.AsyncClient(timeout=95.0) as cli:
        for _ in range(settings.ADMIN_BOT_MAX_VUELTAS):
            payload: Dict[str, Any] = {
                "systemInstruction": {"parts": [{"text": sistema_txt}]},
                "contents": contents,
                "generationConfig": {"temperature": 0.2, "maxOutputTokens": 4096},
            }
            if declaraciones:
                payload["tools"] = [{"functionDeclarations": declaraciones}]

            try:
                r = await cli.post(url, params={"key": settings.GEMINI_API_KEY}, json=payload)
            except httpx.HTTPError as e:
                log.error("AdminBot Gemini conexión: %s", e)
                raise HTTPException(502, "No se pudo conectar con Google Gemini. Intente de nuevo.")

            if r.status_code == 429:
                raise HTTPException(503, "Google Gemini alcanzó temporalmente su límite de cuota. Intente en un minuto.")
            if r.status_code in (401, 403):
                log.error("AdminBot Gemini auth %s: %s", r.status_code, r.text[:300])
                raise HTTPException(503, "La clave GEMINI_API_KEY fue rechazada por Google AI Studio.")
            if r.status_code >= 400:
                log.error("AdminBot Gemini %s: %s", r.status_code, r.text[:400])
                raise HTTPException(502, f"Google Gemini devolvió error {r.status_code}. Revise el modelo configurado ({modelo}).")

            data = r.json()
            cands = data.get("candidates") or []
            if not cands:
                return "No obtuve respuesta del modelo. Intente reformular su consulta.", None

            partes = (cands[0].get("content") or {}).get("parts") or []
            textos = [p["text"] for p in partes if "text" in p and p["text"] and not p.get("thought")]
            llamadas = [p["functionCall"] for p in partes if "functionCall" in p]

            if not llamadas:
                return "\n\n".join(textos).strip(), None

            # Si alguna llamada es destructiva, detenemos el turno y pedimos confirmación.
            accion = next(
                (fc for fc in llamadas if POR_NOMBRE.get(fc.get("name")) and POR_NOMBRE[fc["name"]].destructiva),
                None,
            )
            if accion is not None:
                return (
                    "\n\n".join(textos).strip(),
                    {"herramienta": accion["name"], "argumentos": dict(accion.get("args") or {})},
                )

            # Ejecutamos todas las consultas de este turno y devolvemos los resultados.
            contents.append({"role": "model", "parts": partes})
            respuestas_fn = []
            for fc in llamadas:
                nombre_fn = fc.get("name") or ""
                h = POR_NOMBRE.get(nombre_fn)
                if h is None:
                    res = {"exito": False, "resultado": f"No existe la herramienta {nombre_fn}."}
                else:
                    res = await _correr_consulta(h, dict(fc.get("args") or {}), ctx)
                respuestas_fn.append({
                    "functionResponse": {
                        "name": nombre_fn,
                        "response": {"exito": res["exito"], "contenido": res["resultado"]},
                    }
                })
            contents.append({"role": "user", "parts": respuestas_fn})

    return "La consulta tomó demasiados pasos y me detuve. ¿Puede darme un poco más de detalle?", None


# ═════════════════════════════════════════════════════════════════════════════
# ADAPTADOR ANTHROPIC CLAUDE
# ═════════════════════════════════════════════════════════════════════════════

CON_RESPALDO = ("claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-1", "claude-fable-5")


async def _bucle_anthropic(
    ctx: ContextoAdmin,
    modelo: str,
    historia: List[Dict[str, str]],
    mensaje: str,
    abiertas: List[HerramientaAdmin],
) -> Tuple[str, Optional[dict]]:
    import anthropic

    herramientas = [h.para_anthropic() for h in abiertas]
    if herramientas:
        herramientas[-1] = {**herramientas[-1], "cache_control": {"type": "ephemeral"}}
    sistema = [
        {"type": "text", "text": PROMPT_ADMIN, "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": _contexto_sistema(ctx.miembro, ctx.canal)},
    ]
    mensajes: List[dict] = [*historia, {"role": "user", "content": mensaje}]
    op: Dict[str, Any] = {"model": modelo, "output_config": {"effort": settings.ADMIN_BOT_ESFUERZO}}
    if modelo in CON_RESPALDO:
        op.update(betas=["server-side-fallback-2026-07-01"], fallbacks="default")

    cli = anthropic.AsyncAnthropic(api_key=settings.TITTANBOT_API_KEY, timeout=95.0, max_retries=2)
    try:
        for _ in range(settings.ADMIN_BOT_MAX_VUELTAS):
            resp = await cli.beta.messages.create(
                max_tokens=8192,
                system=sistema,
                tools=herramientas,
                messages=mensajes,
                **op,
            )
            if resp.stop_reason == "refusal":
                return "No puedo ayudarle con esa solicitud.", None
            textos = [b.text for b in resp.content if b.type == "text" and b.text]
            usos = [b for b in resp.content if b.type == "tool_use"]
            if resp.stop_reason != "tool_use" or not usos:
                return "\n\n".join(textos).strip(), None
            accion = next(
                (u for u in usos if POR_NOMBRE.get(u.name) and POR_NOMBRE[u.name].destructiva),
                None,
            )
            if accion is not None:
                return (
                    "\n\n".join(textos).strip(),
                    {"herramienta": accion.name, "argumentos": dict(accion.input or {})},
                )
            mensajes.append({"role": "assistant", "content": resp.content})
            resultados = []
            for u in usos:
                h = POR_NOMBRE.get(u.name)
                if h is None:
                    res = {"exito": False, "resultado": f"No existe la herramienta {u.name}."}
                else:
                    res = await _correr_consulta(h, dict(u.input or {}), ctx)
                resultados.append({
                    "type": "tool_result",
                    "tool_use_id": u.id,
                    "content": res["resultado"],
                    "is_error": not res["exito"],
                })
            mensajes.append({"role": "user", "content": resultados})
    except anthropic.RateLimitError:
        raise HTTPException(503, "El modelo IA está ocupado en este momento. Intente en un minuto.")
    except anthropic.AuthenticationError:
        raise HTTPException(503, "La clave de Anthropic (TITTANBOT_API_KEY) fue rechazada.")
    except anthropic.APIStatusError as e:
        log.error("AdminBot Anthropic %s: %s", e.status_code, getattr(e, "message", e))
        raise HTTPException(502, "El asistente IA no pudo responder. Intente de nuevo.")
    except anthropic.APIConnectionError:
        raise HTTPException(502, "No se pudo conectar con el modelo IA. Intente de nuevo.")

    return "Esto tomó demasiados pasos y me detuve. ¿Puede detallar un poco más qué necesita?", None


# ═════════════════════════════════════════════════════════════════════════════
# PUNTOS DE ENTRADA: RESPONDER Y CONFIRMAR
# ═════════════════════════════════════════════════════════════════════════════


async def responder(
    *,
    db: AsyncSession,
    miembro: Miembro,
    headers: Dict[str, str],
    mensaje: str,
    conversacion_id: Optional[int] = None,
    canal: str = "WEB",
    chat_externo_id: Optional[str] = None,
) -> dict:
    prov = info_proveedor()
    if not prov["activo"]:
        raise HTTPException(503, prov.get("detalle") or "El asistente IA de administración no está activado.")

    mensaje = (mensaje or "").strip()
    if not mensaje:
        raise HTTPException(422, "Escriba su consulta o petición.")
    if len(mensaje) > 4000:
        raise HTTPException(422, "El mensaje supera los 4.000 caracteres.")

    await _consumir_cupo(miembro.usuario)

    conv = await _conversacion(db, miembro.usuario, conversacion_id, mensaje, canal, chat_externo_id)
    conv.pendiente = None
    historia = await _historia(db, conv.id)
    ctx = ContextoAdmin(db=db, miembro=miembro, headers=headers, canal=canal, conversacion_id=conv.id)
    abiertas = disponibles(miembro)

    if prov["proveedor"] == "gemini":
        texto, pendiente = await _bucle_gemini(ctx, prov["modelo"], historia, mensaje, abiertas)
    else:
        texto, pendiente = await _bucle_anthropic(ctx, prov["modelo"], historia, mensaje, abiertas)

    resumen = None
    if pendiente:
        h = POR_NOMBRE[pendiente["herramienta"]]
        try:
            resumen = await h.resumir(ctx, pendiente["argumentos"])  # type: ignore[misc]
        except ValueError as e:
            pendiente, resumen = None, None
            texto = (texto + "\n\n" if texto else "") + str(e)
        except Exception:  # noqa: BLE001
            resumen = h.descripcion.split(".")[0]

    if pendiente:
        conv.pendiente = json.dumps({**pendiente, "resumen": resumen}, ensure_ascii=False, default=str)
        texto = texto or "Revise los detalles y confirme para ejecutar:"

    db.add(AdminBotMensaje(conversacion_id=conv.id, rol="usuario", texto=mensaje, canal=canal))
    if texto:
        db.add(
            AdminBotMensaje(
                conversacion_id=conv.id,
                rol="asistente",
                texto=texto + (f"\n\n[Propuesta: {resumen}]" if resumen else ""),
                canal=canal,
            )
        )
    conv.ultimo_en = datetime.utcnow()
    await db.commit()

    salida: Dict[str, Any] = {
        "conversacion_id": conv.id,
        "texto": texto,
        "proveedor": prov["proveedor"],
        "modelo": prov["modelo"],
    }
    if pendiente:
        salida["accion"] = {"herramienta": pendiente["herramienta"], "resumen": resumen}
    return salida


async def confirmar(
    *,
    db: AsyncSession,
    miembro: Miembro,
    headers: Dict[str, str],
    conversacion_id: int,
    aceptar: bool,
    canal: str = "WEB",
) -> dict:
    conv = await db.get(AdminBotConversacion, conversacion_id)
    if not conv or conv.usuario != miembro.usuario:
        raise HTTPException(404, "Conversación no encontrada.")
    if not conv.pendiente:
        raise HTTPException(409, "No hay ninguna acción pendiente de confirmación.")

    pendiente = json.loads(conv.pendiente)
    conv.pendiente = None
    if not aceptar:
        texto = "Acción cancelada. No se realizó ningún cambio."
        exito = False
    else:
        h = POR_NOMBRE.get(pendiente["herramienta"])
        if h is None or not h.destructiva:
            raise HTTPException(400, "Esa acción no se puede confirmar.")
        ctx = ContextoAdmin(db=db, miembro=miembro, headers=headers, canal=canal, conversacion_id=conv.id)
        res = await _correr_accion(h, pendiente["argumentos"], ctx)
        exito = bool(res["exito"])
        if exito:
            texto = f"Listo. {_formatear_exito(h.nombre, res['resultado'])}"
        else:
            texto = f"No se pudo ejecutar: {res['resultado']}"

    db.add(AdminBotMensaje(conversacion_id=conv.id, rol="asistente", texto=texto, canal=canal))
    conv.ultimo_en = datetime.utcnow()
    await db.commit()
    return {"conversacion_id": conv.id, "texto": texto, "exito": exito}


def _formatear_exito(herramienta: str, resultado: str) -> str:
    try:
        d = json.loads(resultado)
    except Exception:
        return resultado or "Quedó ejecutado correctamente."
    if isinstance(d, dict):
        if d.get("clave_temporal"):
            return f"Usuario **{d.get('username')}** listo. Clave temporal (entregar una sola vez): `{d['clave_temporal']}`."
        if d.get("numero"):
            return f"Quedó registrado con el número **{d['numero']}**."
        if d.get("clave"):
            return f"Quedó registrado con la clave **{d['clave']}**."
        if "enviados" in d:
            return f"Enviado correctamente ({d['enviados']} envío(s) exitoso(s), {d.get('errores', 0)} error(es))."
        if d.get("nombre") and herramienta == "crear_automatizacion":
            return f"Automatización **«{d['nombre']}»** creada y activa (#{d.get('id')})."
    return "Quedó ejecutado correctamente."


async def generar_reporte_ia(
    db: AsyncSession,
    miembro: Miembro,
    prompt_personalizado: str,
) -> str:
    """Ejecuta una consulta de solo lectura para una automatización de tipo PROMPT_IA."""
    prov = info_proveedor()
    if not prov["activo"]:
        from app.core.admin_bot.herramientas import construir_resumen_plataforma
        from app.core.admin_bot.automatizaciones import formatear_estatus_texto

        ctx = ContextoAdmin(db=db, miembro=miembro, headers={}, canal="AUTO")
        return formatear_estatus_texto(await construir_resumen_plataforma(ctx))

    ctx = ContextoAdmin(db=db, miembro=miembro, headers={}, canal="AUTO")
    # Solo herramientas de lectura para reportes automatizados sin interacción humana.
    solo_lectura = [h for h in disponibles(miembro) if not h.destructiva]
    instruccion = (
        f"Genera un mensaje ejecutivo conciso listo para enviar por Telegram/WhatsApp "
        f"(sin saludos innecesarios ni confirmaciones).\nSolicitud: {prompt_personalizado}"
    )
    if prov["proveedor"] == "gemini":
        texto, _ = await _bucle_gemini(ctx, prov["modelo"], [], instruccion, solo_lectura)
    else:
        texto, _ = await _bucle_anthropic(ctx, prov["modelo"], [], instruccion, solo_lectura)
    return texto or "Sin novedades para reportar."
