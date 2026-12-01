"""
Herramientas del Bot IA de la Consola de Administración.

Principios de seguridad y fidelidad:
  1. Cada herramienta declara qué permisos de `roles_consola.py` requiere.
     Si el `Miembro` logueado (en web, APK, Telegram o WhatsApp) no tiene esos
     permisos, el modelo ni siquiera ve la herramienta y el ejecutor vuelve a
     verificarla antes de correrla.
  2. Las consultas leen únicamente lo que el permiso habilita (por ejemplo,
     `resumen_plataforma` omite contabilidad si el miembro no tiene
     `contabilidad.ver`).
  3. Las acciones mutadoras (`destructiva=True`) NUNCA se ejecutan sin
     confirmación explícita del usuario. Al confirmarse, pasan por la propia
     API interna ASGI con la sesión verificada del operador (heredando todas las
     validaciones y dejando rastro en `plataforma_bitacora` y `admin_bot_accion`).
"""
import asyncio
import json
import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

import httpx
from sqlalchemy import desc, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import mensajeria, sesiones
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.permisos_consola import Miembro
from app.core.roles_consola import POR_CLAVE
from app.core.security import create_access_token
from app.core.tenant import ESQUEMA_PLATAFORMA
from app.infrastructure.models.admin_bot import (
    AdminAutomatizacion,
    AdminAutomatizacionLog,
    AdminMensajeriaCanal,
)
from app.infrastructure.models.plataforma import (
    PlataformaBitacora,
    PlataformaCliente,
    PlataformaMiembro,
)

log = logging.getLogger(__name__)

# Roles con capacidad de gestión de automatizaciones (no solo lectura).
PERMISOS_AUTOMATIZACION = ("empresas.editar", "soporte.atender", "comercial.editar", "equipo.gestionar")


@dataclass
class ContextoAdmin:
    db: AsyncSession
    miembro: Miembro
    headers: Dict[str, str]
    canal: str = "WEB"
    conversacion_id: Optional[int] = None


@dataclass
class HerramientaAdmin:
    nombre: str
    descripcion: str
    esquema: dict
    # Si `cualquiera=True`, basta tener AL MENOS uno de los permisos listados.
    # Si `cualquiera=False`, se requieren TODOS. Vacío = cualquier miembro activo.
    permisos: Tuple[str, ...] = ()
    cualquiera: bool = False
    destructiva: bool = False
    consultar: Optional[Callable[[ContextoAdmin, dict], Awaitable[dict]]] = None
    construir: Optional[Callable[[dict], Tuple[str, str, Optional[dict], Optional[dict]]]] = None
    resumir: Optional[Callable[[ContextoAdmin, dict], Awaitable[str]]] = None
    accion: Optional[Callable[[ContextoAdmin, dict], Awaitable[dict]]] = None

    def para_anthropic(self) -> dict:
        return {"name": self.nombre, "description": self.descripcion, "input_schema": self.esquema}


def puede_miembro(miembro: Miembro, h: HerramientaAdmin) -> bool:
    if not h.permisos:
        return True
    if h.cualquiera:
        return any(miembro.puede(p) for p in h.permisos)
    return all(miembro.puede(p) for p in h.permisos)


def _obj(props: dict, requeridos: Tuple[str, ...] = ()) -> dict:
    return {
        "type": "object",
        "properties": props,
        "required": list(requeridos),
        "additionalProperties": False,
    }


def _corto(datos: Any, limite: int = 8000) -> str:
    txt = json.dumps(datos, ensure_ascii=False, default=str) if not isinstance(datos, str) else datos
    return txt if len(txt) <= limite else txt[:limite] + "… [recortado]"


@asynccontextmanager
async def _cabeceras_operador(ctx: ContextoAdmin):
    """Devuelve cabeceras con un JWT válido del operador.

    En Web/APK reutiliza el `Authorization` del request. En Telegram/WhatsApp
    emite una sesión efímera de 60 segundos para el miembro verificado y la
    revoca al terminar, garantizando que toda mutación pase por la API real.
    """
    if ctx.headers.get("authorization"):
        yield {
            "authorization": ctx.headers["authorization"],
            "x-inactividad": "0",
            "content-type": "application/json",
        }
        return

    operador = (
        await ctx.db.execute(
            select(PlataformaCliente).where(PlataformaCliente.es_operador == True)  # noqa: E712
        )
    ).scalar_one_or_none()
    if not operador:
        raise ValueError("No hay una empresa operadora configurada en la plataforma.")

    async with AsyncSessionLocal(info={"esquema": operador.esquema}) as s_op:
        fila = (
            await s_op.execute(
                text("SELECT id, activo, bloqueado FROM usuarios WHERE username = :u"),
                {"u": ctx.miembro.usuario},
            )
        ).first()
    if not fila or not fila[1] or fila[2]:
        raise ValueError(f"El usuario «{ctx.miembro.usuario}» está inactivo o bloqueado.")

    uid = int(fila[0])
    sid = await sesiones.crear(uid, operador.esquema, operador.codigo)
    token = create_access_token(
        uid,
        cliente=operador.codigo,
        esquema=operador.esquema,
        usuario=ctx.miembro.usuario,
        sesion=sid,
    )
    try:
        yield {
            "authorization": f"Bearer {token}",
            "x-inactividad": "0",
            "content-type": "application/json",
        }
    finally:
        try:
            await sesiones.cerrar(sid)
        except Exception:  # noqa: BLE001
            pass


async def llamar_api_admin(
    ctx: ContextoAdmin,
    metodo: str,
    ruta: str,
    cuerpo: Optional[dict] = None,
    params: Optional[dict] = None,
) -> httpx.Response:
    """Sub-petición ASGI en proceso hacia la propia API FastAPI."""
    from app.main import app  # diferido para evitar ciclos de importación

    async with _cabeceras_operador(ctx) as cabeceras:
        async def ir() -> httpx.Response:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://adminbot.interno",
                timeout=90,
            ) as cli:
                return await cli.request(metodo, ruta, headers=cabeceras, json=cuerpo, params=params)

        return await asyncio.create_task(ir())


def _detalle_resp(resp: httpx.Response) -> Any:
    try:
        c = resp.json()
    except Exception:
        return resp.text[:500]
    return c.get("detail", c) if isinstance(c, dict) else c


async def _get_api(ctx: ContextoAdmin, ruta: str, params: Optional[dict] = None) -> dict:
    resp = await llamar_api_admin(ctx, "GET", ruta, params=params)
    if 200 <= resp.status_code < 300:
        data = resp.json()
        return data if isinstance(data, dict) else {"items": data, "total": len(data)}
    return {"error": str(_detalle_resp(resp)), "status": resp.status_code}


async def _buscar_empresa_por_ref(db: AsyncSession, ref: str) -> Optional[PlataformaCliente]:
    ref_limpia = (ref or "").strip()
    if not ref_limpia:
        return None
    if ref_limpia.isdigit():
        emp = await db.get(PlataformaCliente, int(ref_limpia))
        if emp:
            return emp
    r = await db.execute(
        select(PlataformaCliente).where(
            (func.lower(PlataformaCliente.codigo) == ref_limpia.lower())
            | (PlataformaCliente.nombre.ilike(f"%{ref_limpia}%"))
        )
    )
    return r.scalars().first()


# ═════════════════════════════════════════════════════════════════════════════
# CONSULTAS DE LA CONSOLA
# ═════════════════════════════════════════════════════════════════════════════


async def construir_resumen_plataforma(ctx: ContextoAdmin, incluir_detalle: bool = False) -> dict:
    """Arma el estatus consolidado de la plataforma filtrando por permisos del miembro."""
    m = ctx.miembro
    ahora = datetime.now()
    salida: Dict[str, Any] = {
        "fecha_hora": ahora.strftime("%Y-%m-%d %H:%M"),
        "operador": m.usuario,
        "rol": m.rol,
    }

    if m.puede("empresas.ver"):
        empresas = (await ctx.db.execute(select(PlataformaCliente))).scalars().all()
        activas = [e for e in empresas if e.activo]
        suspendidas = [e for e in empresas if not e.activo]
        salida["empresas"] = {
            "total": len(empresas),
            "activas": len(activas),
            "suspendidas": len(suspendidas),
            "suspendidas_nombres": [f"{e.nombre} ({e.codigo})" for e in suspendidas[:10]],
        }
        # Fallos de interfaz (últimos 7 días)
        fallos = await _get_api(ctx, "/api/v1/plataforma/fallos", {"dias": 7, "incluir_atendidos": False})
        if "error" not in fallos:
            items = fallos.get("items") or []
            salida["fallos_7d"] = {
                "grupos_abiertos": len(items),
                "ocurrencias": sum(int(f.get("veces") or f.get("cantidad") or 1) for f in items),
                "principales": [
                    {
                        "mensaje": str(f.get("mensaje") or "")[:100],
                        "veces": f.get("veces") or f.get("cantidad") or 1,
                        "empresa": f.get("empresa"),
                    }
                    for f in items[:5]
                ],
            }

    if m.puede("contabilidad.ver"):
        cont = await _get_api(ctx, "/api/v1/plataforma/contabilidad")
        if "error" not in cont:
            clientes = cont.get("clientes") or []
            en_mora = [c for c in clientes if int(c.get("dias_mora") or 0) > 0]
            salida["contabilidad"] = {
                "ingreso_recurrente": cont.get("ingreso_recurrente"),
                "facturado": cont.get("facturado"),
                "recaudado": cont.get("recaudado"),
                "por_cobrar": cont.get("por_cobrar"),
                "empresas_en_mora": cont.get("empresas_en_mora", len(en_mora)),
                "top_mora": [
                    {
                        "codigo": c.get("codigo"),
                        "nombre": c.get("nombre"),
                        "saldo": c.get("saldo"),
                        "dias_mora": c.get("dias_mora"),
                    }
                    for c in sorted(en_mora, key=lambda x: int(x.get("dias_mora") or 0), reverse=True)[:5]
                ],
            }

    if m.puede("soporte.ver"):
        res = await _get_api(ctx, "/api/v1/soporte/resumen")
        if "error" not in res:
            salida["soporte"] = res
        prosp = await _get_api(ctx, "/api/v1/soporte/prospectos", {"estado": "NUEVO"})
        if "error" not in prosp:
            items = prosp.get("items") or []
            salida["prospectos_nuevos"] = {
                "total": len(items),
                "muestra": [
                    {"id": p.get("id"), "nombre": p.get("nombre"), "empresa": p.get("empresa")}
                    for p in items[:5]
                ],
            }

    if m.puede("gestion.ver"):
        proys = await _get_api(ctx, "/api/v1/gestion/proyectos")
        if "error" not in proys:
            items = proys.get("items") or []
            salida["proyectos"] = {
                "total": len(items),
                "incidencias_abiertas": sum(int(p.get("abiertas") or 0) for p in items),
                "lista": [
                    {"clave": p.get("clave"), "nombre": p.get("nombre"), "abiertas": p.get("abiertas")}
                    for p in items[:8]
                ],
            }

    # Canales y automatizaciones activas
    canales_activos = (
        await ctx.db.execute(
            select(func.count()).select_from(AdminMensajeriaCanal).where(AdminMensajeriaCanal.activo == True)  # noqa: E712
        )
    ).scalar() or 0
    autos_activas = (
        await ctx.db.execute(
            select(func.count()).select_from(AdminAutomatizacion).where(AdminAutomatizacion.activo == True)  # noqa: E712
        )
    ).scalar() or 0
    salida["mensajeria"] = {
        "canales_servidor": mensajeria.canales(),
        "destinatarios_activos": int(canales_activos),
        "automatizaciones_activas": int(autos_activas),
    }

    if incluir_detalle and m.puede("bitacora.ver"):
        bit = (
            await ctx.db.execute(
                select(PlataformaBitacora).order_by(desc(PlataformaBitacora.fecha)).limit(6)
            )
        ).scalars().all()
        salida["ultimas_acciones"] = [
            {
                "fecha": b.fecha.strftime("%Y-%m-%d %H:%M") if b.fecha else None,
                "actor": b.actor,
                "accion": b.accion,
                "empresa": b.empresa_codigo,
                "detalle": (b.detalle or "")[:120],
            }
            for b in bit
        ]

    return salida


async def _q_resumen_plataforma(ctx: ContextoAdmin, a: dict) -> dict:
    return await construir_resumen_plataforma(ctx, incluir_detalle=bool(a.get("incluir_bitacora")))


async def _q_listar_empresas(ctx: ContextoAdmin, a: dict) -> dict:
    res = await _get_api(ctx, "/api/v1/plataforma/empresas")
    if "error" in res:
        return res
    items = res.get("items") or []
    busqueda = (a.get("buscar") or "").strip().lower()
    solo_estado = (a.get("estado") or "").upper()
    filtradas = []
    for e in items:
        if solo_estado == "ACTIVAS" and not e.get("activo"):
            continue
        if solo_estado == "SUSPENDIDAS" and e.get("activo"):
            continue
        if busqueda and busqueda not in f"{e.get('codigo', '')} {e.get('nombre', '')} {e.get('nit', '')}".lower():
            continue
        filtradas.append({
            "id": e.get("id"),
            "codigo": e.get("codigo"),
            "nombre": e.get("nombre"),
            "nit": e.get("nit"),
            "activo": e.get("activo"),
            "es_operador": e.get("es_operador"),
            "usuarios": e.get("usuarios"),
            "usuarios_activos": e.get("usuarios_activos"),
        })
    return {"total": len(filtradas), "empresas": filtradas[:40]}


async def _q_detalle_empresa(ctx: ContextoAdmin, a: dict) -> dict:
    emp = await _buscar_empresa_por_ref(ctx.db, str(a.get("empresa") or ""))
    if not emp:
        return {"error": f"No encontré ninguna empresa que coincida con «{a.get('empresa')}»."}
    salida: Dict[str, Any] = {
        "id": emp.id,
        "codigo": emp.codigo,
        "nombre": emp.nombre,
        "nit": emp.nit,
        "activo": emp.activo,
        "es_operador": emp.es_operador,
        "suspendido_desde": emp.suspendido_desde.isoformat() if emp.suspendido_desde else None,
    }
    if ctx.miembro.puede("empresas.ver"):
        u = await _get_api(ctx, f"/api/v1/plataforma/empresas/{emp.id}/usuarios")
        if "error" not in u:
            items = u.get("items") or []
            salida["usuarios_total"] = len(items)
            salida["usuarios_muestra"] = [
                {"id": x["id"], "username": x["username"], "nombre": f"{x['nombre']} {x['apellido']}".strip(),
                 "rol": x["rol"], "activo": x["activo"], "bloqueado": x.get("bloqueado")}
                for x in items[:20]
            ]
        mods = await _get_api(ctx, f"/api/v1/plataforma/empresas/{emp.id}/modulos")
        if "error" not in mods:
            salida["modulos_activos"] = [x["clave"] for x in (mods.get("items") or []) if x.get("activo")]
        uso = await _get_api(ctx, f"/api/v1/plataforma/empresas/{emp.id}/uso")
        if "error" not in uso:
            salida["uso"] = uso
    if ctx.miembro.puede("comercial.ver"):
        contrato = await _get_api(ctx, f"/api/v1/plataforma/empresas/{emp.id}/contrato")
        if "error" not in contrato:
            salida["contrato"] = contrato
        contactos = await _get_api(ctx, f"/api/v1/plataforma/empresas/{emp.id}/contactos")
        if "error" not in contactos:
            salida["contactos"] = (contactos.get("items") or [])[:10]
    if ctx.miembro.puede("contabilidad.ver"):
        cartera = await _get_api(ctx, f"/api/v1/plataforma/empresas/{emp.id}/cartera")
        if "error" not in cartera:
            salida["cartera"] = cartera
    return salida


async def _q_estado_contabilidad(ctx: ContextoAdmin, a: dict) -> dict:
    params = {}
    if a.get("desde"):
        params["desde"] = a["desde"]
    if a.get("hasta"):
        params["hasta"] = a["hasta"]
    res = await _get_api(ctx, "/api/v1/plataforma/contabilidad", params or None)
    if "error" in res:
        return res
    if a.get("solo_mora"):
        res["clientes"] = [c for c in (res.get("clientes") or []) if int(c.get("dias_mora") or 0) > 0]
    return res


async def _q_facturas_empresa(ctx: ContextoAdmin, a: dict) -> dict:
    emp = await _buscar_empresa_por_ref(ctx.db, str(a.get("empresa") or ""))
    if not emp:
        return {"error": f"No encontré la empresa «{a.get('empresa')}»."}
    facts = await _get_api(ctx, f"/api/v1/plataforma/empresas/{emp.id}/facturas")
    pagos = await _get_api(ctx, f"/api/v1/plataforma/empresas/{emp.id}/pagos")
    return {
        "empresa": {"id": emp.id, "codigo": emp.codigo, "nombre": emp.nombre},
        "facturas": (facts.get("items") or [])[:20],
        "pagos": (pagos.get("items") or [])[:15],
    }


async def _q_cola_soporte(ctx: ContextoAdmin, a: dict) -> dict:
    params = {k: v for k, v in {
        "estado": a.get("estado"),
        "criticidad": a.get("criticidad"),
        "cliente": a.get("cliente"),
        "asignado_a": a.get("asignado_a"),
    }.items() if v}
    resumen = await _get_api(ctx, "/api/v1/soporte/resumen")
    cola = await _get_api(ctx, "/api/v1/soporte/cola", params or None)
    items = cola.get("items") or []
    return {
        "resumen": resumen,
        "total_filtrados": len(items),
        "tickets": [
            {
                "id": t.get("id"),
                "numero": t.get("numero"),
                "asunto": t.get("asunto"),
                "estado": t.get("estado"),
                "criticidad": t.get("criticidad"),
                "cliente_codigo": t.get("cliente_codigo"),
                "asignado_a": t.get("asignado_a"),
                "mensajes": t.get("mensajes"),
                "ultima_actividad": t.get("ultima_actividad"),
            }
            for t in items[:25]
        ],
    }


async def _q_detalle_ticket(ctx: ContextoAdmin, a: dict) -> dict:
    tid = int(a["ticket_id"])
    return await _get_api(ctx, f"/api/v1/soporte/cola/{tid}")


async def _q_prospectos(ctx: ContextoAdmin, a: dict) -> dict:
    params = {"estado": a["estado"]} if a.get("estado") else None
    res = await _get_api(ctx, "/api/v1/soporte/prospectos", params)
    if "error" in res:
        return res
    items = res.get("items") or []
    return {"total": len(items), "prospectos": items[:25]}


async def _q_proyectos_incidencias(ctx: ContextoAdmin, a: dict) -> dict:
    proys = await _get_api(ctx, "/api/v1/gestion/proyectos")
    if "error" in proys:
        return proys
    salida: Dict[str, Any] = {"proyectos": proys.get("items") or []}
    if a.get("proyecto_id") or a.get("texto") or a.get("asignado"):
        filtros = {k: v for k, v in {
            "proyecto_id": a.get("proyecto_id"),
            "texto": a.get("texto"),
            "asignado": a.get("asignado"),
            "limite": 25,
        }.items() if v is not None}
        inc = await _get_api(ctx, "/api/v1/gestion/incidencias", filtros)
        if "error" not in inc:
            salida["incidencias"] = (inc.get("resultados") or [])[:25]
    return salida


async def _q_fallos(ctx: ContextoAdmin, a: dict) -> dict:
    dias = max(1, min(int(a.get("dias") or 14), 90))
    res = await _get_api(
        ctx,
        "/api/v1/plataforma/fallos",
        {"dias": dias, "incluir_atendidos": bool(a.get("incluir_atendidos"))},
    )
    if "error" in res:
        return res
    items = res.get("items") or []
    return {"dias": dias, "total_grupos": len(items), "fallos": items[:20]}


async def _q_bitacora(ctx: ContextoAdmin, a: dict) -> dict:
    params: Dict[str, Any] = {"limite": min(int(a.get("limite") or 30), 100)}
    if a.get("empresa"):
        params["empresa"] = a["empresa"]
    res = await _get_api(ctx, "/api/v1/plataforma/bitacora", params)
    if "error" in res:
        return res
    items = res.get("items") or []
    return {"total": len(items), "asientos": items[:30]}


async def _q_equipo(ctx: ContextoAdmin, a: dict) -> dict:
    res = await _get_api(ctx, "/api/v1/plataforma/equipo")
    return res


async def _q_canales_mensajeria(ctx: ContextoAdmin, a: dict) -> dict:
    filas = (
        await ctx.db.execute(select(AdminMensajeriaCanal).order_by(AdminMensajeriaCanal.alias))
    ).scalars().all()
    bot = await mensajeria.bot_usuario()
    return {
        "canales_servidor": mensajeria.canales(),
        "bot_telegram": bot,
        "destinatarios": [
            {
                "id": f.id,
                "alias": f.alias,
                "tipo": f.tipo,
                "usuario_consola": f.usuario_consola,
                "telefono": f.telefono,
                "telegram_vinculado": bool(f.telegram_chat_id),
                "telegram_titulo": f.telegram_titulo,
                "permite_peticiones": f.permite_peticiones,
                "activo": f.activo,
            }
            for f in filas
        ],
    }


async def _q_automatizaciones(ctx: ContextoAdmin, a: dict) -> dict:
    autos = (
        await ctx.db.execute(select(AdminAutomatizacion).order_by(AdminAutomatizacion.id.desc()))
    ).scalars().all()
    logs = (
        await ctx.db.execute(
            select(AdminAutomatizacionLog).order_by(desc(AdminAutomatizacionLog.id)).limit(15)
        )
    ).scalars().all()
    return {
        "automatizaciones": [
            {
                "id": x.id,
                "nombre": x.nombre,
                "tipo": x.tipo,
                "canal": x.canal,
                "destinatario_ids": x.destinatario_ids or [],
                "frecuencia": x.frecuencia,
                "hora_colombia": x.hora_colombia,
                "dias_semana": x.dias_semana or [],
                "solo_si_hay_novedades": x.solo_si_hay_novedades,
                "activo": x.activo,
                "ultima_ejecucion": x.ultima_ejecucion.isoformat() if x.ultima_ejecucion else None,
                "ultimo_estado": x.ultimo_estado,
                "ultimo_error": x.ultimo_error,
            }
            for x in autos
        ],
        "ultimos_envios": [
            {
                "fecha": l.created_at.isoformat() if l.created_at else None,
                "canal": l.canal,
                "destinatario": l.destinatario_alias,
                "tipo": l.tipo,
                "estado": l.estado,
                "error": l.error,
            }
            for l in logs
        ],
    }


async def _q_salud_servidor(ctx: ContextoAdmin, a: dict) -> dict:
    db_ok = False
    try:
        await ctx.db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    redis_ok = False
    try:
        r = sesiones._r()
        redis_ok = bool(await r.ping())
    except Exception:
        redis_ok = False
    from app.core.admin_bot.motor import info_proveedor

    return {
        "api": "ok",
        "version": settings.VERSION,
        "entorno": settings.ENVIRONMENT,
        "postgres": "ok" if db_ok else "error",
        "redis": "ok" if redis_ok else "error",
        "mensajeria": mensajeria.canales(),
        "ia_admin": info_proveedor(),
        "hora_servidor": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


# ═════════════════════════════════════════════════════════════════════════════
# ACCIONES MUTADORAS (CON CONFIRMACIÓN OBLIGATORIA)
# ═════════════════════════════════════════════════════════════════════════════


async def _resumir_estado_empresa(ctx: ContextoAdmin, a: dict) -> str:
    emp = await _buscar_empresa_por_ref(ctx.db, str(a.get("empresa") or ""))
    if not emp:
        raise ValueError(f"No existe la empresa «{a.get('empresa')}».")
    verbo = "Reactivar" if a.get("activo") else "Suspender"
    return f"{verbo} la empresa {emp.nombre} ({emp.codigo})"


async def _acc_estado_empresa(ctx: ContextoAdmin, a: dict) -> dict:
    emp = await _buscar_empresa_por_ref(ctx.db, str(a.get("empresa") or ""))
    if not emp:
        return {"exito": False, "resultado": "Empresa no encontrada."}
    resp = await llamar_api_admin(
        ctx, "PUT", f"/api/v1/plataforma/empresas/{emp.id}/estado", params={"activo": bool(a["activo"])}
    )
    ok = 200 <= resp.status_code < 300
    return {"exito": ok, "resultado": _corto(resp.json() if ok else _detalle_resp(resp), 1200)}


async def _resumir_modulos_empresa(ctx: ContextoAdmin, a: dict) -> str:
    emp = await _buscar_empresa_por_ref(ctx.db, str(a.get("empresa") or ""))
    if not emp:
        raise ValueError(f"No existe la empresa «{a.get('empresa')}».")
    claves = ", ".join(a.get("claves") or [])
    return f"Actualizar módulos de {emp.nombre} ({emp.codigo}) · Módulos: {claves or '(solo esenciales)'}"


async def _acc_modulos_empresa(ctx: ContextoAdmin, a: dict) -> dict:
    emp = await _buscar_empresa_por_ref(ctx.db, str(a.get("empresa") or ""))
    if not emp:
        return {"exito": False, "resultado": "Empresa no encontrada."}
    resp = await llamar_api_admin(
        ctx, "PUT", f"/api/v1/plataforma/empresas/{emp.id}/modulos", cuerpo={"claves": list(a.get("claves") or [])}
    )
    ok = 200 <= resp.status_code < 300
    return {"exito": ok, "resultado": _corto(resp.json() if ok else _detalle_resp(resp), 1200)}


async def _resumir_crear_usuario(ctx: ContextoAdmin, a: dict) -> str:
    emp = await _buscar_empresa_por_ref(ctx.db, str(a.get("empresa") or ""))
    if not emp:
        raise ValueError(f"No existe la empresa «{a.get('empresa')}».")
    return (
        f"Crear usuario en {emp.nombre} ({emp.codigo}) · "
        f"Usuario: {a.get('username')} · Nombre: {a.get('nombre')} {a.get('apellido', '')} · "
        f"Correo: {a.get('email')} · Rol: {a.get('rol', 'ADMINISTRADOR')}"
    )


async def _acc_crear_usuario(ctx: ContextoAdmin, a: dict) -> dict:
    emp = await _buscar_empresa_por_ref(ctx.db, str(a.get("empresa") or ""))
    if not emp:
        return {"exito": False, "resultado": "Empresa no encontrada."}
    cuerpo = {
        "nombre": a["nombre"],
        "apellido": a.get("apellido") or "",
        "email": a["email"],
        "username": a["username"],
        "rol": a.get("rol") or "ADMINISTRADOR",
        "cargo": a.get("cargo"),
    }
    resp = await llamar_api_admin(ctx, "POST", f"/api/v1/plataforma/empresas/{emp.id}/usuarios", cuerpo=cuerpo)
    ok = 200 <= resp.status_code < 300
    return {"exito": ok, "resultado": _corto(resp.json() if ok else _detalle_resp(resp), 1200)}


async def _resumir_restablecer_clave(ctx: ContextoAdmin, a: dict) -> str:
    emp = await _buscar_empresa_por_ref(ctx.db, str(a.get("empresa") or ""))
    if not emp:
        raise ValueError(f"No existe la empresa «{a.get('empresa')}».")
    return f"Restablecer clave temporal del usuario #{a.get('usuario_id')} en {emp.nombre} ({emp.codigo})"


async def _acc_restablecer_clave(ctx: ContextoAdmin, a: dict) -> dict:
    emp = await _buscar_empresa_por_ref(ctx.db, str(a.get("empresa") or ""))
    if not emp:
        return {"exito": False, "resultado": "Empresa no encontrada."}
    uid = int(a["usuario_id"])
    resp = await llamar_api_admin(ctx, "POST", f"/api/v1/plataforma/empresas/{emp.id}/usuarios/{uid}/clave")
    ok = 200 <= resp.status_code < 300
    return {"exito": ok, "resultado": _corto(resp.json() if ok else _detalle_resp(resp), 1200)}


async def _resumir_responder_ticket(ctx: ContextoAdmin, a: dict) -> str:
    tipo = "Nota interna" if a.get("interno") else "Respuesta visible al cliente"
    return f"{tipo} en ticket #{a.get('ticket_id')} · «{str(a.get('cuerpo') or '')[:140]}»"


async def _acc_responder_ticket(ctx: ContextoAdmin, a: dict) -> dict:
    tid = int(a["ticket_id"])
    resp = await llamar_api_admin(
        ctx,
        "POST",
        f"/api/v1/soporte/cola/{tid}/mensajes",
        cuerpo={"cuerpo": a["cuerpo"], "interno": bool(a.get("interno"))},
    )
    ok = 200 <= resp.status_code < 300
    return {"exito": ok, "resultado": _corto(resp.json() if ok else _detalle_resp(resp), 1200)}


async def _resumir_clasificar_ticket(ctx: ContextoAdmin, a: dict) -> str:
    cambios = ", ".join(f"{k}={v}" for k, v in a.items() if k != "ticket_id" and v is not None)
    return f"Actualizar ticket #{a.get('ticket_id')} · {cambios}"


async def _acc_clasificar_ticket(ctx: ContextoAdmin, a: dict) -> dict:
    tid = int(a["ticket_id"])
    cambios = {k: v for k, v in a.items() if k != "ticket_id" and v is not None}
    resp = await llamar_api_admin(ctx, "PUT", f"/api/v1/soporte/cola/{tid}", cuerpo=cambios)
    ok = 200 <= resp.status_code < 300
    return {"exito": ok, "resultado": _corto(resp.json() if ok else _detalle_resp(resp), 1200)}


async def _resumir_pasar_prospecto(ctx: ContextoAdmin, a: dict) -> str:
    return f"Pasar prospecto #{a.get('prospecto_id')} al CRM de la operadora"


async def _acc_pasar_prospecto(ctx: ContextoAdmin, a: dict) -> dict:
    pid = int(a["prospecto_id"])
    resp = await llamar_api_admin(ctx, "POST", f"/api/v1/soporte/prospectos/{pid}/crm")
    ok = 200 <= resp.status_code < 300
    return {"exito": ok, "resultado": _corto(resp.json() if ok else _detalle_resp(resp), 1200)}


async def _resumir_crear_incidencia(ctx: ContextoAdmin, a: dict) -> str:
    return (
        f"Crear incidencia en proyecto #{a.get('proyecto_id')} · "
        f"Resumen: {a.get('resumen')} · Asignado: {a.get('asignado') or 'sin asignar'}"
    )


async def _acc_crear_incidencia(ctx: ContextoAdmin, a: dict) -> dict:
    cuerpo = {k: v for k, v in a.items() if v is not None}
    resp = await llamar_api_admin(ctx, "POST", "/api/v1/gestion/incidencias", cuerpo=cuerpo)
    ok = 200 <= resp.status_code < 300
    return {"exito": ok, "resultado": _corto(resp.json() if ok else _detalle_resp(resp), 1200)}


async def _resumir_fallo_incidencia(ctx: ContextoAdmin, a: dict) -> str:
    return f"Convertir fallo ({str(a.get('firma') or '')[:40]}) en incidencia · {a.get('resumen') or 'título automático'}"


async def _acc_fallo_incidencia(ctx: ContextoAdmin, a: dict) -> dict:
    cuerpo = {k: v for k, v in a.items() if v is not None}
    resp = await llamar_api_admin(ctx, "POST", "/api/v1/plataforma/fallos/incidencia", cuerpo=cuerpo)
    ok = 200 <= resp.status_code < 300
    return {"exito": ok, "resultado": _corto(resp.json() if ok else _detalle_resp(resp), 1200)}


async def _resumir_registrar_pago(ctx: ContextoAdmin, a: dict) -> str:
    emp = await _buscar_empresa_por_ref(ctx.db, str(a.get("empresa") or ""))
    if not emp:
        raise ValueError(f"No existe la empresa «{a.get('empresa')}».")
    return (
        f"Registrar pago de {emp.nombre} ({emp.codigo}) · "
        f"Monto: {a.get('monto')} {a.get('moneda', 'COP')} · Fecha: {a.get('fecha')}"
    )


async def _acc_registrar_pago(ctx: ContextoAdmin, a: dict) -> dict:
    emp = await _buscar_empresa_por_ref(ctx.db, str(a.get("empresa") or ""))
    if not emp:
        return {"exito": False, "resultado": "Empresa no encontrada."}
    cuerpo = {
        "fecha": a["fecha"],
        "monto": str(a["monto"]),
        "moneda": a.get("moneda") or "COP",
        "metodo": a.get("metodo"),
        "referencia": a.get("referencia"),
        "periodo_desde": a.get("periodo_desde"),
        "periodo_hasta": a.get("periodo_hasta"),
        "notas": a.get("notas"),
    }
    resp = await llamar_api_admin(ctx, "POST", f"/api/v1/plataforma/empresas/{emp.id}/pagos", cuerpo=cuerpo)
    ok = 200 <= resp.status_code < 300
    return {"exito": ok, "resultado": _corto(resp.json() if ok else _detalle_resp(resp), 1200)}


async def _resumir_enviar_mensaje(ctx: ContextoAdmin, a: dict) -> str:
    canal = (a.get("canal") or "TELEGRAM").upper()
    ids = a.get("destinatario_ids") or []
    filas = (
        await ctx.db.execute(select(AdminMensajeriaCanal).where(AdminMensajeriaCanal.id.in_(ids)))
    ).scalars().all() if ids else []
    nombres = ", ".join(f.alias for f in filas) or "todos los activos"
    tipo = "Resumen automático de estatus" if a.get("incluir_estatus") else "Mensaje directo"
    return f"Enviar por {canal} a {nombres} · {tipo}"


async def _acc_enviar_mensaje(ctx: ContextoAdmin, a: dict) -> dict:
    from app.core.admin_bot import automatizaciones as auto_svc

    canal = (a.get("canal") or "TELEGRAM").upper()
    dest_ids = [int(i) for i in (a.get("destinatario_ids") or [])]
    texto = (a.get("mensaje") or "").strip()
    if a.get("incluir_estatus") or not texto:
        resumen = await construir_resumen_plataforma(ctx, incluir_detalle=False)
        bloque = auto_svc.formatear_estatus_texto(resumen)
        texto = f"{texto}\n\n{bloque}".strip() if texto else bloque
    resultado = await auto_svc.enviar_a_canales(
        ctx.db,
        canal=canal,
        destinatario_ids=dest_ids,
        texto=texto,
        tipo="ENVIO_BOT",
    )
    ok = resultado["enviados"] > 0
    return {"exito": ok, "resultado": _corto(resultado, 1200)}


async def _resumir_crear_automatizacion(ctx: ContextoAdmin, a: dict) -> str:
    return (
        f"Crear automatización «{a.get('nombre')}» · Tipo: {a.get('tipo', 'RESUMEN_PLATAFORMA')} · "
        f"Canal: {a.get('canal', 'TELEGRAM')} · Frecuencia: {a.get('frecuencia', 'DIARIA')} "
        f"({a.get('hora_colombia', '08:00')} Colombia)"
    )


async def _acc_crear_automatizacion(ctx: ContextoAdmin, a: dict) -> dict:
    auto = AdminAutomatizacion(
        nombre=str(a["nombre"])[:160],
        descripcion=(a.get("descripcion") or "")[:400] or None,
        tipo=(a.get("tipo") or "RESUMEN_PLATAFORMA").upper(),
        canal=(a.get("canal") or "TELEGRAM").upper(),
        destinatario_ids=[int(i) for i in (a.get("destinatario_ids") or [])],
        frecuencia=(a.get("frecuencia") or "DIARIA").upper(),
        hora_colombia=str(a.get("hora_colombia") or "08:00")[:5],
        dias_semana=[int(d) for d in (a.get("dias_semana") or [0, 1, 2, 3, 4])],
        prompt_personalizado=a.get("prompt_personalizado"),
        solo_si_hay_novedades=bool(a.get("solo_si_hay_novedades")),
        activo=True,
        creado_por=ctx.miembro.usuario,
    )
    ctx.db.add(auto)
    ctx.db.add(
        PlataformaBitacora(
            fecha=datetime.utcnow(),
            actor=ctx.miembro.usuario,
            actor_empresa="consola",
            accion="automatizacion.crear",
            detalle=f"[{ctx.canal}] {auto.nombre} ({auto.canal} · {auto.frecuencia})",
        )
    )
    await ctx.db.flush()
    return {"exito": True, "resultado": _corto({"id": auto.id, "nombre": auto.nombre, "activo": True})}


async def _resumir_alternar_automatizacion(ctx: ContextoAdmin, a: dict) -> str:
    aid = int(a["automatizacion_id"])
    auto = await ctx.db.get(AdminAutomatizacion, aid)
    if not auto:
        raise ValueError(f"No existe la automatización #{aid}.")
    if a.get("eliminar"):
        return f"Eliminar automatización #{aid} («{auto.nombre}»)"
    accion = "Activar" if a.get("activo") else "Pausar"
    return f"{accion} automatización #{aid} («{auto.nombre}»)"


async def _acc_alternar_automatizacion(ctx: ContextoAdmin, a: dict) -> dict:
    aid = int(a["automatizacion_id"])
    auto = await ctx.db.get(AdminAutomatizacion, aid)
    if not auto:
        return {"exito": False, "resultado": "Automatización no encontrada."}
    nombre = auto.nombre
    if a.get("eliminar"):
        await ctx.db.delete(auto)
        detalle = f"[{ctx.canal}] Eliminó automatización #{aid} ({nombre})"
    else:
        auto.activo = bool(a.get("activo"))
        detalle = f"[{ctx.canal}] {'Activó' if auto.activo else 'Pausó'} automatización #{aid} ({nombre})"
    ctx.db.add(
        PlataformaBitacora(
            fecha=datetime.utcnow(),
            actor=ctx.miembro.usuario,
            actor_empresa="consola",
            accion="automatizacion.actualizar",
            detalle=detalle,
        )
    )
    await ctx.db.flush()
    return {"exito": True, "resultado": detalle}


# ═════════════════════════════════════════════════════════════════════════════
# CATÁLOGO COMPLETO DE HERRAMIENTAS ADMIN
# ═════════════════════════════════════════════════════════════════════════════

HERRAMIENTAS: List[HerramientaAdmin] = [
    # ── Consultas ──
    HerramientaAdmin(
        nombre="resumen_plataforma",
        descripcion="Obtiene el estatus ejecutivo consolidado de toda la plataforma TittanWare (empresas activas/suspendidas, cartera/mora, soporte, prospectos, proyectos, fallos recientes y estado de Telegram/WhatsApp), filtrado automáticamente según los permisos del usuario.",
        esquema=_obj({"incluir_bitacora": {"type": "boolean", "description": "Incluir últimas acciones de la bitácora si tiene permiso."}}),
        consultar=_q_resumen_plataforma,
    ),
    HerramientaAdmin(
        nombre="listar_empresas",
        descripcion="Lista empresas clientes registradas en la plataforma con su estado, NIT y número de usuarios.",
        esquema=_obj({
            "buscar": {"type": "string", "description": "Texto para filtrar por código, nombre o NIT."},
            "estado": {"type": "string", "enum": ["TODAS", "ACTIVAS", "SUSPENDIDAS"]},
        }),
        permisos=("empresas.ver",),
        consultar=_q_listar_empresas,
    ),
    HerramientaAdmin(
        nombre="detalle_empresa",
        descripcion="Consulta en detalle una empresa (usuarios, módulos contratados, uso, contrato, contactos y cartera/mora según permisos).",
        esquema=_obj({"empresa": {"type": "string", "description": "ID, código o nombre de la empresa."}}, ("empresa",)),
        permisos=("empresas.ver",),
        consultar=_q_detalle_empresa,
    ),
    HerramientaAdmin(
        nombre="estado_contabilidad",
        descripcion="Consulta la contabilidad consolidada de la plataforma: ingreso recurrente, facturado, recaudado, por cobrar y empresas en mora.",
        esquema=_obj({
            "desde": {"type": "string", "description": "Fecha inicio YYYY-MM-DD (opcional)."},
            "hasta": {"type": "string", "description": "Fecha fin YYYY-MM-DD (opcional)."},
            "solo_mora": {"type": "boolean", "description": "Si true, devuelve solo clientes con días de mora > 0."},
        }),
        permisos=("contabilidad.ver",),
        consultar=_q_estado_contabilidad,
    ),
    HerramientaAdmin(
        nombre="facturas_empresa",
        descripcion="Consulta las facturas emitidas y los pagos registrados de una empresa cliente.",
        esquema=_obj({"empresa": {"type": "string", "description": "ID, código o nombre de la empresa."}}, ("empresa",)),
        permisos=("contabilidad.ver",),
        consultar=_q_facturas_empresa,
    ),
    HerramientaAdmin(
        nombre="cola_soporte",
        descripcion="Consulta el resumen y la cola de tickets de la mesa de ayuda.",
        esquema=_obj({
            "estado": {"type": "string", "description": "Ej. ABIERTO, EN_PROGRESO, ESPERANDO_CLIENTE, RESUELTO, CERRADO."},
            "criticidad": {"type": "string", "description": "Ej. CRITICA, ALTA, MEDIA, BAJA."},
            "cliente": {"type": "string", "description": "Código de empresa cliente."},
            "asignado_a": {"type": "string", "description": "Username del responsable."},
        }),
        permisos=("soporte.ver",),
        consultar=_q_cola_soporte,
    ),
    HerramientaAdmin(
        nombre="detalle_ticket",
        descripcion="Lee el detalle y la conversación completa de un ticket de soporte por su ID.",
        esquema=_obj({"ticket_id": {"type": "integer", "description": "ID numérico del ticket."}}, ("ticket_id",)),
        permisos=("soporte.ver",),
        consultar=_q_detalle_ticket,
    ),
    HerramientaAdmin(
        nombre="listar_prospectos",
        descripcion="Lista los prospectos que escribieron desde la página pública (landing).",
        esquema=_obj({"estado": {"type": "string", "enum": ["NUEVO", "CONTACTADO", "DESCARTADO", "EN_CRM"]}}),
        permisos=("soporte.ver", "comercial.ver"),
        cualquiera=True,
        consultar=_q_prospectos,
    ),
    HerramientaAdmin(
        nombre="listar_proyectos_incidencias",
        descripcion="Lista proyectos de gestión interna y opcionalmente filtra sus incidencias.",
        esquema=_obj({
            "proyecto_id": {"type": "integer"},
            "texto": {"type": "string"},
            "asignado": {"type": "string"},
        }),
        permisos=("gestion.ver",),
        consultar=_q_proyectos_incidencias,
    ),
    HerramientaAdmin(
        nombre="ver_fallos_recientes",
        descripcion="Consulta los fallos de interfaz (errores de navegador) agrupados en los últimos días.",
        esquema=_obj({
            "dias": {"type": "integer", "description": "Rango de días (por defecto 14)."},
            "incluir_atendidos": {"type": "boolean"},
        }),
        permisos=("empresas.ver", "soporte.ver"),
        cualquiera=True,
        consultar=_q_fallos,
    ),
    HerramientaAdmin(
        nombre="ver_bitacora",
        descripcion="Consulta los asientos recientes de la bitácora de auditoría de la consola.",
        esquema=_obj({
            "empresa": {"type": "string", "description": "Código de empresa para filtrar (opcional)."},
            "limite": {"type": "integer", "description": "Cantidad de registros (máx 100)."},
        }),
        permisos=("bitacora.ver",),
        consultar=_q_bitacora,
    ),
    HerramientaAdmin(
        nombre="ver_equipo_consola",
        descripcion="Lista los miembros del equipo de la consola de administración y sus roles.",
        esquema=_obj({}),
        permisos=("equipo.gestionar",),
        consultar=_q_equipo,
    ),
    HerramientaAdmin(
        nombre="listar_canales_mensajeria",
        descripcion="Lista el estado de Telegram/WhatsApp en el servidor y los destinatarios/grupos configurados en la consola.",
        esquema=_obj({}),
        consultar=_q_canales_mensajeria,
    ),
    HerramientaAdmin(
        nombre="listar_automatizaciones",
        descripcion="Lista las automatizaciones programadas de estatus por Telegram/WhatsApp y los últimos envíos registrados.",
        esquema=_obj({}),
        consultar=_q_automatizaciones,
    ),
    HerramientaAdmin(
        nombre="salud_servidor",
        descripcion="Comprueba el estado de salud del servidor (API, PostgreSQL, Redis, canales de mensajería y proveedor de IA activo).",
        esquema=_obj({}),
        consultar=_q_salud_servidor,
    ),

    # ── Acciones con confirmación obligatoria ──
    HerramientaAdmin(
        nombre="cambiar_estado_empresa",
        descripcion="Suspende (activo=false) o reactiva (activo=true) el acceso de una empresa cliente.",
        esquema=_obj({
            "empresa": {"type": "string", "description": "ID, código o nombre de la empresa."},
            "activo": {"type": "boolean", "description": "true para reactivar, false para suspender."},
        }, ("empresa", "activo")),
        permisos=("empresas.editar",),
        destructiva=True,
        resumir=_resumir_estado_empresa,
        accion=_acc_estado_empresa,
    ),
    HerramientaAdmin(
        nombre="actualizar_modulos_empresa",
        descripcion="Actualiza los módulos contratados por una empresa cliente.",
        esquema=_obj({
            "empresa": {"type": "string"},
            "claves": {"type": "array", "items": {"type": "string"}, "description": "Lista completa de claves de módulos activos (ej. ['eam','wms','tms'])."},
        }, ("empresa", "claves")),
        permisos=("empresas.modulos",),
        destructiva=True,
        resumir=_resumir_modulos_empresa,
        accion=_acc_modulos_empresa,
    ),
    HerramientaAdmin(
        nombre="crear_usuario_empresa",
        descripcion="Crea un nuevo usuario dentro de una empresa cliente y genera su clave temporal.",
        esquema=_obj({
            "empresa": {"type": "string"},
            "nombre": {"type": "string"},
            "apellido": {"type": "string"},
            "email": {"type": "string"},
            "username": {"type": "string"},
            "rol": {"type": "string", "description": "ADMINISTRADOR, SUPERVISOR, OPERADOR, CONSULTA."},
            "cargo": {"type": "string"},
        }, ("empresa", "nombre", "email", "username")),
        permisos=("usuarios.crear",),
        destructiva=True,
        resumir=_resumir_crear_usuario,
        accion=_acc_crear_usuario,
    ),
    HerramientaAdmin(
        nombre="restablecer_clave_usuario",
        descripcion="Genera una nueva contraseña temporal para un usuario de una empresa cliente.",
        esquema=_obj({
            "empresa": {"type": "string"},
            "usuario_id": {"type": "integer"},
        }, ("empresa", "usuario_id")),
        permisos=("usuarios.clave",),
        destructiva=True,
        resumir=_resumir_restablecer_clave,
        accion=_acc_restablecer_clave,
    ),
    HerramientaAdmin(
        nombre="responder_ticket_soporte",
        descripcion="Publica una respuesta o una nota interna en un ticket de soporte.",
        esquema=_obj({
            "ticket_id": {"type": "integer"},
            "cuerpo": {"type": "string"},
            "interno": {"type": "boolean", "description": "true = nota interna del equipo; false = visible al cliente."},
        }, ("ticket_id", "cuerpo")),
        permisos=("soporte.atender",),
        destructiva=True,
        resumir=_resumir_responder_ticket,
        accion=_acc_responder_ticket,
    ),
    HerramientaAdmin(
        nombre="clasificar_ticket_soporte",
        descripcion="Cambia el estado, la criticidad o el responsable asignado de un ticket de soporte.",
        esquema=_obj({
            "ticket_id": {"type": "integer"},
            "estado": {"type": "string"},
            "criticidad": {"type": "string"},
            "asignado_a": {"type": "string"},
        }, ("ticket_id",)),
        permisos=("soporte.atender",),
        destructiva=True,
        resumir=_resumir_clasificar_ticket,
        accion=_acc_clasificar_ticket,
    ),
    HerramientaAdmin(
        nombre="pasar_prospecto_crm",
        descripcion="Convierte un prospecto de la página pública en un lead dentro del CRM de la operadora.",
        esquema=_obj({"prospecto_id": {"type": "integer"}}, ("prospecto_id",)),
        permisos=("soporte.atender", "comercial.editar"),
        cualquiera=True,
        destructiva=True,
        resumir=_resumir_pasar_prospecto,
        accion=_acc_pasar_prospecto,
    ),
    HerramientaAdmin(
        nombre="crear_incidencia_proyecto",
        descripcion="Crea una incidencia nueva en un proyecto de gestión interna.",
        esquema=_obj({
            "proyecto_id": {"type": "integer"},
            "resumen": {"type": "string"},
            "descripcion": {"type": "string"},
            "asignado": {"type": "string"},
            "vence": {"type": "string", "description": "Fecha YYYY-MM-DD (opcional)."},
        }, ("proyecto_id", "resumen")),
        permisos=("gestion.trabajar",),
        destructiva=True,
        resumir=_resumir_crear_incidencia,
        accion=_acc_crear_incidencia,
    ),
    HerramientaAdmin(
        nombre="convertir_fallo_a_incidencia",
        descripcion="Convierte un fallo agrupado de navegador en una incidencia de proyecto.",
        esquema=_obj({
            "firma": {"type": "string"},
            "resumen": {"type": "string"},
            "proyecto_id": {"type": "integer"},
        }, ("firma",)),
        permisos=("gestion.trabajar",),
        destructiva=True,
        resumir=_resumir_fallo_incidencia,
        accion=_acc_fallo_incidencia,
    ),
    HerramientaAdmin(
        nombre="registrar_pago_empresa",
        descripcion="Registra un pago recibido de una empresa cliente en contabilidad.",
        esquema=_obj({
            "empresa": {"type": "string"},
            "fecha": {"type": "string", "description": "Fecha YYYY-MM-DD."},
            "monto": {"type": "number"},
            "moneda": {"type": "string", "description": "COP, USD, etc."},
            "metodo": {"type": "string"},
            "referencia": {"type": "string"},
            "periodo_desde": {"type": "string"},
            "periodo_hasta": {"type": "string"},
            "notas": {"type": "string"},
        }, ("empresa", "fecha", "monto")),
        permisos=("contabilidad.editar",),
        destructiva=True,
        resumir=_resumir_registrar_pago,
        accion=_acc_registrar_pago,
    ),
    HerramientaAdmin(
        nombre="enviar_mensaje_canal",
        descripcion="Envía ahora mismo un mensaje o reporte de estatus de la plataforma por Telegram y/o WhatsApp a destinatarios o grupos configurados.",
        esquema=_obj({
            "canal": {"type": "string", "enum": ["TELEGRAM", "WHATSAPP", "AMBOS"]},
            "destinatario_ids": {
                "type": "array",
                "items": {"type": "integer"},
                "description": "IDs de destinatarios de listar_canales_mensajeria (vacío = todos los activos compatibles).",
            },
            "mensaje": {"type": "string", "description": "Texto personalizado a enviar."},
            "incluir_estatus": {"type": "boolean", "description": "Si true, adjunta el resumen actualizado de estatus de la plataforma."},
        }, ("canal",)),
        permisos=("empresas.ver", "soporte.ver", "contabilidad.ver"),
        cualquiera=True,
        destructiva=True,
        resumir=_resumir_enviar_mensaje,
        accion=_acc_enviar_mensaje,
    ),
    HerramientaAdmin(
        nombre="crear_automatizacion",
        descripcion="Crea una automatización programada para enviar reportes de estatus o alertas por Telegram y/o WhatsApp periódicamente.",
        esquema=_obj({
            "nombre": {"type": "string"},
            "descripcion": {"type": "string"},
            "tipo": {"type": "string", "enum": ["RESUMEN_PLATAFORMA", "ALERTA_FALLOS", "ALERTA_SOPORTE", "ALERTA_CARTERA", "PROMPT_IA"]},
            "canal": {"type": "string", "enum": ["TELEGRAM", "WHATSAPP", "AMBOS"]},
            "destinatario_ids": {"type": "array", "items": {"type": "integer"}},
            "frecuencia": {"type": "string", "enum": ["CADA_HORA", "CADA_4_HORAS", "DIARIA", "SEMANAL", "ALERTA_EVENTO"]},
            "hora_colombia": {"type": "string", "description": "Hora HH:MM en hora Colombia (ej. 08:00)."},
            "dias_semana": {"type": "array", "items": {"type": "integer"}, "description": "0=Lunes .. 6=Domingo."},
            "prompt_personalizado": {"type": "string", "description": "Instrucción personalizada cuando tipo=PROMPT_IA."},
            "solo_si_hay_novedades": {"type": "boolean"},
        }, ("nombre", "tipo", "canal", "frecuencia")),
        permisos=PERMISOS_AUTOMATIZACION,
        cualquiera=True,
        destructiva=True,
        resumir=_resumir_crear_automatizacion,
        accion=_acc_crear_automatizacion,
    ),
    HerramientaAdmin(
        nombre="alternar_automatizacion",
        descripcion="Activa, pausa o elimina una automatización de Telegram/WhatsApp existente.",
        esquema=_obj({
            "automatizacion_id": {"type": "integer"},
            "activo": {"type": "boolean"},
            "eliminar": {"type": "boolean"},
        }, ("automatizacion_id",)),
        permisos=PERMISOS_AUTOMATIZACION,
        cualquiera=True,
        destructiva=True,
        resumir=_resumir_alternar_automatizacion,
        accion=_acc_alternar_automatizacion,
    ),
]

POR_NOMBRE: Dict[str, HerramientaAdmin] = {h.nombre: h for h in HERRAMIENTAS}


def disponibles(miembro: Miembro) -> List[HerramientaAdmin]:
    return [h for h in HERRAMIENTAS if puede_miembro(miembro, h)]
