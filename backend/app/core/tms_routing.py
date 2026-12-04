"""Cliente HTTP para Valhalla (motor de rutas por carretera para camión).

Responsabilidades:
- Calcular rutas reales por carretera (`POST /route`, `costing="truck"`) con
  alternativas, puntos de paso y exclusiones.
- Ejecutar map matching bajo demanda (`POST /trace_attributes`,
  `shape_match="map_snap"`) para desambiguar desvíos en vías paralelas.
- Decodificar geometrías `polyline6` (precisión 1e6, estándar de Valhalla) a
  coordenadas GeoJSON `[lng, lat]`.
- Degradar de forma explícita y controlada cuando `VALHALLA_URL` no está
  configurado o el servicio no responde.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

import httpx

from app.core.config import settings


class ValhallaError(Exception):
    """Error base del cliente Valhalla."""


class ValhallaNoConfiguradoError(ValhallaError):
    """`VALHALLA_URL` no está configurado en el servidor."""


class ValhallaNoDisponibleError(ValhallaError):
    """Valhalla no respondió o devolvió un error de red/servidor."""


class ValhallaSinRutaError(ValhallaError):
    """Valhalla no pudo calcular un trazado válido entre los puntos dados."""


@dataclass(frozen=True)
class PuntoRutaInput:
    lat: float
    lng: float
    tipo: str = "break"  # "break" (parada) o "through" / "via" (paso)


@dataclass(frozen=True)
class PerfilCamion:
    """Parámetros de vehículo de carga para `costing_options.truck` de Valhalla."""

    altura_m: float = 4.1
    ancho_m: float = 2.6
    largo_m: float = 16.5
    peso_t: float = 35.0
    peso_eje_t: float = 11.0
    hazmat: bool = False
    evitar_peajes: bool = False
    evitar_autopistas: bool = False

    def a_costing_options(self) -> Dict[str, Any]:
        opts: Dict[str, Any] = {
            "height": round(max(1.5, min(6.0, self.altura_m)), 2),
            "width": round(max(1.5, min(4.0, self.ancho_m)), 2),
            "length": round(max(4.0, min(30.0, self.largo_m)), 2),
            "weight": round(max(1.0, min(80.0, self.peso_t)), 2),
            "axle_load": round(max(1.0, min(20.0, self.peso_eje_t)), 2),
            "hazmat": bool(self.hazmat),
        }
        if self.evitar_peajes:
            opts["use_tolls"] = 0.0
        if self.evitar_autopistas:
            opts["use_highways"] = 0.2
        return {"truck": opts}


@dataclass
class AlternativaTrazado:
    """Una alternativa de ruta devuelta por Valhalla."""

    indice: int
    coordenadas: List[List[float]]  # GeoJSON [lng, lat]
    distancia_m: float
    duracion_s: int
    resumen: str = ""
    tiene_peajes: bool = False
    tramos_resumen: List[Dict[str, Any]] = field(default_factory=list)

    def a_geojson(self) -> Dict[str, Any]:
        return {
            "type": "LineString",
            "coordinates": self.coordenadas,
        }


def decodificar_polyline6(encoded: str, precision: int = 6) -> List[List[float]]:
    """Decodifica un polyline de Valhalla (precisión 6) a pares GeoJSON `[lng, lat]`."""
    if not encoded:
        return []
    factor = float(10 ** precision)
    coords: List[List[float]] = []
    idx = 0
    lat = 0
    lng = 0
    n = len(encoded)

    while idx < n:
        shift = 0
        result = 0
        while idx < n:
            b = ord(encoded[idx]) - 63
            idx += 1
            result |= (b & 0x1F) << shift
            shift += 5
            if b < 0x20:
                break
        dlat = ~(result >> 1) if (result & 1) else (result >> 1)
        lat += dlat

        shift = 0
        result = 0
        while idx < n:
            b = ord(encoded[idx]) - 63
            idx += 1
            result |= (b & 0x1F) << shift
            shift += 5
            if b < 0x20:
                break
        dlng = ~(result >> 1) if (result & 1) else (result >> 1)
        lng += dlng

        coords.append([round(lng / factor, 6), round(lat / factor, 6)])

    return coords


def _url_base(valhalla_url: Optional[str] = None) -> str:
    url = (valhalla_url if valhalla_url is not None else settings.VALHALLA_URL).strip().rstrip("/")
    if not url:
        raise ValhallaNoConfiguradoError(
            "El motor de rutas Valhalla no está configurado en el servidor (VALHALLA_URL)."
        )
    return url


def _extraer_trip(trip: Dict[str, Any], indice: int) -> AlternativaTrazado:
    legs = trip.get("legs") or []
    coords: List[List[float]] = []
    tramos: List[Dict[str, Any]] = []
    tiene_peajes = False

    for leg_idx, leg in enumerate(legs):
        leg_coords = decodificar_polyline6(leg.get("shape", ""))
        if coords and leg_coords and coords[-1] == leg_coords[0]:
            coords.extend(leg_coords[1:])
        else:
            coords.extend(leg_coords)
        leg_summary = leg.get("summary") or {}
        if leg_summary.get("has_toll"):
            tiene_peajes = True
        tramos.append({
            "indice": leg_idx,
            "distancia_km": round(float(leg_summary.get("length", 0.0)), 3),
            "duracion_s": int(round(float(leg_summary.get("time", 0.0)))),
            "tiene_peajes": bool(leg_summary.get("has_toll", False)),
        })

    summary = trip.get("summary") or {}
    # En units="kilometers", Valhalla devuelve `length` en km y `time` en segundos.
    distancia_m = round(float(summary.get("length", 0.0)) * 1000.0, 1)
    duracion_s = int(round(float(summary.get("time", 0.0))))
    if summary.get("has_toll"):
        tiene_peajes = True

    if len(coords) < 2:
        raise ValhallaSinRutaError("Valhalla devolvió un trazado sin geometría válida.")

    return AlternativaTrazado(
        indice=indice,
        coordenadas=coords,
        distancia_m=distancia_m,
        duracion_s=duracion_s,
        resumen=f"{distancia_m / 1000.0:.1f} km · {max(1, round(duracion_s / 60))} min",
        tiene_peajes=tiene_peajes,
        tramos_resumen=tramos,
    )


async def calcular_ruta_valhalla(
    puntos: Sequence[PuntoRutaInput],
    perfil: Optional[PerfilCamion] = None,
    alternativas: int = 2,
    excluir: Optional[Sequence[Tuple[float, float]]] = None,
    valhalla_url: Optional[str] = None,
    client: Optional[httpx.AsyncClient] = None,
    timeout_s: Optional[float] = None,
) -> List[AlternativaTrazado]:
    """Calcula una ruta de camión con Valhalla y devuelve la principal + alternativas."""
    if len(puntos) < 2:
        raise ValueError("Se requieren al menos origen y destino (2 puntos).")

    base = _url_base(valhalla_url)
    perfil_eff = perfil or PerfilCamion()
    payload: Dict[str, Any] = {
        "locations": [
            {"lat": float(p.lat), "lon": float(p.lng), "type": p.tipo}
            for p in puntos
        ],
        "costing": "truck",
        "costing_options": perfil_eff.a_costing_options(),
        "units": "kilometers",
        "language": "es-ES",
        "alternates": max(0, min(3, int(alternativas))),
    }
    if excluir:
        payload["exclude_locations"] = [
            {"lat": float(lat), "lon": float(lng)} for lat, lng in excluir
        ]

    try:
        if client is not None:
            resp = await client.post(f"{base}/route", json=payload)
        else:
            t_out = float(timeout_s) if timeout_s is not None else settings.VALHALLA_TIMEOUT_S
            async with httpx.AsyncClient(timeout=t_out) as c:
                resp = await c.post(f"{base}/route", json=payload)
    except httpx.HTTPError as exc:
        raise ValhallaNoDisponibleError(
            f"No se pudo contactar al motor de rutas Valhalla: {exc}"
        ) from exc

    if resp.status_code == 400:
        detalle = _mensaje_error_valhalla(resp)
        raise ValhallaSinRutaError(f"No se pudo calcular la ruta: {detalle}")
    if resp.status_code >= 500:
        raise ValhallaNoDisponibleError(
            f"Valhalla respondió error {resp.status_code}: {_mensaje_error_valhalla(resp)}"
        )
    if resp.status_code != 200:
        raise ValhallaNoDisponibleError(
            f"Respuesta inesperada de Valhalla ({resp.status_code}): {_mensaje_error_valhalla(resp)}"
        )

    data = resp.json()
    resultados: List[AlternativaTrazado] = []
    if "trip" in data:
        resultados.append(_extraer_trip(data["trip"], 0))
    for i, alt in enumerate(data.get("alternates") or [], start=1):
        trip = alt.get("trip") if isinstance(alt, dict) else None
        if trip:
            try:
                resultados.append(_extraer_trip(trip, i))
            except ValhallaSinRutaError:
                continue

    if not resultados:
        raise ValhallaSinRutaError("Valhalla no devolvió ninguna ruta viable.")
    return resultados


async def emparejar_traza_valhalla(
    puntos_gps: Sequence[Dict[str, Any]],
    perfil: Optional[PerfilCamion] = None,
    valhalla_url: Optional[str] = None,
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """Ejecuta `POST /trace_attributes` (`map_snap`) sobre una ventana corta de puntos GPS."""
    if len(puntos_gps) < 2:
        raise ValueError("Se requieren al menos 2 puntos GPS para map matching.")

    base = _url_base(valhalla_url)
    perfil_eff = perfil or PerfilCamion()
    shape = []
    for p in puntos_gps:
        item: Dict[str, Any] = {"lat": float(p["lat"]), "lon": float(p["lng"])}
        if p.get("time") is not None:
            item["time"] = p["time"]
        shape.append(item)

    payload = {
        "shape": shape,
        "costing": "truck",
        "costing_options": perfil_eff.a_costing_options(),
        "shape_match": "map_snap",
        "filters": {
            "attributes": [
                "edge.way_id",
                "edge.names",
                "edge.road_class",
                "matched.point",
                "matched.type",
                "matched.distance_from_trace_point",
                "shape",
            ],
            "action": "include",
        },
    }

    try:
        if client is not None:
            resp = await client.post(f"{base}/trace_attributes", json=payload)
        else:
            async with httpx.AsyncClient(timeout=settings.VALHALLA_TIMEOUT_S) as c:
                resp = await c.post(f"{base}/trace_attributes", json=payload)
    except httpx.HTTPError as exc:
        raise ValhallaNoDisponibleError(f"Error al consultar trace_attributes: {exc}") from exc

    if resp.status_code != 200:
        raise ValhallaSinRutaError(
            f"Map matching no disponible ({resp.status_code}): {_mensaje_error_valhalla(resp)}"
        )

    data = resp.json()
    return {
        "coordenadas": decodificar_polyline6(data.get("shape", "")),
        "edges": data.get("edges") or [],
        "matched_points": data.get("matched_points") or [],
    }


async def estado_valhalla(
    valhalla_url: Optional[str] = None,
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """Consulta `GET /status` de Valhalla para diagnósticos y healthchecks."""
    try:
        base = _url_base(valhalla_url)
    except ValhallaNoConfiguradoError:
        return {"configurado": False, "disponible": False}

    try:
        if client is not None:
            resp = await client.get(f"{base}/status")
        else:
            async with httpx.AsyncClient(timeout=5.0) as c:
                resp = await c.get(f"{base}/status")
        if resp.status_code == 200:
            body = resp.json()
            return {
                "configurado": True,
                "disponible": True,
                "version": body.get("version"),
                "tileset_last_modified": body.get("tileset_last_modified"),
            }
        return {"configurado": True, "disponible": False, "status_code": resp.status_code}
    except Exception as exc:
        return {"configurado": True, "disponible": False, "error": str(exc)}


def _mensaje_error_valhalla(resp: httpx.Response) -> str:
    try:
        data = resp.json()
        if isinstance(data, dict):
            return str(data.get("error") or data.get("status") or resp.text[:200])
    except Exception:
        pass
    return resp.text[:200]
