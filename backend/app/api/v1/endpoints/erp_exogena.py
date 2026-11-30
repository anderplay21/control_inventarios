"""
Rutas de información exógena y certificados de retención (`/erp/fiscal/…`).

Exógena: configuración por formato y año (columnas, tope de cuantías menores,
plantilla XML y XSD de la versión DIAN, conceptos), generación con errores,
Excel y XML numerado por envío. Certificados: lista de terceros con retención
practicada, PDF individual, ZIP y envío por correo con constancia.
"""
from datetime import date
from decimal import Decimal
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import erp_certificados, erp_exogena, erp_exportar, erp_permisos, erp_reportes
from app.core.database import get_db
from app.infrastructure.models.erp_reportes import (
    FORMATOS_EXOGENA, ERPCertificadoEnvio, ERPExogenaConcepto, ERPExogenaEnvio, ERPExogenaFormato,
)
from app.infrastructure.models.usuario import Usuario

router = APIRouter(prefix="/erp/fiscal", tags=["ERP · Exógena y certificados"])

CodigoFormato = Literal["1001", "1003", "1005", "1006", "1007", "1008", "1009", "2276"]
assert set(CodigoFormato.__args__) == set(FORMATOS_EXOGENA)
Fuente = Literal["DEBITOS", "CREDITOS", "MOVIMIENTO_NETO", "SALDO_FINAL"]
TipoCertificado = Literal["RETEFUENTE", "RETEIVA", "RETEICA"]


async def _empresa(db: AsyncSession, empresa_id: Optional[int]) -> int:
    from app.core.erp_ventas import empresa_de
    return (await empresa_de(db, empresa_id)).id


def _usuario(u) -> str:
    return getattr(u, "username", None) or str(getattr(u, "id", ""))


# ─── Formatos ─────────────────────────────────────────────────────────────────

class FormatoResp(BaseModel):
    id: int
    anio: int
    formato: str
    nombre: str
    version: Optional[int]
    concepto_envio: int
    tope_cuantia_menor: Decimal
    columnas: list
    plantilla: Optional[dict]
    tiene_xsd: bool = False
    conceptos: int = 0

    model_config = {"from_attributes": True}


class FormatoCambio(BaseModel):
    nombre: Optional[str] = Field(None, min_length=1, max_length=200)
    version: Optional[int] = Field(None, ge=1, le=99)
    concepto_envio: Optional[Literal[1, 2]] = None
    tope_cuantia_menor: Optional[Decimal] = Field(None, ge=0)
    columnas: Optional[List[dict]] = None
    plantilla: Optional[dict] = None
    xsd: Optional[str] = None

    @field_validator("columnas")
    @classmethod
    def _columnas(cls, v):
        if v is None:
            return v
        claves = [c.get("clave") for c in v]
        if not all(isinstance(c.get("clave"), str) and c.get("clave") and c.get("titulo") for c in v) \
                or len(set(claves)) != len(claves):
            raise ValueError("Cada columna necesita «clave» única y «titulo».")
        return [{"clave": c["clave"], "titulo": c["titulo"]} for c in v]


async def _resp_formato(db, f: ERPExogenaFormato) -> FormatoResp:
    n = (await db.execute(select(func.count(ERPExogenaConcepto.id)).where(
        ERPExogenaConcepto.empresa_id == f.empresa_id, ERPExogenaConcepto.anio == f.anio,
        ERPExogenaConcepto.formato == f.formato))).scalar() or 0
    r = FormatoResp.model_validate(f)
    r.tiene_xsd, r.conceptos = bool(f.xsd), n
    return r


@router.get("/exogena/formatos", response_model=List[FormatoResp])
async def listar_formatos(anio: int, empresa_id: Optional[int] = None, db: AsyncSession = Depends(get_db),
                          usuario: Usuario = Depends(erp_permisos.ver_impuestos)):
    eid = await _empresa(db, empresa_id)
    salida = [await erp_exogena.formato_de(db, eid, f, anio) for f in FORMATOS_EXOGENA]
    await db.commit()
    return [await _resp_formato(db, f) for f in salida]


@router.put("/exogena/formatos/{formato_id}", response_model=FormatoResp)
async def editar_formato(formato_id: int, datos: FormatoCambio, db: AsyncSession = Depends(get_db),
                         usuario: Usuario = Depends(erp_permisos.parametrizar)):
    f = await db.get(ERPExogenaFormato, formato_id)
    if f is None:
        raise HTTPException(404, "Formato no encontrado.")
    cambios = datos.model_dump(exclude_unset=True)
    try:
        if cambios.get("plantilla"):
            erp_exogena.validar_plantilla(cambios["plantilla"])
        if cambios.get("xsd"):
            import xmlschema
            try:
                xmlschema.XMLSchema(cambios["xsd"])
            except Exception as e:                           # noqa: BLE001
                raise erp_exogena.ErrorExogena(f"El XSD no es válido: {e}")
    except erp_exogena.ErrorExogena as e:
        raise HTTPException(422, str(e))
    for k, v in cambios.items():
        setattr(f, k, v)
    await db.commit()
    return await _resp_formato(db, f)


# ─── Conceptos ────────────────────────────────────────────────────────────────

def _prefijos(v: List[str]) -> List[str]:
    limpios = []
    for p in v:
        p = p.strip()
        if not p.isdigit():
            raise ValueError(f"El prefijo «{p}» debe ser un código de cuenta (solo dígitos).")
        if p not in limpios:
            limpios.append(p)
    return limpios


class ConceptoResp(BaseModel):
    id: int
    anio: int
    formato: str
    concepto: str
    columna: str
    prefijos: List[str]
    fuente: str
    activo: bool

    model_config = {"from_attributes": True}


class ConceptoEntrada(BaseModel):
    empresa_id: Optional[int] = None
    anio: int = Field(ge=2000, le=2100)
    formato: CodigoFormato
    concepto: str = Field("", max_length=10)
    columna: str = Field(min_length=1, max_length=60)
    prefijos: List[str] = Field(min_length=1)
    fuente: Fuente
    activo: bool = True

    @field_validator("prefijos")
    @classmethod
    def _p(cls, v):
        return _prefijos(v)


class ConceptoCambio(BaseModel):
    concepto: Optional[str] = Field(None, max_length=10)
    columna: Optional[str] = Field(None, min_length=1, max_length=60)
    prefijos: Optional[List[str]] = Field(None, min_length=1)
    fuente: Optional[Fuente] = None
    activo: Optional[bool] = None

    @field_validator("prefijos")
    @classmethod
    def _p(cls, v):
        return None if v is None else _prefijos(v)


async def _columna_valida(db, eid, formato, anio, columna):
    f = await erp_exogena.formato_de(db, eid, formato, anio)
    claves = [c["clave"] for c in (f.columnas or [])]
    if columna not in claves:
        raise HTTPException(422, f"El formato {formato} no tiene la columna «{columna}». Columnas: {', '.join(claves)}.")


@router.get("/exogena/conceptos", response_model=List[ConceptoResp])
async def listar_conceptos(anio: int, formato: CodigoFormato, empresa_id: Optional[int] = None,
                           db: AsyncSession = Depends(get_db),
                           usuario: Usuario = Depends(erp_permisos.ver_impuestos)):
    return await erp_exogena.conceptos(db, await _empresa(db, empresa_id), formato, anio)


@router.post("/exogena/conceptos", response_model=ConceptoResp, status_code=201)
async def crear_concepto(datos: ConceptoEntrada, db: AsyncSession = Depends(get_db),
                         usuario: Usuario = Depends(erp_permisos.parametrizar)):
    eid = await _empresa(db, datos.empresa_id)
    await _columna_valida(db, eid, datos.formato, datos.anio, datos.columna)
    c = ERPExogenaConcepto(empresa_id=eid, **datos.model_dump(exclude={"empresa_id"}))
    db.add(c)
    await db.commit()
    return c


async def _concepto(db, concepto_id) -> ERPExogenaConcepto:
    c = await db.get(ERPExogenaConcepto, concepto_id)
    if c is None:
        raise HTTPException(404, "Concepto no encontrado.")
    return c


@router.put("/exogena/conceptos/{concepto_id}", response_model=ConceptoResp)
async def editar_concepto(concepto_id: int, datos: ConceptoCambio, db: AsyncSession = Depends(get_db),
                          usuario: Usuario = Depends(erp_permisos.parametrizar)):
    c = await _concepto(db, concepto_id)
    cambios = datos.model_dump(exclude_unset=True)
    if "columna" in cambios:
        await _columna_valida(db, c.empresa_id, c.formato, c.anio, cambios["columna"])
    for k, v in cambios.items():
        setattr(c, k, v)
    await db.commit()
    return c


@router.delete("/exogena/conceptos/{concepto_id}", status_code=204)
async def borrar_concepto(concepto_id: int, db: AsyncSession = Depends(get_db),
                          usuario: Usuario = Depends(erp_permisos.parametrizar)):
    await db.delete(await _concepto(db, concepto_id))
    await db.commit()


class Copia(BaseModel):
    empresa_id: Optional[int] = None
    desde_anio: int
    hacia_anio: int
    formatos: Optional[List[CodigoFormato]] = None


@router.post("/exogena/copiar")
async def copiar(datos: Copia, db: AsyncSession = Depends(get_db),
                 usuario: Usuario = Depends(erp_permisos.parametrizar)):
    """Copia formatos y conceptos de un año a otro; lo que ya exista en el
    destino no se toca."""
    eid = await _empresa(db, datos.empresa_id)
    try:
        r = await erp_exogena.copiar_anio(db, eid, datos.desde_anio, datos.hacia_anio, datos.formatos)
    except erp_exogena.ErrorExogena as e:
        await db.rollback()
        raise HTTPException(422, str(e))
    await db.commit()
    return r


# ─── Generación, Excel y XML ──────────────────────────────────────────────────

@router.get("/exogena/generar/{codigo}")
async def generar(codigo: CodigoFormato, empresa_id: int, anio: int,
                  formato: Literal["json", "xlsx", "pdf"] = "json", db: AsyncSession = Depends(get_db),
                  usuario: Usuario = Depends(erp_permisos.ver_impuestos)):
    """Una fila por tercero y concepto, con sus errores. Los errores impiden el
    XML pero no el Excel."""
    datos = await erp_exogena.generar(db, empresa_id, codigo, anio)
    await db.commit()
    if formato != "json":
        return erp_exportar.respuesta(datos["tabla"], formato, f"exogena_{codigo}_{anio}")
    return erp_reportes.a_json({**datos, "tabla": datos["tabla"].dict()})


class EnvioEntrada(BaseModel):
    empresa_id: int
    anio: int


class EnvioResp(BaseModel):
    id: int
    anio: int
    formato: str
    numero_envio: int
    nombre_archivo: str
    cantidad: int
    valor_total: Decimal
    usuario: Optional[str]

    model_config = {"from_attributes": True}


@router.post("/exogena/generar/{codigo}/xml", response_model=EnvioResp, status_code=201)
async def generar_xml(codigo: CodigoFormato, datos: EnvioEntrada, db: AsyncSession = Depends(get_db),
                      usuario: Usuario = Depends(erp_permisos.ver_impuestos)):
    try:
        envio = await erp_exogena.generar_xml(db, datos.empresa_id, codigo, datos.anio, _usuario(usuario))
    except erp_exogena.ErrorExogena as e:
        await db.rollback()
        raise HTTPException(422, str(e))
    await db.commit()
    return envio


@router.get("/exogena/envios", response_model=List[EnvioResp])
async def listar_envios(empresa_id: int, anio: Optional[int] = None, db: AsyncSession = Depends(get_db),
                        usuario: Usuario = Depends(erp_permisos.ver_impuestos)):
    q = select(ERPExogenaEnvio).where(ERPExogenaEnvio.empresa_id == empresa_id)
    if anio:
        q = q.where(ERPExogenaEnvio.anio == anio)
    return list((await db.execute(q.order_by(ERPExogenaEnvio.id.desc()).limit(200))).scalars())


@router.get("/exogena/envios/{envio_id}/archivo")
async def descargar_envio(envio_id: int, db: AsyncSession = Depends(get_db),
                          usuario: Usuario = Depends(erp_permisos.ver_impuestos)):
    e = await db.get(ERPExogenaEnvio, envio_id)
    if e is None:
        raise HTTPException(404, "Envío no encontrado.")
    return Response(e.contenido.encode("ISO-8859-1"), media_type="application/xml",
                    headers={"Content-Disposition": f'attachment; filename="{e.nombre_archivo}"'})


# ─── Certificados de retención ────────────────────────────────────────────────

@router.get("/certificados/terceros")
async def terceros_certificables(empresa_id: int, tipo: TipoCertificado, desde: date, hasta: date,
                                 db: AsyncSession = Depends(get_db),
                                 usuario: Usuario = Depends(erp_permisos.ver_impuestos)):
    """Terceros con retención practicada mayor que cero en el período, con su
    correo y el resultado del último envío."""
    return erp_reportes.a_json(await erp_certificados.terceros_con_retencion(db, empresa_id, tipo, desde, hasta))


@router.get("/certificados/pdf")
async def certificado_pdf(empresa_id: int, tipo: TipoCertificado, desde: date, hasta: date, tercero_id: int,
                          ciudad: Optional[str] = None, leyenda: Optional[str] = None,
                          db: AsyncSession = Depends(get_db),
                          usuario: Usuario = Depends(erp_permisos.ver_impuestos)):
    try:
        d = await erp_certificados.datos_certificado(db, empresa_id, tipo, desde, hasta, tercero_id, ciudad)
    except erp_certificados.ErrorCertificado as e:
        raise HTTPException(404, str(e))
    return Response(erp_certificados.pdf_certificado(d, leyenda), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{erp_certificados.nombre_archivo(d)}"'})


class Lote(BaseModel):
    empresa_id: int
    tipo: TipoCertificado
    desde: date
    hasta: date
    terceros: List[int] = Field(min_length=1, max_length=2000)
    ciudad: Optional[str] = None
    leyenda: Optional[str] = Field(None, max_length=500)


@router.post("/certificados/zip")
async def certificados_zip(datos: Lote, db: AsyncSession = Depends(get_db),
                           usuario: Usuario = Depends(erp_permisos.ver_impuestos)):
    try:
        z = await erp_certificados.zip_certificados(db, datos.empresa_id, datos.tipo, datos.desde, datos.hasta,
                                                    datos.terceros, datos.ciudad, datos.leyenda)
    except erp_certificados.ErrorCertificado as e:
        raise HTTPException(404, str(e))
    return Response(z, media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="certificados_{datos.tipo.lower()}_{datos.desde}_{datos.hasta}.zip"'})


@router.post("/certificados/enviar")
async def certificados_enviar(datos: Lote, db: AsyncSession = Depends(get_db),
                              usuario: Usuario = Depends(erp_permisos.editar_impuestos)):
    """Envía cada certificado al correo del tercero. Los que no tienen correo
    quedan «SIN_CORREO» y se pueden descargar en el ZIP. Un reenvío es otro
    registro."""
    try:
        r = await erp_certificados.enviar(db, datos.empresa_id, datos.tipo, datos.desde, datos.hasta,
                                          datos.terceros, _usuario(usuario), datos.ciudad, datos.leyenda)
    except erp_certificados.ErrorCertificado as e:
        await db.rollback()
        raise HTTPException(404, str(e))
    await db.commit()
    return r


@router.get("/certificados/envios")
async def listar_envios_certificados(empresa_id: int, tercero_id: Optional[int] = None,
                                     tipo: Optional[TipoCertificado] = None, db: AsyncSession = Depends(get_db),
                                     usuario: Usuario = Depends(erp_permisos.ver_impuestos)):
    q = select(ERPCertificadoEnvio).where(ERPCertificadoEnvio.empresa_id == empresa_id)
    if tercero_id:
        q = q.where(ERPCertificadoEnvio.tercero_id == tercero_id)
    if tipo:
        q = q.where(ERPCertificadoEnvio.tipo == tipo)
    filas = (await db.execute(q.order_by(ERPCertificadoEnvio.id.desc()).limit(500))).scalars()
    return [erp_reportes.a_json({"id": e.id, "tercero_id": e.tercero_id, "tipo": e.tipo, "desde": e.desde,
                                 "hasta": e.hasta, "email": e.email, "estado": e.estado, "error": e.error,
                                 "usuario": e.usuario, "fecha": e.created_at}) for e in filas]
