"""Pruebas unitarias del Copiloto IA de la Consola de Administración y automatizaciones."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.core.admin_bot import automatizaciones, motor
from app.core.admin_bot.herramientas import disponibles, puede_miembro, POR_NOMBRE
from app.core.permisos_consola import Miembro
from app.core.roles_consola import permisos_de


def test_herramientas_respetan_permisos_de_rol():
    propietario = Miembro("boss", "PROPIETARIO", permisos_de("PROPIETARIO"))
    consulta = Miembro("auditor", "CONSULTA", permisos_de("CONSULTA"))
    soporte = Miembro("soporte1", "SOPORTE", permisos_de("SOPORTE"))
    comercial = Miembro("ventas1", "COMERCIAL", permisos_de("COMERCIAL"))

    # Propietario ve todas las herramientas
    assert len(disponibles(propietario)) == len(POR_NOMBRE)

    # Consulta NO puede ejecutar acciones mutadoras de empresas/soporte/automatizaciones
    assert not puede_miembro(consulta, POR_NOMBRE["cambiar_estado_empresa"])
    assert not puede_miembro(consulta, POR_NOMBRE["responder_ticket_soporte"])
    assert not puede_miembro(consulta, POR_NOMBRE["crear_automatizacion"])
    assert not puede_miembro(consulta, POR_NOMBRE["ver_equipo_consola"])
    assert puede_miembro(consulta, POR_NOMBRE["resumen_plataforma"])
    assert puede_miembro(consulta, POR_NOMBRE["estado_contabilidad"])

    # Soporte puede atender tickets y restablecer claves, pero NO ver contabilidad ni suspender empresas
    assert puede_miembro(soporte, POR_NOMBRE["cola_soporte"])
    assert puede_miembro(soporte, POR_NOMBRE["responder_ticket_soporte"])
    assert puede_miembro(soporte, POR_NOMBRE["restablecer_clave_usuario"])
    assert not puede_miembro(soporte, POR_NOMBRE["estado_contabilidad"])
    assert not puede_miembro(soporte, POR_NOMBRE["cambiar_estado_empresa"])

    # Comercial ve contabilidad y registra pagos, pero NO restablece claves ni responde tickets
    assert puede_miembro(comercial, POR_NOMBRE["estado_contabilidad"])
    assert puede_miembro(comercial, POR_NOMBRE["registrar_pago_empresa"])
    assert not puede_miembro(comercial, POR_NOMBRE["restablecer_clave_usuario"])
    assert not puede_miembro(comercial, POR_NOMBRE["responder_ticket_soporte"])


def test_conversion_schema_para_gemini():
    s = motor._schema_para_gemini(POR_NOMBRE["crear_automatizacion"].esquema)
    assert s["type"] == "OBJECT"
    assert s["properties"]["nombre"]["type"] == "STRING"
    assert s["properties"]["destinatario_ids"]["type"] == "ARRAY"
    assert s["properties"]["destinatario_ids"]["items"]["type"] == "INTEGER"
    assert "nombre" in s["required"]


def test_parseo_confirmacion_telegram_whatsapp():
    assert automatizaciones._es_confirmacion("si") is True
    assert automatizaciones._es_confirmacion("Sí") is True
    assert automatizaciones._es_confirmacion("Confirmar") is True
    assert automatizaciones._es_confirmacion("no") is False
    assert automatizaciones._es_confirmacion("cancelar") is False
    assert automatizaciones._es_confirmacion("hola estatus") is None


def test_programacion_diaria_colombia():
    tz = automatizaciones.TZ_COLOMBIA
    auto = SimpleNamespace(
        nombre="Resumen 8am",
        tipo="RESUMEN_PLATAFORMA",
        canal="TELEGRAM",
        frecuencia="DIARIA",
        hora_colombia="08:00",
        dias_semana=[0, 1, 2, 3, 4],
        activo=True,
        creado_por="admin",
        ultima_ejecucion=None,
    )
    # Lunes 07:30 Colombia -> aún no
    lunes_antes = datetime(2026, 11, 30, 7, 30, tzinfo=tz)
    assert not automatizaciones._debe_ejecutarse(auto, lunes_antes)

    # Lunes 08:05 Colombia sin ejecución previa -> sí
    lunes_despues = datetime(2026, 11, 30, 8, 5, tzinfo=tz)
    assert automatizaciones._debe_ejecutarse(auto, lunes_despues)

    # Ya ejecutada hoy -> no repetir
    auto.ultima_ejecucion = lunes_despues.astimezone(timezone.utc).replace(tzinfo=None)
    assert not automatizaciones._debe_ejecutarse(auto, lunes_despues + timedelta(minutes=10))

    # Sábado -> fuera de dias_semana
    auto.ultima_ejecucion = None
    sabado = datetime(2026, 12, 5, 9, 0, tzinfo=tz)
    assert not automatizaciones._debe_ejecutarse(auto, sabado)


def test_formatear_estatus_texto():
    txt = automatizaciones.formatear_estatus_texto({
        "fecha_hora": "2026-12-01 08:00",
        "empresas": {"total": 12, "activas": 11, "suspendidas": 1},
        "soporte": {"abiertos": 4, "sin_responder": 1, "criticos": 1},
        "contabilidad": {"por_cobrar": "4500000", "ingreso_recurrente": "12000000", "empresas_en_mora": 2},
    })
    assert "11 activas / 12 total" in txt
    assert "4 abiertos" in txt
    assert "2 en mora" in txt
