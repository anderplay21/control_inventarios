"""
El arranque en frío de la contabilidad: PUC, reglas y parámetros.

Sin esto, una empresa nueva no puede facturar: el motor contable pide la cuenta
de cartera y no hay ninguna, así que la primera factura falla con «no hay regla
contable para cartera». Sembrar un mínimo usable es lo que evita que la primera
experiencia del módulo sea un error.

Todo lo que se siembra es **editable**. El PUC colombiano tiene cientos de
cuentas y acá van las que hacen falta para operar; el resto se agrega desde la
pantalla. Las tarifas van con su vigencia, así que cuando cambien se agrega una
regla nueva en vez de editar la vieja —editar la vieja reescribiría cómo se
calculó lo que ya se declaró—.

Las cifras de 2026 —UVT, salario mínimo— se dejan en cero a propósito cuando no
se conocen con certeza: un valor inventado desplaza todas las retenciones que
dependen de él, y es peor que no tener valor, porque nadie revisa lo que ya
aparece lleno.
"""
from datetime import date
from typing import Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import erp_catalogo
from app.infrastructure.models.erp import (
    NaturalezaCuenta, TipoCuenta, ERPEmpresa, ERPPlanCuenta,
)
from app.infrastructure.models.erp_nucleo import (
    ERPParametroFiscal, ERPReglaContable, ERPReglaImpuesto,
)


# ─── Plan Único de Cuentas ────────────────────────────────────────────────────
#
# (código, nombre, tipo, naturaleza, acepta movimientos)
#
# La estructura del PUC colombiano: clase (1) → grupo (2) → cuenta (4) →
# subcuenta (6). Solo las subcuentas aceptan movimiento; las de arriba son
# agrupadoras y su saldo es la suma de las de abajo. Permitir movimiento en una
# cuenta agrupadora es lo que hace que un balance no cuadre consigo mismo.

PUC: List[Tuple[str, str, TipoCuenta, NaturalezaCuenta, bool]] = [
    # ── 1. ACTIVO ──
    ("1", "ACTIVO", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, False),
    ("11", "DISPONIBLE", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, False),
    ("1105", "CAJA", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, False),
    ("110505", "Caja general", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, True),
    ("110510", "Caja menor", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, True),
    ("1110", "BANCOS", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, False),
    ("111005", "Bancos nacionales", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, True),
    ("111010", "Bancos del exterior", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, True),

    ("13", "DEUDORES", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, False),
    ("1305", "CLIENTES", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, False),
    ("130505", "Clientes nacionales", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, True),
    ("1330", "ANTICIPOS Y AVANCES", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, False),
    ("133005", "Anticipos a proveedores", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, True),
    ("1355", "ANTICIPO DE IMPUESTOS", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, False),
    ("135515", "Retención en la fuente soportada", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, True),
    ("135517", "Retención de IVA soportada", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, True),
    ("135518", "Retención de ICA soportada", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, True),
    ("1399", "PROVISIONES", TipoCuenta.ACTIVO, NaturalezaCuenta.CREDITO, False),
    ("139905", "Deterioro de cartera", TipoCuenta.ACTIVO, NaturalezaCuenta.CREDITO, True),

    ("14", "INVENTARIOS", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, False),
    ("1435", "MERCANCÍAS NO FABRICADAS POR LA EMPRESA", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, False),
    ("143505", "Mercancías para la venta", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, True),
    ("1455", "MATERIALES, REPUESTOS Y ACCESORIOS", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, False),
    ("145505", "Repuestos y accesorios", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, True),

    ("15", "PROPIEDADES, PLANTA Y EQUIPO", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, False),
    ("1540", "FLOTA Y EQUIPO DE TRANSPORTE", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, False),
    ("154005", "Vehículos", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, True),
    ("1524", "EQUIPO DE OFICINA", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, False),
    ("152405", "Muebles y enseres", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, True),
    ("1528", "EQUIPO DE CÓMPUTO Y COMUNICACIÓN", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, False),
    ("152805", "Equipo de cómputo", TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO, True),
    ("1592", "DEPRECIACIÓN ACUMULADA", TipoCuenta.ACTIVO, NaturalezaCuenta.CREDITO, False),
    ("159205", "Depreciación acumulada", TipoCuenta.ACTIVO, NaturalezaCuenta.CREDITO, True),

    # ── 2. PASIVO ──
    ("2", "PASIVO", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, False),
    ("22", "PROVEEDORES", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, False),
    ("2205", "NACIONALES", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, False),
    ("220505", "Proveedores nacionales", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, True),
    # La mercancía que entró a la bodega y cuya factura no ha llegado: la deja
    # la recepción del WMS y la salda la factura del proveedor.
    ("220510", "Mercancía recibida por facturar", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, True),
    ("23", "CUENTAS POR PAGAR", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, False),
    ("2335", "COSTOS Y GASTOS POR PAGAR", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, False),
    ("233595", "Otros costos y gastos por pagar", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, True),
    ("2365", "RETENCIÓN EN LA FUENTE", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, False),
    ("236540", "Compras", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, True),
    # Decreto 2650: 236515 honorarios, 236525 servicios, 236530 arrendamientos.
    # Hasta noviembre de 2026 la semilla tenía honorarios en la 236525 y
    # servicios en la 236530: `_corregir_2365` arregla las empresas ya sembradas.
    ("236515", "Honorarios", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, True),
    ("236525", "Servicios", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, True),
    ("236530", "Arrendamientos", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, True),
    ("2367", "IMPUESTO A LAS VENTAS RETENIDO", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, False),
    ("236701", "IVA retenido", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, True),
    ("2368", "IMPUESTO DE INDUSTRIA Y COMERCIO RETENIDO", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, False),
    ("236801", "ICA retenido", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, True),
    ("2370", "RETENCIONES Y APORTES DE NÓMINA", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, False),
    ("237005", "Aportes a EPS", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, True),
    ("237006", "Aportes a fondo de pensiones", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, True),
    ("2380", "ACREEDORES VARIOS", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, False),
    ("238095", "Otros acreedores", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, True),
    # Lo que el cliente paga antes de recibir el producto o el servicio. Es un
    # pasivo hasta que se aplica a su factura.
    ("28", "OTROS PASIVOS", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, False),
    ("2805", "ANTICIPOS Y AVANCES RECIBIDOS", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, False),
    ("280505", "De clientes", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, True),
    ("24", "IMPUESTOS, GRAVÁMENES Y TASAS", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, False),
    ("2408", "IMPUESTO SOBRE LAS VENTAS POR PAGAR", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, False),
    ("240805", "IVA generado", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, True),
    ("240810", "IVA descontable", TipoCuenta.PASIVO, NaturalezaCuenta.DEBITO, True),
    ("240815", "IVA por devoluciones en ventas", TipoCuenta.PASIVO, NaturalezaCuenta.DEBITO, True),
    ("240820", "IVA por devoluciones en compras", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, True),
    # El INC va en la 2495 «Otros»: en el PUC la 2412 es industria y comercio.
    ("2495", "OTROS", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, False),
    ("249505", "Impuesto nacional al consumo", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, True),
    ("2412", "DE INDUSTRIA Y COMERCIO", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, False),
    ("241205", "Impuesto de industria y comercio", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, True),
    ("25", "OBLIGACIONES LABORALES", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, False),
    ("2505", "SALARIOS POR PAGAR", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, False),
    ("250505", "Salarios por pagar", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, True),
    ("2510", "CESANTÍAS CONSOLIDADAS", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, False),
    ("251005", "Cesantías consolidadas", TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO, True),

    # ── 3. PATRIMONIO ──
    ("3", "PATRIMONIO", TipoCuenta.PATRIMONIO, NaturalezaCuenta.CREDITO, False),
    ("31", "CAPITAL SOCIAL", TipoCuenta.PATRIMONIO, NaturalezaCuenta.CREDITO, False),
    ("3105", "CAPITAL SUSCRITO Y PAGADO", TipoCuenta.PATRIMONIO, NaturalezaCuenta.CREDITO, False),
    ("310505", "Capital autorizado", TipoCuenta.PATRIMONIO, NaturalezaCuenta.CREDITO, True),
    ("36", "RESULTADOS DEL EJERCICIO", TipoCuenta.PATRIMONIO, NaturalezaCuenta.CREDITO, False),
    ("3605", "UTILIDAD DEL EJERCICIO", TipoCuenta.PATRIMONIO, NaturalezaCuenta.CREDITO, False),
    ("360505", "Utilidad del ejercicio", TipoCuenta.PATRIMONIO, NaturalezaCuenta.CREDITO, True),
    # El cierre anual lleva la pérdida acá (débito), no a la 360505 en negativo.
    ("3610", "PÉRDIDA DEL EJERCICIO", TipoCuenta.PATRIMONIO, NaturalezaCuenta.DEBITO, False),
    ("361005", "Pérdida del ejercicio", TipoCuenta.PATRIMONIO, NaturalezaCuenta.DEBITO, True),
    ("37", "RESULTADOS DE EJERCICIOS ANTERIORES", TipoCuenta.PATRIMONIO, NaturalezaCuenta.CREDITO, False),
    ("3705", "UTILIDADES ACUMULADAS", TipoCuenta.PATRIMONIO, NaturalezaCuenta.CREDITO, False),
    ("370505", "Utilidades acumuladas", TipoCuenta.PATRIMONIO, NaturalezaCuenta.CREDITO, True),
    ("3710", "PÉRDIDAS ACUMULADAS", TipoCuenta.PATRIMONIO, NaturalezaCuenta.DEBITO, False),
    ("371005", "Pérdidas acumuladas", TipoCuenta.PATRIMONIO, NaturalezaCuenta.DEBITO, True),
    # La contrapartida de la carga de saldos iniciales cuando no cuadra.
    ("370510", "Ajustes por saldos iniciales", TipoCuenta.PATRIMONIO, NaturalezaCuenta.CREDITO, True),

    # ── 4. INGRESOS ──
    ("4", "INGRESOS", TipoCuenta.INGRESO, NaturalezaCuenta.CREDITO, False),
    ("41", "OPERACIONALES", TipoCuenta.INGRESO, NaturalezaCuenta.CREDITO, False),
    ("4135", "COMERCIO AL POR MAYOR Y AL POR MENOR", TipoCuenta.INGRESO, NaturalezaCuenta.CREDITO, False),
    ("413500", "Venta de mercancías", TipoCuenta.INGRESO, NaturalezaCuenta.CREDITO, True),
    ("4155", "ACTIVIDADES DE SERVICIO", TipoCuenta.INGRESO, NaturalezaCuenta.CREDITO, False),
    ("415500", "Servicios prestados", TipoCuenta.INGRESO, NaturalezaCuenta.CREDITO, True),
    ("4175", "TRANSPORTE, ALMACENAMIENTO Y COMUNICACIONES", TipoCuenta.INGRESO, NaturalezaCuenta.CREDITO, False),
    ("417505", "Servicio de transporte", TipoCuenta.INGRESO, NaturalezaCuenta.CREDITO, True),
    ("417510", "Almacenamiento y bodegaje", TipoCuenta.INGRESO, NaturalezaCuenta.CREDITO, True),
    ("42", "NO OPERACIONALES", TipoCuenta.INGRESO, NaturalezaCuenta.CREDITO, False),
    ("4210", "FINANCIEROS", TipoCuenta.INGRESO, NaturalezaCuenta.CREDITO, False),
    ("421005", "Intereses", TipoCuenta.INGRESO, NaturalezaCuenta.CREDITO, True),
    ("4275", "DEVOLUCIONES EN VENTAS", TipoCuenta.INGRESO, NaturalezaCuenta.DEBITO, False),
    ("427500", "Devoluciones en ventas", TipoCuenta.INGRESO, NaturalezaCuenta.DEBITO, True),
    ("4295", "DIVERSOS", TipoCuenta.INGRESO, NaturalezaCuenta.CREDITO, False),
    ("429595", "Sobrantes de inventario", TipoCuenta.INGRESO, NaturalezaCuenta.CREDITO, True),

    # ── 5. GASTOS ──
    ("5", "GASTOS", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, False),
    ("51", "OPERACIONALES DE ADMINISTRACIÓN", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, False),
    ("5105", "GASTOS DE PERSONAL", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, False),
    ("510506", "Sueldos", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, True),
    ("510527", "Aportes a EPS", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, True),
    ("510530", "Aportes a fondo de pensiones", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, True),
    ("5110", "HONORARIOS", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, False),
    ("511010", "Revisoría fiscal", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, True),
    ("511095", "Otros honorarios", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, True),
    ("5120", "ARRENDAMIENTOS", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, False),
    ("512010", "Construcciones y edificaciones", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, True),
    ("5130", "SEGUROS", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, False),
    ("513025", "Cumplimiento", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, True),
    ("5135", "SERVICIOS", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, False),
    ("513525", "Acueducto y alcantarillado", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, True),
    ("513530", "Energía eléctrica", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, True),
    ("513535", "Teléfono e internet", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, True),
    ("513595", "Otros servicios", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, True),
    ("5160", "DEPRECIACIONES", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, False),
    ("516005", "Gasto por depreciación", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, True),
    # Castigo de cartera («Cerrar sin pago» en la factura de venta): el gasto va
    # aquí y el control de lo castigado en 832510 / 860510 (confirmado por
    # contabilidad el 2026-11-15). Se cambia desde las reglas contables.
    ("5199", "PROVISIONES", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, False),
    ("519910", "Deudores (castigo de cartera)", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, True),
    ("53", "NO OPERACIONALES", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, False),
    ("5305", "FINANCIEROS", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, False),
    ("530505", "Gastos bancarios", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, True),
    ("530520", "Intereses", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, True),
    ("5399", "OTROS GASTOS", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, False),
    ("539995", "Gastos diversos", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, True),
    ("5315", "GASTOS EXTRAORDINARIOS", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, False),
    ("531595", "Faltantes y bajas de inventario", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, True),
    # El gasto de las retenciones que la empresa asume en vez de descontarlas.
    ("531520", "Impuestos asumidos", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, True),

    # ── 6. COSTOS ──
    ("6", "COSTOS DE VENTAS", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, False),
    ("61", "COSTO DE VENTAS Y DE PRESTACIÓN DE SERVICIOS", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, False),
    ("6135", "COMERCIO AL POR MAYOR Y AL POR MENOR", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, False),
    ("613500", "Costo de mercancía vendida", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, True),
    ("6175", "TRANSPORTE, ALMACENAMIENTO Y COMUNICACIONES", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, False),
    ("617505", "Costo del servicio de transporte", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, True),
    ("617510", "Combustibles y lubricantes", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, True),
    ("617515", "Peajes", TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO, True),
    # ── 8. CUENTAS DE ORDEN DEUDORAS ──
    # No entran al balance ni a resultados (los informes filtran por tipo): son
    # el control de lo que salió de los libros, p. ej. la cartera castigada,
    # que se sigue cobrando aunque ya no figure como activo.
    ("8", "CUENTAS DE ORDEN DEUDORAS", TipoCuenta.ORDEN, NaturalezaCuenta.DEBITO, False),
    ("83", "DEUDORAS DE CONTROL", TipoCuenta.ORDEN, NaturalezaCuenta.DEBITO, False),
    ("8325", "ACTIVOS CASTIGADOS", TipoCuenta.ORDEN, NaturalezaCuenta.DEBITO, False),
    ("832510", "Activos castigados – Deudores", TipoCuenta.ORDEN, NaturalezaCuenta.DEBITO, True),
    ("86", "DEUDORAS DE CONTROL POR CONTRA (CR)", TipoCuenta.ORDEN, NaturalezaCuenta.CREDITO, False),
    ("8605", "ACTIVOS CASTIGADOS (CR)", TipoCuenta.ORDEN, NaturalezaCuenta.CREDITO, False),
    ("860510", "Activos castigados – Deudores (CR)", TipoCuenta.ORDEN, NaturalezaCuenta.CREDITO, True),
]


# ─── Qué cuenta cumple cada papel ─────────────────────────────────────────────
#
# (evento, papel, código de cuenta, naturaleza[, condición])
#
# Esto es lo que saca los códigos de dentro del código. Cada línea dice: «cuando
# pase ESTO, el papel de cartera lo cumple la cuenta 130505, al débito».

REGLAS: List[tuple] = [
    ("VENTA_FACTURA", "cartera", "130505", "DEBITO"),
    ("VENTA_FACTURA", "ingreso", "413500", "CREDITO"),
    ("VENTA_FACTURA", "iva_generado", "240805", "CREDITO"),
    ("VENTA_FACTURA", "retefuente", "135515", "DEBITO"),
    ("VENTA_FACTURA", "reteica", "135518", "DEBITO"),
    ("VENTA_FACTURA", "reteiva", "135517", "DEBITO"),

    ("VENTA_NOTA_CREDITO", "cartera", "130505", "CREDITO"),
    ("VENTA_NOTA_CREDITO", "ingreso", "427500", "DEBITO"),
    ("VENTA_NOTA_CREDITO", "iva_generado", "240805", "DEBITO"),

    ("VENTA_NOTA_DEBITO", "cartera", "130505", "DEBITO"),
    ("VENTA_NOTA_DEBITO", "ingreso", "413500", "CREDITO"),
    ("VENTA_NOTA_DEBITO", "iva_generado", "240805", "CREDITO"),

    ("CASTIGO_CARTERA", "gasto_castigo", "519910", "DEBITO"),
    ("CASTIGO_CARTERA", "cartera", "130505", "CREDITO"),
    ("CASTIGO_CARTERA", "control_castigo", "832510", "DEBITO"),
    ("CASTIGO_CARTERA", "contra_castigo", "860510", "CREDITO"),

    ("COMPRA_FACTURA", "proveedor", "220505", "CREDITO"),
    ("COMPRA_FACTURA", "gasto", "539995", "DEBITO"),
    ("COMPRA_FACTURA", "inventario", "143505", "DEBITO"),
    # Cada concepto de compra a su cuenta. La regla específica de la condición
    # manda sobre la general de arriba, así que agregar un concepto nuevo es
    # agregar una línea acá y no tocar el código que factura.
    ("COMPRA_FACTURA", "gasto", "617510", "DEBITO", "COMBUSTIBLE"),
    ("COMPRA_FACTURA", "gasto", "617515", "DEBITO", "PEAJES"),
    ("COMPRA_FACTURA", "gasto", "512010", "DEBITO", "ARRENDAMIENTO"),
    ("COMPRA_FACTURA", "gasto", "513025", "DEBITO", "SEGUROS"),
    ("COMPRA_FACTURA", "gasto", "513530", "DEBITO", "SERVICIOS_PUBLICOS"),
    ("COMPRA_FACTURA", "gasto", "511095", "DEBITO", "HONORARIOS"),
    ("COMPRA_FACTURA", "gasto", "513595", "DEBITO", "VIGILANCIA"),

    ("COMPRA_FACTURA", "iva_descontable", "240810", "DEBITO"),
    ("COMPRA_FACTURA", "retefuente", "236540", "CREDITO"),
    ("COMPRA_FACTURA", "reteica", "236801", "CREDITO"),
    ("COMPRA_FACTURA", "reteiva", "236701", "CREDITO"),

    ("RECAUDO_CLIENTE", "banco", "111005", "DEBITO"),
    ("RECAUDO_CLIENTE", "caja", "110505", "DEBITO"),
    ("RECAUDO_CLIENTE", "cartera", "130505", "CREDITO"),
    ("RECAUDO_CLIENTE", "retefuente", "135515", "DEBITO"),
    ("RECAUDO_CLIENTE", "reteiva", "135517", "DEBITO"),
    ("RECAUDO_CLIENTE", "reteica", "135518", "DEBITO"),
    ("RECAUDO_CLIENTE", "descuento", "539995", "DEBITO"),

    ("ANTICIPO_CLIENTE", "banco", "111005", "DEBITO"),
    ("ANTICIPO_CLIENTE", "caja", "110505", "DEBITO"),
    ("ANTICIPO_CLIENTE", "retefuente", "135515", "DEBITO"),
    ("ANTICIPO_CLIENTE", "reteiva", "135517", "DEBITO"),
    ("ANTICIPO_CLIENTE", "reteica", "135518", "DEBITO"),
    ("ANTICIPO_CLIENTE", "anticipo", "280505", "CREDITO"),

    ("OTRO_INGRESO", "banco", "111005", "DEBITO"),
    ("OTRO_INGRESO", "caja", "110505", "DEBITO"),
    ("OTRO_INGRESO", "retefuente", "135515", "DEBITO"),
    ("OTRO_INGRESO", "reteiva", "135517", "DEBITO"),
    ("OTRO_INGRESO", "reteica", "135518", "DEBITO"),

    ("APLICACION_ANTICIPO", "anticipo", "280505", "DEBITO"),
    ("APLICACION_ANTICIPO", "cartera", "130505", "CREDITO"),

    ("PAGO_PROVEEDOR", "proveedor", "220505", "DEBITO"),
    ("PAGO_PROVEEDOR", "banco", "111005", "CREDITO"),
    ("PAGO_PROVEEDOR", "caja", "110505", "CREDITO"),
    ("PAGO_PROVEEDOR", "descuento", "421005", "CREDITO"),
    # Las retenciones con su concepto van a la cuenta practicada de la
    # retención; estas generales son el respaldo cuando no la tiene.
    ("PAGO_PROVEEDOR", "retefuente", "236540", "CREDITO"),
    ("PAGO_PROVEEDOR", "reteica", "236801", "CREDITO"),
    ("PAGO_PROVEEDOR", "reteiva", "236701", "CREDITO"),
    ("PAGO_PROVEEDOR", "retencion_asumida", "531520", "DEBITO"),
    ("COMPRA_FACTURA", "retencion_asumida", "531520", "DEBITO"),

    # Gastos · Pagos. Las retenciones con concepto van a la cuenta practicada
    # de su retención; estas generales son el respaldo. La `contrapartida` de
    # OTRO_EGRESO no tiene regla: siempre llega con la cuenta que eligió el
    # usuario.
    ("ANTICIPO_PROVEEDOR", "anticipo", "133005", "DEBITO"),
    ("ANTICIPO_PROVEEDOR", "banco", "111005", "CREDITO"),
    ("ANTICIPO_PROVEEDOR", "caja", "110505", "CREDITO"),
    ("ANTICIPO_PROVEEDOR", "retefuente", "236540", "CREDITO"),
    ("ANTICIPO_PROVEEDOR", "reteiva", "236701", "CREDITO"),
    ("ANTICIPO_PROVEEDOR", "reteica", "236801", "CREDITO"),
    ("ANTICIPO_PROVEEDOR", "retencion_asumida", "531520", "DEBITO"),

    ("OTRO_EGRESO", "iva_descontable", "240810", "DEBITO"),
    ("OTRO_EGRESO", "banco", "111005", "CREDITO"),
    ("OTRO_EGRESO", "caja", "110505", "CREDITO"),
    ("OTRO_EGRESO", "retefuente", "236540", "CREDITO"),
    ("OTRO_EGRESO", "reteiva", "236701", "CREDITO"),
    ("OTRO_EGRESO", "reteica", "236801", "CREDITO"),
    ("OTRO_EGRESO", "retencion_asumida", "531520", "DEBITO"),

    ("APLICACION_ANTICIPO_PROVEEDOR", "proveedor", "220505", "DEBITO"),
    ("APLICACION_ANTICIPO_PROVEEDOR", "anticipo", "133005", "CREDITO"),

    # Gastos · Facturas de compra: la nota débito y el documento soporte son
    # una compra más; la nota crédito y la nota de ajuste, su contrario. El IVA
    # de una devolución va a «IVA por devoluciones en compras».
    *[(ev, papel, cta, nat) for ev in ("COMPRA_NOTA_DEBITO", "COMPRA_DOCUMENTO_SOPORTE")
      for papel, cta, nat in (
          ("proveedor", "220505", "CREDITO"), ("gasto", "539995", "DEBITO"),
          ("inventario", "143505", "DEBITO"), ("iva_descontable", "240810", "DEBITO"),
          ("retefuente", "236540", "CREDITO"), ("reteica", "236801", "CREDITO"),
          ("reteiva", "236701", "CREDITO"), ("retencion_asumida", "531520", "DEBITO"),
          ("por_facturar", "220510", "DEBITO"))],
    *[(ev, papel, cta, nat) for ev in ("COMPRA_NOTA_CREDITO", "COMPRA_NOTA_AJUSTE_DS")
      for papel, cta, nat in (
          ("proveedor", "220505", "DEBITO"), ("anticipo", "133005", "DEBITO"),
          ("gasto", "539995", "CREDITO"),
          ("inventario", "143505", "CREDITO"), ("iva_descontable", "240820", "CREDITO"),
          ("retefuente", "236540", "DEBITO"), ("reteica", "236801", "DEBITO"),
          ("reteiva", "236701", "DEBITO"), ("retencion_asumida", "531520", "CREDITO"),
          ("por_facturar", "220510", "CREDITO"))],

    ("INVENTARIO_SALIDA", "costo_venta", "613500", "DEBITO"),
    ("INVENTARIO_SALIDA", "inventario", "143505", "CREDITO"),
    ("INVENTARIO_ENTRADA", "inventario", "143505", "DEBITO"),
    ("INVENTARIO_ENTRADA", "proveedor", "220505", "CREDITO"),
    ("INVENTARIO_ENTRADA", "gasto", "539995", "CREDITO"),
    # Cruce de tres vías: la recepción acredita «por facturar» y la factura del
    # proveedor ligada a esa recepción lo debita, en vez de cargar a gasto.
    ("INVENTARIO_ENTRADA", "por_facturar", "220510", "CREDITO"),
    ("COMPRA_FACTURA", "por_facturar", "220510", "DEBITO"),
    ("INVENTARIO_DEVOLUCION", "inventario", "143505", "DEBITO"),
    ("INVENTARIO_DEVOLUCION", "costo_venta", "613500", "CREDITO"),
    ("INVENTARIO_MERMA", "merma", "531595", "DEBITO"),
    ("INVENTARIO_MERMA", "inventario", "143505", "CREDITO"),
    ("INVENTARIO_SOBRANTE", "inventario", "143505", "DEBITO"),
    ("INVENTARIO_SOBRANTE", "sobrante", "429595", "CREDITO"),

    ("NOMINA_LIQUIDACION", "gasto_nomina", "510506", "DEBITO"),
    ("NOMINA_LIQUIDACION", "salud", "237005", "CREDITO"),
    ("NOMINA_LIQUIDACION", "pension", "237006", "CREDITO"),
    ("NOMINA_LIQUIDACION", "retefuente", "236540", "CREDITO"),
    ("NOMINA_LIQUIDACION", "neto_pagar", "250505", "CREDITO"),
    ("NOMINA_LIQUIDACION", "prestaciones", "251005", "CREDITO"),
    ("NOMINA_LIQUIDACION", "parafiscales", "238095", "CREDITO"),

    ("ACTIVO_DEPRECIACION", "gasto_depreciacion", "516005", "DEBITO"),
    ("ACTIVO_DEPRECIACION", "depreciacion_acumulada", "159205", "CREDITO"),

    # El transporte es la operación de esta plataforma, así que lleva sus propias
    # cuentas de ingreso y costo en vez de mezclarse con el comercio.
    ("SERVICIO_EJECUTADO", "cartera", "130505", "DEBITO"),
    ("SERVICIO_EJECUTADO", "ingreso", "417505", "CREDITO"),
    ("SERVICIO_EJECUTADO", "iva_generado", "240805", "CREDITO"),
    ("SERVICIO_EJECUTADO", "costo", "617505", "DEBITO"),
    # El costo del servicio se acumula contra cuentas por pagar: la factura del
    # combustible o del conductor llega después de prestarlo, y el gasto es del
    # mes en que se prestó, no del mes en que llega el papel.
    ("SERVICIO_EJECUTADO", "costo_por_pagar", "233595", "CREDITO"),

    ("POS_VENTA", "caja", "110505", "DEBITO"),
    ("POS_VENTA", "banco", "111005", "DEBITO"),
    ("POS_VENTA", "ingreso", "413500", "CREDITO"),
    ("POS_VENTA", "iva_generado", "240805", "CREDITO"),
    ("POS_VENTA", "costo_venta", "613500", "DEBITO"),
    ("POS_VENTA", "inventario", "143505", "CREDITO"),
    ("POS_DEVOLUCION", "caja", "110505", "CREDITO"),
    ("POS_DEVOLUCION", "banco", "111005", "CREDITO"),
    ("POS_DEVOLUCION", "devolucion", "427500", "DEBITO"),
    ("POS_DEVOLUCION", "iva_generado", "240805", "DEBITO"),
    ("POS_DEVOLUCION", "costo_venta", "613500", "CREDITO"),
    ("POS_DEVOLUCION", "inventario", "143505", "DEBITO"),
    # La diferencia de una carga de saldos iniciales descuadrada.
    ("SALDOS_INICIALES", "ajuste_saldos_iniciales", "370510", "CREDITO"),

    # Cierre anual: las cuentas de resultado se cancelan con cuenta explícita;
    # la diferencia va a la utilidad (crédito) o a la pérdida (débito) del
    # ejercicio. El traslado las pasa a resultados de ejercicios anteriores.
    ("CIERRE_ANUAL", "utilidad_ejercicio", "360505", "CREDITO"),
    ("CIERRE_ANUAL", "perdida_ejercicio", "361005", "DEBITO"),
    ("TRASLADO_RESULTADO", "utilidad_ejercicio", "360505", "DEBITO"),
    ("TRASLADO_RESULTADO", "utilidades_acumuladas", "370505", "CREDITO"),
    ("TRASLADO_RESULTADO", "perdidas_acumuladas", "371005", "DEBITO"),
    ("TRASLADO_RESULTADO", "perdida_ejercicio", "361005", "CREDITO"),
]


# ─── Reglas tributarias ───────────────────────────────────────────────────────
#
# (impuesto, concepto, tarifa, base mínima en UVT, papel, cuenta,
#  excluye autorretenedor)
#
# Las tarifas son las de uso corriente en Colombia y son EDITABLES: cuando
# cambien se agrega una regla nueva con su vigencia, no se edita esta. La base
# mínima va en UVT porque así la fija la norma; el motor la convierte a pesos con
# la UVT del año del documento.

#
# Las reglas de IVA se quedan acá solo para el simulador (`liquidar_documento`):
# el IVA que grava una línea sale del catálogo de impuestos (IMPUESTOS_CATALOGO).
#
# Las retenciones son las 13 precargadas de Alegra (mapeo-alegra.md §8), con
# cuenta practicada (2365/2367/2368), soportada (1355) y de gasto asumido
# (531520). Las 7 que ya traía la semilla conservan su tarifa y su base; las
# nuevas van con base 0. Todas dicen que hay que verificarlas: la DIAN cambia
# tarifas y bases, y la semilla no afirma cuáles rigen.

NOTA_VERIFICAR = "Verificar base y tarifa contra la norma vigente."

# (impuesto, concepto, tarifa, base mínima en UVT, papel, cuenta practicada,
#  cuenta soportada, excluye autorretenedor)
IMPUESTOS: List[Tuple[str, str, str, str, str, str, Optional[str], bool]] = [
    ("IVA", "General 19%", "19.0", "0", "iva_generado", "240805", None, False),
    ("IVA", "Reducida 5%", "5.0", "0", "iva_generado", "240805", None, False),
    ("IVA", "Excluido", "0.0", "0", "iva_generado", "240805", None, False),

    ("RETEFUENTE", "Compras generales", "2.5", "27", "retefuente", "236540", "135515", True),
    ("RETEFUENTE", "Compras, no declarante", "3.5", "0", "retefuente", "236540", "135515", True),
    ("RETEFUENTE", "Servicios generales", "4.0", "4", "retefuente", "236525", "135515", True),
    ("RETEFUENTE", "Servicios en general, no declarante", "6.0", "0", "retefuente", "236525", "135515", True),
    ("RETEFUENTE", "Honorarios", "11.0", "0", "retefuente", "236515", "135515", True),
    ("RETEFUENTE", "Honorarios y comisiones, persona natural", "10.0", "0", "retefuente", "236515", "135515", True),
    ("RETEFUENTE", "Arrendamientos", "3.5", "27", "retefuente", "236530", "135515", True),
    ("RETEFUENTE", "Arrendamiento de bienes muebles", "4.0", "0", "retefuente", "236530", "135515", True),
    ("RETEFUENTE", "Servicios de aseo y vigilancia", "2.0", "0", "retefuente", "236525", "135515", True),
    ("RETEFUENTE", "Hoteles y restaurantes", "3.5", "0", "retefuente", "236525", "135515", True),
    ("RETEFUENTE", "Transporte de carga", "1.0", "4", "retefuente", "236525", "135515", True),

    ("RETEIVA", "General", "15.0", "0", "reteiva", "236701", "135517", True),
    ("RETEICA", "General", "0.414", "0", "reteica", "236801", "135518", True),
]
CUENTA_ASUMIDA = "531520"

# El catálogo de impuestos que gravan las líneas.
# (código, nombre, tipo, tarifa, descontable, código DIAN,
#  cuenta ventas, compras, devoluciones en ventas, devoluciones en compras)
IMPUESTOS_CATALOGO: List[tuple] = [
    ("IVA19", "IVA 19 %", "IVA", "19", True, "01", "240805", "240810", "240815", "240820"),
    ("IVA5", "IVA 5 %", "IVA", "5", True, "01", "240805", "240810", "240815", "240820"),
    ("IVAEXE", "IVA exento", "IVA", "0", True, "01", "240805", "240810", "240815", "240820"),
    ("IVAEXC", "IVA excluido", "IVA", "0", True, None, "240805", "240810", "240815", "240820"),
    # El INC no es descontable: en una compra va al costo o al gasto.
    ("INC8", "INC 8 %", "INC", "8", False, "04", "249505", "249505", "249505", "249505"),
]

# La corrección de la 2365 en empresas sembradas antes: (código, nombre que le
# puso la semilla vieja, nombre correcto). Y a qué cuenta pasa cada retención que
# apuntaba a la cuenta vieja: {concepto: (código viejo, código nuevo)}.
CORRECCION_2365 = (("236525", "Honorarios", "Servicios"),
                   ("236530", "Servicios", "Arrendamientos"))
REAPUNTE_2365 = {
    "Honorarios": ("236525", "236515"),
    "Servicios generales": ("236530", "236525"),
    "Transporte de carga": ("236530", "236525"),
    "Arrendamientos": ("236540", "236530"),
}


# ─── La siembra ───────────────────────────────────────────────────────────────

# ─── Cuentas que exigen tercero ───────────────────────────────────────────────
#
# Cartera, anticipos, retenciones, proveedores, costos por pagar, impuestos y
# anticipos recibidos: ahí cada saldo es de alguien, y sin ese alguien no hay
# exógena, certificados ni auxiliar por tercero. Va por prefijo y alcanza a
# todas las subcuentas.
#
# La 220510 «Recibidos por facturar» queda fuera a propósito: es transitoria
# —la salda la factura del proveedor— y la recepción de bodega sin orden de
# compra no sabe todavía quién es el proveedor.
PREFIJOS_EXIGE_TERCERO = ("1305", "1330", "1355", "2205", "2335", "2365",
                          "2367", "2368", "2408", "2805")
EXCEPCIONES_EXIGE_TERCERO = ("220510",)


def exige_tercero_por_codigo(codigo: str) -> bool:
    return (codigo.startswith(PREFIJOS_EXIGE_TERCERO)
            and not codigo.startswith(EXCEPCIONES_EXIGE_TERCERO))


async def marcar_exige_tercero(db: AsyncSession, empresa_id: int) -> int:
    """Marca, una sola vez por empresa, las cuentas que exigen tercero.

    Una sola vez: si después el contador desmarca una, la siguiente siembra no
    la vuelve a marcar. La constancia de que ya se hizo es su propia entrada de
    auditoría, que además dice qué cuentas se marcaron.
    """
    from app.core import erp_motor
    from app.infrastructure.models.erp import ERPAuditoria

    hecha = (await db.execute(select(ERPAuditoria.id).where(
        ERPAuditoria.empresa_id == empresa_id, ERPAuditoria.entidad == "empresa",
        ERPAuditoria.entidad_id == empresa_id,
        ERPAuditoria.accion == "MARCA_EXIGE_TERCERO").limit(1))).first()
    if hecha:
        return 0
    cuentas = (await db.execute(select(ERPPlanCuenta).where(
        ERPPlanCuenta.empresa_id == empresa_id))).scalars().all()
    marcadas = [c for c in cuentas
                if exige_tercero_por_codigo(c.codigo) and not c.exige_tercero]
    for c in marcadas:
        c.exige_tercero = True
    await erp_motor.auditar(
        db, empresa_id=empresa_id, entidad="empresa", entidad_id=empresa_id,
        accion="MARCA_EXIGE_TERCERO", usuario="sistema (siembra)",
        despues={"cuentas": sorted(c.codigo for c in marcadas)})
    return len(marcadas)


async def sembrar_empresa(db: AsyncSession, empresa_id: int,
                         nivel: str = "operativo") -> Dict[str, int]:
    """Deja una empresa lista para contabilizar.

    Es idempotente: se puede llamar sobre una empresa que ya tiene cuentas y no
    duplica ni pisa lo que alguien haya cambiado. Eso importa porque se llama al
    arrancar y porque el administrador puede querer completar el plan de una
    empresa vieja sin perder sus ajustes.

    `nivel`: «operativo» siembra las subcuentas con que se opera; «completo»
    agrega además clases, grupos y cuentas de 4 dígitos del PUC (Decreto 2650),
    como agrupadoras: la empresa abre debajo las subcuentas que necesite.
    """
    if nivel not in ("operativo", "completo"):
        raise ValueError(f"Nivel de siembra desconocido: {nivel}")
    cuentas: Dict[str, ERPPlanCuenta] = {
        c.codigo: c for c in (await db.execute(select(ERPPlanCuenta).where(
            ERPPlanCuenta.empresa_id == empresa_id))).scalars().all()
    }

    plan = list(PUC)
    if nivel == "completo":
        operativos = {f[0] for f in plan}
        plan += [(c, n, t, nat, False) for c, n, t, nat in erp_catalogo.leer_puc()
                 if c not in operativos]
    # Por largo de código: cada padre se crea antes que sus hijos.
    plan.sort(key=lambda f: (len(f[0]), f[0]))

    nuevas = 0
    for codigo, nombre, tipo, naturaleza, mueve in plan:
        if codigo in cuentas:
            continue
        # El padre es el prefijo existente más largo. La jerarquía sale de la
        # propia codificación del PUC, así que no hay que declararla aparte ni
        # puede quedar inconsistente con los códigos.
        codigo_padre = erp_catalogo.padre_por_prefijo(codigo, cuentas)
        padre = cuentas[codigo_padre] if codigo_padre else None

        cuenta = ERPPlanCuenta(
            empresa_id=empresa_id, codigo=codigo, nombre=nombre, tipo=tipo,
            naturaleza=naturaleza, nivel=len(codigo),
            cuenta_padre_id=padre.id if padre else None,
            es_auxiliar=mueve, acepta_movimientos=mueve, norma="NIIF",
            exige_tercero=exige_tercero_por_codigo(codigo))
        db.add(cuenta)
        await db.flush()
        cuentas[codigo] = cuenta
        nuevas += 1

    # Padres que ahora pueden ser más precisos: la 370505 nació huérfana porque
    # la semilla no traía la 3705, y la 4210 colgaba de la clase 4 porque no
    # traía el grupo 42. Se apunta al prefijo existente más largo cuando el padre
    # falta o es un prefijo más corto; un padre que no es prefijo del código lo
    # puso alguien a propósito y no se toca.
    por_id = {c.id: c for c in cuentas.values()}
    for codigo, cuenta in cuentas.items():
        if len(codigo) <= 1:
            continue
        codigo_padre = erp_catalogo.padre_por_prefijo(codigo, cuentas)
        if not codigo_padre:
            continue
        actual = por_id.get(cuenta.cuenta_padre_id)
        if actual is None or (codigo.startswith(actual.codigo)
                              and len(actual.codigo) < len(codigo_padre)):
            cuenta.cuenta_padre_id = cuentas[codigo_padre].id

    # ── Reglas contables ──
    existentes = {
        (r.evento, r.papel, r.condicion)
        for r in (await db.execute(select(ERPReglaContable).where(
            ERPReglaContable.empresa_id == empresa_id))).scalars().all()
    }
    reglas = 0
    for fila in REGLAS:
        evento, papel, codigo, naturaleza = fila[:4]
        # La quinta posición, si viene, es la condición: la regla específica
        # manda sobre la general del mismo papel.
        condicion = fila[4] if len(fila) > 4 else ""
        if (evento, papel, condicion) in existentes:
            continue
        cuenta = cuentas.get(codigo)
        if cuenta is None:
            continue
        db.add(ERPReglaContable(
            empresa_id=empresa_id, evento=evento, papel=papel,
            condicion=condicion, cuenta_id=cuenta.id, naturaleza=naturaleza,
            descripcion=f"{papel} de {evento}"
                        + (f" · {condicion}" if condicion else ""),
            activa=True))
        reglas += 1

    # ── Lo tributario ──
    revisar = await _corregir_2365(db, empresa_id, cuentas)
    impuestos = await _sembrar_retenciones(db, empresa_id, cuentas)
    catalogo = await _sembrar_catalogo_impuestos(db, empresa_id, cuentas)
    from app.core import erp_tipos_comprobante
    tipos = await erp_tipos_comprobante.sembrar(db, empresa_id)
    from app.core import erp_reportes
    flujo = await erp_reportes.sembrar_flujo(db, empresa_id)

    await db.flush()
    marcadas = await marcar_exige_tercero(db, empresa_id)
    # El tercero de los documentos sin cliente identificado.
    from app.core import erp_motor
    await erp_motor.tercero_generico(db, empresa_id)

    return {"cuentas": nuevas, "reglas": reglas, "impuestos": impuestos,
            "catalogo_impuestos": catalogo, "exige_tercero": marcadas,
            "tipos_comprobante": tipos, "flujo_conceptos": flujo,
            # Cuentas 2365 con el nombre viejo de la semilla que no se
            # renombraron porque ya tienen movimientos: las decide el contador.
            "revisar_2365": revisar}


def _id(cuentas: Dict[str, ERPPlanCuenta], codigo: Optional[str]) -> Optional[int]:
    c = cuentas.get(codigo) if codigo else None
    return c.id if c else None


async def _corregir_2365(db: AsyncSession, empresa_id: int,
                         cuentas: Dict[str, ERPPlanCuenta]) -> List[str]:
    """Renombra la 236525 y la 236530 de las empresas sembradas con los nombres
    viejos, si no tienen movimientos, y reapunta las retenciones de la semilla
    a la cuenta correcta.

    Las dos van juntas: si una tiene movimientos no se renombra ninguna, porque
    renombrar solo la 236530 dejaría «Servicios generales» apuntando a una
    cuenta que ya se llama «Arrendamientos». Las que conservan el nombre viejo
    se devuelven para que el contador decida."""
    viejas = [(cuentas[codigo], nuevo) for codigo, viejo, nuevo in CORRECCION_2365
              if codigo in cuentas and cuentas[codigo].nombre == viejo]
    revisar: List[str] = []
    for c, _ in viejas:
        if await erp_catalogo.tiene_movimientos(db, c.id):
            revisar.append(c.codigo)
    if revisar:
        # Ni nombres ni retenciones: mover las nuevas a la 236515 partiría el
        # saldo de honorarios en dos cuentas. Lo decide el contador.
        return [c.codigo for c, _ in viejas]
    for c, nuevo in viejas:
        c.nombre = nuevo
    correctas = {codigo for codigo, _, nuevo in CORRECCION_2365
                 if cuentas.get(codigo) is not None and cuentas[codigo].nombre == nuevo}
    correctas |= {c for c in ("236515", "236540") if c in cuentas}
    for r in (await db.execute(select(ERPReglaImpuesto).where(
            ERPReglaImpuesto.empresa_id == empresa_id,
            ERPReglaImpuesto.impuesto == "RETEFUENTE",
            ERPReglaImpuesto.concepto.in_(tuple(REAPUNTE_2365))))).scalars():
        viejo, nuevo = REAPUNTE_2365[r.concepto]
        if viejo not in cuentas or nuevo not in correctas:
            continue
        if (r.cuenta_practicada_id or r.cuenta_id) == cuentas[viejo].id:
            r.cuenta_practicada_id = cuentas[nuevo].id
    return revisar


async def _sembrar_retenciones(db: AsyncSession, empresa_id: int,
                               cuentas: Dict[str, ERPPlanCuenta]) -> int:
    """Las reglas tributarias que falten, por (impuesto, concepto). A las que ya
    existen solo se les llenan las cuentas vacías: su tarifa, su base y su
    vigencia las pudo haber cambiado el contador."""
    existentes: Dict[tuple, list] = {}
    for r in (await db.execute(select(ERPReglaImpuesto).where(
            ERPReglaImpuesto.empresa_id == empresa_id))).scalars().all():
        existentes.setdefault((r.impuesto, r.concepto), []).append(r)
    # Desde el 1 de enero del año en curso: fechar la vigencia más atrás
    # afirmaría que estas tarifas ya regían entonces, y eso no lo sabemos.
    desde = date(date.today().year, 1, 1)
    asumida = _id(cuentas, CUENTA_ASUMIDA)
    nuevas = 0
    for imp, concepto, tarifa, uvt, papel, practicada, soportada, excluye in IMPUESTOS:
        es_retencion = imp.startswith("RETE")
        vigencias = existentes.get((imp, concepto), [])
        if not vigencias:
            r = ERPReglaImpuesto(
                empresa_id=empresa_id, impuesto=imp, concepto=concepto,
                tarifa=tarifa, base_minima_uvt=uvt, base_minima_pesos=0,
                vigente_desde=desde, vigente_hasta=None, papel=papel,
                cuenta_id=_id(cuentas, practicada) if not es_retencion else None,
                por_mil=imp == "RETEICA",
                excluye_autorretenedor=excluye, activa=True,
                descripcion=f"{imp} · {concepto}. {NOTA_VERIFICAR}" if es_retencion
                            else f"{imp} · {concepto}")
            db.add(r)
            vigencias = [r]
            nuevas += 1
        if es_retencion:
            # Se llenan TODAS las vigencias del concepto, no solo la última.
            for regla in vigencias:
                regla.cuenta_practicada_id = (regla.cuenta_practicada_id or regla.cuenta_id
                                              or _id(cuentas, practicada))
                regla.cuenta_soportada_id = regla.cuenta_soportada_id or _id(cuentas, soportada)
                regla.cuenta_asumida_id = regla.cuenta_asumida_id or asumida
    return nuevas


async def _sembrar_catalogo_impuestos(db: AsyncSession, empresa_id: int,
                                      cuentas: Dict[str, ERPPlanCuenta]) -> int:
    """El catálogo de impuestos de la empresa: crea los que falten por código y
    a los que existen solo les llena las cuentas vacías."""
    from app.infrastructure.models.erp import ERPTipoImpuesto, TipoImpuestoEnum

    existentes = {t.codigo: t for t in (await db.execute(select(ERPTipoImpuesto).where(
        ERPTipoImpuesto.empresa_id == empresa_id))).scalars().all()}
    nuevos = 0
    for (codigo, nombre, tipo, tarifa, descontable, dian,
         ventas, compras, dev_ventas, dev_compras) in IMPUESTOS_CATALOGO:
        t = existentes.get(codigo)
        if t is None:
            t = ERPTipoImpuesto(
                empresa_id=empresa_id, codigo=codigo, nombre=nombre,
                tipo=TipoImpuestoEnum.IVA if tipo == "IVA" else TipoImpuestoEnum.OTRO,
                tipo_texto=tipo, porcentaje=tarifa, descontable=descontable,
                codigo_dian=dian, activo=True)
            db.add(t)
            nuevos += 1
        t.cuenta_ventas_id = t.cuenta_ventas_id or _id(cuentas, ventas)
        t.cuenta_compras_id = t.cuenta_compras_id or _id(cuentas, compras)
        t.cuenta_dev_ventas_id = t.cuenta_dev_ventas_id or _id(cuentas, dev_ventas)
        t.cuenta_dev_compras_id = t.cuenta_dev_compras_id or _id(cuentas, dev_compras)
    return nuevos


async def sembrar_parametros(db: AsyncSession) -> int:
    """Los valores fiscales que se conocen con certeza.

    Solo se siembra lo que se sabe. Un año sin UVT cargada hace que las bases
    mínimas en UVT no filtren —lo cual se nota y se corrige—; una UVT inventada
    desplaza en silencio todas las retenciones que dependen de ella, y nadie
    revisa un campo que ya aparece lleno.
    """
    conocidos: List[Tuple[int, str, str, str]] = [
        (2024, "UVT", "47065", "DIAN · Resolución 187 de 2023"),
        (2025, "UVT", "49799", "DIAN · Resolución 193 de 2024"),
        (2024, "SMMLV", "1300000", "Decreto 2292 de 2023"),
        (2025, "SMMLV", "1423500", "Decreto 1572 de 2024"),
    ]
    puestos = 0
    for anio, clave, valor, fuente in conocidos:
        ya = (await db.execute(select(ERPParametroFiscal.id).where(
            ERPParametroFiscal.anio == anio,
            ERPParametroFiscal.clave == clave))).first()
        if ya:
            continue
        db.add(ERPParametroFiscal(anio=anio, clave=clave, valor=valor,
                                  fuente=fuente,
                                  descripcion=f"{clave} {anio}"))
        puestos += 1
    return puestos
