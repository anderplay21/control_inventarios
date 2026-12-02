"""
Prospección: la base de posibles clientes de la operadora, en la consola.

Ver `models/prospeccion.py` para el ciclo de estados. Lo que se decide acá:

  · CARGAR SIN DUPLICAR. Un mismo cliente llega por varias fuentes (un Excel de
    una feria, un directorio, la búsqueda de la IA). Se reconoce por NIT, por
    correo o por teléfono normalizados: si cualquiera coincide con uno que ya
    está, no se carga otra vez y se informa contra cuál chocó. Llamar dos veces
    a la misma empresa porque estaba repetida es lo que más quema una base.

  · LA ENTRADA DE LA IA. `POST /prospeccion/importar` recibe filas en JSON con
    nombres de columna flexibles (empresa / razon_social, telefono / celular…),
    y `simular=true` devuelve lo que pasaría sin guardar. Es la misma función
    que usa el cargue de Excel, así que lo que valida uno lo valida el otro.

  · LA PRIMERA GESTIÓN MUEVE EL ESTADO. Registrar una llamada a un NUEVO lo pasa
    a EN_TRAMITE: es lo que el equipo haría a mano y se le olvidaría.
"""
import csv
import io
import re
import unicodedata
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import hashlib
import secrets

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal, get_db_plataforma
from app.core.permisos_consola import Miembro, exigir
from app.infrastructure.models.crm import CRMLead, EstadoLeadEnum
from app.infrastructure.models.plataforma import PlataformaCliente
from app.infrastructure.models.prospeccion import (
    ESTADOS_PROSPECCION, FUENTES, MOTIVOS_RECHAZO, RESULTADOS_GESTION, TIPOS_GESTION,
    ProspeccionContacto, ProspeccionGestion, ProspeccionLlave,
)

router = APIRouter(prefix="/prospeccion", tags=["Consola · Prospección"])

ABIERTOS = ("NUEVO", "EN_TRAMITE")
MAX_IMPORTAR = 5000


# ─── Normalización y huellas ─────────────────────────────────────────────────

def _sin_tildes(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def huella_nit(nit: Optional[str]) -> Optional[str]:
    """«900.123.456-7» y «900123456» son la misma empresa: se compara sin el
    dígito de verificación y sin puntos."""
    if not nit:
        return None
    base = str(nit).split("-")[0]
    dig = re.sub(r"\D", "", base)
    return dig if len(dig) >= 6 else None


def huella_correo(correo: Optional[str]) -> Optional[str]:
    c = (correo or "").strip().lower()
    return c if re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", c) else None


def huella_telefono(tel: Optional[str]) -> Optional[str]:
    """Los últimos 10 dígitos: +57 300 123 4567, 3001234567 y (300) 123-4567 son uno."""
    dig = re.sub(r"\D", "", str(tel or ""))
    return dig[-10:] if len(dig) >= 7 else None


# Los nombres con que llega cada columna (Excel o IA), ya sin tildes ni mayúsculas.
ALIAS: Dict[str, Tuple[str, ...]] = {
    "empresa": ("empresa", "razon_social", "nombre_empresa", "compania", "cliente", "organizacion",
                "nombre_comercial"),
    "nit": ("nit", "nit_empresa", "identificacion", "documento", "rut"),
    "contacto": ("contacto", "nombre_contacto", "persona", "nombre", "representante"),
    "cargo": ("cargo", "puesto", "rol"),
    "telefono": ("telefono", "celular", "movil", "tel", "whatsapp", "telefono_contacto", "phone"),
    "correo": ("correo", "email", "e_mail", "mail", "correo_electronico"),
    "ciudad": ("ciudad", "municipio", "city"),
    "departamento": ("departamento", "estado_region", "region", "provincia"),
    "pais": ("pais", "country"),
    "direccion": ("direccion", "address"),
    "sector": ("sector", "industria", "actividad", "actividad_economica", "ciiu"),
    "sitio_web": ("sitio_web", "web", "pagina", "pagina_web", "url", "website"),
    "tamano": ("tamano", "flota", "empleados", "vehiculos", "tamano_flota"),
    "notas": ("notas", "observaciones", "comentarios", "descripcion"),
    "referencia_externa": ("referencia", "referencia_externa", "fuente_url", "link", "enlace", "origen_url"),
    "prioridad": ("prioridad",),
    "asignado_a": ("asignado", "asignado_a", "responsable", "ejecutivo"),
}
_CLAVE_DE = {alias: campo for campo, aliases in ALIAS.items() for alias in aliases}
LARGOS = {"empresa": 200, "nit": 30, "contacto": 160, "cargo": 120, "telefono": 60, "correo": 200,
          "ciudad": 120, "departamento": 120, "pais": 80, "direccion": 250, "sector": 120, "sitio_web": 250,
          "tamano": 80, "referencia_externa": 300, "asignado_a": 80}


def _clave(k: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", _sin_tildes(str(k)).lower()).strip("_")


def normalizar_fila(fila: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """(campos conocidos, lo demás). Lo que no tiene columna va a `datos_extra`
    en vez de perderse: la IA puede traer cosas útiles que hoy no tienen sitio."""
    campos: Dict[str, Any] = {}
    extra: Dict[str, Any] = {}
    for k, v in (fila or {}).items():
        if v is None or (isinstance(v, str) and not v.strip()):
            continue
        campo = _CLAVE_DE.get(_clave(k))
        valor = v.strip() if isinstance(v, str) else v
        if campo and campo not in campos:
            if campo in LARGOS:
                valor = str(valor)[:LARGOS[campo]]
            campos[campo] = valor
        else:
            extra[str(k)[:60]] = valor if isinstance(valor, (int, float, bool)) else str(valor)[:500]
    if isinstance(campos.get("prioridad"), str):
        p = _sin_tildes(campos["prioridad"]).upper()
        campos["prioridad"] = p if p in ("ALTA", "MEDIA", "BAJA") else "MEDIA"
    return campos, extra


async def importar_filas(db: AsyncSession, filas: List[Dict[str, Any]], fuente: str, lote: Optional[str],
                         quien: str, simular: bool) -> Dict[str, Any]:
    """Carga filas sin duplicar. Devuelve cuántas entraron y por qué no las demás."""
    if len(filas) > MAX_IMPORTAR:
        raise HTTPException(413, f"Máximo {MAX_IMPORTAR} filas por cargue")
    fuente = (fuente or "MANUAL").upper()
    if fuente not in FUENTES:
        fuente = "OTRA"
    preparadas = []
    invalidas = []
    for i, f in enumerate(filas, start=1):
        campos, extra = normalizar_fila(f if isinstance(f, dict) else {})
        if not campos.get("empresa"):
            # Sin empresa no hay a quién llamar; con solo la persona, se usa su nombre.
            if campos.get("contacto"):
                campos["empresa"] = str(campos["contacto"])[:200]
            else:
                invalidas.append({"fila": i, "motivo": "Sin nombre de empresa"})
                continue
        h = (huella_nit(campos.get("nit")), huella_correo(campos.get("correo")),
             huella_telefono(campos.get("telefono")))
        if not any(h) and not campos.get("sitio_web"):
            invalidas.append({"fila": i, "empresa": campos["empresa"],
                              "motivo": "Sin NIT, teléfono, correo ni sitio web: no hay cómo contactarla"})
            continue
        preparadas.append((i, campos, extra, h))

    # Los existentes que chocan con alguna huella, en una sola consulta.
    nits = {h[0] for *_, h in preparadas if h[0]}
    correos = {h[1] for *_, h in preparadas if h[1]}
    tels = {h[2] for *_, h in preparadas if h[2]}
    existentes: Dict[Tuple[str, str], Tuple[int, str]] = {}
    if nits or correos or tels:
        cond = []
        if nits:
            cond.append(ProspeccionContacto.huella_nit.in_(nits))
        if correos:
            cond.append(ProspeccionContacto.huella_correo.in_(correos))
        if tels:
            cond.append(ProspeccionContacto.huella_telefono.in_(tels))
        for pid, emp, hn, hc, ht in (await db.execute(
                select(ProspeccionContacto.id, ProspeccionContacto.empresa, ProspeccionContacto.huella_nit,
                       ProspeccionContacto.huella_correo, ProspeccionContacto.huella_telefono)
                .where(or_(*cond)))).all():
            for tipo, v in (("nit", hn), ("correo", hc), ("telefono", ht)):
                if v:
                    existentes[(tipo, v)] = (pid, emp)

    duplicadas = []
    vistas: Dict[Tuple[str, str], int] = {}
    nuevas = []
    ahora = datetime.utcnow()
    for i, campos, extra, (hn, hc, ht) in preparadas:
        choque = None
        for tipo, v in (("nit", hn), ("correo", hc), ("telefono", ht)):
            if v and (tipo, v) in existentes:
                pid, emp = existentes[(tipo, v)]
                choque = {"fila": i, "empresa": campos["empresa"], "motivo": f"Ya existe por {tipo}",
                          "existente_id": pid, "existente": emp}
                break
            if v and (tipo, v) in vistas:
                choque = {"fila": i, "empresa": campos["empresa"],
                          "motivo": f"Repetida en el mismo cargue (fila {vistas[(tipo, v)]}) por {tipo}"}
                break
        if choque:
            duplicadas.append(choque)
            continue
        for tipo, v in (("nit", hn), ("correo", hc), ("telefono", ht)):
            if v:
                vistas[(tipo, v)] = i
        nuevas.append(ProspeccionContacto(
            **campos, datos_extra=extra or None, fuente=fuente, lote=(lote or None),
            huella_nit=hn, huella_correo=hc, huella_telefono=ht, estado="NUEVO", creado_por=quien,
            gestiones=0))

    ids: List[int] = []
    if not simular and nuevas:
        db.add_all(nuevas)
        await db.flush()
        for p in nuevas:
            db.add(ProspeccionGestion(prospecto_id=p.id, tipo="IMPORTACION", autor=quien, cuando=ahora,
                                      estado_despues="NUEVO",
                                      nota=f"Cargado desde {fuente.lower()}" + (f" · lote «{lote}»" if lote else "")))
        await db.commit()
        ids = [p.id for p in nuevas]
    return {
        "simulado": simular, "recibidas": len(filas), "creadas": len(nuevas), "ids": ids,
        "duplicadas": duplicadas, "invalidas": invalidas,
        "muestra": [{k: getattr(p, k) for k in ("empresa", "nit", "contacto", "telefono", "correo", "ciudad",
                                                 "sector")} for p in nuevas[:20]] if simular else [],
    }


# ─── Esquemas ────────────────────────────────────────────────────────────────

class ProspectoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    empresa: str
    nit: Optional[str] = None
    sector: Optional[str] = None
    ciudad: Optional[str] = None
    departamento: Optional[str] = None
    pais: Optional[str] = None
    direccion: Optional[str] = None
    sitio_web: Optional[str] = None
    tamano: Optional[str] = None
    contacto: Optional[str] = None
    cargo: Optional[str] = None
    telefono: Optional[str] = None
    correo: Optional[str] = None
    fuente: str
    lote: Optional[str] = None
    referencia_externa: Optional[str] = None
    datos_extra: Optional[Dict[str, Any]] = None
    notas: Optional[str] = None
    estado: str
    asignado_a: Optional[str] = None
    prioridad: str
    proxima_accion: Optional[str] = None
    proxima_accion_en: Optional[datetime] = None
    ultima_gestion_en: Optional[datetime] = None
    gestiones: int
    motivo_rechazo: Optional[str] = None
    lead_codigo: Optional[str] = None
    creado_por: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class GestionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    tipo: str
    resultado: Optional[str] = None
    nota: Optional[str] = None
    estado_antes: Optional[str] = None
    estado_despues: Optional[str] = None
    autor: Optional[str] = None
    cuando: datetime


class Pagina(BaseModel):
    total: int
    filas: List[ProspectoOut]


class ProspectoIn(BaseModel):
    empresa: str = Field(min_length=2, max_length=200)
    nit: Optional[str] = Field(None, max_length=30)
    sector: Optional[str] = Field(None, max_length=120)
    ciudad: Optional[str] = Field(None, max_length=120)
    departamento: Optional[str] = Field(None, max_length=120)
    pais: Optional[str] = Field(None, max_length=80)
    direccion: Optional[str] = Field(None, max_length=250)
    sitio_web: Optional[str] = Field(None, max_length=250)
    tamano: Optional[str] = Field(None, max_length=80)
    contacto: Optional[str] = Field(None, max_length=160)
    cargo: Optional[str] = Field(None, max_length=120)
    telefono: Optional[str] = Field(None, max_length=60)
    correo: Optional[str] = Field(None, max_length=200)
    notas: Optional[str] = None
    asignado_a: Optional[str] = Field(None, max_length=80)
    prioridad: Optional[str] = Field(None, pattern="^(ALTA|MEDIA|BAJA)$")
    proxima_accion: Optional[str] = Field(None, max_length=200)
    proxima_accion_en: Optional[datetime] = None
    referencia_externa: Optional[str] = Field(None, max_length=300)


class GestionIn(BaseModel):
    tipo: str = Field(pattern="^(" + "|".join(t for t in TIPOS_GESTION if t not in ("CAMBIO_ESTADO", "IMPORTACION")) + ")$")
    resultado: Optional[str] = None
    nota: Optional[str] = Field(None, max_length=4000)
    proxima_accion: Optional[str] = Field(None, max_length=200)
    proxima_accion_en: Optional[datetime] = None


class EstadoIn(BaseModel):
    estado: str
    motivo: Optional[str] = Field(None, max_length=120)
    nota: Optional[str] = Field(None, max_length=4000)


class ImportarIn(BaseModel):
    """Lo que manda un cargue automático (la IA) o cualquier integración."""
    fuente: str = "IA"
    lote: Optional[str] = Field(None, max_length=120, description="Nombre de la búsqueda o del listado")
    simular: bool = False
    filas: List[Dict[str, Any]]


# ─── Consultas ───────────────────────────────────────────────────────────────

def _filtros(q, estado, buscar, ciudad, sector, fuente, lote, asignado, vencidos):
    if estado:
        q = q.where(ProspeccionContacto.estado == estado.upper())
    if buscar:
        t = f"%{buscar.strip()}%"
        dig = re.sub(r"\D", "", buscar)
        cond = [ProspeccionContacto.empresa.ilike(t), ProspeccionContacto.contacto.ilike(t),
                ProspeccionContacto.correo.ilike(t), ProspeccionContacto.nit.ilike(t),
                ProspeccionContacto.notas.ilike(t)]
        if len(dig) >= 5:
            cond.append(ProspeccionContacto.huella_telefono.like(f"%{dig[-10:]}%"))
        q = q.where(or_(*cond))
    if ciudad:
        q = q.where(ProspeccionContacto.ciudad.ilike(f"%{ciudad}%"))
    if sector:
        q = q.where(ProspeccionContacto.sector.ilike(f"%{sector}%"))
    if fuente:
        q = q.where(ProspeccionContacto.fuente == fuente.upper())
    if lote:
        q = q.where(ProspeccionContacto.lote == lote)
    if asignado:
        q = q.where(ProspeccionContacto.asignado_a == asignado)
    if vencidos:
        q = q.where(and_(ProspeccionContacto.estado.in_(ABIERTOS),
                         ProspeccionContacto.proxima_accion_en <= datetime.utcnow()))
    return q


@router.get("", response_model=Pagina)
async def listar(
    estado: Optional[str] = None, buscar: Optional[str] = None, ciudad: Optional[str] = None,
    sector: Optional[str] = None, fuente: Optional[str] = None, lote: Optional[str] = None,
    asignado: Optional[str] = None, vencidos: bool = False,
    limite: int = Query(50, ge=1, le=500), desplazamiento: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db_plataforma),
    _: Miembro = Depends(exigir("prospeccion.ver")),
):
    args = (estado, buscar, ciudad, sector, fuente, lote, asignado, vencidos)
    total = (await db.execute(_filtros(select(func.count(ProspeccionContacto.id)), *args))).scalar() or 0
    q = _filtros(select(ProspeccionContacto), *args)
    # En trámite se trabaja por la próxima acción (lo vencido primero); lo demás, lo reciente primero.
    if (estado or "").upper() == "EN_TRAMITE" or vencidos:
        q = q.order_by(ProspeccionContacto.proxima_accion_en.asc().nulls_last(), ProspeccionContacto.id)
    else:
        q = q.order_by(ProspeccionContacto.updated_at.desc(), ProspeccionContacto.id.desc())
    filas = (await db.execute(q.limit(limite).offset(desplazamiento))).scalars().all()
    return Pagina(total=total, filas=[ProspectoOut.model_validate(f) for f in filas])


@router.get("/resumen")
async def resumen(db: AsyncSession = Depends(get_db_plataforma),
                  _: Miembro = Depends(exigir("prospeccion.ver"))):
    por_estado = dict((await db.execute(
        select(ProspeccionContacto.estado, func.count()).group_by(ProspeccionContacto.estado))).all())
    vencidos = (await db.execute(select(func.count()).where(
        ProspeccionContacto.estado.in_(ABIERTOS),
        ProspeccionContacto.proxima_accion_en <= datetime.utcnow()))).scalar() or 0
    lotes = [{"lote": l, "fuente": f, "total": n, "abiertos": a} for l, f, n, a in (await db.execute(
        select(ProspeccionContacto.lote, ProspeccionContacto.fuente, func.count(),
               func.count().filter(ProspeccionContacto.estado.in_(ABIERTOS)))
        .where(ProspeccionContacto.lote.isnot(None))
        .group_by(ProspeccionContacto.lote, ProspeccionContacto.fuente)
        .order_by(func.max(ProspeccionContacto.created_at).desc()).limit(50))).all()]
    asignados = [a for (a,) in (await db.execute(
        select(ProspeccionContacto.asignado_a).where(ProspeccionContacto.asignado_a.isnot(None))
        .group_by(ProspeccionContacto.asignado_a).order_by(ProspeccionContacto.asignado_a))).all()]
    rechazos = [{"motivo": m, "total": n} for m, n in (await db.execute(
        select(ProspeccionContacto.motivo_rechazo, func.count())
        .where(ProspeccionContacto.estado == "RECHAZADO")
        .group_by(ProspeccionContacto.motivo_rechazo).order_by(func.count().desc()))).all()]
    return {"por_estado": {e: por_estado.get(e, 0) for e in ESTADOS_PROSPECCION}, "vencidos": vencidos,
            "lotes": lotes, "asignados": asignados, "rechazos": rechazos,
            "catalogos": {"motivos_rechazo": MOTIVOS_RECHAZO, "fuentes": FUENTES,
                          "tipos_gestion": [t for t in TIPOS_GESTION if t not in ("CAMBIO_ESTADO", "IMPORTACION")],
                          "resultados": RESULTADOS_GESTION}}


async def _uno(db: AsyncSession, pid: int) -> ProspeccionContacto:
    p = await db.get(ProspeccionContacto, pid)
    if not p:
        raise HTTPException(404, "Ese prospecto no existe")
    return p


@router.get("/{pid}/gestiones", response_model=List[GestionOut])
async def gestiones(pid: int, db: AsyncSession = Depends(get_db_plataforma),
                    _: Miembro = Depends(exigir("prospeccion.ver"))):
    await _uno(db, pid)
    return (await db.execute(select(ProspeccionGestion).where(ProspeccionGestion.prospecto_id == pid)
                             .order_by(ProspeccionGestion.cuando.desc(), ProspeccionGestion.id.desc()))).scalars().all()


# ─── Cambios ─────────────────────────────────────────────────────────────────

def _huellas(p: ProspeccionContacto) -> None:
    p.huella_nit = huella_nit(p.nit)
    p.huella_correo = huella_correo(p.correo)
    p.huella_telefono = huella_telefono(p.telefono)


async def _choque(db: AsyncSession, p: ProspeccionContacto) -> Optional[str]:
    cond = []
    for col, v in ((ProspeccionContacto.huella_nit, p.huella_nit), (ProspeccionContacto.huella_correo, p.huella_correo),
                   (ProspeccionContacto.huella_telefono, p.huella_telefono)):
        if v:
            cond.append(col == v)
    if not cond:
        return None
    q = select(ProspeccionContacto.id, ProspeccionContacto.empresa).where(or_(*cond))
    if p.id:
        q = q.where(ProspeccionContacto.id != p.id)
    otro = (await db.execute(q.limit(1))).first()
    return f"Ya existe «{otro[1]}» (#{otro[0]}) con el mismo NIT, correo o teléfono" if otro else None


@router.post("", response_model=ProspectoOut, status_code=201)
async def crear(data: ProspectoIn, db: AsyncSession = Depends(get_db_plataforma),
                quien: Miembro = Depends(exigir("prospeccion.gestionar"))):
    campos = data.model_dump(exclude_none=True)
    p = ProspeccionContacto(**campos, fuente="MANUAL", estado="NUEVO", creado_por=quien.usuario, gestiones=0)
    p.prioridad = p.prioridad or "MEDIA"
    _huellas(p)
    if (msg := await _choque(db, p)):
        raise HTTPException(409, msg)
    db.add(p)
    await db.flush()
    db.add(ProspeccionGestion(prospecto_id=p.id, tipo="IMPORTACION", autor=quien.usuario,
                              cuando=datetime.utcnow(), estado_despues="NUEVO", nota="Creado a mano"))
    await db.commit()
    await db.refresh(p)
    return p


@router.put("/{pid}", response_model=ProspectoOut)
async def editar(pid: int, data: ProspectoIn, db: AsyncSession = Depends(get_db_plataforma),
                 _: Miembro = Depends(exigir("prospeccion.gestionar"))):
    p = await _uno(db, pid)
    for k, v in data.model_dump().items():
        setattr(p, k, v if v not in ("",) else None)
    p.prioridad = p.prioridad or "MEDIA"
    _huellas(p)
    if (msg := await _choque(db, p)):
        raise HTTPException(409, msg)
    await db.commit()
    await db.refresh(p)
    return p


@router.post("/{pid}/gestiones", response_model=ProspectoOut)
async def registrar_gestion(pid: int, data: GestionIn, db: AsyncSession = Depends(get_db_plataforma),
                            quien: Miembro = Depends(exigir("prospeccion.gestionar"))):
    p = await _uno(db, pid)
    if p.estado in ("CONVERTIDO",):
        raise HTTPException(409, "Ya es el lead " + (p.lead_codigo or "") + ": las gestiones siguen en Leads")
    if data.resultado and data.resultado not in RESULTADOS_GESTION:
        raise HTTPException(400, "Resultado inválido")
    ahora = datetime.utcnow()
    antes = p.estado
    # La primera gestión de un NUEVO lo pone en trámite; sobre un rechazado,
    # una gestión no lo reabre sola: reabrir es una decisión, va por /estado.
    if p.estado == "NUEVO":
        p.estado = "EN_TRAMITE"
    db.add(ProspeccionGestion(prospecto_id=p.id, tipo=data.tipo, resultado=data.resultado, nota=data.nota,
                              estado_antes=antes, estado_despues=p.estado, autor=quien.usuario, cuando=ahora))
    p.gestiones = (p.gestiones or 0) + 1
    p.ultima_gestion_en = ahora
    p.proxima_accion = data.proxima_accion
    p.proxima_accion_en = data.proxima_accion_en
    if not p.asignado_a:
        p.asignado_a = quien.usuario
    await db.commit()
    await db.refresh(p)
    return p


@router.post("/{pid}/estado", response_model=ProspectoOut)
async def cambiar_estado(pid: int, data: EstadoIn, db: AsyncSession = Depends(get_db_plataforma),
                         quien: Miembro = Depends(exigir("prospeccion.gestionar"))):
    p = await _uno(db, pid)
    nuevo = data.estado.upper()
    if nuevo not in ("NUEVO", "EN_TRAMITE", "RECHAZADO"):
        raise HTTPException(400, "Para volverlo lead use «Convertir en lead»; los estados posibles son "
                                 "NUEVO, EN_TRAMITE y RECHAZADO")
    if p.estado == "CONVERTIDO":
        raise HTTPException(409, "Ya es lead; se sigue trabajando en Leads")
    if nuevo == "RECHAZADO" and not (data.motivo or "").strip():
        raise HTTPException(400, "Indique el motivo del rechazo: sin él no se aprende nada de la base")
    if nuevo == p.estado:
        return p
    antes = p.estado
    p.estado = nuevo
    p.motivo_rechazo = data.motivo.strip() if nuevo == "RECHAZADO" else None
    if nuevo == "RECHAZADO":
        p.proxima_accion, p.proxima_accion_en = None, None
    db.add(ProspeccionGestion(
        prospecto_id=p.id, tipo="CAMBIO_ESTADO", estado_antes=antes, estado_despues=nuevo, autor=quien.usuario,
        cuando=datetime.utcnow(),
        nota=" · ".join(x for x in (f"Motivo: {data.motivo}" if nuevo == "RECHAZADO" else None, data.nota) if x)))
    await db.commit()
    await db.refresh(p)
    return p


class ProspectoEnCRM(BaseModel):
    prospecto: ProspectoOut
    lead_id: int
    lead_codigo: str
    ya_estaba: bool


@router.post("/{pid}/crm", response_model=ProspectoEnCRM)
async def pasar_al_crm(pid: int, db: AsyncSession = Depends(get_db_plataforma),
                       quien: Miembro = Depends(exigir("prospeccion.gestionar"))):
    """Lo crea como lead en el CRM de la operadora (sin duplicar) y lo marca CONVERTIDO."""
    p = await _uno(db, pid)
    if p.estado == "RECHAZADO":
        raise HTTPException(409, "Está rechazado: reábralo antes de convertirlo en lead")
    esquema = (await db.execute(select(PlataformaCliente.esquema).where(
        PlataformaCliente.es_operador.is_(True)))).scalar()
    if not esquema:
        raise HTTPException(409, "No hay empresa operadora para recibir el lead")
    codigo = f"PRO-{p.id:05d}"
    historia = (await db.execute(select(ProspeccionGestion).where(ProspeccionGestion.prospecto_id == p.id)
                                 .order_by(ProspeccionGestion.cuando))).scalars().all()
    async with AsyncSessionLocal(info={"esquema": esquema}) as crm:
        lead = (await crm.execute(select(CRMLead).where(CRMLead.codigo == codigo))).scalar_one_or_none()
        ya_estaba = lead is not None
        if lead is None:
            lineas = [p.notas or ""]
            for g in historia:
                if g.tipo in ("CAMBIO_ESTADO", "IMPORTACION"):
                    continue
                lineas.append(f"{g.cuando:%d/%m/%Y} {g.tipo.lower()}"
                              + (f" ({g.resultado.lower().replace('_', ' ')})" if g.resultado else "")
                              + (f": {g.nota}" if g.nota else "") + (f" — {g.autor}" if g.autor else ""))
            datos = " · ".join(x for x in (p.nit and f"NIT {p.nit}", p.ciudad, p.sitio_web, p.tamano,
                                           p.cargo and f"Cargo: {p.cargo}") if x)
            lead = CRMLead(
                codigo=codigo, empresa=p.empresa[:200], contacto=(p.contacto or "")[:120] or None,
                email=(p.correo or "")[:120] or None, telefono=(p.telefono or "")[:40] or None,
                fuente=f"Prospección · {p.fuente.lower()}" + (f" · {p.lote}" if p.lote else ""),
                industria=(p.sector or "")[:80] or None,
                # Se trabajó y respondió: ya no es un contacto en frío.
                estado=EstadoLeadEnum.TIBIO,
                notas="\n".join(x for x in ([datos] if datos else []) + lineas if x).strip() or None,
            )
            crm.add(lead)
            await crm.commit()
            await crm.refresh(lead)
    if p.estado == "CONVERTIDO" and p.lead_codigo == lead.codigo:
        # Segundo clic (u otra pestaña): ya quedó registrado, no se repite en la historia.
        return ProspectoEnCRM(prospecto=ProspectoOut.model_validate(p), lead_id=lead.id,
                              lead_codigo=lead.codigo, ya_estaba=True)
    antes = p.estado
    p.estado = "CONVERTIDO"
    p.lead_codigo = lead.codigo
    p.proxima_accion, p.proxima_accion_en = None, None
    db.add(ProspeccionGestion(prospecto_id=p.id, tipo="CAMBIO_ESTADO", estado_antes=antes,
                              estado_despues="CONVERTIDO", autor=quien.usuario, cuando=datetime.utcnow(),
                              nota=f"Convertido en el lead {lead.codigo}"))
    await db.commit()
    await db.refresh(p)
    return ProspectoEnCRM(prospecto=ProspectoOut.model_validate(p), lead_id=lead.id,
                          lead_codigo=lead.codigo, ya_estaba=ya_estaba)


@router.delete("/{pid}", status_code=204)
async def eliminar(pid: int, db: AsyncSession = Depends(get_db_plataforma),
                   _: Miembro = Depends(exigir("prospeccion.gestionar"))):
    """Para lo cargado por error. Un prospecto trabajado no se borra: se rechaza."""
    p = await _uno(db, pid)
    if p.gestiones:
        raise HTTPException(409, "Ya tiene gestiones: recházelo con su motivo en lugar de borrarlo")
    await db.delete(p)
    await db.commit()
    return Response(status_code=204)


# ─── Cargue masivo ───────────────────────────────────────────────────────────

@router.post("/importar")
async def importar(data: ImportarIn, db: AsyncSession = Depends(get_db_plataforma),
                   quien: Miembro = Depends(exigir("prospeccion.gestionar"))):
    """Cargue por API: la entrada del buscador con IA (o de cualquier integración).

    Cada fila es un objeto con los nombres de columna que traiga la fuente
    (empresa / razon_social, nit, contacto, cargo, telefono / celular, correo /
    email, ciudad, departamento, sector / industria, sitio_web, tamano, notas,
    referencia). Lo que no se reconoce se guarda en `datos_extra`. Con
    `simular=true` responde qué pasaría sin guardar nada.
    """
    return await importar_filas(db, data.filas, data.fuente, data.lote, quien.usuario, data.simular)


def _leer_archivo(nombre: str, contenido: bytes) -> List[Dict[str, Any]]:
    nombre = (nombre or "").lower()
    if nombre.endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook
        libro = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
        hoja = libro.worksheets[0]
        filas = list(hoja.iter_rows(values_only=True))
        # El encabezado es la primera fila que tiene al menos dos celdas con texto.
        i0 = next((i for i, f in enumerate(filas[:15]) if sum(1 for c in f if isinstance(c, str) and c.strip()) >= 2), 0)
        cab = [str(c or f"col{j}") for j, c in enumerate(filas[i0])] if filas else []
        return [dict(zip(cab, f)) for f in filas[i0 + 1:] if any(c not in (None, "") for c in f)]
    if nombre.endswith((".csv", ".txt")):
        texto = contenido.decode("utf-8-sig", errors="replace")
        dialecto = csv.Sniffer().sniff(texto[:4000], delimiters=",;\t|") if texto.strip() else csv.excel
        return [dict(f) for f in csv.DictReader(io.StringIO(texto), dialect=dialecto)]
    raise HTTPException(400, "Suba un Excel (.xlsx) o un CSV")


@router.post("/importar/archivo")
async def importar_archivo(
    archivo: UploadFile = File(...), lote: Optional[str] = Form(None), simular: bool = Form(True),
    db: AsyncSession = Depends(get_db_plataforma),
    quien: Miembro = Depends(exigir("prospeccion.gestionar")),
):
    contenido = await archivo.read()
    if len(contenido) > 15 * 1024 * 1024:
        raise HTTPException(413, "El archivo pasa de 15 MB")
    filas = _leer_archivo(archivo.filename or "", contenido)
    r = await importar_filas(db, filas, "EXCEL", lote or (archivo.filename or "")[:120], quien.usuario, simular)
    r["columnas_reconocidas"] = sorted({_CLAVE_DE[_clave(k)] for f in filas[:1] for k in f if _clave(k) in _CLAVE_DE})
    r["columnas_ignoradas"] = sorted({k for f in filas[:1] for k in f if _clave(k) not in _CLAVE_DE})
    return r


@router.get("/plantilla")
async def plantilla(_: Miembro = Depends(exigir("prospeccion.ver"))):
    """Un Excel vacío con las columnas que el cargue reconoce."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    libro = Workbook()
    h = libro.active
    h.title = "Prospectos"
    cab = ["Empresa", "NIT", "Contacto", "Cargo", "Teléfono", "Correo", "Ciudad", "Departamento", "Sector",
           "Sitio web", "Tamaño", "Notas"]
    h.append(cab)
    h.append(["Transportes Ejemplo SAS", "900123456-7", "Ana Pérez", "Jefe de mantenimiento", "3001234567",
              "ana@ejemplo.com", "Bogotá", "Cundinamarca", "Transporte de carga", "ejemplo.com", "45 vehículos",
              "Contactar después de las 2 p. m."])
    for c in h[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="051C2C")
    for col, ancho in zip("ABCDEFGHIJKL", (30, 15, 22, 22, 15, 26, 15, 16, 22, 20, 14, 34)):
        h.column_dimensions[col].width = ancho
    salida = io.BytesIO()
    libro.save(salida)
    return Response(salida.getvalue(),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="plantilla-prospectos.xlsx"',
                             "Access-Control-Expose-Headers": "Content-Disposition"})


@router.get("/exportar")
async def exportar(
    estado: Optional[str] = None, buscar: Optional[str] = None, ciudad: Optional[str] = None,
    sector: Optional[str] = None, fuente: Optional[str] = None, lote: Optional[str] = None,
    asignado: Optional[str] = None, vencidos: bool = False,
    db: AsyncSession = Depends(get_db_plataforma),
    _: Miembro = Depends(exigir("prospeccion.ver")),
):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    q = _filtros(select(ProspeccionContacto), estado, buscar, ciudad, sector, fuente, lote, asignado, vencidos)
    filas = (await db.execute(q.order_by(ProspeccionContacto.id).limit(20000))).scalars().all()
    libro = Workbook()
    h = libro.active
    h.title = "Prospectos"
    cab = ["#", "Empresa", "NIT", "Contacto", "Cargo", "Teléfono", "Correo", "Ciudad", "Sector", "Estado",
           "Motivo de rechazo", "Gestiones", "Última gestión", "Próxima acción", "Fecha próxima acción",
           "Asignado a", "Fuente", "Lote", "Lead CRM"]
    h.append(cab)
    for p in filas:
        h.append([p.id, p.empresa, p.nit, p.contacto, p.cargo, p.telefono, p.correo, p.ciudad, p.sector, p.estado,
                  p.motivo_rechazo, p.gestiones, p.ultima_gestion_en, p.proxima_accion, p.proxima_accion_en,
                  p.asignado_a, p.fuente, p.lote, p.lead_codigo])
    for c in h[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="051C2C")
    h.freeze_panes = "A2"
    salida = io.BytesIO()
    libro.save(salida)
    return Response(salida.getvalue(),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="prospectos-{datetime.now():%Y%m%d}.xlsx"',
                             "Access-Control-Expose-Headers": "Content-Disposition"})


# ─── Llaves de API: el cargue automático sin sesión ──────────────────────────
#
# Un robot no debe entrar con la clave de una persona: la sesión de la consola
# se cierra a los diez minutos, y si esa persona cambia la clave o se va, el
# cargue se cae sin que nadie lo note. La llave es de la integración, abre UNA
# sola ruta (cargar prospectos) y se revoca sin tocar a nadie.

PREFIJO_LLAVE = "twp_"


def _huella_llave(llave: str) -> str:
    return hashlib.sha256(llave.encode()).hexdigest()


class LlaveOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    nombre: str
    prefijo: str
    activa: bool
    creada_por: Optional[str] = None
    created_at: datetime
    ultimo_uso: Optional[datetime] = None
    usos: int
    filas_cargadas: int
    revocada_por: Optional[str] = None
    revocada_en: Optional[datetime] = None


class LlaveNueva(LlaveOut):
    llave: str


class LlaveIn(BaseModel):
    nombre: str = Field(min_length=3, max_length=80)


@router.get("/llaves", response_model=List[LlaveOut])
async def llaves(db: AsyncSession = Depends(get_db_plataforma),
                 _: Miembro = Depends(exigir("prospeccion.gestionar"))):
    return (await db.execute(select(ProspeccionLlave).order_by(
        ProspeccionLlave.activa.desc(), ProspeccionLlave.id.desc()))).scalars().all()


@router.post("/llaves", response_model=LlaveNueva, status_code=201)
async def crear_llave(data: LlaveIn, db: AsyncSession = Depends(get_db_plataforma),
                      quien: Miembro = Depends(exigir("prospeccion.gestionar"))):
    """Crea una llave. Se devuelve completa UNA sola vez: en la base queda su huella."""
    llave = PREFIJO_LLAVE + secrets.token_urlsafe(32)
    fila = ProspeccionLlave(nombre=data.nombre.strip(), prefijo=llave[:12], huella=_huella_llave(llave),
                            activa=True, creada_por=quien.usuario, usos=0, filas_cargadas=0)
    db.add(fila)
    await db.commit()
    await db.refresh(fila)
    return LlaveNueva(**LlaveOut.model_validate(fila).model_dump(), llave=llave)


@router.delete("/llaves/{lid}", response_model=LlaveOut)
async def revocar_llave(lid: int, db: AsyncSession = Depends(get_db_plataforma),
                        quien: Miembro = Depends(exigir("prospeccion.gestionar"))):
    fila = await db.get(ProspeccionLlave, lid)
    if not fila:
        raise HTTPException(404, "Esa llave no existe")
    if fila.activa:
        fila.activa = False
        fila.revocada_por = quien.usuario
        fila.revocada_en = datetime.utcnow()
        await db.commit()
        await db.refresh(fila)
    return fila


@router.post("/entrada")
async def entrada(data: ImportarIn, x_api_key: Optional[str] = Header(None, alias="X-Api-Key"),
                  db: AsyncSession = Depends(get_db_plataforma)):
    """Cargue de prospectos con llave de API, sin sesión.

    Cabecera `X-Api-Key: twp_…` y el mismo cuerpo que `/importar`:
    `{"fuente": "IA", "lote": "…", "simular": false, "filas": [{…}, …]}`.
    Responde cuántas entraron, cuáles se saltaron por repetidas y cuáles no
    traían cómo contactarse.
    """
    llave = (x_api_key or "").strip()
    fila = None
    if llave.startswith(PREFIJO_LLAVE):
        fila = (await db.execute(select(ProspeccionLlave).where(
            ProspeccionLlave.huella == _huella_llave(llave)))).scalar_one_or_none()
    if not fila or not fila.activa:
        # El mismo mensaje para «no existe» y «revocada»: no se le confirma a un
        # tercero que adivinó el formato.
        raise HTTPException(401, "Llave de API inválida o revocada")
    r = await importar_filas(db, data.filas, data.fuente, data.lote, f"API · {fila.nombre}", data.simular)
    fila.ultimo_uso = datetime.utcnow()
    fila.usos = (fila.usos or 0) + 1
    if not data.simular:
        fila.filas_cargadas = (fila.filas_cargadas or 0) + r["creadas"]
    await db.commit()
    return r

