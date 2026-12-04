"""Pruebas unitarias de Fase 1: cliente Valhalla y aislamiento `ext_postgis`."""
from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from app.core.database import (
    ESQUEMA_POSTGIS,
    _fijar_esquema,
    marcar_postgis_disponible,
    postgis_disponible,
)
from app.core.tms_routing import (
    PerfilCamion,
    PuntoRutaInput,
    ValhallaNoConfiguradoError,
    ValhallaNoDisponibleError,
    ValhallaSinRutaError,
    calcular_ruta_valhalla,
    decodificar_polyline6,
    emparejar_traza_valhalla,
    estado_valhalla,
)


def _codificar_polyline6(coords_lng_lat: list[list[float]]) -> str:
    """Codificador auxiliar de polyline6 para generar fixtures de prueba."""
    out: list[str] = []
    prev_lat = 0
    prev_lng = 0
    for lng, lat in coords_lng_lat:
        ilat = int(round(lat * 1e6))
        ilng = int(round(lng * 1e6))
        for diff in (ilat - prev_lat, ilng - prev_lng):
            v = ~(diff << 1) if diff < 0 else (diff << 1)
            while v >= 0x20:
                out.append(chr((0x20 | (v & 0x1F)) + 63))
                v >>= 5
            out.append(chr(v + 63))
        prev_lat, prev_lng = ilat, ilng
    return "".join(out)


def test_decodificar_polyline6_colombia():
    original = [
        [-74.0721, 4.7110],   # Bogotá
        [-74.7813, 5.2054],   # Honda aprox
        [-75.5636, 6.2442],   # Medellín
    ]
    encoded = _codificar_polyline6(original)
    decoded = decodificar_polyline6(encoded)
    assert decoded == original
    assert decodificar_polyline6("") == []


def test_perfil_camion_costing_options():
    perfil = PerfilCamion(
        altura_m=4.2,
        ancho_m=2.55,
        largo_m=18.5,
        peso_t=52.0,
        peso_eje_t=11.5,
        hazmat=True,
        evitar_peajes=True,
        evitar_autopistas=True,
    )
    opts = perfil.a_costing_options()
    assert "truck" in opts
    t = opts["truck"]
    assert t["height"] == 4.2
    assert t["weight"] == 52.0
    assert t["hazmat"] is True
    assert t["use_tolls"] == 0.0
    assert t["use_highways"] == 0.2


def test_calcular_ruta_valhalla_con_alternativas_y_union_de_legs():
    leg1 = _codificar_polyline6([[-74.0721, 4.7110], [-74.7813, 5.2054]])
    leg2 = _codificar_polyline6([[-74.7813, 5.2054], [-75.5636, 6.2442]])
    alt_shape = _codificar_polyline6([[-74.0721, 4.7110], [-75.0, 5.8], [-75.5636, 6.2442]])

    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["body"] = json.loads(request.content.decode())
        return httpx.Response(200, json={
            "trip": {
                "summary": {"length": 415.2, "time": 28800, "has_toll": True},
                "legs": [
                    {"shape": leg1, "summary": {"length": 160.0, "time": 11000, "has_toll": True}},
                    {"shape": leg2, "summary": {"length": 255.2, "time": 17800, "has_toll": True}},
                ],
            },
            "alternates": [
                {
                    "trip": {
                        "summary": {"length": 440.0, "time": 31200, "has_toll": False},
                        "legs": [
                            {"shape": alt_shape, "summary": {"length": 440.0, "time": 31200, "has_toll": False}},
                        ],
                    }
                }
            ],
        })

    async def _run():
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            return await calcular_ruta_valhalla(
                puntos=[
                    PuntoRutaInput(lat=4.7110, lng=-74.0721, tipo="break"),
                    PuntoRutaInput(lat=6.2442, lng=-75.5636, tipo="break"),
                ],
                perfil=PerfilCamion(peso_t=36.0),
                alternativas=2,
                excluir=[(5.0, -74.5)],
                valhalla_url="http://valhalla.test:8002",
                client=client,
            )

    rutas = asyncio.run(_run())
    assert captured["url"] == "http://valhalla.test:8002/route"
    assert captured["body"]["costing"] == "truck"
    assert captured["body"]["exclude_locations"] == [{"lat": 5.0, "lon": -74.5}]
    assert len(rutas) == 2
    # El punto intermedio compartido entre leg1 y leg2 no se duplica
    assert len(rutas[0].coordenadas) == 3
    assert rutas[0].distancia_m == 415200.0
    assert rutas[0].duracion_s == 28800
    assert rutas[0].tiene_peajes is True
    assert rutas[0].a_geojson()["type"] == "LineString"
    assert rutas[1].indice == 1
    assert rutas[1].tiene_peajes is False


def test_calcular_ruta_valhalla_errores():
    with pytest.raises(ValhallaNoConfiguradoError):
        asyncio.run(calcular_ruta_valhalla(
            [PuntoRutaInput(4.7, -74.0), PuntoRutaInput(6.2, -75.5)],
            valhalla_url="",
        ))

    def handler_400(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": "No path could be found for input"})

    def handler_503(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="Service unavailable")

    async def _run_err(handler):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await calcular_ruta_valhalla(
                [PuntoRutaInput(4.7, -74.0), PuntoRutaInput(6.2, -75.5)],
                valhalla_url="http://valhalla.test:8002",
                client=client,
            )

    with pytest.raises(ValhallaSinRutaError):
        asyncio.run(_run_err(handler_400))

    with pytest.raises(ValhallaNoDisponibleError):
        asyncio.run(_run_err(handler_503))


def test_emparejar_traza_y_estado_valhalla():
    shape = _codificar_polyline6([[-74.0721, 4.7110], [-74.0800, 4.7150]])

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/trace_attributes":
            return httpx.Response(200, json={
                "shape": shape,
                "edges": [{"way_id": 12345, "names": ["Autopista Norte"], "road_class": "trunk"}],
                "matched_points": [{"type": "matched", "distance_from_trace_point": 8.4}],
            })
        return httpx.Response(200, json={"version": "3.4.0", "tileset_last_modified": 1700000000})

    async def _run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            traza = await emparejar_traza_valhalla(
                [{"lat": 4.7110, "lng": -74.0721}, {"lat": 4.7150, "lng": -74.0800}],
                valhalla_url="http://valhalla.test:8002",
                client=client,
            )
            st = await estado_valhalla(valhalla_url="http://valhalla.test:8002", client=client)
            st_off = await estado_valhalla(valhalla_url="", client=client)
            return traza, st, st_off

    traza, st, st_off = asyncio.run(_run())
    assert len(traza["coordenadas"]) == 2
    assert traza["edges"][0]["way_id"] == 12345
    assert st["disponible"] is True
    assert st["version"] == "3.4.0"
    assert st_off == {"configurado": False, "disponible": False}


def test_search_path_aislado_con_ext_postgis():
    class _FakeSession:
        def __init__(self, esquema):
            self.info = {"esquema": esquema}

    class _FakeConn:
        def __init__(self):
            self.sqls = []

        def exec_driver_sql(self, sql):
            self.sqls.append(sql)

    prev = postgis_disponible()
    try:
        conn = _FakeConn()
        marcar_postgis_disponible(False)
        _fijar_esquema(_FakeSession("cliente_alpha"), None, conn)
        assert conn.sqls[-1] == 'SET search_path TO "cliente_alpha"'

        marcar_postgis_disponible(True)
        _fijar_esquema(_FakeSession("cliente_alpha"), None, conn)
        assert conn.sqls[-1] == f'SET search_path TO "cliente_alpha", "{ESQUEMA_POSTGIS}"'
        assert "public" not in conn.sqls[-1]
    finally:
        marcar_postgis_disponible(prev)
