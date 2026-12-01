"""
Informes PDF de lubricación: lo que se redacta y que los dos documentos se generan.
"""
from datetime import datetime

from app.core import informe_lubricacion_pdf as ilp
from app.core.pdf_marca import Encabezado

HOY = datetime(2026, 11, 10, 9, 0)
ENC = Encabezado(empresa="Transportes Prueba", periodo="Último año", generado_por="Prueba", generado_en=HOY)


def test_resumen_sin_muestras_lo_dice():
    assert "no se registraron muestras" in ilp.resumen_ejecutivo({"total_muestras": 0})[0]


def test_resumen_empieza_por_lo_critico_y_avisa_la_cobertura_baja():
    frases = ilp.resumen_ejecutivo({
        "total_muestras": 200, "criticas": 10, "equipos_criticos": 4, "cobertura_pct": 40.0,
        "sin_historico": 30, "vencidos": 5, "proximos": 2,
        "parametros": [{"etiqueta": "Hierro (Fe)", "cantidad": 12, "origen": "Camisas, anillos"}],
        "drenajes": [{"etiqueta": "Calendario", "cantidad": 8, "evitable": True},
                     {"etiqueta": "Condición", "cantidad": 2, "evitable": False}],
        "acierto_pct": None, "confirmados": 0, "desmentidos": 0,
    })
    assert frases[0].startswith("10 de 200 muestras (5,0 %)") and "4 equipo(s)" in frases[0]
    assert any("Hierro (Fe) (camisas, anillos)" in f for f in frases)
    assert any("40,0 %" in f and "30 nunca" in f for f in frases)
    assert any(f.startswith("5 compartimento(s)") for f in frases)
    assert any("8 de 10 cambios" in f for f in frases)
    assert any("Ningún diagnóstico se ha verificado" in f for f in frases)


def test_resumen_con_buena_cobertura_no_la_menciona():
    frases = ilp.resumen_ejecutivo({"total_muestras": 50, "criticas": 0, "cobertura_pct": 95.0,
                                    "acierto_pct": 80, "confirmados": 4, "desmentidos": 1})
    assert not any("compartimentos tiene muestra" in f for f in frases)
    assert any("el 80 % se confirmó" in f for f in frases)


def test_agrupar_por_hallazgo_prefiere_la_accion_del_asesor():
    filas = [
        {"patron": "Refrigerante", "placa": "A", "accion_sugerida": "Norma", "accion_de_persona": False},
        {"patron": "Refrigerante", "placa": "B", "accion_sugerida": "Del asesor", "accion_de_persona": True},
        {"patron": "Refrigerante", "placa": "B", "accion_sugerida": "Norma", "accion_de_persona": False},
        {"patron": "Polvo", "placa": "C", "accion_sugerida": "Filtro", "accion_de_persona": False},
    ]
    g = ilp.agrupar_por_hallazgo(filas)
    assert [x["patron"] for x in g] == ["Refrigerante", "Polvo"]
    assert g[0]["equipos"] == 2 and g[0]["muestras"] == 3 and g[0]["accion"] == "Del asesor"


def test_estado_legible():
    assert ilp.estado_legible("CONDENA")[0] == "Condena"
    assert ilp.estado_legible("PRECAUCION")[0] == "Precaución"
    assert ilp.estado_legible(None)[0] == "Normal"


def _muestra():
    return {
        "id": 1, "numero": "LUB-1", "compartimento": "Motor", "fecha_toma": HOY, "medidor_equipo": 120_000,
        "horas_aceite": 12_000, "severidad": "CRITICO", "activo_codigo": "TC-1",
        "resultados": [
            {"codigo": "fe", "nombre": "Hierro (Fe)", "unidad": "ppm", "grupo": "DESGASTE", "valor": 80.0,
             "estado": "CRITICO", "tasa_cambio": 12.5},
            {"codigo": "iso4406", "nombre": "Código ISO 4406", "unidad": "—", "grupo": "CONTAMINACION",
             "valor": None, "valor_texto": "18/16/13", "estado": "NORMAL"},
        ],
    }


def test_pdf_de_muestra_se_genera_con_y_sin_interpretacion():
    fila = {"muestra_id": 1, "severidad_norma": "CRITICO", "patron": "Desgaste de camisas",
            "lectura": "El hierro subió.", "accion_sugerida": "Revisar camisas.", "criterio": "ASTM D7720",
            "fuentes": ["ASTM D7720"], "detalle": [
                {"codigo": "fe", "estado": "CONDENA", "limite": {"precaucion": 50, "condena": 70,
                                                                 "criterio": "ASTM D7720"},
                 "tendencia": {"variacion": 60}}]}
    asesor = ilp.Asesor(nombre="Ana Rojas", cargo="Asesora", credenciales="ICML MLA II")
    for f in (fila, None):
        pdf = ilp.generar_muestra(ilp.DatosMuestra(muestra=_muestra(), fila=f, unidad_vida="KM",
                                                   diagnostico={"conclusion": "Confirmar", "recomendacion": "Abrir"}),
                                  asesor, ENC)
        assert pdf[:5] == b"%PDF-" and len(pdf) > 2000


def test_pdf_de_flota_se_genera():
    d = ilp.DatosFlota(
        periodo="Último año",
        programa={"total_muestras": 10, "criticas": 1, "parametros": [{"etiqueta": "Hierro", "cantidad": 3}],
                  "drenajes": [{"etiqueta": "Calendario", "cantidad": 4, "evitable": True}],
                  "costos": [{"etiqueta": "Motor", "unidad": "KM", "cargas": 4, "costo_total": 1e6,
                              "costo_por_unidad": 50}],
                  "por_marca": {"grupos": [{"etiqueta": "Volvo", "cantidad": 10, "criticas": 1}]},
                  "diagnostico": {"acierto_pct": None}},
        cobertura={"compartimentos_analizables": 5, "con_muestra_en_el_anio": 3, "cobertura_pct": 60.0,
                   "sin_historico": [{}]},
        criticos=[{"placa": "TC-1", "compartimento": "Motor", "fecha_toma": HOY, "tipo": "Fe",
                   "patron": "Desgaste", "accion_sugerida": "Revisar", "severidad_norma": "CRITICO"}],
        resumen_norma={"CRITICO": 1}, pendientes=[{"estado": "VENCIDO", "activo": "TC-2", "compartimento": "Motor",
                                                  "unidad": "KM", "desde_ultima": 16000,
                                                  "frecuencia_muestreo": 15000, "avance_pct": 107}])
    pdf = ilp.generar_flota(d, ilp.Asesor(), ENC)
    assert pdf[:5] == b"%PDF-" and len(pdf) > 4000


# ── Rediseño: escalas, títulos de acción y los tres documentos ───────────────

def test_escala_da_limites_redondos_que_contienen_los_datos():
    from app.core.graficos_pdf import escala
    lo, hi, paso = escala(3, 61)
    assert lo <= 3 and hi >= 61 and paso in (10, 20, 25)
    assert escala(0, 0.57)[1] >= 0.57


def test_titulo_de_evolucion_nombra_lo_que_empeoro_y_respeta_el_sentido_del_tbn():
    mes = lambda v: {"p50": v}
    si = {"codigo": "si", "nombre": "Silicio (Si)", "meses": [mes(10)] * 3 + [mes(10)] * 3 + [mes(20)] * 3}
    tbn = {"codigo": "tbn", "nombre": "TBN", "meses": [mes(8)] * 6 + [mes(8.4)] * 3}
    titulo, cambios = ilp.titulo_evolucion([si, tbn])
    assert titulo.startswith("Silicio (Si): la mediana de la flota subió 100 %")
    # Un TBN que sube no es un empeoramiento.
    titulo, _ = ilp.titulo_evolucion([tbn])
    assert "estables" in titulo
    # Con menos de seis meses no se afirma un cambio.
    assert ilp.cambio_en_periodo([mes(1)] * 5) is None


def test_hallazgos_de_tendencias_ordena_por_lo_peor_de_la_ultima_muestra():
    t = {"series": [{"id": 1, "equipo": "A"}, {"id": 2, "equipo": "B"}],
         "parametros": [{"nombre": "Hierro", "lineas": [
             {"id": 1, "puntos": [{"x": 1, "estado": "CRITICO"}, {"x": 2, "estado": "NORMAL"}]},
             {"id": 2, "puntos": [{"x": 1, "estado": "NORMAL"}, {"x": 2, "estado": "CRITICO"}]}]}]}
    r = ilp.hallazgos_tendencias(t)
    assert [x["equipo"] for x in r] == ["B", "A"]
    assert r[0]["criticas"] == ["Hierro"] and r[1]["criticas"] == []


def test_los_tres_documentos_se_generan_con_datos_minimos():
    from datetime import timedelta
    m = {"id": 9, "numero": "CU-1", "fecha_toma": HOY, "compartimento": "Motor", "medidor_equipo": 1000,
         "horas_aceite": 200, "resultados": [{"codigo": "fe", "nombre": "Hierro (Fe)", "unidad": "ppm",
                                              "grupo": "DESGASTE", "valor": 80, "estado": "CRITICO"}]}
    serie = [{"muestra_id": i, "numero": f"CU-{i}", "fecha": HOY - timedelta(days=60 * (3 - i)),
              "medidor": 800 + 100 * i, "vida": 100, "valores": {"fe": 20.0 + 30 * i}, "estados": {}}
             for i in range(1, 4)]
    pdf = ilp.generar_muestra(ilp.DatosMuestra(
        muestra=m, fila={"severidad_norma": "CRITICO", "patron": "Desgaste", "detalle": []},
        activo={"placa": "ABC123"}, limites={"fe": {"precaucion": 38, "condena": 56, "criterio": "ASTM D7720"}},
        serie=serie, compartimento={"tipo": "MOT"}), ilp.Asesor(), ENC)
    assert pdf[:4] == b"%PDF"
    flota = ilp.generar_flota(ilp.DatosFlota(periodo="Último año", programa={"total_muestras": 0}, cobertura={},
                                             criticos=[], resumen_norma={}, pendientes=[]), ilp.Asesor(), ENC)
    assert flota[:4] == b"%PDF"
    t = {"eje": "medidor", "unidad": "KM", "muestras": 3, "series": [{"id": 1, "equipo": "A", "compartimento": "Motor",
                                                                     "muestras": 3}],
         "parametros": [{"codigo": "fe", "nombre": "Hierro (Fe)", "unidad": "ppm", "banda": [],
                         "lineas": [{"id": 1, "puntos": [{"x": 1000, "y": 20, "estado": "NORMAL"},
                                                         {"x": 2000, "y": 60, "estado": "CRITICO"}]}],
                         "limite": {"precaucion": 38, "condena": 56}}]}
    assert ilp.generar_tendencias(t, ilp.Asesor(), ENC, "Último año")[:4] == b"%PDF"

