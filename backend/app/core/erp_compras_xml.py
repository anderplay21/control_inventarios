"""
Importación de facturas electrónicas de compra desde su XML (UBL 2.1 DIAN).

Acepta el AttachedDocument que envía el proveedor (con la factura embebida en
`cac:Attachment/cac:ExternalReference/cbc:Description`), el Invoice suelto, o
un ZIP que contenga cualquiera de los dos. Se lee con `defusedxml` y sin DTD:
un XML que declare entidades se rechaza sin resolverlas (XXE, bombas de
entidades).

Dos pasos:
  * `previsualizar` lee, valida y propone (proveedor, cuentas por línea con lo
    aprendido del mismo proveedor) sin escribir nada;
  * `confirmar` vuelve a leer el XML —no confía en los valores que devuelve la
    pantalla—, aplica las cuentas que eligió el usuario, crea la factura de
    compra con origen XML, guarda el XML como adjunto y recuerda las cuentas.

Nada de aquí hace commit. No importa nada del WMS, del POS ni de reencauche.
"""
from __future__ import annotations

import base64
import io
import os
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Dict, List, Optional

from defusedxml import ElementTree as DET
from defusedxml.common import DefusedXmlException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import erp_compras
from app.core.erp_recibos import identificacion_normalizada
from app.core.erp_ventas import _rechazo, empresa_de, r2
from app.infrastructure.models.erp import ERPEmpresa, ERPFacturaProveedor, ERPTipoImpuesto, EstadoFactura
from app.infrastructure.models.erp_compras import ERPComprasMapeo, ERPFacturaProveedorAdjunto
from app.infrastructure.models.erp_nucleo import ERPTercero

TAMANO_MAXIMO = 5 * 1024 * 1024          # el archivo que sube el usuario
TAMANO_MAXIMO_XML = 20 * 1024 * 1024     # lo que se acepta descomprimir de un ZIP

NS = {
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
}
RAICES = {
    "AttachedDocument": "AttachedDocument", "Invoice": "Invoice", "CreditNote": "CreditNote",
    "DebitNote": "DebitNote", "ApplicationResponse": "ApplicationResponse",
}
NOMBRE_DOC = {"CreditNote": "una nota crédito", "DebitNote": "una nota débito",
              "ApplicationResponse": "una respuesta de aplicación (acuse de la DIAN)"}
# Códigos de tributo DIAN: 01 IVA, 04 INC; retenciones 05 ReteIVA, 06 ReteFuente, 07 ReteICA.
TRIBUTO_IMPUESTO = {"01": "IVA", "04": "INC"}
TRIBUTO_RETENCION = {"05": "RETEIVA", "06": "RETEFUENTE", "07": "RETEICA"}
TOLERANCIA_CUADRE = Decimal("1")
CODIGOS_DE_RELLENO = {"", "0", "00", "000", "NA", "N/A", "NO APLICA", "-", "SIN CODIGO"}


# ─── Lectura ──────────────────────────────────────────────────────────────────

def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _num(texto: Optional[str]) -> Decimal:
    try:
        return Decimal((texto or "0").strip())
    except (InvalidOperation, AttributeError):
        return Decimal(0)


def _texto(nodo, ruta: str) -> Optional[str]:
    if nodo is None:
        return None
    x = nodo.find(ruta, NS)
    return x.text.strip() if x is not None and x.text else None


def extraer_xml(nombre: str, contenido: bytes) -> bytes:
    """El XML del archivo: tal cual, o el primer .xml de un ZIP."""
    if len(contenido) > TAMANO_MAXIMO:
        raise _rechazo("El archivo supera los 5 MB.")
    if contenido[:2] == b"PK":
        try:
            with zipfile.ZipFile(io.BytesIO(contenido)) as z:
                xmls = [i for i in z.infolist() if i.filename.lower().endswith(".xml") and not i.is_dir()]
                if not xmls:
                    raise _rechazo("El ZIP no contiene ningún archivo XML.")
                if xmls[0].file_size > TAMANO_MAXIMO_XML:
                    raise _rechazo("El XML dentro del ZIP es demasiado grande.")
                return z.read(xmls[0])
        except zipfile.BadZipFile:
            raise _rechazo("El ZIP está dañado.")
    return contenido


def _parsear(xml: bytes):
    try:
        return DET.fromstring(xml, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except DefusedXmlException:
        raise _rechazo("El XML declara entidades o un DTD: por seguridad no se procesa. Pida al proveedor el "
                       "XML original de la factura electrónica.")
    except DET.ParseError as e:
        raise _rechazo(f"El archivo no es un XML válido ({e}).")


def documento_factura(xml: bytes):
    """La raíz del Invoice: directa, o embebida en el AttachedDocument."""
    raiz = _parsear(xml)
    tipo = _local(raiz.tag)
    if tipo == "AttachedDocument":
        embebido = _texto(raiz, "cac:Attachment/cac:ExternalReference/cbc:Description")
        if not embebido:
            raise _rechazo("El AttachedDocument no trae la factura embebida.")
        raiz = _parsear(embebido.encode("utf-8"))
        tipo = _local(raiz.tag)
    if tipo in NOMBRE_DOC:
        raise _rechazo(f"El documento es {NOMBRE_DOC[tipo]}, no una factura. Las notas del proveedor se "
                       "registran desde la factura de compra.")
    if tipo != "Invoice":
        raise _rechazo(f"El XML no es una factura electrónica (se recibió «{tipo}»).")
    return raiz


@dataclass
class LineaXML:
    indice: int
    descripcion: str
    clave: str
    cantidad: Decimal
    precio_unitario: Decimal
    subtotal: Decimal
    impuestos: List[dict] = field(default_factory=list)   # {tipo, tarifa, valor}

    @property
    def valor_impuesto(self) -> Decimal:
        return sum((i["valor"] for i in self.impuestos), Decimal(0))


@dataclass
class FacturaXML:
    numero: str
    cufe: Optional[str]
    fecha: Optional[date]
    vencimiento: Optional[date]
    moneda: str
    proveedor_nit: str
    proveedor_dv: Optional[str]
    proveedor_nombre: str
    adquiriente_nit: str
    lineas: List[LineaXML]
    retenciones: List[dict]
    total: Decimal
    advertencias: List[str] = field(default_factory=list)

    @property
    def subtotal(self) -> Decimal:
        return sum((l.subtotal for l in self.lineas), Decimal(0))

    @property
    def impuestos(self) -> Decimal:
        return sum((l.valor_impuesto for l in self.lineas), Decimal(0))


def _fecha(texto: Optional[str]) -> Optional[date]:
    try:
        return date.fromisoformat(texto[:10]) if texto else None
    except ValueError:
        return None


def clave_de(codigo: Optional[str], descripcion: str) -> str:
    """El código del ítem del proveedor o, sin código, la descripción
    normalizada: así la misma línea del mismo proveedor se reconoce."""
    # Un código de relleno («0», «NA») no identifica el ítem: Novaventa manda
    # «0» en el cargo por manejo. Con él, todo lo que el proveedor marque así
    # caería en la misma cuenta; se usa la descripción.
    if codigo and codigo.strip().upper() not in CODIGOS_DE_RELLENO:
        return f"COD:{codigo.strip().upper()}"[:300]
    return "DES:" + re.sub(r"[^0-9a-z]+", " ", (descripcion or "").lower()).strip()[:290]


def leer_factura(xml: bytes) -> FacturaXML:
    inv = documento_factura(xml)
    advertencias = []
    prov = inv.find("cac:AccountingSupplierParty/cac:Party", NS)
    nit_nodo = prov.find("cac:PartyTaxScheme/cbc:CompanyID", NS) if prov is not None else None
    cliente = inv.find("cac:AccountingCustomerParty/cac:Party", NS)
    nit_cliente = _texto(cliente, "cac:PartyTaxScheme/cbc:CompanyID") or _texto(cliente, "cac:PartyLegalEntity/cbc:CompanyID")
    nombre = (_texto(prov, "cac:PartyTaxScheme/cbc:RegistrationName") or _texto(prov, "cac:PartyName/cbc:Name")
              or _texto(prov, "cac:PartyLegalEntity/cbc:RegistrationName") or "")
    lineas = []
    for n, ln in enumerate(inv.findall("cac:InvoiceLine", NS), start=1):
        descripcion = _texto(ln, "cac:Item/cbc:Description") or f"Línea {n}"
        codigo = (_texto(ln, "cac:Item/cac:StandardItemIdentification/cbc:ID")
                  or _texto(ln, "cac:Item/cac:SellersItemIdentification/cbc:ID"))
        cantidad = _num(_texto(ln, "cbc:InvoicedQuantity")) or Decimal(1)
        subtotal = r2(_num(_texto(ln, "cbc:LineExtensionAmount")))
        impuestos = []
        for sub in ln.findall("cac:TaxTotal/cac:TaxSubtotal", NS):
            codigo_trib = _texto(sub, "cac:TaxCategory/cac:TaxScheme/cbc:ID")
            impuestos.append({"tipo": TRIBUTO_IMPUESTO.get(codigo_trib or "", codigo_trib or "OTRO"),
                              "tarifa": _num(_texto(sub, "cac:TaxCategory/cbc:Percent")),
                              "valor": r2(_num(_texto(sub, "cbc:TaxAmount")))})
        precio = r2(subtotal / cantidad) if cantidad else subtotal
        if r2(precio * cantidad) != subtotal:
            # El precio no da exacto con la cantidad (descuentos de línea): se
            # registra una unidad por el valor de la línea.
            descripcion = f"{descripcion} ({cantidad.normalize():f} unidades)"
            cantidad, precio = Decimal(1), subtotal
        lineas.append(LineaXML(indice=n, descripcion=descripcion[:500], clave=clave_de(codigo, descripcion),
                               cantidad=cantidad, precio_unitario=precio, subtotal=subtotal, impuestos=impuestos))
    if not lineas:
        raise _rechazo("La factura del XML no trae líneas.")
    retenciones = []
    for sub in inv.findall("cac:WithholdingTaxTotal/cac:TaxSubtotal", NS):
        codigo_trib = _texto(sub, "cac:TaxCategory/cac:TaxScheme/cbc:ID")
        tipo = TRIBUTO_RETENCION.get(codigo_trib or "")
        if tipo is None:
            advertencias.append(f"Retención con tributo desconocido «{codigo_trib}»: no se trae.")
            continue
        retenciones.append({"tipo": tipo, "base": r2(_num(_texto(sub, "cbc:TaxableAmount"))),
                            "porcentaje": _num(_texto(sub, "cac:TaxCategory/cbc:Percent")),
                            "valor": r2(_num(_texto(sub, "cbc:TaxAmount")))})
    total = r2(_num(_texto(inv, "cac:LegalMonetaryTotal/cbc:TaxInclusiveAmount")
                    or _texto(inv, "cac:LegalMonetaryTotal/cbc:PayableAmount")))
    cufe = _texto(inv, "cbc:UUID")
    if not cufe:
        advertencias.append("El XML no trae CUFE (cbc:UUID).")
    vence = _fecha(_texto(inv, "cbc:DueDate") or _texto(inv, "cac:PaymentMeans/cbc:PaymentDueDate"))
    return FacturaXML(
        numero=_texto(inv, "cbc:ID") or "", cufe=cufe, fecha=_fecha(_texto(inv, "cbc:IssueDate")), vencimiento=vence,
        moneda=(_texto(inv, "cbc:DocumentCurrencyCode") or "COP").upper(),
        proveedor_nit=identificacion_normalizada(nit_nodo.text if nit_nodo is not None else ""),
        proveedor_dv=nit_nodo.get("schemeID") if nit_nodo is not None else None,
        proveedor_nombre=nombre, adquiriente_nit=identificacion_normalizada(nit_cliente),
        lineas=lineas, retenciones=retenciones, total=total, advertencias=advertencias)


# ─── Validaciones comunes ─────────────────────────────────────────────────────

def _misma_identificacion(a: str, b: str) -> bool:
    """El NIT de la empresa y el del XML, con o sin dígito de verificación."""
    a, b = identificacion_normalizada(a), identificacion_normalizada(b)
    return bool(a and b) and (a == b or a[:-1] == b or b[:-1] == a)


async def _validar(db: AsyncSession, emp: ERPEmpresa, fx: FacturaXML) -> None:
    if not fx.numero:
        raise _rechazo("El XML no trae el número de la factura (cbc:ID).")
    if not _misma_identificacion(emp.nit, fx.adquiriente_nit):
        raise _rechazo(f"La factura no es para esta empresa: el adquiriente del XML es el NIT {fx.adquiriente_nit}.")
    if fx.cufe:
        otra = (await db.execute(select(ERPFacturaProveedor).where(
            ERPFacturaProveedor.empresa_id == emp.id, ERPFacturaProveedor.cufe == fx.cufe,
            ERPFacturaProveedor.estado != EstadoFactura.ANULADA).limit(1))).scalar_one_or_none()
        if otra is not None:
            raise _rechazo(f"Esta factura ya se importó: es la {otra.numero_proveedor} de {otra.proveedor_nombre} "
                           f"(registro {otra.numero_interno or otra.id}).", 409)
    diferencia = abs(fx.subtotal + fx.impuestos - fx.total)
    if fx.total and diferencia > TOLERANCIA_CUADRE:
        raise _rechazo(f"Las líneas e impuestos del XML ({r2(fx.subtotal + fx.impuestos)}) no cuadran con su total "
                       f"({fx.total}).")


async def _proveedor(db: AsyncSession, emp_id: int, fx: FacturaXML) -> Optional[ERPTercero]:
    if not fx.proveedor_nit:
        raise _rechazo("El XML no trae el NIT del proveedor.")
    candidatos = (await db.execute(select(ERPTercero).where(
        ERPTercero.empresa_id == emp_id, ERPTercero.activo.is_(True)))).scalars()
    for t in candidatos:
        if _misma_identificacion(t.numero_identificacion, fx.proveedor_nit):
            return t
    return None


async def _impuesto_del_catalogo(db: AsyncSession, emp_id: int, imp: dict) -> Optional[ERPTipoImpuesto]:
    filas = (await db.execute(select(ERPTipoImpuesto).where(
        ERPTipoImpuesto.activo.is_(True), ERPTipoImpuesto.empresa_id.in_((emp_id,))))).scalars().all() or \
        (await db.execute(select(ERPTipoImpuesto).where(ERPTipoImpuesto.empresa_id.is_(None),
                                                        ERPTipoImpuesto.activo.is_(True)))).scalars().all()
    for t in filas:
        if (t.tipo_texto or "IVA") == imp["tipo"] and Decimal(str(t.porcentaje)) == imp["tarifa"]:
            return t
    return None


async def _mapeo(db: AsyncSession, emp_id: int, tercero_id: Optional[int], clave: str) -> Optional[ERPComprasMapeo]:
    if not tercero_id:
        return None
    return (await db.execute(select(ERPComprasMapeo).where(
        ERPComprasMapeo.empresa_id == emp_id, ERPComprasMapeo.tercero_id == tercero_id,
        ERPComprasMapeo.clave == clave))).scalar_one_or_none()


# ─── Previsualizar ────────────────────────────────────────────────────────────

async def previsualizar(db: AsyncSession, empresa_id: Optional[int], nombre: str, contenido: bytes) -> dict:
    """Lee, valida y propone, sin escribir nada."""
    emp = await empresa_de(db, empresa_id)
    xml = extraer_xml(nombre, contenido)
    fx = leer_factura(xml)
    await _validar(db, emp, fx)
    tercero = await _proveedor(db, emp.id, fx)
    lineas = []
    for l in fx.lineas:
        m = await _mapeo(db, emp.id, tercero.id if tercero else None, l.clave)
        imp = await _impuesto_del_catalogo(db, emp.id, l.impuestos[0]) if len(l.impuestos) == 1 else None
        lineas.append({"indice": l.indice, "descripcion": l.descripcion, "clave": l.clave,
                       "cantidad": str(l.cantidad), "precio_unitario": str(l.precio_unitario),
                       "subtotal": str(l.subtotal), "valor_impuesto": str(l.valor_impuesto),
                       "impuestos": [{**i, "tarifa": str(i["tarifa"]), "valor": str(i["valor"])} for i in l.impuestos],
                       "impuesto_id": imp.id if imp else None,
                       "tipo_linea": m.tipo_linea if m else "CUENTA",
                       "cuenta_id": m.cuenta_id if m else None,
                       "centro_costo_id": m.centro_costo_id if m else None})
    return {
        "numero": fx.numero, "cufe": fx.cufe, "fecha": fx.fecha.isoformat() if fx.fecha else None,
        "fecha_vencimiento": fx.vencimiento.isoformat() if fx.vencimiento else None, "moneda": fx.moneda,
        "proveedor": ({"tercero_id": tercero.id, "razon_social": tercero.razon_social,
                       "numero_identificacion": tercero.numero_identificacion, "nuevo": False} if tercero else
                      {"tercero_id": None, "razon_social": fx.proveedor_nombre, "numero_identificacion": fx.proveedor_nit,
                       "digito_verificacion": fx.proveedor_dv, "nuevo": True}),
        "lineas": lineas,
        "retenciones": [{**r, "base": str(r["base"]), "porcentaje": str(r["porcentaje"]), "valor": str(r["valor"])}
                        for r in fx.retenciones],
        "subtotal": str(fx.subtotal), "impuestos": str(fx.impuestos), "total": str(fx.total),
        "advertencias": fx.advertencias,
        # El XML viaja de vuelta en la confirmación: el servidor lo relee y no
        # confía en los valores de la pantalla.
        "xml_base64": base64.b64encode(xml).decode("ascii"), "nombre_archivo": nombre,
    }


# ─── Confirmar ────────────────────────────────────────────────────────────────

class LineaRevisada(BaseModel):
    indice: int
    tipo_linea: str = "CUENTA"
    cuenta_id: Optional[int] = None
    centro_costo_id: Optional[int] = None
    concepto_retencion: Optional[str] = Field(None, max_length=150)


class ConfirmarXMLEntrada(BaseModel):
    empresa_id: Optional[int] = None
    xml_base64: str
    nombre_archivo: str = Field("factura.xml", max_length=255)
    crear_proveedor: bool = False         # el NIT no está registrado: crearlo con los datos del XML
    fecha_vencimiento: Optional[date] = None
    centro_costo_id: Optional[int] = None
    lineas: List[LineaRevisada] = []
    # None: las del XML (o, si no trae, las sugeridas por las reglas).
    retenciones: Optional[List[erp_compras.RetencionCompraEntrada]] = None


async def confirmar(db: AsyncSession, datos: ConfirmarXMLEntrada, usuario: str) -> ERPFacturaProveedor:
    from app.core import erp_motor
    from app.core.config import settings

    emp = await empresa_de(db, datos.empresa_id)
    try:
        xml = base64.b64decode(datos.xml_base64, validate=True)
    except ValueError:
        raise _rechazo("El XML enviado está dañado; vuelva a cargar el archivo.")
    if len(xml) > TAMANO_MAXIMO_XML:
        raise _rechazo("El XML es demasiado grande.")
    fx = leer_factura(xml)
    await _validar(db, emp, fx)
    tercero = await _proveedor(db, emp.id, fx)
    if tercero is None:
        if not datos.crear_proveedor:
            raise _rechazo(f"El proveedor {fx.proveedor_nombre} (NIT {fx.proveedor_nit}) no está registrado: "
                           "confirme crearlo con los datos del XML.")
        es_nit = len(fx.proveedor_nit) >= 9 and fx.proveedor_nit.startswith(("8", "9"))
        tercero = ERPTercero(
            empresa_id=emp.id, tipo_identificacion="NIT" if es_nit else "CC",
            numero_identificacion=fx.proveedor_nit,
            digito_verificacion=fx.proveedor_dv or (erp_motor.digito_verificacion(fx.proveedor_nit) if es_nit else None),
            razon_social=(fx.proveedor_nombre or fx.proveedor_nit)[:300], es_persona_natural=not es_nit,
            es_proveedor=True, origen="ERP")
        db.add(tercero)
        await db.flush()

    revisadas = {l.indice: l for l in datos.lineas}
    lineas = []
    for l in fx.lineas:
        rev = revisadas.get(l.indice)
        if rev is None or (rev.tipo_linea == "CUENTA" and not rev.cuenta_id):
            raise _rechazo(f"Elija la cuenta de la línea {l.indice} («{l.descripcion}»).")
        imp = await _impuesto_del_catalogo(db, emp.id, l.impuestos[0]) if len(l.impuestos) == 1 else None
        # Con la tarifa del catálogo, la línea queda ligada a ese impuesto (F300,
        # notas) y con el valor exacto del XML: el facturador puede redondear
        # distinto (58.739,50 × 19 % → 11.160,50 en su factura). Sin tarifa
        # conocida, el impuesto va por valor.
        if imp is not None and abs(r2(l.subtotal * Decimal(str(imp.porcentaje)) / 100) - l.valor_impuesto) > 1:
            imp = None
        lineas.append(erp_compras.LineaCompraEntrada(
            tipo_linea=rev.tipo_linea if rev.tipo_linea in ("CUENTA", "INVENTARIO") else "CUENTA",
            cuenta_id=rev.cuenta_id, descripcion=l.descripcion, cantidad=l.cantidad, precio_unitario=l.precio_unitario,
            impuesto_id=imp.id if imp else None, valor_impuesto=l.valor_impuesto,
            concepto_retencion=rev.concepto_retencion, centro_costo_id=rev.centro_costo_id or datos.centro_costo_id))
    retenciones = datos.retenciones
    if retenciones is None and fx.retenciones:
        retenciones = [erp_compras.RetencionCompraEntrada(tipo=r["tipo"], base=r["base"] or None,
                                                          porcentaje=r["porcentaje"] or None, valor=r["valor"])
                       for r in fx.retenciones]
    fp = await erp_compras.crear_factura(db, erp_compras.FacturaCompraEntrada(
        empresa_id=emp.id, tercero_id=tercero.id, numero_proveedor=fx.numero, fecha=fx.fecha or date.today(),
        fecha_vencimiento=datos.fecha_vencimiento or fx.vencimiento, fecha_recepcion=date.today(),
        moneda=fx.moneda, centro_costo_id=datos.centro_costo_id, cufe=fx.cufe, origen="XML",
        lineas=lineas, retenciones=retenciones), usuario)

    # El XML original como adjunto.
    carpeta = os.path.join(settings.UPLOAD_DIR, "erp_compras", str(emp.id))
    os.makedirs(carpeta, exist_ok=True)
    nombre = re.sub(r"[^\w.\-]+", "_", os.path.basename(datos.nombre_archivo or "factura.xml"))
    if not nombre.lower().endswith(".xml"):
        nombre += ".xml"
    ruta = os.path.join(carpeta, f"{fp.id}_{nombre}")
    with open(ruta, "wb") as f:
        f.write(xml)
    db.add(ERPFacturaProveedorAdjunto(factura_id=fp.id, nombre=nombre, ruta=ruta, tipo_mime="application/xml",
                                      tamano=len(xml), subido_por=usuario))

    # Lo que se eligió, para proponerlo en la próxima factura del proveedor.
    for l in fx.lineas:
        rev = revisadas[l.indice]
        m = await _mapeo(db, emp.id, tercero.id, l.clave)
        if m is None:
            db.add(ERPComprasMapeo(empresa_id=emp.id, tercero_id=tercero.id, clave=l.clave, tipo_linea=rev.tipo_linea,
                                   cuenta_id=rev.cuenta_id, centro_costo_id=rev.centro_costo_id))
        else:
            m.tipo_linea, m.cuenta_id, m.centro_costo_id = rev.tipo_linea, rev.cuenta_id, rev.centro_costo_id
    await db.flush()
    return fp
