"""El archivo del PUC y la deducción de tipo, naturaleza y padre por código."""
from collections import Counter

from app.core import erp_catalogo
from app.infrastructure.models.erp import NaturalezaCuenta, TipoCuenta


def test_puc_sin_repetidos_y_con_padre_en_el_archivo():
    filas = erp_catalogo.leer_puc()
    codigos = [f[0] for f in filas]
    repetidos = [c for c, n in Counter(codigos).items() if n > 1]
    assert repetidos == []
    conjunto = set(codigos)
    huerfanos = [c for c in codigos if len(c) > 1
                 and erp_catalogo.padre_requerido(c, conjunto) is None]
    assert huerfanos == []
    assert {"1", "2", "3", "4", "5", "6", "7", "8", "9"} <= conjunto
    assert "1435" in conjunto and "1120" in conjunto


def test_naturaleza_por_clase_y_cuentas_correctoras():
    por_codigo = {c: (t, n) for c, _, t, n in erp_catalogo.leer_puc()}
    assert por_codigo["1105"] == (TipoCuenta.ACTIVO, NaturalezaCuenta.DEBITO)
    assert por_codigo["2205"] == (TipoCuenta.PASIVO, NaturalezaCuenta.CREDITO)
    assert por_codigo["6135"] == (TipoCuenta.EGRESO, NaturalezaCuenta.DEBITO)
    # Correctoras marcadas en el archivo: invierten la naturaleza de su clase.
    assert por_codigo["1592"][1] == NaturalezaCuenta.CREDITO
    assert por_codigo["4175"][1] == NaturalezaCuenta.DEBITO
    assert por_codigo["6225"][1] == NaturalezaCuenta.CREDITO
    # Orden por contra: la naturaleza la da el grupo.
    assert por_codigo["86"] == (TipoCuenta.ORDEN, NaturalezaCuenta.CREDITO)
    assert por_codigo["94"] == (TipoCuenta.ORDEN, NaturalezaCuenta.DEBITO)


def test_padre_requerido_no_salta_niveles():
    existentes = {"4", "41", "4135", "413595"}
    assert erp_catalogo.padre_requerido("41359505", existentes) == "413595"
    assert erp_catalogo.padre_requerido("41359505", {"4", "41"}) is None
    assert erp_catalogo.padre_requerido("41", existentes) == "4"
    assert erp_catalogo.padre_por_prefijo("41359505", {"4", "41"}) == "41"


def test_semilla_operativa_no_salta_niveles():
    """Cada cuenta de la semilla tiene su padre a lo sumo dos dígitos arriba."""
    from app.core import erp_semilla
    cods = {f[0] for f in erp_semilla.PUC}
    assert [c for c in sorted(cods) if len(c) > 1
            and erp_catalogo.padre_requerido(c, cods) is None] == []
