"""Servicio de trazado vial por carretera, avance y ETA para viajes TMS.

Distingue siempre entre:
  - AUTORIZADA: geocerca aprobada congelada en el viaje (`ruta_trazado_id` o `ruta_id`).
  - AUTORIZADA_SUGERIDA: coincidencia única en catálogo con trazado aprobado (sin modificar el viaje).
  - REFERENCIAL: trazado por carretera calculado con Valhalla y cacheado en
    `tms_viaje_trazado_referencial` (solo dibujo, avance y ETA; nunca genera alertas).
  - LINEA_RECTA: degradación explícita con motivo si Valhalla no responde o faltan coordenadas.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from app.core.database import postgis_disponible
from app.core.divipola_colombia import MUNICIPIOS_COLOMBIA
from app.core.tms_routing import (
    PerfilCamion,
    PuntoRutaInput,
    ValhallaError,
    calcular_ruta_valhalla,
)

VALHALLA_TIMEOUT_SEGUIMIENTO_S = 10.0
RESTANTE_RECALCULO_DIST_M = 2000.0
RESTANTE_RECALCULO_MIN = 10.0


def normalizar_ciudad(texto: Optional[str]) -> str:
    """Normaliza nombre de ciudad: sin tildes, minúsculas, espacios simples."""
    if not texto:
        return ""
    s = unicodedata.normalize("NFD", str(texto))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = s.lower().strip()
    s = re.sub(r"\s+", " ", s)
    return s


def _ciudad_base(texto: Optional[str]) -> str:
    n = normalizar_ciudad(texto)
    if "," in n:
        n = n.split(",", 1)[0].strip()
    # Quitar sufijos tipo "d.c." o "dc"
    n = re.sub(r"\b(d\.?\s*c\.?)\b", "", n).strip(" ,.-")
    return n


# Índice rápido DIVIPOLA para resolución exacta de ciudades colombianas
_DIVIPOLA_EXACTO: Dict[str, Tuple[float, float, str]] = {}
for _cod, _mun, _dep, _lat, _lng in MUNICIPIOS_COLOMBIA:
    _b_mun = _ciudad_base(_mun)
    _full = normalizar_ciudad(f"{_mun}, {_dep}")
    _DIVIPOLA_EXACTO.setdefault(_b_mun, (_lat, _lng, f"{_mun}, {_dep}"))
    _DIVIPOLA_EXACTO.setdefault(normalizar_ciudad(_mun), (_lat, _lng, f"{_mun}, {_dep}"))
    _DIVIPOLA_EXACTO.setdefault(_full, (_lat, _lng, f"{_mun}, {_dep}"))
    _DIVIPOLA_EXACTO.setdefault(_cod, (_lat, _lng, f"{_mun}, {_dep}"))

# Alias frecuentes de ciudades colombianas
_ALIAS_CIUDAD = {
    "bogota": "bogota",
    "bogota dc": "bogota",
    "cartagena": "cartagena de indias",
    "buga": "guadalajara de buga",
    "santuario": "el santuario",
}


def resolver_coordenadas_ciudad(ciudad: Optional[str]) -> Optional[Tuple[float, float, str]]:
    """Resuelve `(lat, lng, etiqueta)` usando el catálogo DIVIPOLA local."""
    if not ciudad:
        return None
    norm = normalizar_ciudad(ciudad)
    if norm in _DIVIPOLA_EXACTO:
        return _DIVIPOLA_EXACTO[norm]
    base = _ciudad_base(ciudad)
    base = _ALIAS_CIUDAD.get(base, base)
    if base in _DIVIPOLA_EXACTO:
        return _DIVIPOLA_EXACTO[base]
    return None


def _haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def _avance_python_sobre_linea(
    coords_lng_lat: Sequence[Sequence[float]], lat: float, lng: float
) -> Tuple[float, float]:
    """Proyecta `(lat, lng)` sobre una polilínea `[lng, lat]` sin depender de PostGIS."""
    if len(coords_lng_lat) < 2:
        return 0.0, 0.0
    acum = 0.0
    mejor_dist = float("inf")
    mejor_acum = 0.0
    for i in range(len(coords_lng_lat) - 1):
        x1, y1 = float(coords_lng_lat[i][0]), float(coords_lng_lat[i][1])
        x2, y2 = float(coords_lng_lat[i + 1][0]), float(coords_lng_lat[i + 1][1])
        seg_len = _haversine_m(y1, x1, y2, x2)
        if seg_len <= 0.0:
            continue
        dx, dy = x2 - x1, y2 - y1
        denom = dx * dx + dy * dy
        t = 0.0 if denom == 0 else max(0.0, min(1.0, ((lng - x1) * dx + (lat - y1) * dy) / denom))
        px, py = x1 + t * dx, y1 + t * dy
        d = _haversine_m(lat, lng, py, px)
        if d < mejor_dist:
            mejor_dist = d
            mejor_acum = acum + t * seg_len
        acum += seg_len
    if acum <= 0.0:
        return 0.0, 0.0
    return max(0.0, min(1.0, mejor_acum / acum)), acum


async def asegurar_tablas_trazado_vial(conn: AsyncConnection, con_postgis: bool) -> None:
    """Crea de forma idempotente las tablas de caché vial del viaje.

    Funciona tanto con PostGIS (`geom geometry(LineString, 4326)`) como sin
    PostGIS (solo JSONB).
    """
    col_geom = ", geom geometry(LineString, 4326)" if con_postgis else ""
    await conn.execute(text(f"""
        CREATE TABLE IF NOT EXISTS tms_viaje_trazado_referencial (
            viaje_id      INTEGER PRIMARY KEY REFERENCES tms_viaje(id) ON DELETE CASCADE,
            huella        VARCHAR(64) NOT NULL,
            geojson_linea JSONB NOT NULL,
            distancia_m   DOUBLE PRECISION NOT NULL DEFAULT 0,
            duracion_s    INTEGER NOT NULL DEFAULT 0,
            creado_en     TIMESTAMPTZ NOT NULL DEFAULT now()
            {col_geom}
        )
    """))
    if con_postgis:
        await conn.execute(text(
            "ALTER TABLE tms_viaje_trazado_referencial "
            "ADD COLUMN IF NOT EXISTS geom geometry(LineString, 4326)"
        ))

    await conn.execute(text("""
        CREATE TABLE IF NOT EXISTS tms_viaje_ruta_restante (
            viaje_id       INTEGER PRIMARY KEY REFERENCES tms_viaje(id) ON DELETE CASCADE,
            lat_origen     DOUBLE PRECISION NOT NULL,
            lng_origen     DOUBLE PRECISION NOT NULL,
            huella_destino VARCHAR(64) NOT NULL,
            geojson_linea  JSONB NOT NULL,
            distancia_m    DOUBLE PRECISION NOT NULL DEFAULT 0,
            duracion_s     INTEGER NOT NULL DEFAULT 0,
            calculado_en   TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """))


async def _perfil_camion_de_vehiculo(db: AsyncSession, vehiculo_id: Optional[int]) -> PerfilCamion:
    if not vehiculo_id:
        return PerfilCamion()
    try:
        row = (await db.execute(
            text("""
                SELECT num_ejes, peso_bruto_kg, caja_alto_m, caja_ancho_m, caja_largo_m
                FROM tms_vehiculo
                WHERE id = :vid
            """),
            {"vid": int(vehiculo_id)},
        )).first()
    except Exception:
        return PerfilCamion()
    if not row:
        return PerfilCamion()
    ejes, peso_kg, alto, ancho, largo = row
    peso_t = round(float(peso_kg) / 1000.0, 2) if peso_kg and float(peso_kg) > 0 else 35.0
    peso_eje_t = round(peso_t / max(2, int(ejes)), 2) if ejes and int(ejes) >= 2 else 11.0
    return PerfilCamion(
        altura_m=float(alto) if alto and float(alto) >= 1.5 else 4.1,
        ancho_m=float(ancho) if ancho and float(ancho) >= 1.5 else 2.6,
        largo_m=float(largo) if largo and float(largo) >= 4.0 else 16.5,
        peso_t=peso_t,
        peso_eje_t=peso_eje_t,
    )


async def _ultima_posicion_viaje(db: AsyncSession, viaje_id: int) -> Optional[Dict[str, Any]]:
    """Obtiene la última posición válida más reciente (entre `tms_posicion_gps` y `tms_evento`)."""
    candidatos: List[Dict[str, Any]] = []

    if postgis_disponible():
        existe_pos = (await db.execute(text("SELECT to_regclass('tms_posicion_gps')"))).scalar_one_or_none()
        if existe_pos is not None:
            p = (await db.execute(
                text("""
                    SELECT lat, lng, velocidad_kmh, timestamp_dispositivo
                    FROM tms_posicion_gps
                    WHERE viaje_id = :vid AND calidad = 'VALIDO'
                    ORDER BY timestamp_dispositivo DESC
                    LIMIT 1
                """),
                {"vid": viaje_id},
            )).first()
            if p and p[0] is not None and p[1] is not None:
                candidatos.append({
                    "lat": float(p[0]),
                    "lng": float(p[1]),
                    "velocidad_kmh": float(p[2]) if p[2] is not None else None,
                    "timestamp": p[3],
                })

    ev = (await db.execute(
        text("""
            SELECT lat, lng, velocidad_kmh, timestamp
            FROM tms_evento
            WHERE viaje_id = :vid AND lat IS NOT NULL AND lng IS NOT NULL
            ORDER BY timestamp DESC
            LIMIT 1
        """),
        {"vid": viaje_id},
    )).first()
    if ev and ev[0] is not None and ev[1] is not None:
        candidatos.append({
            "lat": float(ev[0]),
            "lng": float(ev[1]),
            "velocidad_kmh": float(ev[2]) if ev[2] is not None else None,
            "timestamp": ev[3],
        })

    if not candidatos:
        return None
    candidatos.sort(
        key=lambda c: c["timestamp"] if c["timestamp"] is not None else datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )
    return candidatos[0]


async def _calcular_avance(
    db: AsyncSession,
    *,
    geojson_linea: Optional[Dict[str, Any]],
    distancia_m: float,
    ultima_pos: Optional[Dict[str, Any]],
    trazado_id_autorizado: Optional[int] = None,
    usar_geom_referencial_viaje_id: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    if not ultima_pos or not geojson_linea:
        return None
    lat, lng = float(ultima_pos["lat"]), float(ultima_pos["lng"])

    frac: Optional[float] = None
    dist_total_m = float(distancia_m or 0.0)

    if postgis_disponible():
        try:
            if trazado_id_autorizado is not None:
                row = (await db.execute(
                    text("""
                        SELECT ST_LineLocatePoint(geom, ST_SetSRID(ST_MakePoint(:lng, :lat), 4326)),
                               ST_Length(ST_Transform(geom, 9377))
                        FROM tms_ruta_trazado
                        WHERE id = :tid
                    """),
                    {"lng": lng, "lat": lat, "tid": int(trazado_id_autorizado)},
                )).first()
            elif usar_geom_referencial_viaje_id is not None:
                row = (await db.execute(
                    text("""
                        SELECT ST_LineLocatePoint(geom, ST_SetSRID(ST_MakePoint(:lng, :lat), 4326)),
                               ST_Length(ST_Transform(geom, 9377))
                        FROM tms_viaje_trazado_referencial
                        WHERE viaje_id = :vid AND geom IS NOT NULL
                    """),
                    {"lng": lng, "lat": lat, "vid": int(usar_geom_referencial_viaje_id)},
                )).first()
            else:
                row = (await db.execute(
                    text("""
                        WITH g AS (SELECT ST_SetSRID(ST_GeomFromGeoJSON(:gj), 4326) AS geom)
                        SELECT ST_LineLocatePoint(g.geom, ST_SetSRID(ST_MakePoint(:lng, :lat), 4326)),
                               ST_Length(ST_Transform(g.geom, 9377))
                        FROM g
                    """),
                    {"gj": json.dumps(geojson_linea), "lng": lng, "lat": lat},
                )).first()
            if row and row[0] is not None:
                frac = max(0.0, min(1.0, float(row[0])))
                if dist_total_m <= 0 and row[1]:
                    dist_total_m = float(row[1])
        except Exception:
            frac = None

    if frac is None:
        coords = geojson_linea.get("coordinates") or []
        frac, dist_py = _avance_python_sobre_linea(coords, lat, lng)
        if dist_total_m <= 0:
            dist_total_m = dist_py

    dist_km = dist_total_m / 1000.0
    km_rec = round(frac * dist_km, 2)
    km_rest = round(max(0.0, (1.0 - frac) * dist_km), 2)
    return {
        "fraccion": round(frac, 4),
        "km_recorridos": km_rec,
        "km_restantes": km_rest,
    }


def _huella_datos(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


async def _cargar_trazado_autorizado(db: AsyncSession, trazado_id: int) -> Optional[Dict[str, Any]]:
    if not postgis_disponible():
        return None
    f = (await db.execute(
        text("""
            SELECT t.id, t.ruta_id, t.version, t.estado, t.distancia_m, t.duracion_s,
                   ST_AsGeoJSON(t.geom, 6),
                   c.id, c.ancho_defecto_m, ST_AsGeoJSON(c.poligono_simplificado, 6),
                   r.nombre
            FROM tms_ruta_trazado t
            JOIN tms_ruta r ON r.id = t.ruta_id
            LEFT JOIN tms_geocerca_corredor c ON c.trazado_id = t.id
            WHERE t.id = :tid
        """),
        {"tid": int(trazado_id)},
    )).first()
    if not f:
        return None

    zonas = []
    if f[7]:
        z_rows = (await db.execute(
            text("SELECT id, nombre, tipo, ST_AsGeoJSON(geom, 6), radio_m FROM tms_zona_ruta WHERE corredor_id = :cid"),
            {"cid": int(f[7])},
        )).all()
        zonas = [
            {"id": int(z[0]), "nombre": z[1], "tipo": z[2], "geojson": json.loads(z[3]), "radio_m": z[4]}
            for z in z_rows
        ]

    return {
        "trazado_id": int(f[0]),
        "ruta_id": int(f[1]),
        "ruta_nombre": f[10],
        "version": int(f[2]),
        "distancia_m": float(f[4] or 0.0),
        "duracion_s": int(f[5] or 0),
        "geojson_linea": json.loads(f[6]),
        "corredor_geojson": json.loads(f[9]) if f[9] else None,
        "ancho_defecto_m": float(f[8]) if f[8] is not None else None,
        "zonas": zonas,
    }


async def _buscar_coincidencia_unica_catalogo(
    db: AsyncSession, origen_ciudad: Optional[str], destino_ciudad: Optional[str]
) -> Optional[Tuple[int, str, int]]:
    """Devuelve `(ruta_id, ruta_nombre, trazado_activo_id)` si hay exactamente una ruta aprobada."""
    o_norm = _ciudad_base(origen_ciudad)
    d_norm = _ciudad_base(destino_ciudad)
    if not o_norm or not d_norm:
        return None
    rows = (await db.execute(
        text("""
            SELECT id, nombre, origen, destino, trazado_activo_id
            FROM tms_ruta
            WHERE activo = true AND trazado_activo_id IS NOT NULL
        """)
    )).all()
    matches = [
        (int(r[0]), str(r[1]), int(r[4]))
        for r in rows
        if _ciudad_base(r[2]) == o_norm and _ciudad_base(r[3]) == d_norm
    ]
    if len(matches) == 1:
        return matches[0]
    return None


async def _resolver_puntos_viaje(
    db: AsyncSession, viaje_row: Any
) -> Tuple[Optional[List[PuntoRutaInput]], Optional[Tuple[float, float]], Optional[Tuple[float, float]], Optional[str]]:
    """Construye origen -> paradas -> destino resolviendo faltantes con DIVIPOLA."""
    viaje_id = int(viaje_row[0])
    o_ciudad, o_lat, o_lng = viaje_row[1], viaje_row[2], viaje_row[3]
    d_ciudad, d_lat, d_lng = viaje_row[4], viaje_row[5], viaje_row[6]

    paradas = (await db.execute(
        text("""
            SELECT secuencia, tipo, ciudad, lat, lng, estado
            FROM tms_parada
            WHERE viaje_id = :vid
            ORDER BY secuencia ASC
        """),
        {"vid": viaje_id},
    )).all()

    # Completar origen/destino desde paradas tipo ORIGEN/DESTINO si el viaje no los tiene
    if o_lat is None or o_lng is None:
        p_or = next((p for p in paradas if str(p[1]) == "ORIGEN" and p[3] is not None and p[4] is not None), None)
        if p_or:
            o_lat, o_lng = float(p_or[3]), float(p_or[4])
    if d_lat is None or d_lng is None:
        p_de = next((p for p in reversed(paradas) if str(p[1]) == "DESTINO" and p[3] is not None and p[4] is not None), None)
        if p_de:
            d_lat, d_lng = float(p_de[3]), float(p_de[4])

    # Resolver coordenadas faltantes con DIVIPOLA
    if o_lat is None or o_lng is None:
        res_o = resolver_coordenadas_ciudad(o_ciudad)
        if res_o:
            o_lat, o_lng = res_o[0], res_o[1]
    if d_lat is None or d_lng is None:
        res_d = resolver_coordenadas_ciudad(d_ciudad)
        if res_d:
            d_lat, d_lng = res_d[0], res_d[1]

    faltantes = []
    if o_lat is None or o_lng is None:
        faltantes.append(f"origen «{o_ciudad or 'sin ciudad'}»")
    if d_lat is None or d_lng is None:
        faltantes.append(f"destino «{d_ciudad or 'sin ciudad'}»")
    if faltantes:
        return (
            None,
            (float(o_lat), float(o_lng)) if o_lat is not None and o_lng is not None else None,
            (float(d_lat), float(d_lng)) if d_lat is not None and d_lng is not None else None,
            f"No se pudieron resolver coordenadas de {' y '.join(faltantes)} en DIVIPOLA.",
        )

    origen_pt = (float(o_lat), float(o_lng))
    destino_pt = (float(d_lat), float(d_lng))

    puntos: List[PuntoRutaInput] = [PuntoRutaInput(lat=origen_pt[0], lng=origen_pt[1], tipo="break")]
    for p in paradas:
        if p[3] is None or p[4] is None:
            continue
        plat, plng = float(p[3]), float(p[4])
        if _haversine_m(plat, plng, origen_pt[0], origen_pt[1]) < 150.0:
            continue
        if _haversine_m(plat, plng, destino_pt[0], destino_pt[1]) < 150.0:
            continue
        puntos.append(PuntoRutaInput(lat=plat, lng=plng, tipo="break"))
    puntos.append(PuntoRutaInput(lat=destino_pt[0], lng=destino_pt[1], tipo="break"))
    return puntos, origen_pt, destino_pt, None


async def obtener_ruta_restante_viaje(
    db: AsyncSession,
    viaje_id: int,
    *,
    valhalla_url: Optional[str] = None,
    client: Optional[httpx.AsyncClient] = None,
    ahora: Optional[datetime] = None,
) -> Optional[Dict[str, Any]]:
    """Calcula (con caché 2 km / 10 min) el tramo por carretera restante y la ETA vial."""
    viaje = (await db.execute(
        text("""
            SELECT id, origen_ciudad, origen_lat, origen_lng,
                   destino_ciudad, destino_lat, destino_lng, vehiculo_id
            FROM tms_viaje
            WHERE id = :vid AND deleted_at IS NULL
        """),
        {"vid": viaje_id},
    )).first()
    if not viaje:
        return None

    ultima = await _ultima_posicion_viaje(db, viaje_id)
    if not ultima:
        return None

    _, _, destino_pt, motivo = await _resolver_puntos_viaje(db, viaje)
    if not destino_pt:
        return None

    paradas_pend = (await db.execute(
        text("""
            SELECT secuencia, lat, lng
            FROM tms_parada
            WHERE viaje_id = :vid
              AND estado IN ('PENDIENTE', 'EN_CURSO')
              AND lat IS NOT NULL AND lng IS NOT NULL
            ORDER BY secuencia ASC
        """),
        {"vid": viaje_id},
    )).all()

    lat_act, lng_act = float(ultima["lat"]), float(ultima["lng"])
    puntos_rest: List[PuntoRutaInput] = [PuntoRutaInput(lat=lat_act, lng=lng_act, tipo="break")]
    for p in paradas_pend:
        plat, plng = float(p[1]), float(p[2])
        if _haversine_m(plat, plng, lat_act, lng_act) < 150.0:
            continue
        if _haversine_m(plat, plng, destino_pt[0], destino_pt[1]) < 150.0:
            continue
        puntos_rest.append(PuntoRutaInput(lat=plat, lng=plng, tipo="break"))
    puntos_rest.append(PuntoRutaInput(lat=destino_pt[0], lng=destino_pt[1], tipo="break"))

    perfil = await _perfil_camion_de_vehiculo(db, viaje[7])
    huella_dest = _huella_datos({
        "dest": [[round(p.lat, 5), round(p.lng, 5)] for p in puntos_rest[1:]],
        "perfil": perfil.a_costing_options(),
    })

    ref_now = ahora or datetime.now(timezone.utc)

    # Revisar caché de tramo restante (válida si se movió <= 2 km y pasaron <= 10 min)
    cache = (await db.execute(
        text("""
            SELECT lat_origen, lng_origen, huella_destino, geojson_linea,
                   distancia_m, duracion_s, calculado_en
            FROM tms_viaje_ruta_restante
            WHERE viaje_id = :vid
        """),
        {"vid": viaje_id},
    )).first()

    if cache and cache[2] == huella_dest:
        dist_mov = _haversine_m(float(cache[0]), float(cache[1]), lat_act, lng_act)
        edad_min = (ref_now - cache[6]).total_seconds() / 60.0 if cache[6] else 999.0
        if dist_mov <= RESTANTE_RECALCULO_DIST_M and edad_min <= RESTANTE_RECALCULO_MIN:
            dur_s = int(cache[5] or 0)
            eta = ref_now + timedelta(seconds=dur_s)
            return {
                "geojson_linea": cache[3],
                "distancia_m": float(cache[4] or 0.0),
                "duracion_s": dur_s,
                "eta_iso": eta.isoformat(),
                "calculado_en": cache[6].isoformat() if cache[6] else ref_now.isoformat(),
                "desde_cache": True,
            }

    # Recalcular con Valhalla
    try:
        alts = await calcular_ruta_valhalla(
            puntos=puntos_rest,
            perfil=perfil,
            alternativas=0,
            valhalla_url=valhalla_url,
            client=client,
            timeout_s=VALHALLA_TIMEOUT_SEGUIMIENTO_S,
        )
    except (ValhallaError, ValueError):
        return None

    ruta = alts[0]
    gj = ruta.a_geojson()
    await db.execute(
        text("""
            INSERT INTO tms_viaje_ruta_restante (
                viaje_id, lat_origen, lng_origen, huella_destino,
                geojson_linea, distancia_m, duracion_s, calculado_en
            )
            VALUES (:vid, :lat, :lng, :huella, CAST(:gj AS jsonb), :dist, :dur, :now)
            ON CONFLICT (viaje_id) DO UPDATE SET
                lat_origen = EXCLUDED.lat_origen,
                lng_origen = EXCLUDED.lng_origen,
                huella_destino = EXCLUDED.huella_destino,
                geojson_linea = EXCLUDED.geojson_linea,
                distancia_m = EXCLUDED.distancia_m,
                duracion_s = EXCLUDED.duracion_s,
                calculado_en = EXCLUDED.calculado_en
        """),
        {
            "vid": viaje_id,
            "lat": lat_act,
            "lng": lng_act,
            "huella": huella_dest,
            "gj": json.dumps(gj),
            "dist": ruta.distancia_m,
            "dur": ruta.duracion_s,
            "now": ref_now,
        },
    )
    eta = ref_now + timedelta(seconds=ruta.duracion_s)
    return {
        "geojson_linea": gj,
        "distancia_m": ruta.distancia_m,
        "duracion_s": ruta.duracion_s,
        "eta_iso": eta.isoformat(),
        "calculado_en": ref_now.isoformat(),
        "desde_cache": False,
    }


async def obtener_trazado_vial_viaje(
    db: AsyncSession,
    viaje_id: int,
    *,
    incluir_restante: bool = True,
    valhalla_url: Optional[str] = None,
    client: Optional[httpx.AsyncClient] = None,
) -> Optional[Dict[str, Any]]:
    """Devuelve el mejor trazado vial disponible para un viaje siguiendo la prioridad."""
    viaje = (await db.execute(
        text("""
            SELECT id, origen_ciudad, origen_lat, origen_lng,
                   destino_ciudad, destino_lat, destino_lng,
                   vehiculo_id, ruta_id, ruta_trazado_id, codigo
            FROM tms_viaje
            WHERE id = :vid AND deleted_at IS NULL
        """),
        {"vid": viaje_id},
    )).first()
    if not viaje:
        return None

    ultima_pos = await _ultima_posicion_viaje(db, viaje_id)
    ruta_id = int(viaje[8]) if viaje[8] is not None else None
    ruta_trazado_id = int(viaje[9]) if viaje[9] is not None else None

    # 1. Trazado aprobado congelado en el viaje
    tr_aut: Optional[Dict[str, Any]] = None
    tipo = ""
    if ruta_trazado_id is not None:
        tr_aut = await _cargar_trazado_autorizado(db, ruta_trazado_id)
        if tr_aut:
            tipo = "AUTORIZADA"

    # 2. `ruta_id` del viaje con trazado vigente aprobado
    if tr_aut is None and ruta_id is not None:
        t_act = (await db.execute(
            text("SELECT trazado_activo_id FROM tms_ruta WHERE id = :rid"),
            {"rid": ruta_id},
        )).scalar_one_or_none()
        if t_act is not None:
            tr_aut = await _cargar_trazado_autorizado(db, int(t_act))
            if tr_aut:
                tipo = "AUTORIZADA"

    # 3. Coincidencia única en catálogo con trazado aprobado (sin modificar el viaje)
    if tr_aut is None and postgis_disponible():
        sug = await _buscar_coincidencia_unica_catalogo(db, viaje[1], viaje[4])
        if sug is not None:
            tr_aut = await _cargar_trazado_autorizado(db, sug[2])
            if tr_aut:
                tipo = "AUTORIZADA_SUGERIDA"

    if tr_aut is not None:
        avance = await _calcular_avance(
            db,
            geojson_linea=tr_aut["geojson_linea"],
            distancia_m=tr_aut["distancia_m"],
            ultima_pos=ultima_pos,
            trazado_id_autorizado=tr_aut["trazado_id"],
        )
        restante = (
            await obtener_ruta_restante_viaje(db, viaje_id, valhalla_url=valhalla_url, client=client)
            if incluir_restante else None
        )
        return {
            "viaje_id": viaje_id,
            "tipo": tipo,
            "ruta_id": tr_aut["ruta_id"],
            "ruta_nombre": tr_aut["ruta_nombre"],
            "ruta_trazado_id": tr_aut["trazado_id"],
            "geojson_linea": tr_aut["geojson_linea"],
            "corredor_geojson": tr_aut["corredor_geojson"],
            "zonas": tr_aut["zonas"],
            "distancia_m": tr_aut["distancia_m"],
            "duracion_s": tr_aut["duracion_s"],
            "avance": avance,
            "restante": restante,
            "ultima_posicion": _serializar_pos(ultima_pos),
            "motivo": None,
            "desde_cache": True,
        }

    # 4. Ruta referencial calculada con Valhalla + caché por huella
    puntos, origen_pt, destino_pt, motivo_coords = await _resolver_puntos_viaje(db, viaje)
    if not puntos:
        return {
            "viaje_id": viaje_id,
            "tipo": "LINEA_RECTA",
            "ruta_id": ruta_id,
            "ruta_nombre": None,
            "ruta_trazado_id": None,
            "geojson_linea": None,
            "corredor_geojson": None,
            "zonas": [],
            "distancia_m": None,
            "duracion_s": None,
            "avance": None,
            "restante": None,
            "ultima_posicion": _serializar_pos(ultima_pos),
            "motivo": motivo_coords or "Coordenadas de origen o destino no disponibles.",
            "desde_cache": False,
        }

    perfil = await _perfil_camion_de_vehiculo(db, viaje[7])
    huella = _huella_datos({
        "puntos": [[round(p.lat, 5), round(p.lng, 5), p.tipo] for p in puntos],
        "perfil": perfil.a_costing_options(),
    })

    cache = (await db.execute(
        text("""
            SELECT huella, geojson_linea, distancia_m, duracion_s
            FROM tms_viaje_trazado_referencial
            WHERE viaje_id = :vid
        """),
        {"vid": viaje_id},
    )).first()

    if cache and cache[0] == huella:
        gj_linea = cache[1]
        dist_m = float(cache[2] or 0.0)
        dur_s = int(cache[3] or 0)
        desde_cache = True
    else:
        try:
            alts = await calcular_ruta_valhalla(
                puntos=puntos,
                perfil=perfil,
                alternativas=0,
                valhalla_url=valhalla_url,
                client=client,
                timeout_s=VALHALLA_TIMEOUT_SEGUIMIENTO_S,
            )
            ruta_v = alts[0]
            gj_linea = ruta_v.a_geojson()
            dist_m = ruta_v.distancia_m
            dur_s = ruta_v.duracion_s
            desde_cache = False

            if postgis_disponible():
                await db.execute(
                    text("""
                        INSERT INTO tms_viaje_trazado_referencial (
                            viaje_id, huella, geojson_linea, distancia_m, duracion_s, geom, creado_en
                        )
                        VALUES (
                            :vid, :huella, CAST(:gj AS jsonb), :dist, :dur,
                            ST_SetSRID(ST_GeomFromGeoJSON(:gj), 4326), now()
                        )
                        ON CONFLICT (viaje_id) DO UPDATE SET
                            huella = EXCLUDED.huella,
                            geojson_linea = EXCLUDED.geojson_linea,
                            distancia_m = EXCLUDED.distancia_m,
                            duracion_s = EXCLUDED.duracion_s,
                            geom = EXCLUDED.geom,
                            creado_en = now()
                    """),
                    {"vid": viaje_id, "huella": huella, "gj": json.dumps(gj_linea), "dist": dist_m, "dur": dur_s},
                )
            else:
                await db.execute(
                    text("""
                        INSERT INTO tms_viaje_trazado_referencial (
                            viaje_id, huella, geojson_linea, distancia_m, duracion_s, creado_en
                        )
                        VALUES (:vid, :huella, CAST(:gj AS jsonb), :dist, :dur, now())
                        ON CONFLICT (viaje_id) DO UPDATE SET
                            huella = EXCLUDED.huella,
                            geojson_linea = EXCLUDED.geojson_linea,
                            distancia_m = EXCLUDED.distancia_m,
                            duracion_s = EXCLUDED.duracion_s,
                            creado_en = now()
                    """),
                    {"vid": viaje_id, "huella": huella, "gj": json.dumps(gj_linea), "dist": dist_m, "dur": dur_s},
                )
        except ValhallaError as exc:
            # Degradación controlada a LINEA_RECTA con motivo claro (nunca 500)
            linea_recta = {
                "type": "LineString",
                "coordinates": [[origen_pt[1], origen_pt[0]], [destino_pt[1], destino_pt[0]]],
            } if origen_pt and destino_pt else None
            dist_recta = _haversine_m(origen_pt[0], origen_pt[1], destino_pt[0], destino_pt[1]) if origen_pt and destino_pt else 0.0
            avance_recto = await _calcular_avance(
                db, geojson_linea=linea_recta, distancia_m=dist_recta, ultima_pos=ultima_pos
            )
            return {
                "viaje_id": viaje_id,
                "tipo": "LINEA_RECTA",
                "ruta_id": ruta_id,
                "ruta_nombre": None,
                "ruta_trazado_id": None,
                "geojson_linea": linea_recta,
                "corredor_geojson": None,
                "zonas": [],
                "distancia_m": round(dist_recta, 1),
                "duracion_s": None,
                "avance": avance_recto,
                "restante": None,
                "ultima_posicion": _serializar_pos(ultima_pos),
                "motivo": str(exc),
                "desde_cache": False,
            }

    avance = await _calcular_avance(
        db,
        geojson_linea=gj_linea,
        distancia_m=dist_m,
        ultima_pos=ultima_pos,
        usar_geom_referencial_viaje_id=viaje_id if postgis_disponible() else None,
    )
    restante = (
        await obtener_ruta_restante_viaje(db, viaje_id, valhalla_url=valhalla_url, client=client)
        if incluir_restante else None
    )

    return {
        "viaje_id": viaje_id,
        "tipo": "REFERENCIAL",
        "ruta_id": ruta_id,
        "ruta_nombre": None,
        "ruta_trazado_id": None,
        "geojson_linea": gj_linea,
        "corredor_geojson": None,
        "zonas": [],
        "distancia_m": dist_m,
        "duracion_s": dur_s,
        "avance": avance,
        "restante": restante,
        "ultima_posicion": _serializar_pos(ultima_pos),
        "motivo": None,
        "desde_cache": desde_cache,
    }


def _serializar_pos(pos: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not pos:
        return None
    ts = pos.get("timestamp")
    return {
        "lat": pos["lat"],
        "lng": pos["lng"],
        "velocidad_kmh": pos.get("velocidad_kmh"),
        "timestamp": ts.isoformat() if isinstance(ts, datetime) else ts,
    }


async def ligar_rutas_viajes_en_curso(
    db: AsyncSession, *, aplicar: bool = False
) -> Dict[str, Any]:
    """Propone (o aplica con `aplicar=True`) ligar viajes en curso sin `ruta_id` a rutas aprobadas."""
    rutas = (await db.execute(
        text("""
            SELECT id, nombre, codigo, origen, destino, trazado_activo_id
            FROM tms_ruta
            WHERE activo = true AND trazado_activo_id IS NOT NULL
        """)
    )).all()
    por_par: Dict[Tuple[str, str], List[Tuple[int, str, Optional[str], int]]] = {}
    for r in rutas:
        par = (_ciudad_base(r[3]), _ciudad_base(r[4]))
        if par[0] and par[1]:
            por_par.setdefault(par, []).append((int(r[0]), str(r[1]), r[2], int(r[5])))

    viajes = (await db.execute(
        text("""
            SELECT id, codigo, estado, origen_ciudad, destino_ciudad
            FROM tms_viaje
            WHERE deleted_at IS NULL
              AND ruta_id IS NULL
              AND estado IN ('PROGRAMADO', 'ASIGNADO', 'EN_TRANSITO')
            ORDER BY id DESC
        """)
    )).all()

    propuestos: List[Dict[str, Any]] = []
    ambiguos: List[Dict[str, Any]] = []
    sin_coincidencia: List[Dict[str, Any]] = []

    for v in viajes:
        vid, vcod, vest, vo, vd = int(v[0]), v[1], str(v[2]), v[3], v[4]
        par = (_ciudad_base(vo), _ciudad_base(vd))
        matches = por_par.get(par, [])
        if len(matches) == 1:
            rid, rnom, rcod, tid = matches[0]
            propuestos.append({
                "viaje_id": vid,
                "viaje_codigo": vcod,
                "estado": vest,
                "origen": vo,
                "destino": vd,
                "ruta_id": rid,
                "ruta_nombre": rnom,
                "ruta_codigo": rcod,
                "ruta_trazado_id": tid,
            })
            if aplicar:
                await db.execute(
                    text("UPDATE tms_viaje SET ruta_id = :rid, ruta_trazado_id = :tid WHERE id = :vid"),
                    {"rid": rid, "tid": tid, "vid": vid},
                )
        elif len(matches) > 1:
            ambiguos.append({
                "viaje_id": vid,
                "viaje_codigo": vcod,
                "origen": vo,
                "destino": vd,
                "rutas_candidatas": [{"ruta_id": m[0], "nombre": m[1], "codigo": m[2]} for m in matches],
            })
        else:
            sin_coincidencia.append({
                "viaje_id": vid,
                "viaje_codigo": vcod,
                "origen": vo,
                "destino": vd,
            })

    return {
        "simulacion": not aplicar,
        "aplicado": aplicar,
        "total_evaluados": len(viajes),
        "total_ligables": len(propuestos),
        "total_ambiguos": len(ambiguos),
        "total_sin_coincidencia": len(sin_coincidencia),
        "propuestos": propuestos,
        "ambiguos": ambiguos,
        "sin_coincidencia": sin_coincidencia,
    }
